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


def server(detail=None, positions=None, seen=None, accounts=ACCOUNTS, placed="echo", open_orders=None):
    def handle(rq: httpx.Request) -> httpx.Response:
        if seen is not None:
            seen.append((rq.url.path, json.loads(rq.content) if rq.content else dict(rq.url.params)))
        path = rq.url.path
        if path.endswith("/accounts/list"):
            return httpx.Response(200, json=accounts)
        if path.endswith("/orders/place"):
            if placed == "echo":
                return httpx.Response(200, json={"data": [{"client_order_id": json.loads(rq.content)["new_orders"][0]
                                                           ["client_order_id"], "order_id": "W1"}]})
            return placed if isinstance(placed, httpx.Response) else httpx.Response(200, json=placed)
        if path.endswith("/open-orders/list"):
            return httpx.Response(200, json=open_orders)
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
    path, body = next(x for x in seen if x[0].endswith("/orders/place"))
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


def test_http_200_that_does_not_name_the_order_is_an_unknown_outcome_never_an_acceptance():
    """Owner brief #76: an application-level refusal or an ambiguous answer inside HTTP 200 must not become a
    working order. It is neither accepted nor rejected: the rehearsal marks it unknown and looks it up."""
    for answer in ({"anything": 1}, {"code": "FAILED", "msg": "no"}, [], {"client_order_id": "someone-else"}, "text"):
        v = WebullPaperVenue(client(server(placed=answer)), "C1")
        with pytest.raises(BrokerError) as e:
            run(v.submit(intent()))
        assert not isinstance(e.value, BrokerRejectedError), answer
    with pytest.raises(BrokerRejectedError):                        # a refusal the broker states as one stays one
        run(WebullPaperVenue(client(server(placed=httpx.Response(417, json={"error_code": "X", "message": "closed"}))),
                             "C1").submit(intent()))


def test_a_fractional_or_malformed_filled_quantity_is_never_rounded_into_a_fill():
    wid = webull_id(CID)
    for qty in ("4.7", "0.5", "1e400", "-3", "five", None, True):
        d = {"client_order_id": wid, "status": "PARTIAL_FILLED", "filled_quantity": qty, "filled_price": "200.5"}
        ack, cum, avg = run(WebullPaperVenue(client(server(detail=d)), "C1").order_snapshot(wid, CID))
        assert cum == 0 and ack.status is OrderStatus.WORKING, qty
    d = {"client_order_id": wid, "status": "PARTIAL_FILLED", "filled_quantity": "3.0", "filled_price": "200.5"}
    assert run(WebullPaperVenue(client(server(detail=d)), "C1").order_snapshot(wid, CID))[1] == 3


def test_a_refused_detail_read_keeps_that_order_open_and_does_not_raise():
    wid = webull_id(CID)
    refused = httpx.Response(417, json={"error_code": "X", "message": "no"})
    ack, cum, avg = run(WebullPaperVenue(client(server(detail=refused)), "C1").order_snapshot(wid, CID))
    assert ack.status is OrderStatus.WORKING and (cum, avg) == (0, None) and "kept open" in ack.message


def test_working_orders_lists_ours_and_an_unreadable_answer_raises():
    wid = webull_id(CID)
    v = lambda o: WebullPaperVenue(client(server(open_orders=o)), "C1")          # noqa: E731
    assert run(v({"data": []}).working_orders()) == []
    assert run(v({"data": [{"client_order_id": wid}, {"client_order_id": "manual-1"},
                           {"orders": [{"client_order_id": wid}]}]}).working_orders()) == [wid]
    for bad in ({"nothing": 1}, "text", {"data": ["x"]}, {"data": [{"symbol": "AAPL"}]}):
        with pytest.raises(BrokerError):
            run(v(bad).working_orders())
