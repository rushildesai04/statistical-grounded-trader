"""IBKR PAPER venue for the paper rehearsals (2026-12-25, owner brief of that day: offline preparation).

Sits on ``sgt.brokers.ibkr.IBKRBroker`` (the existing adapter over a locally running IB Gateway / TWS) and adds what
a rehearsal needs from a venue: broker-truth reads across every client id, an honest acknowledgement, and the short
side behind explicit checks. NEVER exercised against a gateway: everything here is tested against an in-process
stand-in, so each IBKR behaviour below is an assumption until the venue confirms it.

What IBKR's own documentation says (read 2026-12-25, interactivebrokers.com/docs/tws-api):
- "the user must manually enter their username and password into a login window. For security reasons, a headless
  session of TWS or IBGW without a GUI is not supported." With auto-restart it "can potentially run from Sunday to
  Sunday without re-authenticating. After the nightly server reset on Saturday night it will be necessary to again
  enter security credentials." (Download TWS or IB Gateway) -> the gateway lives on a machine with a screen, and
  somebody signs in once a week.
- "It is not possible to login to multiple trading applications simultaneously with the same username."
- Orders "will always be bound to the client application (i.e. client Id) they were submitted from"; without the
  Master Client ID "only trades on the connected Client ID will be returning". (Open Orders; ClientId 0)
- "The IB Gateway is limited to only executions from the current trading day since midnight"; completed orders are
  "all orders for the given day". (Execution Details; Completed Orders) -> an order from an earlier day cannot be
  looked up; a missing order is therefore "not confirmed", never "absent".
- Error 404: "Shares for this order are not immediately available for short sale. The order will be held while we
  attempt to locate the shares." Error 426: "You are not able to enter short position with Cash Account". For most
  accounts the action is "only BUY or SELL" (error 303): a short sale is a SELL with no shares held.
- A paper account needs a regular account that "has been approved and funded"; paper "relies on more simulated
  technologies ... certain behavior such as order execution may vary". (TWS API Limitations)

So: a listed borrow is not a locate (the order can still be held, code 404); an accepted order is not a fill; and a
paper fill says nothing about live execution quality.

Fail closed: the venue refuses anything but a paper adapter on a known paper port whose gateway reports the account
among its own, and (assumption, not confirmed from the pages read) whose account id starts with "D" as IBKR paper
ids do. A wrong assumption here refuses a real paper account; it can never admit a live one.
"""
from __future__ import annotations

import asyncio
import logging
import math
from dataclasses import dataclass
from typing import Any, Callable

from sgt.brokers.ibkr import _PAPER_PORTS, IBKRBroker, _broker_id, rejection
from sgt.core.interfaces import BrokerRejectedError, BrokerUnavailableError
from sgt.core.types import OrderAck, OrderIntent, OrderStatus, OrderType, Side, TimeInForce
from sgt.ops.store import utcnow

log = logging.getLogger(__name__)

OWN_PREFIX = "lp:"
HELD_FOR_LOCATE = 404                      # the order is held, not transmitted, while IBKR looks for shares
_DONE = {"Filled", "Cancelled", "ApiCancelled"}
ACK_WAIT_S, ACK_POLL_S = 2.0, 0.05


class NotThePaperVenue(ValueError):
    """The adapter handed to ``IBKRPaperVenue`` is not provably an IBKR PAPER session."""


@dataclass(frozen=True)
class Borrow:
    """What the stock-loan list said (never a locate): shares listed, indicative fee in % a year."""
    avail: int
    fee: float | None


