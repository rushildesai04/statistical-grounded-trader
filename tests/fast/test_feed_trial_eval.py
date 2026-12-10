"""The trial evaluator (``sgt.fast.feed_trial_eval``) on synthetic captures.

Owner 2026-12-10: "Test it with synthetic captures ... Handle missing observations, insufficient samples, partial
sessions, and revisions explicitly. Do not alter thresholds after seeing results." Each test builds the capture
records a session would hold and checks one measure's counts and status. No trade result appears anywhere."""
from __future__ import annotations

import json
from datetime import date, datetime, timedelta, timezone

import pytest
from email.utils import format_datetime

from sgt.fast import feed_trial, feed_trial_eval as ev

D = date(2026, 12, 14)
OPEN = datetime(2026, 12, 14, 14, 30, tzinfo=timezone.utc)
CLOSE = datetime(2026, 12, 14, 21, 0, tzinfo=timezone.utc)
BOUNDS = lambda d: (OPEN, CLOSE) if d.weekday() < 5 else None      # noqa: E731


def at(minute, second=0.0):
    return OPEN + timedelta(minutes=minute, seconds=second)


def iso(t):
    return t.isoformat()


def read(feed, kind, got, items, http=200, sent=None):
    return {"feed": feed, "kind": kind, "sent": iso(sent or got - timedelta(seconds=0.2)), "received": iso(got),
            "http": http, "ok": http == 200 and isinstance(items, dict), "items": items}


def bar(minute, o=10.0, h=10.2, lo=9.9, c=10.1, v=1000):
    return {"t": iso(at(minute)), "o": o, "h": h, "l": lo, "c": c, "v": v}


def watch(symbol="ABCD", fid=1):
    return {"symbol": symbol, "rank": 2, "roles": [{"role": "long watch", "id": fid, "posted": iso(at(0))}]}


def looks(symbol, pairs, n0=1):
    """Passes that look at ``symbol``'s candles: (received time, [minutes held])."""
    return [{"pass": n0 + i, "at": iso(got), "stocks": [watch(symbol)], "left_out": 0,
             "reads": [read(ev.FULL_ID, "bars", got, {symbol: [bar(m) for m in mins]})]} for i, (got, mins) in enumerate(pairs)]


def session(passes, day=D, start=None, ended="the close", headers=1, entitled=True):
    h = {"v": feed_trial.VERSION, "day": day.isoformat(), "start": iso(start or OPEN - timedelta(minutes=5)),
         "access": {"entitled": entitled}}
    return ev.Session(day, [h] * headers, passes, {"state": "captured", "ended": ended})


class Tape:
    """An official record: finished candles and prints, by symbol. ``None`` for a symbol = it could not be read."""
    def __init__(self, bars=None, trades=None):
        self._bars, self._trades = bars or {}, trades or {}

    def bars(self, symbol, day):
        return self._bars.get(symbol, [])

    def trades(self, symbol, start, end):
        got = self._trades.get(symbol, [])
        return None if got is None else [t for t in got if start <= ev._t(t["t"]) < end]


def tr(minute, second, px, size=100, conds=()):
    return {"t": iso(at(minute, second)), "p": px, "s": size, "c": list(conds)}


def measure(rep, name):
    return next(r for r in rep["measures"] if r["measure"] == name)


def run(ss, **kw):
    return ev.evaluate(ss, bounds=BOUNDS, rehearsal=True, **kw)


# ---- the fixed criteria, and the time stamps ----------------------------------------------------------------------------

def test_the_criteria_are_the_proposals_numbers_and_the_evaluator_has_no_parameter_that_moves_one():
    assert (ev.SESSIONS_MIN, ev.SESSIONS_MAX, ev.ALERTS_MIN) == (10, 20, 40)
    assert (ev.M2_WITHIN_S, ev.M2_SHARE, ev.M2_TIGHT_S, ev.M2_TIGHT_SHARE) == (15.0, 0.995, 5.0, 0.95)
    assert ev.M3_MISSING_SHARE == 0.005 and ev.M5_AGREE_SHARE == 0.95
    assert (ev.M6_LONG_S, ev.M6_SHORT_S, ev.M6_SHARE, ev.M6_NONE_LATER_S) == (17.0, 12.0, 0.95, 60.0)
    assert (ev.M7_QUOTE_OLD_S, ev.M7_TAPE_RECENT_S, ev.M7_NO_TRADE_S, ev.M7_SHARE) == (2.0, 10.0, 90.0, 0.99)
    assert (ev.M9_FAILED_RUN, ev.M10_PEAK_SHARE, ev.M10_PASS_SLOWER, ev.PASS_S) == (2, 0.25, 0.10, 15.0)
    import inspect
    names = set(inspect.signature(ev.evaluate).parameters)
    assert names == {"ss", "bounds", "official", "live", "decide", "sizes", "plan_limit", "cadence", "lock_waits",
                     "forced_test", "rehearsal"}                # inputs and readers; no threshold among them
    assert {ev.FULL_ID, ev.FREE_ID} == set(feed_trial.FEEDS.values())


