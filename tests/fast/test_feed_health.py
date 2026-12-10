"""Feed-failure behaviour of the alert books (``sgt.fast.feed_health``, feed-failure-v1, 2026-12-10).

Owner: "Block new entries when required data is unavailable; mark affected open positions unmonitored and notify
through the existing failure path. Recovery must be explicit and tested, with no silent fallback." And: "Refusing an
unauthorized SIP setting must not silently strand existing positions or stop unrelated monitoring. Separate failed
entry readiness from position-state reconciliation and failure notification."""
from __future__ import annotations

import inspect
import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from sgt.fast import fade, feed_health as fh, live_feed
from sgt.ops.store import OpsStore

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
import fade_live as fl  # noqa: E402

T0 = datetime(2026, 12, 10, 15, 0, tzinfo=timezone.utc)                  # 10:00 ET


@pytest.fixture()
def db(tmp_path):
    return OpsStore(tmp_path / "ops.db")


@pytest.fixture(autouse=True)
def fresh():
    live_feed.feed.cache_clear()
    yield
    live_feed.feed.cache_clear()


def short(db, symbol, status="open", posted=T0, i=[0]):
    i[0] += 1
    with db.tx() as c:
        return c.execute("INSERT INTO fade_trades(symbol, session, alert_type, posted_at, channel, message_id, status, "
                         "reason, weight, created_at, est_entry, est_entry_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                         (symbol, "2026-12-10", "new_high", posted.isoformat(), "-1", i[0], status, "veto", 0.0125,
                          posted.isoformat(), 2.0 if status == "open" else None,
                          posted.isoformat() if status == "open" else None)).lastrowid


def long(db, symbol, status="open", i=[500]):
    i[0] += 1
    with db.tx() as c:
        return c.execute("INSERT INTO long_trades(fade_id, symbol, session, status, created_at) VALUES (?,?,?,?,?)",
                         (i[0], symbol, "2026-12-10", status, T0.isoformat())).lastrowid


def row(db, table, rid):
    with db.read() as c:
        return dict(c.execute(f"SELECT * FROM {table} WHERE id=?", (rid,)).fetchone())


class Rig:
    """A guard with a scripted probe and a recorded sender; ``fail()`` / ``good()`` play one book pass."""
    def __init__(self, db, probes=()):
        self.h, self.sent, self.probes, self.beats = fh.Health(), [], list(probes), []
        self.g = fh.Guard(db, self.h, probe=lambda: self.probes.pop(0) if self.probes else False,
                          send=self.sent.append, skip_entries=fade.feed_skip, heartbeat=self.beats.append)

    def fail(self, at):
        self.h.note(False, "HTTP 503")
        return self.g.step(at)

    def good(self, at):
        self.h.note(True)
        return self.g.step(at)


# ---- entry readiness ----------------------------------------------------------------------------------------------

def test_one_failed_pass_is_not_an_outage_and_two_in_a_row_are(db):
    r = Rig(db)
    assert r.fail(T0) is False and r.h.state == fh.OK and r.sent == []
    assert r.fail(T0 + timedelta(seconds=10)) is True and r.h.state == fh.UNAVAILABLE      # M9: within two passes
    assert fh.FAILED_PASSES == 2 and fh.RECOVER_PASSES == 2


def test_a_pass_with_any_answered_request_is_not_a_failed_pass_and_resets_the_run(db):
    r = Rig(db)
    r.fail(T0)
    r.h.note(False, "HTTP 500"), r.h.note(True)             # one symbol failed, another answered: the feed is there
    assert r.g.step(T0 + timedelta(seconds=10)) is False
    assert r.fail(T0 + timedelta(seconds=20)) is False and r.h.state == fh.OK               # the run starts again


def test_a_pass_that_made_no_live_request_decides_nothing(db):
    r = Rig(db)
    assert r.g.step(T0) is False and r.g.step(T0 + timedelta(seconds=10)) is False and r.h.state == fh.OK


# ---- reconciliation while the feed is away -------------------------------------------------------------------------

