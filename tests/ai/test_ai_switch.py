"""Owner 2026-12-14: the optional model analysis (per-trade reviews, note re-reviews, the weeknight report) is OFF by
default behind one persistent switch. "OFF must prevent requests, including queued commentary and automatic catch-up."
"Verify the real deployed call path makes zero requests for these disabled features, including failure and retry
paths." "identify whether any model output actually controls a trading decision."

Every test here starts with NO switch file: that is the default the runner has."""
from __future__ import annotations

import json
import os
import re
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import httpx
import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
import trade_analyst as ta  # noqa: E402

from sgt.ai import openai_api as oa  # noqa: E402
from sgt.ai import switch  # noqa: E402
from sgt.ai import trade_review as tr  # noqa: E402
from sgt.ops import journal  # noqa: E402
from sgt.ops.store import OpsStore  # noqa: E402

NOW = datetime(2026, 12, 14, 18, 0, tzinfo=timezone.utc)
REVIEW = {"verdict": "rule loss", "confidence": "low", "what_happened": "x", "what_worked": "", "what_failed": "",
          "lesson": "", "issues": [], "ideas": [], "tags": []}


class Counting:
    """A transport that answers like the API and counts every request it is asked to make."""

    def __init__(self, after=None):
        self.calls, self.after = [], after

    def client(self) -> httpx.Client:
        def handler(req):
            self.calls.append(req.url.path)
            if self.after:
                self.after(len(self.calls))
            if req.url.path.endswith("/models"):
                return httpx.Response(200, json={"data": [{"id": "gpt-5.6-luna"}, {"id": "gpt-5.6-sol"}]})
            return httpx.Response(200, json={"choices": [{"message": {"content": json.dumps(REVIEW)}}],
                                             "usage": {"total_tokens": 900}})
        return httpx.Client(transport=httpx.MockTransport(handler))


def bars(sym, a, b):
    return pd.DataFrame({"ts": pd.date_range(a, periods=3, freq="1min"), "open": 1.0, "high": 1.1, "low": 0.9,
                         "close": 1.0, "volume": 100})


def trade(d: OpsStore, n: int, sym: str, closed: datetime | None) -> None:
    with d.tx() as c:
        c.execute("INSERT INTO fade_trades(symbol, session, alert_type, posted_at, channel, message_id, status, "
                  "est_entry, est_exit, est_exit_at, created_at) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                  (sym, "2026-12-14", "new_high", "2026-12-14T15:00:00+00:00", "c", n, "est_closed", 2.0, 2.5,
                   closed.isoformat() if closed else None, "x"))


@pytest.fixture()
def db(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)                       # the switch file is looked for under the working directory
    monkeypatch.setenv("SGT_KEYCHAIN_DISABLED", "1")
    d = OpsStore(tmp_path / "ops.db")
    trade(d, 1, "AAA", NOW - timedelta(hours=3))
    trade(d, 2, "BBB", NOW - timedelta(hours=2))
    return d


def turn_on(at: datetime) -> None:
    assert switch.turn("on").startswith("AI analysis: ON since")
    os.utime(switch.ON_FILE, (at.timestamp(), at.timestamp()))


def test_the_default_is_off_and_off_makes_no_request_reads_no_key_and_reserves_nothing(db, monkeypatch):
    assert switch.since() is None and switch.on() is False and not Path("reports/ai").exists()
    monkeypatch.setattr(oa, "get_secret", lambda *a, **k: pytest.fail("the key is not read while the analysis is off"))
    assert oa.client() is None
    net = Counting()
    c = net.client()                                  # a client someone still holds: it cannot be used either
    for call in (lambda: oa.models(c), lambda: oa.require(c, "gpt-5.6-luna"),
                 lambda: oa.chat_json(c, db, "gpt-5.6-luna", "s", "u", tr.SCHEMA, 500, NOW),
                 lambda: oa._call(c, db, {"model": "m"}, 500, NOW)):
        with pytest.raises(oa.AIOff) as e:
            call()
        assert "no request was made" in str(e.value)
    assert net.calls == [] and oa.spent(db, NOW) == 0 and db.flag(oa._budget_key(NOW)) is None
    # the queue: closed trades are waiting, and nothing is sent, stored or counted as an attempt, however often it runs
    for _ in range(3):
        assert tr.run_pending(db, c, bars, NOW) == []
    with db.tx() as cur:
        assert cur.execute("SELECT COUNT(*) FROM trade_ai").fetchone()[0] == 0
    assert net.calls == [] and tr.systemic(oa.AIOff("AI analysis switched off; no request was made"))


