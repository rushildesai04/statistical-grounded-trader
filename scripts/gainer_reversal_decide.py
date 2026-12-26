"""The decision leg of `gainer-reversal-lendable-v1`: the lendable sample, at standing quotes, with the list in hand.

Registration, amendment A1 (half days) and build choices: docs/findings/prereg_gainer_reversal_lendable_2026-12-26.md

    python scripts/gainer_reversal_decide.py prepare   # stores minute facts and quotes; prints COUNTS only
    python scripts/gainer_reversal_decide.py decide    # ONCE: computes from the stored data, writes the result

Report only. A quote is not a fill; a listed share is not a locate. Nothing here changes a book.
"""
from __future__ import annotations

import argparse
import binascii
import gzip
import io
import json
import math
import re
import sys
from datetime import date, timedelta
from pathlib import Path

import numpy as np
import pandas as pd

import gainer_reversal_study as g

D_FIRST, D_LAST = "2026-11-05", "2026-12-16"
LISTS = g.CACHE / "lists_2026-12-26.txt"            # the runner's lists in hand + the channel keys (read-only pull)
MINUTES, QUOTES = g.CACHE / "minute_facts.json", g.CACHE / "quotes.json"
RESULT = g.OUT / "result_decide.json"
USD, THRESH, SENS = 2500.0, 0.30, (0.20, 0.50)
RESTRICT, QUOTE_AGE, MAX_UNRESOLVED = -0.10 + 1e-9, 60.0, 0.02   # "10% or more": a fall of exactly 10% counts
MIN_EVENTS, MIN_SESSIONS = 100, 15
PLACEBO = (-0.05, 0.05)
DECIDE_MIN, QUOTE_MIN = 10, 5                       # minutes before the session's regular close (A1)
BASE = "https://data.alpaca.markets"
SYMBOL = re.compile(r"^[A-Z]{1,5}$")
MAX_LINE = 2_000_000


def read_lists(path: Path = LISTS) -> tuple[dict[str, pd.DataFrame | None], set[tuple[str, str]]]:
    """session -> the list in hand (indexed by symbol: avail, fee) or None (unknown); and the channel keys.
    Hostile bytes: a line that does not parse is an unknown list, never a guess."""
    lists: dict[str, pd.DataFrame | None] = {}
    keys: set[tuple[str, str]] = set()
    for line in path.read_text().splitlines():
        part = line.split(" ")
        if part[0] == "KEYS" and len(part) == 3:
            for pair in part[2].split(";"):
                s, _, d = pair.partition(",")
                if SYMBOL.match(s) and len(d) >= 10:
                    keys.add((s, d[:10]))
        elif part[0] == "LIST" and len(part) >= 3:
            lists[part[1]] = None
            if len(part) == 7 and len(part[6]) <= MAX_LINE:
                try:
                    df = pd.read_csv(io.BytesIO(gzip.decompress(binascii.unhexlify(part[6]))))
                    df = df[[isinstance(s, str) and bool(SYMBOL.match(s)) for s in df.symbol]]
                    df["avail"] = pd.to_numeric(df.avail, errors="coerce").fillna(0.0)
                    df["fee"] = pd.to_numeric(df.fee, errors="coerce")
                    lists[part[1]] = df.drop_duplicates("symbol").set_index("symbol")[["avail", "fee"]]
                except (ValueError, OSError, EOFError, AttributeError, KeyError, binascii.Error):
                    lists[part[1]] = None
    return lists, keys


def close_of(session: str) -> pd.Timestamp:
    from sgt.intraday.calendar import default_calendar

    return pd.Timestamp(default_calendar().bounds(date.fromisoformat(session)).rth_close).tz_convert("UTC")


def shown(lst: pd.DataFrame | None, symbol: str) -> tuple[float | None, float | None]:
    """(shares listed, annual fee %) in one list in hand; (None, None) when there is no list."""
    if lst is None:
        return None, None
    if symbol not in lst.index:
        return 0.0, None
    r = lst.loc[symbol]
    return float(r.avail), (None if pd.isna(r.fee) else float(r.fee))


