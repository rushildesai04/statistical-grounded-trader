"""The machinery drill (sgt.options.drill): it runs the real step/book/report with a synthetic entry/exit pair on a
SEPARATE ledger; everything it writes is labelled a drill; a drill row can never reach the real book; one drill at a
time; a finished drill is archived before a new one starts; and the real book ignores any drill plan."""
from __future__ import annotations

import json
from datetime import date, datetime, timedelta, timezone
from types import SimpleNamespace

from sgt.options import book as bk
from sgt.options import chain as ch
from sgt.options import drill
from sgt.options import scenarios as sc
from sgt.options import tom_call as tc

UTC = timezone.utc
ENTRY_D = date(2027, 1, 11)      # a Monday session
EXIT_D = date(2027, 1, 13)      # the Wednesday session two days later
ENTRY_NOW = datetime(2027, 1, 11, 20, 56, tzinfo=UTC)   # inside the 15:55-16:00 ET window
HOLD_NOW = datetime(2027, 1, 12, 20, 56, tzinfo=UTC)
EXIT_NOW = datetime(2027, 1, 13, 20, 56, tzinfo=UTC)
DRILL_EVENT = f"opt:tom_call:drill:{ENTRY_D.isoformat()}_{EXIT_D.isoformat()}"
HELD = "SPY   270122C00705000"


def _make_fetch(holder):
    """A live-quote stand-in: an entry chain for the entry window (fromDate != toDate), the held contract's chain for a
    hold / exit (fromDate == toDate). Every quote is 1 s old at receipt."""
    def make(_clock):
        def fetch(_from, _to, strike=None):
            now = holder["now"]
            q = sc.ms(now - timedelta(seconds=1))
            u = sc.underlying(bid=719.95, ask=720.05, quote_ms=q)
            if _from == _to:                                     # held contract: the hold / exit chain
                o = sc.option(705, "2027-01-22", bid=15.0, ask=15.3, bid_size=20, ask_size=22, quote_ms=q)
            else:
                o = sc.option(705, "2027-01-22", bid=12.0, ask=12.4, bid_size=25, ask_size=30, quote_ms=q)
            b = sc.body(u, {"2027-01-22:11": {705.0: o}})
            chain, why = ch.parse_chain(b, "SPY")
            return ch.Fetched(chain, why, now, now)
        return fetch, (lambda: None)
    return make


def _args(action, entry=None, exit_=None):
    return SimpleNamespace(action=action, entry=entry, exit_=exit_, now=None)


def _run(root, action, now, holder, entry=None, exit_=None):
    return drill.main(_args(action, entry, exit_), now, make_fetch=_make_fetch(holder), root=root)


def test_a_drill_runs_the_full_lifecycle_on_its_own_ledger_and_never_touches_the_real_book(tmp_path):
    root = tmp_path / "options_book"
    holder = {"now": ENTRY_NOW}
    assert _run(root, "drill-start", ENTRY_NOW, holder, ENTRY_D.isoformat(), EXIT_D.isoformat()) == 0
    assert drill.plan_path(root).exists() and drill.unfinished(root)

    holder["now"] = ENTRY_NOW
    _run(root, "drill-step", ENTRY_NOW, holder)
    rep = json.loads(drill.report_path(root).read_text())
    assert rep["kind"] == "drill" and rep["kind_note"] == drill.DRILL_NOTE
    assert rep["positions"] and rep["positions"][0]["contract"] == HELD

    holder["now"] = HOLD_NOW
    _run(root, "drill-step", HOLD_NOW, holder)                       # a hold session: a mark, still open
    assert not drill.done_path(root).exists()

    holder["now"] = EXIT_NOW
    _run(root, "drill-step", EXIT_NOW, holder)
    rep = json.loads(drill.report_path(root).read_text())
    assert rep["comparison"]["events_closed"] == 1
    # the exit is booked, but the session has not closed: the drill stays unfinished so the after-close run still
    # happens and the report's session checks get their answer (2026-12-19)
    assert drill.unfinished(root)
    assert {c["role"]: c["state"] for c in rep["checks"]}["exit"] == "incomplete"
    after = datetime(2027, 1, 13, 21, 13, tzinfo=UTC)                # 16:13 ET, after the close
    holder["now"] = after
    _run(root, "drill-step", after, holder)
    rep = json.loads(drill.report_path(root).read_text())
    assert {c["role"]: c["state"] for c in rep["checks"]} == {"entry": "verified", "exit": "verified"}
    assert drill.done_path(root).exists() and not drill.unfinished(root)

    # the real book's ledger and report were never written by the drill
    assert not (root / "book.db").exists() and not (root / "book.json").exists()
    with bk.Book(drill.book_path(root)) as b:                        # the only event is the drill's
        assert [e["event"] for e in b.events()] == [DRILL_EVENT]


def test_only_one_drill_runs_at_a_time(tmp_path):
    root = tmp_path / "options_book"
    holder = {"now": ENTRY_NOW}
    assert _run(root, "drill-start", ENTRY_NOW, holder, ENTRY_D.isoformat(), EXIT_D.isoformat()) == 0
    # a second start while the first is unfinished is refused
    assert _run(root, "drill-start", ENTRY_NOW, holder, "2027-02-01", "2027-02-03") == 2


def test_a_finished_drill_is_archived_when_a_new_one_starts(tmp_path):
    root = tmp_path / "options_book"
    holder = {"now": ENTRY_NOW}
    _run(root, "drill-start", ENTRY_NOW, holder, ENTRY_D.isoformat(), EXIT_D.isoformat())
    for now in (ENTRY_NOW, EXIT_NOW, EXIT_NOW + timedelta(minutes=17)):      # the last run is after the close
        holder["now"] = now
        _run(root, "drill-step", now, holder)
    assert drill.done_path(root).exists()
    # a new start archives the finished drill (history preserved) and begins a fresh one
    assert _run(root, "drill-start", ENTRY_NOW, holder, "2027-02-24", "2027-02-26") == 0
    hist = list((drill.report_path(root).parent / "history").glob("*/plan.json"))
    assert hist, "the finished drill was not archived"
    assert not drill.done_path(root).exists() and drill.unfinished(root)


def test_the_real_book_ignores_any_drill_plan(tmp_path):
    """The date substitution is an explicit EventCalendar handed to step, never a global. The real book builds its own
    turn-of-month calendar and never reads a drill plan, even when one is present on disk."""
    root = tmp_path / "options_book"
    holder = {"now": ENTRY_NOW}
    _run(root, "drill-start", ENTRY_NOW, holder, ENTRY_D.isoformat(), EXIT_D.isoformat())   # a plan is on disk

    real = bk.Book(root / "book.db")
    try:
        real_entry = datetime(2026, 12, 30, 20, 56, tzinfo=UTC)     # the registered turn-of-month entry
        q = sc.ms(real_entry - timedelta(seconds=1))
        b = sc.body(sc.underlying(quote_ms=q),
                    {"2027-01-15:9": {705.0: sc.option(705, "2027-01-15", bid=12.0, ask=12.4, bid_size=25,
                                                       ask_size=30, quote_ms=q)}})
        tc.step(real_entry, book=real, fetch=sc.fetch_from(b, real_entry),
                report_path=root / "book.json", off_path=root / "OFF")      # no events= : the real calendar
        assert [e["event"] for e in real.events()] == ["opt:tom_call:2027-01"]   # not the drill event
        rep = json.loads((root / "book.json").read_text())
        assert rep["kind"] == "book"
    finally:
        real.close()