def test_the_listeners_tick_and_the_weeknight_job_make_no_request_while_off(db, monkeypatch, capsys):
    import fade_live

    net = Counting()
    state = fade_live.AIState()
    state.client, state.ok_at = net.client(), None      # as if it had been on a moment ago, model check due
    asked = []
    monkeypatch.setattr(fade_live, "ai_bars", lambda *a, **k: asked.append(a) or pd.DataFrame())
    for _ in range(3):                                  # the loop runs every minute: never a request, never a retry
        assert fade_live.ai_tick(None, db, state, NOW) == []
    assert net.calls == [] and asked == [] and state.client is None and state.ok_at is None
    assert db.flag("ai_review_status") == switch.OFF_WORDS
    # a review that failed before (a retry is owed) is not retried while off
    with db.tx() as cur:
        cur.execute("INSERT INTO trade_ai(key, model, at, status, attempts, body) VALUES ('fade:1','m','t','error',1,NULL)")
    assert fade_live.ai_tick(None, db, state, NOW) == [] and net.calls == []
    with db.tx() as cur:
        assert cur.execute("SELECT attempts FROM trade_ai WHERE key='fade:1'").fetchone()[0] == 1
    # the weeknight job: one fixed line, code 0 (no failure text), no request, no key read, earlier output kept
    Path("reports/insights").mkdir(parents=True)
    Path("reports/insights/brain.md").write_text("kept")
    monkeypatch.setattr(oa, "get_secret", lambda *a, **k: pytest.fail("the key is not read while the analysis is off"))
    monkeypatch.setattr(ta, "OpsStore", lambda: db)
    for argv in (["trade_analyst.py"], ["trade_analyst.py", "--all"], ["trade_analyst.py", "--luna-notes"]):
        monkeypatch.setattr(sys, "argv", argv)
        assert ta.main() == 0
        assert capsys.readouterr().out.strip() == "trade analyst: " + switch.OFF_WORDS
    assert db.flag("analyst_status") == switch.OFF_WORDS and db.flag(ta.LAST_RUN) is None
    assert db.flag(tr.NOTE_START) is None                       # --luna-notes queued nothing
    assert Path("reports/insights/brain.md").read_text() == "kept" and net.calls == []


def test_turning_it_on_spends_nothing_on_what_closed_or_was_noted_while_it_was_off(db):
    on_at = NOW - timedelta(minutes=90)                 # AAA closed 3 h ago, BBB 2 h ago: both before the switch
    turn_on(on_at)
    assert switch.since() == on_at
    trade(db, 3, "CCC", NOW - timedelta(minutes=40))    # closed after it
    trade(db, 4, "DDD", None)                           # close time not known: never assumed to be new
    net = Counting()
    assert [e["key"] for e in tr.pending(db, now=NOW, since=switch.since())] == ["fade:3"]
    assert tr.run_pending(db, net.client(), bars, NOW, since=switch.since()) == ["fade:3"]
    assert net.calls == ["/v1/chat/completions"]
    # a note saved while it was off never triggers a re-review; one saved after it does
    with db.tx() as cur:
        cur.execute("INSERT INTO trade_ai(key, model, at, status, attempts, body) VALUES ('fade:1','m','t','ok',1,'{}')")
    db.set_flag(tr.NOTE_START, "1970-01-01T00:00:00+00:00")     # even after the old backfill command
    journal.save(db, "fade:1", "saved while off", on_at - timedelta(minutes=30))
    assert tr.pending(db, now=NOW, since=switch.since()) == []
    journal.save(db, "fade:1", "saved after it was turned on", NOW - timedelta(minutes=10))
    assert [e["key"] for e in tr.pending(db, now=NOW, since=switch.since())] == ["fade:1"]
    # the weeknight report's scheduled run does not reach back before the switch either
    # (AAA comes in through the note saved after the switch; BBB closed before it and has no new note: left out)
    assert sorted(t["symbol"] for t in ta.payload(db, on_at.isoformat())["trades"]) == ["AAA", "CCC", "DDD"]
    seen = []

    def chat(c, d, model, system, user, schema, max_out, now):
        seen.append(json.loads(user))
        raise oa.AIError("stop here")
    orig, oa.chat_json = oa.chat_json, chat
    try:
        with pytest.raises(oa.AIError):
            ta.run(db, net.client(), "gpt-5.6-sol", everything=False, now=NOW, not_before=on_at.isoformat())
    finally:
        oa.chat_json = orig
    assert "BBB" not in [t["symbol"] for t in seen[0]["trades"]] and "CCC" in [t["symbol"] for t in seen[0]["trades"]]


