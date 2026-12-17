"""Forward-record bookkeeping for the alert fade (scripts/alert_fade_forward.py, prereg amendment F1)."""
from __future__ import annotations

import sys
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import alert_fade_forward as fw  # noqa: E402


def trades(sessions: list[str], net: float) -> pd.DataFrame:
    return pd.DataFrame({"session": sessions, "net": net})


def test_month_summaries_only_finished_months_cumulative():
    t = trades(["2026-10-30", "2026-11-02", "2026-11-30", "2026-12-01"], 0.01)
    t.loc[1, "net"] = -0.03
    m = fw.month_summaries(t, date(2026, 12, 15))
    assert list(m) == ["2026-10", "2026-11"]                    # December not over
    assert m["2026-10"]["n"] == 1 and m["2026-11"]["n"] == 3      # cumulative
    assert abs(m["2026-11"]["mean"] - (-0.01 / 3)) < 1e-12


def test_the_verdict_is_written_at_the_registered_decision_points_only():
    def book(counts: dict[str, int], net: dict[str, float]) -> pd.DataFrame:
        rows = [(f"{m}-{1 + i % 20:02d}", net[m] + (0.002 if i % 2 else -0.002)) for m, n in counts.items() for i in range(n)]
        return pd.DataFrame(rows, columns=["session", "net"])

    today = date(2027, 6, 15)
    assert fw.decisions(book({"2026-11": 120, "2026-12": 150}, {"2026-11": 0.01, "2026-12": 0.01}), today) == {}
    won = fw.decisions(book({"2026-11": 120, "2026-12": 190, "2027-01": 200},
                            {"2026-11": 0.02, "2026-12": 0.02, "2027-01": -0.09}), today)
    assert list(won) == ["2026-12"] and won["2026-12"].startswith("KEEP (lower95")     # January is not a decision point
    lost = fw.decisions(book({"2026-11": 120, "2026-12": 190, "2027-01": 400},
                             {"2026-11": -0.02, "2026-12": -0.02, "2027-01": 0.09}), today)
    assert lost == {"2026-12": "DROP (mean net <= 0)"}                                 # decided; no second point
    wide = pd.DataFrame({"session": [f"2026-12-{1 + i % 20:02d}" for i in range(310)],
                         "net": [0.30 if i % 20 == 0 else -0.012 for i in range(310)]})       # mean > 0, bound <= 0
    more = pd.DataFrame({"session": [f"2027-02-{1 + i % 20:02d}" for i in range(300)], "net": 0.01})
    assert list(fw.decisions(wide, today)) == ["2026-12"] and fw.decisions(wide, today)["2026-12"].startswith("continue to 600")
    both = fw.decisions(pd.concat([wide, more], ignore_index=True), today)
    assert list(both) == ["2026-12", "2027-02"] and both["2027-02"].startswith("KEEP")
    assert fw.decisions(wide, date(2026, 12, 31)) == {}                                # December not over
    assert fw.decisions(wide, today) == fw.decisions(wide, today)                      # the same words every night


def test_decision_thresholds():
    rng = np.random.default_rng(0)
    days = [f"2026-11-{d:02d}" for d in range(1, 31)]
    assert fw.decision(trades(days * 5, 0.01), rng).startswith("collecting")
    assert fw.decision(trades(days * 10, -0.001), rng).startswith("DROP")
    assert fw.decision(trades(days * 10, 0.01), rng).startswith("KEEP")
    noisy = trades(days * 10, 0.0).assign(net=lambda d: np.where(np.arange(len(d)) % 2, 0.30, -0.29))
    assert fw.decision(noisy, rng).startswith("continue")
