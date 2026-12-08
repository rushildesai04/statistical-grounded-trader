"""Post-stop re-entry, research only (sgt.research.post_stop_reentry; prereg_post_stop_reentry_2026-12-07).

The candidate is judged on stops that keep squeezing as much as on stops that reverse; a decision never reads a bar
that had not finished; the re-entry's stop is never wider than the registered 20%; one attempt; abstentions say why."""
from __future__ import annotations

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


def test_the_study_refuses_to_score_before_the_registration_is_approved(tmp_path, monkeypatch, capsys):
    """On copies only: this test never starts the real command (2026-12-07: once the registration carried the
    approval line, a test that ran the real ``dev`` would have been a second scoring run)."""
    st = _study()

    def never():
        raise AssertionError("the population was read: scoring would have started")

    reg = tmp_path / "prereg.md"
    reg.write_text("STATUS: amendment 1 below is FROZEN\nnot yet: STATUS: APPROVED BY THE OWNER\n")
    monkeypatch.setattr(st, "PREREG", reg)
    monkeypatch.setattr(st, "OUT", tmp_path / "out")
    monkeypatch.setattr(st, "parents", never)
    assert st.cmd_dev() == 2
    said = capsys.readouterr().out
    assert "NOT RUN" in said and "approved" in said
    # approved, and already run once: refused again, nothing read
    reg.write_text("STATUS: APPROVED BY THE OWNER 2026-12-07 for one run\n")
    (tmp_path / "out").mkdir()
    (tmp_path / "out" / "dev.json").write_text("{}")
    assert st.cmd_dev() == 2
    said = capsys.readouterr().out
    assert "NOT RUN" in said and "already run once" in said and (tmp_path / "out" / "dev.json").read_text() == "{}"


def _study():
    sys.path.insert(0, str(ROOT / "scripts"))
    import post_stop_reentry_study as st
    return st


def _frame(nets, exits=None, parent=-0.212, start="2025-03-03", extra_parents=0, symbols=None):
    """One row per parent: ``len(nets)`` stopped parents that re-entered, plus ``extra_parents`` that never stopped."""
    days = pd.date_range(start, periods=len(nets), freq="B")
    t = pd.DataFrame({"symbol": symbols or [f"S{k}" for k in range(len(nets))], "session": days.strftime("%Y-%m-%d"),
                      "status": rr.TRADE, "entry_ts": days, "net": nets, "gross": [x + 0.012 for x in nets],
                      "net_stress": [x - 0.004 for x in nets], "exit": exits or ["time"] * len(nets),
                      "parent_net": parent, "parent_min": 10.0, "re_min": 30.0, "path": "reversed"})
    calm = pd.DataFrame({"symbol": [f"C{k}" for k in range(extra_parents)], "session": "2025-03-03", "status": rr.NO_STOP,
                         "parent_net": 0.03, "parent_min": 60.0})
    return pd.concat([t, calm], ignore_index=True)


def test_the_read_is_the_strategy_with_and_without_the_re_entry_and_counts_every_stop():
    st = _study()
    # from 2025-07-01 the 120 entries fall on both sides of the fixed day (an empty half fails the gate)
    t = pd.concat([_frame([0.03, 0.05] * 60, start="2025-07-01", extra_parents=300),
                   pd.DataFrame({"symbol": ["A", "B"], "session": ["2025-03-03", "2025-03-04"], "status": [rr.NO_TRIGGER, rr.GAP],
                                 "parent_net": -0.212, "parent_min": 5.0, "path": "kept squeezing"})], ignore_index=True)
    res = st.evaluate(t)
    a = res["attrition"]
    assert (a["parents"], a["parent_stops"], a["bars_missing"], a["unbroken_bars"], a["no_trigger"], a["triggers"],
            a["entries"]) == (422, 122, 1, 121, 1, 120, 120)
    assert a["unbroken_bars"] == a["parent_stops"] - a["bars_missing"] and a["triggers"] == a["entries"] + sum(a["after_trigger"].values())
    s = res["strategy"]
    assert s["added_per_parent"] == pytest.approx(120 * 0.04 / 422) and s["added_total_in_positions"] == pytest.approx(4.8)
    assert s["added_per_stopped_parent_abstentions_as_zero"] == pytest.approx(120 * 0.04 / 122)       # abstentions are zeros
    assert s["stopped_parents_mean"]["existing"] == pytest.approx(-0.212)                               # the first loss stays
    assert s["with_reentry_mean_per_parent"] == pytest.approx(s["existing_mean_per_parent"] + s["added_per_parent"])
    assert res["by_path"]["kept squeezing"] == {"stops": 2, "re_entries": 0, "mean_net": None, "stopped_again": 0}
    assert res["capital"]["added_position_minutes"] == 120 * 30.0 and res["capital"]["added_share"] == pytest.approx(3600 / (1200 + 18000 + 10))
    assert res["pass"] and res["verdict"] == "PASS" and all(res["gates"].values())
    assert st.evaluate(_frame([0.03, 0.05] * 20, extra_parents=50))["verdict"] == "INSUFFICIENT DATA"
    assert st.evaluate(_frame([-0.02, 0.01] * 60, extra_parents=50))["verdict"] == "FAIL"


