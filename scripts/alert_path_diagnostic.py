"""Where does an alert's opportunity go? One bounded diagnostic (``alert-path-diagnostic-v1``).

Registration: docs/findings/prereg_alert_path_diagnostic_2026-12-09.md. It describes the path of every tested alert
event in both directions at fixed horizons; it accepts and rejects no rule, and nothing it prints is an achievable
exit. The held-out period (2026-07-01 .. 2026-10-29) is never read; nothing is computed by the price-test flag.

Usage:
    python scripts/alert_path_diagnostic.py dev                 # development events 2025-01-03 .. 2026-06-30
    python scripts/alert_path_diagnostic.py fwd --live ROWS.csv  # forward events; ROWS.csv = the live book's decision
                                                                 # per alert (read-only export, no outcome columns)
Writes reports/alert_path/{period}.json and {period}_events.csv, and prints the tables.
"""
from __future__ import annotations

import argparse
import json
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd

RUN_ID = "alert-path-diagnostic-v1"
HORIZONS = (5, 15, 30, 60)                      # minutes after the entry; with "close" the whole registered set
RUNUPS = (5, 15, 60)                            # minutes before the posting
HOLD_MIN, STOP, LOCATE = 60, 0.20, 0.005        # the registered short (prereg_alert_fade_2026-11-01)
DEV = (date(2025, 1, 3), date(2026, 6, 30))
HELD_OUT = (date(2026, 7, 1), date(2026, 10, 29))   # never read
FWD_START = date(2026, 10, 30)
ENTRY_V2 = "2026-11-25"                         # live-entry-v2
SEED, N_BOOT, MIN_N = 20261209, 2000, 30
OUT = Path("reports/alert_path")
ET = "America/New_York"
BAR = pd.Timedelta(minutes=1)


# ---- one event ---------------------------------------------------------------------------------------------------
def measure(b: pd.DataFrame, posted: pd.Timestamp, t0: pd.Timestamp, entry: float) -> dict:
    """Every registered measure of one event. ``b``: that session's one-minute bars (ts UTC ascending; open, high,
    low, close numeric; segment). ``posted``: the alert's posting time; ``t0`` / ``entry``: the registered entry bar's
    start and open. Missing inputs give NaN, never a guess."""
    out: dict = {"lag_s": (t0 - posted).total_seconds()}
    done = b[b.ts + BAR <= posted]                               # bars complete at or before the posting
    p_t = float(done.close.iloc[-1]) if len(done) else np.nan
    for k in RUNUPS:
        old = b[b.ts + BAR <= posted - pd.Timedelta(minutes=k)]
        out[f"runup_{k}"] = p_t / float(old.close.iloc[-1]) - 1 if len(old) and p_t == p_t else np.nan
    out["delay"] = entry / p_t - 1 if p_t == p_t and p_t > 0 else np.nan
    rth = b[b.segment == "rth"]
    # Correction 2026-12-09, after the run (found while explaining 190 forward events against 184 scored): an entry
    # bar AFTER the session's regular close has no regular-hours price after it (six events of the half day
    # 2026-11-27, which closed at 13:00 ET). The first version fell through to "the last close", a price from BEFORE
    # the entry, and reported it as the horizon result. Such an event has no horizon figure, as it has no rule result.
    last = float(rth.close.iloc[-1]) if len(rth) and bool((rth.ts >= t0).any()) else np.nan
    for h in HORIZONS:
        j = int(rth.ts.searchsorted(t0 + pd.Timedelta(minutes=h), side="left"))
        px = float(rth.open.iloc[j]) if j < len(rth) else last
        out[f"long_{h}"] = px / entry - 1
    out["long_close"] = last / entry - 1
    w = rth[(rth.ts >= t0) & (rth.ts < t0 + pd.Timedelta(minutes=HOLD_MIN))]
    if w.empty:
        return {**out, "low": np.nan, "high": np.nan, "t_low": np.nan, "t_high": np.nan, "rule_gross": np.nan,
                "nostop_gross": np.nan, "stopped": np.nan}
    lo, hi = int(w.low.to_numpy().argmin()), int(w.high.to_numpy().argmax())
    out["low"] = (entry - float(w.low.iloc[lo])) / entry         # best point of a short, as a share of the entry
    out["high"] = (float(w.high.iloc[hi]) - entry) / entry       # worst point of a short = best point of a long
    out["t_low"] = (w.ts.iloc[lo] - t0).total_seconds() / 60
    out["t_high"] = (w.ts.iloc[hi] - t0).total_seconds() / 60
    lvl = entry * (1 + STOP)
    hit = np.flatnonzero(w.high.to_numpy() >= lvl)
    cover = float(max(lvl, w.open.iloc[hit[0]])) if len(hit) else float(w.close.iloc[-1])    # alert_fade_test.cover
    out["rule_gross"] = (entry - cover) / entry
    out["nostop_gross"] = (entry - float(w.close.iloc[-1])) / entry
    out["stopped"] = float(len(hit) > 0)
    return out


