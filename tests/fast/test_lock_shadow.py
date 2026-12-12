"""LOCK-10 prospective shadow (lock10-shadow-v1): the frozen definition, the look-ahead checks the owner asked for
(the bounce is measured off the RUNNING low), the approval boundary, write-once recording, and isolation."""
from __future__ import annotations

import ast
import json
import sys
from datetime import date, datetime, timezone
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest

from sgt.core.types import Bar, Segment
from sgt.fast import exits
from sgt.fast import lock_shadow as ls

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))

T0 = pd.Timestamp("2026-12-11T14:30:00Z")                 # 09:30 ET, the first session after the approval


def frame(closes, highs=None, lows=None, opens=None, drop=()):
    n = len(closes)
    opens = list(opens) if opens is not None else [closes[0], *closes[:-1]]
    highs = list(highs) if highs is not None else [max(o, c) for o, c in zip(opens, closes)]
    lows = list(lows) if lows is not None else [min(o, c) for o, c in zip(opens, closes)]
    f = pd.DataFrame({"ts": [T0 + pd.Timedelta(minutes=i) for i in range(n)], "open": opens, "high": highs,
                      "low": lows, "close": list(closes), "volume": [1000.0] * n})
    f = f.drop(index=list(drop)).reset_index(drop=True)
    return exits.indicators(f)


def bars(f: pd.DataFrame, symbol="ABCD"):
    return [Bar(symbol=symbol, ts=r.ts.to_pydatetime(), open=r.open, high=r.high, low=r.low, close=r.close,
                volume=r.volume, session_date=r.ts.tz_convert("America/New_York").date(),
                minute_of_day=570 + i, segment=Segment.RTH) for i, r in enumerate(f.itertuples(index=False))]


# --- the frozen definition ---------------------------------------------------------------------------------------------

def test_the_definition_is_the_registered_one_and_the_exit_code_is_pinned():
    ls.check_frozen()                                     # raises when exits.simulate / lock / Exit changed
    assert ls.EXIT == exits.lock(0.10) and ls.EXIT.id == "LOCK-10"
    assert (ls.EXIT.signal, ls.EXIT.cap_min, ls.EXIT.stop, ls.EXIT.give) == ("trail", 60, 0.20, 0.10)
    assert ls.EXIT.arm == pytest.approx(1 - 1 / 1.10)     # armed once the low is at or under entry / 1.10
    assert ls.BASE == exits.CHAMPION and ls.impl_sha() == ls.IMPL
    assert ls.START == pd.Timestamp("2026-12-10 20:08:39.590", tz="America/New_York")
    from alert_fade_forward import DECIDE_N
    from alert_fade_test import LOCATE
    assert ls.LOCATE == LOCATE and ls.REVIEW_N == DECIDE_N   # the forward record's own cost and decision point


def test_a_changed_exit_stops_the_record(monkeypatch):
    monkeypatch.setattr(ls, "IMPL", "0" * 64)
    with pytest.raises(ls.Frozen):
        ls.check_frozen()
    monkeypatch.undo()
    monkeypatch.setattr(ls, "EXIT", exits.lock(0.05))     # a different distance is a different study
    with pytest.raises(ls.Frozen):
        ls.check_frozen()


# --- the trigger reads only what was known -------------------------------------------------------------------------------

class Stream:
    """An independent reference of the registered rule that is handed ONE finished candle at a time, so it cannot
    look ahead. ``last`` (no later candle inside the hour) is the only thing it is told beyond the candle."""

    def __init__(self, entry: float, give: float | None, stop: float = 0.20):
        self.entry, self.give, self.lvl = entry, give, entry * (1 + stop)
        self.low, self.armed, self.pending, self.n = float("inf"), False, False, 0

    def _done(self, px, how):
        return {"gross": (self.entry - px) / self.entry, "how": how, "minutes": self.n}

    def on_candle(self, o, h, lo, c, last):
        self.n += 1
        if self.pending:
            return self._done(o, "signal")
        if h >= self.lvl:
            return self._done(max(self.lvl, o), "stop")
        self.low = min(self.low, lo)
        if self.give is not None:
            self.armed = self.armed or self.low <= self.entry / (1 + self.give)
            if self.armed and c >= self.low * (1 + self.give):
                if last:
                    return self._done(c, "signal")
                self.pending = True
                return None
        return self._done(c, "cap") if last else None