def test_a_positive_average_does_not_hide_a_worse_stock_day_tail():
    """117 good re-entries and 12 second stops through a gap: the average is positive, the stock-day tail is not."""
    st = _study()
    nets, exits = [0.08] * 117 + [-0.30] * 12, ["time"] * 117 + ["stop"] * 12
    res = st.evaluate(_frame(nets, exits, extra_parents=600))
    assert res["reentry"]["mean"] > 0 and res["reentry"]["stopped_again"] == {"n": 12, "mean": pytest.approx(-0.30)}
    base, plus = res["strategy"]["stock_day_tail_existing"], res["strategy"]["stock_day_tail_with_reentry"]
    assert base["q01"] == pytest.approx(-0.212) and plus["q01"] == pytest.approx(-0.512)
    assert not res["gates"]["stock_day_q01_within_5_points"] and not res["gates"]["reentry_q01_not_below_floor"]
    assert not res["pass"] and res["strategy"]["stock_days_worse_than_minus_30pct"] == {"existing": 0, "with_reentry": 12}


def test_the_tail_measures_are_what_the_registration_says():
    st = _study()
    v = [-0.50, -0.30] + [0.01] * 98
    t = st.tail(v)
    assert t["worst"] == -0.50 and t["es05_n"] == 5 and t["es05"] == pytest.approx((-0.50 - 0.30 + 0.03) / 5)
    assert t["q01"] == pytest.approx(-0.30 + 0.01 * (-0.20))          # linear between the worst and the second worst: rank 0.99
    assert st.tail([-0.1])["es05_n"] == 1


def test_the_halves_are_fixed_days_and_never_made_from_the_results():
    st = _study()
    late = st.evaluate(_frame([0.03, 0.05] * 60, start="2025-10-01", extra_parents=10))
    h = late["reentry"]["halves"]
    assert h["before 2025-10-01"]["n"] == 0 and h["from 2025-10-01"]["n"] == 120
    assert not late["gates"]["both_fixed_halves_positive"] and not late["pass"]      # an empty half is not a positive half
    early = st.evaluate(_frame([0.03, 0.05] * 60, start="2024-01-02", extra_parents=10))    # the second half empty (check of 2026-12-07)
    assert early["reentry"]["halves"]["from 2025-10-01"]["n"] == 0
    assert not early["gates"]["both_fixed_halves_positive"] and not early["pass"]
    # 170 business days from 2025-03-03: 152 fall before 2025-10-01, 18 from it
    split = st.evaluate(_frame([0.05] * 152 + [-0.01] * 18, start="2025-03-03", extra_parents=10))["reentry"]["halves"]
    assert (split["before 2025-10-01"]["n"], split["from 2025-10-01"]["n"]) == (152, 18)
    assert split["before 2025-10-01"]["mean"] == pytest.approx(0.05) and split["from 2025-10-01"]["mean"] == pytest.approx(-0.01)


def test_the_bound_counts_repeated_symbols_and_shared_sessions():
    """The same results are less certain when they sit on few symbols: the gate takes the lower of the two bounds."""
    st = _study()
    nets = [0.30] * 20 + [-0.02] * 100
    spread = st.evaluate(_frame(nets, extra_parents=10))["reentry"]
    one = st.evaluate(_frame(nets, extra_parents=10, symbols=["HOT"] * 20 + [f"S{k}" for k in range(100)]))["reentry"]
    assert one["lower95_by_symbol"] < spread["lower95_by_symbol"] and one["max_per_symbol"] == 20
    assert one["lower95"] == min(one["lower95_by_session"], one["lower95_by_symbol"]) == one["lower95_by_symbol"]


