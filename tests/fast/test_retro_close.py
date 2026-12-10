"""A stop booked afterwards by the official-tape check, and the state that trading decisions read (owner 2026-12-07).

ICCM 2026-12-07: short 1.205 at 09:51:08 ET, stop 1.446. The official tape crossed the stop at 10:01:45; the
one-exchange feed never showed it. The check booked the stop at 10:17:10 with the exit time 10:01:00 (the candle's
start). The owner: "A retrospective replay close must remain distinguishable from an observed live paper exit. ...
'No binding limit released in this example' does not establish safety for other cases. ... Add a regression case
where another alert arrives immediately after the retrospective close."

What is pinned here, for the cases where a limit DOES bind:
- the position leaves the live state when the check DECIDES, never at the back-dated candle time: a limit it was
  filling stays filled until then and is free one second later;
- a second alert on the same stock gets no second short, before or after;
- the long book's lock on the stock ends at the decision, not before;
- the decision line says the booking was retrospective, keeps the two times apart and says what it released;
- the booking does not change which replay the nightly settle runs (the owner's NO, amendment F5).
"""
from __future__ import annotations

import json
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

import pandas as pd
import pytest

from sgt.fast import fade, long_book, tape_check as tc
from sgt.fast.fade_rule import VETO, VETO_EXIT
from sgt.ops.store import OpsStore, iso

ET = ZoneInfo("America/New_York")
DAY = "2026-12-07"
ENTRY, STOP = 1.205, 1.205 * 1.2


def at(hms: str) -> datetime:
    return datetime.fromisoformat(f"{DAY}T{hms}").replace(tzinfo=ET).astimezone(timezone.utc)


@pytest.fixture()
def db(tmp_path):
    return OpsStore(tmp_path / "ops.db")


def iccm(db, status="open", reason=VETO, exit_px=None, exit_at=None) -> int:
    with db.tx() as c:
        return c.execute(
            "INSERT INTO fade_trades(symbol, session, alert_type, posted_at, channel, message_id, status, reason, weight,"
            " est_entry, est_entry_at, est_last, est_last_print_at, est_exit, est_exit_at, created_at) "
            "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            ("ICCM", DAY, "volume_increasing", iso(at("09:50:10")), "-1", 27971, status, reason, 0.0125, ENTRY,
             iso(at("09:51:08")), 1.08, iso(at("10:13:53")), exit_px, None if exit_at is None else iso(exit_at),
             iso(at("09:50:17")))).lastrowid


def tape(symbol, start, end):
    """The official minutes: 10:01 reached 1.47, over the stop."""
    return pd.DataFrame([{"ts": pd.Timestamp(at("10:00:00")), "open": 1.36, "high": 1.43},
                         {"ts": pd.Timestamp(at("10:01:00")), "open": 1.405, "high": 1.47}])


def row(db, rid):
    with db.tx() as c:
        return dict(c.execute("SELECT * FROM fade_trades WHERE id=?", (rid,)).fetchone())


def alert(sym, hms, mid, typ="volume_increasing"):
    return fade.LiveAlert(sym, typ, at(hms), "-1", mid, None)


def decisions(db, state_to):
    with db.tx() as c:
        return [dict(r) for r in c.execute("SELECT * FROM decisions WHERE state_to=? ORDER BY id", (state_to,))]


def test_a_limit_the_short_was_filling_is_free_at_the_decision_and_not_at_the_back_dated_exit_time(db, monkeypatch):
    monkeypatch.setattr(fade, "MAX_OPEN", 1)                        # the limit binds: ICCM is the one open short
    rid = iccm(db)
    # 10:10: the tape crossed the stop nine minutes ago and nothing of ours knows. The position is open: it counts.
    assert fade.on_alert(db, alert("AAAA", "10:10:00", 1), now=at("10:10:05")) == "skipped: runaway guard: 1 open"
    assert tc.check(db, lambda _t: None, tape, now=at("10:16:59")) == 0          # the 10:01 candle is not free yet
    assert fade.on_alert(db, alert("BBBB", "10:16:55", 2), now=at("10:17:00")) == "skipped: runaway guard: 1 open"
    assert tc.check(db, lambda _t: None, tape, now=at("10:17:10")) == 1          # booked afterwards
    r = row(db, rid)
    assert (r["status"], r["reason"], r["est_exit_at"]) == ("est_closed", tc.LATE, iso(at("10:01:00")))
    # one second later another alert arrives: the limit is free, from the decision on
    assert fade.on_alert(db, alert("CCCC", "10:17:08", 3), now=at("10:17:11")).startswith("pending #")
    assert fade.exposure(db) == (1, pytest.approx(fade.WEIGHT))                  # CCCC alone; ICCM no longer counts
    assert fade.caps(db, DAY) == "runaway guard: 1 open"                         # and the limit binds again, on CCCC


