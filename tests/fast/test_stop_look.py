"""stop-look-v2 (owner 2026-12-14: "Address the 10-second versus 2-second mismatch ... Preserve the stop threshold and
registered reference calculations. Record the monitoring version and timing prospectively. Test burst traffic, stale
data, disconnections, reconnection, and multiple open positions.").

Between two passes the open shorts are looked at every 2 s by the SAME exit check. Nothing here gives a look within
2 s of the full tape: the feed is one exchange, and that limit is said where the rule is written (fade.STOP_LOOK_RULE)."""
from __future__ import annotations

import asyncio
import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
import fade_live as fl  # noqa: E402

from sgt.fast import fade  # noqa: E402
from sgt.ops import approvals as ap  # noqa: E402
from sgt.ops.store import OpsStore  # noqa: E402

ET = ZoneInfo("America/New_York")
T10 = datetime(2026, 11, 2, 10, 0, tzinfo=ET).astimezone(timezone.utc)
ALERT_AT = T10 - timedelta(seconds=10)


class Outbox(list):
    def __call__(self, text):
        self.append(text)


@pytest.fixture()
def db(tmp_path):
    fade._LOOKS.clear()
    return OpsStore(tmp_path / "ops.db")


def rows(db):
    with db.tx() as c:
        return [dict(r) for r in c.execute("SELECT * FROM fade_trades ORDER BY id")]


def opened(db, out, *symbols, px=10.0):
    ap.arm(db, T10)
    for i, s in enumerate(symbols, 1):
        fade.on_alert(db, fade.LiveAlert(s, "volume_spike", ALERT_AT, "-1", i, None), now=T10)
    fade.monitor(db, out, lambda s: px, now=T10 + timedelta(seconds=20))
    assert [r["status"] for r in rows(db)] == ["open"] * len(symbols)


class Feed:
    """The live quote as the book calls it: a price per symbol, the print's time beside it, every call counted."""

    def __init__(self, **px):
        self.px, self.calls, self.seen, self.at = dict(px), [], {}, {}

    def __call__(self, symbol, since=None):
        self.calls.append(symbol)
        p = self.px.get(symbol)
        if isinstance(p, Exception):
            raise p
        self.seen[symbol] = {"at": self.at.get(symbol), "px": p, "why": None} if p else {"at": None, "why": "the quote request failed"}
        return p


def test_the_looks_stay_inside_their_request_bound_however_many_shorts_are_open():
    assert [fade.stop_look_every(n) for n in (0, 1, 2, 3, 6)] == [2.0, 2.0, 2.0, 3.0, 6.0]
    for n in range(1, 51):                       # a burst of open positions: one request each a look
        assert n * 60.0 / fade.stop_look_every(n) <= fade.STOP_LOOKS_A_MINUTE
    assert fade.stop_look_every(-3) == fade.STOP_LOOK_S and fade.STOP_LOOK_S == 2.0 and fade.STOP_LOOKS_A_MINUTE == 60


def test_a_look_between_passes_books_the_stop_exactly_as_a_pass_does_and_records_its_timing(db, tmp_path):
    out = Outbox()
    opened(db, out, "UP")
    feed = Feed(UP=11.9)
    assert fade.look_stops(db, out, feed, now=T10 + timedelta(seconds=22)) == 1          # under the level: nothing
    assert rows(db)[0]["status"] == "open" and rows(db)[0]["est_last"] == 11.9
    feed.px["UP"] = 12.5
    n = len(out)
    assert fade.look_stops(db, out, feed, now=T10 + timedelta(seconds=24)) == 1
    r = rows(db)[0]
    # the same threshold (20% over the entry) and the same reference (the print the look saw, never under the level)
    assert (r["status"], r["reason"], r["est_exit"]) == ("est_closed", "stop", 12.5) and len(out) == n + 1
    look = json.loads(r["stop_look"])
    assert look["rule"] == fade.STOP_LOOK_RULE == "stop-look-v2 2026-12-14" and look["look"] == "between passes"
    assert look["every_s"] == 2.0 and look["pass_every_s"] == 10.0 and look["looks"] == 2      # two exit checks since it opened
    assert look["since_prev_look_s"] is not None and look["longest_gap_s"] >= look["since_prev_look_s"] >= 0
    assert r["id"] not in fade._LOOKS
    # the very same crossing seen by a pass books the same numbers, and says it was the pass
    other = OpsStore(tmp_path / "other.db")
    fade._LOOKS.clear()
    opened(other, Outbox(), "UP")
    fade.monitor(other, Outbox(), lambda s: 12.5, now=T10 + timedelta(seconds=24))
    p = rows(other)[0]
    assert (p["status"], p["reason"], p["est_exit"]) == (r["status"], r["reason"], r["est_exit"])
    assert json.loads(p["stop_look"])["look"] == "pass" and json.loads(p["stop_look"])["looks"] == 1
    # exactly at the level is a stop; a hair under is not (the comparison is the pass's own)
    assert fade.STOP == 0.20


