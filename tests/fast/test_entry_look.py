"""entry-look-v1 (owner 2026-12-14: "implement entry checks targeting two-second intervals within the existing shared
request budget ... Preserve eligibility, thresholds, sizing, and registered reference calculations. Give open-position
monitoring priority; faster entry checks must not degrade stop checks, alert intake, or feed-failure detection. Record
the entry-monitoring version, source-print timestamp, decision timestamp, elapsed time from the registered bar start,
and actual intervals between checks. Distinguish waiting for a qualifying print from processing an already available
print. Verify duplicate-entry protection when checks occur more frequently.").

Between two passes a short waiting inside its registered minute is looked at every 2 s by the SAME entry check. Nothing
here gives a print the one-exchange feed does not have, and nothing here says a faster look earns more."""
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

from sgt.fast import fade, feed_health  # noqa: E402
from sgt.ops import approvals as ap  # noqa: E402
from sgt.ops.store import OpsStore  # noqa: E402

ET = ZoneInfo("America/New_York")
T10 = datetime(2026, 11, 2, 10, 0, tzinfo=ET).astimezone(timezone.utc)     # the registered minute of these alerts
ALERT_AT = T10 - timedelta(seconds=10)


def at(seconds: float) -> datetime:
    return T10 + timedelta(seconds=seconds)


class Outbox(list):
    def __call__(self, text):
        self.append(text)


class Feed:
    """The quote as the book calls it: a price per symbol, the print's own time beside it, every call counted."""

    def __init__(self, **px):
        self.px, self.calls, self.seen, self.at = dict(px), [], {}, {}

    def __call__(self, symbol, since=None):
        self.calls.append(symbol)
        p = self.px.get(symbol)
        if isinstance(p, Exception):
            raise p
        self.seen[symbol] = ({"at": self.at.get(symbol), "px": p, "why": None} if p
                             else {"at": None, "why": "no print in the bar yet"})
        return p


@pytest.fixture()
def db(tmp_path):
    fade._LOOKS.clear()
    fade._ENTRY_LOOKS.clear()
    fade._GATE_READS.clear()
    return OpsStore(tmp_path / "ops.db")


def rows(db):
    with db.tx() as c:
        return [dict(r) for r in c.execute("SELECT * FROM fade_trades ORDER BY id")]


def waiting(db, *symbols):
    ap.arm(db, T10)
    for i, s in enumerate(symbols, 1):
        fade.on_alert(db, fade.LiveAlert(s, "volume_spike", ALERT_AT, "-1", i, None), now=at(-4))
    assert [r["status"] for r in rows(db)] == ["pending"] * len(symbols)


def look_of(r) -> dict:
    return json.loads(r["entry_look"])


def test_the_entry_looks_stay_inside_their_own_request_bound_however_many_shorts_wait():
    assert [fade.entry_look_every(n) for n in (0, 1, 2, 3, 6)] == [2.0, 2.0, 4.0, 6.0, 12.0]
    for n in range(1, 41):                       # a burst of alerts in one minute: one request each a look
        assert n * 60.0 / fade.entry_look_every(n) <= fade.ENTRY_LOOKS_A_MINUTE
    assert fade.ENTRY_LOOKS_A_MINUTE == 30 and fade.entry_look_every(-2) == fade.STOP_LOOK_S
    assert fade.ENTRY_LOOK_RULE == "entry-look-v2 2026-12-15"


