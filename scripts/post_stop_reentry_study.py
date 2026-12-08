"""Post-stop re-entry for the alert fade (docs/findings/prereg_post_stop_reentry_2026-12-07.md). RESEARCH ONLY.

    python scripts/post_stop_reentry_study.py counts    # training only: parents, stops, attrition. NO result.
    python scripts/post_stop_reentry_study.py dev       # training (sessions < 2026-07-01), run ONCE, after approval

``dev`` refuses to run until the registration carries the owner's approval line, and refuses a second run. There is
NO held-out command (amendment 1, owner 2026-12-07): after a training pass an untouched evaluation set is chosen
with the owner, never opened automatically. Nothing here is read by a live book.

The question is economic (amendment 1): the existing strategy against the existing strategy plus one re-entry. The
re-entry's own average is one line of that, beside the result per parent and per stopped parent (abstentions count
as zero), the combined stock-day tail, the capital it uses and the costs.
"""
from __future__ import annotations

import argparse
import json
import math
import sys
from datetime import date, time, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))

PREREG = Path("docs/findings/prereg_post_stop_reentry_2026-12-07.md")
APPROVAL = "STATUS: APPROVED BY THE OWNER"
OUT = Path("reports/post_stop_reentry")
TRADES = Path("reports/telegram/trades_pooled_first.csv")
RUN = "post-stop-reentry-2026-12-07"
TRAIN_END = "2026-07-01"          # training = sessions before this day; nothing later is ever read here
HALF = "2025-10-01"               # the two fixed halves: sessions before / from this day (as prereg_fade_later_alerts)
SEED, N_BOOT, LOCATE, MIN_N = 20261207, 10_000, 0.005, 100
Q = 0.01                          # the tail quantile (numpy "linear"), of results in units of one position
REENTRY_Q_FLOOR = -0.27           # 20% stop + 5 points of opening gap + about 2% of costs
STOCK_DAY_Q_SLACK = 0.05          # the stock-day tail with the re-entry may be at most 5 points worse than without
ES_SHARE = 0.05                   # expected shortfall: the mean of the worst 5% (reported, not a gate)
COST_STRESS = 1.5                 # the spread cost times 1.5 (reported, not a gate)
SENSITIVITY = (0.03, 0.08)        # other minimum distances to the invalidation: reported, never used to choose


def approved() -> bool:
    return PREREG.exists() and any(line.strip().startswith(APPROVAL) for line in PREREG.read_text().splitlines())


def parents() -> pd.DataFrame:
    """The fade's own population under its registered definitions, TRAINING ONLY: first event of a stock-day
    (``pooled_first``), no news (F6: not a news-type alert, no company news), not a repeat of the last 7 days (F8).
    Entry and cost of each from the registered trade file. The parent's RESULT is the fade's registered net with its
    20% stop (``net`` of the fade_news events, after costs and the locate charge). Correction of 2026-12-07, after
    the single run: the run read ``gross_60`` here. Described that night as "the 60-minute result WITHOUT the stop";
    corrected 2026-12-08 (registration, "Closure"): the column is ``px / p0 - 1`` of the long alert test, the return
    of BUYING the alert, so the run's baseline was the opposite side of the fade and had no stop. ``gross_60`` still
    decides which rows are complete, so the population is the same 944."""
    from fade_repeat_days_study import load, mark_repeats

    d = mark_repeats(load())
    d = d[(d.news_own == 0) & (d.alert_type != "news") & ~d.repeat & (d.split == "dev") & (d.session < TRAIN_END)]
    t = pd.read_csv(TRADES)[["symbol", "session", "posted_at", "entry_ts", "entry", "cost_rt", "gross_60"]]
    t = t.assign(session=t.session.astype(str))
    m = d.merge(t, on=["symbol", "session", "posted_at"], how="left", validate="one_to_one")
    m = m.dropna(subset=["entry_ts", "entry", "cost_rt", "gross_60"]).reset_index(drop=True)
    assert m.session.max() < TRAIN_END, "a session outside the training range reached the study"
    return m


