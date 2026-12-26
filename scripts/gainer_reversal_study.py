"""Shorting the day's large gainers into the close, only where shares are listed (`gainer-reversal-lendable-v1`).

Registration: docs/findings/prereg_gainer_reversal_lendable_2026-12-26.md (frozen before this file existed).

    python scripts/gainer_reversal_study.py fetch     # daily bars of the universe into the cache (no outcome)
    python scripts/gainer_reversal_study.py dev       # the development gate, ONCE (price only, 2025-07 .. 2026-10)

`decide` (the lendable sample) is a separate module, written only after a development pass. Report only: nothing
here changes a book. Every result file is created exclusively: a second run refuses.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd

CACHE = Path("data/gainer_reversal")
OUT = Path("reports/gainer_reversal")
DEV = ("2025-07-01", "2026-10-30")
FETCH = ("2025-06-02", "2026-12-24")                 # one fetch serves both legs; dev reads only up to its own exits
GAIN, PRICE, USD_VOL, GAP = 0.30, (1.0, 50.0), 1_000_000.0, 6
COST_DEV = 0.015
HORIZONS = {"S1": 1, "S5": 5}
ALPHA, SEED, N_BOOT, MIN_DEV = 0.05 / 2, 20261226, 10_000, 300
CLIP = (-0.95, 3.0)
EXCHANGES = {"NYSE", "NASDAQ", "AMEX"}
NAME_DROP = re.compile(r"\b(fund|etf|etn|trust|notes?|warrants?|units?|rights?|preferred)\b", re.I)
CHUNK, PAGE, THROTTLE, TIMEOUT, RETRIES, MAX_PAGES = 100, 10_000, 0.32, 30.0, 5, 400
MAX_ASSETS = 60_000
LATE_EXIT = 5                                        # sessions a missing exit close may be replaced by the next one
FORWARD = Path("reports/alert_fade/forward.csv")     # the sealed study's record: keys only (symbol, session)
APART = 5                                            # sessions either side of a channel alert day that are dropped


def common_stock(asset: dict) -> bool:
    """The registered universe filter on one vendor asset row. Hostile bytes: anything not as expected is dropped."""
    sym, name = asset.get("symbol"), asset.get("name")
    if not isinstance(sym, str) or not isinstance(name, str) or asset.get("exchange") not in EXCHANGES:
        return False
    if not sym.isalpha() or not sym.isupper() or len(sym) > 5 or (len(sym) == 5 and sym[-1] in "WRU"):
        return False
    return NAME_DROP.search(name) is None


def _client():
    from sgt.intraday.sources import _alpaca_headers
    from sgt.ops import vendor_budget

    return vendor_budget.client(vendor_budget.BACKGROUND, headers=_alpaca_headers(), timeout=TIMEOUT)   # counted, yields to the books


def _get(client, url: str, params: dict):
    import httpx

    for attempt in range(RETRIES):
        time.sleep(THROTTLE)
        try:
            r = client.get(url, params=params)
        except httpx.TransportError:
            time.sleep(2.0 * 2 ** attempt)
            continue
        if r.status_code == 200:
            return r.json()
        if r.status_code not in (429, 500, 502, 503, 504):
            raise RuntimeError(f"request refused: HTTP {r.status_code}")
        time.sleep(2.0 * 2 ** attempt)
    raise RuntimeError("request failed after retries")


def universe(client) -> list[str]:
    from sgt.config import get_settings

    path = CACHE / "universe.json"
    if path.exists():
        return json.loads(path.read_text())
    rows = _get(client, get_settings().alpaca_paper_url.rstrip("/") + "/v2/assets", {"asset_class": "us_equity", "status": "all"})
    if not isinstance(rows, list) or len(rows) > MAX_ASSETS:
        raise RuntimeError("asset list: not a list or too long")
    syms = sorted({a["symbol"] for a in rows if isinstance(a, dict) and common_stock(a)})
    CACHE.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(syms))
    return syms


def parse_bars(payload: dict) -> list[tuple]:
    """One page of the multi-symbol daily endpoint -> (symbol, day, open, high, low, close, volume) rows. A malformed
    row is dropped, never repaired."""
    out = []
    bars = payload.get("bars") if isinstance(payload, dict) else None
    if not isinstance(bars, dict):
        return out
    for sym, rows in bars.items():
        if not isinstance(sym, str) or not isinstance(rows, list):
            continue
        for r in rows:
            try:
                o, h, lo, c, v = (float(r[k]) for k in ("o", "h", "l", "c", "v"))
                day = str(r["t"])[:10]
            except (KeyError, TypeError, ValueError):
                continue
            if min(o, h, lo, c) > 0 and h >= lo and v >= 0 and np.isfinite([o, h, lo, c, v]).all() and len(day) == 10:
                out.append((sym, day, o, h, lo, c, v))
    return out


def fetch_daily(client, symbols: list[str], adjustment: str, start: str = FETCH[0], end: str = FETCH[1],
                tag: str = "daily") -> pd.DataFrame:
    """Daily bars of ``symbols`` (cached per chunk under ``tag``: one tag per symbol list, or the cache of one list
    answers for another). ``adjustment``: ``raw`` or ``split``."""
    from sgt.config import get_settings

    url = get_settings().alpaca_data_url.rstrip("/") + "/v2/stocks/bars"
    folder = CACHE / f"{tag}_{adjustment}_{start}_{end}"
    folder.mkdir(parents=True, exist_ok=True)
    frames = []
    for i in range(0, len(symbols), CHUNK):
        path = folder / f"{i // CHUNK:04d}.parquet"
        if not path.exists():
            rows, token = [], None
            for _ in range(MAX_PAGES):
                p = {"symbols": ",".join(symbols[i:i + CHUNK]), "timeframe": "1Day", "start": start, "end": end,
                     "adjustment": adjustment, "feed": "sip", "limit": PAGE}
                if token:
                    p["page_token"] = token
                j = _get(client, url, p)
                rows += parse_bars(j)
                token = j.get("next_page_token") if isinstance(j, dict) else None
                if not isinstance(token, str) or not token:
                    break
            else:
                raise RuntimeError("daily bars: more pages than the bound")
            pd.DataFrame(rows, columns=["symbol", "day", "open", "high", "low", "close", "volume"]).to_parquet(path)
        frames.append(pd.read_parquet(path))
    out = pd.concat(frames, ignore_index=True).drop_duplicates(["symbol", "day"])
    if not set(out.symbol) <= set(symbols):
        raise RuntimeError(f"cache under {folder} holds symbols that were not asked for")
    return out


def panel(raw: pd.DataFrame, adj: pd.DataFrame) -> pd.DataFrame:
    """One row per symbol-day with raw and split-adjusted prices and the day's adjusted gain."""
    p = raw.merge(adj[["symbol", "day", "close", "low"]].rename(columns={"close": "adj_close", "low": "adj_low"}),
                  on=["symbol", "day"], how="inner", validate="one_to_one").sort_values(["symbol", "day"])
    prev = p.groupby("symbol").adj_close.shift(1)
    p["gain"] = p.adj_close / prev - 1
    return p.reset_index(drop=True)


