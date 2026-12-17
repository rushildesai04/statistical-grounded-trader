"""The timed exit's mark when nothing trades in the exit minute
(prereg_fade_exit_mark_2026-12-16, identifier fade-exit-mark-v1)

    python scripts/fade_exit_mark_diag.py          # ONCE; refuses to run again once its result exists

A diagnosis of how the tested result is scored: it adopts nothing. Training events only (sessions before 2026-07-01);
the held-out file and every forward or live outcome stay closed. Official one-minute bars, regular hours. No network.
"""
from __future__ import annotations

import json
import sys
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd

EVENTS = Path("reports/fade_news/dev_events.csv")             # symbol, session, net (the registered result), news_own
ENTRIES = Path("reports/telegram/trades_pooled_first.csv")    # entry_ts, entry, cost_rt of the same events
OUT = Path("reports/fade_exit_mark")
HOLDOUT_START = "2026-07-01"
STOP, HOLD, LOCATE = 0.20, pd.Timedelta(minutes=60), 0.005   # the registered rule (scripts/alert_fade_test.py)
SEED, N_BOOT, MIN_BUCKET, TOL = 2026121602, 10_000, 30, 1e-9
BUCKETS = ("0", "1 to 4", "5 or more")
NARROW, WIDE = 0.0010, 0.0025                                 # the reading's bounds, in return points (0.10 / 0.25)
MIN = pd.Timedelta(minutes=1)


def one(rth: pd.DataFrame, entry_ts: pd.Timestamp, entry: float) -> dict:
    """One event on its session's regular-hours bars (``ts`` UTC, time-ordered). ``kind``: no bars / stopped /
    into the close / timed. ``mark`` is the registered cover (the stop, else the last close inside the window)."""
    end = entry_ts + HOLD
    w = rth[(rth.ts >= entry_ts) & (rth.ts < end)]
    if w.empty:
        return {"kind": "no bars", "mark": None}
    lvl = entry * (1 + STOP)
    hit = np.flatnonzero(w.high.to_numpy(float) >= lvl)
    if len(hit):
        return {"kind": "stopped", "mark": float(max(lvl, float(w.open.iloc[hit[0]])))}
    mark = float(w.close.iloc[-1])
    later = rth[rth.ts >= end]
    if later.empty:
        return {"kind": "into the close", "mark": mark}
    alt = float(later.open.iloc[0])
    return {"kind": "timed", "mark": mark, "alt": alt, "gap": int((end - MIN - w.ts.iloc[-1]) / MIN),
            "wait": int((later.ts.iloc[0] - end) / MIN), "d": (mark - alt) / entry}


def bucket(gap: float) -> str | None:
    if gap is None or not np.isfinite(gap):
        return None
    return BUCKETS[0] if gap <= 0 else BUCKETS[1] if gap < 5 else BUCKETS[2]


def boot_mean(sessions: np.ndarray, x: np.ndarray, rng: np.random.Generator) -> list[float] | None:
    """95% interval of the mean of ``x``, sessions resampled."""
    if not len(x):
        return None
    u, idx = np.unique(sessions, return_inverse=True)
    s, n = np.bincount(idx, x, len(u)), np.bincount(idx, minlength=len(u)).astype(float)
    pick = rng.integers(0, len(u), size=(N_BOOT, len(u)))
    with np.errstate(invalid="ignore", divide="ignore"):
        m = s[pick].sum(1) / n[pick].sum(1)
    return [float(v) for v in np.nanquantile(m, [0.025, 0.975])]


def reading(effect: float, ci: list[float]) -> str:
    lo, hi = ci
    if -NARROW <= lo and hi <= NARROW:
        return "DOES NOT REST ON MARKS WITHOUT A TRADE"
    if hi < 0 and effect <= -WIDE:
        return "OVERSTATED"
    if lo > 0 and effect >= WIDE:
        return "UNDERSTATED"
    return "SMALL OR NOT RESOLVED"