def last_entry(day: date) -> time:
    from sgt.intraday.calendar import default_calendar

    close = default_calendar().bounds(day).rth_close.astimezone(ZoneInfo("America/New_York"))
    return min(time(15, 44), (close - timedelta(minutes=1)).time())


def build(p: pd.DataFrame, with_results: bool, min_dist: float | None = None) -> pd.DataFrame:
    """One row per parent. Without results: the setup's status only. With results: the parent's registered net, the
    re-entry's result when there is one, hold minutes of both, and the post-stop path class."""
    from sgt.intraday.store import ParquetBarStore
    from sgt.research import post_stop_reentry as rr

    store, rows = ParquetBarStore("data/alpaca"), []
    for r in p.itertuples(index=False):
        d = date.fromisoformat(r.session)
        bars = store.read_frame(r.symbol, d, d)
        row = {"symbol": r.symbol, "session": r.session, "cost_rt": float(r.cost_rt)}
        if with_results:
            row["parent_net"] = float(r.net)        # the registered result with its stop, already after costs
        if bars is None or bars.empty:
            rows.append({**row, "status": "no bars"})
            continue
        s = rr.find_setup(bars, r.entry_ts, float(r.entry), last_entry(d), rr.MIN_DIST if min_dist is None else min_dist)
        row.update(status=s.status, stop_ts=s.stop_ts, trigger_ts=s.trigger_ts, decided_ts=s.decided_ts,
                   entry_ts=s.entry_ts, entry=s.entry, level=s.level, dist=s.dist)
        if with_results:
            row["parent_min"] = rr.hold_minutes(bars, r.entry_ts, float(r.entry))
            if s.status != rr.NO_STOP:
                row["path"] = rr.path_class(bars, r.entry_ts, float(r.entry))
            sc = rr.score(bars, s)
            if sc is not None:
                row.update(exit=sc["exit"], gross=sc["gross"], net=sc["gross"] - float(r.cost_rt) - LOCATE,
                           net_stress=sc["gross"] - COST_STRESS * float(r.cost_rt) - LOCATE,
                           re_min=rr.hold_minutes(bars, s.entry_ts, s.entry, s.level))
        rows.append(row)
    return pd.DataFrame(rows)


def attrition(t: pd.DataFrame) -> dict:
    """Parents -> stops -> unbroken bars -> triggers -> entries, with every reason. No result is read."""
    from sgt.research import post_stop_reentry as rr

    stops = t[~t.status.isin([rr.NO_STOP, "no bars"])]
    by = stops.status.value_counts().to_dict()
    gap, none = by.get(rr.GAP, 0), by.get(rr.NO_TRIGGER, 0)
    cont = len(stops) - gap
    return {"parents": int(len(t)), "parents_without_bars": int((t.status == "no bars").sum()),
            "parent_stops": int(len(stops)), "bars_missing": int(gap), "unbroken_bars": int(cont),
            "no_trigger": int(none), "triggers": int(cont - none), "entries": int(by.get(rr.TRADE, 0)),
            "after_trigger": {k: int(v) for k, v in by.items() if k not in (rr.GAP, rr.NO_TRIGGER, rr.TRADE)},
            "entries_by_half": {"before " + HALF: int(((stops.status == rr.TRADE) & (stops.session < HALF)).sum()),
                                "from " + HALF: int(((stops.status == rr.TRADE) & (stops.session >= HALF)).sum())},
            "entry_symbols": int(stops[stops.status == rr.TRADE].symbol.nunique()),
            "entry_sessions": int(stops[stops.status == rr.TRADE].session.nunique())}


def cluster_lower(x: np.ndarray, groups: np.ndarray, rng: np.random.Generator) -> float:
    """One-sided 95% lower bound of the mean of ``x`` when whole groups (sessions, or symbols) are resampled."""
    ug, inv = np.unique(groups, return_inverse=True)
    s, n = np.bincount(inv, weights=x), np.bincount(inv).astype(float)
    idx = rng.integers(0, len(ug), size=(N_BOOT, len(ug)))
    return float(np.quantile(s[idx].sum(1) / n[idx].sum(1), 0.05))


