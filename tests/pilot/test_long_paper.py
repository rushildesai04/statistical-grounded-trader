"""Megacap long paper rehearsal: the simulated book's weights as paper orders, recorded end to end (2026-12-19).

A fake venue stands in for the paper broker: these show TESTED behaviour of our own code, not the venue's."""
from __future__ import annotations

import json
from datetime import date, datetime, timedelta, timezone

import pytest

from sgt.core.interfaces import BrokerRejectedError, BrokerUnavailableError
from sgt.core.types import OrderAck, OrderStatus
from sgt.ops import model_books
from sgt.ops.store import OpsStore
from sgt.pilot import long_paper as lp
from sgt.pilot import long_paper_report as report

D1, D2 = date(2026, 12, 21), date(2026, 12, 22)
NOW = datetime(2026, 12, 21, 20, 52, tzinfo=timezone.utc)
MARKS = {"AAPL": 200.0, "MSFT": 400.0, "NVDA": 150.0, "JPM": 250.0}


class Venue:
    """Fills every order in full at its limit unless told otherwise."""
    account_id = "paper-own"

    def __init__(self):
        self.orders: dict[str, dict] = {}
        self.pos: dict[str, int] = {}
        self.fill_frac = 1.0
        self.reject: set[str] = set()
        self.unavailable = False
        self.drop = False                      # unavailable AND the order never landed
        self.final = "filled"

    async def submit(self, intent):
        if intent.symbol in self.reject:
            raise BrokerRejectedError("422 rejected")
        if self.unavailable:
            if not self.drop:
                self._land(intent)
            raise BrokerUnavailableError("timeout")
        o = self._land(intent)
        return OrderAck(intent.client_order_id, o["id"], OrderStatus.WORKING, intent.created_at, "accepted")

    def _land(self, intent):
        q = int(intent.qty * self.fill_frac)
        o = {"id": f"b{len(self.orders) + 1}", "cid": intent.client_order_id, "qty": intent.qty, "cum": q,
             "px": intent.limit_price, "sym": intent.symbol, "side": intent.side.value}
        self.orders[o["id"]] = o
        self.pos[intent.symbol] = self.pos.get(intent.symbol, 0) + (q if intent.side.value == "buy" else -q)
        return o

    async def order_snapshot(self, bid, cid):
        o = self.orders[bid]
        full = o["cum"] == o["qty"]
        status = OrderStatus.FILLED if full else (OrderStatus.EXPIRED if self.final == "expired"
                                                  else OrderStatus.PARTIALLY_FILLED)
        return OrderAck(cid, bid, status, NOW, status.value), o["cum"], (o["px"] if o["cum"] else None)

    async def signed_positions(self):
        return {s: q for s, q in self.pos.items() if q}

    def lookup(self, cid):
        for o in self.orders.values():
            if o["cid"] == cid:
                return (cid, o["id"], {})
        return None


@pytest.fixture
def stores(tmp_path):
    return OpsStore(tmp_path / "ops.db"), OpsStore(tmp_path / "lp.db")


def book_orders(ops: OpsStore, session: date, targets: dict[str, float], *, state=model_books.APPLIED,
                fill_at=None, status="scheduled", price=None):
    with ops.tx() as c:
        for s, w in targets.items():
            c.execute("INSERT INTO book_orders(strategy, symbol, target, fill_session, source, status, created_at, "
                      "label, fill_at, fill_price) VALUES ('megacap_long',?,?,?, 'auto', ?, ?, 'x', ?, ?)",
                      (s, w, session.isoformat(), status, NOW.isoformat(), fill_at, price))
    if state:
        model_books.record(ops, "megacap_long", session, state, "test")


def rows(db):
    with db.read() as c:
        return {r["client_order_id"]: dict(r) for r in c.execute("SELECT * FROM lp_orders")}


