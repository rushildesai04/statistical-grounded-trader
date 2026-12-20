"""Charles Schwab individual Trader API v1 adapter (LIVE only — no sandbox).

Places REAL orders. Correctness and fail-closed behavior dominate every design
choice here. Schwab's Trader API has NO client-order-id field and NO sandbox, so:

- Idempotency is enforced LOCALLY via ``order_ledger`` (keyed by client_order_id);
  see ``sgt.brokers.schwab_ledger``. Before a POST we record the intent as
  ``submitting``; after a 201 we store the broker order id. A second submit of the
  same client_order_id returns the stored ack and never issues a second POST.
- A POST that times out / 5xx is NEVER blindly retried (non-idempotent, no dedupe
  key). We list orders entered in the last few minutes and match by
  (symbol, side, qty, price, time window). We resubmit only when the order is
  confidently absent (zero matches); an ambiguous result (more than one match, or a
  failed resubmit) marks the ledger row ``unknown`` and raises
  ``BrokerUnavailableError`` for an operator/reconciler to resolve.
- Long-only is enforced client-side: a SELL whose quantity exceeds the broker-
  reported long position is rejected before submission (Schwab exposes no simple
  shorting-disabled flag).

Credentials: ``sgt.brokers.schwab_auth`` (keychain ``schwab_app_key`` /
``schwab_app_secret`` / ``schwab_refresh_token`` / ``schwab_refresh_issued_at``).
JSON<->core-type mapping lives in ``sgt.brokers.schwab_mapping``.

Status of every assumption below, one by one (confirmed by a read-only check on the owner's own link / documented
by third parties only / knowable only at the first real order): docs/findings/schwab_execution_verification_2026-12-19.md.
Two corrections from the read-only checks of 2026-12-18: the linked accounts are CASH accounts whose
``currentBalances`` has NO ``buyingPower`` and NO ``equity`` (``account_state`` reports buying power 0.0, which
nothing reads; ``account_flags`` falls back to ``liquidationValue``), and the order query accepted a 59-day window.

[VERIFY] against official Schwab developer docs before enabling a live account —
third-party-sourced facts that MUST be confirmed:
- Base host ``https://api.schwabapi.com``; all Trader endpoints under ``/trader/v1``.
- ``GET /trader/v1/accounts/accountNumbers`` -> ``[{accountNumber, hashValue}]``;
  every other account call uses the opaque ``hashValue``.
- ``GET /trader/v1/accounts/{hash}?fields=positions`` -> ``securitiesAccount`` with
  ``currentBalances.cashBalance`` / ``.buyingPower`` / ``.cashAvailableForTrading``
  and ``positions[]`` of ``{instrument.symbol, longQuantity, averagePrice}``.
- ``POST /trader/v1/accounts/{hash}/orders`` -> 201 with the new order id in the
  ``Location`` header; body uses ``orderType``, ``session``, ``duration``,
  ``price``/``stopPrice``, ``orderStrategyType: SINGLE`` and one
  ``orderLegCollection`` leg (see ``schwab_mapping.order_body``).
- ``GET /trader/v1/accounts/{hash}/orders?fromEnteredTime&toEnteredTime`` -> orders
  with ``status``, ``filledQuantity``, ``remainingQuantity``, ``enteredTime`` and
  ``orderActivityCollection[].executionLegs[]`` of ``{legId, price, quantity, time}``;
  entered-time query params are ISO-8601 ``...THH:MM:SS.sssZ``.
- ``DELETE /trader/v1/accounts/{hash}/orders/{orderId}`` cancels a working order.
- Duration/status mappings and ``assetType: EQUITY`` in ``schwab_mapping``.
"""
from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timedelta, timezone
from typing import Any, AsyncIterator, Callable

import httpx