def test_vendor_time_stamps_with_nanoseconds_are_read_and_a_stamp_without_a_zone_is_not_a_time():
    assert ev._t("2026-12-14T14:39:00.751123456Z") == datetime(2026, 12, 14, 14, 39, 0, 751123, tzinfo=timezone.utc)
    assert ev._t("2026-12-14T09:39:00-05:00") == datetime(2026, 12, 14, 14, 39, tzinfo=timezone.utc)
    assert ev._t("2026-12-14T14:39:00") is None and ev._t("soon") is None and ev._t(None) is None and ev._t(5) is None
    assert ev.bound95(40) == pytest.approx(0.075) and ev.bound95(10) == pytest.approx(0.3) and ev.bound95(0) is None


# ---- sessions: full, partial, incomplete trial --------------------------------------------------------------------------

def test_a_capture_file_is_read_with_its_restarts_and_a_torn_line_is_counted_not_hidden(tmp_path):
    p = tmp_path / f"{D}.capture.jsonl"
    lines = [json.dumps({"v": "x", "day": str(D), "start": iso(OPEN), "access": {"entitled": True}}),
             json.dumps(looks("ABCD", [(at(1, 5), [0])])[0]), '{"pass": 2, "at": "2026-12-14T14:3',      # torn
             json.dumps({"v": "x", "day": str(D), "start": iso(at(30)), "access": {"entitled": True}})]
    p.write_text("\n".join(lines) + "\n")
    (tmp_path / f"{D}.status.json").write_text(json.dumps({"state": "captured", "ended": "the close"}))
    (s,) = ev.sessions(tmp_path)
    assert (len(s.headers), len(s.passes), s.torn, s.status["ended"]) == (2, 1, 1, "the close")
    assert ev.judge(s, BOUNDS).problem == "restarted inside the session (2 starts)"


def test_partial_sessions_are_named_with_their_reason_and_do_not_count():
    ok = session([])
    cases = {"started after the open (14:45:00 UTC)": session([], start=at(15)),
             "did not run to the close (switched off)": session([], ended="switched off"),
             "restarted inside the session (2 starts)": session([], headers=2),
             "no session on this date by the exchange calendar": session([], day=date(2026, 12, 13)),
             "no capture file, or no header in it": ev.Session(D)}
    for why, s in cases.items():
        assert ev.judge(s, BOUNDS).problem == why
    ne = ev.Session(D, [], [], {"state": "not entitled"})
    assert ev.judge(ne, BOUNDS).problem == "not entitled: nothing captured" and ev.judge(ok, BOUNDS).problem is None


def test_before_ten_full_sessions_only_the_health_counters_are_read():
    ss = [session(looks("ABCD", [(at(1, 5), [0]), (at(2, 5), [0, 1])]), day=D + timedelta(days=k)) for k in range(3)]
    rep = ev.evaluate(ss, bounds=lambda d: (OPEN, CLOSE))        # not a rehearsal
    assert rep["complete"] is False and rep["full_sessions"] == 3 and rep["sessions_needed"] == 10
    assert {r["measure"] for r in rep["measures"] if r["status"] == "not read"} == {
        "M1", "M2", "M3", "M4", "M5", "M6", "M7", "M8", "M11"}
    assert measure(rep, "M2")["missing"] == "the trial is not complete: 3 full session(s) of 10"
    assert measure(rep, "M9")["status"] != "not read" and measure(rep, "M10")["status"] != "not read"
    assert "NOT complete: only M9 and M10 are read" in ev.text(rep)


def test_ten_full_sessions_with_too_few_alerts_extend_one_session_at_a_time_to_twenty():
    def trial(n):
        ss = [session(looks("ABCD", [(at(1, 5), [0])]), day=D + timedelta(days=k)) for k in range(n)]
        return ev.evaluate(ss, bounds=lambda d: (OPEN, CLOSE))
    assert (trial(10)["complete"], trial(10)["sessions_needed"]) == (False, 11)       # 10 alerts: under 40
    assert trial(19)["sessions_needed"] == 20 and trial(20)["complete"] is True
    assert "rehearsal" not in ev.text(trial(20)).lower() and "REHEARSAL" in ev.text(run([session([])]))


# ---- M1 ----------------------------------------------------------------------------------------------------------------

def test_m1_one_refusal_or_one_malformed_answer_fails_and_no_record_is_not_a_pass():
    good = session(looks("ABCD", [(at(1, 5), [0])]))
    assert measure(run([good]), "M1")["status"] == "pass"
    refused = session([{"pass": 1, "at": iso(at(1)), "stocks": [watch()], "reads": [read(ev.FULL_ID, "trade", at(1), None, http=403)]}])
    assert measure(run([refused]), "M1") | {} == measure(run([refused]), "M1") and measure(run([refused]), "M1")["refused"] == 1
    assert measure(run([refused]), "M1")["status"] == "fail"
    bad = session([{"pass": 1, "at": iso(at(1)), "stocks": [watch()],
                    "reads": [read(ev.FULL_ID, "quote", at(1), {"ABCD": {"t": iso(at(1)), "bp": "x", "ap": 10.1}})]}])
    assert measure(run([bad]), "M1")["malformed"] == 1 and measure(run([bad]), "M1")["status"] == "fail"
    assert measure(run([ev.Session(D)]), "M1")["status"] == "not computable"
    assert measure(run([session([], entitled=False)]), "M1")["not_entitled"] == [str(D)]


