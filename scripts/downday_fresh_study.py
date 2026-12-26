"""Down-day long calls of the frozen daily model on the 80 fresh large caps (`downday-fresh-v1`).

Registration: docs/findings/prereg_downday_fresh_names_2026-12-26.md (frozen before this file existed).

    python scripts/downday_fresh_study.py            # ONCE: training window only; the held-out months stay sealed

Report only. Reads the cached quarter-hour features of the fresh-names study; fetches nothing; changes no book.
"""
from __future__ import annotations

import argparse
import json
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
import pandas as pd

OUT = Path("reports/downday_fresh")
UNIVERSE = Path("reports/fresh_names/universe.json")
DOWN, COST, SPLIT = -0.01, 0.0004, "2023-04-01"
ALPHA, SEED, N_BOOT = 0.05 / 2, 20261226, 10_000
MIN_CALLS, MIN_NAMES = 2000, 60
COLS = ["session", "symbol", "label", "position", "move"]


def predict(sym: str) -> pd.DataFrame | None:
    """One name's walk-forward long calls on the training rows, with the stock's move at the decision."""
    import fresh_names_study as f

    d = f.features(sym, "dfeat15")
    if d is None or d.empty:
        return None
    d = d[d.session.astype(str) <= f.TRAIN[1]]                         # the held-out months are not even predicted
    t = f.walk_forward(d, f.WF_START, features=list(f.DAILY_FEATURES), params=f.PARAMS, embargo_sessions=1)
    if t.empty:
        return None
    t = t.assign(symbol=sym, session=t.session.astype(str))
    t["position"] = t.position.where(t.position > 0, 0).astype(int)
    move = pd.DataFrame({"session": d.session.astype(str), "move": np.exp(d.t_gap + d.t_r_intraday) - 1})
    t = t.merge(move.drop_duplicates("session"), on="session", how="left", validate="one_to_one")
    return t[["session", "symbol", "label", "pred", "position", "move"]]


def boot(d: np.ndarray) -> dict:
    d = d[np.isfinite(d)]
    if len(d) < 2:
        return {"sessions": int(len(d)), "mean": float(d.mean()) if len(d) else None, "lower": None}
    idx = np.random.default_rng(SEED).integers(0, len(d), size=(N_BOOT, len(d)))
    return {"sessions": int(len(d)), "mean": float(d.mean()), "lower": float(np.quantile(d[idx].mean(1), ALPHA))}


def evaluate(t: pd.DataFrame, window: tuple[str, str], cost: float = COST) -> dict:
    t = t[(t.session >= window[0]) & (t.session <= window[1])].dropna(subset=["label", "move"])
    down = t.move < DOWN
    calls, dips = t[down & (t.position > 0)], t[down & (t.position <= 0)]
    by_call, by_dip = calls.groupby("session").label.mean(), dips.groupby("session").label.mean()
    t1 = boot((by_call - cost).to_numpy(float))
    halves = [float((by_call[by_call.index < SPLIT] - cost).mean()) if (by_call.index < SPLIT).any() else None,
              float((by_call[by_call.index >= SPLIT] - cost).mean()) if (by_call.index >= SPLIT).any() else None]
    both = (by_call - by_dip).dropna()
    t2 = boot(both.to_numpy(float))
    enough = len(calls) >= MIN_CALLS and calls.symbol.nunique() >= MIN_NAMES
    ok1 = bool(t1["lower"] is not None and t1["mean"] > 0 and t1["lower"] > 0 and all(h is not None and h > 0 for h in halves))
    ok2 = bool(t2["lower"] is not None and t2["mean"] > 0 and t2["lower"] > 0)
    other, plain = t[~down & (t.position > 0)], t
    per = [(s, float(c.label.mean() - g[(g.move < DOWN) & (g.position <= 0)].label.mean()))
           for s, g in t.groupby("symbol") for c in [g[(g.move < DOWN) & (g.position > 0)]]
           if len(c) >= 20 and ((g.move < DOWN) & (g.position <= 0)).sum() >= 20]
    net = by_call - cost
    tot = float(net.sum())
    return {"study": "downday-fresh-v1", "window": list(window), "names": int(t.symbol.nunique()), "rows": int(len(t)),
            "down_day_calls": {"n": int(len(calls)), "names": int(calls.symbol.nunique()), "mean": float(calls.label.mean()) if len(calls) else None,
                               "winners": float((calls.label > 0).mean()) if len(calls) else None,
                               "worst_five": [(r.symbol, r.session, round(float(r.label), 4)) for r in calls.nsmallest(5, "label").itertuples()]},
            "plain_dips": {"n": int(len(dips)), "mean": float(dips.label.mean()) if len(dips) else None},
            "calls_on_other_days": {"n": int(len(other)), "mean": float(other.label.mean()) if len(other) else None},
            "ordinary_day_mean": float(plain.label.mean()) if len(plain) else None,
            "T1": {**t1, "halves": halves, "ok": ok1}, "T2": {**t2, "ok": ok2},
            "T1_at_twice_cost": boot((by_call - 2 * cost).to_numpy(float)), "T1_at_30bp": boot((by_call - 0.0030).to_numpy(float)),
            "by_year": {y: {"calls": int(len(c)), "calls_mean": float(c.label.mean()),
                            "dips_mean": float(dips[dips.session.str[:4] == y].label.mean()) if (dips.session.str[:4] == y).any() else None}
                        for y, c in calls.groupby(calls.session.str[:4])},
            "names_compared": len(per), "names_calls_beat_own_dips": int(sum(x[1] > 0 for x in per)),
            "five_best_sessions_share_of_total": float(net.nlargest(5).sum() / tot) if tot > 0 else None,
            "enough": bool(enough),
            "verdict": "PASS" if enough and ok1 and ok2 else "FAIL" if enough else "NO VERDICT (too few calls or names): not established"}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--workers", type=int, default=4)
    a = ap.parse_args(argv)
    path = OUT / "result.json"
    if path.exists():
        print(f"refused: this study was already run ({path})", file=sys.stderr)
        return 2
    import fresh_names_study as f

    names = json.loads(UNIVERSE.read_text())["names"]
    if not isinstance(names, list) or len(names) != f.N_NAMES or not all(isinstance(s, str) and s.isalpha() for s in names):
        print("refused: the stored universe is not the registered 80 names", file=sys.stderr)
        return 2
    with ProcessPoolExecutor(max_workers=a.workers) as ex:
        parts = [p for p in ex.map(predict, names) if p is not None]
    t = pd.concat(parts, ignore_index=True)[["session", "symbol", "label", "position", "move"]]
    rep = evaluate(t, f.TRAIN)
    OUT.mkdir(parents=True, exist_ok=True)
    with open(path, "x", encoding="utf-8") as fh:
        json.dump(rep, fh, indent=2)
    print(json.dumps(rep, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