def alert_keys(path: Path = FORWARD) -> set[tuple[str, str]]:
    """(symbol, session) of every row of the channel's forward record. No other column is read."""
    k = pd.read_csv(path, usecols=["symbol", "session"], dtype=str).dropna()
    return set(zip(k.symbol, k.session.str[:10]))


def near_alert(symbol: str, i: int, keys: dict[str, list[int]]) -> bool:
    return any(abs(i - j) <= APART for j in keys.get(symbol, ()))


def dev_events(p: pd.DataFrame, sessions: list[str], keys: set[tuple[str, str]], first: str = DEV[0],
               last: str = DEV[1]) -> pd.DataFrame:
    """The registered development events with their S1 / S5 short returns before cost (clipped).

    Exit close of D+k: the session calendar's k-th session after D. A stock with no bar that day (a halt) takes its
    next close within ``LATE_EXIT`` sessions; none: the horizon is unresolved for that event (counted, not scored)."""
    idx = {d: i for i, d in enumerate(sessions)}
    q = p[p.day.isin(idx)].copy()
    q["i"] = q.day.map(idx)
    q = q.sort_values(["symbol", "i"])
    q.loc[q.groupby("symbol").i.diff() != 1, "gain"] = np.nan      # a day's gain: the previous session must be on file
    hit = q[(q.gain >= GAIN) & q.close.between(*PRICE) & (q.close * q.volume >= USD_VOL)].sort_values(["symbol", "i"])
    keep, last_i = [], {}
    for r in hit.itertuples():                      # the first such day of a symbol in any GAP sessions
        if r.symbol not in last_i or r.i - last_i[r.symbol] >= GAP:
            keep.append(r.Index)
        last_i[r.symbol] = r.i
    ev = hit.loc[keep]
    by_sym: dict[str, list[int]] = {}
    for sym, day in keys:
        if day in idx:
            by_sym.setdefault(sym, []).append(idx[day])
    ev = ev[(ev.day >= first) & (ev.day <= last)]
    ev = ev[np.array([not near_alert(s, i, by_sym) for s, i in zip(ev.symbol, ev.i)], dtype=bool)].copy()
    closes = {s: g.set_index("i").adj_close for s, g in q[q.symbol.isin(ev.symbol.unique())].groupby("symbol")}
    for name, k in HORIZONS.items():
        out = []
        for r in ev.itertuples():
            c = closes[r.symbol]
            later = c[(c.index >= r.i + k) & (c.index <= r.i + k + LATE_EXIT)]
            out.append(float(np.clip(-(later.iloc[0] / r.adj_close - 1), *CLIP)) if len(later) else np.nan)
        ev[name] = out
    return ev[["symbol", "day", "i", "close", "gain", *HORIZONS]].reset_index(drop=True)