def test_a_look_between_passes_enters_exactly_as_a_pass_does_and_records_its_timing(db, tmp_path):
    out, feed = Outbox(), Feed(AAA=10.0)
    feed.at["AAA"] = at(1).isoformat()
    waiting(db, "AAA")
    assert fade.look_entries(db, out, feed, now=at(3)) == 1
    r = rows(db)[0]
    # the same decision a pass makes at that moment, on a second book
    fade._ENTRY_LOOKS.clear()
    db2, out2, feed2 = OpsStore(tmp_path / "pass.db"), Outbox(), Feed(AAA=10.0)
    feed2.at["AAA"] = at(1).isoformat()
    waiting(db2, "AAA")
    fade.monitor(db2, out2, feed2, now=at(3))
    p = rows(db2)[0]
    same = ("status", "reason", "est_entry", "est_last", "est_entry_at", "entry_elig", "entry_rule", "est_print_at",
            "weight", "est_last_print_at")
    assert {k: r[k] for k in same} == {k: p[k] for k in same} and r["status"] == "open" and r["est_entry"] == 10.0
    assert len(out) == 1 and out == out2                                   # one entry text, the pass's own words
    rec, rec2 = look_of(r), look_of(p)
    assert rec["rule"] == "entry-look-v2 2026-12-15" and rec["look"] == "between passes" and rec2["look"] == "pass"
    assert rec["bar_start"] == fade.iso(T10) and rec["decided_at"] == fade.iso(at(3))
    assert rec["print_at"] == at(1).isoformat()
    assert (rec["print_after_start_s"], rec["decided_after_start_s"], rec["decided_after_print_s"]) == (1.0, 3.0, 2.0)
    assert (rec["looks"], rec["looks_without_print"], rec["first_look_after_start_s"]) == (1, 0, 3.0)
    assert rec["waited"] == fade.PRINT_WAS_THERE and rec["since_prev_look_s"] is None
    assert (rec["every_s"], rec["pass_every_s"]) == (2.0, 10.0)
    assert {k: v for k, v in rec.items() if k != "look"} == {k: v for k, v in rec2.items() if k != "look"}


def test_waiting_for_a_print_is_told_apart_from_a_print_that_was_already_there(db):
    out, feed = Outbox(), Feed(AAA=None)
    waiting(db, "AAA")
    for s in (1, 3):                                                       # the feed has no print of the minute yet
        assert fade.look_entries(db, out, feed, now=at(s)) == 1
    r = rows(db)[0]
    assert r["status"] == "pending" and r["entry_look"] is None and "no print in the bar yet" in r["entry_wait"]
    feed.px["AAA"], feed.at["AAA"] = 10.4, at(4.5).isoformat()             # the print arrives; the next look uses it
    fade.look_entries(db, out, feed, now=at(5))
    r = rows(db)[0]
    rec = look_of(r)
    assert (r["status"], r["est_entry"]) == ("open", 10.4) and len(out) == 1
    assert rec["waited"] == fade.WAITED_FOR_PRINT and (rec["looks"], rec["looks_without_print"]) == (3, 2)
    assert rec["first_look_after_start_s"] == 1.0 and rec["print_after_start_s"] == 4.5
    assert rec["decided_after_print_s"] == 0.5 and rec["since_prev_look_s"] is not None
    assert rec["longest_gap_s"] is not None and feed.calls == ["AAA"] * 3


def test_no_request_before_the_registered_minute_and_none_after_it(db):
    out, feed = Outbox(), Feed(AAA=10.0)
    waiting(db, "AAA")
    assert fade.look_entries(db, out, feed, now=at(-11)) == 0              # more than one pass ahead: nothing to do
    assert fade.look_entries(db, out, feed, now=at(-5)) == 1               # its minute starts within a pass: keep looking
    assert fade.look_entries(db, out, feed, now=at(-0.1)) == 1
    assert feed.calls == [] and rows(db)[0]["status"] == "pending"         # ...but no read before the minute begins
    assert fade.look_entries(db, out, feed, now=at(60)) == 0               # the registered minute has ended: the
    assert fade.look_entries(db, out, feed, now=at(200)) == 0              # pass records it (record-only), not a look
    assert feed.calls == [] and rows(db)[0]["status"] == "pending" and out == []
    fade.monitor(db, out, feed, now=at(61))                                # the pass: eligibility exactly as before
    r = rows(db)[0]
    assert r["status"] == "skipped" and r["reason"] == fade.SUBSTITUTE_REASON and out == []
    assert look_of(r)["look"] == "pass" and look_of(r)["decided_after_start_s"] == 61.0