def test_turned_off_in_the_middle_the_next_request_is_not_made_and_no_attempt_is_burned(db):
    turn_on(NOW - timedelta(hours=5))
    net = Counting(after=lambda n: switch.turn("off"))            # the owner turns it off while a review is in flight
    done = tr.run_pending(db, net.client(), bars, NOW, since=switch.since())
    assert done == ["fade:2"] and net.calls == ["/v1/chat/completions"]          # newest first; the second never sent
    with db.tx() as cur:
        assert [r[0] for r in cur.execute("SELECT key FROM trade_ai")] == ["fade:2"]
    assert "switched off" in db.flag("ai_review_status") and switch.since() is None


def test_the_hand_command_keeps_the_start_and_anything_odd_at_the_path_is_off(db):
    assert switch.turn("state") == "AI analysis: " + switch.OFF_WORDS
    turn_on(NOW - timedelta(days=2))
    first = switch.since()
    assert switch.turn("on").startswith("AI analysis: ON since") and switch.since() == first    # never moved
    assert switch.turn("off") == "AI analysis: " + switch.OFF_WORDS and switch.since() is None
    assert switch.turn("off") == "AI analysis: " + switch.OFF_WORDS                               # twice is fine
    switch.ON_FILE.mkdir(parents=True)                                                           # a folder is not a switch
    assert switch.since() is None and oa.client() is None


def test_the_nightly_line_and_the_page_say_off_in_one_fixed_phrase():
    digest = (ROOT / "src/sgt/ops/digest.py").read_text()
    # 2026-12-15: the watch's answer ("verified" ...) is now handed to the automatic checks, no longer dropped
    assert "kind, said, state = ai_switch.off_check(db)" in digest and "if ai_switch.on():" in digest
    assert "marks[ai_switch.WATCH_FLAG] = state" in digest
    assert "db.set_flag(ai_switch.WATCH_FLAG, marks[ai_switch.WATCH_FLAG])" in (ROOT / "scripts/sms_control.py").read_text()
    assert "not a confirmation of no requests" in digest                 # a check that cannot be made is never "no requests"
    server = (ROOT / "src/sgt/ops/chartserver.py").read_text()
    assert '"ai": {"on": ai_switch.on()}' in server
    page = (ROOT / "src/sgt/ops/templates/trade_charts.html").read_text()
    assert page.count("JN_AI_OFF") == 4 and "runs nightly once the OpenAI key works" not in page


def test_no_trading_code_reads_the_models_output():
    """The analysis explains closed trades. Nothing that decides, sizes, prices or exits a trade may import it or
    read its tables, so turning it off cannot change a trade."""
    bad = []
    for pkg in ("fast", "megacap", "pilot", "allocation", "options", "intraday", "strategy", "risk", "brokers"):
        for f in (ROOT / "src/sgt" / pkg).rglob("*.py"):
            text = f.read_text()
            if re.search(r"sgt\.ai\b|from sgt import ai\b|trade_ai\b|trade_insights\b|reports/insights", text):
                bad.append(str(f.relative_to(ROOT)))
    assert bad == []
    listener = (ROOT / "scripts/fade_live.py").read_text()
    assert listener.count("from sgt.ai import") == 3 and listener.count("ai_tick") == 2       # defined once, run by its own loop, nowhere else