def tail(v: np.ndarray) -> dict:
    """The tail of results ``v`` (fractions of one position, after assumed costs): the 1% quantile (numpy linear
    interpolation between order statistics), the mean of the worst 5% (at least one), and the single worst."""
    v = np.sort(np.asarray(v, float))
    k = max(1, math.ceil(ES_SHARE * len(v)))
    return {"q01": float(np.quantile(v, Q)), "es05": float(v[:k].mean()), "es05_n": int(k), "worst": float(v[0])}


def evaluate(t: pd.DataFrame, min_n: int = MIN_N) -> dict:
    """The registered read of one sample. ``t``: one row per parent (``build(..., with_results=True)``)."""
    from sgt.research import post_stop_reentry as rr

    # A parent whose bars are not in the store stays a parent (its registered result counts, it has no re-entry):
    # the per-parent means divide by every parent, as the registration says.
    t = t.copy()
    out = {"attrition": attrition(t)}
    x = t.dropna(subset=["net"]).sort_values("entry_ts") if "net" in t else t.iloc[0:0]
    out["n"] = int(len(x))
    if not len(x):
        return {**out, "pass": False, "verdict": "INSUFFICIENT DATA"}
    v, rng = x.net.to_numpy(float), np.random.default_rng(SEED)
    lb_session = cluster_lower(v, x.session.astype(str).to_numpy(), rng)
    lb_symbol = cluster_lower(v, x.symbol.astype(str).to_numpy(), rng)
    first, second = x[x.session < HALF].net, x[x.session >= HALF].net
    halves = (float(first.mean()) if len(first) else float("nan"), float(second.mean()) if len(second) else float("nan"))
    month = x.assign(m=x.session.astype(str).str[:7]).groupby("m").net.sum()
    top = float(month.max() / v.sum()) if v.sum() > 0 else float("inf")
    # the existing strategy against the existing strategy plus one re-entry, per parent stock-day (one position each)
    base = t.parent_net.to_numpy(float)
    plus = base + t.net.fillna(0.0).to_numpy(float) if "net" in t else base
    stops = t[~t.status.isin([rr.NO_STOP, "no bars"])]
    re_tail, base_tail, plus_tail = tail(v), tail(base), tail(plus)
    again = x[x.exit == "stop"]
    out.update(
        reentry={"mean": float(v.mean()), "gross": float(x.gross.mean()), "hit": float((v > 0).mean()),
                 "lower95_by_session": lb_session, "lower95_by_symbol": lb_symbol, "lower95": min(lb_session, lb_symbol),
                 "halves": {"before " + HALF: {"n": int(len(first)), "mean": halves[0]},
                            "from " + HALF: {"n": int(len(second)), "mean": halves[1]}},
                 "top_month_share": top, "tail": re_tail, "sessions": int(x.session.nunique()),
                 "symbols": int(x.symbol.nunique()), "max_per_symbol": int(x.symbol.value_counts().max()),
                 "stopped_again": {"n": int(len(again)), "mean": float(again.net.mean()) if len(again) else None},
                 "mean_at_spread_x1_5": float(x.net_stress.mean())},
        strategy={"parents": int(len(t)), "existing_mean_per_parent": float(base.mean()),
                  "with_reentry_mean_per_parent": float(plus.mean()),
                  "added_per_parent": float(plus.mean() - base.mean()),
                  "added_per_stopped_parent_abstentions_as_zero": float(stops.net.fillna(0.0).mean()) if "net" in stops else 0.0,
                  "added_total_in_positions": float(v.sum()),
                  "stock_day_tail_existing": base_tail, "stock_day_tail_with_reentry": plus_tail,
                  "stock_days_worse_than_minus_30pct": {"existing": int((base < -0.30).sum()), "with_reentry": int((plus < -0.30).sum())},
                  "stopped_parents_mean": {"existing": float(stops.parent_net.mean()),
                                           "with_reentry": float((stops.parent_net + stops.net.fillna(0.0)).mean())}},
        capital={"existing_position_minutes": float(t.parent_min.sum()), "added_position_minutes": float(x.re_min.sum()),
                 "added_share": float(x.re_min.sum() / t.parent_min.sum()) if t.parent_min.sum() else None,
                 "added_trades": int(len(x)), "max_added_in_one_session": int(x.session.value_counts().max())},
        by_path={str(k): {"stops": int(len(g)), "re_entries": int(g.net.notna().sum()),
                          "mean_net": float(g.net.mean()) if g.net.notna().any() else None,
                          "stopped_again": int((g.exit == "stop").sum())}
                 for k, g in stops.groupby("path")})
    enough = len(x) >= min_n
    gates = {"n_at_least_100": bool(enough), "mean_above_zero": bool(v.mean() > 0),
             "lower95_above_zero_session_and_symbol": bool(min(lb_session, lb_symbol) > 0),
             "both_fixed_halves_positive": bool(all(h > 0 for h in halves)), "no_month_above_half": bool(top <= 0.5),
             "reentry_q01_not_below_floor": bool(re_tail["q01"] >= REENTRY_Q_FLOOR),
             "stock_day_q01_within_5_points": bool(plus_tail["q01"] >= base_tail["q01"] - STOCK_DAY_Q_SLACK)}
    ok = all(gates.values())
    return {**out, "gates": gates, "pass": bool(ok), "verdict": "PASS" if ok else "FAIL" if enough else "INSUFFICIENT DATA"}


