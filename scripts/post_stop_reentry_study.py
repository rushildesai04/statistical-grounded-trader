"""Post-stop re-entry for the alert fade (docs/findings/prereg_post_stop_reentry_2026-12-07.md). RESEARCH ONLY.

    python scripts/post_stop_reentry_study.py counts    # training only: how many parents, stops and setups. NO result.
    python scripts/post_stop_reentry_study.py dev       # training (sessions < 2026-07-01), run ONCE, after approval
    python scripts/post_stop_reentry_study.py holdout   # only after a dev PASS: 2026-07-01 .. 2026-10-29, run ONCE

``dev`` and ``holdout`` refuse to run until the registration carries the owner's approval line: no result of the
candidate exists before the registration has been reviewed. Nothing here is read by a live book.
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import date, time, timedelta
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))

PREREG = Path("docs/findings/prereg_post_stop_reentry_2026-12-07.md")
APPROVAL = "STATUS: APPROVED BY THE OWNER"
OUT = Path("reports/post_stop_reentry")
TRADES = Path("reports/telegram/trades_pooled_first.csv")
SEED, LOCATE, MIN_N, P01_FLOOR = 20261207, 0.005, 100, -0.27
SENSITIVITY = (0.03, 0.08)          # other minimum distances to the invalidation: reported, never used to choose
RUN = "post-stop-reentry-2026-12-07"


def approved() -> bool:
    return PREREG.exists() and any(line.strip().startswith(APPROVAL) for line in PREREG.read_text().splitlines())


def parents() -> pd.DataFrame:
    """The fade's own population under its registered definitions: first event of a stock-day (``pooled_first``),
    no news (F6: not a news-type alert, no company news), not a repeat of the last 7 days (F8). Entry and cost of
    each from the registered trade file."""
    from fade_repeat_days_study import load, mark_repeats

    d = mark_repeats(load())
    d = d[(d.news_own == 0) & (d.alert_type != "news") & ~d.repeat]
    t = pd.read_csv(TRADES)[["symbol", "session", "posted_at", "entry_ts", "entry", "cost_rt", "gross_60"]]
    t = t.assign(session=t.session.astype(str))
    m = d.merge(t, on=["symbol", "session", "posted_at"], how="left", validate="one_to_one")
    return m.dropna(subset=["entry_ts", "entry", "cost_rt"]).reset_index(drop=True)


def last_entry(day: date) -> time:
    from sgt.intraday.calendar import default_calendar

    close = default_calendar().bounds(day).rth_close.astimezone(__import__("zoneinfo").ZoneInfo("America/New_York"))
    return min(time(15, 44), (close - timedelta(minutes=1)).time())


def build(p: pd.DataFrame, with_results: bool, min_dist: float | None = None) -> pd.DataFrame:
    from sgt.intraday.store import ParquetBarStore
    from sgt.research import post_stop_reentry as rr

    store, rows = ParquetBarStore("data/alpaca"), []
    for r in p.itertuples(index=False):
        d = date.fromisoformat(r.session)
        bars = store.read_frame(r.symbol, d, d)
        if bars is None or bars.empty:
            rows.append({"symbol": r.symbol, "session": r.session, "status": "no bars"})
            continue
        s = rr.find_setup(bars, r.entry_ts, float(r.entry), last_entry(d), rr.MIN_DIST if min_dist is None else min_dist)
        row = {"symbol": r.symbol, "session": r.session, "split": r.split, "status": s.status, "stop_ts": s.stop_ts,
               "trigger_ts": s.trigger_ts, "entry_ts": s.entry_ts, "entry": s.entry, "level": s.level, "dist": s.dist,
               "cost_rt": r.cost_rt}
        if with_results and s.status != rr.NO_STOP:
            row["path"] = rr.path_class(bars, r.entry_ts, float(r.entry))
            row["parent_net"] = float(r.gross_60) - float(r.cost_rt) - LOCATE
            sc = rr.score(bars, s)
            if sc is not None:
                row.update(exit=sc["exit"], gross=sc["gross"], net=sc["gross"] - float(r.cost_rt) - LOCATE)
        rows.append(row)
    return pd.DataFrame(rows)


def evaluate(t: pd.DataFrame, min_n: int) -> dict:
    from telegram_alert_test import boot_means

    stops = t[t.status != "no parent stop"]
    x = t.dropna(subset=["net"]).sort_values("entry_ts") if "net" in t else t.iloc[0:0]
    out = {"parents": len(t), "parent_stops": len(stops), "by_status": stops.status.value_counts().to_dict(), "n": len(x)}
    if not len(x):
        return {**out, "pass": False, "verdict": "INSUFFICIENT DATA"}
    v = x.net.to_numpy(float)
    lb = float(np.quantile(boot_means(v, x.session.astype(str).to_numpy(), np.random.default_rng(SEED)), 0.05))
    h = len(x) // 2
    halves = (float(v[:h].mean()), float(v[h:].mean())) if h else (float("nan"), float("nan"))
    month = x.assign(m=x.session.astype(str).str[:7]).groupby("m").net.sum()
    top = float(month.max() / v.sum()) if v.sum() > 0 else float("inf")
    p01 = float(np.quantile(v, 0.01))
    both = x.parent_net + x.net
    out.update(mean=float(v.mean()), gross=float(x.gross.mean()), hit=float((v > 0).mean()), lower95=lb, halves=halves,
               top_month_share=top, worst=float(v.min()), p01=p01, second_stops=int((x.exit == "stop").sum()),
               mean_when_stopped_again=float(x[x.exit == "stop"].net.mean()) if (x.exit == "stop").any() else None,
               stock_day_parent_plus_reentry=float(both.mean()), stock_day_parent_alone=float(x.parent_net.mean()),
               all_stops_parent_alone=float(stops.parent_net.mean()),
               by_path={str(k): {"stops": int(len(g)), "re_entries": int(g.net.notna().sum()),
                                 "mean_net": float(g.net.mean()) if g.net.notna().any() else None}
                        for k, g in stops.groupby("path")})
    enough = len(x) >= min_n
    ok = enough and out["mean"] > 0 and lb > 0 and min(halves) > 0 and top <= 0.5 and p01 >= P01_FLOOR
    return {**out, "pass": bool(ok), "verdict": "PASS" if ok else "FAIL" if enough else "INSUFFICIENT DATA"}


def save(kind: str, res: dict, t: pd.DataFrame) -> None:
    from sgt.db.session import get_session, init_db
    from sgt.decision import trial_ledger

    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / f"{kind}.json").write_text(json.dumps(res, indent=2, default=str))
    t.to_csv(OUT / f"{kind}_events.csv", index=False)
    init_db()
    with get_session() as s:
        trial_ledger.record_trial(s, run_id=f"{RUN}-{kind}", kind=f"post-stop-reentry-{kind}",
                                  params={"prereg": str(PREREG)}, metrics=json.loads(json.dumps(res, default=str)))


def cmd_counts() -> int:
    p = parents()
    t = build(p[p.split == "dev"], with_results=False)
    stops = t[t.status != "no parent stop"]
    print(f"training parents {len(t)} | parent stops {len(stops)} | setups by status (no result computed):")
    for k, n in stops.status.value_counts().items():
        print(f"  {n:4d}  {k}")
    return 0


def _scored(kind: str, min_n: int) -> int:
    if not approved():
        print(f"NOT RUN: the registration ({PREREG}) is not approved. It needs the line '{APPROVAL} <date>' "
              "after the owner's review; no result of the candidate is computed before that.")
        return 2
    if (OUT / f"{kind}.json").exists():
        print(f"NOT RUN: {kind} was already run once ({OUT / (kind + '.json')}).")
        return 2
    if kind == "holdout" and not json.loads((OUT / "dev.json").read_text()).get("pass"):
        print("NOT RUN: the held-out period is read only after a training PASS.")
        return 2
    p = parents()
    t = build(p[p.split == kind], with_results=True)
    res = evaluate(t, min_n)
    res["sensitivity_min_dist"] = {}
    for md in SENSITIVITY:                     # the 5% minimum distance is an assumption: its neighbours, for the record
        alt = build(p[p.split == kind], with_results=True, min_dist=md)
        net = alt.net.dropna() if "net" in alt else pd.Series(dtype=float)
        res["sensitivity_min_dist"][str(md)] = {"n": int(len(net)), "mean": float(net.mean()) if len(net) else None}
    print(json.dumps(res, indent=2, default=str))
    print(f"VERDICT ({kind}): {res['verdict']}")
    save(kind, res, t)
    return 0


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=("counts", "dev", "holdout"))
    a = ap.parse_args()
    return cmd_counts() if a.cmd == "counts" else _scored(a.cmd, MIN_N if a.cmd == "dev" else 40)


if __name__ == "__main__":
    raise SystemExit(main())
