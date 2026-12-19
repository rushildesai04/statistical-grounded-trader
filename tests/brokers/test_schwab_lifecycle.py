"""SchwabBroker driven through an OFFLINE fake Schwab Trader API (tests/brokers/schwab_fake.py).

Schwab has no sandbox, so these exercise the REAL adapter against a faithful in-memory double;
they show TESTED behaviour, never behaviour verified at Schwab. Every order-body/status shape the
fake uses follows the adapter's own [VERIFY] assumptions (see schwab_fake header).

Covered: accept (201+Location), POST reject, accept-then-REJECTED, partial fills reported once each,
FILLED, CANCELED via DELETE, a DELETE that loses the race to a fill, EXPIRED day limit, a POST that
times out after the order landed, a POST that times out with nothing landed, a 5xx POST, a 401 on a
stale token, account_state on a CASH account with no buyingPower/equity, and the long-only SELL cap
when the account also holds the owner's own shares of the symbol.
"""
from __future__ import annotations

import dataclasses
from datetime import datetime, timezone

import pytest

from sgt.brokers import schwab as schwab_mod
from sgt.core.interfaces import BrokerRejectedError, BrokerUnavailableError
from sgt.core.types import OrderStatus, Side
from sgt.db.session import get_session
from sgt.accounts.models import OrderLedger

from brk_helpers import make_intent
from schwab_fake import FakeSchwab, connected_broker

UTC = timezone.utc
NOW = datetime(2026, 12, 30, 15, 0, tzinfo=UTC)
TRADE_HASH = "H-TRADE"
OWNER_HASH = "H-OWNER"


@pytest.fixture(autouse=True)
def _no_sleep(monkeypatch):
    """Determinism: no wall-clock sleeping in bounded retries / cancel read-back."""
    monkeypatch.setattr(schwab_mod, "_BACKOFF_BASE_S", 0.0)
    monkeypatch.setattr(schwab_mod, "_CANCEL_POLL_INTERVAL_S", 0.0)


def _fake(*, trade_positions=None, trade_cash=50_000.0, owner=False) -> FakeSchwab:
    f = FakeSchwab(now=NOW)
    f.add_account("98761234", TRADE_HASH, cash=trade_cash, positions=trade_positions)
    if owner:                                                 # the owner's other account; 5 unrelated holdings
        f.add_account("98765678", OWNER_HASH, cash=5_000.0, positions={
            "AAPL": (100, 190.0), "MSFT": (50, 410.0), "NVDA": (30, 120.0),
            "KO": (200, 60.0), "GLD": (40, 240.0)})
    return f


def _intent(cid="c1", **kw):
    return dataclasses.replace(make_intent(cid=cid, **kw), created_at=NOW)


async def _connect(fake) -> schwab_mod.SchwabBroker:
    broker = connected_broker(fake, "1234")
    await broker.connect()
    assert broker._account_hash == TRADE_HASH
    return broker


# --------------------------------------------------------------------------- accept / ledger
async def test_accept_201_location_records_ledger():
    fake = _fake()
    broker = await _connect(fake)
    ack = await broker.submit(_intent("c-accept"))
    assert ack.status is OrderStatus.WORKING and ack.broker_order_id
    with get_session() as s:
        row = s.get(OrderLedger, "c-accept")
        assert row.status == "working" and row.broker_order_id == ack.broker_order_id
    assert fake.posts == 1
    await broker.close()


# --------------------------------------------------------------------------- POST reject
async def test_post_reject_4xx_raises_rejected_no_ledger_broker_id():
    fake = _fake()
    fake.queue_post("reject", status=400, message="buying power exceeded")
    broker = await _connect(fake)
    with pytest.raises(BrokerRejectedError, match="400"):
        await broker.submit(_intent("c-rej"))
    assert fake.posts == 1 and not fake.orders           # nothing created at the broker
    await broker.close()


