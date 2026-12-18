from __future__ import annotations

import json
import unicodedata
from datetime import date, datetime, timezone
from pathlib import Path

import pytest

from sgt.ops import approvals
from sgt.ops.store import OpsStore, iso
from sgt.pilot import book_real, ledger
from sgt.pilot.executor import Pilot

from tests.pilot.test_executor import FakeBroker

MARKS = {"SPY": 600.0, "IEF": 95.0}
ASK = datetime(2026, 11, 9, 15, 0, tzinfo=timezone.utc)            # 10:00 ET
EXEC = datetime(2026, 11, 9, 20, 46, tzinfo=timezone.utc)          # 15:46 ET


class Env:
    def __init__(self, tmp_path: Path) -> None:
        self.db = OpsStore(tmp_path / "ops.db")
        self.b = FakeBroker()
        self.now = ASK
        self.pilot = Pilot(self.db, self.b, clock=lambda: self.now, adapter_lookup=lambda cid: None)
        self.texts: list[str] = []

    async def run(self, now: datetime):
        self.now = now
        return await book_real.run(self.pilot, self.db, self.texts.append, lambda syms: dict(MARKS), now=now)

    def approve(self, strategy: str, ok: bool = True) -> None:
        row = approvals.latest(self.db, f"pilot:{strategy}", self.now.astimezone(approvals.ET).date().isoformat())
        with self.db.tx() as c:
            c.execute("UPDATE approvals SET status=? WHERE id=?", ("approved" if ok else "rejected", row["id"]))

    def fill_all(self) -> None:
        for o in list(self.b.orders.values()):
            if o["cum"] < o["intent"].qty:
                self.b.fill(o["intent"].client_order_id, o["intent"].qty, o["intent"].limit_price or 600.0)


@pytest.fixture
def env(tmp_path):
    return Env(tmp_path)


async def test_6040_asks_then_buys_in_close_window_split_under_per_order_cap(env):
    assert await env.run(ASK) == ["6040: asked"]
    assert env.b.sent == [] and "REAL 60/40" in unicodedata.normalize("NFKC", env.texts[-1])
    env.approve("6040")
    await env.run(datetime(2026, 11, 9, 19, 0, tzinfo=timezone.utc))          # approved but not yet the window
    assert env.b.sent == []
    await env.run(EXEC)
    spy = [i for i in env.b.sent if i.symbol == "SPY"]
    ief = [i for i in env.b.sent if i.symbol == "IEF"]
    assert sum(i.qty for i in spy) == 3 and sum(i.qty for i in ief) == 16       # $2,400 / $1,600 less headroom
    assert all(i.qty * i.limit_price <= ledger.PER_ORDER for i in env.b.sent)
    assert len({i.client_order_id for i in env.b.sent}) == len(env.b.sent)
    n = len(env.b.sent)
    await env.run(datetime(2026, 11, 9, 20, 51, tzinfo=timezone.utc))          # rerun: no duplicates
    assert len(env.b.sent) == n
    env.fill_all()
    await env.run(datetime(2026, 11, 9, 20, 56, tzinfo=timezone.utc))
    assert {p.symbol: p.qty for p in ledger.positions(env.db, "6040")} == {"SPY": 3, "IEF": 16}
    # next session in the same month: holds, no new ask
    env.texts.clear()
    assert await env.run(datetime(2026, 11, 10, 15, 0, tzinfo=timezone.utc)) == []


async def test_rejected_or_unanswered_entry_sends_nothing(env):
    await env.run(ASK)
    env.approve("6040", ok=False)
    await env.run(EXEC)
    assert env.b.sent == []


async def test_tom_follows_the_approved_paper_schedule_and_exits_without_asking(env):
    env.now = ASK
    with env.db.tx() as c:
        c.execute("INSERT INTO book_orders(strategy, symbol, target, fill_session, source, status, created_at) "
                  "VALUES ('tom','SPY',1.0,'2026-11-09','approved','scheduled',?)", (iso(ASK),))
    ledger.init(env.db)
    env.db.set_flag("pilot_6040_month", "2026-11")
    with env.db.tx() as c:                                                   # 60/40 already held: only TOM acts
        c.execute("INSERT INTO pilot_positions VALUES ('6040','SPY',3,600,?), ('6040','IEF',16,95,?)",
                  (iso(ASK), iso(ASK)))
    env.b.positions = {"SPY": 3, "IEF": 16}
    assert await env.run(ASK) == ["tom: asked"]
    env.approve("tom")
    await env.run(EXEC)
    assert [(i.symbol, i.qty, i.side.value) for i in env.b.sent] == [("SPY", 3, "buy")]
    env.fill_all()
    # exit day: paper schedule goes to 0 -> real sell goes out in the window with no approval
    with env.db.tx() as c:
        c.execute("INSERT INTO book_orders(strategy, symbol, target, fill_session, source, status, created_at) "
                  "VALUES ('tom','SPY',0.0,'2026-11-10','approved','scheduled',?)", (iso(ASK),))
    await env.run(datetime(2026, 11, 10, 20, 46, tzinfo=timezone.utc))
    sells = [i for i in env.b.sent if i.side.value == "sell"]
    assert [(i.symbol, i.qty) for i in sells] == [("SPY", 3)] and sells[0].client_order_id.startswith("pilot:tom:")