def summarize(ev: pd.DataFrame, rng: np.random.Generator) -> dict:
    """``ev``: one row per event with session, kind, gap, wait, mark, alt, d, entry (d is NaN unless timed)."""
    timed = ev[ev.kind == "timed"].assign(b=lambda t: t.gap.map(bucket))
    out = {"n": int(len(ev)), "kinds": {k: int(v) for k, v in ev.kind.value_counts().items()}, "buckets": {}}
    for b in BUCKETS:
        s = timed[timed.b == b]
        row = {"n": int(len(s)), "wait_median": float(s.wait.median()) if len(s) else None,
               "wait_p90": float(s.wait.quantile(0.9)) if len(s) else None}
        if b != BUCKETS[0] and len(s) >= MIN_BUCKET:
            row.update(at_mark=float(((s.entry - s.mark) / s.entry).mean()), at_alt=float(((s.entry - s.alt) / s.entry).mean()),
                       d=float(s.d.mean()), d_ci=boot_mean(s.session.to_numpy(), s.d.to_numpy(float), rng),
                       share_worse=float((s.d < 0).mean()), worst=float(s.d.min()))
        elif b != BUCKETS[0]:
            row["insufficient"] = True                         # counts only: not a result
        out["buckets"][b] = row
    eff = np.where((ev.kind == "timed") & (ev.gap > 0), ev.d, 0.0).astype(float)
    out["effect"] = float(eff.mean()) if len(ev) else None
    out["effect_ci"] = boot_mean(ev.session.to_numpy(), eff, rng)
    out["reading"] = reading(out["effect"], out["effect_ci"]) if len(ev) else None
    return out


def load() -> pd.DataFrame:
    ev = pd.read_csv(EVENTS)[["symbol", "session", "net", "news_own"]]
    assert (ev.session.astype(str) < HOLDOUT_START).all(), "the event file holds held-out sessions"
    en = pd.read_csv(ENTRIES)[["symbol", "session", "status", "entry_ts", "entry", "cost_rt"]]
    en = en[(en.session.astype(str) < HOLDOUT_START) & (en.status == "ok")].drop(columns="status")
    return ev.merge(en, on=["symbol", "session"], how="left", validate="one_to_one")


def score(ev: pd.DataFrame, bars) -> pd.DataFrame:
    """``bars(symbol, session)`` -> that day's official one-minute bars with ``ts`` and ``segment``."""
    rows = []
    for r in ev.itertuples(index=False):
        if not isinstance(r.entry_ts, str):
            rows.append({"kind": "no entry row", "mark": None})
            continue
        f = bars(r.symbol, str(r.session))
        f = f.assign(ts=pd.to_datetime(f.ts, utc=True)) if len(f) else f
        rth = f[f.segment == "rth"].sort_values("ts").reset_index(drop=True) if len(f) else f
        rows.append(one(rth, pd.Timestamp(r.entry_ts), float(r.entry)) if len(rth) else {"kind": "no bars", "mark": None})
    t = pd.concat([ev.reset_index(drop=True), pd.DataFrame(rows)], axis=1)
    for col in ("alt", "gap", "wait", "d"):
        if col not in t:
            t[col] = np.nan
    t["net_re"] = (t.entry - t.mark.astype(float)) / t.entry - t.cost_rt - LOCATE
    return t


def baseline(t: pd.DataFrame) -> int:
    """Events whose recomputed registered net is missing or differs from the stored one."""
    return int((~(np.abs(t.net_re.astype(float) - t.net.astype(float)) <= TOL)).sum())


def main() -> int:
    res = OUT / "result.json"
    if res.exists():
        print(f"fade-exit-mark-v1 already ran ({res}); it runs once")
        return 0
    from sgt.intraday.store import ParquetBarStore

    store = ParquetBarStore("data/alpaca")
    t = score(load(), lambda sym, ses: store.read_frame(sym, date.fromisoformat(ses), date.fromisoformat(ses)))
    OUT.mkdir(parents=True, exist_ok=True)
    bad = baseline(t)
    if bad:
        out = {"prereg": "docs/findings/prereg_fade_exit_mark_2026-12-16.md", "status": "baseline mismatch",
               "events": int(len(t)), "mismatched": bad}
    else:
        rng = np.random.default_rng(SEED)
        out = {"prereg": "docs/findings/prereg_fade_exit_mark_2026-12-16.md", "status": "ok",
               "no_news": summarize(t[t.news_own == 0], rng), "all": summarize(t, rng)}
        t.drop(columns=["net_re"]).to_csv(OUT / "events.csv", index=False)
    print(json.dumps(out, indent=2))
    res.write_text(json.dumps(out, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
