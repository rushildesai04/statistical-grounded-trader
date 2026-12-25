"""IBKR paper venue: offline lifecycle tests against an in-process stand-in for ``ib_async.IB`` (2026-12-25).

The stand-in follows ib_async 2.1.0 as read from its source: ``placeOrder`` returns at once with ``PendingSubmit``;
the broker's first word arrives afterwards; a refusal sets the status to ``Cancelled`` and logs the error code; a
warning that leaves the order live (404: held while shares are located) logs under ``ValidationError``; another client
id's orders are only seen through the all-clients request. These show TESTED behaviour of our own code. What IBKR's
paper environment really does is not established by any of them."""
from __future__ import annotations

import asyncio
from datetime import datetime, timezone
from types import SimpleNamespace as NS

import pytest

from sgt.brokers.ibkr import IBKRBroker
from sgt.core.interfaces import BrokerRejectedError, BrokerUnavailableError
from sgt.core.types import OrderIntent, OrderStatus, OrderType, Side, TimeInForce
from sgt.pilot.ibkr_venue import Borrow, IBKRPaperVenue, NotThePaperVenue

T0 = datetime(2026, 12, 28, 14, 31, tzinfo=timezone.utc)
ACCT = "DU111"


class IB:
    """react: what the broker does after ``placeOrder`` returns ("ack", "silent", "drop", or an error code)."""

    def __init__(self, client_id=7):
        self.connected, self.accounts = False, [ACCT]
        self.client = NS(clientId=client_id)
        self.own: list[NS] = []            # this session's orders
        self.foreign: list[NS] = []        # open orders sent under another client id
        self.completed: list[NS] = []
        self.execs: list[NS] = []
        self.pos: list[NS] = []
        self.react: object = "ack"
        self.places, self.cancels, self.hang, self._perm = 0, [], False, 100

    @staticmethod
    def Stock(symbol, exchange, currency, **kw):
        return NS(symbol=symbol, secType="STK")

    @staticmethod
    def LimitOrder(action, qty, lmt, **kw):
        return NS(action=action, totalQuantity=qty, lmtPrice=lmt, orderRef=kw.get("orderRef", ""), permId=0, orderId=0,
                  clientId=None)

    async def connectAsync(self, host, port, clientId, **kw):
        self.connected = True

    def isConnected(self):
        return self.connected

    def disconnect(self):
        self.connected = False

    def managedAccounts(self):
        return list(self.accounts)

    def placeOrder(self, contract, order):
        self.places += 1
        self._perm += 1
        order.permId, order.clientId = self._perm, self.client.clientId
        trade = NS(contract=contract, order=order, log=[NS(time=T0, status="PendingSubmit", message="", errorCode=0)],
                   orderStatus=NS(status="PendingSubmit", filled=0.0, remaining=float(order.totalQuantity),
                                  avgFillPrice=0.0), advancedError="")
        self.own.append(trade)
        asyncio.get_running_loop().call_soon(self._reaction, trade)
        return trade

    def _reaction(self, t):
        if self.react == "ack":
            t.orderStatus.status = "Submitted"
        elif self.react == "drop":
            self.connected = False
        elif self.react == 404:
            t.orderStatus.status = "ValidationError"
            t.log.append(NS(time=T0, status="ValidationError", message="Warning 404: held while we locate", errorCode=404))
        elif isinstance(self.react, int):
            t.orderStatus.status = "Cancelled"
            t.log.append(NS(time=T0, status="Cancelled", message=f"Error {self.react}: order rejected",
                            errorCode=self.react))

    def cancelOrder(self, order):
        self.cancels.append(order.orderRef)

    def openTrades(self):
        return [t for t in self.own if t.orderStatus.status not in ("Filled", "Cancelled", "ApiCancelled", "Inactive")]

    async def _answer(self, value):
        if self.hang:
            await asyncio.sleep(3600)
        return value

    async def reqAllOpenOrdersAsync(self):
        return await self._answer(self.openTrades() + self.foreign)

    async def reqCompletedOrdersAsync(self, apiOnly):
        return await self._answer(self.completed + [t for t in self.own if t not in self.openTrades()])

    async def reqExecutionsAsync(self, execFilter=None):
        return await self._answer(self.execs)

    async def reqPositionsAsync(self):
        return await self._answer(self.pos)

    async def accountSummaryAsync(self, account=""):
        return []

    # arranging
    def hold(self, symbol, qty, account=ACCT):
        self.pos.append(NS(account=account, contract=NS(symbol=symbol, secType="STK"), position=qty, avgCost=1.0))

    def fill(self, trade, qty, px):
        st = trade.orderStatus
        st.filled, st.remaining, st.avgFillPrice = float(qty), float(trade.order.totalQuantity - qty), px
        st.status = "Filled" if st.remaining == 0 else "Submitted"

    def exec_(self, cid, shares, px):
        self.execs.append(NS(execution=NS(orderRef=cid, shares=shares, price=px, execId=f"e{len(self.execs)}",
                                          permId=1, orderId=1, side="BOT", time=T0), contract=NS(symbol="AAA")))

    def other_client(self, cid, symbol="AAA", action="BUY", qty=10):
        t = NS(contract=NS(symbol=symbol, secType="STK"), log=[], advancedError="",
               order=NS(action=action, totalQuantity=qty, orderRef=cid, permId=900 + len(self.foreign), orderId=0,
                        clientId=99),
               orderStatus=NS(status="Submitted", filled=0.0, remaining=float(qty), avgFillPrice=0.0))
        self.foreign.append(t)
        return t


