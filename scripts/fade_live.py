"""Live alert-fade book on the runner (2026-11-03; rule: docs/findings/prereg_alert_fade_2026-11-01.md).

    python scripts/fade_live.py login     # on the Mac, once: new Telegram session -> keychain sgt/tg_fade_session
    python scripts/fade_live.py push-secret   # keychain -> Fly secret over stdin (never printed)
    python scripts/fade_live.py run       # Fly: listen to the alert channel, enter/exit estimates, texts
    python scripts/fade_live.py settle    # Fly cron 20:40 ET: official results from SIP bars (research code)
    python scripts/fade_live.py borrow    # Fly cron every 15 min in market hours: IBKR borrow snapshot

The listener uses the owner's existing Telegram account (user decision 2026-11-04, replacing a dedicated account)
through its OWN session (a separate authorized device, revocable in Telegram > Settings > Devices without touching
the laptop session). The session string lives only in the keychain and the Fly secret SGT_SECRET_TG_FADE_SESSION,
and the listener subscribes to the alert channel only. Entries need ARM for the day (SMS), see
sgt.fast.fade for gates and caps. Official results reuse telegram_alert_test.attach_trades/primary_events and
alert_fade_test.score, so the book is scored exactly like the held-out test.
"""
from __future__ import annotations

import argparse
import asyncio
import hashlib
import logging
import re
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from concurrent.futures import TimeoutError as FuturesTimeout
from datetime import date, datetime, timedelta, timezone
from datetime import time as time_of
from pathlib import Path
from zoneinfo import ZoneInfo

import httpx
import pandas as pd

from alert_fade_test import LOCATE, cover, score
from backfill_alpaca import backfill
from sgt.core.secrets import get_secret
from sgt.crowd.telegram_parser import ParsedAlert, ParsedNews, parse_message
from sgt.crowd.telegram_collector import SourceMessage, TelegramCollector
from sgt.fast import borrow as borrow_mod
from sgt.fast import fade, filings, live_feed, news, reddit, scanner, signals, social, ssr_state, xsocial
from sgt.intraday.sources import AlpacaHistoricalBars
from sgt.intraday.store import ParquetBarStore
from sgt.ops import vendor_budget
from sgt.ops.sms import Sms
from sgt.ops.store import OpsStore, iso, utcnow
from sgt.pilot import fade_real
from sgt.pilot.runtime import PilotHandle
from telegram_alert_test import attach_trades, primary_events

log = logging.getLogger("fade_live")
ET = ZoneInfo("America/New_York")
CHANNEL = -1001254273411                       # MetaTradings alerts (same as alert_fade_forward.CHANNEL)
SESSION_SECRET = "tg_fade_session"
DEVICE = "SGT fade listener (Fly)"              # how the session shows in Telegram > Settings > Devices
BARS = Path("data/fast")                       # own store: never mixes with research bar stores
TICK = 10                                      # seconds between monitor passes (approval -> entry latency)
STOP_LOOK_MARGIN_S = 0.5                       # no look between passes this close to the next pass (it looks first itself)
CONTEXT_BUDGET = 8.0                           # seconds for all informational lookups of one trade text
ALERT_CONTEXT_EVERY = 10                       # seconds between passes of the every-alert source reads (alert_context)
POLL_EVERY = 3600                              # seconds between gap-filling channel polls (research record)
FORWARD_START = datetime(2026, 10, 30, tzinfo=timezone.utc)   # alert_fade_forward.FORWARD_START (amendment F1)
MAX_FADE_TEXTS_DAY = 40
MAX_PILOT_TEXTS_DAY = 150                       # real-money texts: own counter, never crowded out by paper
VOID_AFTER = timedelta(days=3)                 # SIP bars still missing after this -> void
HALT_RECHECK_S = 8.0                           # one halt judgement of the same stale print serves the looks of this long
STALE_QUOTE = timedelta(seconds=90)            # older IEX print + a large move = likely halted (RAYA 2026-11-06)
SEEN_MAX = 500                                 # symbols the live quote remembers its last answer for
HALT_MOVE = 0.10                               # high/low range in the 5 min before the last print that looks like LULD
_SYMBOL = re.compile(r"^[A-Z]{1,5}(\.[A-Z])?$")


def halted_like(client: httpx.Client, symbol: str, last_at: datetime) -> bool:
    """A stale IEX print after a violent move (>= HALT_MOVE in the 5 minutes before it) looks like a limit-up/down
    halt; a stale print without one is a stock that is just quiet on IEX (SNT 2026-11-06 traded every minute on SIP
    while IEX was silent). Unknown (no bars) counts as halted: waiting is the safe side."""
    b = live_bars(client, symbol, last_at + timedelta(minutes=1))
    if b.empty:
        return True
    w = b[b.ts >= last_at - timedelta(minutes=5)]
    if w.empty or w.low.min() <= 0:
        return True
    return bool(w.high.max() / w.low.min() - 1 >= HALT_MOVE)


def iex_last(client: httpx.Client, role: str = live_feed.LONG_STOP):
    """The free feed's last print, raw: ``last(symbol)`` -> ``{"px", "at"}`` or ``{"why": ...}``. ONE request and no
    judgement about staleness or halts (2026-11-25, for ``long_book.between_candles``, which uses a print only if it
    was made after its long was booked). IEX's "last trade" moves on round lots only. External data: anything not
    exactly as expected is a "why", never a number."""
    def last(symbol: str) -> dict:
        if not _SYMBOL.match(symbol):
            return {"why": "not a symbol"}
        try:
            r = client.get(f"/v2/stocks/{symbol}/trades/latest", params={"feed": live_feed.feed(role)})
            if r.status_code != 200:
                return {"why": f"the request failed (HTTP {r.status_code})"}
            body = r.json()
            t = body.get("trade") if isinstance(body, dict) else None
            if not isinstance(t, dict):
                return {"why": "the answer carries no trade"}
            p = t.get("p")
            if not isinstance(p, (int, float)) or isinstance(p, bool) or not p > 0:
                return {"why": "the print has no price"}
            at = pd.Timestamp(str(t.get("t", ""))).to_pydatetime(warn=False)   # nanosecond ISO from Alpaca
            if at.tzinfo is None:
                return {"why": "the print carries no time"}
            x = t.get("x")                               # the print's exchange code (feed provenance, 2026-12-10)
            return {"px": float(p), "at": at.isoformat(), **({"x": x[:4]} if isinstance(x, str) and x else {})}
        except (httpx.HTTPError, ValueError, TypeError) as exc:
            log.warning("last print %s failed: %s", symbol, type(exc).__name__)
            return {"why": f"the request failed ({type(exc).__name__})"}
    return last


def iex_book(client: httpx.Client, role: str = live_feed.LONG_ENTRY_QUOTE):
    """The free feed's standing quote: ONE exchange's best bid and offer (IEX), not the national best (2026-11-25;
    ``sgt.fast.long_quote`` says what that can and cannot stand for). Returns ``book(symbol)`` -> a dict with ``bid``,
    ``ask``, ``bid_size``, ``ask_size`` (shares) and ``at`` (the quote's time), or ``{"why": ...}``. External data:
    anything not exactly as expected is a "why", never a number. One request, the client's timeout."""
    def book(symbol: str) -> dict:
        if not _SYMBOL.match(symbol):
            return {"why": "not a symbol"}
        try:
            r = client.get(f"/v2/stocks/{symbol}/quotes/latest", params={"feed": live_feed.feed(role)})
            if r.status_code != 200:
                return {"why": f"the quote request failed (HTTP {r.status_code})"}
            body = r.json()
            q = body.get("quote") if isinstance(body, dict) else None
            if not isinstance(q, dict):
                return {"why": "the answer carries no quote"}
            at = pd.Timestamp(str(q.get("t", ""))).to_pydatetime(warn=False)   # nanosecond ISO from Alpaca
            if at.tzinfo is None:
                return {"why": "the quote carries no time"}
            num = lambda k: q[k] if isinstance(q.get(k), (int, float)) and not isinstance(q.get(k), bool) else None  # noqa: E731
            code = lambda k: q[k][:4] if isinstance(q.get(k), str) and q[k] else None  # noqa: E731 - exchange codes
            return {"bid": num("bp"), "ask": num("ap"), "bid_size": num("bs"), "ask_size": num("as"), "at": at.isoformat(),
                    **{k: code(v) for k, v in (("ask_exchange", "ax"), ("bid_exchange", "bx")) if code(v)}}
        except (httpx.HTTPError, ValueError, TypeError) as exc:
            log.warning("quote book %s failed: %s", symbol, type(exc).__name__)
            return {"why": f"the quote request failed ({type(exc).__name__})"}
    return book


