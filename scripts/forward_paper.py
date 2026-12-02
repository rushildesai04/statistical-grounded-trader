"""Forward paper test: F1 dual momentum, F2 60/40 + trend filter, vs B 60/40.

Rules: docs/findings/prereg_forward_paper_2026-10-29.md. Virtual sleeves, no orders.

Usage:
    python scripts/forward_paper.py refresh     # download prices + Alpaca cross-check
    python scripts/forward_paper.py snapshot    # record this month's target weights (append-only)
    python scripts/forward_paper.py evaluate    # NAV / return / drawdown vs B, decision status

Data gate (2026-12-02, owner): ``refresh`` records whether tonight's prices passed (downloaded whole, cross-check run,
no symbol halted) in reports/forward/data_status.json. While they have not, ``snapshot`` evaluates NO new signal and
``evaluate`` reports nothing (the prereg: a failed cross-check "halts evaluation until resolved"). That is all the
gate does: it never writes a weight, so it neither flattens a sleeve nor renews one. The sleeves keep the weights
they hold (the registered mechanics between rebalances), the month's rebalance is recorded as PENDING with the reason
and the first night it was refused (reports/forward/pending.json; the nightly report counts the sessions), and every
night's job tries again. On 2026-12-01 the December snapshot was written minutes after SHY failed its cross-check.
"""
from __future__ import annotations

import argparse
import json
import os
import time
from datetime import date, datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import httpx
import numpy as np
import pandas as pd

from sgt.allocation.backtest import run as backtest
from sgt.allocation.signals import dual_momentum_top3, fixed, month_ends, sixty_forty_trend

CASH = "SHY"
F1_UNIVERSE = ["SPY", "IWM", "EFA", "EEM", "IEF", "TLT", "GLD", "DBC"]
SYMBOLS = F1_UNIVERSE + [CASH]
FIRST_SIGNAL = pd.Timestamp("2026-10-30")
DECISION_AFTER = pd.Timestamp("2027-10-29")
EARLY_ABANDON_DD_GAP = 0.10
COST_BP = 5.0
NAV0 = 100_000.0
MIN_CORR = 0.99
PRICES = Path("data/etf_yf/adj_close_forward.parquet")
OUT = Path("reports/forward")
STATUS_NAME = "data_status.json"       # in OUT: tonight's data gate, written by every refresh (also a failed one)
PENDING_NAME = "pending.json"          # in OUT: a month's rebalance that is due and has no snapshot, with the reason
DOWNLOAD_TRIES, DOWNLOAD_WAIT = 3, 20.0
SLEEVES = {  # name -> (universe incl. cash, strategy)
    "F1_dual_momentum": (SYMBOLS, dual_momentum_top3),
    "F2_6040_trend": (["SPY", "IEF", CASH], sixty_forty_trend),
    "B_6040": (["SPY", "IEF", CASH], fixed({"SPY": 0.6, "IEF": 0.4})),
}


def load_prices() -> pd.DataFrame:
    if not PRICES.exists():
        raise SystemExit(f"{PRICES} missing; run `refresh` first")
    return pd.read_parquet(PRICES)