def test_the_runner_has_one_hand_command_for_the_switch_and_it_runs_as_the_job_user():
    entry = (ROOT / "deploy/fly/entrypoint.sh").read_text()
    drop = entry.index('exec setpriv --reuid=sgt --regid=sgt --init-groups "$0" "$@"')
    at = entry.index('if [ "${1:-}" = "ai" ]; then')
    assert at > drop and 'python -m sgt.ai.switch "${2:-state}"' in entry and "reports/ai/switch.log" in entry
    assert "analyst) run reports/insights/run.log python /app/scripts/trade_analyst.py ;;" in entry
    assert "PYTHONPATH=/app/src:/app/scripts" in (ROOT / "deploy/fly/Dockerfile").read_text()


# ---- while OFF: the nightly report's watch (owner 2026-12-15: "Report any unexpected request or counter increase
# through normal monitoring"; "distinguish: verified zero requests within a stated observation window; a detected
# request or token increase; missing or incomplete monitoring evidence. Missing logs must not produce 'no requests'.") ----
OTHER = '2026-12-15 10:00:00,000 INFO httpx HTTP Request: GET https://data.alpaca.markets/v2/x "HTTP/1.1 200 OK"'
VENDOR = '2026-12-15 11:00:00,000 INFO httpx HTTP Request: POST https://api.openai.com/v1/chat/completions "HTTP/1.1 200 OK"'


def _add(path: Path, *lines: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "a") as f:
        f.write("".join(line + "\n" for line in lines))
    return path


@pytest.fixture()
def watch(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)                       # the switch file is looked for under the working directory
    d = OpsStore(tmp_path / "ops.db")
    d.set_flag("ai_tokens:2026-12-14", "59525")
    logs = (_add(tmp_path / "fast" / "listener.log", VENDOR, OTHER), _add(tmp_path / "insights" / "run.log", "=== job"))
    return d, logs


def test_the_first_check_only_starts_the_watch_and_claims_nothing(watch):
    d, logs = watch
    kind, words = switch.off_watch(d, NOW, logs)
    assert kind == switch.SAID_STARTED and "request watch started 12-14 18:00 UTC" in words and "no request" not in words
    was = json.loads(d.flag(switch.WATCH_FLAG))
    assert was["sum"] == 59525 and was["seen"] == 0 and was["logs"] == {str(p): p.stat().st_size for p in logs}


def test_verified_zero_names_its_window_and_reads_only_what_was_written_since(watch):
    d, logs = watch
    switch.off_watch(d, NOW, logs)                                       # the vendor line already in the log is before it
    _add(logs[0], OTHER, OTHER)
    _add(logs[1], "trade analyst: off (switch reports/ai/ON absent; no request is made)")
    kind, words = switch.off_watch(d, NOW + timedelta(days=1), logs)
    assert kind == switch.SAID_VERIFIED
    assert "no request and no counter change, 12-14 18:00 to 12-15 18:00 UTC" in words and "billing not visible" in words
    kind, words = switch.off_watch(d, NOW + timedelta(days=9), logs)     # quiet for as long as nothing moves; one window
    assert kind == switch.SAID_VERIFIED and "12-14 18:00 to 12-23 18:00 UTC" in words


def test_a_request_line_or_a_counter_rise_is_detected_and_said_every_night_until_the_switch_is_turned(watch):
    d, logs = watch
    switch.off_watch(d, NOW, logs)
    _add(logs[1], VENDOR)                                                # the nightly job asked the vendor
    kind, words = switch.off_watch(d, NOW + timedelta(days=1), logs)
    assert kind == switch.SAID_DETECTED and "1 request line to the model vendor in the logs" in words
    assert "token counter" not in words and "chat/completions" not in words          # a count, never the line itself
    d.set_flag("ai_tokens:2026-12-16", "1200")
    _add(logs[0], OTHER, VENDOR)
    for night in (2, 3):                                                 # never re-based, never counted twice
        kind, words = switch.off_watch(d, NOW + timedelta(days=night), logs)
        assert kind == switch.SAID_DETECTED and "2 request lines to the model vendor" in words
        assert "the token counter rose by 1,200" in words and "12-14 18:00 to" in words
    assert json.loads(d.flag(switch.WATCH_FLAG))["sum"] == 59525