def daily(p: pd.DataFrame, sessions: list[str]) -> pd.DataFrame:
    """The study panel with session index, split factor, adjusted high, previous close and the D-1 price test."""
    idx = {d: i for i, d in enumerate(sessions)}
    q = p[p.day.isin(idx)].copy()
    q["i"] = q.day.map(idx)
    q = q.sort_values(["symbol", "i"]).reset_index(drop=True)
    q["f"] = q.adj_close / q.close
    gap = q.groupby("symbol").i.diff()
    q["prev"] = q.groupby("symbol").adj_close.shift(1).where(gap == 1)
    q["gain"] = q.adj_close / q.prev - 1
    q["high_gain"] = q.high * q.f / q.prev - 1
    q["fell"] = q.adj_low / q.prev - 1 <= RESTRICT                       # that day's own trigger, from the daily low
    q["fell_prev"] = (q.groupby("symbol").fell.shift(1).where(gap == 1)).fillna(False).astype(bool)
    return q


def minute_facts(bars: list[dict], open_at: pd.Timestamp, decide_at: pd.Timestamp) -> dict | None:
    """Last price, low and dollar volume of the regular session through the minute before the decision."""
    last, low, usd, n = None, math.inf, 0.0, 0
    for b in bars if isinstance(bars, list) else []:
        try:
            t = pd.Timestamp(b["t"])
            c, lo, v = float(b["c"]), float(b["l"]), float(b["v"])
            vw = float(b.get("vw") or c)
        except (KeyError, TypeError, ValueError):
            continue
        if t.tzinfo is None or not (open_at <= t < decide_at) or not (c > 0 and lo > 0 and v >= 0 and vw > 0):
            continue
        if last is None or t >= last[0]:
            last = (t, c)
        low, usd, n = min(low, lo), usd + vw * v, n + 1
    return None if last is None else {"last": last[1], "low": low, "usd": usd, "n": n}


def detect(q: pd.DataFrame, facts: dict, thresh: float, keys: set[tuple[str, str]], sessions: list[str],
           first: str = D_FIRST, last: str = D_LAST) -> pd.DataFrame:
    """The events as they stood at the decision, from the minute facts. Columns: symbol, day, i, price, gain, f,
    restricted. First event of a symbol in six sessions; a symbol near a channel alert day never takes part."""
    rows = []
    for r in q[q.high_gain >= thresh].itertuples():
        m = facts.get(f"{r.symbol}|{r.day}")
        if not m:
            continue
        prevc = r.prev / r.f                                              # the previous close in D's own prices
        gain = m["last"] / prevc - 1
        if gain >= thresh and g.PRICE[0] <= m["last"] <= g.PRICE[1] and m["usd"] >= g.USD_VOL:
            rows.append({"symbol": r.symbol, "day": r.day, "i": r.i, "price": m["last"], "gain": gain, "f": r.f,
                         "restricted": bool(m["low"] / prevc - 1 <= RESTRICT or r.fell_prev),
                         "adj_close": r.adj_close})
    hit = pd.DataFrame(rows, columns=["symbol", "day", "i", "price", "gain", "f", "restricted", "adj_close"])
    hit = hit.sort_values(["symbol", "i"]).reset_index(drop=True)
    keep, last_i = [], {}
    for r in hit.itertuples():
        if r.symbol not in last_i or r.i - last_i[r.symbol] >= g.GAP:
            keep.append(r.Index)
        last_i[r.symbol] = r.i
    ev = hit.loc[keep]
    idx = {d: i for i, d in enumerate(sessions)}
    by_sym: dict[str, list[int]] = {}
    for sym, day in keys:
        if day in idx:
            by_sym.setdefault(sym, []).append(idx[day])
    ev = ev[(ev.day >= first) & (ev.day <= last)]
    return ev[np.array([not g.near_alert(s, i, by_sym) for s, i in zip(ev.symbol, ev.i)], dtype=bool)].reset_index(drop=True)


def classify(ev: pd.DataFrame, lists: dict, usd: float = USD) -> pd.DataFrame:
    """Adds need (shares), avail, fee and the class: priced / restricted / not lendable / borrow unknown."""
    out = ev.copy()
    need, avail, fee, cls = [], [], [], []
    for r in ev.itertuples():
        n = math.ceil(usd / r.price)
        a, f = shown(lists.get(r.day), r.symbol)
        need.append(n), avail.append(a), fee.append(f)
        cls.append("borrow unknown" if a is None else "not lendable" if a < n else "restricted" if r.restricted else "priced")
    out["need"], out["avail"], out["fee"], out["cls"] = need, avail, fee, cls
    return out