def _write(path: Path, rec: dict) -> None:
    """Whole or not at all: a reader never sees half a status file."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.tmp")
    tmp.write_text(json.dumps(rec, indent=2))
    os.replace(tmp, path)


def write_status(ok: bool, reason: str, halted: list[str], through: str | None) -> None:
    _write(OUT / STATUS_NAME, {"ok": ok, "reason": reason, "halted": halted, "prices_through": through,
                    "checked_at": datetime.now(timezone.utc).isoformat()})


def data_problem(px: pd.DataFrame | None = None) -> str | None:
    """Why tonight's prices may not be used for a signal or an evaluation, or None when they passed. Fail closed:
    no status on record, an unreadable one, a failed one, or one that describes other prices than the file holds."""
    try:
        st = json.loads((OUT / STATUS_NAME).read_text())
    except (OSError, ValueError):
        return "no data check on record"
    if not st.get("ok"):
        return str(st.get("reason") or "data check failed")
    if px is not None and st.get("prices_through") != str(px.index[-1].date()):
        return f"the data check covers prices through {st.get('prices_through')}, the file holds {px.index[-1].date()}"
    return None


def download(sleep=time.sleep) -> pd.DataFrame | None:
    """The price download, tried DOWNLOAD_TRIES times. None when every try came back empty, partial or raised."""
    import yfinance as yf

    for k in range(DOWNLOAD_TRIES):
        try:
            raw = yf.download(SYMBOLS, start="2000-01-01", auto_adjust=True, progress=False, threads=False,
                              timeout=30)["Close"]
            if raw is not None and not raw.empty and not set(SYMBOLS) - set(raw.columns):
                return raw
            print(f"price download try {k + 1}: no / partial data")
        except Exception as exc:  # noqa: BLE001 - tried again, then reported and recorded as a failed data check
            print(f"price download try {k + 1} failed: {type(exc).__name__}")
        if k + 1 < DOWNLOAD_TRIES:
            sleep(DOWNLOAD_WAIT)
    return None


def refresh() -> int:
    raw = download()
    if raw is None:
        write_status(False, "price download returned no / partial data", [], None)
        raise SystemExit("yfinance returned no/partial data; prices NOT updated")
    raw.index = pd.to_datetime(raw.index).tz_localize(None)
    raw = raw[SYMBOLS].dropna(how="all")
    through = str(raw.index[-1].date())
    # Until the cross-check below has passed, these prices are not validated: a run killed after the write must not
    # leave last night's "ok" standing over tonight's file.
    write_status(False, "cross-check did not finish", [], through)
    PRICES.parent.mkdir(parents=True, exist_ok=True)
    raw.to_parquet(PRICES)
    print(f"prices: {raw.index[0].date()} .. {raw.index[-1].date()} -> {PRICES}")
    try:
        bad = cross_check(raw)
    except Exception as exc:
        write_status(False, f"cross-check could not run ({type(exc).__name__})", [], through)
        raise
    write_status(not bad, f"cross-check halted on {', '.join(bad)}" if bad else "ok", bad, through)
    return 1 if bad else 0


def _alpaca_daily(symbol: str, start: date) -> pd.Series:
    from sgt.config import get_settings
    from sgt.intraday.sources import _alpaca_headers

    url = get_settings().alpaca_data_url.rstrip("/") + "/v2/stocks/bars"
    from datetime import timedelta

    end = (datetime.now(timezone.utc) - timedelta(minutes=16)).isoformat()   # free plan: no SIP < 15 min old
    params = {"symbols": symbol, "timeframe": "1Day", "start": start.isoformat(), "end": end, "adjustment": "all",
              "feed": "sip", "limit": 10000}
    r = httpx.get(url, params=params, headers=_alpaca_headers(), timeout=20.0)
    r.raise_for_status()
    bars = (r.json().get("bars") or {}).get(symbol) or []
    s = pd.Series({pd.Timestamp(b["t"]).tz_convert("America/New_York").tz_localize(None).normalize(): float(b["c"])
                   for b in bars}, dtype=float)
    return s.sort_index()


def cross_check(px: pd.DataFrame) -> list[str]:
    """Daily-return correlation yfinance vs Alpaca over the forward window (>= 15 days needed)."""
    start = FIRST_SIGNAL.date()
    bad = []
    for s in SYMBOLS:
        a = _alpaca_daily(s, start)
        both = pd.concat([px[s], a], axis=1, keys=["yf", "alpaca"]).loc[FIRST_SIGNAL:].dropna()
        rets = both.pct_change().dropna()
        if len(rets) < 15:
            print(f"  {s}: cross-check n/a ({len(rets)} overlapping days)")
            continue
        c = float(rets.corr().iloc[0, 1])
        flag = "OK" if c >= MIN_CORR else "HALT"
        print(f"  {s}: corr {c:.4f} {flag}")
        if c < MIN_CORR:
            bad.append(s)
    if bad:
        print(f"HALT: {bad} disagree with Alpaca (< {MIN_CORR}); evaluation must not be reported")
    return bad


def target_weights(px: pd.DataFrame, signal: pd.Timestamp) -> dict[str, dict[str, float]]:
    out = {}
    for name, (universe, strat) in SLEEVES.items():
        w = strat(px[universe].loc[:signal].dropna(how="any"), CASH, signal).clip(lower=0.0)
        w[CASH] = max(0.0, 1.0 - float(w.sum()))
        out[name] = {k: round(float(v), 10) for k, v in w.items() if v > 0}
    return out


def completed_signals(px: pd.DataFrame) -> list[pd.Timestamp]:
    """Month-end closes >= FIRST_SIGNAL whose month is complete (a later trading day exists)."""
    idx = px.dropna(how="any").index
    return [t for t in month_ends(idx) if t >= FIRST_SIGNAL and (idx > t).any() and idx[idx > t][0].month != t.month]


def due_month(today: date) -> str | None:
    """The month whose rebalance is due and has no snapshot: this month, once its first session has come (the prereg
    executes at the first trading day's close). By the calendar, not by the price file: a failed download must not
    hide a rebalance that is due. None before the first forward month."""
    from sgt.intraday.calendar import default_calendar

    cal = default_calendar()
    first = next((date(today.year, today.month, k) for k in range(1, today.day + 1)
                  if cal.is_session(date(today.year, today.month, k))), None)
    month = f"{today:%Y-%m}"
    if first is None or pd.Timestamp(today) <= FIRST_SIGNAL or (OUT / f"{month}.json").exists():
        return None
    return month


def note_pending(today: date, why: str) -> None:
    """Record (once: the first night stays) that the due month's rebalance has no snapshot, or clear the record."""
    month = due_month(today)
    if month is None:
        (OUT / PENDING_NAME).unlink(missing_ok=True)
        return
    try:
        old = json.loads((OUT / PENDING_NAME).read_text())
    except (OSError, ValueError):
        old = {}
    since = old.get("since") if old.get("month") == month else str(today)
    _write(OUT / PENDING_NAME, {"month": month, "since": since, "reason": why, "checked_at": datetime.now(timezone.utc).isoformat()})
    print(f"REBALANCE PENDING for {month} since {since}: {why}. The sleeves keep the weights they hold; "
          "tomorrow night's job tries again.")


def snapshot(today: date | None = None) -> int:
    today = today or datetime.now(ZoneInfo("America/New_York")).date()
    px = load_prices()
    why = data_problem(px)
    if why:
        print(f"NO NEW SIGNAL: {why}. No snapshot is written from prices that did not pass the data check.")
        note_pending(today, why)
        return 0                      # the failed refresh was already logged and texted; this step did its job
    sigs = completed_signals(px)
    if not sigs:
        print("no completed month-end signal yet (first is 2026-10-30)")
        return 0
    OUT.mkdir(parents=True, exist_ok=True)
    for t in sigs:
        path = OUT / f"{(t + pd.offsets.MonthBegin(1)):%Y-%m}.json"
        if path.exists():
            continue  # append-only
        rec = {"signal_date": str(t.date()), "written_at": datetime.now(timezone.utc).isoformat(),
               "weights": target_weights(px, t)}
        _write(path, rec)
        print(f"wrote {path}: {rec['weights']}")
    note_pending(today, "the month-end signal is not complete in the price file")
    return 0


def _verify_snapshots(px: pd.DataFrame) -> list[str]:
    problems = []
    for path in sorted(OUT.glob("????-??.json")):
        rec = json.loads(path.read_text())
        now = target_weights(px, pd.Timestamp(rec["signal_date"]))
        for name, w in rec["weights"].items():
            keys = set(w) | set(now.get(name, {}))
            if any(abs(w.get(k, 0.0) - now.get(name, {}).get(k, 0.0)) > 1e-6 for k in keys):
                problems.append(f"{path.name} {name}: recorded {w} != recomputed {now.get(name)}")
    return problems


def sleeve_curves(px: pd.DataFrame) -> pd.DataFrame:
    curves = {}
    for name, (universe, strat) in SLEEVES.items():
        res = backtest(px[universe], CASH, strat, start=FIRST_SIGNAL, cost_bp=COST_BP)
        r = res.returns
        if len(res.weights):
            r = r.loc[res.weights.index[0]:]  # forward window starts at the first execution
        curves[name] = NAV0 * (1.0 + r).cumprod()
    return pd.DataFrame(curves)


TOM_FIRST_ENTRY = pd.Timestamp("2026-11-27")   # prereg_anomalies_2026-10-31 amendment F1


def tom_forward(px: pd.DataFrame) -> pd.DataFrame:
    """Turn-of-month SPY windows (anomaly A3) whose entry close is on/after TOM_FIRST_ENTRY."""
    from anomalies_study import turn_of_month

    spy = px["SPY"].dropna()
    tom, _ = turn_of_month(spy)
    if tom.empty:
        return tom
    entries = [spy.index[spy.index.get_loc(x) - 4] for x in tom.index]   # 4 sessions held
    return tom.assign(entry=entries).loc[lambda t: t.entry >= TOM_FIRST_ENTRY]


def evaluate() -> int:
    px = load_prices()
    why = data_problem(px)
    if why:        # prereg: a failed cross-check "halts evaluation until resolved (reported, never substituted)"
        print(f"EVALUATION NOT REPORTED: {why}.")
        return 0
    tom = tom_forward(px)
    print(f"turn-of-month forward (A3): {len(tom)} windows" +
          (f", mean net {tom.net.mean():+.3%}, cumulative {float((1 + tom.net).prod() - 1):+.2%}" if len(tom) else ""))
    problems = _verify_snapshots(px)
    for p in problems:
        print("SNAPSHOT MISMATCH:", p)
    nav = sleeve_curves(px).dropna()
    if len(nav) < 2:
        print("forward window has not started (first execution 2026-11-02)")
        return 1 if problems else 0
    dd = nav / nav.cummax() - 1.0
    month_end_dd = dd.groupby([dd.index.year, dd.index.month]).tail(1)
    print(f"forward window {nav.index[0].date()} .. {nav.index[-1].date()} ({len(nav)} days)")
    print(f"{'sleeve':18s} {'NAV':>12s} {'total':>8s} {'max_dd':>8s}")
    for c in nav:
        print(f"{c:18s} {nav[c].iloc[-1]:12,.0f} {nav[c].iloc[-1] / NAV0 - 1:8.2%} {dd[c].min():8.2%}")
    final = nav.index[-1] >= DECISION_AFTER
    b_tot, b_dd = nav["B_6040"].iloc[-1] / NAV0 - 1, dd["B_6040"].min()
    for c in ("F1_dual_momentum", "F2_6040_trend"):
        tot, mdd = nav[c].iloc[-1] / NAV0 - 1, dd[c].min()
        abandon = bool((month_end_dd[c] < month_end_dd["B_6040"] - EARLY_ABANDON_DD_GAP).any())
        ok = tot >= b_tot and mdd >= b_dd
        status = ("ABANDONED (drawdown > B + 10pp)" if abandon else
                  ("PASS" if ok else "FAIL") if final else f"interim: {'ahead' if ok else 'behind'} of B")
        print(f"{c}: {status}")
    return 1 if problems else 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("cmd", choices=["refresh", "snapshot", "evaluate"])
    args = ap.parse_args(argv)
    return {"refresh": refresh, "snapshot": snapshot, "evaluate": evaluate}[args.cmd]()


if __name__ == "__main__":
    raise SystemExit(main())