def stream(f: pd.DataFrame, entry_ts, entry, give):
    w = f[(f.ts >= entry_ts) & (f.ts < entry_ts + pd.Timedelta(minutes=60))]
    s = Stream(entry, give)
    for i, r in enumerate(w.itertuples(index=False)):
        out = s.on_candle(r.open, r.high, r.low, r.close, i == len(w) - 1)
        if out is not None:
            return out
    return None


def paths(n=400, seed=7):
    rng = np.random.default_rng(seed)
    for _ in range(n):
        k = int(rng.integers(20, 140))
        steps = rng.normal(-0.0005, rng.choice([0.004, 0.012, 0.03]), size=k)
        closes = 5.0 * np.exp(np.cumsum(steps))
        opens = np.r_[closes[0], closes[:-1]] * (1 + rng.normal(0, 0.003, size=k))
        highs = np.maximum(opens, closes) * (1 + np.abs(rng.normal(0, 0.006, size=k)))
        lows = np.minimum(opens, closes) * (1 - np.abs(rng.normal(0, 0.006, size=k)))
        drop = [i for i in range(1, k) if rng.random() < 0.15]          # a thin tape skips minutes
        f = frame(closes, highs, lows, opens, drop)
        i0 = int(rng.integers(0, max(1, len(f) // 3)))
        yield f, f.ts.iloc[i0], float(f.open.iloc[i0])


def test_the_existing_exit_code_equals_a_one_candle_at_a_time_reference():
    hows = set()
    for f, ts, entry in paths():
        for x, give in ((ls.EXIT, 0.10), (ls.BASE, None)):
            got, want = exits.simulate(f, ts, entry, x), stream(f, ts, entry, give)
            assert got["how"] == want["how"] and got["minutes"] == want["minutes"]
            assert got["gross"] == pytest.approx(want["gross"], abs=1e-12)
            hows.add((x.id, got["how"]))
    assert {("LOCK-10", "signal"), ("LOCK-10", "stop"), ("LOCK-10", "cap"), ("champion", "stop")} <= hows


def test_no_candle_after_the_exit_changes_the_result():
    rng = np.random.default_rng(11)
    for f, ts, entry in paths(200, seed=3):
        for x in (ls.EXIT, ls.BASE):
            a = ls.leg(f, ts, entry, x)
            assert a["causal"]
            later = f.ts > pd.Timestamp(a["exit_ts"])
            g = f.copy()
            g.loc[later, ["open", "close"]] *= rng.uniform(0.2, 3.0)
            g.loc[later, "low"] = 0.01                       # an eventual session low far under everything before
            g.loc[later, "high"] *= 5.0
            b = ls.leg(exits.indicators(g[["ts", "open", "high", "low", "close", "volume"]]), ts, entry, x)
            assert {k: b[k] for k in ("gross", "how", "minutes", "run_low")} == \
                   {k: a[k] for k in ("gross", "how", "minutes", "run_low")}


def test_the_bounce_is_measured_off_the_running_low_never_the_later_session_low():
    # entry 10. Low 9.00 (armed at <= 9.0909), close 9.50: 5.6% off the running low, no signal. Later low 8.00 and a
    # close of 8.80: 10% off the running low 8.00 -> signal there. A rule that knew the eventual low 8.00 early would
    # have fired on the 9.50 close (9.50 >= 8.80).
    closes = [10.0, 9.2, 9.5, 9.3, 8.4, 8.8, 8.7, 8.7]
    lows = [10.0, 9.0, 9.2, 9.3, 8.0, 8.4, 8.7, 8.7]
    f = frame(closes, lows=lows)
    a = ls.leg(f, T0, 10.0, ls.EXIT)
    assert a["how"] == "signal" and a["minutes"] == 7              # decided at candle 6's close, covered at candle 7's open
    assert a["decision_at"] == (T0 + pd.Timedelta(minutes=6)).isoformat() and a["signal_close"] == 8.8
    assert a["run_low"] == 8.0 and a["px"] == pytest.approx(8.8) and a["gap_min"] == 1.0
    # and the reverse: the signal at a 10% bounce off 9.00 is taken even though the session later trades at 5.00
    closes = [10.0, 9.1, 9.9, 9.9, 6.0, 5.0, 5.0]
    f = frame(closes, lows=[10.0, 9.0, 9.1, 9.9, 6.0, 5.0, 5.0])
    a = ls.leg(f, T0, 10.0, ls.EXIT)
    assert a["how"] == "signal" and a["run_low"] == 9.0 and a["minutes"] == 4
    assert a["gross"] == pytest.approx((10 - 9.9) / 10) and a["mfe"] == pytest.approx(0.10)
    assert a["given_back"] == pytest.approx(0.09) and a["slip"] == pytest.approx(0.0)


# --- the approval boundary ------------------------------------------------------------------------------------------------

def event(symbol="ABCD", posted=T0 - pd.Timedelta(seconds=50), entry_ts=T0, entry=10.0, cost=0.012):
    return SimpleNamespace(symbol=symbol, session=str(entry_ts.tz_convert("America/New_York").date()),
                           alert_type="new_high", posted_at=posted, entry_ts=entry_ts, entry=entry, cost_rt=cost)


def test_only_events_posted_after_the_approval_are_eligible():
    ev = pd.DataFrame({"symbol": ["BIOA", "YXT", "APUS", "TOPP", "EDGE", "NEXT"],
                       "posted_at": pd.to_datetime(["2026-12-10T14:38:00Z", "2026-12-10T16:24:45Z",
                                                    "2026-12-10T18:13:36Z", "2026-12-10T19:48:29Z",
                                                    "2026-12-11T01:08:39.590Z", "2026-12-11T14:31:00Z"],
                                                   format="ISO8601")})
    assert list(ls.eligible(ev).symbol) == ["NEXT"]         # the four trades of 12-10 and the approval instant: out
    assert str(ev.posted_at.dtype).startswith("datetime64")  # the type the forward record hands over (review F2)
    assert list(ls.eligible(ev.assign(posted_at=ev.posted_at.astype(str))).symbol) == ["NEXT"]
    old = ls.row(event(), frame([10.0] * 70), None, "ok", pd.Timestamp("2026-12-11T02:00Z"))
    old["posted_at"] = "2026-12-10T14:38:00+00:00"
    assert ls.evaluate([old])["n"] == 0                     # an earlier row could not enter the reading either


# --- one record --------------------------------------------------------------------------------------------------------------

def test_a_row_keeps_the_two_tapes_apart_and_the_same_cost_on_both_exits():
    closes = [10.0, 9.1, 9.9, 9.9] + [9.0] * 66
    official = frame(closes, lows=[10.0, 9.0, 9.1, 9.9] + [9.0] * 66)
    free = frame(closes, lows=[10.0, 9.2, 9.2, 9.9] + [9.0] * 66)       # the free feed never printed 9.00: not armed
    r = ls.row(event(), official, free, "ok", pd.Timestamp("2026-12-12T02:45Z"), net_record=0.1 - 0.017)
    assert r["rule"] == ls.RULE and r["impl"] == ls.IMPL
    assert r["net_base"] == pytest.approx(0.10 - 0.012 - 0.005)         # held the hour: 10 -> 9
    assert r["net_lock"] == pytest.approx(0.01 - 0.012 - 0.005)         # covered at 9.90
    assert r["net_base"] - r["net_lock"] == pytest.approx(r["official"]["base"]["gross"] - r["official"]["lock"]["gross"])
    assert r["official"]["lock"]["how"] == "signal" and r["free"]["lock"]["how"] != "stop"
    assert r["free"]["seen"] in (ls.LATER, ls.NOT_SEEN) and r["free"]["candles"] == 60
    assert "research view" in r["official"]["note"] and "not an order" in r["free"]["note"]
    assert r["net_record"] == pytest.approx(r["net_base"])
    assert ls.row(event(), frame([10.0] * 5).iloc[:0], None, "ok", pd.Timestamp("2026-12-12T02:45Z")) is None


def test_seen_classes():
    sig = lambda m: {"how": "signal", "decision_at": (T0 + pd.Timedelta(minutes=m)).isoformat()}  # noqa: E731
    cap = {"how": "cap", "decision_at": (T0 + pd.Timedelta(minutes=60)).isoformat()}
    assert ls.seen(sig(5), sig(5)) == ls.SAME and ls.seen(sig(5), sig(9)) == ls.LATER
    assert ls.seen(sig(5), sig(3)) == ls.EARLIER and ls.seen(sig(5), cap) == ls.NOT_SEEN
    assert ls.seen(cap, sig(5)) == ls.FREE_ONLY and ls.seen(cap, cap) == ls.NEITHER
    assert ls.seen(sig(5), None) == ls.NO_CANDLES


# --- the reading at the 300-alert point ------------------------------------------------------------------------------------

def _row(i, session, closes, lows=None, highs=None):
    ts = pd.Timestamp(f"{session}T14:30:00Z")
    f = frame(closes, lows=lows, highs=highs)
    f["ts"] = [ts + pd.Timedelta(minutes=k) for k in range(len(f))]
    ev = event(symbol=f"S{i:03d}", posted=ts - pd.Timedelta(seconds=40), entry_ts=ts)
    return ls.row(ev, f, f, "ok", pd.Timestamp("2026-12-30T02:45Z"))


WINNER_CUT = ([10.0, 9.1, 9.9, 9.9] + [8.0] * 66, [10.0, 9.0, 9.1, 9.9] + [8.0] * 66, None)       # held +20%, lock +1%
STOP_AVOIDED = ([10.0, 9.1, 9.9, 9.9] + [11.0] * 66, [10.0, 9.0, 9.1, 9.9] + [11.0] * 66,
                [10.0, 10.0, 9.9, 9.9] + [12.5] * 66)                                              # held -20%, lock +1%
FLAT = ([10.0] * 70, None, None)


def test_the_reading_counts_winners_cut_stops_avoided_and_never_decides_on_a_thin_sample():
    sessions = [f"2026-12-{d:02d}" for d in (11, 14, 15, 16)]
    rows = [_row(i, s, *p) for i, (s, p) in enumerate(zip(sessions, (WINNER_CUT, STOP_AVOIDED, FLAT, WINNER_CUT)))]
    e = ls.evaluate(rows)
    assert e["n"] == 4 and e["sessions"] == 4 and e["not_causal"] == 0 and e["record_mismatch"] == 0
    assert e["winners_cut"] == {"n": 2, "of": 2, "points": pytest.approx(-0.38)}
    assert e["stops"]["base"] == 1 and e["stops"]["lock"] == 0 and e["stops"]["avoided"] == 1
    assert e["stops"]["points"] == pytest.approx(0.21) and e["flips"] == {"loss_to_gain": 0, "gain_to_loss": 2}   # +1% gross is a loss after the 1.7% cost
    assert e["fills"]["signals"] == 3 and e["fills"]["adverse"] == 0
    assert e["given_back"]["lock"] == pytest.approx((0.09 * 3 + 0.0) / 4)
    assert e["tail"]["base"]["worst"] == pytest.approx(-0.20 - 0.017) and e["tail"]["base"]["max_drawdown"] > 0
    assert e["net"]["cost_per_trade"] == pytest.approx(0.017)
    assert e["verdict"] == ls.INSUFFICIENT and "sessions" in e["why"]        # 4 sessions: under the floor
    assert "win_base" in e["not_a_criterion"] and "win" not in json.dumps(e["paired"])


def test_the_verdict_needs_the_paired_interval_and_the_tail():
    days = pd.bdate_range("2026-12-11", periods=12).strftime("%Y-%m-%d")
    behind = ls.evaluate([_row(i, s, *WINNER_CUT) for i, s in enumerate(days)])
    assert behind["verdict"] == ls.BEHIND and behind["paired"]["interval90"][1] < 0
    ahead = ls.evaluate([_row(i, s, *STOP_AVOIDED) for i, s in enumerate(days)])
    assert ahead["verdict"] == ls.AHEAD and ahead["paired"]["interval90"][0] > 0
    rows = [_row(i, s, *STOP_AVOIDED) for i, s in enumerate(days)]
    rows[3]["official"]["lock"]["causal"] = False           # a tripwire row: nothing is concluded, whatever the interval
    tripped = ls.evaluate(rows)
    assert tripped["verdict"] == ls.INSUFFICIENT and tripped["not_causal"] == 1 and "look-ahead" in tripped["why"]
    rows[3]["official"]["lock"]["causal"] = True
    rows[5]["net_record"] = rows[5]["net_base"] + 0.01     # the baseline is not the forward record's own figure
    tripped = ls.evaluate(rows)
    assert tripped["verdict"] == ls.INSUFFICIENT and tripped["record_mismatch"] == 1
    mixed = ls.evaluate([_row(i, s, *(WINNER_CUT if i % 2 else STOP_AVOIDED)) for i, s in enumerate(days)])
    assert mixed["verdict"] == ls.INSUFFICIENT
    line = ls.verdict_line(mixed)
    assert len(line) <= 300 and "insufficient evidence" in line and "not fills" in line and "No rule changes" in line


def test_the_nightly_line_before_the_review_carries_counts_only():
    line = ls.count_line(12, 2, 206)
    assert "12 events" in line and "2 waiting" in line and "206/300" in line and "record only" in line
    assert "%" not in line and len(line) <= 300


# --- the recorder: write once, own folder only, closed at the review ---------------------------------------------------------

def _setup(tmp_path, n_forward=206):
    import lock10_shadow as job

    closes = [10.0, 9.1, 9.9, 9.9] + [9.0] * 66
    f = frame(closes, lows=[10.0, 9.0, 9.1, 9.9] + [9.0] * 66)
    store = SimpleNamespace(read=lambda sym, a, b: bars(f, sym))
    ev = pd.DataFrame([vars(event("NEWA")), vars(event("NEWB")),
                       vars(event("OLDA", posted=pd.Timestamp("2026-12-10T14:38:00Z"),
                                  entry_ts=pd.Timestamp("2026-12-10T14:39:00Z")))])
    fwd = pd.DataFrame({"symbol": ["NEWA", "NEWB", "OLDA"] + ["X"] * (n_forward - 3),
                        "session": ["2026-12-11", "2026-12-11", "2026-12-10"] + ["2026-11-20"] * (n_forward - 3),
                        "gross": 0.1, "net": 0.083})
    return job, ev, fwd, store, f


def test_recording_is_write_once_and_skips_everything_before_the_approval(tmp_path):
    job, ev, fwd, store, f = _setup(tmp_path)
    now = datetime(2026, 12, 11, 21, 45, tzinfo=job.ET)
    calls = []

    def fetch(sym, a, b):
        calls.append(sym)
        return bars(f, sym)

    c = job.record(ev, fwd, store, fetch, tmp_path / "out", now)
    assert c == {"added": 2, "waiting": 0, "n": 2, "forward_n": 206} and calls == ["NEWA", "NEWB"]
    first = (tmp_path / "out" / "events.jsonl").read_text()
    assert [json.loads(ln)["symbol"] for ln in first.splitlines()] == ["NEWA", "NEWB"]
    c = job.record(ev, fwd, store, fetch, tmp_path / "out", now)                       # the next night: nothing new
    assert c["added"] == 0 and (tmp_path / "out" / "events.jsonl").read_text() == first
    assert sorted(p.name for p in (tmp_path / "out").iterdir()) == ["events.jsonl"]    # nothing else is written
    assert job.close_out(tmp_path / "out", 206, now) is None                           # not at the review yet


def test_a_failed_free_feed_read_waits_then_is_recorded_as_unknown_never_as_an_empty_tape(tmp_path):
    job, ev, fwd, store, f = _setup(tmp_path)

    def broken(sym, a, b):
        raise job.DataSourceError("vendor down")

    c = job.record(ev, fwd, store, broken, tmp_path / "out", datetime(2026, 12, 11, 21, 45, tzinfo=job.ET))
    assert c["added"] == 0 and c["waiting"] == 2 and not (tmp_path / "out" / "events.jsonl").exists()
    c = job.record(ev, fwd, store, broken, tmp_path / "out", datetime(2026, 12, 15, 21, 45, tzinfo=job.ET))
    rows = job._rows(tmp_path / "out")
    assert c["added"] == 2 and all(r["free"]["status"].startswith("read failed") for r in rows)
    assert all(r["free"]["seen"].startswith("read failed") and r["free"]["lock"] is None for r in rows)
    assert all(r["official"]["lock"]["how"] == "signal" for r in rows)


def test_the_evaluation_is_written_once_at_300_and_closes_the_record(tmp_path):
    job, ev, fwd, store, f = _setup(tmp_path, n_forward=300)
    now = datetime(2026, 12, 11, 21, 45, tzinfo=job.ET)
    c = job.record(ev, fwd, store, lambda s, a, b: bars(f, s), tmp_path / "out", now)
    e = job.close_out(tmp_path / "out", c["forward_n"], now)
    assert e["n"] == 2 and e["verdict"] == ls.INSUFFICIENT and e["forward_n"] == 300
    again = job.close_out(tmp_path / "out", 999, datetime(2026, 12, 14, 21, 45, tzinfo=job.ET))
    assert again == e                                                                  # read once, never recomputed


def test_a_changed_exit_records_nothing(tmp_path, monkeypatch):
    job, ev, fwd, store, f = _setup(tmp_path)
    monkeypatch.setattr(ls, "IMPL", "0" * 64)
    with pytest.raises(ls.Frozen):
        job.record(ev, fwd, store, lambda s, a, b: bars(f, s), tmp_path / "out",
                   datetime(2026, 12, 11, 21, 45, tzinfo=job.ET))
    assert not (tmp_path / "out").exists()


# --- the status check: counts, dates, completion, errors; never an outcome (owner 2026-12-12) ------------------------------

def _two_records(tmp_path, n_forward=206):
    """The same two events recorded twice with opposite results: A falls and gives a signal, B rises all hour."""
    job, ev, fwd, store, f = _setup(tmp_path, n_forward)
    now = datetime(2026, 12, 11, 21, 45, tzinfo=job.ET)
    up = frame([10.0 + 0.05 * i for i in range(70)])
    job.record(ev, fwd, store, lambda s, a, b: bars(f, s), tmp_path / "A", now)
    other = fwd.assign(net=-0.2137, gross=-0.2)
    job.record(ev, other, SimpleNamespace(read=lambda sym, a, b: bars(up, sym)), lambda s, a, b: bars(up, s), tmp_path / "B", now)
    fwd.to_csv(tmp_path / "forward.csv", index=False)
    for d in ("A", "B"):
        (tmp_path / d / "shadow_summary.json").write_text(json.dumps(
            {"asof": "2026-12-11 21:45 ET", "n": 2, "line": "x", "rule": ls.RULE, "through": "2026-12-11"}))
    return job, now


def test_different_outcomes_give_the_same_status_bytes(tmp_path):
    job, now = _two_records(tmp_path)
    a, b = (tmp_path / "A" / "events.jsonl").read_text(), (tmp_path / "B" / "events.jsonl").read_text()
    assert a != b and [json.loads(x)["official"]["lock"]["how"] for x in a.splitlines()] != \
        [json.loads(x)["official"]["lock"]["how"] for x in b.splitlines()]                # the records really differ
    va, vb = (job.status_view(tmp_path / d, tmp_path / "forward.csv") for d in ("A", "B"))
    assert va == vb and job.status_text(va) == job.status_text(vb)
    assert va == {"rule": ls.RULE, "state": job.RECORDING, "closed_on": None, "events": 2, "sessions": 1,
                  "first_session": "2026-12-11", "last_session": "2026-12-11", "through_session": "2026-12-11",
                  "last_run": "2026-12-11 21:45 ET", "forward_n": 206, "review_n": 300,
                  "boundary": "2026-12-10 20:08:39 ET", "errors": []}
    text = job.status_text(va)
    assert "%" not in text and "signal" not in text and "0.083" not in text and "0.2137" not in text
    assert "outcomes: none shown here" in text and text.endswith("errors: none")


def test_the_status_stays_outcome_free_after_the_reading_is_written(tmp_path):
    job, now = _two_records(tmp_path, n_forward=300)
    ea, eb_ = (job.close_out(tmp_path / d, 300, now) for d in ("A", "B"))
    assert ea != eb_                                                                      # two different readings
    va, vb = (job.status_view(tmp_path / d, tmp_path / "forward.csv") for d in ("A", "B"))
    assert va == vb and va["state"] == job.CLOSED and va["closed_on"] == "2026-12-11"
    assert ls.INSUFFICIENT not in job.status_text(va) and "verdict" not in job.status_text(va)


def test_status_values_are_counts_strict_dates_or_fixed_sentences(tmp_path):
    job, now = _two_records(tmp_path)
    out = tmp_path / "A"
    with open(out / "events.jsonl", "a") as fh:                       # a damaged line and a line whose date field holds text
        fh.write("not json\n" + json.dumps({"symbol": "ZZZZ", "session": "LOCK won +12.5%"}) + "\n")
    (out / "shadow_summary.json").write_text(json.dumps({"asof": "LOCK +9.6 points", "through": "win 70%", "line": "x"}))
    v = job.status_view(out, tmp_path / "missing.csv")
    assert v["events"] == 2 and v["last_run"] is None and v["through_session"] is None and v["forward_n"] is None
    assert v["errors"] == ["events file: 2 line(s) without a readable session date", "forward record unreadable"]
    text = job.status_text(v)
    assert "12.5" not in text and "9.6" not in text and "70%" not in text and "ZZZZ" not in text
    assert set(v) == {"rule", "state", "closed_on", "events", "sessions", "first_session", "last_session",
                      "through_session", "last_run", "forward_n", "review_n", "boundary", "errors"}


def test_a_changed_exit_is_an_error_in_the_status_not_a_crash(tmp_path, monkeypatch):
    job, now = _two_records(tmp_path)
    monkeypatch.setattr(ls, "IMPL", "0" * 64)
    v = job.status_view(tmp_path / "A", tmp_path / "forward.csv")
    assert v["errors"] == ["the exit code differs from the registration: nothing is recorded until that is resolved"]


def test_the_nightly_count_carries_the_session_it_runs_through():
    import lock10_shadow as job

    fwd = pd.DataFrame({"session": ["2026-12-10", "2026-12-11"], "gross": 0.1})
    assert job.through_session(date(2026, 12, 11), fwd) == "2026-12-11"
    assert job.through_session(date(2026, 12, 14), fwd) == "2026-12-11"       # no later forward-record trade yet
    assert job.through_session(date(2026, 12, 10), fwd) == "2026-12-10"       # never past the last complete session
    assert job.through_session(date(2026, 12, 11), fwd.iloc[:0]) is None
    line = job.labelled(ls.count_line(10, 0, 212), "2026-12-11")
    assert line == ("LOCK-10 shadow (record only), through session 2026-12-11: 10 events since the 12-10 approval; "
                    "read once at the 300-alert point (forward record 212/300).")
    assert len(job.labelled(ls.count_line(98, 12, 299), "2026-12-31")) <= 300 and "%" not in line
    assert job.labelled(ls.count_line(10, 0, 212), None) == ls.count_line(10, 0, 212)
    assert job.labelled("LOCK-10 shadow read at the 300-alert point: x", "2026-12-11").startswith("LOCK-10 shadow read")


# --- isolation ------------------------------------------------------------------------------------------------------------------

def _imports(path: Path) -> set[str]:
    out = set()
    for node in ast.walk(ast.parse(path.read_text())):
        if isinstance(node, ast.Import):
            out |= {a.name for a in node.names}
        elif isinstance(node, ast.ImportFrom):
            out.add(node.module or "")
    return out


def test_the_shadow_touches_no_order_position_size_cohort_or_sealed_code_and_nothing_imports_it():
    assert _imports(ROOT / "src/sgt/fast/lock_shadow.py") == {
        "__future__", "hashlib", "inspect", "dataclasses", "numpy", "pandas", "sgt.fast"}
    assert _imports(ROOT / "scripts/lock10_shadow.py") == {
        "__future__", "argparse", "json", "os", "re", "datetime", "pathlib", "pandas", "alert_fade_forward",
        "megacap_forward", "sgt.fast", "sgt.intraday.sources", "sgt.intraday.store", "telegram_alert_test"}
    src = (ROOT / "scripts/lock10_shadow.py").read_text()
    for word in ("ops.db", "sealed", "exec_model", "fade_live", "OpsStore", "sqlite3"):
        assert word not in src.replace("sealed study", "")
    users = [p for d in ("src", "scripts") for p in (ROOT / d).rglob("*.py")
             if "lock_shadow" in p.read_text() and p.name not in ("lock_shadow.py", "lock10_shadow.py")]
    assert users == []


def test_the_job_is_scheduled_after_the_forward_record_and_named_for_a_failure_text():
    cron = (ROOT / "deploy/fly/crontab").read_text()
    assert "45 21 * * 1-5  /app/deploy/entrypoint.sh job lock10shadow" in cron
    assert "python /app/scripts/lock10_shadow.py record" in (ROOT / "deploy/fly/entrypoint.sh").read_text()
    from ops_notify import JOBS
    assert "lock10shadow" in JOBS
    assert 'challenger_research(Path("reports/lock10_shadow"))' in (ROOT / "scripts/sms_control.py").read_text()
