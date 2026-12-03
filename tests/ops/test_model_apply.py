"""Applying a model decision to its book (scripts/sms_control.py cmd_model_books, 2026-12-02, owner): a valid decision
is not applied until its book orders are written; a failed book step is retried inside the live slot and escalated;
what a valid decision does not renew is closed; nothing is written after the close; a restart repeats nothing."""
from __future__ import annotations

import json
import sys
from datetime import date, datetime, timedelta
from pathlib import Path

import pytest

from sgt.ops import book, model_books as mb
from sgt.ops.store import OpsStore

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
import sms_control as sc  # noqa: E402

D = date(2026, 12, 3)                                   # a full session (16:00 close)
PREV = date(2026, 12, 2)


class FakeSms:
    def __init__(self):
        self.sent: list[str] = []

    def send(self, text):
        self.sent.append(text)

    def close(self):
        pass


class Clock:
    """A clock the retry loop moves: every sleep advances it."""

    def __init__(self, h, m, s=0):
        self.now = datetime(D.year, D.month, D.day, h, m, s, tzinfo=sc.ET)
        self.slept: list[float] = []

    def __call__(self):
        return self.now

    def sleep(self, seconds):
        self.slept.append(seconds)
        self.now += timedelta(seconds=seconds)


@pytest.fixture()
def db(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    return OpsStore(tmp_path / "ops.db")


@pytest.fixture()
def sms(monkeypatch):
    s = FakeSms()
    monkeypatch.setattr(sc, "Sms", lambda: s)
    return s


def decide(folder, positions, *, d=D, at=(15, 50, 30), mode="realtime"):
    p = Path("reports") / folder
    p.mkdir(parents=True, exist_ok=True)
    w = datetime(d.year, d.month, d.day, *at, tzinfo=sc.ET)
    (p / f"{d}.json").write_text(json.dumps({"date": d.isoformat(), "mode": mode, "written_at": w.isoformat(),
                                             "positions": {s: {"position": v} for s, v in positions.items()}}))


def holds(db, strategy, holdings, session=PREV, nav=100_000.0):
    with db.tx() as c:
        c.execute("INSERT INTO book_nav(strategy, session, nav, ret, holdings) VALUES (?,?,?,?,?)",
                  (strategy, session.isoformat(), nav, 0.0, json.dumps(holdings)))


def orders(db):
    with db.tx() as c:
        return [(r["strategy"], r["symbol"], r["target"], r["fill_session"]) for r in c.execute(
            "SELECT strategy, symbol, target, fill_session FROM book_orders ORDER BY id")]


def sizing(monkeypatch, fail_first=0, always=False):
    """megacap_targets without price history: 10% a call. Raises on its first ``fail_first`` calls, or always."""
    calls = {"n": 0}

    def targets(positions):
        calls["n"] += 1
        if always or calls["n"] <= fail_first:
            raise ConnectionError("price request failed")
        return {s: 0.1 * p for s, p in positions.items()}
    monkeypatch.setattr(sc, "megacap_targets", targets)
    return calls


def test_a_step_that_raises_is_retried_in_the_slot_and_the_decision_is_applied_once(db, sms, monkeypatch):
    decide("megacap_ext/decisions", {"AMD": 1, "JPM": -1, "WMT": 0})
    holds(db, "megacap_ext", {"WMT": 0.2})
    calls = sizing(monkeypatch, fail_first=2)
    clock = Clock(15, 52)
    assert sc.cmd_model_books(db, only=("megacap_ext",), sleep=clock.sleep, clock=clock) == 0
    assert calls["n"] == 3 and clock.slept == [sc.RETRY_EVERY] * 2
    assert sorted(orders(db)) == [("megacap_ext", "AMD", 0.1, str(D)), ("megacap_ext", "JPM", -0.1, str(D)),
                                  ("megacap_ext", "WMT", 0.0, str(D))]
    assert db.flag(f"done:megacap_ext:{D}") == "1" and mb.state(db, "megacap_ext", D)["state"] == mb.APPLIED
    assert len(sms.sent) == 1 and "FAILED" not in sms.sent[0]              # the one order text, no failure text
    # a second run (a restart inside the slot) repeats nothing
    assert sc.cmd_model_books(db, only=("megacap_ext",), sleep=clock.sleep, clock=clock) == 0
    assert len(orders(db)) == 3 and len(sms.sent) == 1 and calls["n"] == 3


def test_a_valid_decision_whose_step_never_succeeds_closes_only_what_it_does_not_renew(db, sms, monkeypatch, capsys):
    """Not marked done, not left as it was, and not flattened: AMD is renewed by today's call and stays; JPM was called
    flat and TSLA the other way, so both are closed (the existing rule); NVDA is a new call that could not be sized."""
    decide("megacap_ext/decisions", {"AMD": 1, "JPM": 0, "TSLA": 1, "NVDA": 1})
    holds(db, "megacap_ext", {"AMD": 0.13, "JPM": 0.25, "TSLA": -0.2})
    sizing(monkeypatch, always=True)
    clock = Clock(15, 57)
    before = Path(f"reports/megacap_ext/decisions/{D}.json").read_text()
    assert sc.cmd_model_books(db, only=("megacap_ext",), sleep=clock.sleep, clock=clock) == 1
    assert clock.now < datetime(D.year, D.month, D.day, 16, 0, tzinfo=sc.ET)          # stopped before the close
    assert len(clock.slept) >= 5 and sorted(orders(db)) == [("megacap_ext", "JPM", 0.0, str(D)),
                                                            ("megacap_ext", "TSLA", 0.0, str(D))]
    assert db.flag(f"done:megacap_ext:{D}") is None                                   # the day is NOT complete
    st = mb.state(db, "megacap_ext", D)
    assert st["state"] == mb.FAILED and "decision valid" in st["detail"] and "ConnectionError" in st["detail"]
    assert "not renewed): JPM, TSLA" in st["detail"] and "(renewed): AMD" in st["detail"]
    assert "not opened: NVDA" in st["detail"]
    assert len(sms.sent) == 1 and sms.sent[0].startswith("[SGT] MODEL BOOK STEP FAILED. megacap 15: decision valid")
    assert Path(f"reports/megacap_ext/decisions/{D}.json").read_text() == before      # the signal is not erased
    assert "!!! megacap 15: decision valid" in capsys.readouterr().out
    # the nightly check tells a decision that was not applied from a day with no decision
    assert mb.unbacked(db, "megacap_ext", D) == "the 12-03 decision was valid but was not applied to the book " \
                                                 "(book step failed)"
    line = mb.open_problems(db, D)[0]
    assert line.startswith("megacap_ext holds AMD long 13% after the 12-03 close:") and "$13,000 long, $0 short" in line
    assert "recovery job closes what is not renewed at the next session's official open" in line
    assert "overnight move is carried in full" in line and "harmless" not in line
    db.set_flag(mb.RECOVERY_OFF, "1")                                                 # switched off: said so
    assert "nothing closes it before the book's next closing run (next-open recovery is switched off)" in \
        mb.open_problems(db, D)[0]


def test_no_decision_is_a_different_outcome_the_book_is_closed_and_the_step_succeeds(db, sms, monkeypatch):
    decide("megacap_ext/decisions", {"AMD": 1}, d=PREV)                               # yesterday's file only
    holds(db, "megacap_ext", {"AMD": 0.13})
    sizing(monkeypatch, always=True)                                                  # never reached
    clock = Clock(15, 52)
    assert sc.cmd_model_books(db, only=("megacap_ext",), sleep=clock.sleep, clock=clock) == 0
    assert orders(db) == [("megacap_ext", "AMD", 0.0, str(D))] and clock.slept == []
    st = mb.state(db, "megacap_ext", D)
    assert st["state"] == mb.CLOSED and "AMD" in st["detail"]
    assert sc.cmd_model_books(db, only=("megacap_ext",), sleep=clock.sleep, clock=clock) == 0
    assert len(orders(db)) == 1 and len(sms.sent) == 1 and "AMD" in mb.state(db, "megacap_ext", D)["detail"]


def test_the_long_call_book_keeps_renewed_calls_and_closes_the_rest_when_its_step_fails(db, sms, monkeypatch):
    decide("megacap_forward/decisions", {"MSFT": 1, "NVDA": -1})
    decide("megacap_ext/decisions", {"AMD": 0, "JPM": 1, "LLY": 1})
    holds(db, sc.LONG_BOOK, {"AMD": 0.0476, "JPM": 0.0476, "MSFT": 0.0476})
    from sgt.megacap import longonly
    monkeypatch.setattr(longonly, "ledger", lambda root: (_ for _ in ()).throw(OSError("ledger unreadable")))
    clock = Clock(15, 58)
    assert sc.cmd_model_books(db, only=(sc.LONG_BOOK,), sleep=clock.sleep, clock=clock) == 1
    assert orders(db) == [(sc.LONG_BOOK, "AMD", 0.0, str(D))]                         # called flat today: closed
    d = mb.state(db, sc.LONG_BOOK, D)["detail"]
    assert "(renewed): JPM, MSFT" in d and "not opened: LLY" in d and "NVDA" not in d  # a short call is no long call


def test_the_close_passing_during_the_retries_writes_nothing_retrospective(db, sms, monkeypatch):
    decide("megacap_ext/decisions", {"AMD": 0})
    holds(db, "megacap_ext", {"AMD": 0.13})
    clock = Clock(15, 59, 20)

    def slow(positions):
        clock.now += timedelta(seconds=50)                 # the price request hangs past 16:00
        raise TimeoutError("timed out")
    monkeypatch.setattr(sc, "megacap_targets", slow)
    assert sc.cmd_model_books(db, only=("megacap_ext",), sleep=clock.sleep, clock=clock) == 1
    assert orders(db) == [] and db.flag(f"done:megacap_ext:{D}") is None
    st = mb.state(db, "megacap_ext", D)
    assert st["state"] == mb.FAILED and "session closed before it succeeded" in st["detail"]
    assert "still holds AMD long 13%" in st["detail"] and len(sms.sent) == 1


def test_the_retry_loop_is_bounded_even_when_the_clock_does_not_move(db, sms, monkeypatch):
    decide("megacap_ext/decisions", {"AMD": 1})
    calls = sizing(monkeypatch, always=True)
    at = datetime(D.year, D.month, D.day, 15, 52, tzinfo=sc.ET)
    assert sc.cmd_model_books(db, now=at, only=("megacap_ext",), sleep=lambda s: None) == 1
    assert calls["n"] == sc.MAX_PASSES


def test_the_first_pass_of_the_job_tries_once_and_leaves_a_failure_to_the_full_pass(db, sms, monkeypatch, capsys):
    decide("megacap_forward/decisions", {"MSFT": 1})
    calls = sizing(monkeypatch, fail_first=1)
    clock = Clock(15, 51)
    assert sc.cmd_model_books(db, only=("megacap",), final=False, sleep=clock.sleep, clock=clock) == 0
    assert "the full pass of this job retries it" in capsys.readouterr().out
    assert orders(db) == [] and sms.sent == [] and mb.state(db, "megacap", D) is None and clock.slept == []
    assert sc.cmd_model_books(db, sleep=clock.sleep, clock=clock) == 0                # the full pass: all three steps
    assert calls["n"] == 2 and ("megacap", "MSFT", 0.1, str(D)) in orders(db)
    assert mb.state(db, "megacap", D)["state"] == mb.APPLIED


# --- a restart (boot runs the same steps) -------------------------------------------------------------------------------

def _applied_day(db, monkeypatch):
    decide("megacap_forward/decisions", {"MSFT": 1, "NVDA": -1})
    decide("megacap_ext/decisions", {"AMD": 1, "JPM": 0})
    holds(db, "megacap_ext", {"JPM": 0.25})
    sizing(monkeypatch)
    clock = Clock(15, 51)
    assert sc.cmd_model_books(db, sleep=clock.sleep, clock=clock) == 0
    return clock


@pytest.mark.parametrize("h, m", [(15, 53), (15, 59), (16, 0), (16, 20), (20, 30)])
def test_a_restart_after_the_steps_ran_writes_no_duplicate_and_closes_no_renewed_call(db, sms, monkeypatch, h, m):
    _applied_day(db, monkeypatch)
    was, texts = orders(db), list(sms.sent)
    held = {s: book.projected(db, s) for s in ("megacap", "megacap_ext", sc.LONG_BOOK)}
    assert held["megacap_ext"] == {"AMD": 0.1} and held[sc.LONG_BOOK]                 # renewed calls are scheduled
    clock = Clock(h, m)
    assert sc.cmd_megacap(db, now=clock()) == 0                                       # boot: job megacap ...
    assert sc.cmd_model_books(db, sleep=clock.sleep, clock=clock) == 0                # ... then job megacaphalf
    assert orders(db) == was and sms.sent == texts and clock.slept == []
    assert {s: book.projected(db, s) for s in held} == held


@pytest.mark.parametrize("when", [datetime(2026, 12, 3, 16, 0, 5), datetime(2026, 12, 3, 20, 30),
                                  datetime(2026, 12, 4, 3, 15), datetime(2026, 12, 4, 8, 0)])
def test_a_restart_after_the_close_never_writes_an_order_for_a_decision_that_was_not_applied(db, sms, monkeypatch, when):
    """The 15:50 job died before its book steps: a valid decision, stale holdings. After the close nothing may be
    written (an order dated to that session would be filled at its close in the evening mark: retrospective)."""
    decide("megacap_forward/decisions", {"MSFT": 1})
    decide("megacap_ext/decisions", {"AMD": 1, "JPM": 0})
    for s, h in (("megacap", {"NVDA": -0.11}), ("megacap_ext", {"JPM": 0.25}), (sc.LONG_BOOK, {"JPM": 0.0476})):
        holds(db, s, h)
    sizing(monkeypatch)
    now = when.replace(tzinfo=sc.ET)
    assert sc.cmd_megacap(db, now=now) == 0
    assert sc.cmd_model_books(db, now=now, sleep=lambda s: None) == 0
    assert orders(db) == [] and sms.sent == []
    assert mb.unbacked(db, "megacap_ext", D).startswith("the 12-03 decision was valid but was not applied")
    assert "(book step did not run)" in mb.unbacked(db, "megacap_ext", D)


def test_a_restart_inside_the_slot_with_a_decision_not_yet_applied_applies_it_once(db, sms, monkeypatch):
    decide("megacap_ext/decisions", {"AMD": 1, "JPM": 0})
    holds(db, "megacap_ext", {"JPM": 0.25})
    sizing(monkeypatch)
    clock = Clock(15, 58)
    for _ in range(2):
        assert sc.cmd_model_books(db, only=("megacap_ext",), sleep=clock.sleep, clock=clock) == 0
    assert sorted(orders(db)) == [("megacap_ext", "AMD", 0.1, str(D)), ("megacap_ext", "JPM", 0.0, str(D))]


def test_a_step_that_raises_outside_the_slot_fails_the_job_and_touches_nothing(db, sms, monkeypatch, capsys):
    monkeypatch.setattr(sc, "cmd_megacap_ext", lambda db, now=None: (_ for _ in ()).throw(RuntimeError("locked")))
    holds(db, "megacap_ext", {"JPM": 0.25})
    clock = Clock(12, 50)
    assert sc.cmd_model_books(db, sleep=clock.sleep, clock=clock) == 1
    assert "outside the live slot" in capsys.readouterr().out
    assert orders(db) == [] and sms.sent == [] and mb.state(db, "megacap_ext", D) is None and clock.slept == []


# --- after the close: the exposure is named at once, and nothing is closed ----------------------------------------------

def test_the_post_close_check_texts_the_dollars_once_and_closes_nothing(db, sms, capsys):
    decide("megacap_forward/decisions", {"MSFT": 1})
    db.set_flag(f"done:megacap:{D}", "1")
    holds(db, "megacap", {"MSFT": 0.25}, session=D)
    holds(db, "megacap_ext", {"AMD": 0.0923, "JPM": 0.25, "WMT": -0.25}, session=D, nav=98_000.0)
    before = datetime(D.year, D.month, D.day, 13, 5, tzinfo=sc.ET)
    assert sc.cmd_lifecycle(db, now=before) == 0 and sms.sent == []                   # the session is still open
    after = before.replace(hour=16, minute=5)
    assert sc.cmd_lifecycle(db, now=after) == 0
    assert len(sms.sent) == 1 and sms.sent[0].startswith("[SGT] MODEL BOOK HOLDS CALLS NOBODY RENEWED. megacap_ext holds")
    assert "no live decision 12-03" in sms.sent[0] and "$33,545 long, $24,500 short" in sms.sent[0]
    assert "Nothing is closed tonight" in sms.sent[0] and "megacap holds" not in sms.sent[0]
    assert "recovery job closes what is not renewed at the next session's official open" in sms.sent[0]
    assert sc.cmd_lifecycle(db, now=after.replace(minute=30)) == 0 and len(sms.sent) == 1     # once per session
    assert orders(db) == [] and "!!! megacap_ext holds" in capsys.readouterr().out


def test_step_failure_texts_cannot_use_up_the_post_close_exposure_text(db, sms):
    from sgt.ops.store import utcnow
    for _ in range(sc.STEP_TEXT_CAP):                                                 # a bad 15:50: the limit is reached
        db.audit("model_book_step_text", n=1)
    holds(db, "megacap_ext", {"AMD": 0.1}, session=D)
    after = datetime(D.year, D.month, D.day, 16, 5, tzinfo=sc.ET)
    assert db.count_events("model_book_step_text", utcnow() - timedelta(hours=1)) == sc.STEP_TEXT_CAP
    assert sc.cmd_lifecycle(db, now=after) == 0 and len(sms.sent) == 1 and "NOBODY RENEWED" in sms.sent[0]


def test_the_post_close_check_is_quiet_when_every_book_is_backed_and_fails_when_its_text_does_not_go(db, monkeypatch):
    quiet = FakeSms()
    monkeypatch.setattr(sc, "Sms", lambda: quiet)
    after = datetime(D.year, D.month, D.day, 16, 5, tzinfo=sc.ET)
    assert sc.cmd_lifecycle(db, now=after) == 0 and quiet.sent == []
    holds(db, "megacap_ext", {"AMD": 0.1}, session=D)

    class Down(FakeSms):
        def send(self, text):
            raise RuntimeError("no route")
    monkeypatch.setattr(sc, "Sms", lambda: Down())
    assert sc.cmd_lifecycle(db, now=after) == 1 and db.flag(f"lifecycle_text:{D}") is None
    monkeypatch.setattr(sc, "Sms", lambda: quiet)
    assert sc.cmd_lifecycle(db, now=after) == 0 and len(quiet.sent) == 1              # the next run sends it
