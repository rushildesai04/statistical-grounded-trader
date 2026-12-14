"""What Schwab's market data can actually do for this project, measured read-only inside a session (owner
2026-12-13: "quote source/coverage, timestamps, bid/ask size, streaming access ... Do not equate one fresh quote
with a full-market data solution"; that night: "include SPY/AAPL plus a bounded selection of current or recent alert
symbols, chosen without consulting returns. Measure quote freshness, spreads, displayed size, trade/candle
availability, session filtering, and missing responses").

``probe`` asks Schwab, with GET requests only and the one token path every Schwab process uses:

* market hours (is the regular session open at the time of the looks);
* the user preferences, of which only three facts are kept: whether streamer details are offered, the level-two
  flag and the market-data permission code (no account, customer or correlation identifier is read into the record);
* the movers list (the day's largest gainers), used only to fill the places the caller's symbols leave;
* ``ROUNDS`` looks at one batch of quotes, ``GAP_S`` apart, for the two reference names, the caller's symbols (the
  runner hands in the most recently posted alert symbols: see ``broker_runner.alert_names``) and the movers: per
  symbol the real-time flag, the ages of the quote, of each side and of the last trade, whether it is two-sided,
  the spread in basis points, the displayed sizes, the venue identifiers, the day's volume, the security status,
  and every symbol asked for that the answer left out;
* one minute-candle history per symbol: how many candles, how old the newest is, how many of today's fall in the
  pre-market, regular and post-market hours; and for one symbol the same request asking for regular hours only, so
  the record shows whether the session filter does what its name says;
* when the caller hands in a stream test (``schwab_stream.run``): one bounded socket session, after the looks.

Beside each look it reads the same symbols from the feed the alert books use today (the vendor's free single-exchange
feed), through the shared request budget as a diagnostic, so the record shows what Schwab would add.

What is kept (v2): ages, flags, sizes, volumes, spreads and differences in basis points, statuses, field names and
timings. No price level is written (Schwab's terms on keeping its market data on a rented server were not readable:
its portal refuses automated reading, so the record keeps what the measurement needs and no more).

The borrow fields (``isShortable``, ``isHardToBorrow``, ``htbRate``, ``htbQuantity``) are kept under
``borrow_indicator`` and are exactly that: Schwab's indicator flags on a quote. They are not a quantity available
to this account, not a locate, and not Schwab's approval of a short order.

What this does NOT show, and the write-up says so: whether a quote is the consolidated best bid and offer (no
answer field says it; a volume share is not proof), Schwab's usage terms, behaviour over weeks, a halt, the open
and the close, or anything about fills. Field names and paths were written from the published interface as known on
2026-12-13; the quote, reference, candle, market-hours and preference names were then seen in Schwab's own answers
(runner, 2026-12-13 23:15 ET), the mover ROW names were not (the list was empty off-session). Every endpoint's
status and the names of the fields it returned are kept, so each record confirms or refutes them again.

No order call exists here.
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

RULE = "schwab-data-probe-v4 2026-12-14"
ET = ZoneInfo("America/New_York")
BASE = ("SPY", "AAPL")                    # two names every feed has, as the reference
GIVEN, MOVERS, MAX_SYMBOLS = 6, 6, 10     # the caller's symbols first, movers only in the places left
ROUNDS, GAP_S = 6, 20.0
END = "2026-12-18"                        # the scheduled job stops after the owner's review date; a new date is a change
SYMBOL = r"[A-Z]{1,5}"
SIZE_KEEP = ("bidSize", "askSize", "lastSize", "totalVolume")
# Owner 2026-12-14: a size is kept as Schwab gave it and its unit stays "not verified" until Schwab's documentation is
# read, for the request answers and for the stream apart. Nothing in this module converts a size, and no figure made
# from one may feed order sizing, a capacity estimate or a comparison with another source's size.
SIZE_UNITS = {"rest": "not verified", "stream": "not verified"}
# A symbol's state in one run, fixed before any record was read (2026-12-14): "not answered" when no look returned it;
# "active" when its last trade was at most RECENT_TRADE_S old at some look; "quiet" otherwise. A quiet symbol was
# answered: an old quote on it describes the stock that minute, not a fault of the source.
RECENT_TRADE_S = 300.0
VENUE_KEEP = ("bidMICId", "askMICId", "lastMICId", "securityStatus")
SHORT_KEEP = ("isShortable", "isHardToBorrow", "htbQuantity", "htbRate")
Feed = Callable[[list[str]], tuple[int, dict]]       # the free feed's snapshots: (status, {symbol: snapshot})
Stream = Callable[[object, str, list[str]], tuple[dict, dict]]


def _num(v: object) -> float | None:
    return float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) and abs(v) < 1e12 else None


def _names(d: object, limit: int = 60) -> list[str]:
    """Field NAMES of an answer (never values): how the record confirms or refutes the interface as written."""
    return sorted(printable(k, 39) for k in d)[:limit] if isinstance(d, dict) else []      # 39: under write()'s backstop


def _ms(v: object) -> float | None:
    """A time in milliseconds since 1970, as seconds; None for anything that is not a plausible one."""
    return v / 1000 if isinstance(v, (int, float)) and not isinstance(v, bool) and 1e11 < v < 1e14 else None


def _age(ms: object, at: float) -> float | None:
    v = _ms(ms)
    return round(at - v, 1) if v else None


def _hours(d: datetime) -> str:
    """Which part of the trading day a New York time falls in, by the clock alone (a holiday is not known here)."""
    m = d.hour * 60 + d.minute
    if d.weekday() >= 5:
        return "closed"
    return "pre" if 240 <= m < 570 else "regular" if 570 <= m < 960 else "post" if 960 <= m < 1200 else "closed"


def _spread(bid: float | None, ask: float | None) -> tuple[bool, float | None]:
    two = bool(bid and ask and bid > 0 and ask > 0)
    return two, round((ask - bid) / ((ask + bid) / 2) * 1e4, 1) if two else None


def _get(http: ReadOnlyHttp, token: str, path: str, **params: object) -> tuple[int, Any, int]:
    t0 = time.monotonic()
    code, body = http.get(path, headers={"Authorization": f"Bearer {token}", "Accept": "application/json"}, params=params or None)
    return code, body, int((time.monotonic() - t0) * 1000)


def _quote_row(q: dict, at: float) -> tuple[dict, tuple[float | None, float | None, float | None]]:
    """(what is kept, (bid, ask, last) for comparisons made in memory and never written)."""
    quote = q.get("quote") if isinstance(q.get("quote"), dict) else {}
    ref = q.get("reference") if isinstance(q.get("reference"), dict) else {}
    bid, ask, last = (_num(quote.get(k)) for k in ("bidPrice", "askPrice", "lastPrice"))
    two, spread = _spread(bid, ask)
    row: dict[str, Any] = {"realtime": q.get("realtime") if isinstance(q.get("realtime"), bool) else None,
                           "quote_age_s": _age(quote.get("quoteTime"), at), "trade_age_s": _age(quote.get("tradeTime"), at),
                           "bid_age_s": _age(quote.get("bidTime"), at), "ask_age_s": _age(quote.get("askTime"), at),
                           "two_sided": two, "spread_bps": spread, "locked_or_crossed": bool(two and ask <= bid)}
    row.update({k: _num(quote.get(k)) for k in SIZE_KEEP})
    row.update({k: printable(quote[k], 12) for k in VENUE_KEEP if isinstance(quote.get(k), str)})
    flags = {k: ref[k] if isinstance(ref[k], bool) else _num(ref[k]) for k in SHORT_KEEP if k in ref}
    if flags:
        row["borrow_indicator"] = flags                 # an indicator on a quote: not a quantity, a locate or an approval
    if isinstance(ref.get("exchangeName"), str):
        row["exchange"] = printable(ref["exchangeName"], 16)
    return row, (bid, ask, last)


def _when(text: object) -> float | None:
    try:
        return datetime.fromisoformat(str(text)[:26].rstrip("Z") + "+00:00").timestamp() if text else None
    except ValueError:
        return None


def _feed_row(snap: object, at: float) -> tuple[dict, float | None]:
    snap = snap if isinstance(snap, dict) else {}
    trade = snap.get("latestTrade") if isinstance(snap.get("latestTrade"), dict) else {}
    quote = snap.get("latestQuote") if isinstance(snap.get("latestQuote"), dict) else {}
    day = snap.get("dailyBar") if isinstance(snap.get("dailyBar"), dict) else {}
    when, asked = _when(trade.get("t")), _when(quote.get("t"))
    two, spread = _spread(_num(quote.get("bp")), _num(quote.get("ap")))
    return ({"trade_age_s": round(at - when, 1) if when else None, "quote_age_s": round(at - asked, 1) if asked else None,
             "two_sided": two, "spread_bps": spread, "day_volume": _num(day.get("v"))}, _num(trade.get("p")))


def _candles(http: ReadOnlyHttp, token: str, symbol: str, clock: Callable[[], float], extended: bool = True) -> dict:
    # 2026-12-14 (brief #41, measured 08:07 ET): without an end time this request was answered with the previous
    # business day only (SPY: 732 bars, all Friday); with the end time named it held today's bars (68 from 07:00, the
    # newest 49 s old). The end time is named so the record measures today. An observation, not Schwab's documentation.
    code, body, ms = _get(http, token, "/marketdata/v1/pricehistory", symbol=symbol, periodType="day", period=1,
                          frequencyType="minute", frequency=1, needExtendedHoursData="true" if extended else "false",
                          endDate=int(clock() * 1000))
    at = clock()
    bars = [c for c in body.get("candles") or [] if isinstance(c, dict) and _ms(c.get("datetime"))] \
        if code == 200 and isinstance(body, dict) and isinstance(body.get("candles"), list) else []
    times = sorted(c["datetime"] / 1000 for c in bars[-2000:])
    today = datetime.fromtimestamp(at, ET).date()
    every, now = dict.fromkeys(("pre", "regular", "post", "closed"), 0), dict.fromkeys(("pre", "regular", "post", "closed"), 0)
    for t in times:
        d = datetime.fromtimestamp(t, ET)
        every[_hours(d)] += 1
        if d.date() == today:
            now[_hours(d)] += 1
    return {"code": code, "ms": ms, "count": len(bars), "fields": _names(bars[-1] if bars else None),
            "newest_age_s": round(at - times[-1], 1) if times else None, "today": now, "all": every, "pre_market_today": now["pre"]}


def probe(store: Secrets, http: ReadOnlyHttp, *, feed: Feed | None = None, token_client=None, now: datetime | None = None,
          symbols: tuple[str, ...] = (), label: str = "alert", context: dict | None = None, stream: Stream | None = None,
          rounds: int = ROUNDS,
          gap_s: float = GAP_S, sleep: Callable[[float], None] = time.sleep, clock: Callable[[], float] = time.time) -> dict:
    """One bounded pass: at most 3 + ``rounds`` + ``MAX_SYMBOLS`` + 1 requests to Schwab, ``rounds`` to the free feed,
    and one stream session when a stream test is handed in."""
    started = clock()
    rec: dict[str, Any] = {"rule": RULE, "started_at": datetime.fromtimestamp(started, timezone.utc).isoformat(timespec="seconds"),
                           "hours": _hours(datetime.fromtimestamp(started, ET)), "endpoints": {}, "rounds": [], "candles": {},
                           "symbols": [], "classes": {}, "stream": {"status": "not run"}, "size_units": dict(SIZE_UNITS)}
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
    # the streamer details stay in this variable: they reach the stream test and nothing else, never the record
    info = next((i for i in pref.get("streamerInfo") or [] if isinstance(i, dict)), None) if isinstance(pref.get("streamerInfo"), list) else None
    ep["preferences"] = {"code": code, "ms": ms, "fields": _names(pref),
                         "streamer_offered": bool(isinstance(pref.get("streamerInfo"), list) and pref["streamerInfo"]) if pref else None,
                         "level_two": offer.get("level2Permissions") if isinstance(offer.get("level2Permissions"), bool) else None,
                         "market_data_permission": printable(offer["mktDataPermission"], 8) if isinstance(offer.get("mktDataPermission"), str) else None}

    given = [s for s in dict.fromkeys(symbols) if isinstance(s, str) and re.fullmatch(SYMBOL, s) and s not in BASE][:GIVEN]
    code, body, ms = _get(http, token, "/marketdata/v1/movers/EQUITY_ALL", sort="PERCENT_CHANGE_UP", frequency=0)
    rows = body.get("screeners") if code == 200 and isinstance(body, dict) and isinstance(body.get("screeners"), list) else []
    moved = [r["symbol"] for r in rows[:50] if isinstance(r, dict) and isinstance(r.get("symbol"), str) and re.fullmatch(SYMBOL, r["symbol"])]
    moved = [s for s in dict.fromkeys(moved) if s not in BASE and s not in given][:min(MOVERS, MAX_SYMBOLS - len(BASE) - len(given))]
    ep["movers"] = {"code": code, "ms": ms, "listed": len(rows), "usable": len(moved), "list_field": isinstance(body, dict) and "screeners" in body,
                    "fields": _names(next((r for r in rows if isinstance(r, dict)), None))}
    names = [*BASE, *given, *moved]
    rec["symbols"] = names
    rec["classes"] = {**dict.fromkeys(BASE, "reference"), **dict.fromkeys(given, printable(label, 12)), **dict.fromkeys(moved, "mover")}
    # what the caller knows about a symbol it handed in (hours since its alert was posted): numbers only, kept as context
    rec["symbol_context"] = {s: {k: round(n, 1) for k, v in list(c.items())[:8] if isinstance(k, str) and re.fullmatch(r"[a-z_]{1,20}", k)
                                 and (n := _num(v)) is not None}
                             for s in given if isinstance(c := (context or {}).get(s), dict)}

    prices: dict[str, tuple] = {}
    for k in range(max(1, min(rounds, 12))):
        if k:
            sleep(gap_s)
        code, body, ms = _get(http, token, "/marketdata/v1/quotes", symbols=",".join(names), fields="quote,reference", indicative="false")
        at = clock()
        got = {s: body[s] for s in names if isinstance(body.get(s), dict)} if code == 200 and isinstance(body, dict) else {}
        kept = {s: _quote_row(q, at) for s, q in got.items()}
        prices = {s: p for s, (_row, p) in kept.items()}
        look: dict[str, Any] = {"at": datetime.fromtimestamp(at, timezone.utc).isoformat(timespec="seconds"), "code": code, "ms": ms,
                                "asked": len(names), "missing": [s for s in names if s not in got],
                                "other_fields": [n for n in _names(body) if n not in names][:6],
                                "quotes": {s: row for s, (row, _p) in kept.items()}}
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
            there = {s: _feed_row(snaps.get(s), fat) for s in names if isinstance(snaps, dict) and s in snaps}
            look["feed"] = {"code": fcode, "trades": {s: row for s, (row, _p) in there.items()}}
            for s, (_row, theirs) in there.items():      # how far apart the two last prices are, kept as a difference only
                ours = prices.get(s, (None, None, None))[2]
                if s in look["quotes"] and ours and theirs and theirs > 0:
                    look["quotes"][s]["last_vs_feed_bps"] = round(abs(ours - theirs) / theirs * 1e4, 1)
        rec["rounds"].append(look)

    for s in names:
        rec["candles"][s] = _candles(http, token, s, clock)
    rec["candles_regular_only"] = {"symbol": names[0], **_candles(http, token, names[0], clock, extended=False)}

    if stream is not None and info is not None:
        try:
            out, first_seen = stream(info, token, names)
            agree = [abs(v - ref) / ref <= 0.02 for s, vals in first_seen.items() for n, ref in zip(("1", "2", "3"), prices.get(s, ()))
                     if ref and isinstance(v := vals.get(n), (int, float))]
            sizes = [v for vals in first_seen.values() for n in ("4", "5") if isinstance(v := vals.get(n), (int, float)) and v > 0]
            # how many size values the stream gave, and nothing made from them: their unit is not verified (SIZE_UNITS)
            rec["stream"] = {**out, "price_fields_agree": sum(agree), "price_fields_compared": len(agree), "sizes_seen": len(sizes)}
        except Exception as exc:  # noqa: BLE001 - the stream test is an extra: its failure is recorded, never raised
            rec["stream"] = {"status": "error", "error": type(exc).__name__}
    elif stream is not None:
        rec["stream"] = {"status": "not run", "why": "no streamer details in the preferences answer"}
    rec["ended_at"] = datetime.fromtimestamp(clock(), timezone.utc).isoformat(timespec="seconds")
    rec["status"] = "done"
    return rec


def _median(xs: list[float]) -> float | None:
    return round(statistics.median(xs), 1) if xs else None


def _group(looks: list[dict]) -> dict:
    """One class of symbols, over every look: counts with their denominator (``looks``)."""
    sizes = [q[k] for q in looks for k in ("bidSize", "askSize") if q.get(k)]
    ages = [q["quote_age_s"] for q in looks if q.get("quote_age_s") is not None]
    return {"looks": len(looks), "realtime_true": sum(q.get("realtime") is True for q in looks),
            "two_sided": sum(q.get("two_sided") is True for q in looks),
            "sizes_present": sum(bool(q.get("bidSize")) and bool(q.get("askSize")) for q in looks),
            "locked_or_crossed": sum(q.get("locked_or_crossed") is True for q in looks),
            "median_quote_age_s": _median(ages), "max_quote_age_s": round(max(ages), 1) if ages else None,
            "median_trade_age_s": _median([q["trade_age_s"] for q in looks if q.get("trade_age_s") is not None]),
            "median_spread_bps": _median([q["spread_bps"] for q in looks if q.get("spread_bps") is not None]),
            "median_size_raw": _median(sizes), "sizes_seen": len(sizes),          # raw values, unit not verified (SIZE_UNITS)
            "median_last_vs_feed_bps": _median([q["last_vs_feed_bps"] for q in looks if q.get("last_vs_feed_bps") is not None])}


def _activity(rec: dict, rounds: list[dict], classes: dict) -> dict:
    """Each symbol's state in this run (see RECENT_TRADE_S), so a quiet name is never read as a failure of the source.
    The states are counted for the alert symbols apart: a name posted days ago may simply not be trading now."""
    ctx = rec.get("symbol_context") if isinstance(rec.get("symbol_context"), dict) else {}
    cand = rec.get("candles") if isinstance(rec.get("candles"), dict) else {}
    rows: dict[str, dict] = {}
    for s in [x for x in rec.get("symbols") or [] if isinstance(x, str)]:
        seen = [q for r in rounds if isinstance(q := (r.get("quotes") or {}).get(s), dict)]
        ages = [q["trade_age_s"] for q in seen if q.get("trade_age_s") is not None]
        vols = [q["totalVolume"] for q in seen if q.get("totalVolume") is not None]
        state = "not answered" if not seen else "active" if ages and min(ages) <= RECENT_TRADE_S else "quiet"
        today = (cand.get(s) or {}).get("today") if isinstance(cand.get(s), dict) else None
        rows[s] = {"class": classes.get(s), "state": state, "looks_answered": len(seen), "looks": len(rounds),
                   "min_trade_age_s": round(min(ages), 1) if ages else None,
                   "volume_changes": sum(a != b for a, b in zip(vols, vols[1:])),
                   "realtime_true": sum(q.get("realtime") is True for q in seen), "two_sided": sum(q.get("two_sided") is True for q in seen),
                   "candles_today": sum(v for v in today.values() if isinstance(v, int)) if isinstance(today, dict) else None,
                   **{k: v for k, v in (ctx.get(s) or {}).items() if k == "alert_age_h"}}
    states = ("active", "quiet", "not answered")
    looks = {st: [q for s, row in rows.items() if row["state"] == st and row["class"] == "alert"
                  for r in rounds if isinstance(q := (r.get("quotes") or {}).get(s), dict)] for st in states[:2]}
    return {"rule": f"active = last trade at most {RECENT_TRADE_S:.0f} s old at some look; quiet = answered, no such trade; "
                    "not answered = in no look. A quiet symbol is not a failure of the source",
            "counts": {st: sum(r["state"] == st for r in rows.values()) for st in states},
            "alert_counts": {st: sum(r["state"] == st and r["class"] == "alert" for r in rows.values()) for st in states},
            "alert_active": _group(looks["active"]), "alert_quiet": _group(looks["quiet"]), "by_symbol": rows}


def summarize(rec: dict) -> dict:
    """Counts with their denominators, from one record. Nothing here is a verdict: the requirements are judged in the
    write-up, on more than one record."""
    if rec.get("status") != "done":
        return {"status": rec.get("status") or "unreadable", "why": rec.get("why")}
    rounds = [r for r in rec.get("rounds") or [] if isinstance(r, dict)]
    classes = rec.get("classes") or {}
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
    missing: dict[str, int] = {}
    for r in rounds:
        for s in r.get("missing") or []:
            missing[s] = missing.get(s, 0) + 1
    pref = (rec.get("endpoints") or {}).get("preferences") or {}
    cand = {s: c for s, c in (rec.get("candles") or {}).items() if isinstance(c, dict)}
    only = rec.get("candles_regular_only") if isinstance(rec.get("candles_regular_only"), dict) else {}
    flags = [q["borrow_indicator"] for q in (last.get("quotes") or {}).values() if isinstance(q.get("borrow_indicator"), dict)]
    stream = rec.get("stream") if isinstance(rec.get("stream"), dict) else {}
    whole = _group([q for _s, q, _f in looks])
    return {
        "status": "done", "hours": rec.get("hours"), "session_open": rec.get("session_open"), "symbols": len(rec.get("symbols") or []),
        "symbols_by_class": {c: sum(v == c for v in classes.values()) for c in sorted(set(classes.values()))},
        "rounds_served": sum(r.get("code") == 200 and bool(r.get("quotes")) for r in rounds), "rounds": len(rounds),
        "pairs_asked": sum(r.get("asked") or 0 for r in rounds), "pairs_answered": len(looks), "missing_by_symbol": dict(sorted(missing.items())),
        "looks": len(looks), "realtime_true": whole["realtime_true"], "sizes_present": whole["sizes_present"],
        "median_quote_age_s": whole["median_quote_age_s"], "median_trade_age_s": whole["median_trade_age_s"],
        "by_class": {c: _group([q for s, q, _f in looks if classes.get(s) == c]) for c in sorted(set(classes.values()))},
        "activity": _activity(rec, rounds, classes),
        "size_units": rec.get("size_units") if isinstance(rec.get("size_units"), dict) else dict(SIZE_UNITS),
        "venues": sorted({q[k] for _s, q, _f in looks for k in ("lastMICId", "bidMICId", "askMICId") if q.get(k)})[:12],
        "compared": len(both), "schwab_trade_newer": sum(a + 5 < b for a, b in both), "feed_trade_newer": sum(b + 5 < a for a, b in both),
        "feed_two_sided": sum(bool(f and f.get("two_sided")) for _s, _q, f in looks), "feed_looks": sum(f is not None for _s, _q, f in looks),
        "feed_median_spread_bps": _median([f["spread_bps"] for _s, _q, f in looks if f and f.get("spread_bps") is not None]),
        # a ratio of two day volumes, each as its source gave it (same unit assumed, not verified): never evidence of coverage
        "feed_volume_share_median": round(statistics.median(share), 3) if share else None, "feed_volume_share_n": len(share),
        "volume_moved_between_looks": sum(moved.values()), "volume_moved_of": len(moved) * max(0, len(rounds) - 1),
        "candles": {s: {"code": c.get("code"), "count": c.get("count"), "newest_age_s": c.get("newest_age_s"),
                        "pre_market_today": c.get("pre_market_today"), "today": c.get("today")} for s, c in cand.items()},
        # answered = the request came back 200; served = it also held a bar. A stock with no trade yet today is answered
        # with no bar: a quiet stock, not a failed answer.
        "candles_served": sum(c.get("code") == 200 and bool(c.get("count")) for c in cand.values()), "candles_asked": len(cand),
        "candles_answered": sum(c.get("code") == 200 for c in cand.values()),
        "regular_only": {"symbol": only.get("symbol"), "code": only.get("code"), "count": only.get("count"),
                         "outside_regular": sum(v for k, v in (only.get("all") or {}).items() if k != "regular"),
                         "outside_regular_with_extended": sum(v for k, v in ((cand.get(only.get("symbol")) or {}).get("all") or {}).items() if k != "regular")},
        # indicator flags on the last look's quotes: not a quantity available, not a locate, not an approval to short
        "borrow_indicator": {"symbols": len(flags), "marked_shortable": sum(f.get("isShortable") is True for f in flags),
                             "marked_hard_to_borrow": sum(f.get("isHardToBorrow") is True for f in flags),
                             "quantity_field_present": sum("htbQuantity" in f for f in flags)},
        "stream": {k: stream.get(k) for k in ("status", "why", "error", "login_code", "permission", "subscriptions", "asked", "listened_s",
                                              "symbols_with_quote_updates", "symbols_with_candles", "first_data_s", "delivery_lag_s",
                                              "marked_delayed", "price_fields_agree", "price_fields_compared", "sizes_seen", "logout_code", "closed") if k in stream},
        "streamer_offered": pref.get("streamer_offered"), "level_two": pref.get("level_two"),
        "market_data_permission": pref.get("market_data_permission"),
        "statuses": {k: v.get("code") for k, v in (rec.get("endpoints") or {}).items() if isinstance(v, dict) and "code" in v},
    }


def write(rec: dict, root: Path = ROOT) -> Path:
    """One file a run. A backstop, as for every file this package writes: text that looks like a credential (40 or
    more characters of a token's alphabet in a row; no field of this record is that long) is never written: the file
    then says so and holds nothing else of the run."""
    root.mkdir(parents=True, exist_ok=True)
    at = datetime.fromisoformat(rec["started_at"]).astimezone(ET)
    path = root / f"{at:%Y-%m-%d_%H%M}.json"
    text = json.dumps({**rec, "summary": summarize(rec)}, indent=1, sort_keys=True)
    if re.search(r"[A-Za-z0-9_\-]{40,}", text):
        refused = {"rule": rec.get("rule"), "started_at": rec["started_at"], "status": "not written: the record held text that looks like a credential"}
        text = json.dumps({**refused, "summary": {"status": refused["status"]}}, indent=1, sort_keys=True)
    path.write_text(text)
    return path
