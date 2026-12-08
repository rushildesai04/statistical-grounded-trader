"""Post-stop re-entry, research only (sgt.research.post_stop_reentry; prereg_post_stop_reentry_2026-12-07).

The candidate is judged on stops that keep squeezing as much as on stops that reverse; a decision never reads a bar
that had not finished; the re-entry's stop is never wider than the registered 20%; one attempt; abstentions say why."""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pandas as pd
import pytest

from sgt.research import post_stop_reentry as rr

ROOT = Path(__file__).resolve().parents[1]
T0 = pd.Timestamp("2026-03-02T15:00:00Z")                    # 10:00 ET, a Monday


def bars(rows, start=T0, skip=()):
    """rows: (open, high, low, close) per minute from ``start``; ``skip``: minute offsets with no bar (a halt)."""
    out = [{"ts": start + pd.Timedelta(minutes=k), "open": o, "high": h, "low": lo, "close": c, "volume": 1000.0,
            "segment": "rth"} for k, (o, h, lo, c) in enumerate(rows) if k not in skip]
    return pd.DataFrame(out)


FLAT = (10.0, 10.1, 9.9, 10.0)
STOP_BAR = (11.5, 12.3, 11.4, 12.2)                           # reaches 12.00 = 10 x 1.2; its low is 11.4
# parent short at 10.00 at T0; stop bar at minute 3


def squeeze_then_fail(after):
    return bars([FLAT, (10.0, 10.8, 10.0, 10.7), (10.7, 11.6, 10.6, 11.5), STOP_BAR, *after])


def test_no_parent_stop_is_no_setup():
    assert rr.find_setup(bars([FLAT] * 70), T0, 10.0).status == rr.NO_STOP
    late = bars([FLAT] * 61 + [STOP_BAR])                       # the level is reached after the parent's 60 minutes
    assert rr.find_setup(late, T0, 10.0).status == rr.NO_STOP


def test_a_stop_that_fails_at_once_is_a_setup_only_after_a_completed_bar_shows_it():
    b = squeeze_then_fail([(12.1, 12.2, 11.2, 11.3), (11.25, 11.3, 10.9, 11.0)] + [(11.0, 11.05, 10.4, 10.5)] * 70)
    s = rr.find_setup(b, T0, 10.0)
    assert s.status == rr.TRADE
    assert s.stop_ts == T0 + pd.Timedelta(minutes=3) and s.high == 12.3 and s.high_ts == s.stop_ts
    assert s.trigger_ts == T0 + pd.Timedelta(minutes=4)         # closed 11.3, below the stop bar's low 11.4
    assert s.entry_ts == T0 + pd.Timedelta(minutes=5) and s.entry == 11.25       # the NEXT bar's open, never the trigger's
    assert s.level == 12.3 and s.dist == pytest.approx(12.3 / 11.25 - 1)
    r = rr.score(b, s)
    assert r["exit"] == "time" and r["gross"] == pytest.approx((11.25 - 10.5) / 11.25)


def test_a_stock_that_keeps_squeezing_gives_no_trigger_and_no_second_loss():
    up = [(12.2 + 0.1 * k, 12.4 + 0.1 * k, 12.1 + 0.1 * k, 12.3 + 0.1 * k) for k in range(70)]
    s = rr.find_setup(squeeze_then_fail(up), T0, 10.0)
    assert s.status == rr.NO_TRIGGER and rr.score(squeeze_then_fail(up), s) is None


def test_a_pullback_that_triggers_and_then_squeezes_again_is_a_second_loss_at_its_own_level():
    again = [(12.1, 12.2, 11.2, 11.3), (11.3, 11.6, 11.2, 11.5), (11.5, 12.0, 11.4, 11.9), (11.9, 12.6, 11.8, 12.5)]
    b = squeeze_then_fail(again + [(12.5, 13.0, 12.4, 12.9)] * 60)
    s = rr.find_setup(b, T0, 10.0)
    r = rr.score(b, s)
    assert s.status == rr.TRADE and s.entry == 11.3 and s.level == 12.3
    assert r["exit"] == "stop" and r["cover"] == 12.3 and r["gross"] == pytest.approx(-(12.3 / 11.3 - 1))   # about -8.8%
    gap = squeeze_then_fail(again[:1] + [(11.3, 11.5, 11.2, 11.4), (13.0, 13.4, 12.9, 13.3)] + [(13.3, 13.4, 13.2, 13.3)] * 60)
    g = rr.score(gap, rr.find_setup(gap, T0, 10.0))
    assert g["cover"] == 13.0 and g["gross"] < -(12.3 / 11.3 - 1)                # a gap through the level costs more