def test_a_second_alert_on_the_stock_gets_no_second_short_before_or_right_after_the_booking(db):
    rid = iccm(db)
    assert fade.on_alert(db, alert("ICCM", "10:10:00", 5, "new_high"), now=at("10:10:02")) == "duplicate symbol-session"
    assert tc.check(db, lambda _t: None, tape, now=at("10:17:10")) == 1
    assert fade.on_alert(db, alert("ICCM", "10:17:09", 6, "new_high"), now=at("10:17:11")) == "duplicate symbol-session"
    with db.tx() as c:
        assert c.execute("SELECT COUNT(*) FROM fade_trades WHERE symbol='ICCM'").fetchone()[0] == 1
    assert len(decisions(db, "duplicate")) == 2 and row(db, rid)["status"] == "est_closed"


def test_the_long_books_lock_on_the_stock_ends_at_the_decision_not_at_the_candle_time(db):
    iccm(db)
    assert long_book.short_open(db, "ICCM", DAY) is True                         # 10:02 to 10:17: still locked
    assert tc.check(db, lambda _t: None, tape, now=at("10:17:10")) == 1
    assert long_book.short_open(db, "ICCM", DAY) is False


def test_the_decision_line_says_the_booking_was_retrospective_and_what_it_changed(db):
    rid = iccm(db)
    with db.tx() as c:                                               # a second open short, so the counts are not 1 -> 0
        c.execute("INSERT INTO fade_trades(symbol, session, alert_type, posted_at, channel, message_id, status, reason,"
                  " weight, est_entry, est_entry_at, created_at) VALUES ('ZZZZ',?,'new_high',?,'-1',9,'open',?,0.0125,"
                  "5.0,?,?)", (DAY, iso(at("10:05:00")), VETO, iso(at("10:06:00")), iso(at("10:05:03"))))
    assert tc.check(db, lambda _t: None, lambda s, a, b: tape(s, a, b) if s == "ICCM" else None, now=at("10:17:10")) == 1
    (d,) = [x for x in decisions(db, "est_closed") if x["ref"] == rid]
    f = json.loads(d["facts"])
    assert f["basis"] == tc.BASIS and f["basis"].startswith("retrospective")
    assert f["exit_at"] == iso(at("10:01:00")) and f["decided_at"] == iso(at("10:17:10"))      # two times, kept apart
    assert (f["was_last"], f["was_last_print_at"]) == (1.08, iso(at("10:13:53")))             # the live observation
    assert f["effects"] == {"position_state": "open -> closed at decided_at",
                            "long_lock_on_stock": "released at decided_at", "open_before": 2, "open_after": 1,
                            "gross_before": 0.025, "gross_after": 0.0125}


def test_a_stop_booked_from_the_official_tape_is_labelled_an_accounting_assumption_and_keeps_its_evidence(db):
    """Owner's decision F1 (2026-12-10): "retain delayed official-stop reconstruction as a labeled accounting
    assumption. Preserve the original live observations, detection time, and state-transition evidence. Never
    describe it as protective execution." It also runs while the live feed is unavailable: the line says so."""
    from sgt.fast import feed_health

    rid = iccm(db)
    feed_health.mark(db, at("10:10:00"), "unavailable: HTTP 503")           # the live feed stopped; the position is blind
    sent = []
    assert tc.check(db, sent.append, tape, now=at("10:17:10")) == 1          # the official-tape check still books the stop
    f = json.loads([x for x in decisions(db, "est_closed") if x["ref"] == rid][0]["facts"])
    assert f["assumption"] == tc.ASSUMPTION and f["assumption"].startswith("accounting assumption")
    assert "nothing was protected" in f["assumption"] and "no order was working" in f["assumption"]
    assert f["unmonitored"] == "the live feed was unavailable and the position was unmonitored when this was booked"
    assert f["decided_at"] == iso(at("10:17:10")) and f["official_tape_read_at"] == iso(at("10:17:10"))   # detection time
    assert (f["was_last"], f["was_last_print_at"]) == (1.08, iso(at("10:13:53")))                         # live observation
    assert f["effects"]["position_state"] == "open -> closed at decided_at"                               # state transition
    r = row(db, rid)
    assert json.loads(r["exit_rev"])["replaced"]["est_last"] == 1.08 and feed_health.spans(r["unmonitored"])[0]["to"] is None
    text = sent[0].lower()
    assert "unmonitored" in text and "protect" not in text and "capped" not in text
    # a position that never was unmonitored carries no such note; one that was, earlier, says for how long
    assert tc.unmonitored_note({"unmonitored": None}) is None
    done = json.dumps({"spans": [{"from": iso(at("10:10:00")), "to": iso(at("10:13:00")), "blind_s": 180.0}]})
    assert tc.unmonitored_note({"unmonitored": done}) == "the position had been unmonitored for 3 min earlier (live feed unavailable)"