def usable(qt: dict | None, at: pd.Timestamp) -> bool:
    if not isinstance(qt, dict):
        return False
    try:
        age = (at - pd.Timestamp(qt["t"])).total_seconds()
        return bool(qt["bid"] > 0 and qt["ask"] > qt["bid"] and 0 <= age <= QUOTE_AGE)
    except (KeyError, TypeError, ValueError):
        return False


def commission(shares: float, price: float) -> float:
    return min(max(0.005 * shares, 1.0), 0.01 * shares * price)


def trade(r, k: int, sessions: list[str], lists: dict, quotes: dict, factor, iwm: dict, at=None, usd: float = USD) -> dict:
    """One priced event at one horizon. ``factor(symbol, session)`` = that day's split factor (None: not on file)."""
    at = at or (lambda s: close_of(s) - pd.Timedelta(minutes=QUOTE_MIN))
    q0 = quotes.get(f"{r.symbol}|{r.day}")
    if not usable(q0, at(r.day)):
        return {"status": "no entry quote"}
    j, recall = r.i + k, False
    for step in range(r.i + 1, r.i + k):                                  # S5 only: a recall covers earlier
        a, _ = shown(lists.get(sessions[step]), r.symbol)
        if a is None or a < r.need:
            j, recall = step, True
            break
    if j >= len(sessions):
        return {"status": "unresolved", "why": "cover session not on file"}
    cover = sessions[j]
    q1 = quotes.get(f"{r.symbol}|{cover}")
    if not usable(q1, at(cover)):
        return {"status": "unresolved", "why": "no usable cover quote", "recall": recall}
    fc = factor(r.symbol, cover)
    ask = q1["ask"] * (fc if fc else r.f) / r.f                           # a split inside the hold, in D's prices
    bid = q0["bid"]
    fees = [f for f in (shown(lists.get(sessions[s]), r.symbol)[1] for s in range(r.i, j + 1)) if f is not None]
    days = (date.fromisoformat(cover) - date.fromisoformat(r.day)).days
    carry = (max(fees) if fees else 0.0) / 100.0 / 360.0 * days
    shares = usd / bid
    cost = (commission(shares, bid) + commission(shares, ask)) / usd
    gross = (bid - ask) / bid
    net = float(np.clip(gross - carry - cost, *g.CLIP))
    return {"status": "priced", "net": net, "gross": gross, "carry": carry, "cost": cost, "recall": recall,
            "cover": cover, "days": days, "fee_max": max(fees) if fees else None, "no_fee": not fees,
            "hedged": net + iwm[cover] / iwm[r.day] - 1, "spread": (q0["ask"] - bid) / bid,
            "shown_units_usd": q0.get("bid_size", 0.0) * bid}       # size unit unverified: shares or round lots


def c2c(closes: dict, symbol: str, i: int, k: int) -> float:
    """The close-to-close short return from session i to i + k, with the development leg's late-exit rule."""
    c = closes.get(symbol)
    if c is None or i not in c.index:
        return np.nan
    later = c[(c.index >= i + k) & (c.index <= i + k + g.LATE_EXIT)]
    return float(np.clip(-(later.iloc[0] / c[i] - 1), *g.CLIP)) if len(later) else np.nan


def placebo(q: pd.DataFrame, lists: dict, days: set[str], usd: float = USD) -> pd.DataFrame:
    """Lendable, unrestricted quiet stocks of the same band on the entry days (symbol, day, i)."""
    c = q[q.day.isin(days) & q.gain.between(*PLACEBO) & q.close.between(*g.PRICE) & (q.close * q.volume >= g.USD_VOL)
          & ~q.fell & ~q.fell_prev]
    ok = []
    for r in c.itertuples():
        a, _ = shown(lists.get(r.day), r.symbol)
        ok.append(a is not None and a >= math.ceil(usd / r.close))
    return c[np.array(ok, dtype=bool)][["symbol", "day", "i"]].reset_index(drop=True)