async def test_close_pass_sends_the_books_weights_as_whole_shares_and_records_every_stage(stores):
    ops, db = stores
    book_orders(ops, D1, {"AAPL": 0.0476, "MSFT": 0.0476})
    v = Venue()
    out = await lp.LongPaper(db, v, clock=lambda: NOW).run_pass(ops, lambda s: MARKS, "close", D1)
    assert out["sent"] == 2 and out["mode"] == "venue"
    r = rows(db)
    a = r["lp:20261221:close:AAPL"]
    assert (a["side"], a["qty"], a["mark"], a["limit_price"]) == ("BUY", 23, 200.0, 200.4)   # 4,760 // 200
    assert a["broker_order_id"] and a["ack_at"] and a["intended_at"] and a["status"] == "working"
    await lp.LongPaper(db, v, clock=lambda: NOW).sync()
    r = rows(db)
    assert r["lp:20261221:close:AAPL"]["status"] == "filled" and r["lp:20261221:close:MSFT"]["filled_qty"] == 11
    assert lp.positions(db) == {"AAPL": (23, 200.4), "MSFT": (11, 400.8)}
    assert lp.cash(db) == pytest.approx(100_000 - 23 * 200.4 - 11 * 400.8)
    assert await lp.LongPaper(db, v, clock=lambda: NOW).reconcile() == []


async def test_a_second_pass_of_the_same_slot_sends_nothing(stores):
    ops, db = stores
    book_orders(ops, D1, {"AAPL": 0.0476})
    v = Venue()
    p = lp.LongPaper(db, v, clock=lambda: NOW)
    await p.run_pass(ops, lambda s: MARKS, "close", D1)
    out = await p.run_pass(ops, lambda s: MARKS, "close", D1)
    assert out["sent"] == 0 and len(v.orders) == 1


async def test_next_session_a_dropped_call_is_sold_a_renewed_one_is_kept_a_new_one_is_bought(stores):
    ops, db = stores
    book_orders(ops, D1, {"AAPL": 0.0476, "MSFT": 0.0476})
    v = Venue()
    p = lp.LongPaper(db, v, clock=lambda: NOW)
    await p.run_pass(ops, lambda s: MARKS, "close", D1)
    book_orders(ops, D2, {"AAPL": 0.0, "NVDA": 0.0476})          # MSFT renewed: the book writes no order for it
    later = NOW + timedelta(days=1)
    p2 = lp.LongPaper(db, v, clock=lambda: later)
    await p2.run_pass(ops, lambda s: {**MARKS, "MSFT": 404.0}, "close", D2)
    await p2.sync()
    r = rows(db)
    assert r["lp:20261222:close:AAPL"]["side"] == "SELL" and r["lp:20261222:close:AAPL"]["qty"] == 23
    assert r["lp:20261222:close:NVDA"]["side"] == "BUY"
    assert "lp:20261222:close:MSFT" not in r                      # inside the resize band: shares kept
    assert set(lp.positions(db)) == {"MSFT", "NVDA"}


async def test_nothing_is_sent_before_the_book_has_recorded_its_step(stores):
    ops, db = stores
    book_orders(ops, D1, {"AAPL": 0.0476}, state=None)
    v = Venue()
    out = await lp.LongPaper(db, v, clock=lambda: NOW).run_pass(ops, lambda s: MARKS, "close", D1)
    assert out["sent"] == 0 and not v.orders and "has not recorded" in out["outcome"]


async def test_plan_mode_records_intended_orders_and_sends_nothing(stores):
    ops, db = stores
    book_orders(ops, D1, {"AAPL": 0.0476})
    out = await lp.LongPaper(db, None, clock=lambda: NOW).run_pass(ops, lambda s: MARKS, "close", D1)
    r = rows(db)["lp:20261221:close:AAPL"]
    assert out["mode"] == "plan" and "nothing sent" in out["outcome"]
    assert r["mode"] == "plan" and r["broker_order_id"] is None and r["ack_status"] == "planned: not sent"
    assert r["avg_price"] == 200.0 and lp.positions(db)["AAPL"][0] == 23


async def test_a_partial_fill_that_expires_leaves_exactly_the_filled_shares(stores):
    ops, db = stores
    book_orders(ops, D1, {"AAPL": 0.0476})
    v = Venue()
    v.fill_frac, v.final = 0.5, "expired"
    p = lp.LongPaper(db, v, clock=lambda: NOW)
    await p.run_pass(ops, lambda s: MARKS, "close", D1)
    await p.sync()
    r = rows(db)["lp:20261221:close:AAPL"]
    assert r["status"] == "expired" and r["filled_qty"] == 11 and lp.positions(db)["AAPL"][0] == 11
    assert await p.reconcile() == []