def intent(cid="lp:1", side=Side.BUY, qty=10, px=5.5, short=False, symbol="AAA", **kw):
    base = dict(client_order_id=cid, account_id="acct", symbol=symbol, side=side, qty=qty, order_type=OrderType.LIMIT,
                limit_price=px, tif=TimeInForce.DAY, extended_hours=False, strategy_id="t", reason="t", created_at=T0,
                short=short)
    return OrderIntent(**{**base, **kw})


async def venue(ib=None, **kw):
    ib = ib or IB()
    kw.setdefault("ack_wait_s", 0.2)
    return await IBKRPaperVenue.open(IBKRBroker("acct", ACCT, paper=True, ib=ib), **kw), ib


def shorts(avail=1000, restricted=False, bid=5.0):
    return dict(allow_short=True, borrow=lambda s: None if avail is None else Borrow(avail, 150.0),
                restricted=lambda s: restricted, bid=lambda s: bid)


# ------------------------------------------------------------------ paper only
def test_only_a_provable_paper_session_is_accepted(monkeypatch):
    with pytest.raises(NotThePaperVenue):
        IBKRPaperVenue(IBKRBroker("acct", "U222", paper=True, ib=IB()))            # a live-looking account id
    monkeypatch.setenv("SGT_SECRET_IBKR_PORT", "4001")
    with pytest.raises((NotThePaperVenue, ValueError)):
        IBKRPaperVenue(IBKRBroker("acct", ACCT, paper=True, ib=IB()))              # a live port
    monkeypatch.setenv("SGT_SECRET_IBKR_PORT", "5000")
    with pytest.raises(NotThePaperVenue):
        IBKRPaperVenue(IBKRBroker("acct", ACCT, paper=True, ib=IB()))              # not a KNOWN paper port
    monkeypatch.setenv("SGT_SECRET_IBKR_PORT", "4001")
    with pytest.raises(NotThePaperVenue):
        IBKRPaperVenue(IBKRBroker("acct", ACCT, paper=False, ib=IB()))


async def test_a_gateway_that_lists_a_live_account_is_refused_and_disconnected():
    ib = IB()
    ib.accounts = [ACCT, "U222"]
    with pytest.raises(NotThePaperVenue):
        await venue(ib)
    assert ib.connected is False
    ib.accounts = ["DU999"]                                                       # paper, but not ours
    with pytest.raises(NotThePaperVenue):
        await venue(ib)


