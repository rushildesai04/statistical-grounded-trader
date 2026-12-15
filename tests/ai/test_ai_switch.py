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
    assert "ai = [ai_switch.off_watch(db)]" in digest and "if ai_switch.on():" in digest
    assert switch.OFF_CLEAN == "analysis off (no requests)"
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
# through normal monitoring; no further dedicated audit is needed.") ----
def _log(path: Path, *lines: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines) + "\n")
    return path


def _stamp(t: datetime) -> str:
    return t.astimezone().strftime("%Y-%m-%d %H:%M:%S") + ",000"      # as the listener's logger writes it: local time


def test_while_off_the_nightly_line_stays_one_fixed_phrase_until_something_unexpected_is_seen(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)                       # the switch file is looked for under the working directory
    d = OpsStore(tmp_path / "ops.db")
    d.set_flag("ai_tokens:2026-12-14", "59525")
    logs = (_log(tmp_path / "listener.log", f"{_stamp(NOW - timedelta(hours=3))} INFO httpx HTTP Request: GET "
                 'https://api.openai.com/v1/models "HTTP/1.1 200 OK"'), tmp_path / "missing.log")
    assert switch.off_watch(d, NOW, logs) == switch.OFF_CLEAN            # the watch begins: the earlier line is before it
    assert json.loads(d.flag(switch.WATCH_FLAG)) == {"sum": 59525, "at": NOW.isoformat()}
    assert switch.off_watch(d, NOW + timedelta(days=1), logs) == switch.OFF_CLEAN
    assert switch.off_watch(d, NOW + timedelta(days=9), logs) == switch.OFF_CLEAN      # quiet for as long as nothing moves


def test_a_counter_that_rises_while_off_is_said_every_night_in_full(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)                       # the switch file is looked for under the working directory
    d = OpsStore(tmp_path / "ops.db")
    d.set_flag("ai_tokens:2026-12-14", "59525")
    assert switch.off_watch(d, NOW, ()) == switch.OFF_CLEAN
    d.set_flag("ai_tokens:2026-12-16", "1200")                           # a new day's counter appears while off
    for night in (2, 3):
        line = switch.off_watch(d, NOW + timedelta(days=night), ())
        assert line.startswith("⚠️ analysis is OFF, yet since 2026-12-14 18:00 UTC the token counter rose by 1,200")
        assert "unexpected" in line and "request line" not in line
    assert json.loads(d.flag(switch.WATCH_FLAG))["sum"] == 59525         # never quietly re-based


def test_a_request_line_to_the_vendor_while_off_is_said_even_when_no_counter_moved(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)                       # the switch file is looked for under the working directory
    d = OpsStore(tmp_path / "ops.db")
    assert switch.off_watch(d, NOW, ()) == switch.OFF_CLEAN
    other = f"{_stamp(NOW + timedelta(hours=1))} INFO httpx HTTP Request: GET https://data.alpaca.markets/v2/x \"HTTP/1.1 200 OK\""
    vendor = f"{_stamp(NOW + timedelta(hours=2))} INFO httpx HTTP Request: POST https://api.openai.com/v1/chat/completions \"HTTP/1.1 200 OK\""
    logs = (_log(tmp_path / "fast" / "listener.log", other), _log(tmp_path / "insights" / "run.log", "=== job", "trade analyst: off"))
    assert switch.off_watch(d, NOW + timedelta(days=1), logs) == switch.OFF_CLEAN     # other hosts are not the vendor
    _log(logs[1], "=== job", vendor)
    line = switch.off_watch(d, NOW + timedelta(days=1), logs)
    assert "1 request line to the model vendor in the logs" in line and "token counter" not in line
    _log(logs[0], other, vendor)
    assert "2 request lines to the model vendor" in switch.off_watch(d, NOW + timedelta(days=1), logs)


def test_turning_the_analysis_on_ends_the_watch_and_off_again_starts_a_new_one(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)                       # the switch file is looked for under the working directory
    d = OpsStore(tmp_path / "ops.db")
    d.set_flag("ai_tokens:2026-12-14", "100")
    assert switch.off_watch(d, NOW, ()) == switch.OFF_CLEAN
    turn_on(NOW + timedelta(hours=1))
    d.set_flag("ai_tokens:2026-12-15", "5000")                           # spent while ON: expected, never a warning
    assert switch.off_watch(d, NOW + timedelta(days=1), ()) == "" and d.flag(switch.WATCH_FLAG) == ""
    switch.turn("off")
    assert switch.off_watch(d, NOW + timedelta(days=2), ()) == switch.OFF_CLEAN
    assert json.loads(d.flag(switch.WATCH_FLAG))["sum"] == 5100
    assert switch.off_watch(d, NOW + timedelta(days=3), ()) == switch.OFF_CLEAN