def test_no_re_entry_is_decided_before_the_stop_bar_is_complete():
    """Random paths: whenever there is a setup, its trigger bar starts after the stop bar, the decision is the end of
    the trigger bar, and the entry bar starts at or after the decision."""
    import random

    rnd, seen = random.Random(7), 0
    for _ in range(300):
        px, rows = 10.0, []
        for _k in range(90):
            o = px
            c = max(0.5, o * (1 + rnd.uniform(-0.06, 0.07)))
            rows.append((o, max(o, c) * (1 + rnd.uniform(0, 0.03)), min(o, c) * (1 - rnd.uniform(0, 0.03)), c))
            px = c
        s = rr.find_setup(bars(rows), T0, 10.0)
        if s.trigger_ts is None:
            continue
        seen += 1
        assert s.trigger_ts >= s.stop_ts + pd.Timedelta(minutes=1) and s.decided_ts == s.trigger_ts + pd.Timedelta(minutes=1)
        assert s.high_ts >= s.stop_ts and s.high_ts < s.trigger_ts
        if s.entry_ts is not None:
            assert s.entry_ts >= s.decided_ts
        if s.status == rr.TRADE:
            assert s.entry < s.level <= s.entry * (1 + rr.STOP) + 1e-9 and s.dist >= rr.MIN_DIST - 1e-9
    assert seen > 50


def test_there_is_no_held_out_command_and_nothing_after_training_is_read():
    st = _study()
    src = (ROOT / "scripts/post_stop_reentry_study.py").read_text()
    assert 'choices=("counts", "dev")' in src and "def cmd_holdout" not in src and st.TRAIN_END == "2026-07-01"
    assert st.HALF == "2025-10-01" and (st.Q, st.REENTRY_Q_FLOOR, st.STOCK_DAY_Q_SLACK, st.MIN_N) == (0.01, -0.27, 0.05, 100)


def test_the_minimum_distance_is_a_parameter_only_for_the_sensitivity_table():
    close_ = squeeze_then_fail([(12.25, 12.29, 11.39, 11.395), (11.9, 11.95, 11.8, 11.85)] + [FLAT] * 5)
    assert rr.find_setup(close_, T0, 10.0).status == rr.TOO_CLOSE                # 3.4% from its invalidation
    assert rr.find_setup(close_, T0, 10.0, min_dist=0.03).status == rr.TRADE
    assert _study().SENSITIVITY == (0.03, 0.08) and rr.MIN_DIST == 0.05


def test_a_parent_without_bars_stays_in_every_per_parent_figure():
    """Check of 2026-12-07: the registration divides by every parent; a parent whose bars are missing is not dropped."""
    st = _study()
    t = _frame([0.03, 0.05] * 60, extra_parents=300)
    lost = pd.DataFrame({"symbol": ["N1", "N2"], "session": "2025-03-05", "status": "no bars", "parent_net": -0.10})
    res = st.evaluate(pd.concat([t, lost], ignore_index=True))
    a, s = res["attrition"], res["strategy"]
    assert a["parents"] == 422 and a["parents_without_bars"] == 2 and a["parent_stops"] == 120
    assert s["parents"] == 422 and s["added_per_parent"] == pytest.approx(120 * 0.04 / 422)
    assert s["existing_mean_per_parent"] == pytest.approx((120 * -0.212 + 300 * 0.03 + 2 * -0.10) / 422)
    assert s["added_per_stopped_parent_abstentions_as_zero"] == pytest.approx(0.04)      # the two are not stops


def test_the_parent_result_is_the_registered_one_with_its_stop(monkeypatch):
    """Found after the single run of 2026-12-07: the existing strategy's figure was read from the 60-minute result
    without the stop. A stopped fade that later fell must count as its registered loss, never as a gain."""
    st = _study()
    import sgt.intraday.store as store

    class NoBars:
        def __init__(self, *a, **k): pass
        def read_frame(self, *a, **k): return None

    monkeypatch.setattr(store, "ParquetBarStore", NoBars)
    p = pd.DataFrame({"symbol": ["CRNC"], "session": ["2025-01-03"], "entry_ts": ["2025-01-03 14:34:00+00:00"], "entry": [11.06],
                      "cost_rt": [0.0077004], "gross_60": [0.2407], "net": [-0.2127004]})
    t = st.build(p, with_results=True)
    assert t.parent_net.iloc[0] == pytest.approx(-0.2127004)