# ------------------------------------------------------------------ long lifecycle
async def test_long_order_acknowledged_then_partial_then_filled():
    v, ib = await venue()
    ack = await v.submit(intent(qty=100))
    assert (ack.status, ack.message, ib.places) == (OrderStatus.WORKING, "acknowledged: Submitted", 1)
    snap = await v.order_snapshot(ack.broker_order_id, "lp:1")
    assert (snap[0].status, snap[1], snap[2]) == (OrderStatus.WORKING, 0, None)
    ib.fill(ib.own[0], 40, 5.4)
    snap = await v.order_snapshot(ack.broker_order_id, "lp:1")
    assert (snap[0].status, snap[1], snap[2]) == (OrderStatus.PARTIALLY_FILLED, 40, 5.4)
    assert await v.working_orders() == ["lp:1"]
    ib.fill(ib.own[0], 100, 5.45)
    snap = await v.order_snapshot(ack.broker_order_id, "lp:1")                    # found among today's completed
    assert (snap[0].status, snap[1], snap[2]) == (OrderStatus.FILLED, 100, 5.45)
    assert await v.working_orders() == []


async def test_an_accepted_order_is_never_reported_filled_by_submit():
    v, ib = await venue()
    ib.react = "silent"
    ack = await v.submit(intent())
    assert ack.status is OrderStatus.WORKING and ack.message.startswith("sent: no acknowledgement")


async def test_a_refusal_that_arrives_after_the_send_is_a_rejection_with_its_code():
    v, ib = await venue()
    ib.react = 201
    with pytest.raises(BrokerRejectedError, match="code 201"):
        await v.submit(intent())
    snap = await v.order_snapshot("", "lp:1")                                     # and the record agrees afterwards
    assert snap[0].status is OrderStatus.REJECTED and snap[1] == 0


async def test_connection_lost_before_the_acknowledgement_is_unknown_and_never_sent_twice():
    v, ib = await venue()
    ib.react = "drop"
    with pytest.raises(BrokerUnavailableError, match="outcome unknown"):
        await v.submit(intent())
    assert await v.lookup("lp:1") == ("lp:1", None, {})                           # cannot be read while down
    ib.connected, ib.react = True, "ack"
    ib.own[0].orderStatus.status = "Submitted"                                    # it did land
    assert (await v.lookup("lp:1"))[1] == "101"
    again = await v.submit(intent())
    assert (again.message, ib.places) == ("already at the broker", 1)


async def test_an_order_sent_under_another_client_id_is_seen_not_resent_and_not_cancelable_here():
    v, ib = await venue()
    ib.other_client("lp:1")
    assert ib.openTrades() == []                                                  # this session alone would miss it
    ack = await v.submit(intent())
    assert (ack.message, ib.places) == ("already at the broker", 0)
    assert await v.working_orders() == ["lp:1"]
    c = await v.cancel("lp:1")
    assert "another client id" in c.message and ib.cancels == []


async def test_the_adapter_itself_no_longer_duplicates_across_client_ids():
    ib = IB()
    a = IBKRBroker("acct", ACCT, paper=True, ib=ib)
    await a.connect()
    ib.other_client("lp:1")
    await a.submit(intent())
    assert ib.places == 0


async def test_cancel_is_a_request_and_a_fill_can_still_win():
    v, ib = await venue()
    ack = await v.submit(intent(qty=100))
    c = await v.cancel("lp:1")
    assert (c.status, c.message, ib.cancels) == (OrderStatus.WORKING, "cancel requested", ["lp:1"])
    ib.fill(ib.own[0], 100, 5.5)                                                  # the fill won the race
    snap = await v.order_snapshot(ack.broker_order_id, "lp:1")
    assert (snap[0].status, snap[1]) == (OrderStatus.FILLED, 100)
    assert (await v.cancel("nope")).message == "no open order seen: nothing requested"