def save(kind: str, res: dict, t: pd.DataFrame) -> None:
    """The result file first (it is what makes a second run refuse), then the events."""
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / f"{kind}.json").write_text(json.dumps(res, indent=2, default=str))
    t.to_csv(OUT / f"{kind}_events.csv", index=False)


def record(kind: str, res: dict) -> None:
    from sgt.db.session import get_session, init_db
    from sgt.decision import trial_ledger

    init_db()
    with get_session() as s:
        trial_ledger.record_trial(s, run_id=f"{RUN}-{kind}", kind=f"post-stop-reentry-{kind}",
                                  params={"prereg": str(PREREG)}, metrics=json.loads(json.dumps(res, default=str)))


def cmd_counts() -> int:
    print(json.dumps(attrition(build(parents(), with_results=False)), indent=2))
    return 0


def cmd_dev() -> int:
    if not approved():
        print(f"NOT RUN: the registration ({PREREG}) is not approved. It needs the line '{APPROVAL} <date>' "
              "after the owner's review; no result of the candidate is computed before that.")
        return 2
    if (OUT / "dev.json").exists():
        print(f"NOT RUN: training was already run once ({OUT / 'dev.json'}). It is not run again.")
        return 2
    p = parents()
    t = build(p, with_results=True)
    res = evaluate(t)
    res["sensitivity_min_dist"] = {}
    for md in SENSITIVITY:                     # the 5% minimum distance is an assumption: its neighbours, for the record
        alt = build(p, with_results=True, min_dist=md)
        net = alt.net.dropna() if "net" in alt else pd.Series(dtype=float)
        res["sensitivity_min_dist"][str(md)] = {"n": int(len(net)), "mean": float(net.mean()) if len(net) else None}
    save("dev", res, t)
    print(json.dumps(res, indent=2, default=str))
    print(f"VERDICT (training, run once): {res['verdict']}")
    try:
        record("dev", res)
    except Exception as exc:  # noqa: BLE001 - the result is on disk and printed; the ledger line is said to be missing
        print(f"TRIAL LEDGER NOT WRITTEN ({type(exc).__name__}: {exc}): the result above stands; record it by hand")
        return 1
    return 0


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=("counts", "dev"))
    a = ap.parse_args()
    return cmd_counts() if a.cmd == "counts" else cmd_dev()


if __name__ == "__main__":
    raise SystemExit(main())
