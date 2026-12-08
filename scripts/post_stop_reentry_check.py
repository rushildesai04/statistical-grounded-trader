"""Integrity check of the correction beside the post-stop re-entry's single training run (owner, 2026-12-08).

    python scripts/post_stop_reentry_check.py        # reads two saved files, checks, writes the check beside them

This is a deterministic correction of a REPORTING calculation, not a second evaluation of the candidate. It reads
only what already exists: the run's saved events (``reports/post_stop_reentry/dev_events.csv``: which parents
stopped, which were re-entered, and each re-entry's result as the run scored it) and the fade's registered results
(``reports/fade_news/dev_events.csv``, column ``net``: with the 20% stop, after the estimated spread and the 0.5%
locate). It joins them one to one and adds. It reads no price bar, evaluates no trigger, entry or exit, has no
parameter to choose, and imports nothing of the study. The run's own files are never written: the output is a new
file beside them, created once.

What the run got wrong (registration, "Closure"): the parent's result was read from ``gross_60`` of the pooled
trade file. That column is ``px / p0 - 1`` (``telegram_alert_test.attach_trades``): the 60-minute return of BUYING
the alert, the opposite side of the fade, with no stop. ``dev_events.csv`` still carries it as ``parent_net``.
"""
from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

RUN = Path("reports/post_stop_reentry")
REGISTERED = Path("reports/fade_news/dev_events.csv")
STOP, LOCATE, Q, ES = 0.20, 0.005, 0.01, 0.05           # the fade's stop and locate; the registration's tail measures
NO_STOP, TRADE, EPS = "no parent stop", "trade", 1e-9
KEY = ["symbol", "session"]


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def tail(v: np.ndarray) -> dict:
    v = np.sort(np.asarray(v, float))
    k = int(np.ceil(ES * len(v)))
    return {"q01": float(np.quantile(v, Q)), "es05": float(v[:k].mean()), "es05_n": k, "worst": float(v[0])}


def saved_side(saved: pd.Series, short: pd.Series, unstopped: pd.Series) -> dict:
    """The run's saved parent figure before costs beside the registered short result before costs, on the parents
    that never stopped (where a short without a stop and the registered short are the same trade): a short's result
    would agree in sign; the buy side's is its mirror."""
    a, b = saved[unstopped].to_numpy(float), short[unstopped].to_numpy(float)
    sign = np.sign(a) * np.sign(b)
    return {"unstopped_parents": int(len(a)), "opposite_sign": int((sign < 0).sum()), "same_sign": int((sign > 0).sum()),
            "correlation": float(np.corrcoef(a, b)[0, 1]) if len(a) > 2 and a.std() > 0 and b.std() > 0 else None}


