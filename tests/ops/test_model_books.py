"""Model-book lifecycle check (sgt.ops.model_books, 2026-12-02): is what a daily model book holds backed by a valid
live decision? 2026-12-01: the 15:50 job skipped the 15-name block, both books kept the calls of 11-30 through the
12-02 session and no report said so."""
from __future__ import annotations

import json
import sys
from datetime import date, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

from sgt.megacap import live
from sgt.ops import digest, model_books as mb, summary
from sgt.ops.store import OpsStore

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
import sms_control as sc  # noqa: E402

ET = ZoneInfo("America/New_York")
MON, TUE, WED = date(2026, 11, 30), date(2026, 12, 1), date(2026, 12, 2)      # three full sessions; FRI before them
FRI = date(2026, 11, 27)                                                      # (a 13:00 close)


@pytest.fixture()
def db(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    return OpsStore(tmp_path / "ops.db")


def nav(db, strategy, session, holdings, nav_=100_000.0, ret=0.0):
    with db.tx() as c:
        c.execute("INSERT INTO book_nav(strategy, session, nav, ret, holdings) VALUES (?,?,?,?,?)",
                  (strategy, session.isoformat(), nav_, ret, json.dumps(holdings)))


def decision(folder, d: date, positions, *, mode="realtime", at=(15, 50, 20), day=None):
    p = Path("reports") / folder
    p.mkdir(parents=True, exist_ok=True)
    w = datetime.combine(day or d, datetime.min.time(), ET).replace(hour=at[0], minute=at[1], second=at[2])
    (p / f"{d}.json").write_text(json.dumps({"date": d.isoformat(), "mode": mode, "written_at": w.isoformat(),
                                             "positions": {s: {"position": v} for s, v in positions.items()}}))
    return p / f"{d}.json"


def applied(db, strategy, d: date):
    """The book step's own mark that the decision of ``d`` was written to the book (sms_control.mark_done)."""
    db.set_flag(f"done:{strategy}:{d}", "1")


def test_the_void_minute_is_the_registered_one_everywhere():
    assert mb.VOID_AFTER == live.VOID_AFTER == sc.MODEL_VOID_AFTER


@pytest.mark.parametrize("body", ["", "{", '{"date": "2026-12-01", "positions": {"AMD": {"posi', "[]", "null",
                                  '{"date": "2026-12-01"}', '{"date": "x", "positions": {"AMD": {"position": 1}}}',
                                  '{"date": "2026-12-01", "positions": {}}',
                                  '{"date": "2026-12-01", "positions": {"AMD": {"pred": 0.1}}}'])
def test_a_file_that_is_not_a_whole_decision_is_no_decision(tmp_path, body):
    p = tmp_path / "2026-12-01.json"
    p.write_text(body)
    assert mb.read_decision(p) is None
    assert mb.read_decision(tmp_path / "missing.json") is None


def test_was_live_is_the_registered_test_asked_about_a_past_session(db):
    ok = json.loads(decision("megacap_ext/decisions", TUE, {"AMD": 1}).read_text())
    assert mb.was_live(ok)
    for kw in ({"mode": "batch"}, {"at": (15, 56, 0)}, {"at": (16, 0, 1)}, {"day": WED}):
        assert not mb.was_live(json.loads(decision("megacap_ext/decisions", TUE, {"AMD": 1}, **kw).read_text())), kw
    assert mb.was_live(json.loads(decision("megacap_ext/decisions", TUE, {"AMD": 1}, at=(15, 55, 59)).read_text()))
    half = json.loads(decision("megacap_ext/decisions", FRI, {"AMD": 1}, at=(13, 30, 0)).read_text())
    assert not mb.was_live(half)                                               # after that day's 13:00 close
    assert not mb.was_live({"date": TUE.isoformat(), "mode": "realtime", "positions": {}})   # no write time: not live


def test_2026_12_01_as_it_happened_the_15_name_and_long_call_books_are_named(db):
    """The runner's state on the night of 12-01: six-name set decided live; the 15-name day exists only as a batch
    file written after midnight; both books still hold the calls filled at the 11-30 close."""
    decision("megacap_forward/decisions", TUE, {"MSFT": 1, "NVDA": -1, "AAPL": 0})
    decision("megacap_ext/decisions", TUE, {"COST": 1, "LLY": 1, "AMD": 0, "JPM": 0, "WMT": 0}, mode="batch",
             at=(0, 42, 44), day=WED)
    nav(db, "megacap", TUE, {"MSFT": 0.25, "NVDA": -0.1102})
    nav(db, "megacap_ext", TUE, {"AMD": 0.0923, "JPM": 0.25, "LLY": 0.25, "WMT": -0.25})
    nav(db, "megacap_long", TUE, {"AMD": 0.0476, "JPM": 0.0476, "LLY": 0.0476, "MSFT": 0.0476})
    nav(db, "megacap_overlay", TUE, {"AAPL": 0.1667})                          # not a one-day call book: never flagged
    assert mb.unbacked(db, "megacap", TUE) == "the 12-01 decision was valid but was not applied to the book " \
                                               "(book step did not run)"         # 2026-12-02: no "done" mark yet
    applied(db, "megacap", TUE)                                                # as the runner's 15:50 step marked it
    assert mb.unbacked(db, "megacap", TUE) is None
    assert mb.unbacked(db, "megacap_ext", TUE) == "no live decision 12-01"
    assert mb.unbacked(db, "megacap_long", TUE) == "no live decision 12-01"     # needs BOTH sets live
    assert mb.unbacked(db, "megacap_overlay", TUE) is None and mb.unbacked(db, "tom", TUE) is None
    lines = mb.open_problems(db, TUE)
    assert len(lines) == 2 and lines[0].startswith("megacap_ext holds AMD long 9%, JPM long 25%, LLY long 25%, "
                                                    "WMT short 25% after the 12-01 close: no live decision 12-01. "
                                                    "Unintended exposure $59,230 long, $25,000 short (paper); "
                                                    "the 09:20 ET recovery job closes what is not renewed at the "
                                                    "next session's official open (paper assumption); the overnight "
                                                    "move is carried in full")
    assert all(x.endswith("its return is not a model call") for x in lines)
    from sgt.ops import needs                                                  # 2026-12-09: the text's wording reads this shape
    assert all(needs._HELD.match(x) for x in lines) and "model books hold positions" in needs.together(lines)[0]
    # the return of the NEXT session is the one made on those calls
    assert mb.carried(db, "megacap_ext", WED) == "no live decision 12-01" and mb.carried(db, "megacap", WED) is None
    assert mb.carried(db, "megacap_ext", TUE) is None                          # 12-01 itself: the 11-30 calls' own day


def test_a_closing_order_written_at_1550_counts_before_the_evening_mark(db):
    nav(db, "megacap_ext", MON, {"AMD": 0.1, "TSLA": -0.2})
    assert mb.unbacked(db, "megacap_ext", TUE) == "no live decision 12-01"      # nothing closed it
    with db.tx() as c:
        for s in ("AMD", "TSLA"):
            c.execute("INSERT INTO book_orders(strategy, symbol, target, fill_session, source, status, created_at) "
                      "VALUES ('megacap_ext', ?, 0.0, ?, 'auto', 'scheduled', 'x')", (s, TUE.isoformat()))
    assert mb.held_after(db, "megacap_ext", TUE) == {} and mb.unbacked(db, "megacap_ext", TUE) is None
    assert mb.held_after(db, "megacap_ext", MON) == {"AMD": 0.1, "TSLA": -0.2}   # the order is not due on 11-30


def test_a_name_held_against_a_live_decision_is_named_and_a_rejected_name_is_not(db):
    decision("megacap_ext/decisions", TUE, {"AMD": 1, "JPM": 0, "WMT": 1, "LLY": -1, "COST": 1})
    nav(db, "megacap_ext", TUE, {"AMD": 0.1, "JPM": 0.25, "WMT": -0.25, "LLY": -0.2})   # COST called, not held: sizing
    applied(db, "megacap_ext", TUE)
    assert mb.unbacked(db, "megacap_ext", TUE) == "JPM, WMT held against the 12-01 decision"
    nav(db, "megacap", TUE, {})
    assert mb.unbacked(db, "megacap", TUE) is None                              # holds nothing: nothing to back


def test_the_return_after_a_weekend_is_checked_against_fridays_decision(db):
    nav(db, "megacap_ext", FRI, {"AMD": 0.1})
    assert mb.previous_session(MON) == FRI
    assert mb.carried(db, "megacap_ext", MON) == "no live decision 11-27"


def test_the_digest_labels_the_return_and_names_the_book_and_the_summary_labels_it_too(db, monkeypatch):
    decision("megacap_forward/decisions", TUE, {"MSFT": 1})
    applied(db, "megacap", TUE)
    nav(db, "megacap", TUE, {"MSFT": 0.25})
    nav(db, "megacap_ext", TUE, {"AMD": 0.1})
    nav(db, "megacap_long", TUE, {"AMD": 0.05, "MSFT": 0.05})
    nav(db, "megacap", WED, {"MSFT": 0.25}, 100_500, 0.005)
    nav(db, "megacap_ext", WED, {"AMD": 0.1}, 101_000, 0.01)
    nav(db, "megacap_long", WED, {"AMD": 0.05, "MSFT": 0.05}, 100_300, 0.003)
    lines, total = digest.model_books(db, WED)
    by = {n: next(x for x in lines if digest.bold(n) in x) for n in ("megacap", "megacap 15", "megacap long stock picks")}
    tag = digest.italic("carried (no live decision 12-01): not a model call")
    assert tag in by["megacap 15"] and tag in by["megacap long stock picks"] and "carried" not in by["megacap"]
    assert total["long stock picks"] == pytest.approx(100_300 - 100_300 / 1.003)      # the book moved: its dollars stay counted
    # no decision on 12-02 either: after tonight's close the three books are named in the "needs you" block
    needs = digest.lifecycle_needs(db, WED, True)
    assert [x.split(" holds")[0] for x in needs] == ["megacap", "megacap_ext", "megacap_long"]
    assert digest.lifecycle_needs(db, WED, False) == []                         # a closed day: nothing to check
    monkeypatch.setattr(summary, "fade_day", lambda *_: {"n": 0, "usd": 0.0})
    monkeypatch.setattr(summary, "long_day", lambda *_: {"n": 0, "usd": 0.0})
    monkeypatch.setattr(summary, "real_day", lambda *_: None)
    text = summary.build(db, WED)
    assert "megacap long stock picks +$300 (carried, no live decision 12-01: not a model call)" in text
    assert "megacap 15 +$1,000 (carried, no live decision 12-01: not a model call)" in text
    assert "megacap +$500 ·" in text or "megacap +$500\n" in text or text.count("megacap +$500 (carried") == 0


def test_a_broken_check_never_hides_a_book_line_and_is_said_in_the_needs_block(db, monkeypatch):
    nav(db, "megacap_ext", WED, {"AMD": 0.1}, 101_000, 0.01)
    monkeypatch.setattr(mb, "carried", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("boom")))
    monkeypatch.setattr(mb, "open_problems", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("boom")))
    lines, _ = digest.model_books(db, WED)
    assert any(digest.bold("megacap 15") in x and "carried" not in x for x in lines)
    assert digest.lifecycle_needs(db, WED, True) == [
        "model books: the check that each book's holdings are backed by today's decision could not run"]