def test_a_bar_that_makes_the_high_is_never_a_trigger_and_moves_the_invalidation():
    outside = (12.2, 12.5, 11.0, 11.1)                          # new high AND a close under the stop bar's low
    b = squeeze_then_fail([outside, (11.1, 11.2, 10.8, 10.9), (10.9, 10.95, 10.6, 10.7)] + [(10.7, 10.8, 10.6, 10.7)] * 70)
    s = rr.find_setup(b, T0, 10.0)
    assert s.high == 12.5 and s.high_ts == T0 + pd.Timedelta(minutes=4)
    assert s.trigger_ts == T0 + pd.Timedelta(minutes=5)         # 10.9 closes under the NEW high bar's low (11.0)
    assert s.status == rr.TRADE and s.entry == 10.9 and s.level == pytest.approx(min(12.5, 10.9 * 1.2))


def test_the_stop_of_the_re_entry_is_never_wider_than_the_registered_twenty_percent():
    b = squeeze_then_fail([(12.2, 14.0, 12.1, 12.2), (12.1, 12.2, 10.2, 10.3), (10.0, 10.1, 9.9, 10.0)] + [FLAT] * 70)
    s = rr.find_setup(b, T0, 10.0)
    assert s.high == 14.0 and s.entry == 10.0 and s.level == pytest.approx(12.0) and s.dist == pytest.approx(0.20)


def test_the_decision_never_reads_a_bar_that_had_not_finished():
    """Bars after the entry bar cannot change the setup; bars after the trigger cannot change the trigger."""
    head = [(12.1, 12.2, 11.2, 11.3), (11.25, 11.3, 10.9, 11.0)]
    a = rr.find_setup(squeeze_then_fail(head + [(11.0, 11.05, 10.4, 10.5)] * 70), T0, 10.0)
    z = rr.find_setup(squeeze_then_fail(head + [(11.0, 30.0, 10.4, 29.0)] * 70), T0, 10.0)
    assert a == z
    only = rr.find_setup(squeeze_then_fail(head), T0, 10.0)      # the record as it stood when the entry bar opened
    assert only == a
    cut = rr.find_setup(squeeze_then_fail(head[:1]), T0, 10.0)   # trigger bar complete, no next bar yet: no entry
    assert cut.status == rr.NO_ENTRY_BAR and cut.trigger_ts == a.trigger_ts


def test_abstentions_say_why():
    drift = [(12.2, 12.25, 12.0, 12.1)] * 80                    # never closes under the stop bar's low
    assert rr.find_setup(squeeze_then_fail(drift), T0, 10.0).status == rr.NO_TRIGGER
    late = [(12.2, 12.25, 12.0, 12.1)] * 60 + [(12.0, 12.1, 11.0, 11.1), (11.1, 11.2, 11.0, 11.1)]
    assert rr.find_setup(squeeze_then_fail(late), T0, 10.0).status == rr.NO_TRIGGER          # 61 minutes after the stop
    fail = [(12.1, 12.2, 11.2, 11.3), (11.25, 11.3, 10.9, 11.0)] + [(11.0, 11.05, 10.4, 10.5)] * 20
    halted = squeeze_then_fail([(12.2, 12.25, 12.0, 12.1)] * 8 + fail)
    halted = halted[~halted.ts.between(T0 + pd.Timedelta(minutes=5), T0 + pd.Timedelta(minutes=10))]
    assert rr.find_setup(halted, T0, 10.0).status == rr.GAP                                   # 7 minutes without a bar
    no_next = squeeze_then_fail(fail[:1] + [FLAT] * 0)
    assert rr.find_setup(no_next, T0, 10.0).status == rr.NO_ENTRY_BAR
    far = bars([FLAT, (10.0, 10.8, 10.0, 10.7), (10.7, 11.6, 10.6, 11.5), STOP_BAR, (12.1, 12.2, 11.2, 11.3)]
               + [(11.2, 11.3, 11.1, 11.2)] * 3, skip=(5, 6, 7, 8, 9, 10))
    assert rr.find_setup(far, T0, 10.0).status == rr.NO_ENTRY_BAR
    above = squeeze_then_fail([(12.1, 12.2, 11.2, 11.3), (12.4, 12.6, 12.3, 12.5)] + [FLAT] * 5)
    assert rr.find_setup(above, T0, 10.0).status == rr.ABOVE
    close_ = squeeze_then_fail([(12.25, 12.29, 11.39, 11.395), (11.9, 11.95, 11.8, 11.85)] + [FLAT] * 5)
    s = rr.find_setup(close_, T0, 10.0)
    assert s.status == rr.TOO_CLOSE and s.dist == pytest.approx(12.3 / 11.9 - 1) and s.dist < rr.MIN_DIST
    late_day = pd.Timestamp("2026-03-02T20:40:00Z")              # 15:40 ET: the entry bar would be 15:45
    eod = bars([FLAT, (10.0, 10.8, 10.0, 10.7), (10.7, 11.6, 10.6, 11.5), STOP_BAR, (12.1, 12.2, 11.2, 11.3),
                (11.25, 11.3, 10.9, 11.0)] + [FLAT] * 10, start=late_day)
    assert rr.find_setup(eod, late_day, 10.0).status == rr.HOURS
    cheap = [(o / 10, h / 10, lo / 10, c / 10) for o, h, lo, c in
             [FLAT, (10.0, 10.8, 10.0, 10.7), (10.7, 11.6, 10.6, 11.5), STOP_BAR, (12.1, 12.2, 11.2, 11.3), (9.9, 9.95, 9.5, 9.6)]]
    assert rr.find_setup(bars(cheap + [(0.96, 0.97, 0.95, 0.96)] * 5), T0, 1.0).status == rr.BAND   # 0.99 at the entry


