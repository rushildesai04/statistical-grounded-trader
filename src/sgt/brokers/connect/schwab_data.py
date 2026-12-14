"""What Schwab's market data can actually do for this project, measured read-only inside a session (owner
2026-12-13: "quote source/coverage, timestamps, bid/ask size, streaming access ... Do not equate one fresh quote
with a full-market data solution").

``probe`` asks Schwab, with GET requests only and the one token path every Schwab process uses:

* market hours (is the session open at the time of the looks);
* the user preferences, of which only three facts are kept: whether streamer details are offered, the level-two
  flag and the market-data permission code (no account, customer or correlation identifier is read into the record);
* the movers list (a handful of the day's largest gainers, the kind of stock the alert books trade);
* ``ROUNDS`` looks at one batch of quotes, ``GAP_S`` apart: per symbol the real-time flag, the age of the quote and
  of the last trade, bid / ask with sizes, the venue identifiers, the day's volume, the security status;
* one minute-candle history for two symbols: how many candles, how old the newest is, whether pre-market is there.

Beside each look it reads the same symbols from the feed the alert books use today (the vendor's free single-exchange
feed), through the shared request budget as a diagnostic, so the record shows what Schwab would add: is its last
trade newer, how much of the day's volume the free feed saw.

What this does NOT show, and the summary says so: streaming itself (no socket is opened here; the preferences only
say whether one is offered), Schwab's usage terms (its portal refuses automated reading), behaviour over weeks, a
halt, the open and the close, or anything about fills. Field names and paths were written from the published
interface as known on 2026-12-13 and are confirmed or refuted by the record itself: every endpoint's status and the
names of the fields it returned are kept.

No order call exists here. Nothing is stored but market data, statuses, field names and timings.
"""
from __future__ import annotations

import json
import re
import statistics
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable
from zoneinfo import ZoneInfo

from sgt.brokers.connect import schwab
from sgt.brokers.data_check import ROOT
from sgt.brokers.connect.core import ReadOnlyHttp, Secrets, printable

RULE = "schwab-data-probe-v1 2026-12-13"
ET = ZoneInfo("America/New_York")
BASE = ("SPY", "AAPL")                    # two names every feed has, as the reference
MOVERS, MAX_SYMBOLS = 6, 10
ROUNDS, GAP_S = 6, 20.0
END = "2026-12-18"                        # the scheduled job stops after the owner's review date; a new date is a change
SYMBOL = r"[A-Z]{1,5}"
QUOTE_KEEP = ("bidPrice", "askPrice", "bidSize", "askSize", "lastPrice", "lastSize", "totalVolume", "highPrice", "lowPrice")
VENUE_KEEP = ("bidMICId", "askMICId", "lastMICId", "securityStatus")
SHORT_KEEP = ("isShortable", "isHardToBorrow", "htbQuantity", "htbRate")
Feed = Callable[[list[str]], tuple[int, dict]]       # the free feed's snapshots: (status, {symbol: snapshot})


def _num(v: object) -> float | None:
    return float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) and abs(v) < 1e12 else None


def _names(d: object, limit: int = 60) -> list[str]:
    """Field NAMES of an answer (never values): how the record confirms or refutes the interface as written."""
    return sorted(printable(k, 40) for k in d)[:limit] if isinstance(d, dict) else []


def _ms(v: object) -> float | None:
    """A time in milliseconds since 1970, as seconds; None for anything that is not a plausible one."""
    return v / 1000 if isinstance(v, (int, float)) and not isinstance(v, bool) and 1e11 < v < 1e14 else None


def _age(ms: object, at: float) -> float | None:
    v = _ms(ms)
    return round(at - v, 1) if v else None


def _get(http: ReadOnlyHttp, token: str, path: str, **params: object) -> tuple[int, Any, int]:
    t0 = time.monotonic()
    code, body = http.get(path, headers={"Authorization": f"Bearer {token}", "Accept": "application/json"}, params=params or None)
    return code, body, int((time.monotonic() - t0) * 1000)


def _quote_row(q: dict, at: float) -> dict:
    quote = q.get("quote") if isinstance(q.get("quote"), dict) else {}
    ref = q.get("reference") if isinstance(q.get("reference"), dict) else {}
    row: dict[str, Any] = {"realtime": q.get("realtime") if isinstance(q.get("realtime"), bool) else None,
                           "quote_age_s": _age(quote.get("quoteTime"), at), "trade_age_s": _age(quote.get("tradeTime"), at)}
    row.update({k: _num(quote.get(k)) for k in QUOTE_KEEP})
    row.update({k: printable(quote[k], 12) for k in VENUE_KEEP if isinstance(quote.get(k), str)})
    row.update({k: ref[k] if isinstance(ref[k], bool) else _num(ref[k]) for k in SHORT_KEEP if k in ref})
    if isinstance(ref.get("exchangeName"), str):
        row["exchange"] = printable(ref["exchangeName"], 16)
    return row