def test_a_look_is_the_exit_check_only_no_entry_no_qualification_and_no_request_when_nothing_is_open(db):
    out, feed = Outbox(), Feed(NEW=10.0)
    assert fade.look_stops(db, out, feed) == 0 and feed.calls == []                       # nothing open: no request
    ap.arm(db, T10)
    fade.on_alert(db, fade.LiveAlert("NEW", "volume_spike", ALERT_AT, "-1", 1, None), now=T10)
    assert rows(db)[0]["status"] == "pending"
    assert fade.look_stops(db, out, feed, now=T10 + timedelta(seconds=20)) == 0
    assert rows(db)[0]["status"] == "pending" and feed.calls == [] and out == []           # entries are the pass's


def test_many_open_shorts_are_each_looked_at_and_one_failing_never_stops_the_others(db):
    out = Outbox()
    opened(db, out, "AAA", "BBB", "CCC")
    feed = Feed(AAA=12.2, BBB=RuntimeError("boom"), CCC=12.4)
    assert fade.look_stops(db, out, feed, now=T10 + timedelta(seconds=30)) == 3
    a, b, c = rows(db)
    assert (a["status"], a["est_exit"], c["status"], c["est_exit"]) == ("est_closed", 12.2, "est_closed", 12.4)
    assert b["status"] == "open" and feed.calls == ["AAA", "BBB", "CCC"]


def test_the_same_stale_print_is_never_written_again_and_never_an_exit(db, monkeypatch):
    out = Outbox()
    opened(db, out, "HALT")
    feed = Feed(HALT=10.4)
    feed.at["HALT"] = "2026-11-02T15:00:30+00:00"
    writes = []
    real = fade._set
    monkeypatch.setattr(fade, "_set", lambda *a, **k: writes.append(k) or real(*a, **k))
    for i in range(30):                                   # a minute of looks at a halted stock: one print, repeated
        assert fade.look_stops(db, out, feed, now=T10 + timedelta(seconds=22 + 2 * i)) == 1
    assert [sorted(w) for w in writes] == [["est_last", "est_last_print_at"]]                   # written once
    r = rows(db)[0]
    assert r["status"] == "open" and r["est_last"] == 10.4 and r["est_last_print_at"] == "2026-11-02T15:00:30+00:00"
    feed.px["HALT"], feed.at["HALT"] = 13.1, "2026-11-02T15:10:38+00:00"        # it reopens over the level: a gap
    fade.look_stops(db, out, feed, now=T10 + timedelta(minutes=10, seconds=40))
    r = rows(db)[0]
    assert (r["status"], r["reason"], r["est_exit"]) == ("est_closed", "stop", 13.1)   # the print seen; a gap is paid in full
    assert json.loads(r["stop_look"])["looks"] == 31


def test_a_feed_that_does_not_answer_is_no_exit_and_the_first_answer_after_it_is_used(db):
    out = Outbox()
    opened(db, out, "NET")
    feed = Feed(NET=None)                                 # the request failed: no price
    for i in range(5):
        assert fade.look_stops(db, out, feed, now=T10 + timedelta(seconds=22 + 2 * i)) == 1
    r = rows(db)[0]
    assert r["status"] == "open" and r["est_last"] == 10.0                       # the last mark stays; no stop is invented
    feed.px["NET"] = 12.6                                 # the feed is back
    fade.look_stops(db, out, feed, now=T10 + timedelta(seconds=34))
    r = rows(db)[0]
    assert (r["status"], r["reason"], r["est_exit"]) == ("est_closed", "stop", 12.6)
    assert json.loads(r["stop_look"])["looks"] == 6


def test_the_timer_and_the_owners_no_still_close_a_short_between_passes(db):
    out = Outbox()
    opened(db, out, "TIME")
    feed = Feed(TIME=9.0)
    assert fade.look_stops(db, out, feed, now=T10 + timedelta(minutes=59)) == 1 and rows(db)[0]["status"] == "open"
    fade.look_stops(db, out, feed, now=T10 + timedelta(minutes=61))
    r = rows(db)[0]
    assert (r["status"], r["reason"], r["est_exit"]) == ("est_closed", "60 min", 9.0)