async def test_half_day_window_and_closed_days(env):
    assert await env.run(datetime(2026, 11, 26, 15, 0, tzinfo=timezone.utc)) == []    # Thanksgiving
    await env.run(datetime(2026, 11, 27, 15, 0, tzinfo=timezone.utc))
    env.approve("6040")
    await env.run(datetime(2026, 11, 27, 17, 46, tzinfo=timezone.utc))                  # 12:46 ET, 13:00 close
    assert env.b.sent
    assert await env.run(datetime(2026, 11, 27, 17, 58, tzinfo=timezone.utc)) == []    # past the cutoff


async def test_reconcile_mismatch_texts_and_blocks(env):
    ledger.init(env.db)
    with env.db.tx() as c:
        c.execute("INSERT INTO pilot_positions VALUES ('6040','SPY',3,600,?)", (iso(ASK),))
    env.b.positions = {}
    await env.run(ASK)
    assert any("differ from Schwab" in unicodedata.normalize("NFKC", t) for t in env.texts) and env.db.flag(ledger.KILL_FLAG) == "1"


def _schedule_tom(db, session="2026-11-09", target=1.0):
    with db.tx() as c:
        c.execute("INSERT INTO book_orders(strategy, symbol, target, fill_session, source, status, created_at) "
                  "VALUES ('tom','SPY',?,?,'approved','scheduled',?)", (target, session, iso(ASK)))