async def test_canceled_after_a_partial_keeps_the_filled_shares():
    v, ib = await venue()
    ack = await v.submit(intent(qty=100))
    ib.fill(ib.own[0], 30, 5.5)
    ib.own[0].orderStatus.status = "Cancelled"
    ib.own[0].log.append(NS(time=T0, status="Cancelled", message="Error 202: Order Canceled", errorCode=202))
    snap = await v.order_snapshot(ack.broker_order_id, "lp:1")
    assert (snap[0].status, snap[1], snap[2]) == (OrderStatus.CANCELED, 30, 5.5)  # 202 confirms a cancel: no refusal


async def test_numbers_that_cannot_be_read_keep_the_order_open():
    v, ib = await venue()
    ack = await v.submit(intent(qty=100))
    st = ib.own[0].orderStatus
    st.status, st.filled, st.avgFillPrice = "Filled", 100.0, 0.0                  # filled, no price, no executions
    assert (await v.order_snapshot(ack.broker_order_id, "lp:1"))[0].status is OrderStatus.WORKING
    ib.exec_("lp:1", 60, 5.0)
    ib.exec_("lp:1", 40, 6.0)                                                     # the executions give the price
    snap = await v.order_snapshot(ack.broker_order_id, "lp:1")
    assert (snap[0].status, snap[1], snap[2]) == (OrderStatus.FILLED, 100, pytest.approx(5.4))
    st.status, st.filled = "Submitted", 12.5                                      # a fraction is not a quantity
    assert (await v.order_snapshot(ack.broker_order_id, "lp:1"))[1] == 0


async def test_an_order_no_longer_visible_is_kept_open_with_what_the_executions_show():
    v, ib = await venue()
    snap = await v.order_snapshot("555", "lp:old")
    assert (snap[0].status, snap[0].message, snap[1]) == (OrderStatus.WORKING, "not visible at the broker: kept open", 0)
    ib.exec_("lp:old", 25, 4.0)
    snap = await v.order_snapshot("555", "lp:old")
    assert (snap[0].status, snap[1], snap[2]) == (OrderStatus.PARTIALLY_FILLED, 25, 4.0)
    assert await v.lookup("lp:never") == ("lp:never", None, {})                   # not confirmed, never "absent"


async def test_a_gateway_that_stops_answering_is_unavailable_not_a_hang(monkeypatch):
    v, ib = await venue()
    monkeypatch.setattr(v._a, "_timeout", 0.05)
    ib.hang = True
    with pytest.raises(BrokerUnavailableError, match="no answer"):
        await v.signed_positions()
    with pytest.raises(BrokerUnavailableError):
        await v.working_orders()
    assert await v.lookup("lp:1") == ("lp:1", None, {})
    with pytest.raises(BrokerUnavailableError):
        await v.submit(intent())
    assert ib.places == 0


async def test_positions_are_ours_whole_and_signed():
    v, ib = await venue()
    ib.hold("AAA", 10)
    ib.hold("BBB", -5)
    ib.hold("CCC", 7, account="DU999")
    assert await v.signed_positions() == {"AAA": 10, "BBB": -5}
    ib.hold("DDD", 1.5)
    with pytest.raises(ValueError, match="whole number"):
        await v.signed_positions()


async def test_long_side_never_sells_more_than_it_holds_or_buys_into_a_short():
    v, ib = await venue()
    ib.hold("AAA", 10)
    ib.hold("BBB", -5)
    with pytest.raises(BrokerRejectedError, match="long only"):
        await v.submit(intent(side=Side.SELL, qty=11))
    await v.submit(intent(cid="lp:s1", side=Side.SELL, qty=6))
    with pytest.raises(BrokerRejectedError, match="long only"):                  # 6 already being sold
        await v.submit(intent(cid="lp:s2", side=Side.SELL, qty=5))
    with pytest.raises(BrokerRejectedError, match="held short"):
        await v.submit(intent(cid="lp:b", symbol="BBB"))
    with pytest.raises(BrokerRejectedError, match="refused locally"):
        await v.submit(intent(cid="lp:m", order_type=OrderType.MARKET, limit_price=None))
    assert ib.places == 1