async def test_a_broker_reject_is_recorded_and_the_other_orders_still_go(stores):
    ops, db = stores
    book_orders(ops, D1, {"AAPL": 0.0476, "MSFT": 0.0476})
    v = Venue()
    v.reject = {"AAPL"}
    p = lp.LongPaper(db, v, clock=lambda: NOW)
    await p.run_pass(ops, lambda s: MARKS, "close", D1)
    r = rows(db)
    assert r["lp:20261221:close:AAPL"]["status"] == "rejected" and r["lp:20261221:close:MSFT"]["status"] == "working"


async def test_an_unknown_submit_is_resolved_from_the_broker_never_resent(stores):
    ops, db = stores
    book_orders(ops, D1, {"AAPL": 0.0476})
    v = Venue()
    v.unavailable = True                                           # timed out, but the order DID land
    p = lp.LongPaper(db, v, clock=lambda: NOW)
    await p.run_pass(ops, lambda s: MARKS, "close", D1)
    assert rows(db)["lp:20261221:close:AAPL"]["status"] == "unknown"
    v.unavailable = False
    await p.run_pass(ops, lambda s: MARKS, "close", D1)
    assert len(v.orders) == 1 and rows(db)["lp:20261221:close:AAPL"]["status"] == "filled"


async def test_an_order_that_never_reached_the_broker_expires_after_the_grace(stores):
    ops, db = stores
    book_orders(ops, D1, {"AAPL": 0.0476})
    v = Venue()
    v.unavailable = v.drop = True
    await lp.LongPaper(db, v, clock=lambda: NOW).run_pass(ops, lambda s: MARKS, "close", D1)
    await lp.LongPaper(db, v, clock=lambda: NOW + timedelta(minutes=1)).sync()
    assert rows(db)["lp:20261221:close:AAPL"]["status"] == "unknown"
    await lp.LongPaper(db, v, clock=lambda: NOW + timedelta(minutes=3)).sync()
    r = rows(db)["lp:20261221:close:AAPL"]
    assert r["status"] == "expired" and r["reason"] == "never reached the broker" and not lp.positions(db)


async def test_a_reconciliation_difference_stops_entries_and_exits_continue(stores):
    ops, db = stores
    book_orders(ops, D1, {"AAPL": 0.0476})
    v = Venue()
    p = lp.LongPaper(db, v, clock=lambda: NOW)
    await p.run_pass(ops, lambda s: MARKS, "close", D1)
    await p.sync()
    v.pos["AAPL"] = 20                                             # someone else sold 3 of our shares
    book_orders(ops, D2, {"AAPL": 0.0, "NVDA": 0.0476})
    p2 = lp.LongPaper(db, v, clock=lambda: NOW + timedelta(days=1))
    out = await p2.run_pass(ops, lambda s: MARKS, "close", D2)
    r = rows(db)
    assert db.flag(lp.KILL) == "1" and "this ledger 23, broker 20" in out["outcome"]
    assert "lp:20261222:close:NVDA" not in r and r["lp:20261222:close:AAPL"]["side"] == "SELL"


async def test_a_short_weight_in_the_book_is_refused_not_trimmed(stores):
    ops, db = stores
    book_orders(ops, D1, {"AAPL": 0.0476, "MSFT": -0.0476})
    v = Venue()
    out = await lp.LongPaper(db, v, clock=lambda: NOW).run_pass(ops, lambda s: MARKS, "close", D1)
    assert not v.orders and "long only" in out["outcome"]


async def test_the_open_slot_only_exits_what_the_book_exits_at_the_open(stores):
    ops, db = stores
    book_orders(ops, D1, {"AAPL": 0.0476, "MSFT": 0.0476})
    v = Venue()
    p = lp.LongPaper(db, v, clock=lambda: NOW)
    await p.run_pass(ops, lambda s: MARKS, "close", D1)
    await p.sync()
    assert (await p.run_pass(ops, lambda s: MARKS, "open", D2))["sent"] == 0          # no open exit scheduled
    book_orders(ops, D2, {"AAPL": 0.0}, state=None, fill_at="open")
    out = await p.run_pass(ops, lambda s: MARKS, "open", D2)
    assert out["sent"] == 1 and rows(db)["lp:20261222:open:AAPL"]["side"] == "SELL"


