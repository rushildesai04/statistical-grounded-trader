"""AlpacaPaperVenue: the fail-closed paper guard, snapshot mapping, signed positions, lookup shape (2026-12-18)."""
from __future__ import annotations

import os

# Alpaca paper credentials for tests (keychain is the null backend via the root conftest).
os.environ.setdefault("SGT_SECRET_ALPACA_KEY_ID", "test-key-id")
os.environ.setdefault("SGT_SECRET_ALPACA_SECRET_KEY", "test-secret-key")

import httpx  # noqa: E402
import pytest  # noqa: E402
import respx  # noqa: E402

from sgt.brokers.alpaca import AlpacaBroker  # noqa: E402
from sgt.core.types import OrderStatus  # noqa: E402
from sgt.pilot.paper_venue import AlpacaPaperVenue, NotThePaperVenue  # noqa: E402

BASE = "https://paper-api.alpaca.markets"


def _order(cid="pilot:tom:x:c1b", *, oid="brk-1", status="filled", qty="1", filled="1", avg="600.12"):
    o = {"id": oid, "client_order_id": cid, "status": status, "submitted_at": "2026-12-18T15:00:00Z",
         "symbol": "SPY", "qty": qty, "side": "buy", "filled_qty": filled}
    if avg is not None:
        o["filled_avg_price"] = avg
    return o


def _paper_venue() -> tuple[AlpacaBroker, AlpacaPaperVenue]:
    broker = AlpacaBroker("acct", paper=True)
    return broker, AlpacaPaperVenue(broker)


# --------------------------------------------------------------------------- the paper guard (no network)
def test_guard_refuses_live_adapter(monkeypatch):
    monkeypatch.setenv("SGT_SECRET_ALPACA_LIVE_KEY_ID", "k")
    monkeypatch.setenv("SGT_SECRET_ALPACA_LIVE_SECRET_KEY", "s")
    live = AlpacaBroker("acct", paper=False)
    with pytest.raises(NotThePaperVenue):
        AlpacaPaperVenue(live)


def test_guard_refuses_live_base_url_on_a_paper_adapter():
    broker = AlpacaBroker("acct", paper=True)
    broker._base_url = "https://api.alpaca.markets"           # someone points a paper adapter at the live endpoint
    with pytest.raises(NotThePaperVenue):
        AlpacaPaperVenue(broker)


def test_guard_host_is_not_a_substring_test():
    broker = AlpacaBroker("acct", paper=True)
    broker._base_url = "https://paper-api.alpaca.markets.evil.example.com"
    with pytest.raises(NotThePaperVenue):
        AlpacaPaperVenue(broker)


def test_guard_accepts_the_paper_adapter():
    broker = AlpacaBroker("acct", paper=True)
    venue = AlpacaPaperVenue(broker)
    assert venue.account_id == "acct"


# --------------------------------------------------------------------------- snapshot mapping
async def test_order_snapshot_maps_filled_qty_and_avg_price():
    with respx.mock(base_url=BASE) as r:
        r.get("/v2/orders/brk-1").mock(return_value=httpx.Response(200, json=_order(filled="1", avg="600.12")))
        broker, venue = _paper_venue()
        ack, cum, avg = await venue.order_snapshot("brk-1", "pilot:tom:x:c1b")
        assert ack.status is OrderStatus.FILLED and cum == 1 and avg == pytest.approx(600.12)
        await broker.close()


@pytest.mark.parametrize("status, mapped", [
    ("canceled", OrderStatus.CANCELED), ("rejected", OrderStatus.REJECTED), ("expired", OrderStatus.EXPIRED),
    ("partially_filled", OrderStatus.PARTIALLY_FILLED)])
async def test_order_snapshot_maps_terminal_statuses(status, mapped):
    with respx.mock(base_url=BASE) as r:
        r.get("/v2/orders/brk-2").mock(return_value=httpx.Response(
            200, json=_order(oid="brk-2", status=status, filled="0", avg=None)))
        broker, venue = _paper_venue()
        ack, cum, avg = await venue.order_snapshot("brk-2", "pilot:tom:x:c1b")
        assert ack.status is mapped and cum == 0 and avg is None
        await broker.close()


async def test_order_snapshots_filters_pilot_orders_and_keys_by_broker_id():
    body = [_order(cid="pilot:tom:x:c1b", oid="brk-1", filled="1", avg="600.1"),
            _order(cid="someone-elses-order", oid="brk-9", filled="1", avg="1.0")]
    with respx.mock(base_url=BASE) as r:
        r.get("/v2/orders").mock(return_value=httpx.Response(200, json=body))
        broker, venue = _paper_venue()
        snaps = await venue.order_snapshots()
        assert set(snaps) == {"brk-1"}                       # the non-pilot order is excluded
        ack, cum, avg = snaps["brk-1"]
        assert ack.client_order_id == "pilot:tom:x:c1b" and cum == 1 and avg == pytest.approx(600.1)
        await broker.close()


async def test_signed_positions_signs_shorts_negative():
    body = [{"symbol": "SPY", "qty": "3"}, {"symbol": "ABCD", "qty": "-100"}, {"symbol": "BAD"}]
    with respx.mock(base_url=BASE) as r:
        r.get("/v2/positions").mock(return_value=httpx.Response(200, json=body))
        broker, venue = _paper_venue()
        assert await venue.signed_positions() == {"SPY": 3, "ABCD": -100}   # malformed row skipped
        await broker.close()


async def test_count_orders_counts_matching_client_id():
    body = [_order(cid="pilot:tom:x:c1b", oid="brk-1"), _order(cid="other", oid="brk-2")]
    with respx.mock(base_url=BASE) as r:
        r.get("/v2/orders").mock(return_value=httpx.Response(200, json=body))
        broker, venue = _paper_venue()
        assert await venue.count_orders("pilot:tom:x:c1b") == 1
        assert await venue.count_orders("missing") == 0
        await broker.close()


# --------------------------------------------------------------------------- lookup (synchronous, broker truth)
def test_lookup_found_returns_broker_order_id():
    with respx.mock(base_url=BASE) as r:
        r.get("/v2/orders:by_client_order_id").mock(return_value=httpx.Response(200, json=_order(oid="brk-7")))
        broker, venue = _paper_venue()
        assert venue.lookup("pilot:tom:x:c1b") == ("pilot:tom:x:c1b", "brk-7", {})


def test_lookup_absent_returns_none():
    with respx.mock(base_url=BASE) as r:
        r.get("/v2/orders:by_client_order_id").mock(return_value=httpx.Response(404))
        broker, venue = _paper_venue()
        assert venue.lookup("pilot:tom:x:c1b") is None     # confirmed absent -> Pilot may expire it


def test_lookup_error_holds_the_budget():
    with respx.mock(base_url=BASE) as r:
        r.get("/v2/orders:by_client_order_id").mock(return_value=httpx.Response(500))
        broker, venue = _paper_venue()
        # cannot confirm absence -> (cid, None, {}) so the Pilot keeps the budget held (fail closed)
        assert venue.lookup("pilot:tom:x:c1b") == ("pilot:tom:x:c1b", None, {})