class Gate:
    """A news or beta reader as the pass hands it over: every call counted, the answers given in order."""

    def __init__(self, *answers):
        self.answers, self.calls = list(answers), []

    def __call__(self, symbol, at):
        self.calls.append((symbol, at))
        return self.answers.pop(0) if len(self.answers) > 1 else self.answers[0]


NO_NEWS_FLAGS = {"news_own": False, "news_earn": False, "headline": None, "news_kind": None}


def borrow_on_record(db):
    with db.tx() as c:
        c.execute("UPDATE fade_trades SET ib_snap='2026-11-02', ib_avail=1000000, alp_etb=1")


def never(*a, **k):
    raise AssertionError("an entry look must not make this read")


def test_the_first_check_of_the_minute_does_not_wait_for_the_pass(db):
    """entry-look-v2 (2026-12-15). In production the pass reads news and beta only once the minute has begun, so
    under v1 the first check of every real row waited for the next pass (0.7 to 8.4 s into the minute)."""
    out, feed, news, beta = Outbox(), Feed(AAA=10.0), Gate(NO_NEWS_FLAGS), Gate(1.2)
    feed.at["AAA"] = at(0.4).isoformat()
    waiting(db, "AAA")
    borrow_on_record(db)                                                   # stamped by the pass that took the alert
    assert fade.look_entries(db, out, feed, now=at(1.5), borrow=never, news=news, beta=beta) == 1
    r = rows(db)[0]
    assert (r["status"], r["est_entry"], r["news_own"], r["beta"]) == ("open", 10.0, 0, 1.2) and len(out) == 1
    assert len(news.calls) == 1 and len(beta.calls) == 1 and feed.calls == ["AAA"]
    rec = look_of(r)
    assert (rec["look"], rec["first_look_after_start_s"], rec["decided_after_start_s"]) == ("between passes", 1.5, 1.5)
    assert rec["decided_after_print_s"] == 1.1 and rec["rule"] == "entry-look-v2 2026-12-15"


def test_a_look_reads_the_gates_once_and_an_unknown_answer_is_the_passs_to_read_again(db):
    out, feed, news, beta = Outbox(), Feed(AAA=10.0), Gate(None), Gate(None, None, 1.2)
    waiting(db, "AAA")
    borrow_on_record(db)
    how = {"borrow": never, "news": news, "beta": beta}
    for s in (1, 3, 5, 7):                                                 # four looks: ONE read of each gate
        assert fade.look_entries(db, out, feed, now=at(s), **how) == 1
    assert len(news.calls) == 1 and len(beta.calls) == 1
    r = rows(db)[0]
    assert r["status"] == "pending" and r["beta"] is None and out == []     # unknown beta: no short (as in a pass)
    fade.monitor(db, out, feed, now=at(9), news=news, beta=beta)           # the pass reads again: still unknown
    assert len(beta.calls) == 2 and rows(db)[0]["status"] == "pending"
    assert fade.look_entries(db, out, feed, now=at(11), **how) == 1 and len(beta.calls) == 2
    fade.monitor(db, out, feed, now=at(19), news=news, beta=beta)          # the pass reads it: known, entered
    r = rows(db)[0]
    assert len(beta.calls) == 3 and (r["status"], r["beta"]) == ("open", 1.2) and len(out) == 1
    assert fade._GATE_READS == {}                                          # dropped with the row's decision