def _feed_row(snap: object, at: float) -> dict:
    snap = snap if isinstance(snap, dict) else {}
    trade = snap.get("latestTrade") if isinstance(snap.get("latestTrade"), dict) else {}
    day = snap.get("dailyBar") if isinstance(snap.get("dailyBar"), dict) else {}
    try:
        when = datetime.fromisoformat(str(trade.get("t"))[:26].rstrip("Z") + "+00:00").timestamp() if trade.get("t") else None
    except ValueError:
        when = None
    return {"trade_age_s": round(at - when, 1) if when else None, "lastPrice": _num(trade.get("p")), "day_volume": _num(day.get("v"))}


def probe(store: Secrets, http: ReadOnlyHttp, *, feed: Feed | None = None, token_client=None, now: datetime | None = None,
          symbols: tuple[str, ...] = (), rounds: int = ROUNDS, gap_s: float = GAP_S,
          sleep: Callable[[float], None] = time.sleep, clock: Callable[[], float] = time.time) -> dict:
    """One bounded pass: at most 4 + ``rounds`` + 2 requests to Schwab and ``rounds`` to the free feed."""
    rec: dict[str, Any] = {"rule": RULE, "started_at": datetime.fromtimestamp(clock(), timezone.utc).isoformat(timespec="seconds"),
                           "endpoints": {}, "rounds": [], "candles": {}, "symbols": []}
    token, why = schwab._token(store, token_client, now)
    if token is None:
        return {**rec, "status": "no token", "why": printable(why, 160)}
    ep = rec["endpoints"]

    code, body, ms = _get(http, token, "/marketdata/v1/markets", markets="equity")
    eq = body.get("equity") if code == 200 and isinstance(body, dict) and isinstance(body.get("equity"), dict) else {}
    opens = [v.get("isOpen") for v in eq.values() if isinstance(v, dict) and isinstance(v.get("isOpen"), bool)]
    rec["session_open"] = any(opens) if opens else None
    ep["markets"] = {"code": code, "ms": ms, "fields": _names(next(iter(eq.values()), None))}

    code, body, ms = _get(http, token, "/trader/v1/userPreference")
    pref = body if code == 200 and isinstance(body, dict) else {}
    offer = next((o for o in pref.get("offers") or [] if isinstance(o, dict)), {}) if isinstance(pref.get("offers"), list) else {}
    ep["preferences"] = {"code": code, "ms": ms, "fields": _names(pref),
                         "streamer_offered": bool(isinstance(pref.get("streamerInfo"), list) and pref["streamerInfo"]) if pref else None,
                         "level_two": offer.get("level2Permissions") if isinstance(offer.get("level2Permissions"), bool) else None,
                         "market_data_permission": printable(offer["mktDataPermission"], 8) if isinstance(offer.get("mktDataPermission"), str) else None}

    names = [s for s in dict.fromkeys((*BASE, *symbols)) if re.fullmatch(SYMBOL, s)]
    code, body, ms = _get(http, token, "/marketdata/v1/movers/EQUITY_ALL", sort="PERCENT_CHANGE_UP", frequency=0)
    rows = body.get("screeners") if code == 200 and isinstance(body, dict) and isinstance(body.get("screeners"), list) else []
    moved = [r["symbol"] for r in rows[:50] if isinstance(r, dict) and isinstance(r.get("symbol"), str) and re.fullmatch(SYMBOL, r["symbol"])]
    ep["movers"] = {"code": code, "ms": ms, "listed": len(rows), "fields": _names(rows[0] if rows else None)}
    names = list(dict.fromkeys((*names, *moved[:MOVERS])))[:MAX_SYMBOLS]
    rec["symbols"] = names

    for k in range(max(1, min(rounds, 12))):
        if k:
            sleep(gap_s)
        code, body, ms = _get(http, token, "/marketdata/v1/quotes", symbols=",".join(names), fields="quote,reference", indicative="false")
        at = clock()
        got = {s: body[s] for s in names if isinstance(body.get(s), dict)} if code == 200 and isinstance(body, dict) else {}
        look: dict[str, Any] = {"at": datetime.fromtimestamp(at, timezone.utc).isoformat(timespec="seconds"), "code": code, "ms": ms,
                                "quotes": {s: _quote_row(q, at) for s, q in got.items()}}
        if k == 0 and got:
            first = next(iter(got.values()))
            ep["quotes"] = {"fields": _names(first), "quote_fields": _names(first.get("quote")), "reference_fields": _names(first.get("reference"))}
        if feed is not None:
            try:
                fcode, snaps = feed(names)
            except Exception as exc:  # noqa: BLE001 - the comparison is an extra: its failure is recorded, never raised
                fcode, snaps = 0, {}
                look["feed_error"] = type(exc).__name__
            fat = clock()
            look["feed"] = {"code": fcode, "trades": {s: _feed_row(snaps.get(s), fat) for s in names if isinstance(snaps, dict) and s in snaps}}
        rec["rounds"].append(look)

    for s in names[:1] + names[len(BASE):len(BASE) + 1]:
        code, body, ms = _get(http, token, "/marketdata/v1/pricehistory", symbol=s, periodType="day", period=1,
                              frequencyType="minute", frequency=1, needExtendedHoursData="true")
        at = clock()
        bars = [c for c in body.get("candles") or [] if isinstance(c, dict) and _ms(c.get("datetime"))] \
            if code == 200 and isinstance(body, dict) and isinstance(body.get("candles"), list) else []
        times = sorted(c["datetime"] / 1000 for c in bars[-2000:])
        today = datetime.fromtimestamp(at, ET).date()
        early = [t for t in times if (d := datetime.fromtimestamp(t, ET)).date() == today and (d.hour, d.minute) < (9, 30)]
        rec["candles"][s] = {"code": code, "ms": ms, "count": len(bars), "fields": _names(bars[-1] if bars else None),
                             "newest_age_s": round(at - times[-1], 1) if times else None, "pre_market_today": len(early)}
    rec["ended_at"] = datetime.fromtimestamp(clock(), timezone.utc).isoformat(timespec="seconds")
    rec["status"] = "done"
    return rec


