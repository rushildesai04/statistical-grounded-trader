"""PAUSE SHORTS / RESUME SHORTS (owner 2026-12-16): "add a clearly named, owner-invoked command for pausing new
alert-short entries only. Existing positions must continue receiving stop and timer management. Keep the global PAUSE
command's behavior unchanged. Test command parsing and confirm other books remain active. The first-25 text should
give the exact scoped command when recommending a pause. Do not pause automatically." """
from __future__ import annotations

import json
import re
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
import sms_control as sc  # noqa: E402
from sgt.fast import fade, long_book  # noqa: E402
from sgt.ops import approvals as ap  # noqa: E402
from sgt.ops import early_review as er  # noqa: E402
from sgt.ops.store import OpsStore  # noqa: E402

ET = ZoneInfo("America/New_York")
T10 = datetime(2026, 11, 2, 10, 0, tzinfo=ET).astimezone(timezone.utc)


class Sms:
    def __init__(self):
        self.sent: list[str] = []

    def send(self, text):
        self.sent.append(text)

    def code(self):
        return re.findall(r"Reply [A-Z ]+ (\d{6}) to confirm", self.sent[-1])[0]


@pytest.fixture()
def db(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    return OpsStore(tmp_path / "ops.db")


def alert(sym, mid, at=T10):
    return fade.LiveAlert(sym, "volume_spike", at - timedelta(seconds=10), "-1", mid, None)


def rows(db):
    with db.tx() as c:
        return {r["symbol"]: dict(r) for r in c.execute("SELECT * FROM fade_trades ORDER BY id")}


def events(db):
    with db.read() as c:
        return [r["event"] for r in c.execute("SELECT event FROM audit ORDER BY id")]


@pytest.mark.parametrize("body", ["PAUSE SHORTS", "pause shorts", "  Pause   Shorts \n"])
def test_the_scoped_pause_is_parsed_as_its_own_command(body):
    assert ap.parse(body) == ap.Command("PAUSE SHORTS") and ap.SHORTS_PAUSE == "PAUSE SHORTS"


@pytest.mark.parametrize("body", ["PAUSE SHORT", "PAUSESHORTS", "PAUSE SHORTS NOW", "SHORTS PAUSE", "PAUSE SHORTS 123456",
                                  "PAUSE LONGS", "RESUME SHORT", "RESUME SHORTS 12345", "RESUME SHORTS 1234567",
                                  "PAUSE  SHORTS  PLEASE"])
def test_a_near_miss_is_not_understood_and_is_never_read_as_the_global_command(db, body):
    assert ap.parse(body) is None
    assert "Not understood" in sc.handle(db, Sms(), ap.parse(body), "SM1")
    assert not db.paused() and not fade.is_off(db)


def test_the_global_words_still_parse_as_before():
    assert ap.parse("PAUSE") == ap.Command("PAUSE") and ap.parse("resume") == ap.Command("RESUME")
    assert ap.parse("RESUME 123456") == ap.Command("RESUME", "123456")
    assert ap.parse("RESUME SHORTS") == ap.Command("RESUME SHORTS")
    assert ap.parse("resume shorts 123456") == ap.Command("RESUME SHORTS", "123456")


def test_pause_shorts_stops_new_short_entries_only_and_open_shorts_keep_their_stop_and_timer(db):
    ap.arm(db, T10)
    out: list[str] = []
    fade.on_alert(db, alert("UP", 1), now=T10)
    fade.on_alert(db, alert("DN", 2), now=T10)
    px = {"UP": 10.0, "DN": 10.0, "NEW": 10.0}
    fade.monitor(db, out.append, px.get, now=T10 + timedelta(seconds=20))
    assert [rows(db)[s]["status"] for s in ("UP", "DN")] == ["open", "open"]
    before = {k: db.flag(k) for k in ("paused", "fast_armed", long_book.OFF_FLAG)}

    reply = sc.handle(db, Sms(), ap.parse("pause shorts"), "SM1")
    assert reply == ("SHORTS PAUSED: no new alert shorts. Open shorts keep their stops and timers; every other book "
                     "keeps trading. RESUME SHORTS allows them again (sends a code).")
    assert fade.is_off(db) and events(db)[-1] == "shorts_pause"
    # nothing else moved: not the global pause, not ARM, not the long book's switch, not the open positions
    assert {k: db.flag(k) for k in before} == before and not db.paused() and ap.armed(db, T10)
    assert not long_book.is_off(db) and [rows(db)[s]["status"] for s in ("UP", "DN")] == ["open", "open"]

    at = T10 + timedelta(minutes=5)
    fade.on_alert(db, alert("NEW", 3, at), now=at)                   # a new alert while shorts are paused
    n = len(out)
    fade.monitor(db, out.append, px.get, now=at + timedelta(seconds=20))
    new = rows(db)["NEW"]
    assert (new["status"], new["reason"], new["est_entry"]) == ("filtered", fade.OFF_REASON, None) and len(out) == n
    # ... which the long book still sees as an alert it may trade
    seen = {c["symbol"]: c["reason"] for c in long_book.candidates(db, at + timedelta(minutes=1))}
    assert seen["NEW"] == fade.OFF_REASON and set(seen) == {"UP", "DN", "NEW"}

    px.update(UP=12.5, DN=9.0)                                       # the stop of one, then the timer of the other
    fade.monitor(db, out.append, px.get, now=T10 + timedelta(minutes=30))
    up = rows(db)["UP"]
    assert (up["status"], up["est_exit"], up["reason"]) == ("est_closed", 12.5, "stop")
    fade.monitor(db, out.append, lambda s: None, now=T10 + timedelta(minutes=61))
    dn = rows(db)["DN"]
    assert (dn["status"], dn["est_exit"], dn["reason"]) == ("est_closed", 9.0, "60 min")
    assert len(out) > n                                              # both exits were texted as always


def test_resume_shorts_needs_its_own_code_and_allows_new_shorts_again(db):
    sms = Sms()
    sc.handle(db, sms, ap.parse("PAUSE SHORTS"), "SM1")
    assert sc.handle(db, sms, ap.parse("PAUSE SHORTS"), "SM2").startswith(
        "SHORTS PAUSED: no new alert shorts (they were already paused).")
    assert sc.handle(db, sms, ap.parse("resume shorts"), "SM3") == "" and fade.is_off(db)     # a code is texted first
    assert "RESUME SHORTS: allow new alert-short entries again" in sms.sent[-1]
    assert re.search(r"Reply RESUME SHORTS \d{6} to confirm", sms.sent[-1])
    code = sms.code()
    assert "already sent" in sc.handle(db, sms, ap.parse("RESUME SHORTS"), "SM4") and fade.is_off(db)
    assert "No pending request" in sc.handle(db, sms, ap.parse("RESUME SHORTS 000000" if code != "000000" else
                                                               "RESUME SHORTS 111111"), "SM5") and fade.is_off(db)
    assert "No pending request" in sc.handle(db, sms, ap.parse(f"RESUME {code}"), "SM6")      # not the global command's code
    assert fade.is_off(db)
    assert sc.handle(db, sms, ap.parse(f"resume shorts {code}"), "SM7") == "SHORTS RESUMED: new alert shorts are allowed again."
    assert not fade.is_off(db) and db.flag(fade.OFF_FLAG) == "0" and events(db)[-2:] == ["shorts_resume", "executed"]

    ap.arm(db, T10)                                                  # and a short is entered again
    out: list[str] = []
    fade.on_alert(db, alert("BACK", 9), now=T10)
    fade.monitor(db, out.append, {"BACK": 10.0}.get, now=T10 + timedelta(seconds=20))
    assert rows(db)["BACK"]["status"] == "open"


def test_the_global_pause_and_resume_are_unchanged_and_independent_of_the_scoped_switch(db):
    sms = Sms()
    assert sc.handle(db, sms, ap.parse("PAUSE"), "SM1") == "PAUSED: pending requests expired. Exits still apply. RESUME to restart."
    assert db.paused() and not fade.is_off(db) and db.flag(fade.OFF_FLAG) is None             # PAUSE does not set it
    sc.handle(db, sms, ap.parse("PAUSE SHORTS"), "SM2")
    assert sc.handle(db, sms, ap.parse("RESUME"), "SM3") == "" and "Reply RESUME " in sms.sent[-1]
    code = sms.code()
    assert "No pending request" in sc.handle(db, sms, ap.parse(f"RESUME SHORTS {code}"), "SM4")   # the reverse mix-up
    assert db.paused() and fade.is_off(db)
    assert sc.handle(db, sms, ap.parse(f"RESUME {code}"), "SM5") == "RESUMED: trading enabled."
    assert not db.paused() and fade.is_off(db)                       # RESUME does not undo the scoped pause
    sc.handle(db, sms, ap.parse("PAUSE"), "SM6")
    sc.handle(db, sms, ap.parse("RESUME SHORTS"), "SM7")
    assert sc.handle(db, sms, ap.parse(f"RESUME SHORTS {sms.code()}"), "SM8") == (
        "SHORTS RESUMED: new alert shorts are allowed again. Trading as a whole is still PAUSED: RESUME restarts it.")
    assert db.paused() and not fade.is_off(db)                       # ... and RESUME SHORTS does not undo PAUSE


def test_status_and_help_name_the_scoped_switch(db, monkeypatch):
    monkeypatch.setattr(sc, "broker_line", lambda: "broker: not asked")
    assert "new alert shorts" not in sc.status_text(db)
    sc.handle(db, Sms(), ap.parse("PAUSE SHORTS"), "SM1")
    assert "new alert shorts: PAUSED (RESUME SHORTS to allow them again)" in sc.status_text(db).splitlines()
    assert "** PAUSED **" not in sc.status_text(db)
    assert "PAUSE SHORTS (new alert shorts only; open ones keep their exits) / RESUME SHORTS (sends a code)" in ap.HELP


def test_the_first_25_text_gives_the_exact_command_and_nothing_pauses_by_itself(tmp_path, db):
    e = {"book": "short", "due": True, "n": 25, "need": 25, "under": -0.05, "of": 50, "mean": -0.063, "crossed": True,
         "trades": [], "awaiting": []}
    text = er.text(e)
    assert ("Recommended next step: pause new alert shorts (paper) while you decide. Decision needed: pause them, or "
            "keep collecting to the 50-trade review? To pause only new alert shorts, text PAUSE SHORTS (open shorts "
            "keep their exits; nothing pauses by itself).") in text
    said = re.search(r"text ([A-Z ]+?) \(open shorts", text).group(1)
    assert ap.parse(said) == ap.Command(ap.SHORTS_PAUSE)             # the words in the text ARE the command
    assert "Tell Claude" not in text and ap.SHORTS_PAUSE in er.SCOPED_PAUSE and ap.SHORTS_RESUME in er.SCOPED_PAUSE
    src = Path(er.__file__).read_text() + Path(er.__file__).with_name("followups.py").read_text()
    assert "set_flag" not in src.replace("db.set_flag(FLAG", "") and "fade.OFF_FLAG" not in src   # the review switches nothing
    assert not fade.is_off(db) and json.loads(db.flag(er.FLAG) or "{}") == {}