def iex_quote(client: httpx.Client, now=lambda: datetime.now(timezone.utc), role: str = live_feed.SHORT):
    """Latest IEX trade price, or None when that price cannot be used. Review 2026-11-06: RAYA's alert came during a
    LULD halt and the book 'entered' at the last pre-halt print ($1.425; reopen $1.52), so a print older than
    STALE_QUOTE after a violent move is not a price (entry waits for real trading, like the research rule). But SNT the
    same day was only quiet on IEX while trading every minute on SIP; skipping it diverged from the research rule, so a
    stale print WITHOUT such a move is still used (thin on IEX, not halted)."""
    seen: dict[str, dict] = {}                  # symbol -> what the last call saw (2026-11-24: a record, never a rule)
    halt_seen: dict[str, tuple] = {}            # symbol -> (print time, verdict, when judged): see _halted below

    def _halted(symbol: str, at: datetime) -> bool:
        """``halted_like`` for a stale print, asked at most once every HALT_RECHECK_S while the print is the same one.
        2026-12-14 (stop-look-v2): the open shorts are now looked at every 2 s, and each look of a halted stock would
        otherwise add one bars request. The verdict is reused by whoever asks within those seconds, a pass included:
        it is about the same print, so it would be the same verdict. A new print is always judged on its own."""
        was = halt_seen.get(symbol)
        if was is not None and was[0] == at and time.monotonic() - was[2] < HALT_RECHECK_S:
            return was[1]
        verdict = halted_like(client, symbol, at)
        if len(halt_seen) >= SEEN_MAX:
            halt_seen.pop(next(iter(halt_seen)))
        halt_seen[symbol] = (at, verdict, time.monotonic())
        return verdict

    def quote(symbol: str, since: datetime | None = None) -> float | None:
        """``since``: only a print at or after it is a price (entry: the tested bar's start, fade.entry_start).
        ``quote.seen[symbol]`` holds what this call saw: the print's time (``at``), the price it returned (``px``,
        only when it returned one) and, when it gave no price, why (``why``); the short book writes them on the
        trade's row. Only the short book's own thread calls this quote."""
        if not _SYMBOL.match(symbol):
            return None
        note = seen[symbol] = {"at": None, "why": "the quote request failed"}
        if len(seen) > SEEN_MAX:                # bounded: one entry per symbol asked about
            seen.pop(next(iter(seen)))
        try:
            r = client.get(f"/v2/stocks/{symbol}/trades/latest", params={"feed": live_feed.feed(role)})
            if r.status_code != 200:
                note["why"] = f"the quote request failed (HTTP {r.status_code})"
                return None
            t = r.json().get("trade", {})
            p = float(t.get("p", 0))
            at = pd.Timestamp(str(t.get("t", ""))).to_pydatetime(warn=False)   # nanosecond ISO from Alpaca
            if at.tzinfo is None:
                note["why"] = "the feed's last print carries no time"
                return None
            note["at"] = at.isoformat()
            if isinstance(t.get("x"), str) and t["x"]:
                note["x"] = t["x"][:4]          # the print's exchange code (feed provenance, 2026-12-10)
            if since is not None and at < since:
                # no print yet in the tested entry bar (e.g. halted right after the alert). The free feed's "last
                # print" is its last ROUND-LOT print: odd lots do not move it (GLXG 2026-11-24).
                note["why"] = (f"no free-feed print at or after the entry bar yet (its last print "
                               f"{at.astimezone(fade.ET):%H:%M:%S} ET)")
                return None
            if now() - at > STALE_QUOTE and _halted(symbol, at):
                log.info("quote %s stale (%s) after a large move: likely halted, no price yet", symbol, at.isoformat())
                note["why"] = (f"free-feed print {at.astimezone(fade.ET):%H:%M:%S} ET is over "
                               f"{int(STALE_QUOTE.total_seconds())} s old after a large move (likely halted)")
                return None
            note["why"] = None if p > 0 else "the feed's last print has no price"
            if p > 0:
                note["px"] = p                  # 2026-11-27: ties this record to the price returned (fade._bound)
            return p if p > 0 else None
        except (httpx.HTTPError, ValueError, TypeError) as exc:
            log.warning("quote %s failed: %s", symbol, type(exc).__name__)
            note["why"] = f"the quote request failed ({type(exc).__name__})"
            return None
    def traded_between(symbol: str, start: datetime, end: datetime) -> tuple[str, str]:
        """Did the FREE feed print any trade of ``symbol`` in [start, end), odd lots included (they do not move its
        "latest trade")? ("yes", when and how much) / ("no", "") / ("unknown", why). "no" is this feed's silence
        and nothing more: IEX carries a small share of a stock's trades, so it is never evidence of a halt or of an
        untraded minute. The answer is external data: anything not exactly as expected is "unknown"."""
        if not _SYMBOL.match(symbol) or not end > start:
            return "unknown", "nothing to look at"
        try:
            r = client.get(f"/v2/stocks/{symbol}/trades", params={"feed": live_feed.feed(role), "start": start.isoformat(),
                                                                 "end": end.isoformat(), "limit": 5})
            if r.status_code != 200:
                return "unknown", f"HTTP {r.status_code}"
            body = r.json()
            rows = body.get("trades") if isinstance(body, dict) else None
            if rows is None:
                return "no", ""
            if not isinstance(rows, list):
                return "unknown", "unexpected answer"
            for t in rows[:5]:
                if not isinstance(t, dict):
                    continue
                at = pd.Timestamp(str(t.get("t", ""))).to_pydatetime(warn=False)
                px, size = float(t.get("p", 0)), float(t.get("s", 0))
                if at.tzinfo is not None and start <= at < end and px > 0 and size > 0:
                    return "yes", f"traded {at.astimezone(fade.ET):%H:%M:%S} ET, {size:g} shares at ${px:g}"
            return "no", ""
        except (httpx.HTTPError, ValueError, TypeError) as exc:
            log.warning("trade list %s failed: %s", symbol, type(exc).__name__)
            return "unknown", type(exc).__name__
    quote.since_aware = True
    quote.seen = seen
    quote.source = live_feed.label("last_trade")                                 # written on an exit's row (11-27)
    quote.traded_between = traded_between
    return quote


class LiveClientSource:
    """MessageSource over the listener's own connected client (plan 2026-11-04 W2): the research record is
    filled on the runner without a second Telegram login (one auth key, one process)."""

    def __init__(self, client) -> None:
        self.client = client

    async def iter_messages(self, channel: str, *, min_id: int, limit: int, since: datetime | None = None):
        kwargs = {"reverse": True, "limit": limit, "min_id": min_id}
        if since is not None and min_id == 0:
            kwargs["offset_date"] = since
        async for msg in self.client.iter_messages(int(channel), **kwargs):
            if msg is not None:
                yield to_source(msg)


def to_source(msg) -> SourceMessage:
    return SourceMessage(id=int(msg.id), date=msg.date.astimezone(timezone.utc), text=msg.message or "",
                         edited_at=msg.edit_date.astimezone(timezone.utc) if msg.edit_date else None)


def asset_client() -> httpx.Client:
    from sgt.config import get_settings

    h = {"APCA-API-KEY-ID": get_secret("alpaca_key_id"), "APCA-API-SECRET-KEY": get_secret("alpaca_secret_key")}
    # another host (the paper account): the budget's transport passes it through uncounted
    return vendor_budget.client(vendor_budget.BACKGROUND, base_url=get_settings().alpaca_paper_url.rstrip("/"), headers=h, timeout=5)


def alpaca_asset(client: httpx.Client):
    def get(symbol: str) -> dict:
        if not _SYMBOL.match(symbol):
            return {}
        r = client.get(f"/v2/assets/{symbol}")
        r.raise_for_status()
        j = r.json()
        return j if isinstance(j, dict) else {}
    return get


def iex_context(client: httpx.Client, db: OpsStore | None = None):
    """Tape for the request text from the IEX snapshot (IEX trades only, so approximate): % vs prior close and
    today's open, distance below today's high, today's VWAP, and today's volume so far vs all of yesterday's."""
    def ctx(symbol: str) -> dict:
        if not _SYMBOL.match(symbol):
            return {}
        try:                                     # 2026-12-10: a failed read is "no context", never an exception
            r = client.get(f"/v2/stocks/{symbol}/snapshot", params={"feed": live_feed.feed(live_feed.CONTEXT)})
            if r.status_code != 200:
                return {}
            j = r.json() if isinstance(r.json(), dict) else {}
        except (httpx.HTTPError, ValueError) as exc:
            log.warning("context %s failed: %s", symbol, type(exc).__name__)
            return {}
        day, prev = j.get("dailyBar") or {}, j.get("prevDailyBar") or {}
        px = float((j.get("latestTrade") or {}).get("p") or 0)
        o, h, vw, v = (float(day.get(k) or 0) for k in ("o", "h", "vw", "v"))
        pc, pv = float(prev.get("c") or 0), float(prev.get("v") or 0)
        out = {}
        if px > 0 and pc > 0:
            out["chg_day"] = px / pc - 1
        if px > 0 and o > 0:
            out["chg_open"] = px / o - 1
        if px > 0 and h >= px:
            out["off_high"] = px / h - 1
        if vw > 0:
            out["vwap"] = vw
        if v > 0 and pv > 0:
            out["rvol"] = v / pv
        now = datetime.now(timezone.utc)
        bars = live_bars(client, symbol, now)
        if not bars.empty:
            out["signals"] = signals.snapshot(bars, pd.Timestamp(now), prev_close=pc or None, prior_day_volume=pv or None)
        # Review 2026-11-09: these ran one after another inside the serial monitor pass (worst case ~100 s: Reddit
        # alone up to 15 pages x 5 s), delaying every other trade's stop/exit and the real-money step. Now in
        # parallel with one wall-clock budget; anything late is None = unknown (texts already treat None that way).
        jobs = {"news": lambda: live_news(client, symbol, now),
                "filings": lambda: filings.lookup(symbol, now, since_8k=news.window_start(now)),
                "social": lambda: social.lookup(symbol, now),
                "x": lambda: xsocial.lookup(symbol, now, db=db),    # None = dormant (no key), capped or unknown
                "reddit": lambda: reddit.lookup(symbol, now)}       # None = unknown (ApeWisdom down)
        out.update(gather(jobs, CONTEXT_BUDGET))
        return out
    return ctx


_POOL = ThreadPoolExecutor(max_workers=8, thread_name_prefix="ctx")


_ALERT_POOL = ThreadPoolExecutor(max_workers=4, thread_name_prefix="alertctx")   # every-alert reads: their own workers,
#                                                  so a slow source there never delays a trade text's lookups (_POOL)


def gather(jobs: dict, budget: float, pool: ThreadPoolExecutor | None = None) -> dict:
    """Run informational lookups in parallel; each result or None if it failed or missed the shared deadline."""
    pool = pool or _POOL
    futs = {k: pool.submit(f) for k, f in jobs.items()}
    deadline = time.monotonic() + budget
    out = {}
    for k, fut in futs.items():
        try:
            out[k] = fut.result(timeout=max(0.0, deadline - time.monotonic()))
        except FuturesTimeout:
            log.warning("context %s missed the %.0fs budget", k, budget)
            out[k] = None
        except Exception as exc:  # noqa: BLE001 - informational: a failed lookup is unknown, never fatal
            log.warning("context %s failed: %s", k, type(exc).__name__)
            out[k] = None
    return out


def live_bars(client: httpx.Client, symbol: str, at: datetime, role: str = live_feed.CONTEXT) -> pd.DataFrame:
    """Today's IEX 1-minute bars up to ``at`` for the chart read in the text; empty on any failure. ``role``: the long
    book reads its setup candles through this with ``live_feed.LONG_SETUP`` (pinned to the feed its setups were
    tested on, owner's decision F3 2026-12-10)."""
    start = datetime.combine(at.astimezone(ET).date(), datetime.min.time(), ET).replace(hour=4)
    try:
        r = client.get(f"/v2/stocks/{symbol}/bars", params={"timeframe": "1Min", "feed": live_feed.feed(role),
                                                             "limit": 1000, "start": start.isoformat(),
                                                             "end": at.isoformat()})
        j = r.json() if r.status_code == 200 else None
    except (httpx.HTTPError, ValueError):
        return pd.DataFrame()
    rows = j.get("bars") if isinstance(j, dict) else None
    if not isinstance(rows, list):
        return pd.DataFrame()
    ok = [x for x in rows[:1000] if isinstance(x, dict) and all(isinstance(x.get(k), (int, float)) for k in "ohlcv")]
    if not ok:
        return pd.DataFrame()
    f = pd.DataFrame({"ts": pd.to_datetime([x.get("t") for x in ok], utc=True, errors="coerce"),
                      **{n: [float(x[k]) for x in ok] for k, n in zip("ohlcv", ("open", "high", "low", "close", "volume"))}})
    return f.dropna(subset=["ts"]).sort_values("ts").reset_index(drop=True)