def market_leg(iwm: pd.DataFrame, sessions: list[str], i: pd.Series, k: int) -> np.ndarray:
    """IWM's close-to-close return from session ``i`` to ``i + k`` (the hedge that is added to a short's result)."""
    c = iwm.set_index("day").close.reindex(sessions).to_numpy(float)
    j = np.minimum(i.to_numpy(int) + k, len(c) - 1)
    return c[j] / c[i.to_numpy(int)] - 1


def boot(values: np.ndarray, days: np.ndarray, alpha: float = ALPHA) -> dict:
    """Mean and the one-sided session-bootstrap lower bound (whole entry sessions, seed fixed). No bound = None."""
    ok = np.isfinite(values)
    v, d = values[ok], days[ok]
    if len(v) == 0:
        return {"n": 0, "sessions": 0, "mean": None, "lower": None}
    ud, inv = np.unique(d, return_inverse=True)
    if len(ud) < 2:
        return {"n": int(len(v)), "sessions": int(len(ud)), "mean": float(v.mean()), "lower": None}
    s, n = np.bincount(inv, weights=v), np.bincount(inv).astype(float)
    pick = np.random.default_rng(SEED).integers(0, len(ud), size=(N_BOOT, len(ud)))
    means = s[pick].sum(1) / n[pick].sum(1)
    return {"n": int(len(v)), "sessions": int(len(ud)), "mean": float(v.mean()), "lower": float(np.quantile(means, alpha))}


def dev_report(ev: pd.DataFrame, iwm: pd.DataFrame, sessions: list[str]) -> dict:
    days = ev.day.to_numpy()
    out = {"study": "gainer-reversal-lendable-v1", "leg": "development (price only; a gate, not evidence)",
           "window": list(DEV), "events": int(len(ev)), "symbols": int(ev.symbol.nunique()),
           "sessions": int(ev.day.nunique()), "cost_round_trip": COST_DEV, "horizons": {}}
    passed = []
    for name, k in HORIZONS.items():
        gross = ev[name].to_numpy(float)
        net = gross - COST_DEV
        hedged = net + market_leg(iwm, sessions, ev.i, k)
        b, h = boot(net, days), boot(hedged, days)
        ok = np.isfinite(gross)
        tot = net[ok].sum()
        gate = bool(h["n"] >= MIN_DEV and h["mean"] is not None and h["mean"] > 0 and h["lower"] is not None and h["lower"] > 0)
        out["horizons"][name] = {
            "unresolved": int((~ok).sum()), "gross_mean": float(np.nanmean(gross)) if ok.any() else None,
            "net": b, "hedged_net": h, "median_net": float(np.median(net[ok])) if ok.any() else None,
            "win_share": float((net[ok] > 0).mean()) if ok.any() else None,
            "worse_than_minus_20pct": float((net[ok] < -0.20).mean()) if ok.any() else None,
            "worst_five": sorted(float(x) for x in np.sort(net[ok])[:5]),
            "five_best_share_of_total": float(np.sort(net[ok])[-5:].sum() / tot) if tot > 0 else None,
            "by_half": [boot(net[(days <= "2026-02-28")], days[days <= "2026-02-28"])["mean"],
                        boot(net[(days > "2026-02-28")], days[days > "2026-02-28"])["mean"]],
            "by_gain": {lab: boot(hedged[(ev.gain >= lo) & (ev.gain < hi)], days[(ev.gain >= lo) & (ev.gain < hi)])
                        for lab, lo, hi in (("30-50%", 0.3, 0.5), ("50-100%", 0.5, 1.0), ("100%+", 1.0, np.inf))},
            "gate": gate}
        if gate:
            passed.append(name)
    out["gate_passed_for"] = passed
    out["verdict"] = "GATE PASSED: the lendable sample may be read once for " + ", ".join(passed) if passed else \
        "NO GATE: the lendable sample stays unread; the idea is closed"
    return out


def load(client) -> tuple[pd.DataFrame, pd.DataFrame, list[str]]:
    syms = universe(client)
    p = panel(fetch_daily(client, syms, "raw"), fetch_daily(client, syms, "split"))
    iwm = fetch_daily(client, ["IWM"], "split", tag="iwm").sort_values("day")
    if iwm.day.duplicated().any() or len(iwm) < 250:
        raise RuntimeError("IWM: duplicate or too few sessions")
    return p, iwm, sorted(iwm.day.unique())


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("cmd", choices=("fetch", "dev"))
    a = ap.parse_args(argv)
    path = OUT / "result_dev.json"
    if a.cmd == "dev" and path.exists():
        print("refused: the development gate was already run (reports/gainer_reversal/result_dev.json)", file=sys.stderr)
        return 2
    with _client() as client:
        p, iwm, sessions = load(client)
    if a.cmd == "fetch":
        print(f"cached: {p.symbol.nunique()} symbols, {len(p)} symbol-days, {len(sessions)} sessions "
              f"{sessions[0]} .. {sessions[-1]} (no outcome computed)")
        return 0
    rep = dev_report(dev_events(p, sessions, alert_keys()), iwm, sessions)
    OUT.mkdir(parents=True, exist_ok=True)
    with open(path, "x", encoding="utf-8") as f:
        json.dump(rep, f, indent=2)
    print(json.dumps(rep, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