async def test_paper_rehearsal_reads_targets_from_one_store_and_writes_ledger_to_another(tmp_path, monkeypatch):
    """Rehearsal (brief #68): TARGET read from the ops store, LEDGER written to a separate store, auto-approved
    (no approval request), the auto-approval recorded in the audit."""
    targets = OpsStore(tmp_path / "ops.db")                   # the simulated TOM book / book_orders live here
    ledger_db = OpsStore(tmp_path / "ledger.db")             # the pilot ledger lives in a DIFFERENT file
    ledger.init(ledger_db)
    _schedule_tom(targets)                                    # the TOM schedule is ONLY in the targets store
    monkeypatch.setattr(book_real, "_is_paper_venue", lambda p: True)   # stand in for the Alpaca paper venue
    b = FakeBroker()
    pilot = Pilot(ledger_db, b, clock=lambda: EXEC, adapter_lookup=lambda cid: None)
    texts: list[str] = []
    out = await book_real.run(pilot, ledger_db, texts.append, lambda syms: dict(MARKS), now=EXEC,
                              targets_db=targets, strategies=("tom",), auto_approve=True, venue="alpaca paper")
    assert out and all(i.side.value == "buy" and i.symbol == "SPY" for i in b.sent)
    assert sum(i.qty for i in b.sent) == 3                    # $2,000 tom sub-cap / $600, less headroom
    assert approvals.latest(ledger_db, "pilot:tom", "2026-11-09") is None   # no approval request was made
    assert not any("Reply" in t for t in texts)              # no approval text
    since = datetime(2000, 1, 1, tzinfo=timezone.utc)
    assert ledger_db.count_events("pilot_paper_auto_approved", since) == 1
    # the fill lands in the LEDGER store, never the targets store
    for o in list(b.orders.values()):
        b.fill(o["intent"].client_order_id, o["intent"].qty, o["intent"].limit_price or 600.0)
    await pilot.sync()
    assert {p.symbol: p.qty for p in ledger.positions(ledger_db, "tom")} == {"SPY": 3}
    with targets.read() as c:                                 # the pilot ledger was never touched in the targets store
        tables = {r["name"] for r in c.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    assert "pilot_positions" not in tables and "pilot_orders" not in tables


async def test_auto_approve_is_refused_for_a_non_paper_broker(env):
    """Structural guard: auto_approve is honoured ONLY for the paper venue, so a non-paper (real-money) broker asks
    for approval and sends nothing, even when auto_approve=True is passed."""
    _schedule_tom(env.db)
    ledger.init(env.db)
    out = await book_real.run(env.pilot, env.db, env.texts.append, lambda syms: dict(MARKS), now=ASK,
                              strategies=("tom",), auto_approve=True)
    assert out == ["tom: asked"] and env.b.sent == []
    assert approvals.latest(env.db, "pilot:tom", "2026-11-09") is not None
    since = datetime(2000, 1, 1, tzinfo=timezone.utc)
    assert env.db.count_events("pilot_paper_auto_approved", since) == 0


def test_approved_quantities_bound_what_is_sent():
    # the payload is what the owner saw; the job never buys more than that
    diff = {"SPY": 3, "IEF": 16}
    assert json.loads(json.dumps({"strategy": "6040", "diff": diff}))["diff"] == diff
    assert book_real._diff({"SPY": 3}, {"SPY": 3, "IEF": 0}, MARKS) == {}
    assert book_real._diff({"SPY": 3}, {"SPY": 0}, MARKS) == {"SPY": -3}
    assert book_real._shares(4_000, book_real.WEIGHTS_6040, MARKS) == {"SPY": 3, "IEF": 16}
    with pytest.raises(ValueError):
        book_real._shares(4_000, {"SPY": 1.0}, {})
    assert date(2026, 11, 27).isoformat() == "2026-11-27"


async def test_the_loss_limit_stops_real_entries_once_and_lets_exits_go(env):
    """2026-12-18 (owner brief #68): a real strategy that has lost its limit on actual fills opens nothing new; the
    owner is told once; a position it still holds is still sold."""
    ledger.init(env.db)
    env.db.set_flag("pilot_6040_month", "2026-11")
    with env.db.tx() as c:                                                   # 60/40 held and in line: only TOM acts
        c.execute("INSERT INTO pilot_positions VALUES ('6040','SPY',3,600,?), ('6040','IEF',16,95,?)",
                  (iso(ASK), iso(ASK)))
        for cid, side, px in (("pilot:tom:20261001:SPY0", "BUY", 700.0), ("pilot:tom:20261006:SPY0", "SELL", 630.0)):
            c.execute("INSERT INTO pilot_orders(client_order_id, strategy, symbol, side, qty, limit_price, order_type, "
                      "opening, status, filled_qty, avg_price, created_at, updated_at) VALUES (?, 'tom', 'SPY', ?, 3, "
                      "?, 'limit', ?, 'filled', 3, ?, ?, ?)", (cid, side, px, int(side == "BUY"), px, iso(ASK), iso(ASK)))
    env.b.positions = {"SPY": 3, "IEF": 16}
    assert ledger.realized(env.db, "tom") == -210.0
    _schedule_tom(env.db)
    assert await env.run(ASK) == ["tom: loss limit reached, no entry"]
    assert await env.run(EXEC) == ["tom: loss limit reached, no entry"]
    stops = [t for t in env.texts if "stopped" in unicodedata.normalize("NFKC", t)]
    assert len(stops) == 1 and "$210" in stops[0] and "$200" in stops[0] and "Exits continue" in stops[0]
    assert env.b.sent == [] and approvals.latest(env.db, "pilot:tom", "2026-11-09") is None
    # a position it still holds is closed all the same
    with env.db.tx() as c:
        c.execute("INSERT INTO pilot_positions VALUES ('tom','SPY',2,600,?)", (iso(ASK),))
        c.execute("UPDATE book_orders SET target=0.0 WHERE strategy='tom'")
    env.b.positions = {"SPY": 5, "IEF": 16}
    await env.run(EXEC)
    assert [(i.symbol, i.qty, i.side.value) for i in env.b.sent] == [("SPY", 2, "sell")]


async def test_a_loss_below_the_limit_changes_nothing(env):
    ledger.init(env.db)
    env.db.set_flag("pilot_6040_month", "2026-11")
    with env.db.tx() as c:
        c.execute("INSERT INTO pilot_positions VALUES ('6040','SPY',3,600,?), ('6040','IEF',16,95,?)",
                  (iso(ASK), iso(ASK)))
        for cid, side, px in (("pilot:tom:20261001:SPY0", "BUY", 700.0), ("pilot:tom:20261006:SPY0", "SELL", 634.0)):
            c.execute("INSERT INTO pilot_orders(client_order_id, strategy, symbol, side, qty, limit_price, order_type, "
                      "opening, status, filled_qty, avg_price, created_at, updated_at) VALUES (?, 'tom', 'SPY', ?, 3, "
                      "?, 'limit', ?, 'filled', 3, ?, ?, ?)", (cid, side, px, int(side == "BUY"), px, iso(ASK), iso(ASK)))
    env.b.positions = {"SPY": 3, "IEF": 16}
    assert ledger.realized(env.db, "tom") == -198.0
    _schedule_tom(env.db)
    assert await env.run(ASK) == ["tom: asked"]


async def test_only_the_selected_strategies_run_on_the_real_path(env):
    _schedule_tom(env.db)
    env.now = ASK
    out = await book_real.run(env.pilot, env.db, env.texts.append, lambda syms: dict(MARKS), now=ASK,
                              strategies=("tom",))
    assert out == ["tom: asked"] and approvals.latest(env.db, "pilot:6040", "2026-11-09") is None
    assert await book_real.run(env.pilot, env.db, env.texts.append, lambda syms: dict(MARKS), now=ASK,
                               strategies=()) == []