# ------------------------------------------------------------------ short lifecycle
async def test_the_short_side_is_off_unless_enabled():
    v, ib = await venue()
    with pytest.raises(BrokerRejectedError, match="not enabled"):
        await v.submit(intent(side=Side.SELL, short=True))
    assert ib.places == 0


@pytest.mark.parametrize("kw, held, why", [
    (dict(avail=None), 0, "no stock-loan fact"),
    (dict(avail=5), 0, "5 shares listed"),
    (dict(restricted=None), 0, "restriction state is not known"),
    (dict(restricted=True, bid=5.5), 0, "above a known bid"),                     # limit 5.5 is AT the bid
    (dict(restricted=True, bid=None), 0, "above a known bid"),
    (dict(), 3, "holds this symbol long"),
])
async def test_a_short_sale_is_refused_locally_without_borrow_restriction_state_or_a_legal_price(kw, held, why):
    v, ib = await venue(**shorts(**kw))
    if held:
        ib.hold("AAA", held)
    with pytest.raises(BrokerRejectedError, match=why):
        await v.submit(intent(side=Side.SELL, short=True))
    assert ib.places == 0


async def test_short_sale_under_restriction_goes_out_above_the_bid_as_a_plain_sell():
    v, ib = await venue(**shorts(restricted=True, bid=5.4))
    ack = await v.submit(intent(side=Side.SELL, short=True, px=5.5))
    assert (ack.message, ib.own[0].order.action) == ("acknowledged: Submitted", "SELL")


async def test_a_listed_borrow_is_not_a_locate_the_order_can_be_held():
    v, ib = await venue(**shorts())
    ib.react = 404
    ack = await v.submit(intent(side=Side.SELL, short=True))
    assert ack.status is OrderStatus.WORKING and ack.message.startswith("held by the broker")
    snap = await v.order_snapshot(ack.broker_order_id, "lp:1")
    assert (snap[0].status, snap[1]) == (OrderStatus.WORKING, 0) and "not transmitted" in snap[0].message
    assert await v.working_orders() == ["lp:1"]                                   # still there to be canceled
    assert (await v.cancel("lp:1")).message == "cancel requested"


async def test_a_short_sale_the_account_may_not_make_is_a_rejection():
    v, ib = await venue(**shorts())
    ib.react = 426
    with pytest.raises(BrokerRejectedError, match="code 426"):
        await v.submit(intent(side=Side.SELL, short=True))


async def test_a_cover_never_goes_past_flat():
    v, ib = await venue(**shorts())
    ib.hold("AAA", -60)
    with pytest.raises(BrokerRejectedError, match="cover cap"):
        await v.submit(intent(short=True, qty=61))
    await v.submit(intent(cid="lp:c1", short=True, qty=40))
    with pytest.raises(BrokerRejectedError, match="cover cap"):                   # 40 already being covered
        await v.submit(intent(cid="lp:c2", short=True, qty=21))
    await v.submit(intent(cid="lp:c3", short=True, qty=20))
    assert ib.places == 2


# ------------------------------------------------------------------ adapter (sgt.brokers.ibkr)
async def test_adapter_reads_the_librarys_refusal_state():
    ib = IB()
    a = IBKRBroker("acct", ACCT, paper=True, ib=ib)
    await a.connect()
    t = ib.other_client("lp:r")
    t.orderStatus.status = "Cancelled"
    t.log.append(NS(time=T0, status="Cancelled", message="Error 201: rejected", errorCode=201))
    with pytest.raises(BrokerRejectedError, match="code=201"):
        a._raise_if_rejected(t)
    t.log[-1].errorCode = 202                                                     # a confirmed cancel is no refusal
    a._raise_if_rejected(t)