# ---- M2 ----------------------------------------------------------------------------------------------------------------

def test_m2_times_the_first_look_that_held_a_closed_candle_as_an_interval():
    # minute 1 ends at 14:32:00. Held at +4 s: proved within. Minute 2: the look at +3 s did not hold it, the next
    # at +18 s did: the candle arrived between 3 and 18 s: the 15 s bound is not decidable. Minute 3: looks at +16 s
    # and +31 s, held only at +31 s: proved later than one pass.
    ps = looks("ABCD", [(at(1, 30), [0]), (at(2, 4), [0, 1]), (at(3, 3), [0, 1]), (at(3, 18), [0, 1, 2]),
                        (at(4, 16), [0, 1, 2]), (at(4, 31), [0, 1, 2, 3])])
    r = measure(run([session(ps)]), "M2")
    assert (r["n"], r["within"], r["interval_straddles"], r["proved_later"]) == (3, 1, 1, 1)
    # the lower bound is when the look before was SENT (0.2 s before it was received): the latest moment that
    # look can vouch the candle was not there
    assert r["status"] == "fail" and r["cases"][0]["held_after_s"] == [15.8, 31.0]
    assert r["missing"]["closed before the first look"] == 1       # minute 0 closed before anybody looked: not measured
    assert r["tight_share_reported"] == pytest.approx(1 / 3, abs=1e-4)


def test_m2_passes_only_on_proof_and_says_not_decidable_when_the_looks_are_too_far_apart():
    fast = [(at(k, 30), list(range(k))) for k in range(1, 3)] + [(at(k + 1, 4), list(range(k + 1))) for k in range(2, 400)]
    assert measure(run([session(looks("ABCD", fast))]), "M2")["status"] == "pass"
    slow = [(at(1, 30), [0])] + [(at(k, 20), list(range(k))) for k in range(2, 40)]     # each candle: a 60 s wide interval
    r = measure(run([session(looks("ABCD", slow))]), "M2")
    assert r["status"] == "not decidable" and r["proved_later"] == 0 and r["within"] == 0
    failed = session([{"pass": 1, "at": iso(at(1)), "stocks": [watch()], "reads": [read(ev.FULL_ID, "bars", at(1), None, http=500)]}])
    r = measure(run([failed]), "M2")
    assert r["status"] == "not computable" and "1 failed looks" in r["missing"]


# ---- M3 and M4 -----------------------------------------------------------------------------------------------------------

def test_m3_tells_missing_data_from_a_minute_with_no_trade_and_from_prints_that_form_no_candle():
    # watched minutes 1..4 (looks from 1:30 to 5:30). Live candles: only minute 1. Minute 2: the tape has a candle:
    # MISSING DATA. Minute 3: only an odd lot printed, no finished candle: prints that form no candle. Minute 4: nothing.
    ps = looks("ABCD", [(at(1, 30), [0]), (at(2, 5), [0, 1]), (at(3, 5), [0, 1]), (at(4, 5), [0, 1]), (at(5, 30), [0, 1])])
    tape = Tape(bars={"ABCD": [bar(0), bar(1), bar(2)]},
                trades={"ABCD": [tr(2, 10, 10.0), tr(3, 10, 10.0, size=20, conds=["@", "I"])]})
    r3 = measure(run([session(ps)], official=tape), "M3")
    assert (r3["n"], r3["missing_data"], r3["verified_no_trade"], r3["prints_that_form_no_candle"]) == (2, 1, 1, 1)
    assert r3["status"] == "fail" and r3["share_missing"] == 0.5
    assert {c["class"] for c in r3["cases"]} == {"missing data", "prints that form no candle"}
    assert next(c for c in r3["cases"] if c["class"] != "missing data")["conditions"] == ["@", "I"]


def test_m3_without_the_official_record_is_not_computable_and_an_unreadable_record_is_counted_as_missing_input():
    ps = looks("ABCD", [(at(1, 30), [0]), (at(2, 5), [0, 1]), (at(3, 30), [0, 1])])
    assert measure(run([session(ps)]), "M3")["status"] == "not computable"

    class Down(Tape):
        def bars(self, symbol, day):
            return None
    r = measure(run([session(ps)], official=Down()), "M3")
    assert r["status"] == "not computable" and "2 without an official record" in r["missing"]