TAPE_EVERY = 30                                # seconds between official-tape stop checks (sgt.fast.tape_check); 60 until 2026-11-18 (owner)
PRINT_PAGES, PRINT_LIMIT = 5, 10_000            # official prints of one text's two minutes: bounded


def official_prints(client: httpx.Client):
    """(symbol, start, end) -> OFFICIAL (SIP) prints in that span as rows (ns, price, size), cleaned as the research
    cleans them, for ``sgt.fast.text_px``; None on any failed request (the caller retries another night). External
    bytes: at most PRINT_PAGES pages, rows that do not parse are dropped by ``clean_trades``."""
    from sgt.decision.intrabar import clean_trades

    def prints(symbol: str, start: datetime, end: datetime):
        rows, token = [], None
        for _ in range(PRINT_PAGES):
            params = {"feed": "sip", "limit": PRINT_LIMIT, "start": start.isoformat(), "end": end.isoformat()}
            if token:
                params["page_token"] = token
            try:
                r = client.get(f"/v2/stocks/{symbol}/trades", params=params)
                j = r.json() if r.status_code == 200 else None
            except (httpx.HTTPError, ValueError):
                return None
            if not isinstance(j, dict):
                return None
            got = j.get("trades")
            if got is not None and not isinstance(got, list):
                return None
            rows += [x for x in (got or []) if isinstance(x, dict)]
            token = j.get("next_page_token")
            if not isinstance(token, str) or not token:
                break
        return clean_trades(rows)
    return prints


def official_bars(client: httpx.Client):
    """(symbol, start, end) -> the OFFICIAL (SIP) 1-minute bars in that span, for ``tape_check``; empty on any failure
    or while the span is too recent to be free (the check simply looks again a minute later). External bytes: only
    rows that are whole, numeric bars are kept, at most 1,000."""
    def bars(symbol: str, start: datetime, end: datetime) -> pd.DataFrame:
        try:
            r = client.get(f"/v2/stocks/{symbol}/bars", params={"timeframe": "1Min", "feed": "sip", "limit": 1000,
                                                                 "start": start.isoformat(), "end": end.isoformat()})
            j = r.json() if r.status_code == 200 else None
        except (httpx.HTTPError, ValueError):
            return pd.DataFrame()
        rows = j.get("bars") if isinstance(j, dict) else None
        if not isinstance(rows, list):
            return pd.DataFrame()
        ok = [x for x in rows[:1000] if isinstance(x, dict) and isinstance(x.get("t"), str)
              and all(isinstance(x.get(k), (int, float)) and not isinstance(x.get(k), bool) for k in "ohlc")]
        if not ok:
            return pd.DataFrame()
        f = pd.DataFrame({"ts": pd.to_datetime([x["t"] for x in ok], utc=True, errors="coerce"),
                          **{n: [float(x[k]) for x in ok] for k, n in zip("ohlc", ("open", "high", "low", "close"))}})
        return f.dropna(subset=["ts"]).sort_values("ts").reset_index(drop=True)
    return bars


def live_news(client: httpx.Client, symbol: str, at: datetime) -> dict | None:
    """Company news before ``at`` from Alpaca's Benzinga feed, labelled exactly as prereg_fade_news measured it.
    None = unknown (API down); the text then says so instead of implying 'no news'."""
    try:
        r = client.get("/v1beta1/news", params={"symbols": symbol, "start": news.window_start(at).isoformat(),
                                                "end": at.isoformat(), "limit": 50, "sort": "desc"})
        items = r.json().get("news") if r.status_code == 200 else None
    except (httpx.HTTPError, ValueError):
        return None
    if not isinstance(items, list):
        return None
    rows = [{"created_at": a.get("created_at"), "symbols": ",".join(str(x) for x in (a.get("symbols") or [])[:20]),
             "headline": news.clean(a.get("headline"))} for a in items[:50] if isinstance(a, dict)]
    out = news.flags(symbol, at, pd.DataFrame(rows, columns=["created_at", "symbols", "headline"]))
    try:        # 2026-12-15 (ctx-meta-v1): the items' own times beside the flags; no gate reads this key
        out["meta"] = news_meta(items, at)
    except Exception:  # noqa: BLE001 - a record: failing to build it must never change what the news read returns
        log.exception("news meta for %s not built", symbol)
    return out


NEWS_META_MAX = 20


def news_meta(items: list, at: datetime) -> dict:
    """What the vendor's answer says about WHEN: per item its id, creation and update times, how many symbols it
    names, its feed, and a digest of the headline (never the text: whether the vendor's terms allow the text to be
    kept apart from the trade's own row or sent on is unresolved). At most NEWS_META_MAX items, newest first as
    served."""
    rows = [a for a in items if isinstance(a, dict)]
    return {"window_end": at.isoformat(), "items_served": len(rows), "items": [
        {"id": (a["id"] if isinstance(a.get("id"), int) and not isinstance(a.get("id"), bool) else
                str(a["id"])[:40] if isinstance(a.get("id"), str) else None),
         "created_at": str(a.get("created_at"))[:40] if a.get("created_at") else None,
         "updated_at": str(a.get("updated_at"))[:40] if a.get("updated_at") else None,
         "symbols": len(a.get("symbols") or []) if isinstance(a.get("symbols"), list) else None,
         "feed": str(a.get("source"))[:24] if a.get("source") else None,
         "headline_sha256_16": hashlib.sha256(str(a.get("headline") or "").encode()).hexdigest()[:16]}
        for a in rows[:NEWS_META_MAX]]}


SCAN_TIMEOUT = 15.0                            # the multi-symbol bars request is large
MAX_SCAN_TEXTS_DAY = 80                        # anti-spam ceiling on scanner texts (2 per trade)
SCAN_EVERY, UNIVERSE_EVERY, UNIVERSE_MAX, SCAN_PAGES = 60, timedelta(minutes=5), 120, 10
MAX_ARMED_TEXTS_DAY = 100                      # armed-setup texts: their own count, so they can never use up the
                                                # limit of the trade texts (entry and exit of every long)
LONG_EVERY, MAX_LONG_TEXTS_DAY = 15, 100        # live paper long book: pass every 15 s (30 until 2026-11-18, owner: a
                                                # closed candle and a fill are seen, and texted, sooner)


class ScanState:
    """Scanner universe cache (prereg_scanner_book_2026-11-09) and today's betas (ground rule 2026-11-10)."""

    def __init__(self) -> None:
        self.universe: list[str] = []
        self.at: datetime | None = None
        self.beta: dict[str, float | None] = {}
        self.borrow = None                      # 2026-12-25: BorrowBook.lookup, for the record at detection


def scan_evidence(client: httpx.Client, state: ScanState, sym: str, ev: dict, now: datetime) -> dict:
    """What was known when a spike was detected (owner brief #76): the borrow fact in hand, the move, the feed's bar
    coverage and the quote. Each part is read on its own; a part that fails is named in ``evidence_note`` and left
    empty. Nothing here can refuse, delay or change a spike: it is called after the spike is on record."""
    out, notes = {k: ev.get(k) for k in ("runup", "vol_x", "bars_seen", "bars_expected")}, []
    if state.borrow is not None:
        try:
            out.update({k: v for k, v in state.borrow(sym, now).items() if k.startswith("ib_")})
        except Exception as exc:  # noqa: BLE001 - evidence only
            notes.append(f"borrow: {type(exc).__name__}")
    else:
        notes.append("borrow: no list reader")
    try:                                         # ONE exchange's standing quote (IEX), not the national best
        q = iex_book(client, role=live_feed.CONTEXT)(sym)
        if "why" in q:
            notes.append("quote: " + str(q["why"])[:60])
        else:
            out["bid"], out["ask"] = q.get("bid"), q.get("ask")
            out["quote_at"] = q.get("at")
    except Exception as exc:  # noqa: BLE001 - evidence only
        notes.append(f"quote: {type(exc).__name__}")
    try:                                         # 2026-12-25: would a short at the bid have been executable at all?
        out.update(ssr_state.state(daily_lows(client, sym, now), now.astimezone(ET).date().isoformat()))
    except Exception as exc:  # noqa: BLE001 - evidence only
        notes.append(f"restriction: {type(exc).__name__}")
    out["evidence_note"] = "; ".join(notes)[:200] or None
    return out


def daily_lows(client: httpx.Client, symbol: str, now: datetime) -> list[dict]:
    """The official tape's last daily bars of one symbol, unadjusted, as [{"d", "l", "c"}] (at most 10). One bounded
    request for data at least 16 minutes old (what the free plan serves). Raises on anything but a readable answer:
    the caller records the failure, it never becomes a state."""
    if not _SYMBOL.match(symbol):
        raise ValueError("not a symbol")
    end = now - timedelta(minutes=16)
    r = client.get(f"/v2/stocks/{symbol}/bars", params={
        "timeframe": "1Day", "feed": "sip", "adjustment": "raw", "limit": 10,
        "start": (end - timedelta(days=12)).date().isoformat(), "end": end.isoformat()}, timeout=SCAN_TIMEOUT)
    if r.status_code != 200:
        raise OSError(f"HTTP {r.status_code}")
    body = r.json()
    rows = body.get("bars") if isinstance(body, dict) else None
    if not isinstance(rows, list):
        raise ValueError("the answer carries no bars")
    out = []
    for b in rows[:10]:
        if isinstance(b, dict) and isinstance(b.get("t"), str):
            day = pd.Timestamp(b["t"]).tz_convert(ET).date().isoformat() if pd.Timestamp(b["t"]).tzinfo else b["t"][:10]
            out.append({"d": day, "l": b.get("l"), "c": b.get("c")})
    return out


def daily_for_beta(symbols: list[str]) -> dict[str, pd.DataFrame]:
    """Split-adjusted SIP daily bars for the beta ground rule (sgt.fast.beta), ~400 calendar days."""
    from sgt.megacap.live import alpaca_bars, to_daily

    end = datetime.now(ET) - timedelta(minutes=16)
    frames = alpaca_bars(symbols, "1Day", (end - timedelta(days=400)).date().isoformat(), end.isoformat(),
                         feed="sip", adjustment="all")
    return {s: to_daily(f) for s, f in frames.items() if len(f)}


