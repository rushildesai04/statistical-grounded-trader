"""In-memory fake Charles Schwab Trader API for OFFLINE lifecycle tests.

This is a TEST DOUBLE, not a record of observed Schwab behaviour. Schwab has no
sandbox, so order bodies, order statuses and the ``orderActivityCollection`` /
``executionLegs`` shapes modelled here follow the ADAPTER'S OWN assumptions from
its ``[VERIFY]`` header notes (``sgt.brokers.schwab`` / ``schwab_mapping``). Those
assumptions are confirmable only with the first real order or official docs; the
tests that drive this fake therefore assert TESTED behaviour, never behaviour
"verified at Schwab".

Grounded in facts read read-only on the owner's link 2026-12-18 (treated as ground
truth): ``accountNumbers`` returns ``[{accountNumber, hashValue}]``; accounts are
``type: "CASH"`` whose ``currentBalances`` carries ``cashBalance``,
``cashAvailableForTrading`` and ``liquidationValue`` but NO ``buyingPower`` and NO
``equity``; positions carry ``averagePrice``/``longQuantity``/``marketValue``/
``settledLongQuantity``.

Everything is in memory and served through ``httpx.MockTransport``: no network, no
keychain, no sleeping (the adapter's poll intervals are patched to 0 by the tests).
"""
from __future__ import annotations

import json
from collections import deque
from datetime import datetime, timezone
from typing import Any, Callable

import httpx

from sgt.brokers.schwab import SchwabBroker
from sgt.brokers.schwab_auth import SCHWAB_BASE_URL, SchwabTokenManager

UTC = timezone.utc
BASE = SCHWAB_BASE_URL

# Schwab statuses the fake uses; must stay in sync with schwab_mapping.STATUS_MAP.
_TERMINAL = {"FILLED", "CANCELED", "REJECTED", "EXPIRED", "REPLACED"}


class FakeSecrets:
    """In-memory secret store so the token manager persists rotated tokens without a keychain."""

    def __init__(self, **over: str) -> None:
        self._d: dict[str, str] = {
            "schwab_app_key": "fake-app-key",
            "schwab_app_secret": "fake-app-secret",
            "schwab_refresh_token": "fake-RT0",
            "schwab_refresh_issued_at": datetime(2026, 12, 30, 12, 0, tzinfo=UTC).isoformat(),
        }
        self._d.update(over)

    def get(self, name: str, required: bool = True) -> str | None:
        return self._d.get(name)

    def set(self, name: str, value: str) -> None:
        self._d[name] = value


def _fmt(ts: datetime) -> str:
    return ts.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%S.000Z")