def diff_bound(ev: pd.DataFrame, pl: pd.DataFrame, col: str) -> dict:
    """Events' mean minus the placebo's, with the one-sided session-bootstrap lower bound of the difference."""
    e, p = ev.dropna(subset=[col]), pl.dropna(subset=[col])
    days = np.array(sorted(set(e.day) & set(p.day)))
    if len(days) < 2:
        return {"events": None, "placebo": None, "diff": None, "lower": None, "sessions": int(len(days))}
    es = e.groupby("day")[col].agg(["sum", "count"]).reindex(days).to_numpy(float)
    ps = p.groupby("day")[col].agg(["sum", "count"]).reindex(days).to_numpy(float)
    pick = np.random.default_rng(g.SEED).integers(0, len(days), size=(g.N_BOOT, len(days)))
    d = es[pick, 0].sum(1) / es[pick, 1].sum(1) - ps[pick, 0].sum(1) / ps[pick, 1].sum(1)
    em, pm = es[:, 0].sum() / es[:, 1].sum(), ps[:, 0].sum() / ps[:, 1].sum()
    return {"events": float(em), "placebo": float(pm), "diff": float(em - pm), "lower": float(np.quantile(d, g.ALPHA)),
            "sessions": int(len(days)), "n_events": int(es[:, 1].sum()), "n_placebo": int(ps[:, 1].sum())}


def verdict(t: pd.DataFrame, n_priced_class: int, versus: dict) -> dict:
    """The registered PASS rule for one horizon. ``t``: the priced class's trade rows (status and figures)."""
    done = t[t.status == "priced"]
    unresolved = int((t.status == "unresolved").sum())
    entered = len(done) + unresolved
    b = g.boot(done.net.to_numpy(float), done.day.to_numpy()) if len(done) else {"n": 0, "sessions": 0, "mean": None, "lower": None}
    h = g.boot(done.hedged.to_numpy(float), done.day.to_numpy()) if len(done) else b
    tot = done.net.sum() if len(done) else 0.0
    best5 = float(done.net.nlargest(5).sum() / tot) if tot > 0 else None
    share_unres = unresolved / entered if entered else 0.0
    crit = {"at least 100 priced events": b["n"] >= MIN_EVENTS, "at least 15 entry sessions": b["sessions"] >= MIN_SESSIONS,
            "mean net above 0": b["mean"] is not None and b["mean"] > 0,
            "lower bound above 0": b["lower"] is not None and b["lower"] > 0,
            "hedged mean above 0": h["mean"] is not None and h["mean"] > 0,
            "beats placebo, lower bound above 0": versus.get("lower") is not None and versus["lower"] > 0,
            "five best under half of total": best5 is not None and best5 < 0.5}
    if share_unres > MAX_UNRESOLVED:
        word = "NOT ESTABLISHED (unresolved covers above 2% of entered events)"
    elif not (crit["at least 100 priced events"] and crit["at least 15 entry sessions"]):
        word = "NO VERDICT (not established: too few priced events or sessions)"
    else:
        word = "PASS" if all(crit.values()) else "FAIL"
    return {"verdict": word, "criteria": crit, "net": b, "hedged": h, "five_best_share": best5,
            "class_priced": n_priced_class, "no_entry_quote": int((t.status == "no entry quote").sum()),
            "unresolved": unresolved, "unresolved_share_of_entered": share_unres, "versus_placebo": versus}


# ---- data ----

def _minute(client, symbol: str, session: str) -> dict | None:
    close = close_of(session)
    open_at = pd.Timestamp(f"{session} 09:30", tz="America/New_York").tz_convert("UTC")
    decide_at = close - pd.Timedelta(minutes=DECIDE_MIN)
    j = g._get(client, f"{BASE}/v2/stocks/{symbol}/bars", {"timeframe": "1Min", "feed": "sip", "adjustment": "raw",
               "limit": 10_000, "start": open_at.isoformat(), "end": (decide_at - pd.Timedelta(seconds=1)).isoformat()})
    return minute_facts(j.get("bars") if isinstance(j, dict) else None, open_at, decide_at)


def _quote(client, symbol: str, session: str) -> dict | None:
    at = close_of(session) - pd.Timedelta(minutes=QUOTE_MIN)
    j = g._get(client, f"{BASE}/v2/stocks/{symbol}/quotes", {"feed": "sip", "limit": 1, "sort": "desc",
               "start": (at - pd.Timedelta(minutes=30)).isoformat(), "end": at.isoformat()})
    rows = j.get("quotes") if isinstance(j, dict) else None
    x = rows[0] if isinstance(rows, list) and rows and isinstance(rows[0], dict) else None
    if x is None:
        return {}
    num = lambda k: float(x[k]) if isinstance(x.get(k), (int, float)) and not isinstance(x.get(k), bool) else 0.0  # noqa: E731
    return {"bid": num("bp"), "ask": num("ap"), "bid_size": num("bs"), "ask_size": num("as"), "t": str(x.get("t"))[:35]}