def add_nets(t: pd.DataFrame) -> pd.DataFrame:
    """Direction-specific nets: a long pays the modeled spread; a short pays it and the ASSUMED 0.5% locate."""
    t = t.copy()
    for h in (*HORIZONS, "close"):
        t[f"short_{h}"] = -t[f"long_{h}"]
        t[f"long_net_{h}"] = t[f"long_{h}"] - t.cost_rt
        t[f"short_net_{h}"] = t[f"short_{h}"] - t.cost_rt - LOCATE
    t["rule_net"] = t.rule_gross - t.cost_rt - LOCATE
    return t


# ---- summaries ---------------------------------------------------------------------------------------------------
def boot_ci(x: np.ndarray, sessions: np.ndarray, rng: np.random.Generator) -> tuple[float, float] | None:
    """95% interval of the mean by session bootstrap (whole sessions drawn with replacement)."""
    ok = ~np.isnan(x)
    x, sessions = x[ok], sessions[ok]
    if len(x) < MIN_N:
        return None
    codes, _ = pd.factorize(sessions)
    k = codes.max() + 1
    sums, cnts = np.bincount(codes, weights=x, minlength=k), np.bincount(codes, minlength=k)
    draw = rng.integers(0, k, size=(N_BOOT, k))
    means = sums[draw].sum(1) / cnts[draw].sum(1)
    return float(np.quantile(means, 0.025)), float(np.quantile(means, 0.975))


def summary(x: pd.Series, sessions: pd.Series, rng: np.random.Generator) -> dict:
    v = x.to_numpy(float)
    ok = ~np.isnan(v)
    n = int(ok.sum())
    if n == 0:
        return {"n": 0}
    out = {"n": n, "mean": float(v[ok].mean())}
    if n < MIN_N:
        return {**out, "too_few": True}
    ci = boot_ci(v, sessions.to_numpy(), rng)
    return {**out, "median": float(np.median(v[ok])), "pos": float((v[ok] > 0).mean()),
            "p05": float(np.quantile(v[ok], 0.05)), "p95": float(np.quantile(v[ok], 0.95)),
            "lo": ci[0] if ci else None, "hi": ci[1] if ci else None}


def trimmed(x: np.ndarray, share: float, best: bool) -> float:
    """Mean without the best (or worst) ``share`` of events (at least one event removed)."""
    x = np.sort(x[~np.isnan(x)])
    k = max(1, int(round(len(x) * share)))
    return float((x[:-k] if best else x[k:]).mean()) if len(x) > k else float("nan")


def derived(t: pd.DataFrame) -> dict:
    """The registered derived figures of section 4 (each a description of a sample)."""
    t = t.dropna(subset=["rule_gross"])
    if len(t) < MIN_N:
        return {"n": len(t), "too_few": True}
    big = t.low >= 0.05
    stopped = t.stopped == 1
    net = t.rule_net.to_numpy(float)
    return {
        "n": len(t),
        "capture": float(t.rule_gross.mean() / t.low.mean()) if t.low.mean() > 0 else None,
        "mean_best_point_short": float(t.low.mean()), "mean_best_point_long": float(t.high.mean()),
        "share_best_point_5pct": float(big.mean()),
        "gave_back_all": float((big & (t.rule_gross <= 0)).mean()),
        "gave_back_of_those": float((t.rule_gross[big] <= 0).mean()) if big.any() else None,
        "minute_of_low_median": float(t.t_low.median()), "low_in_first_10": float((t.t_low < 10).mean()),
        "minute_of_high_median": float(t.t_high.median()), "high_in_first_10": float((t.t_high < 10).mean()),
        "stopped_share": float(stopped.mean()),
        "stopped_then_right": float((t.nostop_gross[stopped] > 0).mean()) if stopped.any() else None,
        "stopped_n": int(stopped.sum()),
        "rule_net_mean": float(net.mean()),
        "without_best_1pct": trimmed(net, 0.01, True), "without_best_5pct": trimmed(net, 0.05, True),
        "without_worst_1pct": trimmed(net, 0.01, False), "without_worst_5pct": trimmed(net, 0.05, False),
    }