def scan_universe(client: httpx.Client, db: OpsStore, session: str) -> list[str]:
    """Top-50 gainers ($1-50, tradable symbols) + the channel's symbols today, at most UNIVERSE_MAX."""
    out: list[str] = []
    try:
        r = client.get("/v1beta1/screener/stocks/movers", params={"top": 50})
        gainers = (r.json() or {}).get("gainers") if r.status_code == 200 else None
        for g in gainers if isinstance(gainers, list) else []:
            sym, px = str((g or {}).get("symbol") or ""), (g or {}).get("price")
            if scanner.tradable_symbol(sym) and isinstance(px, (int, float)) and fade.PRICE_MIN <= px <= fade.PRICE_MAX:
                out.append(sym)
    except (httpx.HTTPError, ValueError) as exc:
        log.warning("scanner movers failed: %s", type(exc).__name__)
    with db.tx() as c:                          # the channel's names over the last week (repeat runners)
        out += [r[0] for r in c.execute("SELECT DISTINCT symbol FROM fade_trades WHERE session>=? ORDER BY session DESC",
                                        ((date.fromisoformat(session) - timedelta(days=7)).isoformat(),))]
    from sgt.megacap.live import EXT_TICKERS, TICKERS   # owner 2026-11-09: also the stocks our models follow
    out += list(TICKERS) + list(EXT_TICKERS)
    return list(dict.fromkeys(s for s in out if scanner.tradable_symbol(s)))


BETA_BUDGET = 3.0                               # seconds: the beta lookup never holds up the stop checks for long


def entry_beta(db: OpsStore, symbol: str, at: datetime, fetch=None) -> float | None:
    """Beta for amendment F7, from the session cache or one daily-bar fetch, inside BETA_BUDGET; None = unknown."""
    from sgt.fast import beta as beta_mod

    session = at.astimezone(ET).date().isoformat()
    f = fetch or daily_for_beta
    return gather({"beta": lambda: beta_mod.betas(db, [symbol], session, f).get(symbol)}, BETA_BUDGET)["beta"]


SCAN_BETA_BUDGET = 10.0                         # seconds per universe refresh; a late fetch still fills the cache


def ranked_universe(db: OpsStore, symbols: list[str], session: str, fetch=daily_for_beta) -> tuple[list[str], dict]:
    """Owner ground rule 2026-11-10: beta >= 3 names first, then the rest; capped at UNIVERSE_MAX after ranking. The
    beta lookup runs inside SCAN_BETA_BUDGET (review F-3): the scanner's stop/exit checks are never held up for long."""
    from sgt.fast import beta as beta_mod

    b = gather({"beta": lambda: beta_mod.betas(db, symbols, session, fetch)}, SCAN_BETA_BUDGET)["beta"] or {}
    return beta_mod.prioritize(symbols, b)[:UNIVERSE_MAX], b


def scan_bars(client: httpx.Client, symbols: list[str], start: datetime) -> dict[str, pd.DataFrame]:
    """Today's IEX 1-minute bars for many symbols (multi-symbol endpoint, bounded pages)."""
    out: dict[str, list] = {}
    token, pages = None, 0
    while symbols and pages < SCAN_PAGES:
        try:
            params = {"symbols": ",".join(symbols), "timeframe": "1Min", "start": start.isoformat(),
                      "feed": live_feed.feed(live_feed.CONTEXT), "limit": 10000}
        except live_feed.LiveFeedError:          # a refused configuration: nothing is read
            break
        if token:
            params["page_token"] = token
        try:
            r = client.get("/v2/stocks/bars", params=params, timeout=SCAN_TIMEOUT)
        except httpx.HTTPError as exc:          # 2026-11-09: 4 read timeouts/hour on the 94-symbol request
            log.warning("scanner bars failed: %s", type(exc).__name__)
            break
        if r.status_code != 200:
            log.warning("scanner bars -> %s", r.status_code)
            break
        j = r.json() or {}
        for sym, rows in (j.get("bars") or {}).items():
            if isinstance(rows, list):
                out.setdefault(sym, []).extend(x for x in rows if isinstance(x, dict))
        token, pages = j.get("next_page_token"), pages + 1
        if not token:
            break
    frames = {}
    for sym, rows in out.items():
        f = pd.DataFrame(rows).rename(columns={"t": "ts", "o": "open", "h": "high", "l": "low", "c": "close", "v": "volume"})
        if {"ts", "open", "high", "low", "close", "volume"} <= set(f):
            frames[sym] = f.assign(ts=pd.to_datetime(f.ts, utc=True))[["ts", "open", "high", "low", "close", "volume"]]
    return frames


def scan_tick(client: httpx.Client, db: OpsStore, quote, state: ScanState, now: datetime | None = None,
              send=None) -> int:
    """One scanner pass: refresh the universe, detect spikes on complete bars, advance the book. Returns new trades."""
    now = now or datetime.now(timezone.utc)
    et = now.astimezone(ET)
    from sgt.intraday.calendar import default_calendar

    cal, new = default_calendar(), 0
    # Adversarial pass 1 (F-8): detection runs only inside the regular session, but the open trades' stop/exit checks
    # below ALWAYS run, so a trade due out at the close is closed at the close (it used to stay open overnight).
    if cal.is_session(et.date()) and cal.bounds(et.date()).rth_open <= now < cal.bounds(et.date()).rth_close:
        new = _scan_detect(client, db, state, now, et)
    scanner.step(db, quote, now, send)
    return new


def _scan_detect(client: httpx.Client, db: OpsStore, state: ScanState, now: datetime, et: datetime) -> int:
    session = et.date().isoformat()
    if state.at is None or now - state.at >= UNIVERSE_EVERY:
        syms = scan_universe(client, db, session)
        try:                                     # beta ranking must never cost the stop/exit checks (see #64)
            state.universe, state.beta = ranked_universe(db, syms, session)
        except Exception:  # noqa: BLE001 - priority only: fall back to the unranked universe; logged
            log.exception("beta ranking failed")
            state.universe, state.beta = syms[:UNIVERSE_MAX], {}
        state.at = now
    new = 0
    try:
        if et.time() < time_of(15, 46):
            start = datetime.combine(et.date(), time_of(9, 30), ET)
            for sym, f in scan_bars(client, state.universe, start).items():
                ev = scanner.detect(f, now)
                if ev is not None and scanner.record(db, sym, ev, now, state.beta.get(sym)):
                    new += 1
                    log.info("scanner %s spike at %s", sym, ev["bar_ts"])
                    try:                         # 2026-12-25: evidence for the record, after the spike is stored
                        scanner.stamp(db, sym, session, scan_evidence(client, state, sym, ev, now))
                    except Exception:  # noqa: BLE001 - the spike stays on record without its evidence; logged
                        log.exception("scanner evidence for %s not stored", sym)
    except Exception:  # noqa: BLE001 - detection failing must never skip the open trades' stop/exit checks
        log.exception("scanner detection failed")
    return new


AI_EVERY, AI_RECHECK = 60, timedelta(hours=1)


SIP_LAG = timedelta(minutes=16)                # free SIP data ends 15 minutes before now (request refused past it)


def ai_bars(client: httpx.Client, symbol: str, start: datetime, end: datetime,
            now=lambda: datetime.now(timezone.utc)) -> pd.DataFrame:
    """1-minute bars for one trade's window, for the per-trade AI review. 2026-11-12: SIP (all venues; free, 15 min
    late, end capped) first, IEX only when SIP has nothing; the feed is in ``attrs["feed"]``. IEX alone showed RETO's
    09:47 entry bar as a halt gap, and the review called a real post-alert entry a pre-halt print."""
    if not _SYMBOL.match(symbol):
        return pd.DataFrame()
    for feed, stop in (("sip", min(end, now() - SIP_LAG)), ("iex", end)):
        if stop <= start:
            continue
        r = client.get(f"/v2/stocks/{symbol}/bars", params={"timeframe": "1Min", "start": start.isoformat(),
                                                            "end": stop.isoformat(), "feed": feed, "limit": 400})
        rows = (r.json() or {}).get("bars") if r.status_code == 200 else None
        if not isinstance(rows, list) or not rows:
            continue
        f = pd.DataFrame([x for x in rows if isinstance(x, dict)]).rename(
            columns={"t": "ts", "o": "open", "h": "high", "l": "low", "c": "close", "v": "volume"})
        f = f.assign(ts=pd.to_datetime(f.ts, utc=True))[["ts", "open", "high", "low", "close", "volume"]]
        f.attrs["feed"] = feed.upper()
        return f
    return pd.DataFrame()


def stop_look_once(db: OpsStore, send, quote, health) -> int:
    """One look between two passes (stop-look-v2, owner 2026-12-14): the exit check of the open shorts only.
    Not run while the feed is marked unavailable: the pass's own guard decides that, and a look never probes and
    never texts about the feed. Its requests are not counted towards the pass's feed verdict (``Health.unnoted``):
    a pass is judged on its own requests, exactly as before the looks existed. Returns how many shorts were open."""
    if health.blocked():
        return 0
    with health.unnoted():
        return fade.look_stops(db, send, quote)


def entry_look_once(db: OpsStore, send, quote, health, pace, **how) -> int:
    """One entry look between two passes (entry-look-v1, owner 2026-12-14): the entry check of the shorts waiting
    inside their registered minute, by the pass's own ``fade._enter``. Like a stop look it is not run while the feed
    is marked unavailable (the pass's guard decides that, and the pass enters nothing then either) and its requests
    are not counted towards the pass's feed verdict. ``how``: the borrow, context, news, beta and start-time readers
    the pass itself uses. Returns how many shorts are in, or within one pass of, their registered minute."""
    if health.blocked():
        return 0
    with health.unnoted():
        return fade.look_entries(db, send, quote, pace=pace, **how)


async def looks_between_passes(run_look, *, tick: float = TICK, clock=time.monotonic, sleep=asyncio.sleep,
                               changed=None) -> int:
    """Spend the ``tick`` between two passes looking at the open shorts (stop-look-v2) and at the shorts waiting in
    their registered minute (entry-look-v1), owner 2026-12-14.
    ``run_look()`` runs one round and returns how many shorts were open, or ``(open, waiting to enter)``. The next
    round comes ``fade.stop_look_every(open)`` later whenever a short is open: the stop looks keep that pace whatever
    is waiting to enter. With none open and some waiting it comes ``fade.entry_look_every(waiting)`` later. With
    neither there is nothing to look at: no further round is run in this tick (a round is a database read) unless
    ``changed()`` reads differently than at the last round, which is how the loop learns that an alert has arrived
    since (an in-memory counter, checked every STOP_LOOK_S). No round is started within STOP_LOOK_MARGIN_S of the
    next pass, which checks the exits first itself. A round that fails is logged and the looks go on. Returns the
    number of rounds made. The wait is never longer than the tick: a slow look only means fewer looks, never a later
    pass than the look itself took."""
    until, wait, n, idle, mark = clock() + tick, fade.STOP_LOOK_S, 0, False, None
    while True:
        left = until - clock()
        if left <= 0:
            return n
        await sleep(min(wait, left))
        if until - clock() < STOP_LOOK_MARGIN_S:
            continue
        if idle and (changed is None or changed() == mark):
            continue                               # nothing open, nothing waiting, no alert since: no database read
        try:
            mark = changed() if changed is not None else None
            got = await run_look()
            n += 1
            held, entering = got if isinstance(got, tuple) else (got, 0)
            idle = not held and not entering
            wait = (fade.stop_look_every(held) if held else
                    fade.entry_look_every(entering) if entering else fade.STOP_LOOK_S)
        except Exception:  # noqa: BLE001 - a look must never stop the loop; the next pass checks exits and entries
            log.exception("look between passes failed")
            idle, wait = False, fade.STOP_LOOK_S