def test_open_positions_are_marked_unmonitored_once_and_nothing_else_on_the_row_moves(db):
    a, b, flat = short(db, "AAA"), long(db, "BBB"), long(db, "CCC", status="settled")
    before = row(db, "fade_trades", a)
    r = Rig(db)
    r.fail(T0), r.fail(T0 + timedelta(seconds=10))
    after = row(db, "fade_trades", a)
    span = json.loads(after.pop("unmonitored"))
    before.pop("unmonitored")
    assert after == before                                   # status, prices, reason: untouched; no exit was booked
    assert span["rule"] == fh.RULE and span["spans"] == [
        {"from": (T0 + timedelta(seconds=10)).isoformat(), "to": None, "why": "unavailable: HTTP 503"}]
    assert fh.spans(row(db, "long_trades", b)["unmonitored"])[0]["to"] is None
    assert row(db, "long_trades", flat)["unmonitored"] is None           # not open: nothing to monitor
    r.g.step(T0 + timedelta(seconds=20)), r.g.step(T0 + timedelta(seconds=30))             # later passes: still one span
    assert len(fh.spans(row(db, "fade_trades", a)["unmonitored"])) == 1
    assert fh.blind_minutes(row(db, "fade_trades", a)["unmonitored"]) == float("inf")


def test_an_alert_whose_entry_minute_ends_while_the_feed_is_away_is_recorded_as_not_entered_for_that_reason(db):
    late = short(db, "LATE", status="pending", posted=T0 - timedelta(minutes=3))
    soon = short(db, "SOON", status="pending", posted=T0 + timedelta(seconds=5))            # still inside its minute
    r = Rig(db)
    r.fail(T0), r.fail(T0 + timedelta(seconds=10))
    got = row(db, "fade_trades", late)
    assert (got["status"], got["reason"], got["est_entry"]) == ("skipped", fade.FEED_REASON, None)
    assert got["entry_elig"] == fade.ELIG_UNKNOWN and fade.FEED_REASON == fh.SKIP_REASON
    assert row(db, "fade_trades", soon)["status"] == "pending"           # the feed may be back in time: it waits
    with db.read() as c:                                                  # and the decision is on the record
        assert c.execute("SELECT COUNT(*) FROM decisions WHERE ref=? AND state_to='skipped'", (late,)).fetchone()[0] == 1


def test_the_owner_is_told_once_through_the_failure_sender_and_the_report_flag_is_set(db):
    short(db, "AAA")
    r = Rig(db)
    r.fail(T0), r.fail(T0 + timedelta(seconds=10))
    r.g.step(T0 + timedelta(seconds=20)), r.g.step(T0 + timedelta(seconds=30))
    assert len(r.sent) == 1 and "Live market data unavailable" in r.sent[0] and "AAA short" in r.sent[0]
    assert "No new paper trade is opened" in r.sent[0] and "No other feed is read in its place" in r.sent[0]
    assert json.loads(db.flag(fh.FLAG))["state"] == fh.UNAVAILABLE
    assert len(r.beats) == 3                                 # the listener's heartbeat keeps running: a feed alarm,
    line = fh.report_line(db, "2026-12-10")                  # not a dead listener
    assert "live market data unavailable since 15:00 UTC (HTTP 503)" in line and "AAA short still unmonitored" in line
    with db.read() as c:
        assert c.execute("SELECT COUNT(*) FROM audit WHERE event='feed_down'").fetchone()[0] == 1


# ---- recovery -------------------------------------------------------------------------------------------------------

def test_recovery_needs_two_answered_probes_in_a_row_and_then_closes_the_span_with_how_long_it_was_blind(db):
    a = short(db, "AAA")
    r = Rig(db, probes=[True, False, True, True])
    r.fail(T0), r.fail(T0 + timedelta(seconds=10))           # down at +10 s; that pass's probe answers (1 of 2)
    assert r.g.step(T0 + timedelta(seconds=20)) is True      # probe fails: the count starts again
    assert r.g.step(T0 + timedelta(seconds=30)) is True      # probe answers (1 of 2)
    assert r.h.state == fh.UNAVAILABLE and fh.blind_minutes(row(db, "fade_trades", a)["unmonitored"]) == float("inf")
    assert r.g.step(T0 + timedelta(seconds=310)) is False    # second answered probe in a row: back, reconciled, told
    (span,) = fh.spans(row(db, "fade_trades", a)["unmonitored"])
    assert span["to"] == (T0 + timedelta(seconds=310)).isoformat() and span["blind_s"] == 300.0
    assert fh.blind_minutes(row(db, "fade_trades", a)["unmonitored"]) == 5.0
    assert db.flag(fh.FLAG) == "" and len(r.sent) == 2
    assert "answering again" in r.sent[1] and "AAA 5 min" in r.sent[1] and "estimates are uncertain" in r.sent[1]
    assert "AAA short 5 min" in fh.report_line(db, "2026-12-10")
    assert row(db, "fade_trades", a)["status"] == "open"     # nothing was closed or priced meanwhile