MEASURES = ([f"runup_{k}" for k in RUNUPS] + ["delay", "lag_s"]
            + [f"{side}{net}_{h}" for side in ("long", "short") for net in ("", "_net") for h in (*HORIZONS, "close")]
            + ["rule_gross", "nostop_gross", "rule_net", "low", "high", "t_low", "t_high", "cost_rt", "entry"])


def bucket_time(entry_ts: pd.Series) -> pd.Series:
    et = entry_ts.dt.tz_convert(ET)
    m = et.dt.hour * 60 + et.dt.minute
    return pd.Series(np.select([m < 11 * 60, m < 14 * 60], ["before 11:00", "11:00-14:00"], "after 14:00"), index=entry_ts.index)


def bucket_price(entry: pd.Series) -> pd.Series:
    return pd.Series(np.select([entry < 2, entry < 5], ["$1-2", "$2-5"], "$5-50"), index=entry.index)


def strata(t: pd.DataFrame) -> dict[str, pd.Series]:
    out = {"all events": pd.Series(True, index=t.index)}
    for name in ("news", "no news", "news unknown"):
        out[f"news: {name}"] = t.news == name
    for col, label in (("tod", "time"), ("band", "price")):
        for v in sorted(t[col].unique()):
            out[f"{label}: {v}"] = t[col] == v
    if "action" in t:
        for v in sorted(t.action.unique()):
            out[f"live book: {v}"] = t.action == v
        for v in sorted(t.borrow.unique()):
            out[f"borrow listing: {v}"] = t.borrow == v
        out[f"sessions before {ENTRY_V2}"] = t.session.astype(str) < ENTRY_V2
        out[f"sessions from {ENTRY_V2}"] = t.session.astype(str) >= ENTRY_V2
    return out


def mix(t: pd.DataFrame) -> dict:
    """Who the events are, before any outcome: shares by kind, time and price, and the run-up and delay."""
    share = lambda s: {str(k): round(float(v), 4) for k, v in s.value_counts(normalize=True).sort_index().items()}  # noqa: E731
    q = lambda s: {p: float(s.quantile(p / 100)) for p in (10, 25, 50, 75, 90)}                                    # noqa: E731
    return {"n": len(t), "sessions": int(t.session.nunique()), "per_session": len(t) / max(1, t.session.nunique()),
            "kind": share(t.alert_type), "time": share(t.tod), "price": share(t.band), "news": share(t.news),
            "runup_15": q(t.runup_15.dropna()), "runup_60": q(t.runup_60.dropna()), "delay": q(t.delay.dropna()),
            "lag_s": q(t.lag_s), "entry": q(t.entry), "cost_rt": q(t.cost_rt)}


def report(t: pd.DataFrame) -> dict:
    rng = np.random.default_rng(SEED)
    res: dict = {"run_id": RUN_ID, "mix": mix(t), "strata": {}, "derived": {}}
    for name, mask in strata(t).items():
        g = t[mask]
        res["strata"][name] = {"n": len(g), "sessions": int(g.session.nunique()),
                               **{m: summary(g[m], g.session, rng) for m in MEASURES}}
        res["derived"][name] = derived(g)
    return res


# ---- the events of each period -----------------------------------------------------------------------------------
def _bars(store, symbol: str, session) -> pd.DataFrame:
    d = session if isinstance(session, date) else date.fromisoformat(str(session))
    f = store.read_frame(symbol, d, d)
    if f.empty:
        return f
    f = f.assign(ts=pd.to_datetime(f.ts, utc=True))
    for c in ("open", "high", "low", "close"):
        f[c] = pd.to_numeric(f[c])
    return f.sort_values("ts").reset_index(drop=True)