def test_plan_refuses_blind_or_oversized_orders():
    legs, notes = lp.plan({"AAPL": 0.5, "MSFT": 0.0476, "ZZZ": 0.0476}, {"JPM": 5}, {"AAPL": 200.0, "MSFT": 400.0},
                          100_000.0)
    assert [(g.symbol, g.side) for g in legs] == [("MSFT", "BUY")]
    assert any("over the leg cap" in n for n in notes) and any("JPM: no price" in n for n in notes)
    legs, notes = lp.plan({"AAPL": 0.6, "MSFT": 0.6}, {}, MARKS, 100_000.0)
    assert not legs and "entries refused" in notes[0]


def test_slot_windows():
    o = datetime(2026, 12, 21, 14, 30, tzinfo=timezone.utc)
    c = datetime(2026, 12, 21, 21, 0, tzinfo=timezone.utc)
    assert lp.slot_for(c - timedelta(minutes=8), o, c) == "close"
    assert lp.slot_for(c - timedelta(seconds=60), o, c) is None
    assert lp.slot_for(c - timedelta(minutes=11), o, c) is None
    assert lp.slot_for(o + timedelta(minutes=2), o, c) == "open"
    assert lp.slot_for(o + timedelta(seconds=30), o, c) is None


async def test_comparison_with_the_simulated_book_and_the_state_contract(stores):
    ops, db = stores
    book_orders(ops, D1, {"AAPL": 0.0476})
    v = Venue()
    p = lp.LongPaper(db, v, clock=lambda: NOW)
    await p.run_pass(ops, lambda s: MARKS, "close", D1)
    await p.sync()
    await p.reconcile()
    assert report.compare(db, ops)["awaiting_book_settlement"] == 1                  # book not settled: never guessed
    with ops.tx() as c:
        c.execute("UPDATE book_orders SET status='filled', fill_price=200.0")
    cmp_ = report.compare(db, ops)
    assert cmp_["compared_orders"] == 1 and cmp_["rows"][0]["cost_bp"] == pytest.approx(20.0)
    st = report.state(db, ops, mode="venue", account="x", marks=MARKS)
    json.dumps(st)
    assert st["reconcile"]["ok"] and st["order_counts"] == {"filled": 1} and st["positions"][0]["qty"] == 23
    assert report.needs_lines(st, D1.isoformat()) == []
    assert "no close pass" in report.needs_lines(st, D2.isoformat())[0]
    assert report.needs_lines(None, None) == ["megacap long paper rehearsal: no state file was written"]


async def test_an_order_that_catches_up_to_a_holding_the_book_already_had_is_not_awaiting_settlement(stores):
    """First production pass, 2026-12-21: the book held UNH from an earlier session and wrote no order that day. The
    rehearsal's buy was counted as awaiting a settlement that could never come."""
    ops, db = stores
    book_orders(ops, D1, {"AAPL": 0.0476})
    p = lp.LongPaper(db, Venue(), clock=lambda: NOW)
    await p.run_pass(ops, lambda s: MARKS, "close", D1)
    await p.sync()
    with ops.tx() as c:
        c.execute("UPDATE book_orders SET fill_session='2026-01-02'")          # the book's order was an earlier session's
    out = report.compare(db, ops)
    assert out["no_book_order"] == 1 and out["awaiting_book_settlement"] == 0 and out["compared_orders"] == 0