def test_the_look_records_are_bounded_and_a_first_look_has_no_gap(db):
    fade._LOOKS.clear()
    first = fade._looked(1, fade.LOOK_PASS)
    assert first["since_prev_look_s"] is None and first["longest_gap_s"] is None and first["looks"] == 1
    for rid in range(2, 200):
        fade._looked(rid, fade.LOOK_BETWEEN)
    assert len(fade._LOOKS) <= fade._LOOKS_MAX


# --- the listener's loop between two passes -----------------------------------------------------------------------------

class Clock:
    def __init__(self):
        self.t, self.sleeps = 100.0, []

    def __call__(self):
        return self.t

    async def sleep(self, s):
        self.sleeps.append(round(s, 3))
        self.t += s


def between(open_shorts, look_takes=0.1, fail_at=()):
    clock, at = Clock(), []

    async def look():
        at.append(round(clock.t - 100.0, 2))
        clock.t += look_takes
        if len(at) in fail_at:
            raise RuntimeError("the look failed")
        return open_shorts(len(at)) if callable(open_shorts) else open_shorts
    n = asyncio.run(fl.looks_between_passes(look, tick=10, clock=clock, sleep=clock.sleep))
    return n, at, round(clock.t - 100.0, 2)


def test_between_two_passes_one_or_two_open_shorts_are_looked_at_every_two_seconds_and_the_pass_is_not_delayed():
    n, at, total = between(1)
    assert n == 4 and at == [2.0, 4.1, 6.2, 8.3] and 10.0 <= total <= 10.2        # 4 looks + the pass: none over ~2 s apart
    assert between(2)[0] == 4
    n, at, total = between(0)                               # nothing open: one look (a database read), then the pass
    assert n == 1 and at == [2.0] and total <= 10.2
    n, at, total = between(lambda i: 0 if i == 1 else 1)    # (a short can only open in a pass: nothing more this tick)
    assert n == 1


def test_more_open_shorts_slow_the_looks_and_a_slow_or_failing_look_never_runs_past_the_pass():
    n, at, total = between(3)                               # 3 open: every 3 s
    assert at == [2.0, 5.1, 8.2] and total <= 10.2
    n, at, total = between(6)                               # 6 open: every 6 s
    assert at == [2.0, 8.1]
    n, at, total = between(1, look_takes=4.0)               # a request that takes 4 s: fewer looks, the pass at most one look late
    assert at == [2.0, 8.0] and total <= 12.0
    n, at, total = between(1, fail_at=(2,))                 # a look that fails is logged; the looks go on
    assert n == 3 and len(at) == 4 and total <= 10.2
    n, at, total = between(1, look_takes=0.1)
    assert all(b - a <= 2.2 for a, b in zip(at, at[1:]))


def test_a_halted_stocks_stale_print_is_judged_once_for_the_looks_of_eight_seconds(monkeypatch):
    asked, t = [], [1000.0]
    monkeypatch.setattr(fl, "halted_like", lambda client, symbol, at: asked.append(symbol) or True)
    monkeypatch.setattr(fl.time, "monotonic", lambda: t[0])
    old = datetime(2026, 12, 14, 15, 4, 37, tzinfo=timezone.utc)

    class Resp:
        status_code = 200

        def __init__(self, at):
            self.at = at

        def json(self):
            return {"trade": {"p": 1.71, "t": self.at.isoformat(), "x": "V"}}

    class Client:
        def __init__(self):
            self.n, self.at = 0, old

        def get(self, path, params=None):
            self.n += 1
            return Resp(self.at)
    c = Client()
    quote = fl.iex_quote(c, now=lambda: old + timedelta(minutes=5))
    for i in range(4):                                      # four looks in 6 s at the same stale print
        t[0] = 1000.0 + 2 * i
        assert quote("ESYN") is None and "likely halted" in quote.seen["ESYN"]["why"]
    assert asked == ["ESYN"] and c.n == 4                   # one halt judgement, one last-print request a look
    t[0] = 1010.0                                           # the next pass, 10 s on: judged afresh, as before
    assert quote("ESYN") is None and asked == ["ESYN", "ESYN"]
    c.at = old + timedelta(minutes=4, seconds=59)           # a NEW print (the reopening): judged on its own
    t[0] = 1011.0
    quote("ESYN")
    assert len(asked) == 2                                  # a fresh print is not stale: no halt question at all


class Wire:
    """The vendor's answer to a last-print request, as the watched client sees it; every request counted."""

    def __init__(self, price=12.6, code=200):
        self.price, self.code, self.n = price, code, 0

    def get(self, path, params=None):
        self.n += 1
        if isinstance(self.code, Exception):
            raise self.code
        at = datetime.now(timezone.utc).isoformat()

        class R:
            status_code = self.code

            def json(_):
                return {"trade": {"p": self.price, "t": at, "x": "V"}}
        return R()


