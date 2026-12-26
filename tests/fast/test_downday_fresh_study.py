"""scripts/downday_fresh_study.py: the two registered tests on SYNTHETIC calls (no model is run, no real row read)."""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
import downday_fresh_study as s  # noqa: E402

DAYS = [d.strftime("%Y-%m-%d") for d in pd.bdate_range("2022-01-03", periods=600)]
WINDOW = (DAYS[0], DAYS[-1])


def table(call_ret: float, dip_ret: float, names: int = 60, calls_a_day: int = 4) -> pd.DataFrame:
    rows = []
    for i, day in enumerate(DAYS):
        wig = 0.001 * ((i % 5) - 2)
        for k in range(names):
            sym = f"N{k:02d}"
            if (k + i) % names < calls_a_day:
                rows.append((day, sym, call_ret + wig, 1, -0.02))            # a down-day call
            elif k % 3 == 0:
                rows.append((day, sym, dip_ret + wig, 0, -0.02))             # a plain dip
            elif k % 3 == 1:
                rows.append((day, sym, 0.03, 1, 0.005))                      # a call on another day: never counted
            else:
                rows.append((day, sym, 0.0, 0, 0.0))
    return pd.DataFrame(rows, columns=s.COLS)


def test_pass_needs_the_calls_to_pay_and_to_beat_the_plain_dip_of_the_same_day():
    r = s.evaluate(table(0.006, 0.002), WINDOW)
    assert r["verdict"] == "PASS" and r["down_day_calls"]["n"] == 2400 and r["down_day_calls"]["names"] == 60
    assert r["T1"]["mean"] == pytest.approx(0.006 - s.COST) and r["T2"]["mean"] == pytest.approx(0.004)
    assert r["calls_on_other_days"]["mean"] == pytest.approx(0.03) and r["plain_dips"]["mean"] == pytest.approx(0.002)


def test_a_dip_that_bounces_as_much_fails_the_model():
    r = s.evaluate(table(0.006, 0.006), WINDOW)
    assert r["verdict"] == "FAIL" and r["T1"]["ok"] and not r["T2"]["ok"]


def test_cost_and_halves_are_part_of_t1():
    assert s.evaluate(table(0.0003, -0.002), WINDOW)["verdict"] == "FAIL"           # gross above 0, net of 4 bp below
    t = table(0.006, 0.002)
    late = (t.session >= s.SPLIT) & (t.position > 0) & (t.move < s.DOWN)
    t.loc[late, "label"] = -0.001
    early = (t.session < s.SPLIT) & (t.position > 0) & (t.move < s.DOWN)
    t.loc[early, "label"] = 0.05
    r = s.evaluate(t, WINDOW)
    assert r["T1"]["halves"][0] > 0 > r["T1"]["halves"][1] and not r["T1"]["ok"]


def test_too_few_calls_or_names_is_no_verdict_and_the_threshold_is_strict():
    assert s.evaluate(table(0.006, 0.002, calls_a_day=3), WINDOW)["verdict"].startswith("NO VERDICT")
    assert s.evaluate(table(0.006, 0.002, names=59), WINDOW)["verdict"].startswith("NO VERDICT")
    t = table(0.006, 0.002)
    t["move"] = t.move.where(t.move != -0.02, -0.01)                                 # exactly -1% is not "below -1%"
    assert s.evaluate(t, WINDOW)["down_day_calls"]["n"] == 0


def test_rows_outside_the_window_or_without_a_move_are_not_read():
    t = table(0.006, 0.002)
    r = s.evaluate(t, (DAYS[0], DAYS[299]))
    assert r["down_day_calls"]["n"] == 1200
    t.loc[t.session == DAYS[0], "move"] = np.nan
    assert s.evaluate(t, WINDOW)["down_day_calls"]["n"] == 2396


def test_a_second_run_is_refused(tmp_path, monkeypatch):
    monkeypatch.setattr(s, "OUT", tmp_path)
    (tmp_path / "result.json").write_text("{}")
    assert s.main([]) == 2 and (tmp_path / "result.json").read_text() == "{}"
