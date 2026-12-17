"""prereg_fade_exit_mark_2026-12-16: one event's marks, the buckets, the reading, the baseline check and the run-once
guard (no network, no real data; the real command is never started)."""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
import fade_exit_mark_diag as st  # noqa: E402

T0 = pd.Timestamp("2026-03-02 15:00:00+00:00")


def bars(rows):
    """rows: (minute offset from T0, open, high, close)."""
    return pd.DataFrame([{"ts": T0 + pd.Timedelta(minutes=m), "open": o, "high": h, "close": c} for m, o, h, c in rows])


def test_a_bar_in_the_exit_minute_is_gap_zero_and_the_alternative_is_the_next_open():
    r = st.one(bars([(0, 10.0, 10.1, 10.0), (59, 9.0, 9.1, 9.05), (60, 9.2, 9.3, 9.2)]), T0, 10.0)
    assert (r["kind"], r["gap"], r["wait"]) == ("timed", 0, 0)
    assert r["mark"] == 9.05 and r["alt"] == 9.2 and r["d"] == pytest.approx((9.05 - 9.2) / 10.0)


def test_a_halt_over_the_exit_is_marked_at_the_last_print_and_measured_at_the_reopening():
    # last bar inside the window at minute 51; nothing until minute 62 (a 10-minute pause over the timed exit)
    r = st.one(bars([(0, 10.0, 10.1, 10.0), (51, 7.0, 7.1, 6.6), (62, 8.0, 8.4, 8.2)]), T0, 10.0)
    assert (r["kind"], r["gap"], r["wait"]) == ("timed", 8, 2)
    assert r["mark"] == 6.6 and r["alt"] == 8.0
    assert r["d"] == pytest.approx(-0.14)                       # the registered mark flatters the short by 14 points


def test_the_stop_and_the_close_are_counted_apart_and_never_remarked():
    stopped = st.one(bars([(0, 10.0, 10.1, 10.0), (5, 12.5, 12.9, 12.6), (70, 9.0, 9.0, 9.0)]), T0, 10.0)
    assert stopped == {"kind": "stopped", "mark": 12.5}         # opened over the level: covered at the open
    level = st.one(bars([(0, 10.0, 10.1, 10.0), (5, 11.0, 12.4, 11.5)]), T0, 10.0)
    assert level["kind"] == "stopped" and level["mark"] == pytest.approx(12.0)
    close = st.one(bars([(0, 10.0, 10.1, 10.0), (40, 9.5, 9.6, 9.4)]), T0, 10.0)
    assert close == {"kind": "into the close", "mark": 9.4}
    assert st.one(bars([(70, 9.0, 9.0, 9.0)]), T0, 10.0) == {"kind": "no bars", "mark": None}


@pytest.mark.parametrize("gap, want", [(0, "0"), (-1, "0"), (1, "1 to 4"), (4, "1 to 4"), (5, "5 or more"), (40, "5 or more"),
                                       (np.nan, None), (None, None)])
def test_buckets(gap, want):
    assert st.bucket(gap) == want


@pytest.mark.parametrize("effect, ci, want", [
    (0.0002, (-0.0009, 0.0010), "DOES NOT REST ON MARKS WITHOUT A TRADE"),
    (-0.0030, (-0.0050, -0.0004), "OVERSTATED"),
    (-0.0020, (-0.0050, -0.0004), "SMALL OR NOT RESOLVED"),      # interval below zero, effect under the bound
    (-0.0030, (-0.0070, 0.0002), "SMALL OR NOT RESOLVED"),       # interval reaches zero
    (0.0030, (0.0004, 0.0060), "UNDERSTATED"),
    (0.0005, (-0.0011, 0.0009), "SMALL OR NOT RESOLVED"),
])
def test_reading_is_the_registered_table(effect, ci, want):
    assert st.reading(effect, list(ci)) == want