def test_m4_adjudicates_a_disagreement_from_the_price_setting_prints_and_counts_revised_candles():
    prints = [tr(1, 5, 10.0), tr(1, 20, 10.3), tr(1, 40, 9.8), tr(1, 50, 11.0, size=5, conds=["I"])]   # the odd lot sets nothing
    assert ev.adjudicate(bar(1, h=10.3, lo=9.8), bar(1, h=10.3, lo=9.8), prints) == "agree"
    assert ev.adjudicate(bar(1, h=10.2, lo=9.8), bar(1, h=10.3, lo=9.8), prints) == "live wrong"
    assert ev.adjudicate(bar(1, h=10.3, lo=9.8), bar(1, h=11.0, lo=9.8), prints) == "finished record wrong"
    assert ev.adjudicate(bar(1, h=10.2, lo=9.8), bar(1, h=11.0, lo=9.8), prints) == "rule difference"
    assert ev.adjudicate(bar(1, h=10.2, lo=9.8), bar(1, h=10.3, lo=9.8), None) == "unadjudicated"
    assert ev.adjudicate(None, bar(1), [tr(1, 5, 10.2), tr(1, 6, 9.9)]) == "live wrong"       # the candle never came live
    # a candle whose values changed between two looks is a revision: counted, and its LAST version is compared
    first = {"pass": 1, "at": iso(at(2, 5)), "stocks": [watch()], "reads": [read(ev.FULL_ID, "bars", at(2, 5), {"ABCD": [bar(1, h=10.2, lo=9.8)]})]}
    again = {"pass": 2, "at": iso(at(2, 40)), "stocks": [watch()], "reads": [read(ev.FULL_ID, "bars", at(2, 40), {"ABCD": [bar(1, h=10.3, lo=9.8)]})]}
    early = {"pass": 0, "at": iso(at(1, 30)), "stocks": [watch()], "reads": [read(ev.FULL_ID, "bars", at(1, 30), {"ABCD": []})]}
    r = measure(run([session([early, first, again])], official=Tape(bars={"ABCD": [bar(1, h=10.3, lo=9.8)]}, trades={"ABCD": prints})), "M4")
    assert r["status"] == "reported" and r["revised_between_looks"] == 1 and r["verdicts"] == {"agree": 1}


# ---- M5 ----------------------------------------------------------------------------------------------------------------

class Rows:
    def __init__(self, rows):
        self.rows = rows

    def longs(self, day):
        return self.rows


def _m5(n, full_wrong=(), free_wrong=()):
    """n alerts; the official record says setup "L8" at minute 5 by its target for each."""
    stocks = [watch(f"S{k}", fid=k) for k in range(n)]
    p = {"pass": 1, "at": iso(at(9)), "stocks": stocks,
         "reads": [read(ev.FULL_ID, "bars", at(9), {f"S{k}": [bar(5, c=(1.0 if k in full_wrong else 2.0))] for k in range(n)})]}
    tape = Tape(bars={f"S{k}": [bar(5, c=2.0)] for k in range(n)})
    live = Rows({k: ({"kind": "L5v2", "fill_minute": "x", "exit": "stop"} if k in free_wrong else
                     {"kind": "L8", "fill_minute": "m5", "exit": "target"}) for k in range(n)})
    decide = lambda bars, row: ("L8", "m5", "target") if bars and bars[0]["c"] == 2.0 else None      # noqa: E731
    return measure(run([session([p])], official=tape, live=live, decide=decide), "M5")


def test_m5_needs_ninety_five_percent_agreement_and_more_than_the_free_feed_on_the_same_alerts():
    r = _m5(100, full_wrong={1, 2}, free_wrong={1, 2, 3, 4, 5})
    assert (r["n"], r["full_tape_agrees"], r["free_feed_agrees"], r["status"]) == (100, 98, 95, "pass")
    assert _m5(100, full_wrong={1, 2}, free_wrong={7})["status"] == "fail"            # 98 against 99: not more
    assert _m5(100, full_wrong=set(range(10)), free_wrong=set(range(30)))["status"] == "fail"      # 90%: under 95%
    assert len(_m5(100, full_wrong=set(range(40)))["cases"]) == ev.LIST_MAX           # every case counted, 25 listed


def test_m5_a_small_clean_sample_is_not_a_pass_and_missing_inputs_are_not_computable():
    r = _m5(20, free_wrong={1})
    assert (r["full_tape_agrees"], r["status"], r["bound_if_no_failure"]) == (20, "not demonstrated", 0.15)
    assert _m5(60, free_wrong={1})["status"] == "pass"                                # 3 / 60 = 5%: the bound is met
    assert measure(run([session([])]), "M5")["status"] == "not computable"


def test_m5_default_runs_the_long_books_own_functions_on_candles():
    from tests.fast import test_long_base as tb
    bars = [{"t": r.ts.isoformat(), "o": r.open, "h": r.high, "l": r.low, "c": r.close, "v": r.volume}
            for r in tb.DAY.itertuples()]
    row = {"id": 1, "symbol": "ABCD", "session": "2026-11-09", "posted_at": tb.POSTED.isoformat()}
    got = ev.book_decide(bars, row)
    assert got is not None and got[0] == "L8" and got[2] in ("target", "stop", "time") and ev.book_decide([], row) is None