class AIState:
    """Per-trade review loop state: the OpenAI client and when the model was last confirmed."""

    def __init__(self) -> None:
        self.client, self.ok_at = None, None


def ai_tick(dc: httpx.Client, db: OpsStore, state: AIState, now: datetime | None = None) -> list[str]:
    """Review newly closed trades with the per-trade model (owner 2026-11-09). Dormant without the key."""
    from sgt.ai import openai_api as oa
    from sgt.ai import switch as ai_switch
    from sgt.ai import trade_review

    now = now or datetime.now(timezone.utc)
    # 2026-12-14 (owner: optional model analysis off by default): read at every tick, before anything else. Off = no
    # model check, no review, no bars request for one; a client made while it was on is closed.
    since = ai_switch.since()
    if since is None:
        if state.client is not None:
            state.client.close()
        state.client, state.ok_at = None, None
        if db.flag("ai_review_status") != ai_switch.OFF_WORDS:
            db.set_flag("ai_review_status", ai_switch.OFF_WORDS)
        return []
    if state.client is None:
        state.client = oa.client()
        if state.client is None:
            return []
    if state.ok_at is None or now - state.ok_at >= AI_RECHECK:
        try:
            oa.require(state.client, oa.trade_model())
        except (oa.AIError, httpx.HTTPError) as exc:
            db.set_flag("ai_review_status", f"paused: {str(exc)[:120]}")
            state.ok_at = None
            return []
        state.ok_at = now
        db.set_flag("ai_review_status", f"ok ({oa.trade_model()})")
    return trade_review.run_pending(db, state.client, lambda sym, a, b: ai_bars(dc, sym, a, b), now, since=since)


def data_client(klass: str = vendor_budget.BACKGROUND) -> httpx.Client:
    """A client on the vendor's data host whose requests pass the host's shared request budget
    (``sgt.ops.vendor_budget``, 2026-12-10). ``monitor`` is for the two books and the official-tape stop check
    only: never held. Everything else is ``background`` (held when the allowance is needed for monitoring)."""
    h = {"APCA-API-KEY-ID": get_secret("alpaca_key_id"), "APCA-API-SECRET-KEY": get_secret("alpaca_secret_key")}
    return vendor_budget.client(klass, base_url="https://data.alpaca.markets", headers=h, timeout=5)


class CappedSms:
    """Trade texts, capped per ET day per book. Never silent (2026-11-18, ``sgt.ops.text_guard``): a text over the limit
    or a send that failed twice is recorded and shown in the digest; a failed text never stops the book."""

    def __init__(self, db: OpsStore, event: str = "fade_text", cap: int = MAX_FADE_TEXTS_DAY, label: str = "short") -> None:
        self.db, self.sms, self.event, self.cap, self.label = db, Sms(), event, cap, label

    def __call__(self, text: str) -> None:
        from sgt.ops import text_guard

        try:
            text_guard.send_capped(self.db, self.sms.send, self.event, self.cap, text, self.label)
        except Exception as exc:  # noqa: BLE001 - notification only, logged
            log.error("%s text failed: %s", self.label, type(exc).__name__)


def to_alerts(text: str, posted_at: datetime, message_id: int) -> list[fade.LiveAlert]:
    out = []
    for it in parse_message(text, posted_at, str(CHANNEL), message_id):
        if isinstance(it, ParsedAlert):
            out.append(fade.LiveAlert(it.symbol, it.alert_type, posted_at, str(CHANNEL), message_id))
        elif isinstance(it, ParsedNews):
            out.append(fade.LiveAlert(it.symbol, "news", posted_at, str(CHANNEL), message_id, it.has_news))
    return out


