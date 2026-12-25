"""Webull's SIMULATED environment as a venue for the long rehearsal (owner 2026-12-25: longs switchable to Webull).

Same shape as ``sgt.pilot.paper_venue.AlpacaPaperVenue``: writes go through the signed client unchanged (its
timeouts, write spacing and local order validation are kept); this class adds the reads the rehearsal needs.

Fail closed:
- construction refuses any client that is not the sandbox host with ``orders="sandbox"``, so a production key or a
  live order mode can never reach this class;
- the account is the ONE simulated account of class ``INDIVIDUAL_CASH`` (a cash account cannot borrow to short);
  none or several = refused;
- only a plain long order is built (BUY / SELL, limit, day, regular session); a short flag is refused here.

[VERIFY] the ANSWER SHAPES of place / order detail / positions. They are not in Webull's public pages and the test
host refuses orders outside trading hours (observed 2026-12-25, a holiday), so they have not been seen yet. Until
they are, every read is strict: an answer this class does not understand is never read as "filled" or as "no
position". An order it cannot understand stays open, and a position list it cannot read raises.

The rehearsal's order ids hold ``:`` and are longer than Webull allows (32 of ``[0-9A-Za-z_-]``), so each is sent
under a fixed digest of itself: the same id always maps to the same Webull id, which is what keeps a resend from
creating a second order.
"""
from __future__ import annotations

import hashlib
import logging
import math
from typing import Any

from sgt.brokers.webull_client import SANDBOX_HOST, WebullClient, stock_order
from sgt.core.interfaces import BrokerError, BrokerRejectedError
from sgt.core.types import OrderAck, OrderIntent, OrderStatus, OrderType, Side, TimeInForce
from sgt.ops.store import utcnow

log = logging.getLogger(__name__)

ACCOUNT_CLASS = "INDIVIDUAL_CASH"
_STATUS = {"FILLED": OrderStatus.FILLED, "CANCELLED": OrderStatus.CANCELED, "CANCELED": OrderStatus.CANCELED,
           "FAILED": OrderStatus.REJECTED, "REJECTED": OrderStatus.REJECTED, "EXPIRED": OrderStatus.EXPIRED,
           "PARTIAL_FILLED": OrderStatus.PARTIALLY_FILLED, "PARTIALLY_FILLED": OrderStatus.PARTIALLY_FILLED}
_STATUS_KEYS, _QTY_KEYS = ("status", "order_status"), ("filled_quantity", "filled_qty")
_AVG_KEYS = ("filled_price", "avg_filled_price", "average_filled_price")
_POS_QTY_KEYS = ("quantity", "qty", "position")


class NotTheSimulatedVenue(ValueError):
    """The client handed to ``WebullPaperVenue`` is not Webull's simulated environment."""


def webull_id(cid: str) -> str:
    """The id an order is sent under: fixed for a given rehearsal id, inside Webull's 32-character limit."""
    return "lp" + hashlib.sha256(cid.encode()).hexdigest()[:30]