def test_the_population_is_described_both_ways_before_any_result():
    fell = squeeze_then_fail([(12.1, 12.2, 11.2, 11.3)] + [(11.0, 11.1, 9.8, 9.9)] * 10)
    ran = squeeze_then_fail([(12.3, 14.5, 12.2, 14.4)] * 10)
    both = squeeze_then_fail([(12.3, 14.5, 12.2, 14.4)] * 5 + [(11.0, 11.1, 9.8, 9.9)] * 5)
    quiet = squeeze_then_fail([(12.1, 12.2, 11.9, 12.0)] * 10)
    assert [rr.path_class(x, T0, 10.0) for x in (fell, ran, both, quiet)] == ["reversed", "kept squeezing", "both", "neither"]
    assert rr.path_class(bars([FLAT] * 70), T0, 10.0) is None


def test_the_research_module_is_isolated_from_the_books():
    src = (ROOT / "src/sgt/research/post_stop_reentry.py").read_text()
    assert "sgt.fast" not in src.split('"""', 2)[2] and "sgt.ops" not in src       # imports nothing of the live books
    used = [p for d in ("src/sgt/fast", "src/sgt/ops", "src/sgt/live") for p in (ROOT / d).rglob("*.py")
            if "post_stop_reentry" in p.read_text()]
    assert used == [] and rr.MAX_ATTEMPTS == 1 and rr.STOP == 0.20


def test_the_study_refuses_to_score_before_the_registration_is_approved():
    out = subprocess.run([sys.executable, str(ROOT / "scripts/post_stop_reentry_study.py"), "dev"], cwd=ROOT,
                         capture_output=True, text=True, timeout=120)
    assert out.returncode == 2 and "NOT RUN" in out.stdout and "approved" in out.stdout


def _study():
    sys.path.insert(0, str(ROOT / "scripts"))
    import post_stop_reentry_study as st
    return st


def _events(nets, exits=None, parent=-0.212):
    days = pd.date_range("2025-03-03", periods=len(nets), freq="B")
    return pd.DataFrame({"symbol": [f"S{k}" for k in range(len(nets))], "session": days.strftime("%Y-%m-%d"),
                         "status": rr.TRADE, "entry_ts": days, "net": nets, "gross": [x + 0.012 for x in nets],
                         "exit": exits or ["time"] * len(nets), "parent_net": parent, "path": "reversed"})


def test_the_gate_counts_every_stop_and_the_cost_of_a_second_loss():
    st = _study()
    good = _events([0.03, 0.05] * 60)
    extra = pd.DataFrame({"symbol": ["A", "B"], "session": ["2025-03-03", "2025-03-04"], "status": [rr.NO_TRIGGER, rr.GAP],
                          "parent_net": -0.212, "path": "kept squeezing"})
    res = st.evaluate(pd.concat([good, extra], ignore_index=True), st.MIN_N)
    assert res["pass"] and res["verdict"] == "PASS" and res["n"] == 120 and res["parent_stops"] == 122
    assert res["by_status"][rr.NO_TRIGGER] == 1 and res["by_path"]["kept squeezing"] == {"stops": 2, "re_entries": 0, "mean_net": None}
    assert res["stock_day_parent_plus_reentry"] == pytest.approx(-0.212 + 0.04)      # the first loss is never netted away
    assert st.evaluate(_events([0.03, 0.05] * 20), st.MIN_N)["verdict"] == "INSUFFICIENT DATA"
    tail = _events([0.06] * 117 + [-0.40] * 3, ["time"] * 117 + ["stop"] * 3)         # a good average, a gap-sized tail
    r = st.evaluate(tail, st.MIN_N)
    assert r["mean"] > 0 and r["p01"] < st.P01_FLOOR and not r["pass"] and r["second_stops"] == 3
    assert r["mean_when_stopped_again"] == pytest.approx(-0.40)
    assert st.evaluate(_events([-0.02, 0.01] * 60), st.MIN_N)["verdict"] == "FAIL"


def test_the_minimum_distance_is_a_parameter_only_for_the_sensitivity_table():
    close_ = squeeze_then_fail([(12.25, 12.29, 11.39, 11.395), (11.9, 11.95, 11.8, 11.85)] + [FLAT] * 5)
    assert rr.find_setup(close_, T0, 10.0).status == rr.TOO_CLOSE                # 3.4% from its invalidation
    assert rr.find_setup(close_, T0, 10.0, min_dist=0.03).status == rr.TRADE
    assert _study().SENSITIVITY == (0.03, 0.08) and rr.MIN_DIST == 0.05