async def run() -> int:
    from telethon import TelegramClient, events
    from telethon.sessions import StringSession

    from sgt.db.session import init_db

    db = OpsStore()
    # 2026-12-10: the one live-feed setting, read once and said at start. A feed that may not be read (not a feed,
    # or the consolidated feed before the switch is authorized) raises here: the listener does not start, and no
    # other feed is read in its place (``sgt.fast.live_feed``; the pre-open check texts the same refusal).
    from sgt.fast import feed_health
    from sgt.ops import sms as sms_mod

    health = feed_health.Health()
    try:
        live_feed.check()                        # every role, validated together: a part-configured listener does not read
        log.warning("live feed for the alert books: %s (%s); by role: %s", live_feed.feed(), live_feed.ident(),
                    live_feed.describe())
    except live_feed.LiveFeedError as exc:
        # 2026-12-10 (owner: "Refusing an unauthorized SIP setting must not silently strand existing positions or
        # stop unrelated monitoring"): the listener STARTS. Entry readiness is failed (no paper trade is opened, no
        # feed is read, none in place of the refused one); the alert record, the position-state reconciliation
        # (open positions marked unmonitored) and the failure text all run (``feed_health.Guard``).
        log.error("live feed REFUSED: %s", exc)
        health.refuse(str(exc), utcnow())
    send = CappedSms(db)
    dc, ac = feed_health.watched(data_client(vendor_budget.MONITOR), health, live_feed.feeds), asset_client()
    quote, context = iex_quote(dc), iex_context(dc, db)

    probe_client = data_client(vendor_budget.MONITOR)   # unwatched: a probe is never one of a book's own requests
    from sgt.intraday.calendar import default_calendar

    _cal = default_calendar()

    def regular_now(at: datetime) -> bool:       # the regular session is open, and has been for the freshness window
        try:
            day = at.astimezone(fade.ET).date()
            if not _cal.is_session(day):
                return False
            b = _cal.bounds(day)
            return b.rth_open + timedelta(seconds=feed_health.FRESH_S) <= at < b.rth_close
        except Exception:  # noqa: BLE001 - an unreadable calendar: freshness is not judged (never a false alarm)
            return False

    def feed_probe() -> tuple[str, str]:
        """One snapshot of the reference stock on the configured feed, judged on its content (decision F4,
        2026-12-10): fresh valid data, a valid quiet market, stale, or missing. No other feed, ever."""
        at = utcnow()
        try:
            r = probe_client.get(f"/v2/stocks/{feed_health.PROBE_SYMBOL}/snapshot",
                                 params={"feed": live_feed.feed(live_feed.CONTEXT)})
            body = r.json() if r.status_code == 200 else None
        except (httpx.HTTPError, ValueError) as exc:
            return feed_health.MISSING, type(exc).__name__
        return feed_health.judge(r.status_code, body, utcnow(), regular_now(at))

    feed_guard = feed_health.Guard(db, health, probe=feed_probe, send=sms_mod.notify, skip_entries=fade.feed_skip,
                                   heartbeat=lambda at: db.set_flag("fade_heartbeat", iso(at)), regular=regular_now)

    def news_check(symbol: str, at: datetime) -> dict | None:      # amendment F6: company news at entry (None = unknown)
        return live_news(dc, symbol, at)

    def beta_check(symbol: str, at: datetime) -> float | None:     # amendment F7: beta at entry (None = unknown)
        return entry_beta(db, symbol, at)
    book = borrow_mod.BorrowBook(alpaca_asset=alpaca_asset(ac))
    init_db()
    client = TelegramClient(StringSession(get_secret(SESSION_SECRET)), int(get_secret("telegram_api_id")),
                            get_secret("telegram_api_hash"), device_model=DEVICE)

    collector = TelegramCollector([str(CHANNEL)], "", source=LiveClientSource(client))

    def record(msg) -> None:                   # research tables (forward record); never blocks the book
        try:
            collector.store(str(CHANNEL), to_source(msg))
        except Exception:  # noqa: BLE001 - logged; the hourly poll re-fetches anything missed
            log.exception("storing message %s failed", msg.id)

    from sgt.fast import alert_recovery, chan_poll
    from sgt.ops import own_thread

    ops_dir = Path(db.path).parent             # liveness files and the record of late checks live beside the database

    # Listener recovery (owner 2026-11-22; sgt.fast.alert_recovery): the channel is read in order from a durable
    # cursor, so an alert posted while this process was down is found, labelled and recorded when it comes back.
    # Until that catch-up has reached the newest message the push path only asks for another pass.
    rec = alert_recovery.State(str(CHANNEL), utcnow())      # up_since is set again once connected (below)
    wake = asyncio.Event()

    def dispatch(msg, how: str):               # the work itself: every alert of the message goes to the books
        # 2026-11-19 (review): a failure here must never pass quietly: each alert is tried on its own, a failure is
        # logged with its trace and written to the audit log, and the other alerts of the message still go through.
        # 2026-11-22: an alert that failed is not on the durable record, so the ordered pass tries it again.
        return alert_recovery.dispatch(db, msg, how, to_alerts)

    take = alert_recovery.pushed(rec, dispatch)     # push: one "seen" check, then dispatch (2026-11-19 fix)

    @client.on(events.NewMessage(chats=CHANNEL))
    async def on_new(ev):
        # 2026-11-23 (operational risk review): nothing here touches a database on the event loop any more. The
        # alert is handled on the alerts thread; the research record (another database) on a pool thread.
        if not await take(ev.message) and not rec.caught_up:
            wake.set()                         # not caught up yet: the ordered pass will reach it, at once
        await asyncio.to_thread(record, ev.message)

    async def fetch(after: int, limit: int):   # the oldest ``limit`` messages after ``after``, oldest first
        return await client.get_messages(CHANNEL, min_id=after, limit=limit, reverse=True)

    async def newest():
        return max((m.id for m in await client.get_messages(CHANNEL, limit=1) if isinstance(getattr(m, "id", None), int)),
                   default=0)

    async def before(t: datetime):             # the newest message posted before ``t``
        return max((m.id for m in await client.get_messages(CHANNEL, offset_date=t, limit=1)
                    if isinstance(getattr(m, "id", None), int)), default=None)

    async def channel_loop():                  # owner 2026-11-18: the channel is asked every 15 s, not only pushed
        from telethon.errors import FloodWaitError

        while True:
            pause = None
            try:
                await alert_recovery.catch_up(db, rec, fetch, dispatch, newest, before)
                await alert_recovery.off_loop(own_thread.beat, ops_dir, "alerts")   # the channel was read: the watchdog's sign
            except FloodWaitError as exc:      # Telegram asks us to slow down: obey
                pause = chan_poll.flood_pause(getattr(exc, "seconds", None))
                log.warning("channel check paused %d s (Telegram flood wait)", pause)
            except Exception:  # noqa: BLE001 - the check must never stop the listener; logged, tried again
                log.exception("channel check failed")
            try:
                every = chan_poll.interval(await alert_recovery.off_loop(db.flag, chan_poll.FLAG))
            except Exception:  # noqa: BLE001 - a busy database must not end this loop
                every = chan_poll.EVERY
            wake.clear()
            try:
                await asyncio.wait_for(wake.wait(), pause or alert_recovery.wait_s(rec, every, chan_poll.active(utcnow())))
            except asyncio.TimeoutError:
                pass
            except Exception:  # noqa: BLE001 - nothing outside a try in this loop: it must never end (review 2026-11-23)
                log.exception("channel wait failed")
                await asyncio.sleep(chan_poll.EVERY)

    @client.on(events.MessageEdited(chats=CHANNEL))
    async def on_edit(ev):                     # research excludes edited alerts; the book keeps the trade, flagged
        def mark() -> None:
            with db.tx() as c:
                c.execute("UPDATE fade_trades SET edited=1 WHERE channel=? AND message_id=?", (str(CHANNEL), ev.message.id))
            record(ev.message)
        await asyncio.to_thread(mark)          # off the event loop (2026-11-23)

    async def catch_up():
        while True:
            try:
                # 2026-11-23: off the event loop (it used to write the research database on it)
                log.info("channel catch-up stored %d messages", await collector.backfill_off_loop(FORWARD_START))
            except Exception:  # noqa: BLE001 - keep listening; retried next hour
                log.exception("channel catch-up failed")
            await asyncio.sleep(POLL_EVERY)

    real_send = CappedSms(db, "pilot_text", MAX_PILOT_TEXTS_DAY, "real-money")
    real = PilotHandle(db, real_send)          # Schwab real-money pilot; None unless SGT_PILOT_SCHWAB=1

    # 2026-11-23 (operational risk review, sgt.ops.own_thread): the two books' passes run on threads of their own,
    # so a stop check can never wait for a worker the research loops hold; and every pass that starts late is
    # written down for the nightly line.
    short_thread, long_thread = own_thread.OwnThread("short-book"), own_thread.OwnThread("long-book")
    short_pace, long_pace = own_thread.Pace(ops_dir, "short book", TICK), own_thread.Pace(ops_dir, "long book", LONG_EVERY)

    entry_pace = fade.EntryPace()

    def stop_look() -> tuple[int, int]:        # one round between two passes: the open shorts FIRST, then entries
        held = stop_look_once(db, send, quote, health)
        try:                                   # entry-look-v1: an entry look that fails never costs a stop look
            entering = entry_look_once(db, send, quote, health, entry_pace, borrow=book.lookup, context=context,
                                       news=news_check, beta=beta_check, up_since=rec.up_since)
        except Exception:  # noqa: BLE001 - logged; the pass enters as it always did
            log.exception("entry look failed")
            entering = 0
        return held, entering

    def short_pass() -> None:                  # the pace is taken at every stop check, not once a pass
        # 2026-12-10 (feed-failure-v1): reconciliation and the failure text run every pass on the database alone;
        # while the feed cannot be read the book's own pass (entries and exit checks) does not run at all.
        if feed_guard.step():
            return
        fade.monitor(db, send, quote, None, book.lookup, context, news_check, beta_check, rec.up_since,
                     short_pace.sweep)

    async def loop():
        n = 0
        while True:
            try:
                await short_thread.run(short_pass)
            except Exception:  # noqa: BLE001 - keep the loop alive, log the stack
                log.exception("monitor failed")
            try:
                pilot = await real.get()
                if pilot is not None:
                    await fade_real.step(pilot, db, quote, real_send, pilot.broker.account_flags)
                    if n % 360 == 0:            # hourly
                        await real.login_check()
            except Exception:  # noqa: BLE001 - real-money step must never stop the paper book; logged
                log.exception("real fade step failed")
            n += 1
            # stop-look-v2: the TICK between two passes is spent looking at the open shorts every STOP_LOOK_S (longer
            # when many are open: fade.stop_look_every). On the book's own thread, one after another with the passes,
            # so a look and a pass never run together. With no short open a look is one database read and no request.
            # entry-look-v1: the same rounds also look at a short waiting inside its registered minute (after the
            # stop looks of that round, at its own bounded pace); an alert arriving in an idle tick starts them.
            await looks_between_passes(lambda: short_thread.run(stop_look), changed=fade.rows_taken)

    await client.start()
    if not await client.is_user_authorized():
        raise SystemExit("fade session not authorized; run `fade_live.py login` on the Mac")
    rec.up_since = utcnow()                    # anything posted before this moment was posted while we were away
    try:                                       # how long the book had been silent before this start (a crash shows)
        own_thread.note_restart(ops_dir, await alert_recovery.off_loop(db.flag, "fade_heartbeat"), rec.up_since)
    except Exception:  # noqa: BLE001 - a note; the listener starts regardless
        log.exception("restart not noted")
    log.info("listening on %s", CHANNEL)
    sc = data_client()                          # scanner: own connection, own loop (never delays the fade's stops)
    scan_quote, scan_state = iex_quote(sc), ScanState()
    scan_state.borrow = book.lookup
    scan_send = CappedSms(db, "scanner_text", MAX_SCAN_TEXTS_DAY, "scanner")   # owner 2026-11-09: text every trade, all books

    async def scan_loop():
        while True:
            try:
                if not health.blocked():         # 2026-12-10: nothing is opened while the feed cannot be read
                    await asyncio.to_thread(scan_tick, sc, db, scan_quote, scan_state, None, scan_send)
            except Exception:  # noqa: BLE001 - the experiment must never stop the listener; logged
                log.exception("scanner failed")
            await asyncio.sleep(SCAN_EVERY)

    lc = feed_health.watched(data_client(vendor_budget.MONITOR), health, live_feed.feeds)   # live paper long book: own connection/loop
    long_send = CappedSms(db, "long_text", MAX_LONG_TEXTS_DAY, "long")
    arm_send = CappedSms(db, "armed_text", MAX_ARMED_TEXTS_DAY, "armed long setup")

    async def long_loop():
        from sgt.fast import feed_shadow, long_book

        long_last = iex_quote(lc, role=live_feed.LONG_STOP)                # 2026-11-25: the feed's last trade, read after a long is booked (a label)
        # 2026-11-25: the feed's raw last print, read at each exit check of an open long for a print at its stop
        # (long_book.between_candles: a paper measurement on a thin feed, not stop protection; bounded looks a check)
        long_print = iex_last(lc)

        long_venue = iex_book(lc)                # 2026-11-25: one exchange's standing quote, read at the same point

        def long_tick(*a):                       # the book's pass, with those readers handed over by name
            # owner 2026-12-09: the live paper long is priced from that quote (long_quote.PRICE_RULE)
            return long_book.tick(*a, last_trade=long_last, venue_quote=long_venue, stop_print=long_print,
                                  price_from_offer=True)

        # 2026-11-27 (owner: the no-cost Stage 0 recorder): with SGT_FEED_SHADOW=1 every frame this reader returns is
        # also offered to a recorder with its own thread and its own database (sgt.fast.feed_shadow). The frame is
        # returned unchanged; off (the default) this is the plain reader, with no wrapper at all.
        long_bars = feed_shadow.tap(feed_shadow.start(), lambda sym, now: live_bars(lc, sym, now, live_feed.LONG_SETUP))

        def long_pass() -> None:
            if health.blocked():                 # 2026-12-10: no long is opened and no exit is checked while the
                return                           # feed cannot be read; the short loop's guard reconciles and tells
            long_tick(db, long_bars, long_send,
                      None, arm_send, None, rec.up_since, long_pace.sweep)   # armed text. No text for the trend-hold exit

        while True:
            try:
                await long_thread.run(long_pass)
                # (owner 2026-11-19: too many messages): it is still recorded and shown in the nightly summary.
            except Exception:  # noqa: BLE001 - the long book must never stop the listener; logged
                log.exception("long book failed")
            await asyncio.sleep(LONG_EVERY)

    cc = data_client()                          # every-alert source reads (owner 2026-11-19): own connection/loop

    async def context_loop():
        from sgt.fast import alert_context

        looks = {"news": lambda sym, at: live_news(cc, sym, at),
                 "filings": lambda sym, at: filings.lookup(sym, at, since_8k=news.window_start(at)),
                 "social": social.lookup, "reddit": reddit.lookup}      # not X: it costs money per lookup
        while True:
            try:
                await asyncio.to_thread(alert_context.stamp, db, looks,
                                        lambda jobs, budget: gather(jobs, budget, _ALERT_POOL))
            except Exception:  # noqa: BLE001 - a read for the record must never stop the listener; logged
                log.exception("alert context failed")
            await asyncio.sleep(ALERT_CONTEXT_EVERY)

    tc = data_client(vendor_budget.MONITOR)     # official-tape stop check (owner 2026-11-17): own connection/loop

    async def tape_loop():
        from sgt.fast import tape_check

        tape = official_bars(tc)
        while True:
            try:
                await asyncio.to_thread(tape_check.check, db, send, tape)
            except Exception:  # noqa: BLE001 - a late correction must never stop the listener; logged
                log.exception("official-tape check failed")
            try:                                 # owner 2026-11-21 (2 C): the same check for the long book
                from sgt.fast import long_tape_check

                await asyncio.to_thread(long_tape_check.check, db, long_send, tape)
            except Exception:  # noqa: BLE001 - a late correction must never stop the listener; logged
                log.exception("official-tape check for longs failed")
            await asyncio.sleep(TAPE_EVERY)

    ai_dc, ai_state = data_client(), AIState()

    async def ai_loop():                         # per-trade AI reviews: own connections, never in the trading path
        while True:
            try:
                await asyncio.to_thread(ai_tick, ai_dc, db, ai_state)
            except Exception:  # noqa: BLE001 - reviews must never stop the listener; logged
                log.exception("ai review loop failed")
            await asyncio.sleep(AI_EVERY)

    tasks = [asyncio.create_task(own_thread.watch_loop(ops_dir)),      # writes down any time the event loop stands still
             asyncio.create_task(loop()), asyncio.create_task(catch_up()), asyncio.create_task(scan_loop()),
             asyncio.create_task(long_loop()), asyncio.create_task(tape_loop()), asyncio.create_task(context_loop()),
             asyncio.create_task(ai_loop()), asyncio.create_task(channel_loop())]
    try:
        await client.run_until_disconnected()
    finally:
        for t in tasks:
            t.cancel()
        await real.close()
        sc.close()
        lc.close()
        ai_dc.close()
        dc.close()
        ac.close()
    return 1                                   # disconnected: exit non-zero so the supervisor restarts us