class FakeSchwab:
    """Stateful in-memory Schwab Trader API. Accounts (CASH), orders and positions.

    Orders progress only when a test drives them (``fill`` / ``expire`` / ``reject`` /
    ``cancel_loses_race``), and the account's cash and positions move with every fill, so
    an adapter/pilot read always sees a self-consistent account.
    """

    def __init__(self, *, now: datetime | None = None) -> None:
        self._now = now or datetime(2026, 12, 30, 15, 0, tzinfo=UTC)
        self.accounts: dict[str, dict[str, Any]] = {}      # hashValue -> account
        self.orders: dict[str, dict[str, Any]] = {}        # orderId -> Schwab order JSON
        self._order_seq = 0
        self._token_posts = 0
        self._valid_access: str | None = None
        self._force_401 = False
        self._post_outcomes: deque[tuple[str, dict[str, Any]]] = deque()
        # counters the tests assert on
        self.posts = 0
        self.deletes = 0
        self.previews = 0
        self.preview_answer: tuple[int, dict[str, Any]] | None = None   # None = accept; else (status, body)
        self.last_preview_body: dict[str, Any] | None = None
        self.token_posts = 0

    # ------------------------------------------------------------------ clock
    def now(self) -> datetime:
        return self._now

    def set_now(self, ts: datetime) -> None:
        self._now = ts

    # ------------------------------------------------------------------ account setup
    def add_account(self, number: str, hash_value: str, *, cash: float = 0.0,
                    positions: dict[str, tuple[int, float]] | None = None) -> None:
        """Register a CASH account. ``positions`` maps symbol -> (long_shares, avg_price)."""
        pos: dict[str, dict[str, Any]] = {}
        for sym, (qty, avg) in (positions or {}).items():
            pos[sym] = self._position(sym, long=qty, avg=avg)
        self.accounts[hash_value] = {"number": str(number), "hash": hash_value,
                                     "cash": float(cash), "positions": pos}

    @staticmethod
    def _position(symbol: str, *, long: int = 0, short: int = 0, avg: float = 0.0) -> dict[str, Any]:
        mv = (long - short) * avg
        return {"instrument": {"symbol": symbol, "assetType": "EQUITY"},
                "longQuantity": int(long), "shortQuantity": int(short),
                "settledLongQuantity": int(long), "averagePrice": float(avg),
                "marketValue": round(mv, 2)}

    def net(self, hash_value: str, symbol: str) -> int:
        """Signed shares of ``symbol`` the account holds (long - short); test convenience."""
        p = self.accounts[hash_value]["positions"].get(symbol)
        return 0 if p is None else int(p["longQuantity"]) - int(p["shortQuantity"])

    def cash(self, hash_value: str) -> float:
        return self.accounts[hash_value]["cash"]

    # ------------------------------------------------------------------ POST scripting
    def queue_post(self, kind: str, **kw: Any) -> None:
        """Script the next POST outcome. ``kind`` is one of: ``accept`` (default when the
        queue is empty), ``reject`` (4xx + message body; no order created), ``http5xx``
        (no order created), ``timeout_nothing`` (transport timeout, no order created),
        ``timeout_landed`` (order IS created, then the POST times out)."""
        self._post_outcomes.append((kind, kw))

    # ------------------------------------------------------------------ order progression
    def fill(self, order_id: str, qty: int, price: float | None = None) -> None:
        """Add one execution leg (a partial or the remaining fill) and move cash/positions."""
        o = self.orders[order_id]
        total = int(o["orderLegCollection"][0]["quantity"])
        done = int(o.get("filledQuantity", 0))
        if qty <= 0 or done + qty > total:
            raise ValueError(f"bad fill {qty} on order {order_id} ({done}/{total} filled)")
        px = o.get("price") if price is None else price
        if px is None or px <= 0:
            raise ValueError(f"fill of {order_id} needs a price (market order?)")
        activity = o["orderActivityCollection"]
        if not activity:
            activity.append({"executionLegs": []})
        legs = activity[0]["executionLegs"]
        legs.append({"legId": len(legs) + 1, "price": float(px), "quantity": int(qty),
                     "time": _fmt(self._now)})
        o["filledQuantity"] = done + qty
        o["remainingQuantity"] = total - o["filledQuantity"]
        if o["filledQuantity"] == total:
            o["status"] = "FILLED"
        self._apply_to_account(o["_hash"], o["orderLegCollection"][0], qty, float(px))

    def expire(self, order_id: str) -> None:
        """A DAY limit that never filled lapses at the close."""
        o = self.orders[order_id]
        if o["status"] not in ("WORKING", "PENDING_ACTIVATION", "QUEUED", "ACCEPTED"):
            raise ValueError(f"cannot expire order {order_id} in status {o['status']}")
        o["status"] = "EXPIRED"

    def reject(self, order_id: str, message: str = "rejected after acceptance") -> None:
        """An order Schwab accepted at POST and then rejected (e.g. risk review)."""
        o = self.orders[order_id]
        o["status"] = "REJECTED"
        o["statusDescription"] = message

    def arm_cancel_race(self, order_id: str) -> None:
        """Make the next DELETE on this order LOSE the race: the order fills fully first and
        the cancel is refused (400), as Schwab does when a fill beats the cancel."""
        self.orders[order_id]["_cancel_loses_race"] = True

    # ------------------------------------------------------------------ auth control
    def expire_access_token(self) -> None:
        """Force the NEXT trader request to answer 401 (a stale/expired access token)."""
        self._force_401 = True

    # ------------------------------------------------------------------ transport wiring
    def client(self) -> httpx.AsyncClient:
        return httpx.AsyncClient(base_url=BASE, transport=httpx.MockTransport(self._handler))

    # ------------------------------------------------------------------ internals
    def _apply_to_account(self, hash_value: str, leg: dict[str, Any], qty: int, px: float) -> None:
        acct = self.accounts[hash_value]
        sym = str(leg["instrument"]["symbol"])
        instr = str(leg["instruction"]).upper()
        pos = acct["positions"].setdefault(sym, self._position(sym))
        long_q, short_q, avg = pos["longQuantity"], pos["shortQuantity"], pos["averagePrice"]
        if instr == "BUY":
            avg = (long_q * avg + qty * px) / (long_q + qty) if long_q + qty else 0.0
            long_q += qty
            acct["cash"] -= qty * px
        elif instr == "SELL":
            long_q -= qty
            acct["cash"] += qty * px
        elif instr == "SELL_SHORT":
            avg = (short_q * avg + qty * px) / (short_q + qty) if short_q + qty else 0.0
            short_q += qty
            acct["cash"] += qty * px
        elif instr == "BUY_TO_COVER":
            short_q -= qty
            acct["cash"] -= qty * px
        else:
            raise ValueError(f"unknown instruction {instr}")
        acct["positions"][sym] = self._position(sym, long=long_q, short=short_q,
                                                avg=avg if (long_q or short_q) else 0.0)

    def _account_payload(self, acct: dict[str, Any]) -> dict[str, Any]:
        positions = [p for p in acct["positions"].values()
                     if p["longQuantity"] or p["shortQuantity"]]
        mv = sum(p["marketValue"] for p in positions)
        # Deliberately NO buyingPower and NO equity: this CASH account has neither (facts 2026-12-18).
        return {"securitiesAccount": {
            "type": "CASH",
            "accountNumber": acct["number"],
            "roundTrips": 0, "isDayTrader": False, "isClosingOnlyRestricted": False,
            "currentBalances": {
                "cashBalance": round(acct["cash"], 2),
                "cashAvailableForTrading": round(acct["cash"], 2),
                "liquidationValue": round(acct["cash"] + mv, 2),
            },
            "positions": positions,
        }}

    def _mint_order(self, hash_value: str, body: dict[str, Any]) -> str:
        self._order_seq += 1
        oid = str(1000 + self._order_seq)
        leg = body["orderLegCollection"][0]
        qty = int(leg["quantity"])
        self.orders[oid] = {
            "orderId": oid,
            "status": "WORKING",
            "enteredTime": _fmt(self._now),
            "filledQuantity": 0,
            "remainingQuantity": qty,
            "price": body.get("price"),
            "stopPrice": body.get("stopPrice"),
            "orderType": body.get("orderType"),
            "duration": body.get("duration"),
            "session": body.get("session"),
            "orderStrategyType": body.get("orderStrategyType"),
            "orderLegCollection": [{
                "instruction": str(leg["instruction"]).upper(),
                "quantity": qty,
                "instrument": {"symbol": str(leg["instrument"]["symbol"]), "assetType": "EQUITY"},
            }],
            "orderActivityCollection": [],
            "_hash": hash_value,          # test-only bookkeeping; the adapter never reads underscores
        }
        return oid

    @staticmethod
    def _public(order: dict[str, Any]) -> dict[str, Any]:
        return {k: v for k, v in order.items() if not k.startswith("_")}

    def _check_auth(self, request: httpx.Request) -> httpx.Response | None:
        if self._force_401:
            self._force_401 = False
            return httpx.Response(401, json={"error": "token_expired"})
        token = request.headers.get("Authorization", "").removeprefix("Bearer ")
        if self._valid_access is None or token != self._valid_access:
            return httpx.Response(401, json={"error": "invalid_token"})
        return None

    def _handler(self, request: httpx.Request) -> httpx.Response:
        path = request.url.path
        method = request.method.upper()
        parts = [p for p in path.split("/") if p]

        if path == "/v1/oauth/token":
            self._token_posts += 1
            self.token_posts = self._token_posts
            self._valid_access = f"AT{self._token_posts}"
            return httpx.Response(200, json={
                "access_token": self._valid_access, "refresh_token": f"RT{self._token_posts}",
                "expires_in": 1800, "token_type": "Bearer"})

        auth_fail = self._check_auth(request)
        if auth_fail is not None:
            return auth_fail

        # /trader/v1/accounts/...
        if parts[:3] != ["trader", "v1", "accounts"]:
            return httpx.Response(404, json={"message": f"no such path {path}"})
        tail = parts[3:]

        if tail == ["accountNumbers"] and method == "GET":
            return httpx.Response(200, json=[{"accountNumber": a["number"], "hashValue": a["hash"]}
                                             for a in self.accounts.values()])

        if len(tail) == 1:                                   # /accounts/{hash}
            acct = self.accounts.get(tail[0])
            if acct is None:
                return httpx.Response(404, json={"message": "account not found"})
            if method == "GET":
                return httpx.Response(200, json=self._account_payload(acct))
            return httpx.Response(405, json={"message": "method not allowed"})

        if len(tail) == 2 and tail[1] == "orders":           # /accounts/{hash}/orders
            hash_value = tail[0]
            if hash_value not in self.accounts:
                return httpx.Response(404, json={"message": "account not found"})
            if method == "GET":
                return httpx.Response(200, json=[self._public(o) for o in self.orders.values()
                                                 if o["_hash"] == hash_value])
            if method == "POST":
                return self._handle_post(hash_value, request)
            return httpx.Response(405, json={"message": "method not allowed"})

        if len(tail) == 2 and tail[1] == "previewOrder":     # /accounts/{hash}/previewOrder (third-party lead)
            if tail[0] not in self.accounts:
                return httpx.Response(404, json={"message": "account not found"})
            if method != "POST":
                return httpx.Response(405, json={"message": "method not allowed"})
            self.previews += 1
            if self.preview_answer is not None:
                code, body = self.preview_answer
                return httpx.Response(code, json=body)
            self.last_preview_body = json.loads(request.content)
            return httpx.Response(200, json={"orderValidationResult": {"rejects": [], "warns": []}})

        if len(tail) == 3 and tail[1] == "orders":           # /accounts/{hash}/orders/{id}
            hash_value, oid = tail[0], tail[2]
            o = self.orders.get(oid)
            if o is None or o["_hash"] != hash_value:
                return httpx.Response(404, json={"message": "order not found"})
            if method == "GET":
                return httpx.Response(200, json=self._public(o))
            if method == "DELETE":
                return self._handle_delete(o)
            return httpx.Response(405, json={"message": "method not allowed"})

        return httpx.Response(404, json={"message": f"no such path {path}"})

    def _handle_post(self, hash_value: str, request: httpx.Request) -> httpx.Response:
        self.posts += 1
        kind, kw = self._post_outcomes.popleft() if self._post_outcomes else ("accept", {})
        if kind == "reject":
            return httpx.Response(kw.get("status", 400),
                                  json={"message": kw.get("message", "order rejected by Schwab")})
        if kind == "http5xx":
            return httpx.Response(kw.get("status", 503), json={"message": "service unavailable"})
        if kind == "timeout_nothing":
            raise httpx.ConnectTimeout("POST timed out; nothing landed", request=request)
        body = json.loads(request.content)
        oid = self._mint_order(hash_value, body)
        if kind == "timeout_landed":
            raise httpx.ConnectTimeout("POST timed out; order landed", request=request)
        return httpx.Response(201, headers={
            "Location": f"{BASE}/trader/v1/accounts/{hash_value}/orders/{oid}"})

    def _handle_delete(self, o: dict[str, Any]) -> httpx.Response:
        self.deletes += 1
        if o["status"] in _TERMINAL:
            return httpx.Response(400, json={"message": f"order already {o['status']}"})
        if o.pop("_cancel_loses_race", False):
            # a fill wins the race: the remaining quantity fills, then the cancel is refused.
            remaining = int(o["remainingQuantity"])
            if remaining > 0:
                self.fill(o["orderId"], remaining, o.get("price"))
            return httpx.Response(400, json={"message": "order already filled"})
        o["status"] = "CANCELED"
        return httpx.Response(200, json={"message": "cancel accepted"})


def connected_broker(fake: FakeSchwab, last4: str, *, clock: Callable[[], datetime] | None = None,
                     secrets: FakeSecrets | None = None) -> SchwabBroker:
    """A SchwabBroker wired to ``fake`` (not yet connected). Auth and adapter share the fake."""
    clock = clock or fake.now
    store = secrets or FakeSecrets()
    auth = SchwabTokenManager(secret_get=store.get, secret_set=store.set, clock=clock,
                              client=fake.client())
    return SchwabBroker("schwab_test", last4, clock=clock, auth=auth, client=fake.client())
