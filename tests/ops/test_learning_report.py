from __future__ import annotations

import sys
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
import learning_report as lr  # noqa: E402


def write(root: Path, d: str, t: pd.DataFrame) -> None:
    (root / d).mkdir(parents=True)
    t.to_csv(root / d / "shadow.csv", index=False)


def test_scores_column_and_sizing_challengers_and_marks_decision_status(tmp_path):
    n = 320
    sess = [f"2026-11-{1 + i // 10:02d}" for i in range(n)]
    write(tmp_path, "fade_exits", pd.DataFrame({"session": sess, "net_champion": [0.01] * n,
                                                "net_X-EMA": [0.03] * n, "net_X-TGT": [-0.01] * n}))
    write(tmp_path, "fade_tod", pd.DataFrame({"session": sess[:40], "net": [0.02] * 40, "w": [1.5] * 40}))
    rows = {r["challenger"]: r for r in lr.build(tmp_path)}
    assert rows["X-EMA"]["status"].startswith("READY: beats") and rows["X-EMA"]["diff"] > 0
    assert rows["X-TGT"]["status"].startswith("READY: worse")
    assert rows["tod sizing"]["status"] == "collecting 40/300" and rows["tod sizing"]["chal"] == 0.03
    line = lr.summary_line(list(rows.values()))
    assert line.startswith("learning: 320/300") and "READY to promote: X-EMA" in line
    md = lr.markdown(list(rows.values()), datetime(2026, 11, 6, tzinfo=timezone.utc))
    assert md.count("\n| ") == 4 and "prereg_fade_exits_2026-11-05" in md


def test_missing_or_empty_shadows_are_skipped(tmp_path):
    assert lr.build(tmp_path) == [] and lr.summary_line([]) is None
    write(tmp_path, "fade_brain", pd.DataFrame({"session": [], "net": [], "w": []}))
    assert lr.build(tmp_path) == []


def _sized(n: int, w: list[float], net: list[float]) -> pd.DataFrame:
    return pd.DataFrame({"session": [f"2026-11-{1 + i // 10:02d}" for i in range(n)], "net": net, "w": w})


def test_registered_mean_size_range_is_pinned_to_the_three_registrations_that_name_one():
    # prereg_fade_tod / _confsize / _pricesize 2026-11-06: "... AND the forward mean weight is within 0.9-1.1"
    ranged = {s.dir: s.mean_w for s in lr.SOURCES if s.mean_w is not None}
    assert ranged == {"fade_tod": (0.9, 1.1), "fade_confsize": (0.9, 1.1), "fade_pricesize": (0.9, 1.1)}


def test_a_sizing_bound_that_passes_on_more_exposure_is_not_a_recommendation(tmp_path):
    n = 320
    write(tmp_path, "fade_tod", _sized(n, [1.5] * n, [0.02] * n))             # every trade larger: leverage, no selection
    rows = {r["challenger"]: r for r in lr.build(tmp_path)}
    r = rows["tod sizing"]
    assert r["lower"] > 0 and r["mean_w"] == 1.5 and r["mean_w_range"] == [0.9, 1.1]
    assert r["status"] == "READY: not a recommendation (mean size 1.500x, registered 0.90-1.10)"
    assert not r["status"].startswith("READY: beats") and len(r["status"]) <= 80      # the page's chip and its 80 chars
    line = lr.summary_line(list(rows.values()))
    assert "READY to promote" not in line
    assert "| 1.500x [0.90-1.10] |" in lr.markdown(list(rows.values()), datetime(2026, 12, 17, tzinfo=timezone.utc))


def test_a_sizing_bound_that_passes_inside_the_registered_range_is_the_recommendation(tmp_path):
    n = 320
    w = [1.5 if i % 2 else 0.5 for i in range(n)]                             # mean size 1.0
    net = [0.03 if i % 2 else -0.01 for i in range(n)]                        # the larger trades are the better ones
    write(tmp_path, "fade_pricesize", _sized(n, w, net))
    r = {r["challenger"]: r for r in lr.build(tmp_path)}["pricesize sizing"]
    assert r["mean_w"] == 1.0 and r["lower"] > 0
    assert r["status"] == "READY: beats the live rule (owner decision)"


def test_the_range_edges_are_inside_and_an_unknown_mean_size_is_never_a_recommendation():
    ok = {"n": 300, "lower": 0.01, "upper": 0.02}
    assert lr.status({**ok, "mean_w": 0.9}, (0.9, 1.1)).startswith("READY: beats")
    assert lr.status({**ok, "mean_w": 1.1}, (0.9, 1.1)).startswith("READY: beats")
    assert lr.status({**ok, "mean_w": 0.89}, (0.9, 1.1)).startswith("READY: not a recommendation (mean size 0.890x")
    just_out = lr.status({**ok, "mean_w": 1.104}, (0.9, 1.1))               # must not read "1.10x ... 0.90-1.10"
    assert just_out == "READY: not a recommendation (mean size 1.104x, registered 0.90-1.10)" and len(just_out) <= 80
    assert lr.status({**ok, "mean_w": None}, (0.9, 1.1)) == \
        "READY: not a recommendation (mean size unknown, registered 0.90-1.10)"
    assert lr.status({"n": 299, "lower": 0.01, "upper": 0.02, "mean_w": 1.5}, (0.9, 1.1)) == "collecting 299/300"
    assert lr.status({"n": 300, "lower": -0.02, "upper": -0.01, "mean_w": 1.5}, (0.9, 1.1)).startswith("READY: worse")
    assert lr.status({"n": 300, "lower": -0.01, "upper": 0.01, "mean_w": 1.5}, (0.9, 1.1)).startswith("READY: no diff")


def test_a_source_whose_registration_names_no_range_is_read_as_before(tmp_path):
    # prereg_fade_calmskip_2026-11-08 states the bound alone; a skip has a mean size under 1 by construction.
    # Whether that should count as selection is a proposal (proposal_selection_value_2026-12-17.md), not this fix.
    n = 320
    w = [0.0 if i % 5 == 0 else 1.0 for i in range(n)]                        # skips a fifth
    net = [-0.02 if i % 5 == 0 else 0.01 for i in range(n)]
    write(tmp_path, "fade_calmskip", _sized(n, w, net))
    r = {r["challenger"]: r for r in lr.build(tmp_path)}["calmskip sizing"]
    assert r["mean_w"] == 0.8 and r["mean_w_range"] is None
    assert r["status"] == "READY: beats the live rule (owner decision)"


def test_column_challengers_have_no_size_and_the_table_says_so(tmp_path):
    n = 320
    sess = [f"2026-11-{1 + i // 10:02d}" for i in range(n)]
    write(tmp_path, "fade_hold", pd.DataFrame({"session": sess, "net_champion": [0.01] * n, "net_H120": [0.02] * n}))
    rows = lr.build(tmp_path)
    assert rows[0]["mean_w"] is None and rows[0]["status"].startswith("READY: beats")
    assert "| - |" in lr.markdown(rows, datetime(2026, 12, 17, tzinfo=timezone.utc))
