"""The integrity check of the post-stop re-entry's corrected table (owner 2026-12-08): a join of two saved files and
arithmetic, never a second evaluation; the run's files and an earlier check are never written over."""
from __future__ import annotations

import ast
import json
import sys
from pathlib import Path

import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import post_stop_reentry_check as ck  # noqa: E402

C = 0.01                                    # estimated round-trip spread of every row


def frames():
    """Four parents: A unstopped (+8% before costs), B stopped and re-entered (re-entry stopped again), C stopped and
    re-entered (re-entry +10%), D stopped through a gap (-25%), no re-entry. The saved ``parent_net`` is the run's
    defect: the BUY side's return less costs."""
    reg = {"A": 0.08, "B": -0.20, "C": -0.20, "D": -0.25}
    events = pd.DataFrame({
        "symbol": list(reg), "session": ["2026-01-05"] * 4, "cost_rt": [C] * 4,
        "parent_net": [-0.08 - C - ck.LOCATE, 0.30 - C - ck.LOCATE, -0.05 - C - ck.LOCATE, 0.40 - C - ck.LOCATE],
        "status": ["no parent stop", "trade", "trade", "abstain: invalidation closer than 5%"],
        "exit": [None, "stop", "time", None], "gross": [None, -0.20, 0.10, None],
        "net": [None, -0.20 - C - ck.LOCATE, 0.10 - C - ck.LOCATE, None]})
    registered = pd.DataFrame({"symbol": list(reg), "session": ["2026-01-05"] * 4,
                               "net": [v - C - ck.LOCATE for v in reg.values()]})
    return events, registered


def test_the_table_uses_the_registered_stopped_result_one_size_and_both_cost_charges():
    e, r = frames()
    out = ck.check(e, r)
    k = C + ck.LOCATE
    t = out["table"]
    assert out["inputs"] == {"parents": 4, "stopped": 3, "re_entered": 2}
    assert out["stopped_parents_are_stop_results"] == {
        "at_the_stop_exactly_before_costs": 2, "worse_than_the_stop_before_costs": 1, "better_than_the_stop_before_costs": 0,
        "worst_before_costs": pytest.approx(-0.25), "unstopped_parents_at_or_below_the_stop": 0}
    assert out["costs"]["re_entry_net_is_gross_less_spread_less_locate"] is True
    assert t["existing_mean_per_parent"] == pytest.approx((0.08 - 0.20 - 0.20 - 0.25) / 4 - k)
    assert t["added_per_parent"] == pytest.approx((-0.20 - k + 0.10 - k) / 4)           # an abstention adds zero
    assert t["stock_day_tail_with_reentry"]["worst"] == pytest.approx(-0.40 - 2 * k)    # two stops, costs twice
    assert t["stock_day_tail_existing"]["worst"] == pytest.approx(-0.25 - k)
    assert t["stock_days_worse_than_minus_30pct"] == {"existing": 0, "with_reentry": 1}
    assert t["re_entered_stock_days"]["stopped_twice"] == 1
    assert t["re_entered_stock_days"]["stopped_twice_combined_mean"] == pytest.approx(-0.40 - 2 * k)
    side = out["what_the_run_saved_as_the_parent_result"]
    assert side["equal_to_the_registered_result"] == 0 and (side["opposite_sign"], side["same_sign"]) == (1, 0)


def test_a_broken_input_stops_the_check_instead_of_producing_a_table():
    e, r = frames()
    with pytest.raises(ValueError, match="twice"):
        ck.check(pd.concat([e, e.iloc[:1]]), r)
    with pytest.raises(ValueError, match="no registered result"):
        ck.check(e, r.iloc[1:])
    with pytest.raises(ValueError, match="carries a re-entry result"):
        ck.check(e.assign(net=e.net.fillna(0.01)), r)


def test_the_run_files_are_never_written_and_an_earlier_check_is_never_overwritten(tmp_path):
    e, r = frames()
    run, reg = tmp_path / "run", tmp_path / "registered.csv"
    run.mkdir()
    e.to_csv(run / "dev_events.csv", index=False)
    r.to_csv(reg, index=False)
    (run / "dev.json").write_text('{"verdict": "FAIL"}')
    table = ck.check(e, r)["table"]
    (run / "dev_correction.json").write_text(json.dumps({**table, "what": "correction beside dev.json"}))
    before = {p.name: p.read_bytes() for p in run.iterdir()}
    assert ck.main(run, reg) == 0
    out = json.loads((run / "dev_correction_check.json").read_text())
    assert out["differs_from_dev_correction_json"] == [] and set(out["sha256"]) == {
        "dev.json", "dev_events.csv", "dev_correction.json", "registered_results"}
    assert {p.name: p.read_bytes() for p in run.iterdir() if p.name in before} == before        # originals untouched
    first = (run / "dev_correction_check.json").read_bytes()
    assert ck.main(run, reg) == 0 and (run / "dev_correction_check.json").read_bytes() == first  # the same again
    (run / "dev_correction.json").write_text(json.dumps({**table, "existing_mean_per_parent": 0.5}))
    assert ck.main(run, reg) == 1 and (run / "dev_correction_check.json").read_bytes() == first  # differs: left alone


def test_a_figure_the_correction_file_states_differently_is_named():
    e, r = frames()
    t = ck.check(e, r)["table"]
    assert ck.agrees(t, json.loads(json.dumps(t))) == []
    wrong = json.loads(json.dumps(t))
    wrong["stock_day_tail_with_reentry"]["q01"] += 0.01
    assert ck.agrees(t, wrong) == ["stock_day_tail_with_reentry.q01"]


def test_the_check_cannot_score_the_candidate():
    """A reporting correction, not an evaluation: the script imports no bar store, no study module and nothing of
    ``sgt``, so it has no way to read a price or evaluate a trigger."""
    tree = ast.parse(Path(ck.__file__).read_text())
    names = {a.name for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names} | \
            {n.module for n in ast.walk(tree) if isinstance(n, ast.ImportFrom)}
    assert names == {"__future__", "hashlib", "json", "sys", "pathlib", "numpy", "pandas"}