# --------------------------------------------------------------------------- accepted then REJECTED
async def test_accepted_then_rejected_is_terminal():
    fake = _fake()
    broker = await _connect(fake)
    ack = await broker.submit(_intent("c-ar"))
    fake.reject(ack.broker_order_id, "rejected in manual review")
    snap_ack, cum, avg = await broker.order_snapshot(ack.broker_order_id, "c-ar")
    assert snap_ack.status is OrderStatus.REJECTED and snap_ack.status.terminal
    assert cum == 0 and avg is None
    await broker.close()


# --------------------------------------------------------------------------- partial fills, dedupe
async def test_partial_fills_reported_once_each_and_sum():
    fake = _fake()
    broker = await _connect(fake)
    ack = await broker.submit(_intent("c-part", qty=10))
    oid = ack.broker_order_id
    fake.fill(oid, 4, 5.0)
    first = [f async for f in broker.fills()]
    fake.fill(oid, 6, 5.2)                                # completes the order
    second = [f async for f in broker.fills()]
    third = [f async for f in broker.fills()]
    assert [f.qty for f in first] == [4] and [f.qty for f in second] == [6]
    assert third == []                                   # each execution yielded exactly once
    assert sum(f.qty for f in first + second) == 10
    snap_ack, cum, avg = await broker.order_snapshot(oid, "c-part")
    assert snap_ack.status is OrderStatus.FILLED and cum == 10
    assert avg == pytest.approx((4 * 5.0 + 6 * 5.2) / 10)
    # the position and cash moved with the fills
    assert fake.net(TRADE_HASH, "AAA") == 10
    await broker.close()


# --------------------------------------------------------------------------- FILLED in one leg
async def test_single_fill_filled_terminal():
    fake = _fake()
    broker = await _connect(fake)
    ack = await broker.submit(_intent("c-fill", qty=5))
    fake.fill(ack.broker_order_id, 5, 5.5)
    snap_ack, cum, avg = await broker.order_snapshot(ack.broker_order_id, "c-fill")
    assert snap_ack.status is OrderStatus.FILLED and cum == 5 and avg == pytest.approx(5.5)
    await broker.close()


# --------------------------------------------------------------------------- cancel -> CANCELED
async def test_cancel_deletes_and_reports_canceled():
    fake = _fake()
    broker = await _connect(fake)
    ack = await broker.submit(_intent("c-can"))
    out = await broker.cancel("c-can")
    assert out.status is OrderStatus.CANCELED and fake.deletes == 1
    assert fake.orders[ack.broker_order_id]["status"] == "CANCELED"
    with get_session() as s:
        assert s.get(OrderLedger, "c-can").status == "canceled"
    await broker.close()


# --------------------------------------------------------------------------- cancel loses race to a fill
async def test_cancel_loses_race_to_fill_reports_filled():
    fake = _fake()
    broker = await _connect(fake)
    ack = await broker.submit(_intent("c-race", qty=10))
    fake.arm_cancel_race(ack.broker_order_id)
    out = await broker.cancel("c-race")
    assert out.status is OrderStatus.FILLED           # the fill won; cancel never erased it
    assert fake.net(TRADE_HASH, "AAA") == 10
    with get_session() as s:
        assert s.get(OrderLedger, "c-race").status == "filled"
    await broker.close()


# --------------------------------------------------------------------------- EXPIRED day limit
async def test_day_limit_expires_unfilled():
    fake = _fake()
    broker = await _connect(fake)
    ack = await broker.submit(_intent("c-exp"))
    fake.expire(ack.broker_order_id)
    snap_ack, cum, avg = await broker.order_snapshot(ack.broker_order_id, "c-exp")
    assert snap_ack.status is OrderStatus.EXPIRED and snap_ack.status.terminal and cum == 0
    await broker.close()