def test_a_gate_that_refuses_refuses_from_a_look_exactly_as_from_a_pass(db):
    out, feed = Outbox(), Feed(AAA=10.0, BBB=10.0)
    waiting(db, "AAA", "BBB")
    borrow_on_record(db)
    news = Gate({"news_own": True, "news_earn": False, "headline": "company news", "news_kind": "pr"}, NO_NEWS_FLAGS)
    beta = Gate(fade.HIGH_BETA_SKIP + 0.5)
    assert fade.look_entries(db, out, feed, now=at(2), borrow=never, news=news, beta=beta) == 2
    a, b = rows(db)
    assert (a["status"], a["reason"]) == ("filtered", fade.NEWS_REASON)
    assert (b["status"], b["reason"]) == ("filtered", fade.BETA_REASON) and out == [] and feed.calls == []


def test_a_row_without_borrow_facts_is_left_to_the_pass(db):
    out, feed, news, beta = Outbox(), Feed(AAA=10.0), Gate(NO_NEWS_FLAGS), Gate(1.2)
    waiting(db, "AAA")
    for s in (1, 3):                                                       # a look never refuses it as "borrow unknown"
        assert fade.look_entries(db, out, feed, now=at(s), borrow=never, news=news, beta=beta) == 1
    assert feed.calls == [] and news.calls == [] and beta.calls == [] and rows(db)[0]["status"] == "pending"


def test_more_frequent_checks_never_enter_a_short_twice(db):
    out, feed = Outbox(), Feed(AAA=10.0, BBB=20.0)
    waiting(db, "AAA", "BBB")
    assert fade.look_entries(db, out, feed, now=at(2)) == 2
    first = [(r["status"], r["est_entry"], r["est_entry_at"]) for r in rows(db)]
    assert [f[0] for f in first] == ["open", "open"] and len(out) == 2
    feed.px.update(AAA=10.9, BBB=21.5)                                     # later prints, under each stop
    for s in (2.5, 4, 6):                                                  # more looks, then a pass, then looks again
        assert fade.look_entries(db, out, feed, now=at(s)) == 0
    fade.monitor(db, out, feed, now=at(10))
    assert fade.look_entries(db, out, feed, now=at(12)) == 0
    assert [(r["status"], r["est_entry"], r["est_entry_at"]) for r in rows(db)] == first and len(out) == 2
    # the same alert delivered again changes nothing either, and the reverse order (the pass enters, then a look)
    fade.on_alert(db, fade.LiveAlert("AAA", "volume_spike", ALERT_AT, "-1", 1, None), now=at(13))
    assert len(rows(db)) == 2
    waiting_alert = fade.LiveAlert("CCC", "volume_spike", ALERT_AT + timedelta(minutes=2), "-1", 3, None)
    fade.on_alert(db, waiting_alert, now=at(116))
    feed.px["CCC"] = 5.0
    fade.monitor(db, out, feed, now=at(121))                               # its minute began at +120 s
    assert rows(db)[2]["status"] == "open" and len(out) == 3
    assert fade.look_entries(db, out, feed, now=at(123)) == 0 and len(out) == 3
    # a row that changed under a stale copy is not entered by the copy: the update names the status it expects
    stale = dict(rows(db)[2], status="pending")
    fade._enter(db, out, feed, stale, at(124), look=fade.LOOK_BETWEEN)
    assert rows(db)[2]["est_entry_at"] == fade.iso(at(121)) and len(out) == 3


def test_the_entry_looks_keep_their_own_pace_and_never_borrow_from_it(db, monkeypatch):
    t = [1000.0]
    monkeypatch.setattr(fade, "monotonic", lambda: t[0])
    out, feed, pace = Outbox(), Feed(AAA=None, BBB=None), fade.EntryPace()
    waiting(db, "AAA")
    assert fade.look_entries(db, out, feed, now=at(1), pace=pace) == 1 and feed.calls == ["AAA"]
    t[0] += 1.0                                                            # a stop-look round 1 s later: not due
    assert fade.look_entries(db, out, feed, now=at(2), pace=pace) == 1 and feed.calls == ["AAA"]
    t[0] += 0.8                                                            # 1.8 s: due (2 s less the timer slack)
    assert fade.look_entries(db, out, feed, now=at(2.8), pace=pace) == 1 and feed.calls == ["AAA"] * 2
    fade.on_alert(db, fade.LiveAlert("BBB", "volume_spike", ALERT_AT, "-1", 2, None), now=at(3))
    t[0] += 2.0                                                            # two waiting: every 4 s, so not yet
    assert fade.look_entries(db, out, feed, now=at(5), pace=pace) == 2 and len(feed.calls) == 2
    t[0] += 2.0
    assert fade.look_entries(db, out, feed, now=at(7), pace=pace) == 2 and feed.calls[2:] == ["AAA", "BBB"]
    assert fade.look_entries(db, out, feed, now=at(-3), pace=fade.EntryPace()) == 2 and len(feed.calls) == 4
    assert pace.last == t[0]                                               # a round without a read moves no pace