def test_a_second_outage_adds_a_second_span_and_the_minutes_add_up(db):
    a = short(db, "AAA")
    r = Rig(db, probes=[True, True, True, True])
    r.fail(T0), r.fail(T0 + timedelta(seconds=10)), r.g.step(T0 + timedelta(seconds=70))
    assert r.h.state == fh.OK
    r.fail(T0 + timedelta(minutes=10)), r.fail(T0 + timedelta(minutes=10, seconds=10))
    r.g.step(T0 + timedelta(minutes=12, seconds=10))
    got = fh.spans(row(db, "fade_trades", a)["unmonitored"])
    assert [s["blind_s"] for s in got] == [60.0, 120.0] and fh.blind_minutes(row(db, "fade_trades", a)["unmonitored"]) == 3.0


def test_a_span_left_open_by_an_earlier_process_is_closed_when_the_feed_is_seen_ok_again(db):
    a = short(db, "AAA")
    fh.mark(db, T0, "unavailable: timeout")                  # the process then died
    r = Rig(db)                                              # a new process: state ok, one stale span
    assert r.g.step(T0 + timedelta(minutes=1)) is False      # started, but no live request answered yet:
    assert fh.blind_minutes(row(db, "fade_trades", a)["unmonitored"]) == float("inf")      # being up proves nothing
    assert r.good(T0 + timedelta(minutes=4)) is False
    assert fh.blind_minutes(row(db, "fade_trades", a)["unmonitored"]) == 4.0 and r.sent == []


def test_the_days_feed_texts_are_capped_and_the_cap_is_never_silent_in_the_log(db, caplog):
    r = Rig(db, probes=[True] * 20)
    for k in range(4):                                       # four outages: down + back each
        at = T0 + timedelta(minutes=10 * k)
        r.fail(at), r.fail(at + timedelta(seconds=10)), r.g.step(at + timedelta(seconds=20))
    assert len(r.sent) == fh.MAX_TEXTS and "text not sent" in caplog.text


# ---- a refused configuration ----------------------------------------------------------------------------------------

def test_a_refused_setting_blocks_entries_marks_positions_tells_the_owner_and_never_recovers_by_itself(db, monkeypatch):
    monkeypatch.setenv(live_feed.ENV, "sip")                 # asked for, not authorized
    a = short(db, "AAA")
    r = Rig(db, probes=[True, True, True])
    with pytest.raises(live_feed.LiveFeedError) as exc:
        live_feed.feed()
    r.h.refuse(str(exc.value), T0)
    assert r.g.step(T0) is True and r.g.step(T0 + timedelta(seconds=10)) is True and r.h.state == fh.REFUSED
    assert r.probes == [True, True, True]                    # no probe: nothing is read, and no other feed either
    assert fh.spans(row(db, "fade_trades", a)["unmonitored"])[0]["why"].startswith("refused: SGT_LIVE_FEED=sip")
    assert len(r.sent) == 1 and "the setting is refused" in r.sent[0] and "needs the setting changed and a restart" in r.sent[0]
    assert len(r.beats) == 2 and live_feed.requested() == "sip (refused)" and live_feed.stamp()["id"] is None


def test_the_listener_starts_on_a_refused_setting_and_only_the_feed_reading_passes_are_held():
    src = inspect.getsource(fl.run)
    assert "health.refuse(str(exc), utcnow())" in src and "except live_feed.LiveFeedError" in src
    assert src.index("if feed_guard.step():") < src.index("fade.monitor(db, send, quote")
    assert "if health.blocked():" in src                     # the long book and the scanner are held the same way


def test_with_a_refused_setting_every_live_reader_gives_its_failure_answer_and_sends_no_request(monkeypatch):
    monkeypatch.setenv(live_feed.ENV, "sip")

    class Client:
        asked = []

        def get(self, *a, **kw):
            self.asked.append(a)
            raise AssertionError("a request was sent on a refused configuration")
    c = Client()
    assert "why" in fl.iex_last(c)("ABCD") and "why" in fl.iex_book(c)("ABCD")
    q = fl.iex_quote(c)
    assert q("ABCD") is None and q.traded_between("ABCD", T0, T0 + timedelta(minutes=1))[0] == "unknown"
    assert fl.iex_context(c)("ABCD") == {} and fl.live_bars(c, "ABCD", T0).empty
    assert fl.scan_bars(c, ["ABCD"], T0) == {} and c.asked == []


# ---- the watched client ----------------------------------------------------------------------------------------------

class R:
    def __init__(self, code):
        self.status_code = code