class IBKRPaperVenue:
    """``borrow(symbol)`` -> ``Borrow`` or None (no fact); ``restricted(symbol)`` -> True / False / None (not known);
    ``bid(symbol)`` -> the standing bid or None. All three are only consulted for a short sale, and the short side
    is off unless ``allow_short=True``."""

    def __init__(self, adapter: IBKRBroker, *, allow_short: bool = False,
                 borrow: Callable[[str], Borrow | None] | None = None,
                 restricted: Callable[[str], bool | None] | None = None,
                 bid: Callable[[str], float | None] | None = None, ack_wait_s: float = ACK_WAIT_S) -> None:
        if not isinstance(adapter, IBKRBroker):
            raise NotThePaperVenue(f"expected IBKRBroker, got {type(adapter).__name__}")
        if not (adapter.is_paper is True and adapter._paper is True):
            raise NotThePaperVenue("refused: the adapter is not paper=True")
        if adapter._port not in _PAPER_PORTS:
            raise NotThePaperVenue(f"refused: port {adapter._port} is not a known paper port")
        if not str(adapter._ib_account).upper().startswith("D"):
            raise NotThePaperVenue("refused: the account id does not look like an IBKR paper account")
        self._a, self.account_id = adapter, adapter.account_id
        self._allow_short, self._borrow, self._restricted, self._bid = allow_short, borrow, restricted, bid
        self._ack_wait = ack_wait_s

    @classmethod
    async def open(cls, adapter: IBKRBroker, **kw: Any) -> "IBKRPaperVenue":
        """Connect and require the gateway itself to list the account (a live session on an odd port is refused)."""
        venue = cls(adapter, **kw)
        await adapter.connect()
        listed = getattr(adapter._client(), "managedAccounts", None)
        accounts = list(listed()) if callable(listed) else []
        if adapter._ib_account not in accounts or any(not str(a).upper().startswith("D") for a in accounts):
            await adapter.close()
            raise NotThePaperVenue("refused: the gateway does not report exactly paper accounts including ours")
        return venue

    async def close(self) -> None:
        await self._a.close()

    # ------------------------------------------------------------------ reads (broker truth)
    async def _find(self, cid: str) -> tuple[Any | None, bool]:
        """(the order's trade, is it among the open ones) from open orders of every client id, then today's
        completed orders."""
        for t in await self._a.open_trades_all():
            if t.order.orderRef == cid:
                return t, True
        ib = self._a._require_connected()
        for t in await self._a._bounded(ib.reqCompletedOrdersAsync(False), "completed orders"):
            if t.order.orderRef == cid:
                return t, False
        return None, False

    async def _executed(self, cid: str) -> tuple[int, float | None]:
        ib = self._a._require_connected()
        qty, cost = 0.0, 0.0
        for f in await self._a._bounded(ib.reqExecutionsAsync(), "executions"):
            if str(f.execution.orderRef or "") == cid:
                qty += float(f.execution.shares)
                cost += float(f.execution.shares) * float(f.execution.price)
        return (_whole(qty), cost / qty) if qty > 0 and _whole(qty) else (0, None)

    async def lookup(self, cid: str) -> tuple[str, str | None, dict[str, Any]] | None:
        """``(cid, broker id, {})`` when the order is seen at IBKR; otherwise "not confirmed" (``(cid, None, {})``).
        Never "absent": only today's orders can be looked up, so a missing one cannot be disproved."""
        try:
            trade, _ = await self._find(cid)
        except BrokerUnavailableError as exc:
            log.warning("ibkr venue lookup for %s: not confirmed (%s)", cid, type(exc).__name__)
            return (cid, None, {})
        bid = _broker_id(trade.order) if trade is not None else ""
        return (cid, bid or None, {})

    async def order_snapshot(self, broker_order_id: str, cid: str) -> tuple[OrderAck, int, float | None]:
        """One order -> (ack, cumulative filled quantity, average fill price or None). An order that is not visible,
        or whose numbers cannot be read, stays open: reconciliation against positions decides, never a guess."""
        trade, is_open = await self._find(cid)
        if trade is None:
            cum, avg = await self._executed(cid)
            note = "executions seen, order state not visible: kept open" if cum else "not visible at the broker: kept open"
            return self._ack(cid, broker_order_id, OrderStatus.PARTIALLY_FILLED if cum else OrderStatus.WORKING, note), cum, avg
        st = trade.orderStatus
        word = str(getattr(st, "status", ""))
        cum, avg = _whole(getattr(st, "filled", 0)), _price(getattr(st, "avgFillPrice", None))
        if cum and avg is None:
            seen, mean = await self._executed(cid)
            avg = mean if seen == cum else None
        bid = _broker_id(trade.order) or broker_order_id
        refused = rejection(trade)
        if word == "Filled":
            if not (cum and avg):
                return self._ack(cid, bid, OrderStatus.WORKING, "Filled without a readable quantity and price: kept open"), 0, None
            return self._ack(cid, bid, OrderStatus.FILLED, "Filled"), cum, avg
        if word in _DONE or (word == "Inactive" and refused is not None) or (refused is not None and not is_open):
            if refused is not None:
                text = f"refused by the broker (code {getattr(refused, 'errorCode', 0)}): {getattr(refused, 'message', '')}"
                return self._ack(cid, bid, OrderStatus.REJECTED, text[:200]), cum, avg if cum else None
            return self._ack(cid, bid, OrderStatus.CANCELED, word), cum, avg if cum else None
        note = word or "no status"
        if _held(trade):
            note = "held by the broker while it looks for shares: not transmitted"
        elif word == "Inactive":
            note = "inactive at the broker with no refusal recorded: kept open"
        status = OrderStatus.PARTIALLY_FILLED if cum and avg else OrderStatus.WORKING
        return self._ack(cid, bid, status, note), (cum if avg else 0), avg

    async def working_orders(self) -> list[str]:
        """Our orders (ids starting ``lp:``) IBKR still shows as open, under any client id. Raises when the list
        cannot be read: an unreadable list is never "nothing is working"."""
        return sorted(str(t.order.orderRef) for t in await self._a.open_trades_all()
                      if str(t.order.orderRef or "").startswith(OWN_PREFIX)
                      and str(getattr(t.orderStatus, "status", "")) not in _DONE)

    async def signed_positions(self) -> dict[str, int]:
        """Every stock position of OUR account as a signed whole share count (short < 0). A position that is not a
        whole number raises: it is never rounded into agreement with the ledger."""
        ib = self._a._require_connected()
        out: dict[str, int] = {}
        for p in await self._a._bounded(ib.reqPositionsAsync(), "positions"):
            if getattr(p, "account", None) != self._a._ib_account or getattr(p.contract, "secType", "STK") != "STK":
                continue
            raw = float(p.position)
            if not math.isfinite(raw) or raw != int(raw):
                raise ValueError("a position at the broker is not a whole number of shares")
            if int(raw):
                out[str(p.contract.symbol)] = out.get(str(p.contract.symbol), 0) + int(raw)
        return out

    # ------------------------------------------------------------------ writes
    async def submit(self, intent: OrderIntent) -> OrderAck:
        if intent.order_type is not OrderType.LIMIT or intent.tif is not TimeInForce.DAY or intent.extended_hours \
                or intent.limit_price is None or intent.account_id != self.account_id:
            raise BrokerRejectedError("ibkr venue refused locally: only a limit day order for its own account")
        self._a._require_connected()
        prior, _ = await self._find(intent.client_order_id)
        if prior is not None:                                # already at the broker (any client id): never twice
            return self._from_trade(intent, prior, "already at the broker")
        held = (await self.signed_positions()).get(intent.symbol, 0)
        working = [t for t in await self._a.open_trades_all() if t.contract.symbol == intent.symbol
                   and str(getattr(t.orderStatus, "status", "")) not in _DONE]
        if intent.short:
            self._short_rules(intent, held, working)
        elif intent.side is Side.SELL:
            selling = sum(_whole(getattr(t.orderStatus, "remaining", 0)) for t in working
                          if str(t.order.action).upper().startswith("S"))
            if intent.qty > held - selling:
                raise BrokerRejectedError(f"long only: SELL {intent.qty} exceeds the shares held and not already "
                                          f"being sold ({held - selling})")
        elif held < 0:
            raise BrokerRejectedError("a plain BUY on a symbol held short is refused: covering is a short-side order")
        contract = self._a._factory().Stock(intent.symbol, "SMART", "USD")
        trade = self._a._client().placeOrder(contract, self._a._build_order(intent))
        return await self._acknowledged(intent, trade)

    def _short_rules(self, intent: OrderIntent, held: int, working: list[Any]) -> None:
        """Local refusals for the short side. Passing them is not a locate: IBKR can still hold the order (404)."""
        if not self._allow_short:
            raise BrokerRejectedError("the short side is not enabled at this venue")
        if intent.side is Side.BUY:                          # buy to cover: never past flat
            covering = sum(_whole(getattr(t.orderStatus, "remaining", 0)) for t in working
                           if str(t.order.action).upper().startswith("B"))
            if intent.qty > -held - covering:
                raise BrokerRejectedError(f"cover cap: BUY {intent.qty} exceeds the short position not already "
                                          f"being covered ({max(-held - covering, 0)})")
            return
        if held > 0:
            raise BrokerRejectedError("short sale refused: the account holds this symbol long")
        fact = self._borrow(intent.symbol) if self._borrow else None
        if fact is None:
            raise BrokerRejectedError("short sale refused: no stock-loan fact for this symbol")
        if fact.avail < intent.qty:
            raise BrokerRejectedError(f"short sale refused: {fact.avail} shares listed, {intent.qty} wanted")
        state = self._restricted(intent.symbol) if self._restricted else None
        if state is None:
            raise BrokerRejectedError("short sale refused: the short-sale restriction state is not known")
        if state:
            best = self._bid(intent.symbol) if self._bid else None
            if best is None or not math.isfinite(best) or best <= 0 or float(intent.limit_price) <= best:
                raise BrokerRejectedError("short sale refused: under the short-sale restriction the limit must be "
                                          "above a known bid")

    async def _acknowledged(self, intent: OrderIntent, trade: Any) -> OrderAck:
        """Wait a bounded moment for IBKR's first word. ``placeOrder`` only writes to a socket; the refusal (and its
        reason, which exists in this session only) arrives afterwards."""
        waited = 0.0
        while True:
            refused = rejection(trade)
            if refused is not None:
                raise BrokerRejectedError(f"IBKR refused the order (code {getattr(refused, 'errorCode', 0)}): "
                                          f"{str(getattr(refused, 'message', ''))[:160]}")
            word = str(getattr(trade.orderStatus, "status", ""))
            if _held(trade):
                return self._from_trade(intent, trade, "held by the broker while it looks for shares: not transmitted")
            if word not in ("PendingSubmit", "ApiPending", ""):
                return self._from_trade(intent, trade, f"acknowledged: {word}")
            if waited >= self._ack_wait:
                return self._from_trade(intent, trade, f"sent: no acknowledgement within {self._ack_wait:g} s")
            if not self._a._client().isConnected():
                raise BrokerUnavailableError("connection lost before the order was acknowledged: outcome unknown")
            await asyncio.sleep(ACK_POLL_S)
            waited += ACK_POLL_S

    async def cancel(self, client_order_id: str) -> OrderAck:
        """Ask for a cancel. The answer is "requested", never "canceled": a fill can still win the race, and only
        the next snapshot says which. An order sent under another client id cannot be canceled from here."""
        trade, is_open = await self._find(client_order_id)
        if trade is None or not is_open:
            return self._ack(client_order_id, "", OrderStatus.WORKING, "no open order seen: nothing requested")
        ours = getattr(self._a._client(), "client", None)
        mine, theirs = getattr(ours, "clientId", None), getattr(trade.order, "clientId", None)
        if mine is not None and theirs is not None and mine != theirs:
            return self._ack(client_order_id, _broker_id(trade.order), OrderStatus.WORKING,
                             "sent under another client id: cannot be canceled from this session")
        self._a._client().cancelOrder(trade.order)
        return self._ack(client_order_id, _broker_id(trade.order), OrderStatus.WORKING, "cancel requested")

    # ------------------------------------------------------------------ mapping
    def _ack(self, cid: str, bid: str, status: OrderStatus, note: str) -> OrderAck:
        return OrderAck(client_order_id=cid, broker_order_id=bid, status=status, ts=utcnow(), message=note)

    def _from_trade(self, intent: OrderIntent, trade: Any, note: str) -> OrderAck:
        """A submit answer is never terminal: fills and closes are booked from a snapshot only."""
        return OrderAck(client_order_id=intent.client_order_id, broker_order_id=_broker_id(trade.order),
                        status=OrderStatus.WORKING, ts=utcnow(), message=note, symbol=intent.symbol, side=intent.side,
                        remaining_qty=int(intent.qty))


def _held(trade: Any) -> bool:
    return any((getattr(e, "errorCode", 0) or 0) == HELD_FOR_LOCATE for e in getattr(trade, "log", None) or []) \
        and str(getattr(trade.orderStatus, "status", "")) in ("ValidationError", "PreSubmitted", "PendingSubmit")


def _whole(v: Any) -> int:
    """A whole, non-negative share count, else 0 (a fraction is never truncated into a number)."""
    if isinstance(v, bool):
        return 0
    try:
        x = float(v)
    except (TypeError, ValueError):
        return 0
    return int(x) if math.isfinite(x) and x >= 0 and x == int(x) else 0


def _price(v: Any) -> float | None:
    try:
        x = float(v)
    except (TypeError, ValueError):
        return None
    return x if math.isfinite(x) and x > 0 else None