@pytest.mark.parametrize("damage, said", [
    (lambda logs: logs[0].unlink(), "listener.log missing or unreadable"),
    (lambda logs: logs[1].write_text(""), "run.log is shorter than at the last check (replaced or cut)"),
    (lambda logs: (logs[0].unlink(), logs[0].mkdir()), "listener.log missing or unreadable"),
])
def test_missing_or_cut_logs_are_incomplete_evidence_and_never_no_requests(watch, damage, said):
    d, logs = watch
    switch.off_watch(d, NOW, logs)
    damage(logs)
    kind, words = switch.off_watch(d, NOW + timedelta(days=1), logs)
    assert kind == switch.SAID_INCOMPLETE and said in words and "Not a confirmation of no requests" in words
    assert "no request and no counter change" not in words and "12-14 18:00 to 12-15 18:00 UTC" in words
    assert json.loads(d.flag(switch.WATCH_FLAG))["at"] == (NOW + timedelta(days=1)).isoformat()   # the next window starts here


def test_a_log_that_was_missing_when_the_watch_began_is_never_assumed_empty(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    d = OpsStore(tmp_path / "ops.db")
    logs = (_add(tmp_path / "listener.log", OTHER), tmp_path / "insights" / "run.log")
    kind, words = switch.off_watch(d, NOW, logs)
    assert kind == switch.SAID_STARTED and "not readable now: run.log" in words
    _add(logs[1], "=== job")                                             # it appears later: its earlier content is unknown
    kind, words = switch.off_watch(d, NOW + timedelta(days=1), logs)
    assert kind == switch.SAID_INCOMPLETE and "run.log was not readable when the watch began" in words
    kind, words = switch.off_watch(d, NOW + timedelta(days=2), logs)     # both there since the restart: a full window
    assert kind == switch.SAID_VERIFIED and "12-15 18:00 to 12-16 18:00 UTC" in words


def test_a_detection_is_kept_even_when_a_log_is_also_missing(watch):
    d, logs = watch
    switch.off_watch(d, NOW, logs)
    _add(logs[0], VENDOR)
    logs[1].unlink()
    kind, words = switch.off_watch(d, NOW + timedelta(days=1), logs)
    assert kind == switch.SAID_DETECTED and "1 request line" in words and "also not checked: run.log missing" in words


def test_a_request_line_split_across_read_chunks_is_still_counted(watch, monkeypatch):
    d, logs = watch
    switch.off_watch(d, NOW, logs)
    monkeypatch.setattr(switch, "CHUNK", 37)                             # smaller than one line
    _add(logs[0], OTHER, VENDOR, OTHER, VENDOR)
    kind, words = switch.off_watch(d, NOW + timedelta(days=1), logs)
    assert kind == switch.SAID_DETECTED and "2 request lines" in words


def test_turning_the_analysis_on_ends_the_watch_and_off_again_starts_a_new_one(watch):
    d, logs = watch
    switch.off_watch(d, NOW, logs)
    turn_on(NOW + timedelta(hours=1))
    d.set_flag("ai_tokens:2026-12-15", "5000")                           # spent while ON: expected, never a warning
    _add(logs[0], VENDOR)
    assert switch.off_watch(d, NOW + timedelta(days=1), logs) == ("", "") and d.flag(switch.WATCH_FLAG) == ""
    switch.turn("off")
    assert switch.off_watch(d, NOW + timedelta(days=2), logs)[0] == switch.SAID_STARTED
    assert json.loads(d.flag(switch.WATCH_FLAG))["sum"] == 64525
    assert switch.off_watch(d, NOW + timedelta(days=3), logs)[0] == switch.SAID_VERIFIED


def test_building_the_report_moves_nothing_until_it_is_sent(watch):
    """The report is built by a read (``off_check``); its caller stores the state after sending. A report built twice,
    or built and never sent, must read the same and leave the watch where it was."""
    d, logs = watch
    first = switch.off_check(d, NOW, logs)
    assert first[0] == switch.SAID_STARTED and d.flag(switch.WATCH_FLAG) is None
    assert switch.off_check(d, NOW, logs) == first                      # built again: the same words, the same state
    d.set_flag(switch.WATCH_FLAG, first[2])                              # the job, after the report was sent
    _add(logs[0], VENDOR)
    one = switch.off_check(d, NOW + timedelta(days=1), logs)
    assert one[0] == switch.SAID_DETECTED and switch.off_check(d, NOW + timedelta(days=1), logs) == one
    assert json.loads(d.flag(switch.WATCH_FLAG))["seen"] == 0            # not stored: nothing was sent
