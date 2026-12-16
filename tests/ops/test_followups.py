"""The checks the runner completes by itself (owner 2026-12-15: "Persist progress across restarts, run checks when
their prerequisites exist, and mark each complete once verified. Do not induce a trade or require a human to retrieve
outputs." "consolidate successful completion into the normal report; text separately only for a material failure")."""
from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone

import pytest

from sgt.ai import switch
from sgt.evidence import collector as ec
from sgt.evidence import verify
from sgt.fast import fade
from sgt.ops import approvals as ap
from sgt.ops import digest, followups as fu
from sgt.ops import tracked_text as tt
from sgt.ops.store import OpsStore

T0 = datetime(2026, 12, 16, 15, 0, 0, tzinfo=timezone.utc)          # Wed 10:00 ET: regular hours
NIGHT = datetime(2026, 12, 17, 1, 50, 0, tzinfo=timezone.utc)       # the 20:50 ET report of that day


def at(s: float) -> datetime:
    return T0 + timedelta(seconds=s)


class Clock:
    def __init__(self):
        self.now = at(-60)

    def __call__(self):
        return self.now


@pytest.fixture()
def world(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(ec, "LOOK_GAP_S", 10.0**9)
    db = OpsStore(tmp_path / "reports" / "ops" / "ops.db")
    ap.arm(db, T0)
    clock = Clock()
    c = ec.Collector(tmp_path / "reports" / "evidence", db.path, clock)
    c.poll()
    return db, c, clock


def alert(db, sym, msg, received=0.0):
    return fade.on_alert(db, fade.LiveAlert(sym, "volume_spike", at(received - 6), "-100123", msg, None, via="push"),
                         now=at(received))


def step(c, clock, s):
    clock.now = at(s)
    c.poll()


def setcols(db, sym, **cols):
    with db.tx() as k:
        k.execute(f"UPDATE fade_trades SET {', '.join(f'{x}=?' for x in cols)} WHERE symbol=?", (*cols.values(), sym))


def look(rule=fade.ENTRY_LOOK_RULE):
    return json.dumps({"rule": rule, "first_look_after_start_s": 1.31, "looks": 14, "longest_gap_s": 2.08,
                       "decided_after_print_s": 0.42, "waited": fade.PRINT_WAS_THERE})


def traded(db, c, clock, sym="ABC", msg=7, rule=fade.ENTRY_LOOK_RULE):
    """One alert of regular hours that the book enters and later closes, watched to the end of its watch."""
    alert(db, sym, msg)
    step(c, clock, 1)
    setcols(db, sym, status="open", est_entry=2.5, est_entry_at=at(20).isoformat(), entry_look=look(rule))
    step(c, clock, 25)
    setcols(db, sym, status="est_closed", est_exit=2.1, est_exit_at=at(300).isoformat())      # the outcome
    step(c, clock, 320)
    step(c, clock, ec.WATCH_S + 2)
    c.write_status(at(ec.WATCH_S + 3))


def check(db, c, now=None):
    root = c.root
    with db.read() as k:
        return verify.check(ec.lines(root), json.loads((root / ec.STATUS_NAME).read_text()), k, now or at(ec.WATCH_S + 60))


def test_the_evidence_check_waits_for_a_traded_alert_and_never_makes_one(world):
    db, c, clock = world
    assert fu.evidence(db, at(10))[0] == fu.WAITING and "so far 0 regular-hours and 0 traded" in fu.evidence(db, at(10))[1]
    (c.root / ec.STATUS_NAME).rename(c.root / "status.kept")
    assert fu.evidence(db, at(10)) == (fu.FAULT, "no readable status file.")      # a collector that never reported
    (c.root / "status.kept").rename(c.root / ec.STATUS_NAME)
    alert(db, "REF", 5)                                              # an alert the book does not enter
    step(c, clock, 1)
    step(c, clock, ec.WATCH_S + 2)
    c.write_status(at(ec.WATCH_S + 3))
    state, said = fu.evidence(db, at(ec.WATCH_S + 60))
    assert state == fu.WAITING and said.startswith("so far 1 regular-hours and 0 traded alert(s) watched to the end")
    with db.read() as k:
        assert k.execute("SELECT COUNT(*) FROM fade_trades").fetchone()[0] == 1                   # it only read


def test_a_traded_alert_of_regular_hours_completes_the_check_with_identity_no_outcome_and_the_collectors_cost(world):
    db, c, clock = world
    traded(db, c, clock)
    v = check(db, c)
    assert v["complete"] and v["faults"] == [] and v["regular"] == 1 and v["identity_bad"] == [] and v["leaks"] == []
    t, = v["traded"]
    assert (t["symbol"], t["watched_s"]) == ("ABC", ec.WATCH_S) and "quote" in t["sources_seen"]
    record = json.dumps(ec.lines(c.root))
    assert "est_closed" not in record and "est_exit" not in record                 # the outcome never entered the record
    state, said = fu.evidence(db, at(ec.WATCH_S + 60))
    assert state == fu.COMPLETE and "First traded: ABC (book row 1, received Wed 12-16 10:00 ET), watched 660 s" in said
    assert "All 1 watched alerts are the database's alerts" in said and "no outcome state" in said
    assert "reads, 0 failed" in said and "it makes no vendor request" in said
    assert said.endswith("A complete capture says the collector worked, not that what it collects predicts anything.")


def test_an_alert_outside_regular_hours_or_a_watch_cut_short_does_not_complete_it(world):
    db, c, clock = world
    traded(db, c, clock)
    v = check(db, c)
    rec = ec.lines(c.root)
    for x in rec:                                                    # the same capture, received at 18:00 ET
        if x["kind"] == "event":
            x["received_at"] = (T0 + timedelta(hours=8)).isoformat()
    with db.read() as k:
        late = verify.check(rec, json.loads((c.root / ec.STATUS_NAME).read_text()), k, at(ec.WATCH_S + 60))
    assert late["regular"] == 0 and not late["complete"] and late["identity_bad"]      # and it is not the database's alert
    rec = ec.lines(c.root)
    for x in rec:
        if x["kind"] == "close":
            x["why"] = ec.CUT_SHORT
    with db.read() as k:
        cut = verify.check(rec, json.loads((c.root / ec.STATUS_NAME).read_text()), k, at(ec.WATCH_S + 60))
    assert cut["traded"] == [] and cut["regular"] == 0 and cut["watches_cut_short"] == 1 and not cut["complete"]
    assert v["complete"]


@pytest.mark.parametrize("damage,words", [
    ("identity", "watched alert(s) differ from the database's alert: 7:ABC:volume_spike"),
    ("column", "hold a column outside the allowlist or an outcome state: 7:ABC:volume_spike"),
    ("outcome", "hold a column outside the allowlist or an outcome state: 7:ABC:volume_spike"),
    ("stale", "no status since"), ("dropped", "3 lines not written"), ("stopped", "writing stopped: day limit")])
def test_a_record_that_differs_from_the_database_leaks_an_outcome_or_stopped_is_a_fault_not_a_completion(world, damage, words):
    db, c, clock = world
    traded(db, c, clock)
    rec, status, now = ec.lines(c.root), json.loads((c.root / ec.STATUS_NAME).read_text()), at(ec.WATCH_S + 60)
    if damage == "identity":
        with db.tx() as k:
            k.execute("UPDATE alert_events SET posted_at=?", (at(-99).isoformat(),))
    elif damage == "column":
        next(x for x in rec if x["kind"] == "obs")["values"]["net"] = -0.2
    elif damage == "outcome":
        next(x for x in rec if x["kind"] == "obs" and x["source"] == "book_decision")["values"]["status"] = "settled"
    elif damage == "stale":
        now = at(ec.WATCH_S + 3 + verify.STALE_S + 5)
    elif damage == "dropped":
        status["lines_not_written"] = 3
    else:
        status["stopped_writing"] = "day limit"
    with db.read() as k:
        v = verify.check(rec, status, k, now)
    assert not v["complete"] and any(words in f for f in v["faults"]), v["faults"]


def test_a_collector_switched_off_by_hand_is_waiting_not_a_fault(world):
    db, c, clock = world
    traded(db, c, clock)
    status = json.loads((c.root / ec.STATUS_NAME).read_text())
    (c.root / ec.STATUS_NAME).write_text(json.dumps({**status, "state": "off"}))
    state, said = fu.evidence(db, at(ec.WATCH_S + 5000))
    assert state == fu.WAITING and "switched OFF" in said


def test_the_entry_check_is_done_at_the_first_real_entry_under_the_newest_version(world):
    db, c, clock = world
    assert fu.entry_look(db, NIGHT) == (fu.WAITING, "no real entry since 12-16 yet")
    alert(db, "REF", 5)                                              # an alert that was not entered changes nothing
    assert fu.entry_look(db, NIGHT)[0] == fu.WAITING
    traded(db, c, clock)
    state, said = fu.entry_look(db, NIGHT)
    assert state == fu.COMPLETE and said.startswith(
        f"#2 ABC (2026-12-16) entered under {fade.ENTRY_LOOK_RULE}: first check 1.3 s into its minute, 14 checks, "
        "longest gap between two 2.1 s, decided 0.4 s after the print used")
    assert "a target, not a guaranteed maximum" in said and "not how the book performs" in said


def test_a_real_entry_without_the_newest_record_is_a_fault(world):
    db, c, clock = world
    traded(db, c, clock, rule="entry-look-v1 2026-12-14")
    state, said = fu.entry_look(db, NIGHT)
    assert state == fu.FAULT and "1 real entry since 2026-12-16 carries no entry-look-v2 2026-12-15 record (#1 ABC" in said
    setcols(db, "ABC", entry_look=None)
    assert fu.entry_look(db, NIGHT)[0] == fu.FAULT


def test_only_a_verified_window_completes_the_analysis_off_check():
    assert fu.ai_window(switch.SAID_VERIFIED, "analysis off; no request ...") == (fu.COMPLETE, "analysis off; no request ...")
    assert fu.ai_window(switch.SAID_DETECTED, "⚠️ analysis is OFF, yet ...")[0] == fu.FAULT
    for kind in (switch.SAID_STARTED, switch.SAID_INCOMPLETE, None, ""):       # "started" is not a verified window
        assert fu.ai_window(kind, "words")[0] == fu.WAITING


def test_a_completion_is_reported_once_by_a_report_that_was_sent_and_again_if_that_report_never_went_out(world):
    db, c, clock = world
    traded(db, c, clock)
    marks: dict = {}
    c.write_status(NIGHT - timedelta(hours=9, seconds=20))           # the collector is running when the report is built
    first = fu.lines(db, NIGHT - timedelta(hours=9), marks, (switch.SAID_STARTED, "watch started"))
    assert first[0].startswith("automatic checks (run by the runner") and len(first) == 5
    assert first[1].startswith("• evidence capture in regular hours: ✅ done: 1 regular-hours alert watched to the end")
    assert first[2].startswith("• first entry under the newest entry check: ✅ done: #1 ABC")
    assert first[3] == "• first verified analysis-off window: waiting: the watch has no complete window yet"
    assert first[4].startswith("• first-25 short review: waiting, not counted yet")
    assert db.flag(fu.FLAG) is None                                  # a read: nothing is stored by building the report
    again = fu.lines(db, NIGHT - timedelta(hours=9), {}, (switch.SAID_STARTED, "watch started"))
    assert again[1:3] == first[1:3]                                  # that report was never sent: said again
    assert fu.brief(marks[fu.MARK]) == ("✅ automatic checks done: evidence capture in regular hours; first entry under "
                                        "the newest entry check (report page).")
    fu.commit(db, marks[fu.MARK], NIGHT)
    marks2: dict = {}
    nxt = fu.lines(db, NIGHT + timedelta(days=1), marks2, (switch.SAID_VERIFIED, "analysis off; no request, window A to B"))
    assert len(nxt) == 3 and nxt[1] == "• first verified analysis-off window: ✅ done: analysis off; no request, window A to B"
    fu.commit(db, marks2[fu.MARK], NIGHT + timedelta(days=1))
    last = fu.lines(db, NIGHT + timedelta(days=2), {}, (switch.SAID_VERIFIED, "x"))
    assert len(last) == 2 and last[1].startswith("• first-25 short review: waiting")           # the three are done
    assert fu.brief({}) is None and tt.open_keys(db) == []          # a completion is never a separate text
    with db.read() as k:
        assert k.execute("SELECT COUNT(*) FROM audit WHERE event='followup_complete'").fetchone()[0] == 3


def test_a_fault_is_in_the_report_every_night_and_texted_once(world):
    db, c, clock = world
    traded(db, c, clock, rule="entry-look-v1 2026-12-14")
    for night in range(3):
        marks: dict = {}
        c.write_status(NIGHT + timedelta(days=night, seconds=-20))
        out = fu.lines(db, NIGHT + timedelta(days=night), marks, (None, ""))
        assert sum(ln.startswith("• first entry under the newest entry check: ⚠️ FAULT: 1 real entry") for ln in out) == 1
        assert fu.brief(marks[fu.MARK]).startswith("⚠️ automatic check fault: first entry under the newest entry check")
        assert ("✅ automatic check done: evidence capture in regular hours" in fu.brief(marks[fu.MARK])) == (night == 0)
        fu.commit(db, marks[fu.MARK], NIGHT + timedelta(days=night))
    assert tt.open_keys(db) == ["followup_fault:entry_look"]
    body = tt.load(db, "followup_fault:entry_look")["text"]
    assert body.startswith("SGT automatic check: first entry under the newest entry check found a fault. 1 real entry")
    assert body.endswith("Needs you: ask Claude to look at it. Details: {report}")


def test_a_check_that_cannot_be_read_is_said_and_never_counted_as_waiting_quietly_or_done(world, monkeypatch):
    db, c, clock = world
    monkeypatch.setattr(fu, "entry_look", lambda *a: 1 / 0)
    out = fu.lines(db, NIGHT, {}, (None, ""))
    assert out[2] == "• first entry under the newest entry check: waiting: ⚠️ the check could not be read tonight (fault logged)"


def test_the_nightly_report_carries_the_block_and_hands_the_analysis_watch_to_it(world):
    db, c, clock = world
    marks: dict = {}
    text = digest.build(db, NIGHT.astimezone(fade.ET), fills=[], problems=[], broker=None, research=[], marks=marks)
    assert "automatic checks (run by the runner; each is reported once when it has happened):" in text
    assert "• first verified analysis-off window: waiting: the watch has no complete window yet" in text      # "started"
    assert set(marks[fu.MARK]) == {"evidence", "entry_look", "ai_window", fu.REVIEW}


def test_the_collectors_report_gives_a_true_median():
    assert ec._median([]) is None and ec._median([1.0, 9.0]) == 5.0 and ec._median([1.0, 2.0, 9.0]) == 2.0


def test_the_every_minute_job_sends_a_queued_text_once_and_the_ledger_job_is_chained_to_the_review(tmp_path, monkeypatch):
    """The wiring: `sms_control.py poll` advances tracked texts; `job execledger` runs the review step after the append
    whatever the append returned, in its own log, and keeps the append's exit code."""
    import sys
    from pathlib import Path

    root = Path(__file__).resolve().parents[2]
    sys.path.insert(0, str(root / "scripts"))
    import sms_control as sc

    class Sms:
        sent: list[str] = []

        def send(self, text):
            self.sent.append(text)

        def send_one(self, body, validity_s=None):
            self.sent.append(body)
            return {"id": "SM" + "0" * 31 + "1", "status": "queued"}

        def fetch(self, message_id):
            return "found", {"sid": message_id, "status": "sent"}

        def inbound(self, since):
            return []

        def statuses(self, since):
            return []

        def close(self):
            pass

    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(sc, "Sms", Sms)
    db = OpsStore(tmp_path / "ops.db")
    tt.queue(db, "k", "SGT short review: a result. Details: {report}")
    for _ in range(3):
        assert sc.cmd_poll(db) == 0
    assert len(Sms.sent) == 1 and Sms.sent[0].startswith("SGT short review: a result. Details: ")
    assert sc.cmd_followups(db) == 0 and json.loads(db.flag("early_review:short"))["n"] == 0      # no ledger here: not due
    assert "followups" in sc.COMMANDS
    sh = (root / "deploy" / "fly" / "entrypoint.sh").read_text()
    arm = sh[sh.index("    execledger) "):sh.index("    execparallel) ")]
    assert "exec_ledger.py --append reports/exec_model/ledger.jsonl || led=$?" in arm
    assert "run reports/followups/run.log python /app/scripts/sms_control.py followups || true" in arm
    assert arm.index("exec_ledger.py") < arm.index("sms_control.py followups") < arm.index('exit "$led"')
    assert "rc=0" not in arm                                         # run() sets ``rc`` itself: the arm keeps its own name
    src = (root / "scripts" / "sms_control.py").read_text()
    body = src.split("def cmd_digest")[1].split("\ndef ")[0]
    assert body.index("cmd_followups(db)") < body.index("digest.build(") < body.index("sms.send(part)") < \
        body.index("followups.commit(")                              # caught up before the report; stored after the send


def test_a_review_text_the_carrier_did_not_deliver_is_a_warning_in_the_nightly_text_never_done(tmp_path, monkeypatch):
    from sgt.ops import early_review as er
    from sgt.ops import report_page

    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(report_page, "PAGE", tmp_path / "reports/charts/report.html")
    monkeypatch.setattr(report_page, "STATE", tmp_path / "reports/charts/report.json")
    db, led = OpsStore(tmp_path / "ops.db"), tmp_path / "ledger.jsonl"
    led.write_text("".join(json.dumps({"book": "short", "id": 900 + i, "session": "2026-12-01", "label": "MODELED",
                                       "model": {"status": "ok", "net": -0.063}}) + "\n" for i in range(25)))
    er.run(db, NIGHT, led, tmp_path / "out.json")
    st = tt.load(db, er.KEY)
    for phase, word in ((tt.FAILED, "NOT delivered"), (tt.NO_RECEIPT, "no delivery receipt"),
                        (tt.UNKNOWN, "delivery NOT KNOWN yet"), (tt.UNRESOLVED, "delivery UNRESOLVED")):
        tt._save(db, {**st, "attempts": 3, "note": "carrier verdict undelivered (error 30007)"}, phase=phase)
        marks: dict = {}
        out = fu.lines(db, NIGHT + timedelta(days=1), marks, (None, ""))
        assert word in out[-1] and marks[fu.MARK][fu.REVIEW]["state"] == fu.FAULT
        assert fu.brief({fu.REVIEW: marks[fu.MARK][fu.REVIEW]}) == \
            "⚠️ automatic check fault: first-25 short review (its text or its check) (report page)."
        fu.commit(db, marks[fu.MARK], NIGHT + timedelta(days=1))
        assert fu.lines(db, NIGHT + timedelta(days=2), {}, (None, ""))[-1] == out[-1]      # it stays in the report
    assert not any(k.startswith("followup_fault") for k in tt.open_keys(db))               # no text about a lost text
    tt._save(db, {**st, "attempts": 1}, phase=tt.DELIVERED)
    marks = {}
    assert "text delivered (carrier receipt; 1 attempt)" in fu.lines(db, NIGHT + timedelta(days=3), marks, (None, ""))[-1]
    assert fu.brief({fu.REVIEW: marks[fu.MARK][fu.REVIEW]}) == "✅ automatic check done: first-25 short review (report page)."
    fu.commit(db, marks[fu.MARK], NIGHT + timedelta(days=3))
    assert not any("first-25" in ln for ln in fu.lines(db, NIGHT + timedelta(days=4), {}, (None, "")))


def _plain(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    return OpsStore(tmp_path / "reports" / "ops" / "ops.db")


def _selftest(out):
    return [x for x in out if x.startswith("• send-path self-test")]


def test_the_self_test_is_reported_through_the_nightly_block_done_only_on_the_carriers_receipt(tmp_path, monkeypatch):
    """Owner 2026-12-16: "Complete the scheduled self-test automatically and verify the actual send and carrier
    receipt. Report its outcome through the existing workflow." """
    db = _plain(tmp_path, monkeypatch)
    assert _selftest(fu.lines(db, NIGHT, {}, (None, ""))) == []      # no test text was ever queued: no line
    tt.queue(db, "selftest_2026-12-16", "SGT test, one time. Details: {report}", T0)
    marks: dict = {}
    assert _selftest(fu.lines(db, NIGHT, marks, (None, ""))) == [
        "• send-path self-test (one test text): waiting: test text 2026-12-16: queued: sent by the every-minute job"]
    assert fu.brief(marks[fu.MARK]) is None                          # waiting is not news for the short text
    fu.commit(db, marks[fu.MARK], NIGHT)
    st = tt.load(db, "selftest_2026-12-16")
    tt._save(db, {**st, "attempts": 1, "sending_at": "2026-12-16T13:30:05+00:00", "sent_at": "2026-12-16T13:30:05+00:00"},
             phase=tt.SENT, status="sent")
    assert "waiting: test text 2026-12-16: sent, receipt awaited (carrier status sent; 1 attempt)" in \
        _selftest(fu.lines(db, NIGHT, {}, (None, "")))[0]            # handed over is not delivered
    tt._save(db, tt.load(db, "selftest_2026-12-16"), phase=tt.DELIVERED, status="delivered",
             closed_at="2026-12-16T13:32:07+00:00")
    marks = {}
    line = _selftest(fu.lines(db, NIGHT, marks, (None, "")))[0]
    assert line.startswith("• send-path self-test (one test text): ✅ done: test text 2026-12-16: delivered (carrier "
                           "receipt; 1 attempt); sent Wed 12-16 08:30 ET, receipt read Wed 12-16 08:32 ET.")
    assert fu.brief(marks[fu.MARK]) == "✅ automatic check done: send-path self-test (report page)."
    fu.commit(db, marks[fu.MARK], NIGHT)
    assert _selftest(fu.lines(db, NIGHT + timedelta(days=1), {}, (None, ""))) == []           # reported once
    tt.queue(db, "selftest_2026-12-20", "SGT test, one time. Details: {report}", T0 + timedelta(days=4))
    later = _selftest(fu.lines(db, NIGHT + timedelta(days=4), {}, (None, "")))                # a later test is a new item
    assert later == ["• send-path self-test (one test text): waiting: test text 2026-12-20: queued: sent by the "
                     "every-minute job"]
    with db.read() as k:
        assert k.execute("SELECT COUNT(*) FROM audit WHERE event='followup_complete'").fetchone()[0] == 1


@pytest.mark.parametrize("phase, word, nights", [(tt.UNKNOWN, "delivery NOT KNOWN yet", 2),
                                                 (tt.UNRESOLVED, "delivery UNRESOLVED", 1),
                                                 (tt.FAILED, "NOT delivered after 3 attempts", 1),
                                                 (tt.NO_RECEIPT, "no delivery receipt", 1)])
def test_a_self_test_that_did_not_arrive_is_a_fault_said_while_it_is_open_and_once_when_closed(tmp_path, monkeypatch,
                                                                                              phase, word, nights):
    db = _plain(tmp_path, monkeypatch)
    tt.queue(db, "selftest_2026-12-16", "SGT test, one time. Details: {report}", T0)
    tt._save(db, {**tt.load(db, "selftest_2026-12-16"), "attempts": 3 if phase == tt.FAILED else 1, "note": "why"},
             phase=phase)
    said = []
    for night in range(3):
        marks: dict = {}
        out = _selftest(fu.lines(db, NIGHT + timedelta(days=night), marks, (None, "")))
        said.append(bool(out))
        if out:
            assert "⚠️ FAULT" in out[0] and word in out[0]
            assert fu.brief(marks[fu.MARK]) == "⚠️ automatic check fault: send-path self-test (report page)."
        fu.commit(db, marks[fu.MARK], NIGHT + timedelta(days=night))
        if phase == tt.UNKNOWN and night == 1:                       # it is closed on the second day
            tt._save(db, tt.load(db, "selftest_2026-12-16"), phase=tt.UNRESOLVED)
            nights, word = 3, "delivery UNRESOLVED"
    assert sum(said) == nights
    assert not any(k.startswith("followup_fault") for k in tt.open_keys(db))       # no text about a lost text


def test_any_other_text_whose_delivery_is_not_confirmed_is_named_and_nothing_is_texted_about_it(tmp_path, monkeypatch):
    """Owner 2026-12-16: "report unresolved delivery without blindly resending." """
    db = _plain(tmp_path, monkeypatch)
    tt.queue(db, "followup_fault:evidence", "SGT automatic check: a fault. Details: {report}", T0)
    tt.queue(db, "fine", "a delivered one", T0)
    tt._save(db, {**tt.load(db, "fine"), "attempts": 1}, phase=tt.DELIVERED)

    def said(night):
        marks: dict = {}
        out = [x for x in fu.lines(db, NIGHT + timedelta(days=night), marks, (None, "")) if "text delivery not confirmed" in x]
        fu.commit(db, marks[fu.MARK], NIGHT + timedelta(days=night))
        return out, marks[fu.MARK]

    assert said(0)[0] == []                                          # queued or delivered: nothing to say
    tt._save(db, {**tt.load(db, "followup_fault:evidence"), "attempts": 1}, phase=tt.UNKNOWN)
    out, new = said(1)
    assert out == ["• ⚠️ text delivery not confirmed (nothing is sent again without evidence): followup_fault:evidence: "
                   "delivery NOT KNOWN yet (1 attempt): the request left and no answer is on record; the carrier's list is "
                   "checked again, and nothing is sent again without evidence"]
    assert fu.brief(new) == "⚠️ automatic check fault: a text's delivery (report page)."
    assert said(2)[0] == out                                         # still unknown: said again
    tt._save(db, tt.load(db, "followup_fault:evidence"), phase=tt.UNRESOLVED)
    assert "delivery UNRESOLVED after 24 h" in said(3)[0][0]
    assert said(4)[0] == [] and said(5)[0] == []                     # closed: named once
    assert sorted(tt.open_keys(db)) == [] and len(tt.states(db)) == 2             # and no text was queued about it
