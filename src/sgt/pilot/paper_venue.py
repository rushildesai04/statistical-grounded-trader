"""Alpaca PAPER venue for the real-money Pilot (2026-12-18, owner brief #68 W4).

Wraps ``sgt.brokers.alpaca.AlpacaBroker(paper=True)`` so the SAME ``Pilot`` + ``book_real``
that target Schwab can be rehearsed against Alpaca's paper endpoint: real order objects,
the broker's simulated fills. This class only ADDS the read shapes the Pilot's ``Broker``
protocol needs on top of the adapter (``order_snapshot`` / ``order_snapshots`` /
``signed_positions`` and a synchronous ``lookup`` for ``adapter_lookup``); every write
(``submit`` / ``cancel``) is delegated to the adapter unchanged, so its timeouts, bounded
retries and client-order-id idempotency are preserved.

Fail closed: construction refuses anything but the paper adapter whose base URL HOST is
exactly ``paper-api.alpaca.markets`` (parsed with urllib, never matched as a substring), so
a live key or a live / look-alike URL can never reach this class before any request is made.
"""
from __future__ import annotations

import logging
import math
from typing import Any
from urllib.parse import urlparse

import httpx

from sgt.brokers.alpaca import AlpacaBroker
from sgt.core.types import OrderAck, OrderIntent

log = logging.getLogger(__name__)

PAPER_HOST = "paper-api.alpaca.markets"
PILOT_PREFIX = "pilot:"
_SNAPSHOT_LIMIT = 100          # order_snapshots reads at most this many recent orders in one request
_COUNT_LIMIT = 500             # count_orders scans at most this many recent orders in one request


class NotThePaperVenue(ValueError):
    """The adapter handed to ``AlpacaPaperVenue`` is not the Alpaca PAPER endpoint."""