def test_one_failing_row_never_stops_the_others_and_a_feed_error_is_no_entry(db):
    out, feed = Outbox(), Feed(AAA=RuntimeError("the feed did not answer"), BBB=20.0)
    waiting(db, "AAA", "BBB")
    assert fade.look_entries(db, out, feed, now=at(2)) == 2
    assert [r["status"] for r in rows(db)] == ["pending", "open"] and len(out) == 1
    feed.px["AAA"] = 10.0                                                  # it answers again: the next look enters
    assert fade.look_entries(db, out, feed, now=at(4)) == 1
    assert [r["status"] for r in rows(db)] == ["open", "open"] and len(out) == 2


def test_no_print_within_five_minutes_is_still_no_trade_and_the_wait_is_on_the_record(db):
    out, feed = Outbox(), Feed(AAA=None)
    waiting(db, "AAA")
    for s in (1, 3, 5):
        fade.look_entries(db, out, feed, now=at(s))
    fade.monitor(db, out, feed, now=at(10))
    fade.monitor(db, out, feed, now=ALERT_AT + fade.MAX_ENTRY_DELAY + timedelta(seconds=1))
    r = rows(db)[0]
    rec = look_of(r)
    assert (r["status"], r["reason"]) == ("skipped", fade.NO_PRINT_REASON) and out == []
    assert rec["print_at"] is None and rec["print_after_start_s"] is None and rec["waited"] == fade.WAITED_FOR_PRINT
    assert (rec["looks"], rec["looks_without_print"], rec["look"]) == (5, 5, "pass")


def test_the_alert_counter_moves_with_a_new_row_only(db):
    ap.arm(db, T10)
    n = fade.rows_taken()
    fade.on_alert(db, fade.LiveAlert("AAA", "volume_spike", ALERT_AT, "-1", 1, None), now=at(-4))
    assert fade.rows_taken() == n + 1
    fade.on_alert(db, fade.LiveAlert("AAA", "volume_spike", ALERT_AT, "-1", 1, None), now=at(-3))    # the same alert
    assert fade.rows_taken() == n + 1


# ---- the listener's side ----
def test_no_entry_look_while_the_feed_is_marked_unavailable_and_its_requests_are_not_a_passs(db, monkeypatch):
    out, feed, health, pace = Outbox(), Feed(AAA=10.0), feed_health.Health(), fade.EntryPace()
    waiting(db, "AAA")
    monkeypatch.setattr(fade, "utcnow", lambda: at(2))
    health.state = feed_health.UNAVAILABLE
    for _ in range(3):
        assert fl.entry_look_once(db, out, feed, health, pace) == 0
    assert feed.calls == [] and rows(db)[0]["status"] == "pending" and pace.last is None
    health.state = feed_health.OK
    quiet = []
    real = feed.__call__

    def noted(symbol, since=None):
        quiet.append(getattr(health._quiet, "on", False))
        health.note(True)                                                  # what the watched client does on an answer
        return real(symbol, since)
    assert fl.entry_look_once(db, out, noted, health, pace) == 1
    assert quiet == [True] and health._ok == 0                             # not counted towards the pass's verdict
    assert rows(db)[0]["status"] == "open" and getattr(health._quiet, "on", False) is False