def run_events(ev: pd.DataFrame, store) -> pd.DataFrame:
    rows = []
    for r in ev.itertuples(index=False):
        b = _bars(store, r.symbol, r.session)
        m = measure(b, pd.Timestamp(r.posted_at), pd.Timestamp(r.entry_ts), float(r.entry)) if not b.empty else {}
        rows.append(m)
    t = pd.concat([ev.reset_index(drop=True), pd.DataFrame(rows)], axis=1)
    t = add_nets(t)
    t["tod"], t["band"] = bucket_time(pd.to_datetime(t.entry_ts, utc=True)), bucket_price(t.entry)
    return t


def in_held_out(session) -> bool:
    d = session if isinstance(session, date) else date.fromisoformat(str(session))
    return HELD_OUT[0] <= d <= HELD_OUT[1]


def dev_events() -> pd.DataFrame:
    """The fade's development events with their company-news label. The held-out rows are dropped by date before
    anything else is read from them."""
    e = pd.read_csv("reports/telegram/trades_pooled_first.csv", usecols=[
        "symbol", "alert_type", "posted_at", "session", "status", "entry_ts", "entry", "cost_rt", "split"])
    e = e[(e.split == "train") & ~e.session.map(in_held_out)]
    n = pd.read_csv("reports/fade_news/dev_events.csv", usecols=["symbol", "session", "posted_at", "net", "news_own"])
    e = e.merge(n, on=["symbol", "session", "posted_at"], how="inner", validate="one_to_one")
    e["posted_at"], e["entry_ts"] = pd.to_datetime(e.posted_at, utc=True), pd.to_datetime(e.entry_ts, utc=True)
    e["news"] = np.where((e.alert_type == "news") | (e.news_own == True), "news", "no news")       # noqa: E712
    return e.rename(columns={"net": "published_net"}).sort_values("posted_at").reset_index(drop=True)


ACTIONS = (("news (no-news rule", "filtered: news"), ("not the stock's event today", "filtered: news"),
           ("beta", "filtered: other rule"), ("alerted in the prior", "filtered: other rule"),
           ("no shares to borrow", "refused: borrow"), ("too few shares to borrow", "refused: borrow"),
           ("borrow unknown", "refused: borrow"))


def action(status, reason) -> str:
    """What the live book did with the alert, from its stored status and reason (no outcome is read)."""
    if not isinstance(status, str):
        return "no live row"
    if status == "settled":
        return "short taken"
    r = str(reason or "")
    return next((label for key, label in ACTIONS if r.startswith(key)), "operational")


def fwd_events(store, live: pd.DataFrame | None, end: date) -> pd.DataFrame:
    from alert_fade_forward import CHANNEL, DB, forward_events
    from telegram_alert_test import load_alerts

    e = forward_events(load_alerts(DB, CHANNEL), store, end, fill_bars=False)
    e = e[~e.session.map(in_held_out) & (e.session >= str(FWD_START))].copy()
    e["posted_at"], e["entry_ts"] = pd.to_datetime(e.posted_at, utc=True), pd.to_datetime(e.entry_ts, utc=True)
    if live is None:
        live = pd.DataFrame(columns=["symbol", "posted_at", "status", "reason", "ib_avail", "ib_fee", "news_own",
                                     "created_at", "est_entry", "est_entry_at"])
    live = live.assign(posted_at=pd.to_datetime(live.posted_at, utc=True, format="ISO8601"))
    live = live.sort_values("id").drop_duplicates(["symbol", "posted_at"]) if "id" in live else live
    live = live.rename(columns={"status": "live_status", "reason": "live_reason"})
    keep = ["symbol", "posted_at", "live_status", "live_reason", "ib_avail", "ib_fee", "news_own", "created_at",
            "est_entry", "est_entry_at"]
    e = e.merge(live[keep], on=["symbol", "posted_at"], how="left", validate="one_to_one")
    for c in ("ib_avail", "ib_fee", "news_own"):
        e[c] = pd.to_numeric(e[c], errors="coerce")
    e["action"] = [action(s, r) for s, r in zip(e.live_status, e.live_reason)]
    e["borrow"] = np.select([e.ib_avail.isna(), e.ib_avail > 0], ["unknown", "listed"], "none listed")
    e["news"] = np.select([(e.alert_type == "news") | (e.news_own == 1), e.news_own == 0], ["news", "no news"], "news unknown")
    made = pd.to_datetime(e.created_at, utc=True, format="ISO8601", errors="coerce")
    e["receipt_s"] = (made - e.posted_at).dt.total_seconds()
    took = pd.to_datetime(e.est_entry_at, utc=True, format="ISO8601", errors="coerce")
    e["live_entry_s"] = (took - e.posted_at).dt.total_seconds()
    e["live_entry_vs_registered"] = pd.to_numeric(e.est_entry, errors="coerce") / e.entry - 1
    return e.sort_values("posted_at").reset_index(drop=True)


