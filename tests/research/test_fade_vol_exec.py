"""prereg_fade_vol_executable_2026-12-16: the weight, the statistic, the outcome table, the bootstrap and the
run-once guard (no network, no real data)."""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
import fade_vol_exec_study as st  # noqa: E402


def test_weight_is_the_registered_vol_up_weight_and_unknown_is_the_live_rule():
    w = st.weights(np.array([st.M, st.M / 4, st.M * 5, np.nan, 0.0, st.M * 1.5]))
    assert w.tolist() == pytest.approx([1.0, 0.5, 2.0, 1.0, 1.0, 1.5])


def test_groups_use_the_registered_constants_and_keep_unknown_apart():
    g = st.group(np.array([st.CALM - 1e-9, st.CALM, st.M - 1e-9, st.M, np.nan, -1.0]))
    assert g.tolist() == ["under CALM", "CALM to under M", "CALM to under M", "M and above", "unknown", "unknown"]


def test_statistic_is_return_per_dollar_minus_equal_size():
    net, w = np.array([0.10, -0.10]), np.array([2.0, 0.5])
    assert st.d_stat(net, w) == pytest.approx((0.2 - 0.05) / 2.5 - 0.0)
    assert st.d_stat(net, np.ones(2)) == pytest.approx(0.0)          # equal weights: no difference by construction
    assert st.d_stat(np.array([]), np.array([])) is None


def test_calm_skip_keeps_unknown_sigma_and_drops_only_the_calm():
    net = np.array([-0.05, 0.03, 0.01])
    sg = np.array([st.CALM / 2, st.M, np.nan])
    assert st.calm_skip(net, sg) == pytest.approx(np.mean([0.03, 0.01]) - net.mean())


@pytest.mark.parametrize("n, ci, want", [
    (299, (0.01, 0.02), "TOO FEW"),
    (300, (0.001, 0.02), "HOLDS OUTSIDE THE PRICE TEST"),
    (300, (-0.001, 0.02), "NOT SHOWN"),
    (300, (0.0, 0.02), "NOT SHOWN"),
    (300, (-0.02, -0.001), "REVERSED"),
])
def test_outcome_table(n, ci, want):
    assert st.outcome(n, list(ci)) == want


def frame(effect_unflagged: float, effect_flagged: float, seed: int = 3) -> pd.DataFrame:
    """400 sessions x 4 events: a jumpy and a calm event in each flag group; net = effect when jumpy, -effect when calm."""
    rng = np.random.default_rng(seed)
    rows = []
    for i in range(400):
        for flag, eff in ((False, effect_unflagged), (True, effect_flagged)):
            for sg, sign in ((st.M * 2, 1.0), (st.M / 2, -1.0)):
                rows.append({"session": f"s{i:03d}", "flag": flag, "sigma": sg, "net": sign * eff + rng.normal(0, 0.01)})
    return pd.DataFrame(rows)


def test_an_effect_only_in_flagged_stocks_is_not_reported_as_holding_outside():
    r = st.evaluate(frame(0.0, 0.05))
    assert r["outcome"] == "NOT SHOWN"
    assert r["d_flagged_ci"][0] > 0 and r["d_diff_ci"][1] < 0
    assert r["unflagged"]["n"] == 800 and r["flagged"]["n"] == 800 and r["unflagged"]["sigma_known"] == 800


def test_an_effect_in_unflagged_stocks_holds_and_a_reversed_one_is_named():
    assert st.evaluate(frame(0.05, 0.0))["outcome"] == "HOLDS OUTSIDE THE PRICE TEST"
    assert st.evaluate(frame(-0.05, 0.05))["outcome"] == "REVERSED"


def test_the_table_counts_every_event_once_and_marks_stops():
    f = frame(0.05, 0.0)
    f.loc[0, "net"] = -0.2175
    r = st.evaluate(f)
    assert sum(x["n"] for x in r["table"]) == len(f)
    top = next(x for x in r["table"] if x["flag"] is False and x["sigma"] == "M and above")
    assert top["n"] == 400 and top["stopped"] == pytest.approx(1 / 400)


def test_the_study_runs_once(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(st, "OUT", tmp_path)
    (tmp_path / "result.json").write_text("{}")
    assert st.main() == 1
    assert "already run" in capsys.readouterr().out


def test_load_refuses_held_out_sessions_and_never_guesses_a_flag(tmp_path, monkeypatch):
    src = tmp_path / "events.csv"
    pd.DataFrame({"symbol": ["A", "B", "C"], "session": ["2026-03-02", "2026-03-02", "2026-03-03"],
                  "posted_at": ["x", "y", "z"], "net": [0.01, 0.02, 0.03], "flag": [True, None, False]}).to_csv(src, index=False)
    ent = tmp_path / "entries.csv"
    pd.DataFrame({"symbol": ["A", "C"], "session": ["2026-03-02", "2026-03-03"],
                  "entry_ts": ["2026-03-02 15:00:00+00:00", "2026-03-03 15:00:00+00:00"]}).to_csv(ent, index=False)
    monkeypatch.setattr(st, "SRC", src)
    monkeypatch.setattr(st, "ENTRIES", ent)
    monkeypatch.setattr(st, "sigma", lambda store, sym, ses, ts: 0.03)
    ev, unknown = st.load(store=None)
    assert unknown == 1 and ev.symbol.tolist() == ["A", "C"] and ev.flag.tolist() == [True, False]
    bad = pd.read_csv(src)
    bad.loc[0, "session"] = "2026-07-01"
    bad.to_csv(src, index=False)
    with pytest.raises(AssertionError):
        st.load(store=None)