class Clock:
    def __init__(self):
        self.t, self.sleeps = 100.0, []

    def __call__(self):
        return self.t

    async def sleep(self, s):
        self.sleeps.append(round(s, 3))
        self.t += s


def between(result, look_takes=0.1, changed=None):
    clock, seen = Clock(), []

    async def look():
        seen.append(round(clock.t - 100.0, 2))
        clock.t += look_takes
        return result(len(seen)) if callable(result) else result
    n = asyncio.run(fl.looks_between_passes(look, tick=10, clock=clock, sleep=clock.sleep,
                                            changed=(lambda: changed(clock.t - 100.0)) if changed else None))
    return n, seen, round(clock.t - 100.0, 2)


def test_the_stop_looks_keep_their_pace_whatever_is_waiting_to_enter():
    alone = between(1)[1]
    assert between((1, 0))[1] == alone == between((1, 1))[1] == between((1, 5))[1] == [2.0, 4.1, 6.2, 8.3]
    assert between((3, 1))[1] == between(3)[1] == [2.0, 5.1, 8.2]          # 3 open: every 3 s, with or without entries
    assert between((6, 2))[1] == between(6)[1]


def test_with_nothing_open_the_rounds_follow_the_shorts_waiting_to_enter():
    assert between((0, 1))[1] == [2.0, 4.1, 6.2, 8.3]                      # one waiting: every 2 s
    assert between((0, 2))[1] == [2.0, 6.1]                                # two waiting: every 4 s
    n, seen, total = between((0, 0))                                       # nothing at all: one read, then the pass
    assert n == 1 and seen == [2.0] and 10.0 <= total <= 10.2
    assert between(0)[1] == [2.0]                                          # (a plain count is still understood)


def test_an_alert_that_arrives_in_an_idle_tick_starts_the_rounds_without_waiting_for_the_pass():
    # nothing open or waiting at the first round; an alert row is written 5 s into the tick
    n, seen, total = between(lambda i: (0, 0) if i == 1 else (0, 1), changed=lambda t: 1 if t >= 5.0 else 0)
    assert seen == [2.0, 6.1, 8.2] and total <= 10.2                       # the first check after it, then every 2 s
    n, seen, total = between((0, 0), changed=lambda t: 0)                  # no alert: no further database read
    assert seen == [2.0]
    n, seen, total = between((0, 0), changed=lambda t: 1 if t >= 5.0 else 0)   # an alert that is not a waiting short
    assert seen == [2.0, 6.1]                                              # one read for it, then idle again


def test_a_round_that_fails_is_retried_and_never_runs_past_the_pass():
    clock, seen = Clock(), []

    async def look():
        seen.append(round(clock.t - 100.0, 2))
        if len(seen) == 1:
            raise RuntimeError("the round failed")
        return (0, 1)
    n = asyncio.run(fl.looks_between_passes(look, tick=10, clock=clock, sleep=clock.sleep))
    assert seen == [2.0, 4.0, 6.0, 8.0] and n == 3 and clock.t - 100.0 <= 10.1


def test_the_listener_looks_at_the_open_shorts_first_and_an_entry_look_can_never_cost_a_stop_look():
    src = Path(fl.__file__).read_text()
    assert "await looks_between_passes(lambda: short_thread.run(stop_look), changed=fade.rows_taken)" in src
    body = src[src.index("    def stop_look() -> tuple[int, int]:"):src.index("    def short_pass() -> None:")]
    assert body.index("held = stop_look_once(db, send, quote, health)") < body.index("entry_look_once(")
    assert "except Exception" in body and "entering = 0" in body and "return held, entering" in body
    assert "borrow=book.lookup, context=context" in body and "news=news_check, beta=beta_check, up_since=rec.up_since" in body