# ---- baseline reconciliation (registration, section 6) -----------------------------------------------------------
def reconcile_dev(t: pd.DataFrame) -> dict:
    d = (t.rule_net - t.published_net).abs()
    bad = int((d > 1e-9).sum() + t.rule_net.isna().sum())
    return {"events": len(t), "not_equal": bad, "max_abs_diff": float(d.max()), "mean_rule_net": float(t.rule_net.mean()),
            "published_mean": float(t.published_net.mean()), "ok": bool(bad == 0)}


def reconcile_fwd(t: pd.DataFrame, path: Path = Path("reports/alert_fade/forward.csv")) -> dict:
    f = pd.read_csv(path)
    m = t.assign(session=t.session.astype(str)).merge(f, on=["symbol", "session"], how="outer", suffixes=("", "_pub"),
                                                      indicator=True)
    both, here = m[m._merge == "both"], m[m._merge == "left_only"]
    dg, dn = (both.rule_gross - both.gross).abs(), (both.rule_net - both.net).abs()
    bad = int((dg > 1e-9).sum() + (dn > 1e-9).sum() + both.rule_gross.isna().sum())
    # The published record leaves out an event with no regular-hours bar in its 60 minutes ("without bars"). Such an
    # event has no rule result here either; one that HAS a result here and is not published is a mismatch.
    unscored = int(here.rule_gross.isna().sum())
    return {"events": len(t), "published": len(f), "only_here": len(here), "only_here_without_a_window": unscored,
            "only_published": int((m._merge == "right_only").sum()), "not_equal": bad,
            "ok": bool(bad == 0 and unscored == len(here) and not (m._merge == "right_only").any())}


def funnel(period: str, end: date | None = None) -> dict:
    """COUNTS of the period's alerts that were not events, by reason (no outcome)."""
    from alert_fade_forward import CHANNEL, DB
    from sgt.intraday.store import ParquetBarStore
    from telegram_alert_test import CELL_OF, attach_trades, load_alerts

    a = load_alerts(DB, CHANNEL)
    lo, hi = (DEV if period == "dev" else (FWD_START, end))
    a = a[(a.session >= lo) & (a.session <= hi)]
    t = attach_trades(a[["symbol", "alert_type", "posted_at", "has_news", "session"]], ParquetBarStore("data/alpaca"))
    cell = t.alert_type.map(CELL_OF).notna()
    ok = cell & (t.status == "ok") & t.primary_window & t.entry.between(1, 50)
    first = ~t[ok].sort_values("posted_at").duplicated(["symbol", "session"])
    return {"alerts": len(t), "not a tested kind": int((~cell).sum()), "no bars": int((cell & (t.status == "no_bars")).sum()),
            "no entry bar within 5 min": int((cell & (t.status == "no_entry")).sum()),
            "entry outside 09:30-15:44": int((cell & (t.status == "ok") & ~t.primary_window).sum()),
            "price outside $1-50": int((cell & (t.status == "ok") & t.primary_window & ~t.entry.between(1, 50)).sum()),
            "later alert of the same stock that day": int((~first).sum()), "events": int(first.sum())}