def frame(rows):
    cols = ["session", "kind", "gap", "wait", "mark", "alt", "d", "entry"]
    return pd.DataFrame(rows, columns=cols)


def test_summary_counts_every_event_and_withholds_statistics_on_a_small_bucket():
    rows = [("2026-03-02", "timed", 0, 0, 9.0, 9.1, -0.01, 10.0)] * 3 + [("2026-03-03", "timed", 7, 2, 6.6, 8.0, -0.14, 10.0)]
    rows += [("2026-03-03", "stopped", np.nan, np.nan, 12.0, np.nan, np.nan, 10.0), ("2026-03-04", "into the close", np.nan, np.nan, 9.4, np.nan, np.nan, 10.0)]
    s = st.summarize(frame(rows), np.random.default_rng(1))
    assert s["n"] == 6 and s["kinds"] == {"timed": 4, "stopped": 1, "into the close": 1}
    assert s["buckets"]["0"]["n"] == 3 and "d" not in s["buckets"]["0"]
    assert s["buckets"]["5 or more"] == {"n": 1, "wait_median": 2.0, "wait_p90": 2.0, "insufficient": True}
    assert s["buckets"]["1 to 4"]["n"] == 0 and s["buckets"]["1 to 4"]["insufficient"] is True
    assert s["effect"] == pytest.approx(-0.14 / 6)              # gap-0, stopped and close trades count as zero


def test_a_large_bucket_reports_both_marks_and_the_share_that_is_worse():
    rows = [("2026-03-%02d" % (2 + i % 20), "timed", 6, 1, 9.0, 9.0 + (0.2 if i % 4 else -0.1), (9.0 - (9.0 + (0.2 if i % 4 else -0.1))) / 10.0, 10.0)
            for i in range(40)]
    b = st.summarize(frame(rows), np.random.default_rng(2))["buckets"]["5 or more"]
    assert b["n"] == 40 and b["share_worse"] == pytest.approx(0.75) and b["worst"] == pytest.approx(-0.02)
    assert b["at_mark"] == pytest.approx(0.10) and b["d"] == pytest.approx((30 * -0.02 + 10 * 0.01) / 40)
    assert b["d_ci"][0] <= b["d"] <= b["d_ci"][1]


def test_baseline_counts_a_missing_or_different_registered_net():
    t = pd.DataFrame({"net": [0.01, 0.02, 0.03], "net_re": [0.01, 0.02 + 1e-6, np.nan]})
    assert st.baseline(t) == 2
    assert st.baseline(t.iloc[:1]) == 0


def test_score_reproduces_the_registered_net_from_the_bars():
    ev = pd.DataFrame([{"symbol": "AAA", "session": "2026-03-02", "net": 0.0, "news_own": False, "entry_ts": str(T0), "entry": 10.0, "cost_rt": 0.01}])
    day = bars([(0, 10.0, 10.1, 10.0), (59, 9.0, 9.1, 9.05), (60, 9.2, 9.3, 9.2)]).assign(segment="rth")
    t = st.score(ev, lambda sym, ses: day)
    assert t.kind.iloc[0] == "timed" and t.net_re.iloc[0] == pytest.approx((10.0 - 9.05) / 10.0 - 0.01 - st.LOCATE)
    none = st.score(ev.assign(entry_ts=np.nan), lambda sym, ses: day)
    assert none.kind.iloc[0] == "no entry row" and st.baseline(none) == 1


def test_it_runs_once(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(st, "OUT", tmp_path)
    (tmp_path / "result.json").write_text("{}")
    monkeypatch.setattr(st, "load", lambda: (_ for _ in ()).throw(AssertionError("the data must not be read again")))
    assert st.main() == 0 and "runs once" in capsys.readouterr().out


def test_the_held_out_file_is_never_named():
    src = Path(st.__file__).read_text()
    assert "holdout_events" not in src and st.HOLDOUT_START == "2026-07-01"