def check(events: pd.DataFrame, registered: pd.DataFrame) -> dict:
    """The corrected per-parent table and what it rests on. Raises ValueError when an input breaks an assumption."""
    e = events.assign(session=events.session.astype(str))
    r = registered.assign(session=registered.session.astype(str))[[*KEY, "net"]].rename(columns={"net": "registered"})
    if e.duplicated(KEY).any() or r.duplicated(KEY).any():
        raise ValueError("a stock-day appears twice: the join would not be one to one")
    m = e.merge(r, on=KEY, how="left", validate="one_to_one")
    if m.registered.isna().any():
        raise ValueError(f"{int(m.registered.isna().sum())} parents have no registered result")
    stopped, took = m.status != NO_STOP, m.status == TRADE
    if m.loc[~took, "net"].notna().any():
        raise ValueError("a parent without a re-entry carries a re-entry result")
    # Costs. Parent: the registered net is its result less the same estimated spread and the 0.5% locate, so adding
    # them back gives the result at the rule's prices. Re-entry: the run charged both again in full.
    before_costs = m.registered + m.cost_rt + LOCATE
    re_costs_ok = bool((abs(m.net[took] - (m.gross[took] - m.cost_rt[took] - LOCATE)) < EPS).all())
    base = m.registered.to_numpy(float)
    plus = (m.registered + m.net.fillna(0.0)).to_numpy(float)      # one position each: the re-entry at the parent's size
    both = m.registered[took] + m.net[took]
    twice = took & (m.exit == "stop")
    return {
        "inputs": {"parents": int(len(m)), "stopped": int(stopped.sum()), "re_entered": int(took.sum())},
        "stopped_parents_are_stop_results": {
            "at_the_stop_exactly_before_costs": int((abs(before_costs[stopped] + STOP) < 1e-6).sum()),
            "worse_than_the_stop_before_costs": int((before_costs[stopped] < -STOP - 1e-6).sum()),
            "better_than_the_stop_before_costs": int((before_costs[stopped] > -STOP + 1e-6).sum()),
            "worst_before_costs": float(before_costs[stopped].min()),
            "unstopped_parents_at_or_below_the_stop": int((before_costs[~stopped] <= -STOP + 1e-6).sum())},
        "sizing": "fractions of one position's notional; the re-entry at the parent's size; a stock-day = parent + re-entry",
        "costs": {"parent": "registered net: estimated round-trip spread and 0.5% locate already taken",
                  "re_entry_net_is_gross_less_spread_less_locate": re_costs_ok},
        "what_the_run_saved_as_the_parent_result": saved_side(m.parent_net + m.cost_rt + LOCATE, before_costs, ~stopped)
        | {"equal_to_the_registered_result": int((abs(m.parent_net - m.registered) < EPS).sum())},
        "table": {
            "existing_mean_per_parent": float(base.mean()), "with_reentry_mean_per_parent": float(plus.mean()),
            "added_per_parent": float(plus.mean() - base.mean()),
            "stock_day_tail_existing": tail(base), "stock_day_tail_with_reentry": tail(plus),
            "stock_days_worse_than_minus_30pct": {"existing": int((base < -0.30).sum()), "with_reentry": int((plus < -0.30).sum())},
            "stock_days_worse_than_minus_40pct": {"existing": int((base < -0.40).sum()), "with_reentry": int((plus < -0.40).sum())},
            "stopped_parents_mean": {"n": int(stopped.sum()), "existing": float(m.registered[stopped].mean()),
                                     "with_reentry": float((m.registered + m.net.fillna(0.0))[stopped].mean())},
            "re_entered_stock_days": {"n": int(took.sum()), "parent_mean": float(m.registered[took].mean()),
                                      "combined_mean": float(both.mean()), "combined_worst": float(both.min()),
                                      "stopped_twice": int(twice.sum()),
                                      "stopped_twice_combined_mean": float((m.registered + m.net)[twice].mean())}}}


def agrees(table: dict, correction: dict, tol: float = 1e-12) -> list[str]:
    """Names of the figures of ``dev_correction.json`` this recomputation does NOT reproduce (empty = all agree)."""
    bad = []

    def walk(a, b, path):
        if isinstance(a, dict):
            for k, v in a.items():
                if k in b:
                    walk(v, b[k], f"{path}.{k}" if path else k)
        elif isinstance(a, (int, float)) and not isinstance(a, bool):
            if not isinstance(b, (int, float)) or abs(a - b) > tol:
                bad.append(path)

    walk(table, correction, "")
    return bad


def main(run: Path = RUN, registered: Path = REGISTERED) -> int:
    files = {n: run / n for n in ("dev.json", "dev_events.csv", "dev_correction.json")}
    out = check(pd.read_csv(files["dev_events.csv"]), pd.read_csv(registered))
    out["differs_from_dev_correction_json"] = agrees(out["table"], json.loads(files["dev_correction.json"].read_text()))
    out["sha256"] = {n: sha(p) for n, p in files.items()} | {"registered_results": sha(registered)}
    out["what"] = ("integrity check of dev_correction.json, recomputed from the run's saved events and the registered "
                   "results; no bar read, no trigger evaluated, the candidate not scored again")
    text = json.dumps(out, indent=1) + "\n"
    target = run / "dev_correction_check.json"
    if target.exists() and target.read_text() != text:
        print(f"{target} exists and differs: left as written (a revision goes beside it, never over it)")
        return 1
    if not target.exists():
        target.write_text(text)
    print(text)
    return 1 if out["differs_from_dev_correction_json"] else 0


if __name__ == "__main__":
    sys.exit(main())