def _store(path: Path) -> dict:
    return json.loads(path.read_text()) if path.exists() else {}


def _save(path: Path, obj: dict) -> None:
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(obj))
    tmp.replace(path)


def frames(client=None):
    syms = json.loads((g.CACHE / "universe.json").read_text())
    p = g.panel(g.fetch_daily(client, syms, "raw"), g.fetch_daily(client, syms, "split"))
    iwm = g.fetch_daily(client, ["IWM"], "split", tag="iwm").sort_values("day")
    sessions = sorted(iwm.day.unique())
    return daily(p, sessions), sessions, dict(zip(iwm.day, iwm.close))


def prepare() -> int:
    q, sessions, _ = frames()
    lists, keys = read_lists()
    idx = {d: i for i, d in enumerate(sessions)}
    lo, hi = sessions[idx[D_FIRST] - g.GAP + 1], D_LAST
    cand = q[(q.day >= lo) & (q.day <= hi) & (q.high_gain >= min(SENS)) & (q.high >= g.PRICE[0]) & (q.low <= g.PRICE[1])
             & (q.high * q.volume >= g.USD_VOL)]
    facts, quotes = _store(MINUTES), _store(QUOTES)
    with g._client() as client:
        for n, r in enumerate(cand.itertuples()):
            key = f"{r.symbol}|{r.day}"
            if key not in facts:
                facts[key] = _minute(client, r.symbol, r.day)
                if n % 50 == 0:
                    _save(MINUTES, facts)
        _save(MINUTES, facts)
        want: set[str] = set()
        for th in (THRESH, *SENS):
            ev = classify(detect(q, facts, th, keys, sessions), lists)
            for r in ev[ev.cls == "priced"].itertuples():
                want |= {f"{r.symbol}|{sessions[j]}" for j in range(r.i, min(r.i + 6, len(sessions)))}
        for n, key in enumerate(sorted(want - set(quotes))):
            quotes[key] = _quote(client, *key.split("|"))
            if n % 50 == 0:
                _save(QUOTES, quotes)
        _save(QUOTES, quotes)
    ev = classify(detect(q, facts, THRESH, keys, sessions), lists)
    print(f"COUNTS ONLY. candidates read {len(cand)}, no minute bars {sum(v is None for v in facts.values())}; "
          f"events at 30% {len(ev)} on {ev.day.nunique()} sessions: {ev.cls.value_counts().to_dict()}; "
          f"quotes stored {len(quotes)}, empty {sum(not v for v in quotes.values())}; lists unknown "
          f"{sum(v is None for v in lists.values())} of {len(lists)}; channel keys {len(keys)}")
    return 0