# ---- the nightly line (owner 2026-12-15: "Confirm their actual production behavior when genuine entries and exits
# occur, without inducing trades.") ----
def test_the_nightly_line_reads_the_timing_real_entries_and_exits_carry_and_is_silent_without_any(db, monkeypatch):
    from sgt.ops import digest
    day = T10.astimezone(ET).date()
    assert digest.look_lines(db, day) == []                                # no record: no line
    out, feed = Outbox(), Feed(AAA=None, BBB=10.0, CCC=None)
    waiting(db, "AAA", "BBB", "CCC")
    fade.look_entries(db, out, feed, now=at(1.5))                          # BBB: its print was there
    feed.px["AAA"], feed.at["AAA"], feed.at["BBB"] = 10.0, at(4.0).isoformat(), at(0.5).isoformat()
    fade.look_entries(db, out, feed, now=at(5.0))                          # AAA: waited, then 1.0 s after its print
    fade.monitor(db, out, feed, now=ALERT_AT + fade.MAX_ENTRY_DELAY + timedelta(seconds=1))   # CCC: never printed
    feed.px["BBB"] = 12.5
    fade.look_stops(db, out, feed, now=at(400))                            # BBB: over its stop
    line, = digest.look_lines(db, day)
    assert "2 entries, first check 1.5 s into the minute, decided 1.0 s after the print used (1 waited for a print)" in line
    assert "1 alert checked to the limit with no print (no trade)" in line and "1 exit" in line
    assert "2 s target, one-exchange feed" in line and "$" not in line and "%" not in line
    assert digest.look_lines(db, day + timedelta(days=1)) == []            # another day's report: nothing


# ---- failures of the two gate reads (owner 2026-12-15: "Verify those reads happen once as intended, failures preserve
# existing eligibility behavior") ----
def test_a_gate_read_that_raises_in_a_look_enters_nothing_and_the_pass_decides_as_it_always_did(db):
    class Down(Gate):
        def __call__(self, symbol, at):
            self.calls.append((symbol, at))
            raise RuntimeError("the news request failed")
    out, feed, news, beta = Outbox(), Feed(AAA=10.0), Down(None), Gate(1.2)
    waiting(db, "AAA")
    borrow_on_record(db)
    for s in (1, 3, 5):                                                    # three looks: ONE attempt, no entry, no text
        assert fade.look_entries(db, out, feed, now=at(s), borrow=never, news=news, beta=beta) == 1
    assert len(news.calls) == 1 and beta.calls == [] and feed.calls == []
    assert rows(db)[0]["status"] == "pending" and out == []
    fade.monitor(db, out, feed, now=at(9), news=Gate(NO_NEWS_FLAGS), beta=beta)     # the pass, with the reader back
    r = rows(db)[0]
    assert (r["status"], r["news_own"], r["beta"]) == ("open", 0, 1.2) and len(out) == 1 and look_of(r)["look"] == "pass"


def test_unknown_news_is_treated_by_a_look_exactly_as_by_a_pass(db, tmp_path):
    """The existing rule: news that cannot be read (None) never blocks a short. A look must neither tighten nor loosen it."""
    def book(d, by_look):
        fade._ENTRY_LOOKS.clear()
        fade._GATE_READS.clear()
        out, feed, news, beta = Outbox(), Feed(AAA=10.0), Gate(None), Gate(1.2)
        waiting(d, "AAA")
        borrow_on_record(d)
        if by_look:
            fade.look_entries(d, out, feed, now=at(2), borrow=never, news=news, beta=beta)
        else:
            fade.monitor(d, out, feed, now=at(2), news=news, beta=beta)
        r = rows(d)[0]
        return (r["status"], r["reason"], r["est_entry"], r["news_own"], r["beta"], r["entry_elig"]), out, len(news.calls), len(beta.calls)
    looked, passed = book(db, True), book(OpsStore(tmp_path / "pass.db"), False)
    assert looked == passed and looked[0][0] == "open" and looked[0][3] is None and looked[2:] == (1, 1)