def official(due: pd.DataFrame, now: datetime | None = None) -> pd.DataFrame:
    """Research scoring for due trades. Rows whose SIP bars are not stored yet are left out (retried).

    Approved / auto-entered trades are scored from their real entry time (amendment F3); ``rule_entry`` /
    ``rule_net`` also score them at the tested timing (alert + 10 s), so the cost of waiting for an approval is
    measured (plan W5, 2026-11-04). Without a delay both equal ``entry`` / ``net``.

    Amendment F5: a trade the owner exited with NO is covered at the last SIP close before the NO exit (same stop
    rule up to then); ``rule_net`` keeps the full tested result, so ``net - rule_net`` is the cost of the NO."""
    now = now or utcnow()
    store = ParquetBarStore(BARS)
    posted = pd.to_datetime(due.posted_at, utc=True)
    a = due.assign(session=pd.to_datetime(due.session).dt.date, has_news=None)
    fetch = AlpacaHistoricalBars(feed="sip").fetch
    for d, g in a.groupby("session"):
        backfill(sorted(g.symbol.unique()), d, d, store=store, fetch=fetch)
    real = posted
    if "entry_after" in due:
        after = pd.to_datetime(due.entry_after, utc=True, errors="coerce") - fade.REACTION
        real = after.where(after.notna(), posted)
    out = _score(a.assign(posted_at=real), store, now)
    if out.empty:
        return out.assign(rule_entry=None, rule_net=None)
    delayed = a.assign(posted_at=posted)[(real != posted).to_numpy()]
    rule = _score(delayed, store, now).set_index("id") if len(delayed) else pd.DataFrame()
    ok = out.qualifies.astype(bool)
    tested = ok & (out.why.fillna("") == "")           # a result at the live entry is not the tested timing's result
    out["rule_entry"] = out.entry.where(tested)
    out["rule_net"] = out.net.where(tested)
    for i, r in out.iterrows():
        if r.id in rule.index:
            q = rule.loc[r.id]
            hit = bool(q["qualifies"]) and not q["why"]
            out.at[i, "rule_entry"], out.at[i, "rule_net"] = (q["entry"], q["net"]) if hit else (None, None)
    if "reason" in due:
        info = due.set_index("id")
        for i, r in out[ok].iterrows():
            d = info.loc[r.id]
            no_at = fade.owner_no_at(d.to_dict())      # 2026-12-07: also after a late-stop correction relabelled it
            if no_at is not None:
                c = early_cover(store, d.symbol, str(d.session), pd.Timestamp(r.entry_ts), float(r.entry),
                                pd.Timestamp(no_at))
                if c is not None:
                    g = (r.entry - c) / r.entry
                    out.at[i, "cover"], out.at[i, "gross"], out.at[i, "net"] = c, g, g - r.cost_rt - LOCATE
    return with_v1(out, due, store)


def with_v1(out: pd.DataFrame, due: pd.DataFrame, store: ParquetBarStore) -> pd.DataFrame:
    """Beside each registered result, the same replay under price-decimal-v1 (owner 2026-11-25, option A): columns
    ``cover_v1`` / ``net_v1`` / ``calc_v1``, read by nothing but the nightly arithmetic line. Computed AFTER every
    registered number is final and from copies, so no registered value can move; a result that was not made the
    tested way (scored at the live entry, the owner's NO) gets a note instead of a figure. Never raises."""
    from alert_fade_test import HOLD_MIN, window
    from sgt.fast import calc_v1

    out = out.copy()
    for k in calc_v1.SHORT_COLS:
        out[k] = None
    try:
        info = due.set_index("id")
        for i, r in out.iterrows():
            if not bool(r.qualifies) or pd.isna(r.net):
                continue
            d = info.loc[r.id]
            if isinstance(r.why, str) and r.why:
                v = calc_v1.not_computed("the result was scored at the live entry, not the tested way")
            elif "reason" in info.columns and fade.owner_no(d.to_dict()):
                v = calc_v1.not_computed("the owner's NO exit")
            else:
                try:
                    w = window(store, d.symbol, str(d.session)[:10], pd.Timestamp(r.entry_ts), HOLD_MIN)
                    v = calc_v1.short(w, r.entry, r.cost_rt, LOCATE)
                except Exception as exc:  # noqa: BLE001 - one trade's bars failing is said on that trade, not hidden
                    log.exception("price-decimal-v1 figure for fade %s failed", r.id)
                    v = calc_v1.not_computed(f"error: {type(exc).__name__}")
            for k, x in v.items():
                out.at[i, k] = x
    except Exception:  # noqa: BLE001 - the parallel figure never blocks the settle
        log.exception("price-decimal-v1 figures not attached")
    return out


def early_cover(store: ParquetBarStore, symbol: str, session: str, entry_ts: pd.Timestamp, entry: float,
                exit_at: pd.Timestamp) -> float | None:
    """Cover for an early (NO) exit: RTH bars from the entry bar through the last bar that ended by ``exit_at``
    (at least the entry bar), stop rule applied, else that last bar's close."""
    d = date.fromisoformat(session)
    f = store.read_frame(symbol, d, d)
    if f.empty:
        return None
    f = f.assign(ts=pd.to_datetime(f.ts, utc=True))
    end = max(exit_at.tz_convert("UTC").floor("min"), entry_ts + pd.Timedelta(minutes=1))
    return cover(f[(f.segment == "rth") & (f.ts >= entry_ts) & (f.ts < end)], entry, fade.STOP)


LIVE_ENTRY = "official at the live entry (not a tested event: {why})"
NO_TAPE = "no trade on the full tape after the live entry"


def at_live_entry(store: ParquetBarStore, symbol: str, session: str, entered_at: pd.Timestamp) -> dict | None:
    """Owner 2026-11-18 ("you can't cut trades that already happened in real life"): the official result of a short
    that was taken and texted but is not a tested event (no official bar within 5 minutes of the alert, an official
    price outside $1-50). It is the order a real account would have sent at the live entry: short at the open of the
    first official regular-hours minute after it, the rule's stop, 60 minutes, the same costs. None = the full tape
    has no bar after the live entry: the trade could not have happened."""
    from sgt.brokers.costs import GAPPER_COST_MODEL, GAPPER_OPEN_HOUR_MULT, GAPPER_REST_MULT
    from sgt.decision.features import CostModelAdapter
    from sgt.fast import would_have

    d = date.fromisoformat(session)
    f = store.read_frame(symbol, d, d)
    if f.empty:
        return None
    f = f.assign(ts=pd.to_datetime(f.ts, utc=True))
    cost = CostModelAdapter(GAPPER_COST_MODEL, tag="gapper", open_hour_mult=GAPPER_OPEN_HOUR_MULT, rest_mult=GAPPER_REST_MULT)
    return would_have.short_from(f[f.segment == "rth"].sort_values("ts"), entered_at, symbol,
                                 lambda sym, ts, px: cost.round_trip(sym, ts, px)[0])


def _not_tested(r, why: str, entered: dict, store: ParquetBarStore) -> dict:
    """The row of a taken short that is not a tested event: its result at the live entry, or void when the full tape
    has nothing after it (or the row carries no live entry time)."""
    at = pd.to_datetime(entered.get(r.id), utc=True, errors="coerce")
    o = at_live_entry(store, r.symbol, str(r.session), at) if pd.notna(at) else None
    if o is None:
        return {"id": r.id, "qualifies": False, "why": why if pd.isna(at) else f"{NO_TAPE} ({why})", "entry_ts": None,
                "entry": None, "cost_rt": None, "gross": None, "net": None, "cover": None}
    return {"id": r.id, "qualifies": True, "why": LIVE_ENTRY.format(why=why), **o}


def _score(a: pd.DataFrame, store: ParquetBarStore, now: datetime) -> pd.DataFrame:
    t = attach_trades(a[["id", "symbol", "alert_type", "posted_at", "session", "has_news"]], store)
    entered = dict(zip(a.id, a.est_entry_at)) if "est_entry_at" in a else {}
    ev = primary_events(t)
    sc = score(ev.assign(session=ev.session.astype(str)), store) if len(ev) else pd.DataFrame()
    rows = []
    for i, r in t.iterrows():
        late = now - r.posted_at > VOID_AFTER
        if i in ev.index:
            s = sc.iloc[list(ev.index).index(i)]
            ok = pd.notna(s.net)
            if not ok and not late:
                continue                       # window bars missing: retry
            rows.append({"id": r.id, "qualifies": True, "why": "", "entry_ts": r.entry_ts, "entry": s.entry,
                         "cost_rt": s.cost_rt, "gross": s.gross, "net": s.net, "cover": s.entry * (1 - s.gross)}
                        if ok else _not_tested(r, "no bars in window", entered, store))
        elif r.status == "no_bars" and not late:
            continue
        else:
            why = r.status if r.status != "ok" else "outside research filters (window / $1-50)"
            rows.append(_not_tested(r, why, entered, store))
    return pd.DataFrame(rows, columns=["id", "qualifies", "why", "entry_ts", "entry", "cost_rt", "gross", "net",
                                       "cover"])


def scan_official(r, bars: pd.DataFrame, cost) -> dict | None:
    """Official SIP result of one scanner trade (prereg_scanner_book_2026-11-09): short the open of the first bar
    starting at bar t+1 (within 5 minutes), the champion's 20% stop / 60-minute cover; None = no entry bar."""
    if bars.empty:
        return None
    start = pd.Timestamp(r["bar_ts"]) + pd.Timedelta(minutes=1)
    later = bars[(bars.ts >= start) & (bars.ts - start <= pd.Timedelta(minutes=5))]
    if later.empty:
        return None
    t0, entry = later.ts.iloc[0], float(later.open.iloc[0])
    w = bars[(bars.ts >= t0) & (bars.ts < t0 + pd.Timedelta(minutes=60))]
    c = cover(w, entry)
    if c is None or entry <= 0:
        return None
    rt = cost.round_trip(r["symbol"], t0.to_pydatetime(), entry)[0]
    gross = (entry - c) / entry
    return {"entry_ts": t0.isoformat(), "entry": entry, "cover": c, "cost_rt": rt, "gross": gross,
            "net": gross - rt - LOCATE}