def _median(xs: list[float]) -> float | None:
    return round(statistics.median(xs), 1) if xs else None


def summarize(rec: dict) -> dict:
    """Counts with their denominators, from one record. Nothing here is a verdict: the requirements are judged in the
    write-up, on more than one record."""
    if rec.get("status") != "done":
        return {"status": rec.get("status") or "unreadable", "why": rec.get("why")}
    rounds = [r for r in rec.get("rounds") or [] if isinstance(r, dict)]
    looks = [(s, q, (r.get("feed") or {}).get("trades", {}).get(s)) for r in rounds for s, q in (r.get("quotes") or {}).items()]
    both = [(q["trade_age_s"], f["trade_age_s"]) for _s, q, f in looks if f and q.get("trade_age_s") is not None and f.get("trade_age_s") is not None]
    last = rounds[-1] if rounds else {}
    share = [f["day_volume"] / q["totalVolume"] for s, q in (last.get("quotes") or {}).items()
             if (f := (last.get("feed") or {}).get("trades", {}).get(s)) and f.get("day_volume") is not None and q.get("totalVolume")]
    moved: dict[str, int] = {}
    for a, b in zip(rounds, rounds[1:]):
        for s, q in (b.get("quotes") or {}).items():
            p = (a.get("quotes") or {}).get(s)
            if p and q.get("totalVolume") is not None and p.get("totalVolume") is not None:
                moved[s] = moved.get(s, 0) + (q["totalVolume"] != p["totalVolume"])
    pref = (rec.get("endpoints") or {}).get("preferences") or {}
    return {
        "status": "done", "session_open": rec.get("session_open"), "symbols": len(rec.get("symbols") or []),
        "rounds_served": sum(r.get("code") == 200 and bool(r.get("quotes")) for r in rounds), "rounds": len(rounds),
        "looks": len(looks), "realtime_true": sum(q.get("realtime") is True for _s, q, _f in looks),
        "sizes_present": sum(bool(q.get("bidSize")) and bool(q.get("askSize")) for _s, q, _f in looks),
        "median_quote_age_s": _median([q["quote_age_s"] for _s, q, _f in looks if q.get("quote_age_s") is not None]),
        "median_trade_age_s": _median([q["trade_age_s"] for _s, q, _f in looks if q.get("trade_age_s") is not None]),
        "venues": sorted({q[k] for _s, q, _f in looks for k in ("lastMICId", "bidMICId", "askMICId") if q.get(k)})[:12],
        "compared": len(both), "schwab_trade_newer": sum(a + 5 < b for a, b in both), "feed_trade_newer": sum(b + 5 < a for a, b in both),
        "feed_volume_share_median": round(statistics.median(share), 3) if share else None, "feed_volume_share_n": len(share),
        "volume_moved_between_looks": sum(moved.values()), "volume_moved_of": len(moved) * max(0, len(rounds) - 1),
        "candles": {s: {"code": c.get("code"), "count": c.get("count"), "newest_age_s": c.get("newest_age_s"),
                        "pre_market_today": c.get("pre_market_today")} for s, c in (rec.get("candles") or {}).items()},
        "streamer_offered": pref.get("streamer_offered"), "level_two": pref.get("level_two"),
        "market_data_permission": pref.get("market_data_permission"),
        "statuses": {k: v.get("code") for k, v in (rec.get("endpoints") or {}).items() if isinstance(v, dict) and "code" in v},
    }


def write(rec: dict, root: Path = ROOT) -> Path:
    root.mkdir(parents=True, exist_ok=True)
    at = datetime.fromisoformat(rec["started_at"]).astimezone(ET)
    path = root / f"{at:%Y-%m-%d_%H%M}.json"
    path.write_text(json.dumps({**rec, "summary": summarize(rec)}, indent=1, sort_keys=True))
    return path