class WebullPaperVenue:
    def __init__(self, client: WebullClient, account_id: str) -> None:
        if not isinstance(client, WebullClient):
            raise NotTheSimulatedVenue(f"expected WebullClient, got {type(client).__name__}")
        if not (client.sandbox is True and getattr(client, "_host", None) == SANDBOX_HOST and client.orders == "sandbox"):
            raise NotTheSimulatedVenue("refused: the client is not the sandbox host with orders='sandbox'")
        if not account_id or not isinstance(account_id, str):
            raise NotTheSimulatedVenue("refused: no account id")
        self._c, self.account_id = client, account_id

    @classmethod
    async def open(cls, client: WebullClient) -> "WebullPaperVenue":
        """The venue on the one simulated cash account. Raises when the account list does not hold exactly one."""
        accounts = await client.accounts()
        mine = [a for a in accounts if isinstance(a, dict) and a.get("account_class") == ACCOUNT_CLASS
                and isinstance(a.get("account_id"), str) and a["account_id"]] if isinstance(accounts, list) else []
        if len(mine) != 1:
            raise NotTheSimulatedVenue(f"refused: {len(mine)} simulated accounts of class {ACCOUNT_CLASS}, need exactly 1")
        return cls(client, mine[0]["account_id"])

    async def close(self) -> None:
        await self._c.close()

    # ------------------------------------------------------------------ writes
    async def submit(self, intent: OrderIntent) -> OrderAck:
        if intent.short or intent.order_type is not OrderType.LIMIT or intent.tif is not TimeInForce.DAY \
                or intent.extended_hours or intent.limit_price is None or intent.account_id != self.account_id:
            raise BrokerRejectedError("webull venue refused locally: only a plain long limit day order for its own account")
        order = stock_order(client_order_id=webull_id(intent.client_order_id), symbol=intent.symbol,
                            side="BUY" if intent.side is Side.BUY else "SELL", quantity=str(int(intent.qty)),
                            order_type="LIMIT", limit_price=f"{float(intent.limit_price):.2f}")
        await self._c.place(self.account_id, order)            # an error raises; the answer's shape is not relied on
        return OrderAck(client_order_id=intent.client_order_id, broker_order_id=order["client_order_id"],
                        status=OrderStatus.WORKING, ts=utcnow(), message="accepted", symbol=intent.symbol,
                        side=intent.side, remaining_qty=int(intent.qty))

    async def cancel(self, client_order_id: str) -> OrderAck:
        wid = webull_id(client_order_id)
        await self._c.cancel(self.account_id, wid)
        return OrderAck(client_order_id=client_order_id, broker_order_id=wid, status=OrderStatus.WORKING, ts=utcnow(),
                        message="cancel requested")

    # ------------------------------------------------------------------ reads
    async def lookup(self, cid: str) -> tuple[str, str | None, dict[str, Any]] | None:
        """Is the order at Webull? ``(cid, id, {})`` when its detail is served. Anything else answers "not
        confirmed" (``(cid, None, {})``), never "absent": which refusal means "no such order" has not been
        observed yet [VERIFY], and an order that cannot be disproved must stay open."""
        wid = webull_id(cid)
        try:
            leg = _leg(await self._c.order(self.account_id, wid), wid)
        except BrokerError as exc:
            log.warning("webull venue lookup for %s: not confirmed (%s)", cid, type(exc).__name__)
            return (cid, None, {})
        return (cid, wid, {}) if leg is not None else (cid, None, {})

    async def order_snapshot(self, broker_order_id: str, cid: str) -> tuple[OrderAck, int, float | None]:
        """One order -> (ack, cumulative filled quantity, average fill price or None)."""
        wid = webull_id(cid)
        leg = _leg(await self._c.order(self.account_id, wid), wid)
        status, cum, avg, note = OrderStatus.WORKING, 0, None, "answer not understood: kept open"
        if leg is not None:
            word = next((str(leg[k]).upper() for k in _STATUS_KEYS if isinstance(leg.get(k), str)), "")
            status, note = _STATUS.get(word, OrderStatus.WORKING), (word or "no status field")[:60]
            cum, avg = _whole(_first(leg, _QTY_KEYS)), _price(_first(leg, _AVG_KEYS))
            if status in (OrderStatus.FILLED, OrderStatus.PARTIALLY_FILLED) and not (cum and avg):
                # "filled" with no readable quantity and price is not booked and not closed: reconciliation decides
                status, note = OrderStatus.WORKING, f"{word} without a readable quantity and price: kept open"
        return (OrderAck(client_order_id=cid, broker_order_id=wid, status=status, ts=utcnow(), message=note), cum, avg)

    async def signed_positions(self) -> dict[str, int]:
        """Every position of the account as a signed share count. An item that cannot be read raises: an unreadable
        list must never be taken for an empty account."""
        body = await self._c.positions(self.account_id)
        if isinstance(body, dict):
            body = next((body[k] for k in ("data", "positions", "holdings") if isinstance(body.get(k), list)), None)
        if not isinstance(body, list):
            raise BrokerError("webull positions: the answer is not a list")
        out: dict[str, int] = {}
        for p in body:
            sym = p.get("symbol") if isinstance(p, dict) else None
            qty = _first(p, _POS_QTY_KEYS) if isinstance(p, dict) else None
            try:
                n = float(qty)
            except (TypeError, ValueError):
                n = math.nan
            if not isinstance(sym, str) or not sym or not math.isfinite(n) or n != int(n):
                raise BrokerError("webull positions: an item has no readable symbol and whole share quantity")
            out[sym] = out.get(sym, 0) + int(n)
        return out


def _leg(body: Any, wid: str) -> dict[str, Any] | None:
    """The part of an order-detail answer that describes ``wid``: the answer itself or one item of its list."""
    if not isinstance(body, dict):
        return None
    for k in ("orders", "items"):
        for item in body.get(k) or [] if isinstance(body.get(k), list) else []:
            if isinstance(item, dict) and item.get("client_order_id", body.get("client_order_id")) == wid:
                return item
    return body if body.get("client_order_id") == wid else None


def _first(d: dict[str, Any], keys: tuple[str, ...]) -> Any:
    return next((d[k] for k in keys if d.get(k) not in (None, "")), None)


def _whole(v: Any) -> int:
    try:
        n = float(v)
    except (TypeError, ValueError):
        return 0
    return int(n) if math.isfinite(n) and n > 0 else 0


def _price(v: Any) -> float | None:
    try:
        p = float(v)
    except (TypeError, ValueError):
        return None
    return p if math.isfinite(p) and p > 0 else None