from sgt.brokers import schwab_ledger as ledger
from sgt.brokers import schwab_mapping as mapping
from sgt.brokers.schwab_auth import SCHWAB_BASE_URL, SchwabTokenManager
from sgt.brokers.submit_guard import KeyedLocks, claim_ledger_row
from sgt.brokers.schwab_ledger import SUBMITTING as _SUBMITTING
from sgt.brokers.schwab_ledger import UNKNOWN as _UNKNOWN
from sgt.config import get_settings
from sgt.core.interfaces import (
    AdapterHealth,
    BrokerAdapter,
    BrokerAuthError,
    BrokerRejectedError,
    BrokerUnavailableError,
)
from sgt.core.types import (
    AccountState,
    Fill,
    OrderAck,
    OrderIntent,
    OrderStatus,
    OrderType,
    Segment,
    Side,
)

log = logging.getLogger(__name__)

_MAX_RETRIES = 3
_BACKOFF_BASE_S = 0.25
_MATCH_SLACK_MIN = 5          # slack subtracted from the intent anchor when reconciling
# Schwab's order-history query is bounded; an intent older than this cannot be reliably
# reconciled, so a failed POST that old is marked UNKNOWN rather than resubmitted.
# [VERIFY] the exact maximum query span against the Schwab Trader API docs.
_MAX_QUERY_WINDOW = timedelta(days=60)
_HEALTH_REAUTH_MARGIN = timedelta(hours=24)
_CANCEL_POLL_ATTEMPTS = 3       # read an order back after DELETE before trusting the outcome
_CANCEL_POLL_INTERVAL_S = 0.3


