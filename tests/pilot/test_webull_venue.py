"""The Webull simulated venue for the long rehearsal (owner 2026-12-25). No network (httpx MockTransport). The answer
shapes used here are ASSUMED until the first order is seen at the test host; what these tests pin is the fail-closed
reading: an answer the venue does not understand is never a fill, never "absent" and never an empty account."""
from __future__ import annotations

import asyncio
import json
from datetime import datetime, timezone

import httpx
import pytest

from sgt.brokers.webull_client import WebullClient
from sgt.core.interfaces import BrokerError, BrokerRejectedError
from sgt.core.types import OrderIntent, OrderStatus, OrderType, Side, TimeInForce
from sgt.pilot.webull_venue import NotTheSimulatedVenue, WebullPaperVenue, webull_id

CID = "lp:20261221:close:AAPL"
ACCOUNTS = [{"account_id": "F1", "account_class": "FUTURES"}, {"account_id": "C1", "account_class": "INDIVIDUAL_CASH"},
            {"account_id": "M1", "account_class": "INDIVIDUAL_MARGIN"}]


def client(handler, **kw) -> WebullClient:
    kw = {"app_key": "k", "app_secret": "s", "sandbox": True, "orders": "sandbox", **kw}
    return WebullClient(http_client=httpx.AsyncClient(transport=httpx.MockTransport(handler)), write_min_interval_s=0.0, **kw)


def server(detail=None, positions=None, seen=None, accounts=ACCOUNTS):
    def handle(rq: httpx.Request) -> httpx.Response:
        if seen is not None:
            seen.append((rq.url.path, json.loads(rq.content) if rq.content else dict(rq.url.params)))
        path = rq.url.path
        if path.endswith("/accounts/list"):
            return httpx.Response(200, json=accounts)
        if path.endswith("/orders/place"):
            return httpx.Response(200, json={"anything": 1})
        if path.endswith("/orders/get"):
            return detail if isinstance(detail, httpx.Response) else httpx.Response(200, json=detail)
        if path.endswith("/positions/list"):
            return httpx.Response(200, json=positions)
        return httpx.Response(404, json={})
    return handle


def intent(account="C1", **kw) -> OrderIntent:
    base = dict(client_order_id=CID, account_id=account, symbol="AAPL", side=Side.BUY, qty=5, order_type=OrderType.LIMIT,
                limit_price=201.0, tif=TimeInForce.DAY, extended_hours=False, strategy_id="long-paper", reason=CID,
                created_at=datetime(2026, 12, 21, 20, 53, tzinfo=timezone.utc))
    return OrderIntent(**{**base, **kw})


def run(coro):
    return asyncio.run(coro)


def test_only_the_sandbox_client_with_sandbox_orders_is_accepted():
    for kw in ({"sandbox": False, "orders": "none"}, {"sandbox": False, "orders": "live"}, {"orders": "none"}):
        with pytest.raises(NotTheSimulatedVenue):
            WebullPaperVenue(client(server(), **kw), "C1")
    with pytest.raises(NotTheSimulatedVenue):
        WebullPaperVenue(object(), "C1")


def test_the_venue_opens_on_the_one_cash_account_and_refuses_none_or_two():
    assert run(WebullPaperVenue.open(client(server()))).account_id == "C1"
    for accounts in ([ACCOUNTS[0]], ACCOUNTS + [{"account_id": "C2", "account_class": "INDIVIDUAL_CASH"}], {"data": 1}):
        with pytest.raises(NotTheSimulatedVenue):
            run(WebullPaperVenue.open(client(server(accounts=accounts))))


def test_an_order_is_sent_once_under_a_fixed_id_inside_webulls_limit():
    seen: list = []
    v = WebullPaperVenue(client(server(seen=seen)), "C1")
    ack = run(v.submit(intent()))
    path, body = seen[-1]
    order = body["new_orders"][0]
    assert path.endswith("/orders/place") and body["account_id"] == "C1"
    assert order["client_order_id"] == webull_id(CID) == ack.broker_order_id and len(webull_id(CID)) == 32
    assert webull_id(CID) == webull_id(CID) != webull_id(CID + "x")
    assert (order["side"], order["quantity"], order["order_type"], order["limit_price"], order["time_in_force"],
            order["support_trading_session"]) == ("BUY", "5", "LIMIT", "201.00", "DAY", "CORE")
    assert ack.status is OrderStatus.WORKING and ack.client_order_id == CID


def test_a_short_another_account_or_a_market_order_never_leaves_the_process():
    seen: list = []
    v = WebullPaperVenue(client(server(seen=seen)), "C1")
    for bad in (intent(short=True), intent(account="M1"), intent(order_type=OrderType.MARKET, limit_price=None),
                intent(extended_hours=True)):
        with pytest.raises(BrokerRejectedError):
            run(v.submit(bad))
    assert seen == []


def test_a_fill_is_read_only_from_an_answer_that_names_this_order_with_quantity_and_price():
    wid = webull_id(CID)
    good = {"client_order_id": wid, "orders": [{"client_order_id": wid, "status": "FILLED", "filled_quantity": "5",
                                                "filled_price": "200.50"}]}
    ack, cum, avg = run(WebullPaperVenue(client(server(detail=good)), "C1").order_snapshot(wid, CID))
    assert (ack.status, cum, avg) == (OrderStatus.FILLED, 5, 200.5)
    for odd in ({"client_order_id": wid, "status": "FILLED"},                                  # filled, no numbers
                {"client_order_id": "someone-else", "status": "FILLED", "filled_quantity": "5", "filled_price": "1"},
                {"client_order_id": wid, "status": "SOMETHING_NEW"}, [], {"client_order_id": wid, "status": "FILLED",
                                                                         "filled_quantity": "nan", "filled_price": "-1"}):
        ack, cum, avg = run(WebullPaperVenue(client(server(detail=odd)), "C1").order_snapshot(wid, CID))
        assert ack.status is OrderStatus.WORKING and not (cum and avg), odd
    ack, _, _ = run(WebullPaperVenue(client(server(detail={"client_order_id": wid, "status": "CANCELLED"})), "C1")
                    .order_snapshot(wid, CID))
    assert ack.status is OrderStatus.CANCELED


def test_a_lookup_never_says_absent():
    wid = webull_id(CID)
    found = run(WebullPaperVenue(client(server(detail={"client_order_id": wid, "status": "SUBMITTED"})), "C1").lookup(CID))
    assert found == (CID, wid, {})
    for detail in (httpx.Response(417, json={"error_code": "X", "message": "no"}), httpx.Response(500), {"other": 1}):
        assert run(WebullPaperVenue(client(server(detail=detail)), "C1").lookup(CID)) == (CID, None, {})


def test_positions_are_signed_shares_and_an_unreadable_list_raises():
    v = lambda p: WebullPaperVenue(client(server(positions=p)), "C1")           # noqa: E731
    assert run(v([]).signed_positions()) == {}
    assert run(v({"data": [{"symbol": "AAPL", "quantity": "5"}, {"symbol": "MSFT", "qty": 2}]}).signed_positions()) == \
        {"AAPL": 5, "MSFT": 2}
    for bad in ({"nothing": 1}, [{"symbol": "AAPL"}], [{"symbol": "AAPL", "quantity": "1.5"}], ["x"], "text"):
        with pytest.raises(BrokerError):
            run(v(bad).signed_positions())