def live_quote(wire, health):
    from sgt.fast import feed_health, live_feed
    return fl.iex_quote(feed_health.watched(wire, health, live_feed.feeds))


@pytest.fixture()
def during_the_hold(monkeypatch):
    """The listener's look takes the time from the clock; these shorts were opened at T10, so the clock is set inside
    their hour (otherwise the timer, correctly, closes them at the first look)."""
    monkeypatch.setattr(fade, "utcnow", lambda: T10 + timedelta(seconds=40))


def test_no_look_runs_while_the_feed_is_marked_unavailable_and_none_is_made_up_when_it_returns(db, during_the_hold):
    from sgt.fast import feed_health
    out, health, wire = Outbox(), feed_health.Health(), Wire(price=12.6)
    opened(db, out, "DOWN")
    quote = live_quote(wire, health)
    health.state = feed_health.UNAVAILABLE                      # the pass's guard has marked the feed away
    for _ in range(5):
        assert fl.stop_look_once(db, out, quote, health) == 0
    assert wire.n == 0 and rows(db)[0]["status"] == "open"       # no request, no exit, nothing invented
    health.state = feed_health.OK                               # the guard has seen it answer again
    assert fl.stop_look_once(db, out, quote, health) == 1 and wire.n == 1
    r = rows(db)[0]
    assert (r["status"], r["reason"], r["est_exit"]) == ("est_closed", "stop", 12.6)


def test_a_looks_requests_never_count_towards_a_pass_so_the_feed_failure_rule_reads_what_it_read_before(db, during_the_hold):
    from sgt.fast import feed_health
    out, health, wire = Outbox(), feed_health.Health(), Wire(price=10.2)
    opened(db, out, "TALLY")
    quote = live_quote(wire, health)
    now = datetime.now(timezone.utc)
    for _ in range(4):                                           # answered looks between two passes
        assert fl.stop_look_once(db, out, quote, health) == 1
    assert wire.n == 4 and (health._ok, health._bad) == (0, 0)   # not counted
    # the pass's own request fails twice running: the feed is down after two failed passes, looks or no looks
    wire.code = 503
    assert quote("TALLY") is None and (health._ok, health._bad) == (0, 1)
    wire.code = 200
    fl.stop_look_once(db, out, quote, health)                    # an answered look in between changes nothing
    assert health.pass_done(now) is None and health._failed == 1
    wire.code = 503
    quote("TALLY")
    wire.code = 200
    fl.stop_look_once(db, out, quote, health)
    assert health.pass_done(now) == "down" and health.blocked()
    # and failed looks alone never take the feed down either: the pass decides
    health2, wire2 = feed_health.Health(), Wire(code=503)
    q2 = live_quote(wire2, health2)
    for _ in range(6):
        fl.stop_look_once(db, out, q2, health2)
    assert (health2._ok, health2._bad) == (0, 0) and health2.pass_done(now) is None and not health2.blocked()
    # the quiet is this thread's and ends with the block
    with health2.unnoted():
        health2.note(True)
    health2.note(True)
    assert health2._ok == 1


def test_a_request_that_raises_inside_a_look_is_no_exit_and_the_next_look_reads_again(db, during_the_hold):
    import httpx

    from sgt.fast import feed_health
    out, health, wire = Outbox(), feed_health.Health(), Wire(code=httpx.ConnectError("gone"))
    opened(db, out, "DROP")
    quote = live_quote(wire, health)
    for _ in range(3):
        assert fl.stop_look_once(db, out, quote, health) == 1    # the connection is gone: no price, no exit, no crash
    assert rows(db)[0]["status"] == "open" and wire.n == 3
    wire.code, wire.price = 200, 12.9                            # reconnected
    fl.stop_look_once(db, out, quote, health)
    assert (rows(db)[0]["status"], rows(db)[0]["est_exit"]) == ("est_closed", 12.9)


def test_the_listener_runs_the_looks_on_the_books_own_thread():
    src = (Path(fl.__file__)).read_text()
    assert "await looks_between_passes(lambda: short_thread.run(stop_look), changed=fade.rows_taken)" in src
    assert "held = stop_look_once(db, send, quote, health)" in src       # first in the round (entry-look-v1)
    assert fl.TICK == 10 and fl.STOP_LOOK_MARGIN_S == 0.5 and fl.HALT_RECHECK_S == 8.0