def run(q, sessions, iwm, lists, keys, facts, quotes, thresh: float = THRESH, usd: float = USD, at=None) -> dict:
    ev = classify(detect(q, facts, thresh, keys, sessions), lists, usd)
    closes = {s: x.set_index("i").adj_close for s, x in q[q.symbol.isin(set(ev.symbol))].groupby("symbol")}
    fmap = {(s, d): f for s, d, f in zip(q.symbol, q.day, q.f) if s in closes}
    factor = lambda s, d: fmap.get((s, d))  # noqa: E731
    pr = ev[ev.cls == "priced"].reset_index(drop=True)
    pl = placebo(q, lists, set(pr.day), usd)
    pcl = {s: x.set_index("i").adj_close for s, x in q[q.symbol.isin(set(pl.symbol))].groupby("symbol")}
    out = {"threshold": thresh, "position_usd": usd, "events": int(len(ev)), "sessions": int(ev.day.nunique()),
           "classes": {k: int(v) for k, v in ev.cls.value_counts().items()}, "placebo_rows": int(len(pl)), "horizons": {}}
    for name, k in g.HORIZONS.items():
        if len(pr):
            t = pd.DataFrame([trade(r, k, sessions, lists, quotes, factor, iwm, at, usd) for r in pr.itertuples()])
        else:
            t = pd.DataFrame(columns=["status"])
        for col in ("net", "hedged", "recall", "gross", "carry", "cost", "spread", "shown_units_usd", "no_fee", "fee_max"):
            if col not in t.columns:
                t[col] = np.nan
        t = pd.concat([pr[["symbol", "day", "i", "fee", "gain"]], t], axis=1)
        e2, p2 = ev.copy(), pl.copy()
        e2["x"] = [c2c(closes, s, i, k) for s, i in zip(e2.symbol, e2.i)]
        p2["x"] = [c2c(pcl, s, i, k) for s, i in zip(p2.symbol, p2.i)]
        v = verdict(t, len(pr), diff_bound(e2[e2.cls == "priced"], p2, "x"))
        done = t[t.status == "priced"]
        band = lambda f: "unknown" if pd.isna(f) else "under 10%" if f < 10 else "10 to 100%" if f < 100 else "100% and over"  # noqa: E731
        v["reported"] = {
            "gross_mean": float(done.gross.mean()) if len(done) else None,
            "carry_mean": float(done.carry.mean()) if len(done) else None,
            "commission_mean": float(done.cost.mean()) if len(done) else None,
            "winners": float((done.net > 0).mean()) if len(done) else None,
            "lose_over_20pct": float((done.net < -0.20).mean()) if len(done) else None,
            "five_worst": [float(x) for x in done.net.nsmallest(5)],
            "recalls": int(done.recall.fillna(False).astype(bool).sum()), "no_fee_listed": int(done.no_fee.fillna(False).astype(bool).sum()),
            "spread_median": float(done.spread.median()) if len(done) else None,
            "shown_covers_position_if_size_is_shares": float((done.shown_units_usd >= usd).mean()) if len(done) else None,
            "shown_covers_position_if_size_is_round_lots": float((done.shown_units_usd * 100 >= usd).mean()) if len(done) else None,
            "by_fee_band": {b: {"n": int(len(x)), "mean_net": float(x.net.mean())}
                            for b, x in done.groupby(done.fee.map(band))},
            "close_to_close_short_by_class": {c: {"n": int(x.x.notna().sum()), "mean": float(x.x.mean()) if x.x.notna().any() else None}
                                              for c, x in e2.groupby("cls")}}
        out["horizons"][name] = v
    return out


def decide() -> int:
    if RESULT.exists():
        print(f"refused: the decision leg was already read ({RESULT})", file=sys.stderr)
        return 2
    dev = json.loads((g.OUT / "result_dev.json").read_text())
    gated = dev.get("gate_passed_for") or []
    if not gated:
        print("refused: the development gate did not pass", file=sys.stderr)
        return 2
    q, sessions, iwm = frames()
    lists, keys = read_lists()
    facts, quotes = _store(MINUTES), _store(QUOTES)
    main_ = run(q, sessions, iwm, lists, keys, facts, quotes)
    main_["horizons"] = {k: v for k, v in main_["horizons"].items() if k in gated}
    sens = {}
    for label, kw in (("threshold 20%", {"thresh": 0.20}), ("threshold 50%", {"thresh": 0.50}), ("position $10,000", {"usd": 10_000.0})):
        r = run(q, sessions, iwm, lists, keys, facts, quotes, **kw)
        sens[label] = {"events": r["events"], "classes": r["classes"],
                       **{h: {"n": v["net"]["n"], "mean_net": v["net"]["mean"], "lower": v["net"]["lower"],
                              "unresolved": v["unresolved"], "no_entry_quote": v["no_entry_quote"],
                              "shown_covers_if_shares": v["reported"]["shown_covers_position_if_size_is_shares"],
                              "shown_covers_if_round_lots": v["reported"]["shown_covers_position_if_size_is_round_lots"]}
                          for h, v in r["horizons"].items() if h in gated}}
    rep = {"study": "gainer-reversal-lendable-v1", "leg": "decision (lendable sample; standing quotes; list in hand)",
           "entry_sessions": [D_FIRST, D_LAST], "read_at": pd.Timestamp.now(tz="America/New_York").isoformat(timespec="seconds"),
           **main_, "sensitivity (reported, never criteria)": sens}
    g.OUT.mkdir(parents=True, exist_ok=True)
    with open(RESULT, "x", encoding="utf-8") as f:
        json.dump(rep, f, indent=2)
    print(json.dumps(rep, indent=2))
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("cmd", choices=("prepare", "decide"))
    a = ap.parse_args(argv)
    return prepare() if a.cmd == "prepare" else decide()


if __name__ == "__main__":
    raise SystemExit(main())