# ---- M6 ----------------------------------------------------------------------------------------------------------------

def _open(side, tid, stop, since=0):
    return {"symbol": "ABCD", "rank": 0, "roles": [{"role": f"{side} open", "id": tid, "stop": stop, "since": iso(at(since))}]}


def _look(n, got, stock, full_px, free_px, t_full=None, t_free=None):
    return {"pass": n, "at": iso(got), "stocks": [stock], "reads": [
        read(ev.FULL_ID, "trade", got, {"ABCD": {"t": iso(t_full or got - timedelta(seconds=1)), "p": full_px}}),
        read(ev.FREE_ID, "trade", got, {"ABCD": {"t": iso(t_free or got - timedelta(seconds=1)), "p": free_px}})]}


def test_m6_times_each_feed_from_the_tapes_first_print_through_the_stop():
    s = _open("short", 7, stop=12.0)
    ps = [_look(1, at(5, 0), s, 11.0, 11.0), _look(2, at(5, 10), s, 12.1, 11.0), _look(3, at(5, 40), s, 12.3, 12.2)]
    tape = Tape(trades={"ABCD": [tr(5, 2, 11.5), tr(5, 4, 12.05), tr(5, 30, 12.3)]})          # first through at 5:04
    r = measure(run([session(ps)], official=tape), "M6")
    assert r["full_tape_delays_s"] == {"short": [6.0], "long": []} and r["free_feed_delays_s"]["short"] == [36.0]
    assert (r["n"], r["within"], r["status"], r["bound_if_no_failure"]) == (1, 1, "not demonstrated", 1.0)


def test_m6_a_stop_the_tape_crossed_and_the_feed_never_showed_is_a_failure_and_is_listed():
    s = _open("long", 9, stop=9.5)
    ps = [_look(1, at(5, 0), s, 10.0, 10.0), _look(2, at(5, 15), s, 10.0, 10.0)]
    r = measure(run([session(ps)], official=Tape(trades={"ABCD": [tr(5, 3, 9.4)]})), "M6")
    assert (r["n"], r["within"], r["status"]) == (1, 0, "fail") and r["cases"][0]["seen"] == "not while watched"
    assert r["missing"]["not seen while watched (full tape)"] == 1 and r["free_feed_never_seen"] == 1
    assert measure(run([session(ps)], official=Tape(trades={"ABCD": [tr(5, 3, 9.9)]})), "M6")["status"] == "not computable"
    assert measure(run([session(ps)]), "M6")["status"] == "not computable"


# ---- M7, M8, M11 -------------------------------------------------------------------------------------------------------

def _entry(n, got, trade_age, quote_age, bid=2.00, ask=2.02, bid_size=500, fid=3, minute=10):
    stock = {"symbol": "ABCD", "rank": 1, "roles": [{"role": "short entry", "id": fid, "posted": iso(at(minute - 1, 40)),
                                                     "entry_minute": iso(at(minute))}]}
    return {"pass": n, "at": iso(got), "stocks": [stock], "reads": [
        read(ev.FULL_ID, "trade", got, {"ABCD": {"t": iso(got - timedelta(seconds=trade_age)), "p": 2.01}}),
        read(ev.FULL_ID, "quote", got, {"ABCD": {"t": iso(got - timedelta(seconds=quote_age)), "bp": bid, "ap": ask, "bs": bid_size}})]}


def test_m7_labels_each_entry_look_fresh_or_stale_by_the_stated_rule_and_m8_is_never_a_feed_verdict():
    ps = [_entry(1, at(10, 5), trade_age=1, quote_age=1),            # fresh
          _entry(2, at(10, 20), trade_age=3, quote_age=6),           # the tape printed 3 s ago, the quote is 6 s old: stale
          _entry(3, at(10, 35), trade_age=120, quote_age=1),         # no trade for 90 s, halt status unknown: stale
          _entry(4, at(10, 50), trade_age=1, quote_age=1, bid=None),                  # one-sided
          _entry(5, at(11, 5), trade_age=1, quote_age=1)]            # after the registered minute: not an entry look
    rep = run([session(ps)], sizes={"short": {"paper_usd": 600.0, "full_usd": 2400.0}})
    r7, r8 = measure(rep, "M7"), measure(rep, "M8")
    assert (r7["n"], r7["stale"], r7["one_sided"], r7["status"]) == (4, 2, 1, "reported")
    assert r7["missing"]["no trade for 90 s, halt status not captured"] == 1
    assert r8["status"] == "reported" and r8["n"] == 3 and r8["displayed_size_covers"] == {"paper": 3, "full": 0}
    assert measure(run([session(ps)]), "M8")["status"] == "not computable"