def fmt(s: dict, pct: bool = True) -> str:
    if not s.get("n"):
        return "-"
    f = (lambda v: f"{v:+.2%}") if pct else (lambda v: f"{v:.1f}")
    if s.get("too_few"):
        return f"{f(s['mean'])} (n {s['n']}, too few)"
    ci = f" [{f(s['lo'])}, {f(s['hi'])}]" if s.get("lo") is not None else ""
    return f"{f(s['mean'])}{ci}"


def print_tables(res: dict) -> None:
    hs = (*HORIZONS, "close")
    print("\n| stratum | n | sessions | run-up 15 | delay | rule short net | "
          + " | ".join(f"short net {h}" for h in hs) + " | " + " | ".join(f"long net {h}" for h in hs) + " |")
    print("|" + "---|" * (6 + 2 * len(hs)))
    for name, s in res["strata"].items():
        print(f"| {name} | {s['n']} | {s['sessions']} | {fmt(s['runup_15'])} | {fmt(s['delay'])} | {fmt(s['rule_net'])} | "
              + " | ".join(fmt(s[f"short_net_{h}"]) for h in hs) + " | " + " | ".join(fmt(s[f"long_net_{h}"]) for h in hs) + " |")
    print("\n| stratum | short gross 5 / 15 / 30 / 60 / close | rule gross | no-stop gross | best point short | best point long | cost |")
    print("|---|---|---|---|---|---|---|")
    for name, s in res["strata"].items():
        print(f"| {name} | " + " / ".join(fmt(s[f"short_{h}"]) for h in hs) + f" | {fmt(s['rule_gross'])} | "
              f"{fmt(s['nostop_gross'])} | {fmt(s['low'])} | {fmt(s['high'])} | {fmt(s['cost_rt'])} |")
    print("\nderived:")
    for name, d in res["derived"].items():
        print(f"  {name}: {json.dumps({k: (round(v, 4) if isinstance(v, float) else v) for k, v in d.items()})}")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("period", choices=("dev", "fwd"))
    ap.add_argument("--live", type=Path, help="fwd: the live book's decision rows (csv, no outcome columns)")
    ap.add_argument("--check", action="store_true", help="baseline reconciliation and counts only: no new figure")
    a = ap.parse_args()
    from megacap_forward import last_complete_session
    from sgt.intraday.store import ParquetBarStore

    store = ParquetBarStore("data/alpaca")
    end = last_complete_session(pd.Timestamp.now(tz=ET).to_pydatetime())
    if a.period == "dev":
        t = run_events(dev_events(), store)
        rec = reconcile_dev(t)
    else:
        live = pd.read_csv(a.live) if a.live else None
        t = run_events(fwd_events(store, live, end), store)
        rec = reconcile_fwd(t)
    print(f"{RUN_ID} {a.period}: {len(t)} events, sessions {t.session.min()} .. {t.session.max()}")
    print("baseline reconciliation:", json.dumps(rec))
    if not rec["ok"]:
        print("STOPPED: the harness does not reproduce the published baseline; no new figure is computed")
        return 2
    fun = funnel(a.period, end)
    print("funnel (counts):", json.dumps(fun))
    if a.check:
        return 0
    res = {**report(t), "period": a.period, "reconciliation": rec, "funnel": fun,
           "sessions": [str(t.session.min()), str(t.session.max())]}
    if a.period == "fwd":
        took = t[t.action == "short taken"]
        res["live_timing"] = {
            "receipt_s": {p: float(t.receipt_s.quantile(p / 100)) for p in (50, 90, 99)} if t.receipt_s.notna().any() else None,
            "live_entry_s": {p: float(took.live_entry_s.quantile(p / 100)) for p in (50, 90)} if len(took) else None,
            "live_entry_vs_registered": {"n": int(took.live_entry_vs_registered.notna().sum()),
                                         "mean": float(took.live_entry_vs_registered.mean()),
                                         "median": float(took.live_entry_vs_registered.median())} if len(took) else None,
            "listed_fee_median": float(t.ib_fee[t.borrow == "listed"].median()) if (t.borrow == "listed").any() else None}
        print("live timing:", json.dumps(res["live_timing"]))
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / f"{a.period}.json").write_text(json.dumps(res, indent=1, default=str))
    t.to_csv(OUT / f"{a.period}_events.csv", index=False)
    print("mix:", json.dumps(res["mix"], default=str))
    print_tables(res)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