def test_a_correction_of_a_trade_already_closed_live_changes_no_state_the_gates_read(db):
    rid = iccm(db, "est_closed", "60 min", 1.19, at("10:51:08"))
    assert fade.exposure(db) == (0, 0.0) and long_book.short_open(db, "ICCM", DAY) is False
    assert tc.check(db, lambda _t: None, tape, now=at("10:53:00")) == 1
    f = json.loads([x for x in decisions(db, "est_closed") if x["ref"] == rid][0]["facts"])
    assert f["effects"]["position_state"] == "unchanged (already closed live)"
    assert (f["effects"]["open_before"], f["effects"]["open_after"]) == (0, 0)
    assert (f["was"], f["was_exit"], f["was_exit_at"]) == ("60 min", 1.19, iso(at("10:51:08")))


def test_a_late_stop_correction_does_not_change_which_replay_the_settle_runs_for_an_owner_no(db):
    """Amendment F5: a short the owner closed with NO is settled at the last official close before the NO. The check
    corrects such a trade's live estimate when the tape had crossed the stop first, and rewrites its reason. The
    settle must still find the NO ("Nothing official changes")."""
    rid = iccm(db, "est_closed", VETO_EXIT, 1.10, at("10:12:30"))
    assert fade.owner_no_at(row(db, rid)) == iso(at("10:12:30"))
    assert tc.check(db, lambda _t: None, tape, now=at("10:17:10")) == 1
    r = row(db, rid)
    assert r["reason"] == tc.LATE and r["est_exit_at"] == iso(at("10:01:00"))    # the live estimate is corrected
    assert fade.owner_no_at(r) == iso(at("10:12:30"))                            # the NO is still found, with ITS time
    due = fade.due(db, at("12:30:00"))
    assert fade.owner_no_at(due.set_index("id").loc[rid].to_dict()) == iso(at("10:12:30"))   # as the settle reads it
    # a settled replay that did not reach ITS stop is still labelled the owner's NO, not "60 min"
    assert fade.settled_exit({**r, "entry": 1.235, "cover": 1.12, "entry_ts": iso(at("09:51:00")), "session": DAY}) == VETO_EXIT


def test_owner_no_at_reads_only_a_real_no_and_never_raises():
    assert fade.owner_no_at({"reason": "60 min", "est_exit_at": "2026-12-07T15:51:08+00:00"}) is None
    assert fade.owner_no_at({"reason": tc.LATE, "exit_rev": None}) is None
    assert fade.owner_no_at({"reason": tc.LATE, "exit_rev": "not json"}) is None
    assert fade.owner_no_at({"reason": tc.LATE, "exit_rev": json.dumps({"replaced": {"reason": "60 min"}})}) is None
    assert fade.owner_no_at({"reason": tc.LATE, "exit_rev": json.dumps(["x"])}) is None
    assert fade.owner_no_at({"reason": VETO_EXIT, "est_exit_at": None}) is None              # no time: no early cover
    assert fade.owner_no({"reason": VETO_EXIT, "est_exit_at": None}) is True                 # but it is still a NO
    assert fade.owner_no({"reason": tc.LATE, "exit_rev": "not json"}) is False
    assert fade.owner_no({"reason": tc.LATE, "exit_rev": json.dumps({"replaced": {"reason": VETO_EXIT}})}) is True
    assert fade.owner_no_at({"reason": tc.LATE, "exit_rev": json.dumps(
        {"replaced": {"reason": VETO_EXIT, "est_exit_at": "2026-12-07T15:12:30+00:00"}})}) == "2026-12-07T15:12:30+00:00"


def test_the_v1_note_still_names_the_owners_no_after_a_correction():
    import sys
    from pathlib import Path

    sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
    import fade_live as fl

    rev = json.dumps({"by": "official-tape stop check", "replaced": {"reason": VETO_EXIT, "est_exit_at": iso(at("10:12:30"))}})
    out = pd.DataFrame([{"id": 1, "qualifies": True, "net": -0.05, "why": "", "entry_ts": pd.Timestamp(at("09:51:00")),
                         "entry": 1.235, "cost_rt": 0.01}])
    due = pd.DataFrame([{"id": 1, "symbol": "ICCM", "session": DAY, "reason": tc.LATE, "exit_rev": rev}])
    got = fl.with_v1(out, due, object()).iloc[0]
    assert "the owner's NO exit" in str(got["calc_v1"]) and got["net"] == -0.05