def test_m11_counts_the_short_entry_step_by_what_was_received_inside_the_registered_minute():
    def one(fid, got_s, trade_s):
        p = _entry(fid, at(10, got_s), trade_age=0, quote_age=1, fid=fid)
        p["reads"][0]["items"]["ABCD"]["t"] = iso(at(10, trade_s) if trade_s is not None else at(9, 30))
        return p
    ps = [one(1, 20, 12),        # a print stamped inside the minute, received inside it: decidable
          one(2, 20, None),      # nothing in the minute on the feed; the tape printed at :05 -> a fault, listed
          one(3, 20, None)]      # the tape's only print came at :55, in the last pass of the minute: not a fault
    tapes = {1: [], 2: [tr(10, 5, 2.0)], 3: [tr(10, 55, 2.0)]}

    class ById(Tape):
        fid = None

        def trades(self, symbol, start, end):
            return [t for t in tapes[self.fid] if start <= ev._t(t["t"]) < end]
    out = {}
    for fid, p in zip((1, 2, 3), ps):
        t = ById()
        t.fid = fid
        out[fid] = measure(run([session([p])], official=t), "M11")
    assert out[1]["decidable_in_the_registered_minute"] == 1
    assert out[2]["feed_or_transport_faults"] == 1 and "more than one pass" in out[2]["cases"][0]["class"]
    assert out[3]["print_in_the_last_pass_of_the_minute"] == 1 and out[3]["feed_or_transport_faults"] == 0
    assert all(r["status"] == "reported" and r["bound_if_no_failure"] == 1.0 for r in out.values())
    assert measure(run([session([ps[1]])]), "M11")["missing"]["alerts without an official record"] == 1


# ---- M9, M10 -------------------------------------------------------------------------------------------------------------

def test_m9_counts_requests_by_outcome_the_longest_failed_run_and_the_forced_test_apart():
    def p(n, http):
        return {"pass": n, "at": iso(at(n)), "stocks": [watch()], "left_out": n % 2,
                "reads": [read(ev.FULL_ID, "trade", at(n), {"ABCD": {"t": iso(at(n)), "p": 1.0}} if http == 200 else None, http=http),
                          read(ev.FREE_ID, "trade", at(n), {"ABCD": {"t": iso(at(n)), "p": 1.0}})]}
    ss = [session([p(1, 200), p(2, 0), p(3, 429), p(4, 200), p(5, 503)])]
    r = measure(run(ss), "M9")
    assert r["requests"][ev.FULL_ID] == {"ok": 2, "timeout or no answer": 1, "rate limited (429)": 1, "server error (5xx)": 1}
    assert r["requests"][ev.FREE_ID] == {"ok": 5} and r["longest_run_of_failed_passes"] == 2
    assert r["status"] == "not demonstrated" and r["forced_invalid_feed_test"] == "not run on the runner"
    assert measure(run(ss, forced_test=True), "M9")["status"] == "pass"
    assert measure(run(ss, forced_test=False), "M9")["status"] == "fail"
    assert measure(run([session([p(1, 0), p(2, 0), p(3, 0)])], forced_test=True), "M9")["status"] == "fail"       # a run of 3


def test_m10_needs_every_input_and_names_the_ones_not_supplied():
    ps = [{"pass": k, "at": iso(at(1, k)), "stocks": [watch()],
           "reads": [read(ev.FULL_ID, "trade", at(1, k), {"ABCD": {"t": iso(at(1)), "p": 1.0}}) for _ in range(4)]}
          for k in range(1, 7)]                              # six passes of four requests, all sent inside one minute
    r = measure(run([session(ps)]), "M10")
    assert r["peak_requests_a_minute"] == 24 and r["status"] == "not computable" and len(r["missing"]) == 3
    full = dict(plan_limit=10000, cadence={"before": [1.0] * 20, "trial": [1.05] * 20}, lock_waits=0)
    assert measure(run([session(ps)], **full), "M10")["status"] == "pass"
    assert measure(run([session(ps)], **{**full, "plan_limit": 90}), "M10")["status"] == "fail"        # 24 of 90: over 25%
    assert measure(run([session(ps)], **{**full, "cadence": {"before": [1.0] * 20, "trial": [1.2] * 20}}), "M10")["status"] == "fail"
    assert measure(run([session(ps)], **{**full, "lock_waits": 2}), "M10")["status"] == "fail"


def test_the_report_names_structural_failures_and_never_a_trade_result():
    ps = looks("ABCD", [(at(1, 30), [0]), (at(4, 16), [0]), (at(4, 31), [0, 1, 2, 3])])
    rep = run([session(ps)])
    out = ev.text(rep)
    assert rep["structural_failed"] == ["M2"] and "Structural criteria failed: M2" in out
    assert "no measure here says a book makes money" in out and "net" not in out.lower().replace("not", "")


# ---- the command's readers ------------------------------------------------------------------------------------------------