def settle_scanner(db: OpsStore, now: datetime | None = None) -> list[str]:
    from sgt.brokers.costs import GAPPER_COST_MODEL, GAPPER_OPEN_HOUR_MULT, GAPPER_REST_MULT
    from sgt.decision.features import CostModelAdapter

    now = now or utcnow()
    d = scanner.due(db, now)
    if d.empty:
        return []
    store, fetch = ParquetBarStore(BARS), AlpacaHistoricalBars(feed="sip").fetch
    cost = CostModelAdapter(GAPPER_COST_MODEL, tag="gapper", open_hour_mult=GAPPER_OPEN_HOUR_MULT,
                            rest_mult=GAPPER_REST_MULT)
    lines = []
    for session, g in d.groupby("session"):
        day = date.fromisoformat(session)
        backfill(sorted(g.symbol.unique()), day, day, store=store, fetch=fetch)
        for _, r in g.iterrows():
            f = store.read_frame(r["symbol"], day, day)
            f = f[f.segment == "rth"].assign(ts=lambda x: pd.to_datetime(x.ts, utc=True)).sort_values("ts") if len(f) else f
            res = scan_official(r, f, cost)
            if scanner.book(db, int(r["id"]), r["status"], res, now):
                lines.append(f"{r['symbol']} " + ("void" if res is None else f"{res['net']:+.2%}")
                             + ((" (skipped: beta >= 3)" if r["reason"] == scanner.BETA_REASON else " (paused)")
                                if r["status"] == "filtered" else ""))
    return lines


def sip_session_tools():
    """SIP 1-minute RTH bars per (symbol, session), cached on disk, and the gapper round-trip cost: what the long shadow
    and the long book's official result (2026-11-11) both use, so the two never price a bar differently."""
    from sgt.brokers.costs import GAPPER_COST_MODEL, GAPPER_OPEN_HOUR_MULT, GAPPER_REST_MULT
    from sgt.decision.features import CostModelAdapter

    store, fetch = ParquetBarStore(BARS), AlpacaHistoricalBars(feed="sip").fetch
    cost = CostModelAdapter(GAPPER_COST_MODEL, tag="gapper", open_hour_mult=GAPPER_OPEN_HOUR_MULT,
                            rest_mult=GAPPER_REST_MULT)
    seen: set[tuple[str, str]] = set()

    def bars(symbol: str, session: str) -> pd.DataFrame:
        day = date.fromisoformat(session)
        if (symbol, session) not in seen:            # halt events were voided without a bar fetch
            backfill([symbol], day, day, store=store, fetch=fetch)
            seen.add((symbol, session))
        f = store.read_frame(symbol, day, day)
        return (f[f.segment == "rth"].assign(ts=lambda x: pd.to_datetime(x.ts, utc=True)).sort_values("ts")
                .reset_index(drop=True)) if len(f) else f

    return bars, (lambda sym, ts, px: cost.round_trip(sym, ts, px)[0])


def sip_day_frames():
    """(symbol, session) -> that day's OFFICIAL 1-minute bars, every segment (pre-market included), cached on disk:
    what the scenario label needs (the day's low and high before the alert). Empty when the bars are not there."""
    store, fetch = ParquetBarStore(BARS), AlpacaHistoricalBars(feed="sip").fetch
    seen: set[tuple[str, str]] = set()

    def bars(symbol: str, session: str) -> pd.DataFrame:
        day = date.fromisoformat(session)
        if (symbol, session) not in seen:
            backfill([symbol], day, day, store=store, fetch=fetch)
            seen.add((symbol, session))
        return store.read_frame(symbol, day, day)
    return bars


def settle_long_shadow(db: OpsStore, tools=None) -> list[str]:
    """Owner 2026-11-10 "paper-run the longs": the tested long setups on today's settled alerts, paper only."""
    from sgt.fast import long_shadow

    bars, cost = tools or sip_session_tools()
    return long_shadow.run(db, bars, cost)


def cmd_settle() -> int:
    db = OpsStore()
    lines = fade.settle(db, official)
    print(f"fade settle {datetime.now(ET):%Y-%m-%d %H:%M}: " + (", ".join(lines) or "nothing due"))
    try:                                         # scanner experiment (prereg_scanner_book_2026-11-09)
        sl = settle_scanner(db)
        print("scanner settle: " + (", ".join(sl) or "nothing due"))
    except Exception:  # noqa: BLE001 - the experiment must never block the fade's settlement; logged
        log.exception("scanner settle failed")
    try:                                         # long shadow book (prereg_long_setups_2026-11-10), paper only
        ls = settle_long_shadow(db)
        print("long shadow: " + (", ".join(ls) or "nothing new"))
    except Exception:  # noqa: BLE001 - the shadow must never block the fade's settlement; logged
        log.exception("long shadow failed")
    try:                                         # live paper long book: official = its own order on SIP bars
        from sgt.fast import long_book

        lb = long_book.settle(db, *sip_session_tools())
        print("long book settle: " + (", ".join(lb) or "nothing due"))
    except Exception:  # noqa: BLE001 - review F-3: its own label; never blocks the fade's settlement
        log.exception("long book settle failed")
    try:                                         # owner 2026-11-18: a texted long is never cut; its official result
        from sgt.fast import text_order         # is the order a real account would have sent at the text

        with data_client() as pc:
            to = text_order.run(db, official_prints(pc), *sip_session_tools())
        print("long orders at the text: " + (", ".join(to) or "nothing due"))
    except Exception:  # noqa: BLE001 - its own label; never blocks the rest of the settlement
        log.exception("long orders at the text failed")
    try:                                         # owner 2026-11-18: where in its move each alert arrived (a label)
        from sgt.fast import scenario

        tg = scenario.tag(db, sip_day_frames())
        print(f"scenario labels: {len(tg)} new" + (": " + ", ".join(tg[:12]) if tg else ""))
    except Exception:  # noqa: BLE001 - a label; never blocks the settlement
        log.exception("scenario labels failed")
    try:                                         # owner 2026-11-18 (option A): what each alert NOT shorted would have
        from sgt.fast import would_have         # made, for the site's alert list; never in a total

        wh = would_have.run(db, sip_day_frames(), sip_session_tools()[1])
        print(f"alerts not shorted, scored: {len(wh)}" + (": " + ", ".join(wh[:12]) if wh else ""))
    except Exception:  # noqa: BLE001 - a measurement; never blocks the settlement
        log.exception("would-have scoring failed")
    try:                                         # owner 2026-11-18: the official price when each long text went out
        from sgt.fast import text_px

        with data_client() as pc:
            tp = text_px.run(db, official_prints(pc), sip_session_tools()[0])
        print("long text prices: " + (", ".join(tp) or "nothing due"))
    except Exception:  # noqa: BLE001 - a measurement; never blocks the settlement
        log.exception("long text prices failed")
    try:                                         # audit 2026-11-21: the official record against what the bot could
        from sgt.fast import exec_check         # have done (shorts from its own decision; long stops at the low)

        ec = exec_check.run(db, *sip_session_tools())
        print("execution check: " + (", ".join(ec) or "nothing new"))
    except Exception:  # noqa: BLE001 - a measurement; never blocks the settlement
        log.exception("execution check failed")
    try:                                         # 2026-12-10: the consolidated quote at each offer-priced booking
        from sgt.fast import offer_official     # (a measurement; LAST and inside a time budget, so a slow vendor delays nothing)
        from sgt.intraday.quotes import AlpacaQuotes

        oq = AlpacaQuotes(feed="sip", max_pages=3)
        try:
            oo = offer_official.run(db, oq.fetch_quotes)
        finally:
            oq.close()
        print("full-market quote at long bookings: " + (", ".join(oo) or "nothing due"))
    except Exception:  # noqa: BLE001 - a measurement; never blocks the rest of the settlement
        log.exception("full-market quote at long bookings failed")
    return 0


def cmd_borrow() -> int:
    out = borrow_mod.snapshot(datetime.now(timezone.utc))
    print(f"borrow snapshot {out}")
    return 0


def cmd_realism() -> int:
    """Plan W5: live estimate vs official result, alert->entry time, and the cost of waiting for approvals."""
    from sgt.fast import realism

    df = realism.frame(OpsStore())
    if df.empty:
        print("no settled fade trades yet")
        return 0
    cols = ["symbol", "session", "mode", "latency_s", "est_gross", "gross", "gap", "net", "rule_net", "wait_cost",
            "ib_avail"]
    print(df[cols].to_string(index=False, float_format=lambda x: f"{x:+.4f}"))
    print(realism.summary(df))
    return 0


def cmd_login() -> int:
    """Interactive, on the Mac: authorize a NEW session for the owner's account (phone, login code, 2FA password
    if set) and store it in the keychain only. Never reuses data/telegram.session: one auth key on two hosts at once
    risks Telegram revoking both."""
    import keyring
    from telethon.sessions import StringSession
    from telethon.sync import TelegramClient

    with TelegramClient(StringSession(), int(get_secret("telegram_api_id")), get_secret("telegram_api_hash"),
                        device_model=DEVICE) as c:
        me = c.get_me()
        c.get_entity(CHANNEL)                  # fails unless this account has joined the alert channel
        keyring.set_password("sgt", SESSION_SECRET, c.session.save())
    print(f"stored session for Telegram user id {me.id} in keychain sgt/{SESSION_SECRET}")
    return 0


def cmd_push_secret() -> int:
    """Keychain -> Fly secrets via stdin, so values never appear in argv, logs or the terminal. One import =
    one release; the session secret's presence is what makes the boot script start the listener."""
    names = ["telegram_api_id", "telegram_api_hash", SESSION_SECRET]
    body = "".join(f"SGT_SECRET_{n.upper()}={get_secret(n)}\n" for n in names)
    subprocess.run(["fly", "secrets", "import", "-a", "sgt-runner"], input=body, text=True, check=True, timeout=300)
    print("Fly secrets set (values not shown): " + ", ".join(f"SGT_SECRET_{n.upper()}" for n in names))
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("cmd", choices=["login", "push-secret", "run", "settle", "borrow", "realism"])
    args = ap.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s",
                        stream=sys.stdout)
    if args.cmd == "run":
        return asyncio.run(run())
    return {"login": cmd_login, "push-secret": cmd_push_secret, "settle": cmd_settle, "borrow": cmd_borrow,
            "realism": cmd_realism}[args.cmd]()


if __name__ == "__main__":
    raise SystemExit(main())