class AlpacaPaperVenue:
    """Implements ``sgt.pilot.executor.Broker`` on top of an Alpaca PAPER adapter."""

    def __init__(self, adapter: AlpacaBroker) -> None:
        if not isinstance(adapter, AlpacaBroker):
            raise NotThePaperVenue(f"expected AlpacaBroker, got {type(adapter).__name__}")
        # paper flag AND paper host, both required; neither alone is trusted.
        if not (getattr(adapter, "is_paper", False) and getattr(adapter, "paper", False)):
            raise NotThePaperVenue("refused: the adapter is not paper=True")
        host = urlparse(getattr(adapter, "_base_url", "") or "").hostname
        if host != PAPER_HOST:
            raise NotThePaperVenue(f"refused: base URL host {host!r} is not {PAPER_HOST!r}")
        self._alpaca = adapter
        self.account_id = adapter.account_id

    # ------------------------------------------------------------------ writes (delegated)
    async def submit(self, intent: OrderIntent) -> OrderAck:
        return await self._alpaca.submit(intent)

    async def cancel(self, client_order_id: str) -> OrderAck:
        return await self._alpaca.cancel(client_order_id)

    # ------------------------------------------------------------------ broker truth (reads)
    async def order_snapshot(self, broker_order_id: str, cid: str) -> tuple[OrderAck, int, float | None]:
        """One order by its broker id -> (ack, cumulative filled qty, average fill price or None)."""
        resp = await self._alpaca._request("GET", f"/v2/orders/{broker_order_id}", retry=True)
        self._alpaca._raise_for_status(resp, "order_snapshot")
        return self._snap(resp.json())

    async def order_snapshots(self) -> dict[str, tuple[OrderAck, int, float | None]]:
        """The pilot's recent orders in one request, keyed by broker order id."""
        resp = await self._alpaca._request(
            "GET", "/v2/orders", retry=True,
            params={"status": "all", "limit": _SNAPSHOT_LIMIT, "nested": "false"})
        self._alpaca._raise_for_status(resp, "order_snapshots")
        out: dict[str, tuple[OrderAck, int, float | None]] = {}
        for o in self._as_list(resp.json()):
            if not str(o.get("client_order_id", "")).startswith(PILOT_PREFIX):
                continue
            ack, cum, avg = self._snap(o)
            if ack.broker_order_id:
                out[ack.broker_order_id] = (ack, cum, avg)
        return out

    async def working_orders(self) -> list[str]:
        """The long rehearsal's orders (ids starting ``lp:``) that the broker still shows as open."""
        resp = await self._alpaca._request("GET", "/v2/orders", retry=True,
                                           params={"status": "open", "limit": _COUNT_LIMIT, "nested": "false"})
        self._alpaca._raise_for_status(resp, "working_orders")
        body = resp.json()
        if not isinstance(body, list):
            raise ValueError("open orders: the answer is not a list")
        return sorted(str(o.get("client_order_id")) for o in body
                      if isinstance(o, dict) and str(o.get("client_order_id", "")).startswith("lp:"))

    async def signed_positions(self) -> dict[str, int]:
        """Every account position as a signed share count (long > 0, short < 0)."""
        resp = await self._alpaca._request("GET", "/v2/positions", retry=True)
        self._alpaca._raise_for_status(resp, "signed_positions")
        out: dict[str, int] = {}
        for p in self._as_list(resp.json()):
            try:
                sym, qty = str(p["symbol"]), int(float(p["qty"]))
            except (KeyError, TypeError, ValueError):
                continue                                   # broker bytes are hostile: skip, never crash
            if sym:
                out[sym] = qty
        return out

    async def count_orders(self, cid: str) -> int:
        """How many orders the broker holds for one client order id (0 or 1; Alpaca enforces uniqueness)."""
        resp = await self._alpaca._request(
            "GET", "/v2/orders", retry=True,
            params={"status": "all", "limit": _COUNT_LIMIT, "nested": "false"})
        self._alpaca._raise_for_status(resp, "count_orders")
        return sum(1 for o in self._as_list(resp.json()) if str(o.get("client_order_id", "")) == cid)

    def lookup(self, cid: str) -> tuple[str, str | None, dict[str, Any]] | None:
        """Synchronous broker-truth lookup for ``Pilot(adapter_lookup=...)`` (``_sync_one`` calls it unawaited).

        Returns, matching the tuple shape ``_sync_one`` expects:
        - ``(cid, broker_order_id, {})`` when the order IS at the broker (resolve to 'working');
        - ``None`` when the broker confirms it is absent (HTTP 404 -> let it expire after the grace window);
        - ``(cid, None, {})`` when the outcome cannot be confirmed (transport / non-404 error) so the Pilot
          keeps the budget held ('outcome unknown'), never expiring an order we failed to disprove (fail closed).

        A short-lived synchronous client is used (the adapter's own async client cannot run inside the already
        running event loop); it carries the adapter's credentials, base URL and timeout."""
        try:
            with httpx.Client(base_url=self._alpaca._base_url, headers=self._alpaca._headers,
                              timeout=httpx.Timeout(self._alpaca._timeout)) as c:
                resp = c.get("/v2/orders:by_client_order_id", params={"client_order_id": cid})
        except httpx.HTTPError as exc:
            log.warning("paper venue lookup transport error for %s: %s", cid, type(exc).__name__)
            return (cid, None, {})
        if resp.status_code == 404:
            return None
        if resp.status_code >= 400:
            log.warning("paper venue lookup HTTP %s for %s", resp.status_code, cid)
            return (cid, None, {})
        try:
            oid = str(resp.json().get("id", "")) or None
        except ValueError:
            return (cid, None, {})
        return (cid, oid, {})

    # ------------------------------------------------------------------ mapping helpers
    def _snap(self, o: dict[str, Any]) -> tuple[OrderAck, int, float | None]:
        ack = self._alpaca._ack_from_order(o)              # reuse the adapter's status mapping (hostile bytes)
        try:
            cum = int(float(o.get("filled_qty", 0) or 0))
        except (TypeError, ValueError):
            cum = 0
        raw = o.get("filled_avg_price")
        try:
            avg = float(raw) if raw not in (None, "") else None
        except (TypeError, ValueError):
            avg = None
        if avg is not None and (not math.isfinite(avg) or avg <= 0):
            avg = None
        return ack, max(cum, 0), avg

    @staticmethod
    def _as_list(body: Any) -> list[dict[str, Any]]:
        return [o for o in body if isinstance(o, dict)] if isinstance(body, list) else []