def test_the_official_reader_is_paced_bounded_and_a_failed_read_is_missing_never_no_trade():
    import sys
    from pathlib import Path
    sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
    import feed_trial_eval as cli

    class Resp:
        def __init__(self, code, body):
            self.status_code, self._b = code, body

        def json(self):
            return self._b

    class Client:
        def __init__(self, answers):
            self.answers, self.asked = list(answers), []

        def get(self, path, params=None):
            self.asked.append(dict(params))
            return self.answers.pop(0)
    clock = {"t": 0.0}
    slept = []

    def sleep(s):
        slept.append(round(s, 2))
        clock["t"] += s
    two = Client([Resp(200, {"trades": {"ABCD": [tr(1, 1, 10.0)]}, "next_page_token": "p2"}),
                  Resp(200, {"trades": {"ABCD": [tr(1, 2, 10.1)]}, "next_page_token": None})])
    tape = cli.Tape(two, clock=lambda: clock["t"], sleep=sleep)
    got = tape.trades("ABCD", at(1), at(2))
    assert [t["p"] for t in got] == [10.0, 10.1] and two.asked[1]["page_token"] == "p2" and two.asked[0]["feed"] == "sip"
    assert slept == [cli.MIN_GAP_S]                             # the second request waited its second
    assert cli.Tape(Client([Resp(429, None)]), clock=lambda: 0.0, sleep=lambda s: None).trades("ABCD", at(1), at(2)) is None
    endless = Client([Resp(200, {"trades": {"ABCD": []}, "next_page_token": "more"})] * cli.PAGES)
    assert cli.Tape(endless, clock=lambda: 0.0, sleep=lambda s: None).trades("ABCD", at(1), at(2)) is None     # not a complete read
    lines = cli.candles(cli.Tape(Client([Resp(200, {"bars": {"ABCD": [bar(1, o=10.0, h=10.3, lo=9.8, c=9.8)]}}),
                                         Resp(200, {"trades": {"ABCD": [tr(1, 1, 11.0, size=5, conds=["I"]), tr(1, 5, 10.0),
                                                                       tr(1, 20, 10.3), tr(1, 40, 9.8)]}})]),
                                 clock=lambda: 0.0, sleep=lambda s: None), D, ["ABCD"], at(1), at(2))
    assert "candles compared: 1 (of them 1 had at least one print that does not set a candle's price)" in lines[1]
    assert "vendor's documented minute-candle table" in lines[2] and "open 1, high 1, low 1, close 1" in lines[2]
    assert "frozen one-list reading" in lines[3] and "open 1, high 1, low 1, close 1" in lines[3]
    assert "open 0, high 0, low 1, close 1" in lines[4]


def test_an_opening_cross_sets_the_candles_open_under_the_vendors_table_and_not_under_the_frozen_list():
    """The one mismatch of 205 candles (GMM, tape C, 2026-12-09 09:30 ET), as a fixture: the opening cross
    ("@", "O", "X") is the candle's open; the official-open duplicate ("@", "Q") and the odd lots are not."""
    prints = [dict(tr(1, 0, 0.97, size=2294, conds=["@", "O", "X"]), z="C"), dict(tr(1, 0, 0.97, size=2294, conds=["@", "Q"]), z="C"),
              dict(tr(1, 0, 0.97, size=1, conds=["@", "4", "I"]), z="C"), dict(tr(1, 0, 0.9775, size=16, conds=["@", "I"]), z="C"),
              dict(tr(1, 1, 0.9661, conds=["@"]), z="C"), dict(tr(1, 2, 0.9547, conds=["@"]), z="C"),
              dict(tr(1, 30, 0.9884, conds=["@", "F"]), z="C"), dict(tr(1, 50, 0.9839, conds=["@"]), z="C")]
    assert [t["p"] for t in ev.bar_setting(prints)][:2] == [0.97, 0.9661]       # the vendor's candle rule: the cross counts
    assert [t["p"] for t in ev.price_setting(prints)][0] == 0.9661              # the frozen list leaves it out
    import sys
    from pathlib import Path
    sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
    import feed_trial_eval as cli

    class Resp:
        def __init__(self, code, body):
            self.status_code, self._b = code, body

        def json(self):
            return self._b

    class Client:
        def __init__(self, answers):
            self.answers = list(answers)

        def get(self, path, params=None):
            return self.answers.pop(0)
    lines = cli.candles(cli.Tape(Client([Resp(200, {"bars": {"GMM": [bar(1, o=0.97, h=0.9884, lo=0.9547, c=0.9839)]}}),
                                         Resp(200, {"trades": {"GMM": prints}})]),
                                 clock=lambda: 0.0, sleep=lambda s: None), D, ["GMM"], at(1), at(2))
    assert "open 1, high 1, low 1, close 1" in lines[2] and "open 0, high 1, low 1, close 1" in lines[3]
    assert not any("open differs" in x for x in lines)