async def test_initialization_is_labelled_and_both_returns_start_at_the_first_close(stores):
    """Owner brief #72 (2026-12-22): a catch-up order is initialization, not a signal; the comparison starts at the
    close of the rehearsal's first session for BOTH sides and no earlier fill is invented."""
    ops, db = stores
    book_orders(ops, D1, {"AAPL": 0.0476, "MSFT": 0.0476})
    p = lp.LongPaper(db, Venue(), clock=lambda: NOW)
    await p.run_pass(ops, lambda s: MARKS, "close", D1)
    await p.sync()
    with ops.tx() as c:                                     # AAPL was the book's earlier holding; MSFT its order of D1
        c.execute("UPDATE book_orders SET fill_session='2026-12-18' WHERE symbol='AAPL'")
        c.execute("UPDATE book_orders SET status='filled', fill_price=400.0 WHERE symbol='MSFT'")
        for day, nav in (("2026-12-18", 100_000.0), (D1.isoformat(), 101_000.0), (D2.isoformat(), 102_010.0)):
            c.execute("INSERT INTO book_nav(strategy, session, nav, ret, holdings) VALUES (?,?,?,?,?)",
                      (lp.BOOK, day, nav, 0.0, "{}"))
    p.mark_nav(D1, MARKS, "test")
    kinds = {o["symbol"]: o["kind"] for o in report.state(db, ops, mode="venue", account="x", marks=MARKS)["orders"]}
    assert kinds == {"AAPL": report.CATCH_UP, "MSFT": report.STRATEGY}
    one = report.compare(db, ops)
    assert one["no_book_order"] == 1 and one["compared_orders"] == 1 and one["awaiting_book_settlement"] == 0
    assert one["sessions_since_start"] == 0 and one["paper_return"] == 0.0 and one["book_return"] == 0.0
    p.mark_nav(D2, {k: v * 1.01 for k, v in MARKS.items()}, "test")
    two = report.compare(db, ops)
    assert two["sessions_since_start"] == 1 and D1.isoformat() in two["start"]
    assert two["book_return"] == pytest.approx(0.01)        # from the D1 close, not from the session before it
    assert 0 < two["paper_return"] < 0.01                   # about 9.5% invested, up 1%


async def test_a_fill_that_lands_after_the_order_was_recorded_closed_stops_entries(stores):
    """Cancel / fill race (owner brief #76): the ledger closed the order with 11 shares, the broker then filled the
    rest. The ledger is stale; reconciliation against the broker's positions is what catches it."""
    ops, db = stores
    book_orders(ops, D1, {"AAPL": 0.0476})
    v = Venue()
    v.fill_frac, v.final = 0.5, "expired"
    p = lp.LongPaper(db, v, clock=lambda: NOW)
    await p.run_pass(ops, lambda s: MARKS, "close", D1)
    await p.sync()
    assert rows(db)["lp:20261221:close:AAPL"]["status"] == "expired"
    v.pos["AAPL"] = 23                                             # the remainder filled after all
    assert await p.reconcile() == ["AAPL: this ledger 11, broker 23"] and db.flag(lp.KILL) == "1"


async def test_a_cumulative_quantity_above_the_order_is_capped_and_then_caught_by_reconciliation(stores):
    ops, db = stores
    book_orders(ops, D1, {"AAPL": 0.0476})
    v = Venue()
    p = lp.LongPaper(db, v, clock=lambda: NOW)
    await p.run_pass(ops, lambda s: MARKS, "close", D1)
    o = next(iter(v.orders.values()))
    o["cum"], v.pos["AAPL"] = o["qty"] + 4, o["qty"] + 4            # the broker reports more than was ordered
    o["qty"] = o["cum"]
    await p.sync()
    assert lp.positions(db)["AAPL"][0] == 23                        # never more than this ledger ordered
    assert await p.reconcile() == ["AAPL: this ledger 23, broker 27"] and db.flag(lp.KILL) == "1"


async def test_a_venue_may_answer_the_lookup_asynchronously(stores):
    ops, db = stores
    book_orders(ops, D1, {"AAPL": 0.0476})

    class AsyncLookup(Venue):
        async def lookup(self, cid):                                # the Webull venue's lookup is a coroutine
            return Venue.lookup(self, cid)
    v = AsyncLookup()
    v.unavailable = True
    p = lp.LongPaper(db, v, clock=lambda: NOW)
    await p.run_pass(ops, lambda s: MARKS, "close", D1)
    assert rows(db)["lp:20261221:close:AAPL"]["status"] == "unknown"
    await p.sync()
    assert rows(db)["lp:20261221:close:AAPL"]["status"] == "filled" and len(v.orders) == 1