# --------------------------------------------------------------------------- POST timeout, order landed
async def test_post_timeout_order_landed_adopts_no_resubmit():
    fake = _fake()
    fake.queue_post("timeout_landed")
    broker = await _connect(fake)
    ack = await broker.submit(_intent("c-land"))
    assert ack.broker_order_id and ack.status is OrderStatus.WORKING
    assert fake.posts == 1                             # adopted the landed order, never resubmitted
    assert len(fake.orders) == 1
    await broker.close()


# --------------------------------------------------------------------------- POST timeout, nothing landed
async def test_post_timeout_nothing_landed_single_resubmit():
    fake = _fake()
    fake.queue_post("timeout_nothing")                # first POST fails with nothing created
    broker = await _connect(fake)                      # (the second POST uses the default accept)
    ack = await broker.submit(_intent("c-none"))
    assert ack.broker_order_id and fake.posts == 2 and len(fake.orders) == 1
    await broker.close()


# --------------------------------------------------------------------------- 5xx POST
async def test_post_5xx_then_absent_resubmits_once():
    fake = _fake()
    fake.queue_post("http5xx", status=503)            # 5xx, nothing landed -> reconcile finds none -> resubmit
    broker = await _connect(fake)
    ack = await broker.submit(_intent("c-5xx"))
    assert ack.broker_order_id and fake.posts == 2 and len(fake.orders) == 1
    await broker.close()


# --------------------------------------------------------------------------- 401 stale token
async def test_stale_token_401_refreshes_and_retries():
    fake = _fake()
    broker = await _connect(fake)                      # token AT1 minted on connect
    assert fake.token_posts == 1
    fake.expire_access_token()                         # next trader call answers 401 once
    state = await broker.account_state()               # 401 -> forced refresh (AT2) -> retry -> 200
    assert state.account_id == "schwab_test"
    assert fake.token_posts == 2
    await broker.close()


# --------------------------------------------------------------------------- CASH account: no buyingPower/equity
async def test_account_state_cash_account_no_buying_power_no_equity():
    fake = _fake(trade_cash=12_345.67, trade_positions={"SPY": (3, 600.0)})
    broker = await _connect(fake)
    state = await broker.account_state()
    assert state.cash == pytest.approx(12_345.67)
    assert state.settled_cash == pytest.approx(12_345.67)      # cashAvailableForTrading
    assert state.buying_power == 0.0                            # absent field -> 0.0, never unlimited
    assert {p.symbol: p.qty for p in state.positions} == {"SPY": 3}
    flags = await broker.account_flags()
    assert flags["equity"] == pytest.approx(12_345.67 + 3 * 600.0)   # falls back to liquidationValue
    await broker.close()


# --------------------------------------------------------------------------- SELL cap vs the owner's own shares
async def test_sell_capped_at_broker_long_including_owner_shares():
    """ADAPTER layer: the long-only guard caps a SELL at the broker-reported long quantity only; it
    has no notion of which of those shares the SYSTEM bought. So when the trading account also holds
    the owner's own shares of the symbol, the adapter ALONE would let a SELL reach into them. The
    pilot ledger is the layer that limits an exit to the pilot's own quantity
    (tests/pilot/test_schwab_strategy_lifecycle.py::test_exit_never_sells_the_owners_own_shares)."""
    fake = _fake(trade_positions={"SPY": (10, 600.0)})     # 10 long at the broker (owner + system mixed)
    broker = await _connect(fake)
    # A SELL up to the broker long quantity is accepted by the adapter...
    ack = await broker.submit(_intent("c-sell-ok", side=Side.SELL, symbol="SPY", qty=8))
    assert ack.broker_order_id
    # ...but a SELL beyond the broker long quantity is refused before any POST.
    posts_after_ok = fake.posts
    with pytest.raises(BrokerRejectedError, match="long-only"):
        await broker.submit(_intent("c-sell-over", side=Side.SELL, symbol="SPY", qty=11))
    assert fake.posts == posts_after_ok                    # the over-sell never POSTed
    await broker.close()