def test_the_vendors_minute_candle_table_is_read_per_tape():
    from sgt.fast import print_rules as pr
    assert pr.vendor_bar("C", ["@", "O", "X"]) and pr.vendor_bar("A", [" ", "O"]) and pr.vendor_bar("C", ["@", "6"])
    assert pr.vendor_bar("C", ["@", "T"]) and pr.vendor_bar("A", ["T"])           # extended hours DO update a minute candle
    assert not pr.vendor_bar("C", ["@", "I"]) and not pr.vendor_bar("A", [" ", "I"])   # odd lots never
    assert pr.vendor_bar("C", ["@", "B"]) and not pr.vendor_bar("A", ["B"])       # B: bunched on C, average price on A / B
    assert not pr.vendor_bar("C", ["@", "W"]) and not pr.vendor_bar("C", ["@", "G"]) and not pr.vendor_bar("C", ["@", "Q"])
    for code in ("Z", "P", "4", "9", "M", "C", "N", "R", "U", "V", "H", "7"):
        assert not pr.vendor_bar("A", [code]) and not pr.vendor_bar("C", ["@", code]), code
    assert not pr.vendor_bar(None, ["B"]) and not pr.vendor_bar("", ["W"]) and pr.vendor_bar(None, ["@", "F"])   # unknown tape: stricter
    assert pr.vendor_bar("C", []) and pr.vendor_bar("A", None)


# ---- capture v2: the minute-end looks make the 15 s bound decidable ---------------------------------------------------

def look(n, minute, sent_s, held, symbol="ABCD", took=0.15, date_skew=0.0):
    """One minute-end look for the candle of ``minute`` (which ends at at(minute + 1)), sent ``sent_s`` after its end."""
    sent = at(minute + 1) + timedelta(seconds=sent_s)
    got = sent + timedelta(seconds=took)
    r = read(ev.FULL_ID, "bars", got, {symbol: [bar(minute)] if held else []}, sent=sent)
    r["server_date"] = format_datetime((got - timedelta(seconds=date_skew)).replace(microsecond=0), usegmt=True)
    return {"look": n, "minute": iso(at(minute)), "symbols": [symbol], "reads": [r]}


def v2(candles):
    """A capture v2 session: a pass before each minute's end, then looks each second: {minute: arrival second}."""
    s = session(looks("ABCD", [(at(0, 50), [])]))
    n = 0
    for minute, arrives in candles.items():
        for k in range(20):
            sent_s = 0.3 + k
            n += 1
            held = arrives is not None and sent_s + 0.15 >= arrives
            s.looks.append(look(n, minute, sent_s, held))
            if held:
                break
    return s


def test_m2_with_minute_end_looks_places_each_candle_within_about_a_second_on_either_side_of_the_bound():
    r = measure(run([v2({1: 0.2, 2: 3.7, 3: 13.9, 4: 16.2})]), "M2")
    assert (r["n"], r["within"], r["interval_straddles"], r["proved_later"]) == (4, 3, 0, 1)
    assert r["interval_width_s"]["widest"] <= 1.2 and r["cases"][0]["held_after_s"] == [15.3, 16.4]
    assert r["status"] == "fail"                                 # 1 of 4 proved later: far above 0.5%
    r = measure(run([v2({m: 1.0 + (m % 7) for m in range(1, 300)})]), "M2")      # 299 candles, all inside 8 s
    assert r["status"] == "pass" and r["interval_straddles"] == 0 and r["share_within"] == 1.0
    # a candle that arrives inside the one look that contains the bound is still undecided, and counted as that
    r = measure(run([v2({1: 15.1})]), "M2")
    assert (r["within"], r["interval_straddles"], r["proved_later"]) == (0, 1, 0) and r["status"] == "not decidable"
    # a candle that never arrives in the 20 s of looks and shows at the next pass is PROVED later, not undecided
    s = v2({1: None})
    s.passes += looks("ABCD", [(at(2, 35), [1])], n0=2)
    r = measure(run([s]), "M2")
    assert (r["n"], r["proved_later"], r["interval_straddles"]) == (1, 1, 0) and r["cases"][0]["held_after_s"][0] == 19.3


def test_m2_checks_the_receipt_clock_against_the_vendors_date_header_and_will_not_decide_on_a_clock_that_disagrees():
    ok = v2({1: 2.0, 2: 3.0})
    r = measure(run([ok]), "M2")
    assert r["clock"]["ok"] is True and r["clock"]["checked"] >= 2 and r["status"] == "pass"
    off = v2({1: 2.0, 2: 3.0})
    for lk in off.looks:                                         # our clock reads 6 s later than the vendor's
        lk["reads"][0]["server_date"] = format_datetime(
            (ev._t(lk["reads"][0]["received"]) - timedelta(seconds=6)).replace(microsecond=0), usegmt=True)
    r = measure(run([off]), "M2")
    assert r["clock"]["ok"] is False and r["status"] == "not decidable" and "clock" in r["note"]
    plain = measure(run([session(looks("ABCD", [(at(1, 30), [0]), (at(2, 4), [0, 1])]))]), "M2")     # a v1 capture: no header
    assert plain["clock"]["ok"] is None and plain["clock"]["checked"] == 0 and plain["status"] == "pass"
    assert ev.CLOCK_TOL_S == 2.0


def test_the_minute_end_looks_count_in_the_request_load():
    s = v2({1: 5.0})
    r = measure(run([s], plan_limit=10_000), "M10")
    assert r["peak_requests_a_minute"] >= 5