def test_only_live_requests_of_the_configured_feed_are_counted_and_the_request_is_passed_through_unchanged():
    h, calls = fh.Health(), []

    class Client:
        timeout = 5

        def get(self, path, **kw):
            calls.append((path, kw))
            if path == "/boom":
                raise RuntimeError("down")
            return R(503 if "bad" in path else 200)
    w = fh.watched(Client(), h, lambda: "iex")
    assert w.timeout == 5                                    # everything else of the client is the client's
    w.get("/v2/stocks/AAA/trades/latest", params={"feed": "iex"})
    w.get("/v2/stocks/bad/trades/latest", params={"feed": "iex"})
    w.get("/v2/stocks/AAA/bars", params={"feed": "sip"})     # the official tape: not a live read
    w.get("/v1beta1/news", params={"symbols": "AAA"})        # not market data of the live feed
    with pytest.raises(RuntimeError):
        w.get("/boom", params={"feed": "iex"})               # not under /v2/stocks: raised as it was, not counted
    assert (h._ok, h._bad) == (1, 1) and len(calls) == 5 and calls[0] == ("/v2/stocks/AAA/trades/latest",
                                                                         {"params": {"feed": "iex"}})
    for code, bad in ((401, 1), (403, 1), (429, 1), (500, 1), (404, 0), (422, 0)):
        h2 = fh.Health()
        w2 = fh.watched(type("C", (), {"get": lambda self, p, **k: R(code)})(), h2, lambda: "iex")
        w2.get("/v2/stocks/AAA/quotes/latest", params={"feed": "iex"})
        assert h2._bad == bad, code


# ---- the exit text and the provenance stamp ---------------------------------------------------------------------------

def test_an_exit_text_of_a_position_that_was_unmonitored_says_so_and_calls_the_estimate_uncertain():
    from sgt.fast import brief
    kw = dict(usd=-12.0, pct=-0.01, cost=0.01, entry=2.0, exit_px=2.02, why="60 min", stop=2.4)
    plain = brief.exit_text("short", "AAA", **kw)
    blind = brief.exit_text("short", "AAA", blind_min=5.0, **kw)
    assert "Unmonitored" not in plain
    assert "⚠️ Unmonitored for 5 min while live market data was unavailable: no exit check ran then, so this estimate " \
           "is uncertain." in blind
    assert "Unmonitored for an unknown time" in brief.exit_text("short", "AAA", blind_min=float("inf"), **kw)


def test_the_provenance_stamp_names_requested_feed_identifier_version_time_and_what_the_answer_said_of_its_source():
    s = live_feed.stamp(T0, print_exchange="V", print_at="2026-12-10T14:59:58+00:00", bid_exchange=None)
    assert s == {"rule": live_feed.PROVENANCE, "requested": "iex", "id": "iex-v0", "at": T0.isoformat(),
                 "print_exchange": "V", "print_at": "2026-12-10T14:59:58+00:00"}
    assert "actual" not in s and "source" not in s           # the requested feed is never restated as the actual one


def test_every_decision_of_the_alert_books_carries_the_feed_and_other_books_do_not(db):
    db.decide("short", 1, "AAA", None, "pending", "veto", "rule")
    db.decide("megacap", 2, "META", None, "applied", None, "rule")
    with db.read() as c:
        facts = {r[0]: json.loads(r[1] or "{}") for r in c.execute("SELECT book, facts FROM decisions")}
    assert facts["short"]["live_feed"] == "iex-v0" and "live_feed" not in facts["megacap"]


def test_a_row_made_before_this_version_has_no_stamp_and_is_never_given_one(db):
    a = short(db, "OLD")                                     # inserted without ``feed``, as every earlier row
    fh.mark(db, T0, "unavailable: x"), fh.close_spans(db, T0 + timedelta(minutes=1))
    got = row(db, "fade_trades", a)
    assert got["feed"] is None and got["entry_feed"] is None and got["exit_feed"] is None


def test_a_process_that_starts_while_the_feed_is_still_away_keeps_the_span_open_and_goes_down_again(db):
    a = short(db, "AAA")
    fh.mark(db, T0, "unavailable: timeout")
    r = Rig(db)
    assert r.fail(T0 + timedelta(minutes=1)) is False and r.fail(T0 + timedelta(minutes=1, seconds=10)) is True
    got = fh.spans(row(db, "fade_trades", a)["unmonitored"])
    assert len(got) == 1 and got[0]["from"] == T0.isoformat() and got[0]["to"] is None      # one span, never closed