# --------------------------------------------------------------------------- unrelated owner account ignored
async def test_connect_resolves_only_the_tradable_account():
    fake = _fake(owner=True)
    broker = await _connect(fake)                           # last4 1234 -> the tradable hash, not the owner's
    assert broker._account_hash == TRADE_HASH
    await broker.close()


# --------------------------------------------------------------------------- status names (documentation lead)
# The 21 order-status names third-party client libraries list for the Trader API (read 2026-12-19; a lead, not
# the official specification, and none OBSERVED: the linked accounts have never held an order).
DOCUMENTED_STATUSES = (
    "AWAITING_PARENT_ORDER", "AWAITING_CONDITION", "AWAITING_STOP_CONDITION", "AWAITING_MANUAL_REVIEW",
    "ACCEPTED", "AWAITING_UR_OUT", "PENDING_ACTIVATION", "QUEUED", "WORKING", "REJECTED", "PENDING_CANCEL",
    "CANCELED", "PENDING_REPLACE", "REPLACED", "FILLED", "EXPIRED", "NEW", "AWAITING_RELEASE_TIME",
    "PENDING_ACKNOWLEDGEMENT", "PENDING_RECALL", "UNKNOWN")


def test_every_documented_status_is_mapped_explicitly_and_only_five_are_final():
    from sgt.brokers.schwab_mapping import STATUS_MAP
    assert len(set(DOCUMENTED_STATUSES)) == 21
    missing = [s for s in DOCUMENTED_STATUSES if s not in STATUS_MAP]
    assert missing == []                                   # no documented name rides on the lookup default
    final = {s for s in DOCUMENTED_STATUSES if STATUS_MAP[s].terminal}
    assert final == {"FILLED", "CANCELED", "REJECTED", "EXPIRED", "REPLACED"}


async def test_an_unlisted_status_keeps_the_order_open_never_final():
    """A status string this code has never seen must not end an order: it stays open and is read again."""
    fake = _fake()
    broker = await _connect(fake)
    ack = await broker.submit(_intent("c-odd"))
    fake.orders[ack.broker_order_id]["status"] = "SOMETHING_NEW_2027"
    snap_ack, cum, avg = await broker.order_snapshot(ack.broker_order_id, "c-odd")
    assert snap_ack.status is OrderStatus.PENDING and not snap_ack.status.terminal and cum == 0
    assert snap_ack.message == "SOMETHING_NEW_2027"        # the raw name is kept for the record
    await broker.close()


# --------------------------------------------------------------------------- preview (places nothing)
async def test_preview_sends_the_submit_body_and_places_nothing():
    fake = _fake()
    broker = await _connect(fake)
    intent = _intent("c-prev", qty=3)
    out = await broker.preview(intent)
    assert out["http"] == 200 and out["available"] is True and out["accepted"] is True
    assert fake.last_preview_body == broker._body(intent)          # the very body submit would send
    assert fake.previews == 1 and fake.posts == 0 and not fake.orders
    with get_session() as s:
        assert s.get(OrderLedger, "c-prev") is None                # nothing recorded as an order
    await broker.close()


@pytest.mark.parametrize("code,available,accepted", [
    (400, True, False),      # Schwab refuses the body: the finding, not an exception
    (404, False, None),      # endpoint not offered: says nothing about the order
    (405, False, None),
    (503, None, None),       # Schwab unavailable: no verdict either way
])
async def test_preview_answer_is_reported_never_raised(code, available, accepted):
    fake = _fake()
    fake.preview_answer = (code, {"message": "x" * 2000})
    broker = await _connect(fake)
    out = await broker.preview(_intent("c-prev2"))
    assert (out["available"], out["accepted"]) == (available, accepted)
    assert out["http"] == (None if code == 503 else code)
    assert len(out["detail"]) <= 600 and fake.posts == 0 and not fake.orders
    await broker.close()