class SchwabBroker(BrokerAdapter):
    name = "schwab"
    supports_extended_hours = True
    supports_broker_side_stops = True  # RTH only; STOP orders are never extended-hours
    is_paper = False                   # no Schwab sandbox exists

    def __init__(
        self,
        account_id: str,
        account_number_last4: str,
        *,
        client: httpx.AsyncClient | None = None,
        clock: Callable[[], datetime] | None = None,
        auth: SchwabTokenManager | None = None,
        segment_fn: Callable[[datetime], Segment | None] = mapping.segment_for,
    ) -> None:
        last4 = str(account_number_last4)
        if len(last4) != 4 or not last4.isdigit():
            raise ValueError("account_number_last4 must be the 4 trailing digits")
        self.account_id = account_id
        self._last4 = last4
        self._timeout = get_settings().http_timeout_s
        self._clock = clock or (lambda: datetime.now(timezone.utc))
        self._segment_fn = segment_fn
        self._owns_client = client is None
        self._client = client
        # Single-writer token management: all adapters in this process sharing an app
        # credential use ONE SchwabTokenManager (process registry + asyncio lock), and a
        # cross-process advisory file lock serializes the single-use refresh-token rotation.
        self._auth = auth or SchwabTokenManager.shared(clock=self._clock)
        self._account_hash: str | None = None
        self._seen_fill_ids: set[str] = set()
        self._submit_locks = KeyedLocks()

    def _now(self) -> datetime:
        return self._clock()

    # ------------------------------------------------------------------ transport
    def _http(self) -> httpx.AsyncClient:
        if self._client is None:
            self._client = httpx.AsyncClient(
                base_url=SCHWAB_BASE_URL, timeout=httpx.Timeout(self._timeout)
            )
        return self._client

    async def _request(
        self,
        method: str,
        path: str,
        *,
        retry: bool,
        json: dict[str, Any] | None = None,
        params: dict[str, Any] | None = None,
    ) -> httpx.Response:
        """One bounded HTTP call with a bearer token, mapped errors and 401 refresh.

        Retries 429/5xx/transport with backoff ONLY when ``retry`` (idempotent GETs).
        A 401 forces a single token refresh and one retry (a 401 means the call did
        not take effect, so retrying even a POST after it is safe).
        """
        client = self._http()
        refreshed = False
        last_exc: Exception | None = None
        attempts = _MAX_RETRIES if retry else 1
        attempt = 0
        while attempt < attempts:
            token = await self._auth.access_token(force=False)
            headers = {"Authorization": f"Bearer {token}", "Accept": "application/json"}
            if json is not None:
                headers["Content-Type"] = "application/json"
            try:
                resp = await client.request(method, path, json=json, params=params,
                                            headers=headers)
            except (httpx.TimeoutException, httpx.TransportError) as exc:
                last_exc = exc
                log.warning("schwab %s %s transport error: %s",
                            method, path, type(exc).__name__)
                if not retry or attempt == attempts - 1:
                    raise BrokerUnavailableError(
                        f"{method} {path}: {type(exc).__name__}") from exc
                await asyncio.sleep(_BACKOFF_BASE_S * (2 ** attempt))
                attempt += 1
                continue
            if resp.status_code == 401 and not refreshed:
                refreshed = True
                await self._auth.access_token(force=True)  # raises BrokerAuthError on failure
                continue
            if resp.status_code == 429 or resp.status_code >= 500:
                last_exc = BrokerUnavailableError(f"{method} {path}: HTTP {resp.status_code}")
                if not retry or attempt == attempts - 1:
                    raise last_exc
                await asyncio.sleep(_BACKOFF_BASE_S * (2 ** attempt))
                attempt += 1
                continue
            return resp
        assert last_exc is not None
        raise last_exc

    def _raise_for_status(self, resp: httpx.Response, context: str) -> None:
        code = resp.status_code
        if code < 400:
            return
        body = resp.text[:500]
        if code == 401:
            raise BrokerAuthError(f"{context}: HTTP 401")
        if code in (400, 403, 422):
            raise BrokerRejectedError(f"{context}: HTTP {code} {body}")
        if code == 429 or code >= 500:
            raise BrokerUnavailableError(f"{context}: HTTP {code}")
        raise BrokerRejectedError(f"{context}: HTTP {code} {body}")

    def _accounts_path(self, suffix: str = "") -> str:
        if self._account_hash is None:
            raise BrokerUnavailableError("not connected: account hash unresolved")
        return f"/trader/v1/accounts/{self._account_hash}{suffix}"

    def _orders_window(self, minutes_back: int) -> dict[str, str]:
        now = self._now()
        return {
            "fromEnteredTime": mapping.fmt_entered(now - timedelta(minutes=minutes_back)),
            "toEnteredTime": mapping.fmt_entered(now + timedelta(minutes=1)),
        }

    # ------------------------------------------------------------------ adapter API
    async def connect(self) -> None:
        resp = await self._request("GET", "/trader/v1/accounts/accountNumbers", retry=True)
        self._raise_for_status(resp, "connect")
        entries = resp.json()
        if not isinstance(entries, list):
            raise BrokerUnavailableError("connect: unexpected accountNumbers payload")
        matches = [
            e for e in entries
            if str(e.get("accountNumber", "")).endswith(self._last4) and e.get("hashValue")
        ]
        if len(matches) != 1:
            raise BrokerRejectedError(
                f"account hash resolution: expected exactly 1 account ending {self._last4}, "
                f"found {len(matches)} (fail closed)")
        self._account_hash = str(matches[0]["hashValue"])
        log.info("schwab connected: account %s resolved to a hash", self.account_id)

    async def account_state(self) -> AccountState:
        resp = await self._request("GET", self._accounts_path(), retry=True,
                                   params={"fields": "positions"})
        self._raise_for_status(resp, "account")
        return mapping.account_state_from(self.account_id, resp.json())

    async def submit(self, intent: OrderIntent) -> OrderAck:
        if intent.order_type is OrderType.MARKET and intent.extended_hours:
            raise BrokerRejectedError("MARKET orders are not allowed in extended hours")
        async with self._submit_locks.hold(intent.client_order_id):   # R2-D
            return await self._submit_locked(intent)

    async def _submit_locked(self, intent: OrderIntent, *, claimed_race: bool = False) -> OrderAck:
        prior = ledger.ledger_lookup(intent.client_order_id)
        if prior is not None:
            status, broker_order_id, stored = prior
            if status == _UNKNOWN:
                raise BrokerUnavailableError(
                    f"prior submit of {intent.client_order_id} has an UNKNOWN outcome; "
                    "operator reconciliation required before resubmitting")
            if broker_order_id:
                return self._ack_known(intent, broker_order_id)
            # Row is 'submitting' with no broker id: a prior attempt crashed before
            # confirming. Reconcile against the broker (anchored on the ORIGINAL intent's
            # created_at, not now) rather than blindly resubmit.
            return await self._reconcile_after_failure(
                intent, mapping.anchor_from_stored(stored, intent.created_at))

        if intent.short:
            await self._enforce_short_rules(intent)
        elif intent.side is Side.SELL:
            await self._enforce_long_only(intent)
        if not claim_ledger_row(intent, _SUBMITTING, mapping.intent_to_json(intent), self._now()):
            # Another writer claimed this client_order_id after our lookup: take the
            # existing-row path (adopt / reconcile) instead of a second POST.
            if claimed_race:
                raise BrokerUnavailableError(
                    f"submit {intent.client_order_id}: ledger claim contention; retry")
            return await self._submit_locked(intent, claimed_race=True)
        return await self._post_order(intent)

    async def _enforce_long_only(self, intent: OrderIntent) -> None:
        """Refuse a SELL exceeding the AVAILABLE long position (no shorts).

        Available = broker-reported long position minus shares already working in OTHER SELL
        orders for the symbol: open SELLs at the broker plus in-flight local ledger rows
        (submitting/unknown, no broker id). Mirrors the IBKR guard so a full-size STOP plus a
        full-size exit SELL cannot oversell.
        """
        state = await self.account_state()
        held = next((p.qty for p in state.positions if p.symbol == intent.symbol), 0)
        working = await self._working_sell_qty(intent.symbol, intent.client_order_id)
        available = held - working
        if intent.qty > available:
            raise BrokerRejectedError(
                f"long-only: SELL {intent.qty} {intent.symbol} exceeds available long "
                f"position {available} (held={held}, working_sells={working}); "
                "refusing to open or increase a short")

    async def signed_positions(self) -> dict[str, int]:
        """Net shares per symbol at the broker, short < 0 (live pilot, F-4)."""
        resp = await self._request("GET", self._accounts_path(), retry=True, params={"fields": "positions"})
        self._raise_for_status(resp, "positions")
        return mapping.signed_positions(resp.json())

    async def order_snapshot(self, broker_order_id: str, cid: str) -> tuple[OrderAck, int, float | None]:
        """One order read: (ack, cumulative filled shares, average fill price). Live pilot sync (2026-11-05)."""
        resp = await self._request("GET", self._accounts_path(f"/orders/{broker_order_id}"), retry=True)
        self._raise_for_status(resp, "order")
        order = resp.json()
        qty, avg = mapping.filled(order)
        return mapping.ack_from_order(cid, order, self._now()), qty, avg

    async def order_snapshots(self) -> dict[str, tuple[OrderAck, int, float | None]]:
        """Every order of the last 24 h in ONE call: broker id -> (ack, filled shares, avg price). The pilot syncs
        each 10 s tick from this instead of one GET per order (Schwab caps requests per minute)."""
        resp = await self._request("GET", self._accounts_path("/orders"), retry=True,
                                   params=self._orders_window(24 * 60))
        self._raise_for_status(resp, "orders")
        out: dict[str, tuple[OrderAck, int, float | None]] = {}
        for o in resp.json():
            bid = str(o.get("orderId", ""))
            if bid:
                qty, avg = mapping.filled(o)
                out[bid] = (mapping.ack_from_order(ledger.cid_for_order(bid), o, self._now()), qty, avg)
        return out

    async def account_flags(self) -> dict[str, Any]:
        """Day-trade facts for the pilot's PDT guard (F-2): roundTrips, isDayTrader, isClosingOnlyRestricted and
        equity. Field names per the Trader API account schema [VERIFY at phase 1 with scripts/schwab_check.py];
        a missing field comes back as None and the guard treats it as unknown (no entry)."""
        resp = await self._request("GET", self._accounts_path(), retry=True)
        self._raise_for_status(resp, "account flags")
        acct = resp.json().get("securitiesAccount", {}) or {}
        bal = acct.get("currentBalances", {}) or {}
        return {"round_trips": acct.get("roundTrips"), "day_trader": acct.get("isDayTrader"),
                "closing_only": acct.get("isClosingOnlyRestricted"),
                "equity": bal.get("equity", bal.get("liquidationValue"))}

    async def _enforce_short_rules(self, intent: OrderIntent) -> None:
        """Pilot shorts only (2026-11-05, F-4/F-8). SELL_SHORT is refused on a symbol the account holds long, so the
        owner's shares are never involved. BUY_TO_COVER may not exceed the broker short quantity minus covers
        already working (including the protective stop), so a stop that fills while a timed cover is in flight
        can never leave the account long."""
        if intent.order_type is OrderType.MARKET and intent.side is Side.SELL:
            raise BrokerRejectedError("SELL_SHORT must be a limit order")
        net = (await self.signed_positions()).get(intent.symbol, 0)
        if intent.side is Side.SELL:
            if net > 0:
                raise BrokerRejectedError(f"SELL_SHORT {intent.symbol}: account holds {net} long; refusing")
            return
        resp = await self._request("GET", self._accounts_path("/orders"), retry=True,
                                   params=self._orders_window(24 * 60))
        self._raise_for_status(resp, "working-covers")
        working = 0
        for o in resp.json():
            legs = o.get("orderLegCollection") or []
            ack = mapping.ack_from_order("", o, self._now())
            if (ack.status in mapping.OPEN_STATUSES and ack.symbol == intent.symbol and legs
                    and str(legs[0].get("instruction", "")).upper() == "BUY_TO_COVER"):
                working += int(ack.remaining_qty or 0)
        available = -net - working
        if intent.qty > available:
            raise BrokerRejectedError(
                f"cover cap: BUY_TO_COVER {intent.qty} {intent.symbol} exceeds broker short {-net} minus "
                f"{working} working covers")

    async def _working_sell_qty(self, symbol: str, exclude_cid: str) -> int:
        resp = await self._request("GET", self._accounts_path("/orders"), retry=True,
                                   params=self._orders_window(24 * 60))
        self._raise_for_status(resp, "working-sells")
        total = 0
        for o in resp.json():
            ack = mapping.ack_from_order("", o, self._now())
            if (ack.status in mapping.OPEN_STATUSES and ack.side is Side.SELL
                    and ack.symbol == symbol):
                total += int(ack.remaining_qty or 0)
        return total + ledger.ledger_working_sells(self.account_id, symbol, exclude_cid)

    def _body(self, intent: OrderIntent) -> dict[str, Any]:
        return mapping.order_body(
            intent, mapping.session_for(intent, self._now(), self._segment_fn))

    async def _post_order(self, intent: OrderIntent) -> OrderAck:
        try:
            resp = await self._request("POST", self._accounts_path("/orders"),
                                       retry=False, json=self._body(intent))
        except BrokerUnavailableError:
            return await self._reconcile_after_failure(intent, intent.created_at)
        if resp.status_code == 201:
            return self._ack_from_location(intent, resp)
        self._raise_for_status(resp, "submit")  # 4xx -> Rejected; order not placed
        raise BrokerUnavailableError("submit: unexpected response")

    async def preview(self, intent: OrderIntent) -> dict[str, Any]:
        """Ask Schwab to CHECK an order body (2026-12-19, owner briefs #69 / #70). Sends the exact body ``submit``
        would send to the preview endpoint: a POST, so not a read-only request. That Schwab places nothing for it
        is an ASSUMPTION pending venue confirmation (third-party description only). Correction 2026-12-19 (owner
        brief #71): its effect is unverified, so it is treated as able to create an order and its only caller
        (``schwab_smoke.py --preview``) runs it behind the activation switch. Here it writes nothing to the
        order ledger, applies no position rule, and never raises for a refusal: the answer is the finding.

        The endpoint is known from third-party client libraries only, never from the official specification and
        never called [VERIFY]: ``available`` False (HTTP 404 / 405 / 501) means Schwab does not offer it on this
        account, which is NOT evidence about the order itself. ``detail`` is Schwab's own text, bounded."""
        try:
            resp = await self._request("POST", self._accounts_path("/previewOrder"), retry=False,
                                       json=self._body(intent))
        except BrokerUnavailableError as exc:          # 429 / 5xx / transport: no verdict either way
            return {"http": None, "available": None, "accepted": None, "detail": str(exc)[:600]}
        code = resp.status_code
        if code == 401:
            raise BrokerAuthError("preview: HTTP 401")
        available = code not in (404, 405, 501)
        return {"http": code, "available": available,
                "accepted": (code < 300) if available and code < 500 else None,
                "detail": resp.text[:600]}

    async def _reconcile_after_failure(self, intent: OrderIntent, anchor: datetime) -> OrderAck:
        """Detect whether a failed/unknown POST actually landed, matching by fields.

        The order-history query is anchored on ``anchor`` (the intent's created_at), not on
        now, so a stuck row from minutes-to-days ago is still covered. If the anchor predates
        the broker's queryable window the outcome cannot be determined -> mark UNKNOWN and
        raise; never resubmit blindly.
        """
        if self._now() - anchor > _MAX_QUERY_WINDOW:
            ledger.ledger_mark(intent, _UNKNOWN, None, self._now())
            raise BrokerUnavailableError(
                f"submit of {intent.client_order_id} cannot be reconciled: the intent is "
                f"older than the Schwab order-query window ({_MAX_QUERY_WINDOW.days}d); "
                "operator reconciliation required")
        matches = await self._find_recent_matches(intent, anchor)
        if len(matches) == 1:
            ack = mapping.ack_from_order(intent.client_order_id, matches[0], self._now())
            ledger.ledger_mark(intent, ack.status.value, ack.broker_order_id, self._now())
            return ack
        if len(matches) == 0:
            # Confidently absent -> exactly one safe resubmit.
            try:
                resp = await self._request("POST", self._accounts_path("/orders"),
                                           retry=False, json=self._body(intent))
            except BrokerUnavailableError as exc:
                ledger.ledger_mark(intent, _UNKNOWN, None, self._now())
                raise BrokerUnavailableError(
                    f"resubmit of {intent.client_order_id} failed; outcome UNKNOWN; "
                    "operator reconciliation required") from exc
            if resp.status_code == 201:
                return self._ack_from_location(intent, resp)
            self._raise_for_status(resp, "resubmit")
            raise BrokerUnavailableError("resubmit: unexpected response")
        # Ambiguous (>1 candidate) -> never guess.
        ledger.ledger_mark(intent, _UNKNOWN, None, self._now())
        raise BrokerUnavailableError(
            f"submit outcome ambiguous for {intent.client_order_id} "
            f"({len(matches)} candidate orders); operator reconciliation required")

    async def _find_recent_matches(self, intent: OrderIntent,
                                   anchor: datetime) -> list[dict[str, Any]]:
        window = mapping.reconcile_window(anchor, self._now(), _MATCH_SLACK_MIN)
        resp = await self._request("GET", self._accounts_path("/orders"), retry=True,
                                   params=window)
        self._raise_for_status(resp, "order-match")
        return [o for o in resp.json() if mapping.order_matches(o, intent)]

    async def cancel(self, client_order_id: str) -> OrderAck:
        prior = ledger.ledger_lookup(client_order_id)
        if prior is None or not prior[1]:
            return OrderAck(client_order_id, "", OrderStatus.CANCELED,
                            self._now(), "unknown order")
        broker_order_id = prior[1]
        resp = await self._request("DELETE", self._accounts_path(f"/orders/{broker_order_id}"),
                                   retry=False)
        if resp.status_code not in (200, 201, 204, 404, 400):
            self._raise_for_status(resp, "cancel")
            raise BrokerUnavailableError("cancel: unexpected response")
        # R2-C (2026-10-18): a 2xx only ACCEPTS the cancel request, and 400/404 usually
        # mean the order already reached a terminal state -- which may be FILLED, not
        # canceled. Never assume: read the order back and record what the broker reports.
        # A fill that raced the cancel must reach the ledger/risk, not be erased.
        observed = await self._poll_order_terminal(broker_order_id, client_order_id)
        if observed is not None and observed.status.terminal:
            ledger.ledger_mark_from_ack(client_order_id, observed, self._now())
            return observed
        remaining = observed.remaining_qty if observed is not None else None
        return OrderAck(client_order_id, broker_order_id, OrderStatus.WORKING, self._now(),
                        "cancel requested; not yet confirmed terminal",
                        symbol=observed.symbol if observed else "",
                        side=observed.side if observed else None, remaining_qty=remaining)

    async def _poll_order_terminal(self, broker_order_id: str, cid: str) -> OrderAck | None:
        """Bounded read-back of one order; the terminal ack, else the last one seen."""
        last: OrderAck | None = None
        for attempt in range(_CANCEL_POLL_ATTEMPTS):
            try:
                resp = await self._request(
                    "GET", self._accounts_path(f"/orders/{broker_order_id}"), retry=True)
            except BrokerUnavailableError:
                resp = None
            if resp is not None and resp.status_code == 200:
                last = mapping.ack_from_order(cid, resp.json(), self._now())
                if last.status.terminal:
                    return last
            elif resp is not None and resp.status_code not in (404, 429) and resp.status_code < 500:
                self._raise_for_status(resp, "cancel read-back")
            if attempt < _CANCEL_POLL_ATTEMPTS - 1:
                await asyncio.sleep(_CANCEL_POLL_INTERVAL_S)
        return last

    async def open_orders(self) -> list[OrderAck]:
        resp = await self._request("GET", self._accounts_path("/orders"), retry=True,
                                   params=self._orders_window(24 * 60))
        self._raise_for_status(resp, "open_orders")
        out: list[OrderAck] = []
        for o in resp.json():
            ack = mapping.ack_from_order(ledger.cid_for_order(str(o.get("orderId", ""))),
                                         o, self._now())
            if ack.status in mapping.OPEN_STATUSES:
                out.append(ack)
        return out

    async def fills(self) -> AsyncIterator[Fill]:
        resp = await self._request("GET", self._accounts_path("/orders"), retry=True,
                                   params=self._orders_window(24 * 60))
        self._raise_for_status(resp, "fills")
        for order in resp.json():
            order_id = str(order.get("orderId", ""))
            cid = ledger.cid_for_order(order_id) or order_id
            for fill in mapping.fills_from_order(order, self.account_id, cid):
                if fill.fill_id in self._seen_fill_ids:
                    continue
                self._seen_fill_ids.add(fill.fill_id)
                yield fill

    async def health(self) -> AdapterHealth:
        expires_at = self._auth.refresh_expires_at()
        if expires_at is None:
            return AdapterHealth(
                ok=False,
                detail="no Schwab refresh token / issued_at; re-authorization required",
                auth_expires_at=None)
        remaining = expires_at - self._now()
        if remaining < _HEALTH_REAUTH_MARGIN:
            return AdapterHealth(
                ok=False,
                detail=f"Schwab re-auth due by {expires_at.isoformat()} "
                       f"({remaining.total_seconds() / 3600:.1f}h left)",
                auth_expires_at=expires_at)
        return AdapterHealth(ok=True, detail=f"auth valid until {expires_at.isoformat()}",
                             auth_expires_at=expires_at)

    async def close(self) -> None:
        await self._auth.close()
        if self._owns_client and self._client is not None:
            await self._client.aclose()
            self._client = None

    # ------------------------------------------------------------------ ack helpers
    def _ack_from_location(self, intent: OrderIntent, resp: httpx.Response) -> OrderAck:
        location = resp.headers.get("Location", "")
        broker_order_id = location.rstrip("/").rsplit("/", 1)[-1] if location else ""
        if not broker_order_id:
            # 201 without a usable Location means we can't track the order -> fail closed.
            ledger.ledger_mark(intent, _UNKNOWN, None, self._now())
            raise BrokerUnavailableError(
                "submit: 201 without a parseable Location order id; outcome UNKNOWN")
        ack = mapping.working_ack(intent, broker_order_id, self._now(), "submitted")
        ledger.ledger_mark(intent, ack.status.value, broker_order_id, self._now())
        return ack

    def _ack_known(self, intent: OrderIntent, broker_order_id: str) -> OrderAck:
        return mapping.working_ack(intent, broker_order_id, self._now(), "already submitted")
