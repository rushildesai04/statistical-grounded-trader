"""SMS control plane for the Fly runner (2026-11-02): see and approve every trade by text.

Usage (cron on Fly; see deploy/fly/crontab):
    python scripts/sms_control.py poll       # every minute: expire, read owner texts, answer, run approved orders
    python scripts/sms_control.py digest     # after the close: settle the approved book, text the daily digest
    python scripts/sms_control.py megacap    # propose the latest megacap decision to the approved book
    python scripts/sms_control.py modelbooks # the three model-book steps, retried inside the live slot, escalated
    python scripts/sms_control.py lifecycle  # after the close: text any model book that holds unbacked calls
    python scripts/sms_control.py tom        # turn-of-month entry/exit sessions -> approved book (SPY)
    python scripts/sms_control.py etf        # new monthly ETF sleeve snapshots -> approved book

The pre-registered research records are never changed here; the approved book is a separate
ledger (src/sgt/ops/book.py). Broker orders run only after OK <code> (src/sgt/ops/approvals.py).
Alpaca PAPER only.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import logging
import math
import os
import subprocess
import sys
import time
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import httpx
import pandas as pd

from sgt.fast import fade
from sgt.intraday.calendar import default_calendar
from sgt.ops import approvals, book, digest, model_books, summary, text_guard
from sgt.ops.sms import Sms
from sgt.ops.store import OpsStore, iso
from sgt.pilot import book_real
from sgt.pilot import runtime as pilot_runtime

ET = ZoneInfo("America/New_York")
SCRIPTS = Path(__file__).resolve().parent
LOOKBACK = timedelta(days=2)
FILL_DEADLINE = (15, 50)          # approvals must land before this ET time on the fill session
MEGACAP_SIZING = dict(risk_per_trade=0.01, stop_atr_mult=1.0, max_position_pct=0.25, gross_cap=1.0, beta_cap=1.0)
TOM_FIRST_ENTRY = date(2026, 11, 27)
MODEL_VOID_AFTER = (15, 55)   # = sgt.megacap.live.VOID_AFTER (prereg_megacap_forward: written after 15:55 ET is void)
log = logging.getLogger("sms_control")


# ------------------------------------------------------------------ data helpers
def next_session(d: date) -> date:
    cal, x = default_calendar(), d + timedelta(days=1)
    while not cal.is_session(x):
        x += timedelta(days=1)
    return x


def deadline(session: date) -> datetime:
    return datetime(session.year, session.month, session.day, *FILL_DEADLINE, tzinfo=ET)


def fill_session_for(now_et: datetime) -> date:
    """Today if it is a session and the deadline has not passed, else the next session."""
    today = now_et.date()
    if default_calendar().is_session(today) and now_et < deadline(today) - timedelta(minutes=30):
        return today
    return next_session(today)


def daily_closes(symbols: list[str], start: date, end: date) -> pd.DataFrame:
    from sgt.megacap.live import alpaca_bars, to_daily

    end_ts = min(datetime.combine(end + timedelta(days=1), datetime.min.time(), ET), datetime.now(ET) - timedelta(minutes=16))
    frames = alpaca_bars(symbols, "1Day", start.isoformat(), end_ts.isoformat(), feed="sip", adjustment="all")
    return pd.DataFrame({s: to_daily(f).close for s, f in frames.items()}).sort_index()


LISTING_CODE = {"NYSE": "N", "NASDAQ": "Q", "ARCA": "P", "NYSEARCA": "P", "AMEX": "A", "BATS": "Z"}   # asset -> tape
AUCTION_PAGES = 5


def opening_prints(symbols: list[str], session: date, get=None, asset=None) -> dict[str, dict]:
    """The opening-auction print of each symbol's LISTING exchange on ``session``, from the vendor's auction records
    of the consolidated tape: the print that exchange marks as its official open (condition Q), else its opening
    trade (condition O). {symbol: {"price", "at", "size", "exchange", "condition"}}. Absent means the records were
    READ and hold no such print (or the symbol / its listing venue is unknown, or its record is malformed): the
    caller then does not fill at the open. A request that fails RAISES: that is "could not look", never "no print"
    (``book.settle`` stops and tries again the next night). Other venues' small
    "official open" prints are ignored: on 2026-12-02 LLY printed 1,392.00 (3 shares, another venue) at 09:30:00 and
    its listing-exchange auction 1,399.00 (33,183 shares) at 09:32:36. A daily bar's "open" is not used at all."""
    from sgt.config import get_settings
    from sgt.intraday.sources import _alpaca_headers

    get = get or (lambda url, params: httpx.get(url, params=params, headers=_alpaca_headers(), timeout=20.0))
    asset = asset or (lambda s: paper_get(f"/v2/assets/{s}"))
    url = get_settings().alpaca_data_url.rstrip("/") + "/v2/stocks/auctions"
    params = {"symbols": ",".join(symbols), "start": f"{session}T00:00:00Z",
              "end": f"{session + timedelta(days=1)}T00:00:00Z", "feed": "sip", "limit": 10000}
    days: dict[str, list] = {}
    for _ in range(AUCTION_PAGES):
        r = get(url, params)
        r.raise_for_status()
        j = r.json()
        for s, rows in (j.get("auctions") or {}).items():
            days.setdefault(s, []).extend(rows if isinstance(rows, list) else [])
        if not j.get("next_page_token"):
            break
        params = {**params, "page_token": j["next_page_token"]}
    else:                                   # more pages than one session of auctions can need: not read to the end
        raise RuntimeError(f"auction records of {session} did not end within {AUCTION_PAGES} pages")
    out: dict[str, dict] = {}
    for s in symbols:
        try:
            a = asset(s)
        except httpx.HTTPStatusError as exc:
            if exc.response.status_code != 404:
                raise
            continue                                             # not a symbol the broker knows: no listing, no print
        if a.status_code == 404:
            continue
        a.raise_for_status()
        try:
            code = LISTING_CODE.get(str(a.json().get("exchange")))
            if code is None:
                continue
            prints = [p for day in days.get(s, []) if day.get("d") == session.isoformat() for p in day.get("o") or []
                      if p.get("x") == code and str(p.get("c")).strip() in ("Q", "O")]
            prints.sort(key=lambda p: (str(p.get("c")).strip() != "Q", str(p.get("t"))))     # official open first
            if prints and math.isfinite(float(prints[0]["p"])) and float(prints[0]["p"]) > 0:
                p = prints[0]
                out[s] = {"price": float(p["p"]), "at": str(p["t"]), "size": int(p.get("s") or 0), "exchange": code,
                          "condition": str(p["c"]).strip()}
        except (KeyError, TypeError, ValueError):
            log.exception("the auction record of %s on %s is malformed: no print", s, session)
    return out


def official_opens(db: OpsStore, prints=opening_prints, bars=None):
    """``book.settle``'s source of opening prices: the listing exchange's auction print, put on the adjustment basis
    of ``daily_closes`` (times that session's adjusted close over its raw close: 1.0 unless a later corporate action
    restated the series, which matters only for a settlement that runs days late). The raw print, its time, size and
    exchange and the factor go to the audit log: the book's fill price never stands without where it came from."""
    def default_bars(symbols, session, adjustment):
        from sgt.megacap.live import alpaca_bars, to_daily

        end = min(datetime.combine(session + timedelta(days=1), datetime.min.time(), ET), datetime.now(ET) - timedelta(minutes=16))
        frames = alpaca_bars(symbols, "1Day", session.isoformat(), end.isoformat(), feed="sip", adjustment=adjustment)
        return {s: float(to_daily(f).close.get(session, math.nan)) for s, f in frames.items()}
    bars = bars or default_bars

    def fn(symbols: list[str], session: date) -> dict[str, float]:
        got = prints(symbols, session)
        adj, raw = (bars(sorted(got), session, "all"), bars(sorted(got), session, "raw")) if got else ({}, {})
        out, kept = {}, {}
        for s, p in got.items():
            a, r = adj.get(s, math.nan), raw.get(s, math.nan)
            if not (math.isfinite(a) and math.isfinite(r) and a > 0 and r > 0):      # a print with no close to scale
                raise RuntimeError(f"{s}: no close on {session} to put its opening print on the closes' basis")
            out[s] = p["price"] * a / r
            kept[s] = {**p, "factor": a / r}
        db.audit("official_open", session=session, asked=sorted(symbols), prints=kept)
        return out
    return fn


def daily_bars(symbols: list[str], days: int = 400) -> dict[str, pd.DataFrame]:
    from sgt.megacap.live import alpaca_bars, to_daily

    end = datetime.now(ET) - timedelta(minutes=16)
    frames = alpaca_bars(symbols, "1Day", (end - timedelta(days=days)).date().isoformat(), end.isoformat(),
                         feed="sip", adjustment="all")
    return {s: to_daily(f) for s, f in frames.items()}


def paper_get(path: str) -> httpx.Response:
    from sgt.config import get_settings
    from sgt.intraday.sources import _alpaca_headers

    s = get_settings()
    r = httpx.get(s.alpaca_paper_url.rstrip("/") + path, headers=_alpaca_headers(), timeout=s.http_timeout_s)
    r.raise_for_status()
    return r


def broker_line() -> str:
    try:
        a = paper_get("/v2/account").json()
        eq, last = float(a["equity"]), float(a["last_equity"])
        pos = paper_get("/v2/positions").json()
        held = ", ".join(f"{p['symbol']} {p['qty']}" for p in pos[:6]) or "no positions"
        return f"Alpaca paper: ${eq:,.0f} ({eq / last - 1:+.2%} today) {held}"
    except Exception:  # noqa: BLE001 - digest still goes out; the gap is shown, detail in the log
        log.exception("broker line failed")
        return "Alpaca paper: could not reach Alpaca tonight (shown again tomorrow)"


# ------------------------------------------------------------------ broker executors
def run_rebalance(row) -> tuple[bool, str]:
    cmd = [sys.executable, str(SCRIPTS / "rebalance_passive.py"), "--execute", "--approval-id", str(row["id"]),
           "--max-order-notional", os.environ.get("SGT_MAX_ORDER_NOTIONAL", "75000")]
    with open("reports/rebalance/run.log", "a") as fh:
        fh.write(f"=== {datetime.now(ET):%Y-%m-%d %H:%M:%S %Z} approved #{row['id']}: {' '.join(cmd[1:])}\n")
        fh.flush()
        r = subprocess.run(cmd, stdout=fh, stderr=subprocess.STDOUT, timeout=900)
        if r.returncode:
            fh.write(f"!!! exit {r.returncode}\n")
    return r.returncode == 0, f"rebalance exit {r.returncode}"


EXECUTORS = {"passive_60_40": run_rebalance}


def flatten(db: OpsStore, send) -> tuple[bool, str]:
    """Pause FIRST, then close every Alpaca PAPER position and zero every approved-book strategy at the
    next close. The broker result is verified by re-reading positions; any doubt is reported as failure."""
    from sgt.config import get_settings
    from sgt.intraday.sources import _alpaca_headers

    approvals.pause(db, reason="flatten_pause")
    s = get_settings()
    url = s.alpaca_paper_url.rstrip("/") + "/v2/positions"
    ok = True
    try:
        r = httpx.delete(url, params={"cancel_orders": "true"}, headers=_alpaca_headers(), timeout=s.http_timeout_s)
        bad = [x.get("symbol") for x in (r.json() if r.status_code == 207 else []) if isinstance(x, dict)
               and int(x.get("status", 200)) >= 400]
        left = httpx.get(url, headers=_alpaca_headers(), timeout=s.http_timeout_s).json()
        open_syms = [x.get("symbol") for x in left if isinstance(x, dict)] if isinstance(left, list) else ["?"]
        ok = r.status_code in (200, 207) and not bad
        broker = (f"broker close-all HTTP {r.status_code}" + (f", failed {bad}" if bad else "")
                  + (f"; still open (closing orders may be queued until the open): {open_syms}" if open_syms else ""))
    except Exception:  # noqa: BLE001 - reported to the owner in plain words; trading already paused
        log.exception("broker close-all failed")
        ok, broker = False, "Alpaca did not confirm closing everything; positions may still be open (check the Alpaca app)"
    fill = fill_session_for(datetime.now(ET))
    with db.tx() as c:
        strategies = [x[0] for x in c.execute("SELECT DISTINCT strategy FROM book_orders")]
    for strat in strategies:
        cur = book.projected(db, strat)
        if cur:
            book.propose(db, send, strategy=strat, targets={k: 0.0 for k in cur}, fill_session=fill,
                         deadline=deadline(fill), label=f"{strat} FLATTEN")
    real = ""
    if pilot_runtime.enabled() or db.flag("pilot_fade_live") == "1":
        try:
            lines = asyncio.run(pilot_runtime.flatten(db, send))
        except Exception:  # noqa: BLE001 - reported in plain words; entries are already off (kill flag)
            log.exception("schwab pilot flatten failed")
            lines = ["Schwab: pilot close did NOT finish; check the Schwab app"]
        ok = ok and not any("NOT" in x or "FAILED" in x for x in lines)
        real = "\n" + "\n".join(lines)
    db.audit("flatten", broker=broker, ok=ok)
    return ok, (f"FLATTEN {'done' if ok else 'INCOMPLETE'}: {broker}; book zeroed at {fill:%m-%d} close; "
                "trading PAUSED (RESUME to restart)." + real)


# ------------------------------------------------------------------ commands
def status_text(db: OpsStore) -> str:
    pend = approvals.pending(db)
    lines = ["[SGT] status" + ("  ** PAUSED **" if db.paused() else "")]
    if fade.is_off(db):                           # 2026-12-16: the scoped switch is said where the owner looks first
        lines.append(f"new alert shorts: PAUSED ({approvals.SHORTS_RESUME} to allow them again)")
    lines += digest.book_lines(db, datetime.now(ET).date()) or ["book: flat"]
    lines.append(broker_line())
    lines.append(size_line(db))
    lines.append(f"pending: {len(pend)}" + "".join(f"\n {p['strategy']}: OK {p['code']}" for p in pend))
    return "\n".join(lines)


def size_line(db: OpsStore) -> str:
    v = fade.nav(db)
    usd = fade.trade_usd(db)
    w = fade.trade_weight(db, v)
    how = "default" if usd is None else (f"set ${usd:,.0f}, capped at {fade.MAX_WEIGHT:.0%}" if w * v < usd - 0.5
                                        else "set")
    k = fade.drift_scale(db)                      # 2026-11-12: a live-monitor alarm halves new fades
    guard = f"; drift guard: new fades at {k:.0%} of it" if k < 1 else ""
    return f"fade size: ${w * v:,.0f}/trade ({w:.1%} of the ${v:,.0f} paper book, {how}{guard})"


def size_command(db: OpsStore, sms: Sms, usd: int | None, sid: str) -> str:
    """SIZE: show. SIZE <dollars>: lowering applies at once (less risk, like PAUSE); raising texts a code first."""
    if usd is None:
        return size_line(db) + ". SIZE 10000 sets it."
    v = fade.nav(db)
    top = int(fade.MAX_WEIGHT * v)
    if usd < fade.MIN_TRADE_USD or usd > top:
        return f"SIZE not changed: allowed ${fade.MIN_TRADE_USD:,.0f} to ${top:,} ({fade.MAX_WEIGHT:.0%} of the book)."
    if usd <= fade.notional(db) + 0.5:
        return apply_size(db, usd, sid)
    if approvals.challenge(db, sms.send, "size", usd=usd) is None:
        return "A SIZE code was already sent and is still valid (10 min); reply with it."
    return ""                                      # the challenge text is the reply


def pause_shorts(db: OpsStore, sid: str) -> str:
    """PAUSE SHORTS (owner 2026-12-16): no NEW alert-short entries, from now until RESUME SHORTS. It sets the short
    book's own off switch (``fade.OFF_FLAG``, in use since 2026-11-12 and until now set only by hand), so every report
    already understands it: an alert the book would have shorted is recorded as "book off", is still scored by the
    forward record, and is still traded by the long book. Nothing else is touched: open shorts keep their stops
    and timers (the exit path never reads the switch), the global pause flag, the ARM state and every other book are
    as they were. No code is asked: it only reduces exposure, like PAUSE and DISARM."""
    was = fade.is_off(db)
    db.set_flag(fade.OFF_FLAG, "1")
    db.audit("shorts_pause", sid=sid, already=was)
    return ("SHORTS PAUSED: no new alert shorts" + (" (they were already paused)" if was else "") + ". Open shorts "
            "keep their stops and timers; every other book keeps trading. " + approvals.SHORTS_RESUME
            + " allows them again (sends a code).")


def resume_shorts(db: OpsStore, approval_id: int, sid: str) -> str:
    """RESUME SHORTS with its code: new alert-short entries are allowed again. The global pause is not touched."""
    db.set_flag(fade.OFF_FLAG, "0")
    db.audit("shorts_resume", sid=sid)
    approvals.finish(db, approval_id, True, "shorts resumed")
    return ("SHORTS RESUMED: new alert shorts are allowed again."
            + (" Trading as a whole is still PAUSED: RESUME restarts it." if db.paused() else ""))


def apply_size(db: OpsStore, usd: int, sid: str) -> str:
    db.set_flag(fade.SIZE_FLAG, str(usd))
    db.audit("size", usd=usd, sid=sid)
    return f"SIZE: new paper fade trades ${usd:,} each. Open trades keep their size. {size_line(db)}"


def handle(db: OpsStore, sms: Sms, cmd: approvals.Command | None, sid: str) -> str:
    if cmd is None:
        return "Not understood. " + approvals.HELP
    if cmd.verb == "CMDS":
        return approvals.HELP
    if cmd.verb == "STATUS":
        return status_text(db)
    if cmd.verb == "PENDING":
        p = approvals.pending(db)
        return "\n".join(f"{r['summary'][:140]} -> OK {r['code']}" for r in p) or "Nothing pending."
    if cmd.verb == "PAUSE":
        voided = approvals.pause(db)
        return ("PAUSED: pending requests expired" + (f", {voided} approved entries cancelled" if voided else "")
                + ". Exits still apply. RESUME to restart.")
    if cmd.verb == approvals.SHORTS_PAUSE:
        return pause_shorts(db, sid)
    if cmd.verb == "PAPER":
        db.set_flag("pilot_fade_live", "0")
        db.audit("paper", sid=sid)
        return "PAPER: no new REAL fade shorts. Open real shorts still exit on their rules (stop held at Schwab)."
    if cmd.verb == "DISARM":
        approvals.disarm(db)
        return ("DISARMED: no new fast trades today, including auto-entries at expiry. Open fast trades still "
                "exit on their rules.")
    if cmd.verb == "SIZE" and cmd.code is None:
        return size_command(db, sms, cmd.amount, sid)
    if cmd.verb in ("RESUME", approvals.SHORTS_RESUME, "FLATTEN", "ARM", "REAL") and cmd.code is None:
        if approvals.challenge(db, sms.send, cmd.verb.lower()) is None:
            return f"A {cmd.verb} code was already sent and is still valid (10 min); reply {cmd.verb} <code>."
        return ""                                  # the challenge text is the reply
    reply, row = approvals.answer(db, cmd, sid)
    if row is None or row["status"] != "approved":
        return reply
    if row["kind"] == "control":
        action = json.loads(row["payload"])["action"]
        if not approvals.claim(db, row["id"]):
            return "That code expired before it could be used; send the command again."
        if action == "arm":
            if db.paused():
                approvals.finish(db, row["id"], False, "paused")
                return "Trading is PAUSED: RESUME first, then ARM."
            day = approvals.arm(db)
            approvals.finish(db, row["id"], True, f"armed {day}")
            return f"ARMED for {day}: fast alert-fade trades enter automatically (capped); each one is texted. DISARM or PAUSE stops new ones."
        if action == "real":
            if db.paused():
                approvals.finish(db, row["id"], False, "paused")
                return "Trading is PAUSED: RESUME first, then REAL."
            if not pilot_runtime.enabled():
                approvals.finish(db, row["id"], False, "pilot off on server")
                return "REAL not switched on: the Schwab pilot is not enabled on the server yet."
            db.set_flag("pilot_fade_live", "1")
            approvals.finish(db, row["id"], True, "real on")
            return ("REAL ON: on ARMed days each fade is also shorted at Schwab ($500/trade, stop held at Schwab). "
                    "PAPER turns it off; FLATTEN closes the real positions.")
        if action == "size":
            usd = int(json.loads(row["payload"])["usd"])
            top = fade.MAX_WEIGHT * fade.nav(db)        # re-checked: the book may have moved since the code was sent
            if usd > top:
                approvals.finish(db, row["id"], False, "over cap")
                return f"SIZE not changed: ${usd:,} is now over {fade.MAX_WEIGHT:.0%} of the book (${top:,.0f})."
            approvals.finish(db, row["id"], True, f"size {usd}")
            return apply_size(db, usd, sid)
        if action == approvals.SHORTS_RESUME.lower():
            return resume_shorts(db, row["id"], sid)
        if action == "resume":
            db.set_flag("paused", "0")
            db.set_flag("pilot_kill", "0")         # RESUME is the owner's deliberate restart of the real pilot too
            db.audit("resume", sid=sid)
            approvals.finish(db, row["id"], True, "resumed")
            return "RESUMED: trading enabled."
        try:
            ok, out = flatten(db, sms.send)
        except Exception:  # noqa: BLE001 - always finish the row and tell the owner (plain words; detail logged)
            log.exception("flatten failed")
            ok, out = False, "FLATTEN could not finish; trading is PAUSED. Check the Alpaca app for open positions."
        approvals.finish(db, row["id"], ok, out)
        return out
    if row["kind"] == "book":
        return f"{reply}\n{book.apply_approved(db, row)}"
    if row["kind"] == "pilot":                     # real 60/40 / turn-of-month: the pilotbook job sends it
        return book_real.ask_reply(row)
    if row["kind"] == "fadeexit":                  # OK on an F5 exit offer = keep the trade; nothing to execute
        return reply
    if row["kind"] == "fade":                      # the fade listener claims it within ~10 s and texts the entry
        return f"{reply}\nEntering at the next quote; the entry text follows."
    return f"{reply}\nExecuting now; fills follow."


def dispatch_broker(db: OpsStore, sms: Sms) -> None:
    with db.tx() as c:
        rows = c.execute("SELECT * FROM approvals WHERE status='approved' AND kind='broker' AND expires_at>?",
                         (iso(datetime.now(timezone.utc)),)).fetchall()
    for row in rows:
        fn = EXECUTORS.get(row["strategy"])
        if fn is None:
            approvals.claim(db, row["id"])
            approvals.finish(db, row["id"], False, "no executor")
            continue
        try:
            ok, msg = fn(row)                  # the executor claims/finishes the approval itself
        except subprocess.TimeoutExpired:
            ok, msg = False, "timeout"
        if approvals.claim(db, row["id"]):    # executor exited without claiming: never retry it
            approvals.finish(db, row["id"], False, f"not executed ({msg}): outside the window, no orders, "
                                                   "or already done this month")
            ok, msg = False, "not executed (outside window / nothing to trade)"
        if not ok:
            sms.send(f"[SGT] {row['strategy']} approval #{row['id']} did not execute: {msg}. Nothing else changed.")


REPLY_CAP_PER_HOUR = 20
UNPARSED_EVERY = timedelta(minutes=30)


def send_capped(db: OpsStore, sms: Sms, text: str, unparsed: bool = False) -> None:
    """Replies are capped (an auto-responder or a spoofed flood must not become an SMS storm)."""
    now = datetime.now(timezone.utc)
    if db.count_events("reply", now - timedelta(hours=1)) >= REPLY_CAP_PER_HOUR or \
            (unparsed and db.count_events("reply_unparsed", now - UNPARSED_EVERY)):
        db.audit("reply_suppressed", unparsed=unparsed)
        return
    sms.send(text)
    db.audit("reply_unparsed" if unparsed else "reply")
    if unparsed:
        db.audit("reply")


def cmd_poll(db: OpsStore) -> int:
    now = datetime.now(timezone.utc)
    if db.flag("control_since") is None:            # ignore every text sent before SMS control existed
        db.set_flag("control_since", now.isoformat())
    since = datetime.fromisoformat(db.flag("control_since"))
    approvals.expire(db, now)
    sms = Sms()
    try:
        from sgt.ops import watchdog

        watchdog.check(db, sms.send, now)           # 2026-11-23: a silent listener in alert hours is texted (never raises)
        from sgt.ops import tracked_text

        # 2026-12-15: texts queued to be sent once (the first-25 review result): send what is due, follow receipts.
        # One flag read when nothing is open; never raises.
        for key, phase in tracked_text.step(db, sms, now):
            log.info("tracked text %s: %s", key, phase)
        try:
            for m in sms.inbound(max(since, now - LOOKBACK)):
                with db.tx() as c:
                    new = c.execute("INSERT OR IGNORE INTO inbound(sid, sent_at, body, handled_at) VALUES (?,?,?,?)",
                                    (m.sid, m.sent_at.isoformat(), m.body[:80], now.isoformat())).rowcount
                if not new or m.sent_at < since:
                    continue
                cmd = approvals.parse(m.body)
                reply = handle(db, sms, cmd, m.sid)
                with db.tx() as c:
                    c.execute("UPDATE inbound SET outcome=? WHERE sid=?", ((cmd.verb if cmd else "unparsed"), m.sid))
                if reply:
                    send_capped(db, sms, reply, unparsed=cmd is None)
        finally:                                    # dispatch + sweep even when Twilio listing fails
            dispatch_broker(db, sms)
            for r in approvals.sweep(db):
                sms.send(f"[SGT] {r['strategy']} approval #{r['id']} was {r['status']} but did not complete; "
                         "marked FAILED. Check STATUS / the broker.")
    finally:
        sms.close()
        try:                                        # 2026-11-23: the outside probe (off until its address is set)
            from sgt.ops import deadman, watchdog

            deadman.ping(ok=not watchdog.silent(db, now))   # ok = the listener shows its signs of life, at any hour
        except Exception:  # noqa: BLE001 - never breaks the control job
            log.exception("outside probe failed")
    return 0


def last_final_session(now_et: datetime) -> date:
    cal, d = default_calendar(), now_et.date()
    if cal.is_session(d) and now_et >= cal.bounds(d).rth_close.astimezone(ET) + timedelta(minutes=20):
        return d
    d -= timedelta(days=1)
    while not cal.is_session(d):
        d -= timedelta(days=1)
    return d


def options_line(day: date) -> str | None:
    """The options data recorder's counts for the nightly report (data quality only: no dollars, no prices). A
    measurement reaches the owner through an existing report (owner 2026-11-27); it never breaks that report."""
    try:
        from sgt.options import recorder

        return recorder.report_line(day)
    except Exception:  # noqa: BLE001 - logged; the report is sent without the line
        log.exception("options recorder line unavailable")
        return None


def coverage_line(db: OpsStore, day: date) -> str | None:
    """Entry coverage of the alert books over the last sessions, counts only (sgt.fast.coverage, owner 2026-12-04).
    A line in the nightly report; it never breaks the report."""
    try:
        from sgt.fast import coverage

        return coverage.line(db, day)
    except Exception:  # noqa: BLE001 - logged; the report is sent without the line
        log.exception("entry coverage line unavailable")
        return None


def trial_line(day: date) -> str | None:
    """The full-tape trial capture's health line (sgt.fast.feed_trial); None while the trial is inactive."""
    try:
        from sgt.fast import feed_trial

        return feed_trial.report_line(day)
    except Exception:  # noqa: BLE001 - logged; the report is sent without the line
        log.exception("feed trial line unavailable")
        return None


def delivery_report(since: datetime, carried: dict | None = None) -> tuple[str | None, dict | None]:
    """The carrier's verdict on our texts since ``since`` (``sgt.ops.delivery.report``): (a line when one was not
    delivered, an earlier failure is still carried or the status list could not be read, else None; the failure to
    carry to the next night). Never raises; one bounded read. Whatever was carried stays carried when nothing is read."""
    from sgt.ops import delivery

    try:
        sms = Sms()
    except Exception:  # noqa: BLE001 - not configured (a dry run): nothing to read, nothing claimed
        log.warning("delivery status not read: the SMS client is not configured")
        return None, carried
    try:
        read = getattr(sms, "statuses", None)
        return delivery.report(read, since, carried=carried) if callable(read) else (None, carried)
    except Exception:  # noqa: BLE001 - never read as "all delivered"
        log.exception("delivery status read failed")
        return delivery.UNREADABLE, carried
    finally:
        sms.close()


def delivery_line(since: datetime) -> str | None:
    """The line alone, with nothing carried (the midnight text: was tonight's report delivered?)."""
    return delivery_report(since)[0]


def _fell_back(db: OpsStore, what: str, exc: BaseException) -> None:
    """Record that a daily text fell back to a stand-in (shown in the next nightly report). Best effort."""
    try:
        from sgt.ops import text_guard

        text_guard.fallback_note(db)(what, exc)
    except Exception:  # noqa: BLE001 - the record must never stop the text
        log.exception("the fault in the %s could not be recorded", what)


def cmd_followups(db: OpsStore) -> int:
    """After the nightly ledger run (21:25 ET job), and again before the nightly report: the registered first-25
    short review (``sgt.ops.early_review``; owner 2026-12-15). Idempotent; its text is sent by the every-minute job.
    Always 0: a check that cannot be completed is recorded and texted once by ``early_review`` itself, and a fault
    even in that is logged here, so this step never fails the job it is chained to."""
    from sgt.ops import early_review

    try:
        print(f"followups {datetime.now(ET):%F %H:%M} ET: first-25 short review: {early_review.run(db)}")
    except Exception:  # noqa: BLE001 - logged; the next run (nightly report, next ledger run) tries again
        log.exception("first-25 short review could not be run or recorded")
        print("followups: first-25 short review could not be run or recorded (fault logged; runs again tomorrow)")
    return 0


def cmd_digest(db: OpsStore) -> int:
    now = datetime.now(ET)
    fills, problems = book.settle(db, daily_closes, last_final_session(now), opens=official_opens(db))
    marks: dict = {}
    facts: dict = {}
    cmd_followups(db)       # 2026-12-15: a ledger run whose chained step never ran is caught up before the report
    # 2026-12-08: what the carrier did with the texts of the last 24 hours (last night's report and midnight summary,
    # today's trade texts). An undelivered one is a "needs you" line; so is a status list that could not be read.
    # 2026-12-09: a failure not yet seen resolved is carried to the next night and said as an earlier one.
    from sgt.ops import delivery

    try:
        was_open = delivery.load_open(db)
    except Exception:  # noqa: BLE001 - nothing carried; tonight's list is still read
        log.exception("carried delivery failure not read")
        was_open = None
    said, still_open = delivery_report(now - timedelta(hours=24, minutes=10), was_open)
    problems = list(problems) + [ln for ln in [said] if ln]
    text = digest.build(db, now, fills=fills, problems=problems, broker=broker_line(), marks=marks, facts=facts,
                        research=[digest.megacap_research(), digest.challenger_research(),
                                  digest.challenger_research(Path("reports/fade_exits")),
                                  digest.challenger_research(Path("reports/fade_hold")),
                                  digest.challenger_research(Path("reports/fade_brain")),
                                  digest.challenger_research(Path("reports/fade_tod")),
                                  digest.challenger_research(Path("reports/learning")),
                                  digest.challenger_research(Path("reports/lock10_shadow")),
                                  # 2026-12-16: the forward record by exclusion flag. No file, so no line, until
                                  # its one read at amendment F1's decision point (scripts/forward_split.py); then
                                  # shown for a few days and no more (the line never changes).
                                  digest.one_read_research(Path("reports/forward_split"), now.date()),
                                  options_line(now.date()), coverage_line(db, now.date()),
                                  trial_line(now.date())])
    # 2026-12-08 (owner: "the current texts are overwhelming"): the full report above goes to the site's report page,
    # word for word; what is texted is the short form built from the same figures (sgt.ops.day_brief). If the short
    # form cannot be built the full report is texted as before: a night without a report is never the outcome.
    from sgt.ops import chartserver, day_brief, followups, report_page

    try:                                            # 2026-12-15: a check that completed or faulted tonight, in a sentence
        facts["checks"] = followups.brief(marks.get(followups.MARK))
    except Exception:  # noqa: BLE001 - the full report carries the block
        log.exception("automatic checks sentence not built")
    page_ok = report_page.update(db, "night", text, now)
    seen = None
    try:
        short, seen = day_brief.night(db, now, facts, link=chartserver.link(), seen=day_brief.load_seen(db),
                                      report_ok=page_ok)
    except Exception as exc:  # noqa: BLE001 - logged and recorded; a compact stand-in goes out, the full report last
        log.exception("short nightly text failed: a compact stand-in is texted")
        _fell_back(db, "nightly report", exc)
        try:                                        # the head of the full report in one part; the page holds the rest
            short = day_brief.night_basic(text, link=chartserver.link(), report_ok=page_ok) if page_ok else text
        except Exception:  # noqa: BLE001 - last resort: the full report, in parts, as before 2026-12-08
            log.exception("compact nightly stand-in failed: the full report is texted")
            short = text
    sms = Sms()
    try:
        for part in digest.parts(short):            # 2026-11-09: one SMS cut the digest at SMS_MAX characters
            sms.send(part)
    finally:
        sms.close()
    from sgt.ops import revisions

    # 2026-11-24: only after the report went out. A report that failed to send stores nothing, so the next one still
    # lists every late settle; a second run of tonight's report shows the same block and moves the mark forward only.
    revisions.mark(db, now.date(), marks.get(revisions.WATERMARK))
    from sgt.ai import switch as ai_switch                  # 2026-12-15: the analysis-off watch moves once the report is sent

    if ai_switch.WATCH_FLAG in marks:
        db.set_flag(ai_switch.WATCH_FLAG, marks[ai_switch.WATCH_FLAG])
    try:                                            # likewise: an automatic check is reported once, by a report that went out
        followups.commit(db, marks.get(followups.MARK), now)
    except Exception:  # noqa: BLE001 - the report went out; the checks are read again tomorrow
        log.exception("automatic checks not stored")
    if seen is not None:                            # likewise: which "needs you" lines the owner has now been sent
        day_brief.store_seen(db, seen)
    try:                                            # likewise: what is carried is what this report has said
        delivery.store_open(db, still_open)
    except Exception:  # noqa: BLE001 - the report went out; the next one reads the carrier's list again
        log.exception("carried delivery failure not stored")
    print(text)
    if short is not text:
        print("--- texted (short form) ---")
        print(short)
    return 0


def cmd_summary(db: OpsStore) -> int:
    """Midnight day summary (owner request 2026-11-05): trades, count, $ made/lost, $ traded. Once per session."""
    day = last_final_session(datetime.now(ET))
    if done(db, f"summary:{day}"):
        print(f"summary {day}: already sent")
        return 0
    text = summary.build(db, day)
    # 2026-12-08: the full summary goes to the site's report page; the short form is texted (same figures). The full
    # one is texted, as before, if the short form cannot be built.
    from sgt.ops import chartserver, day_brief, report_page

    link = chartserver.link()
    page_ok = report_page.update(db, "midnight", report_page.without_link(text, link), datetime.now(ET))
    # was tonight's nightly report delivered? (the carrier's status is final hours before midnight)
    late = delivery_line(datetime.combine(day, datetime.min.time(), tzinfo=ET).replace(hour=20, minute=30))
    try:
        short = day_brief.midnight(db, day, link=link, report_ok=page_ok, notes=[late] if late else None)
    except Exception as exc:  # noqa: BLE001 - logged and recorded; the full summary (about 1,200 characters) goes out
        log.exception("short midnight text failed: the full summary is texted")
        _fell_back(db, "midnight summary", exc)
        short = text + (f"\n🚨 {late}" if late else "") + "\n⚠️ The short summary could not be built (fault logged)."
    sms = Sms()
    try:
        for part in digest.parts(short):            # 2026-11-27: split like the digest; no line of it is dropped
            sms.send(part)
    finally:
        sms.close()
    mark_done(db, f"summary:{day}")
    print(text)
    if short is not text:
        print("--- texted (short form) ---")
        print(short)
    return 0


def cmd_weekly(db: OpsStore) -> int:
    """Friday weekly review (owner 2026-11-06); once per week, after the nightly reports."""
    from sgt.ops import weekly

    today = datetime.now(ET).date()
    friday = today - timedelta(days=(today.weekday() - 4) % 7)
    if done(db, f"weekly:{friday}"):
        print(f"weekly {friday}: already sent")
        return 0
    text = weekly.build(db, friday)
    sms = Sms()
    try:
        sms.send(text)
    finally:
        sms.close()
    mark_done(db, f"weekly:{friday}")
    print(text)
    return 0


def megacap_targets(positions: dict[str, int]) -> dict[str, float]:
    from sgt.risk.sizing import SizingConfig, asset_risk, size_book

    bars = daily_bars(list(positions) + ["SPY"])
    risk = {s: asset_risk(s, bars[s], bars["SPY"].close) for s in positions if s in bars}
    sized = size_book({s: float(p) for s, p in positions.items()}, risk, 1.0, SizingConfig(**MEGACAP_SIZING))
    for s, why in sized.rejected.items():
        log.warning("megacap sizing rejected %s: %s", s, why)
    return {s: round(sized.weights.get(s, 0.0), 4) for s in positions}


LONG_BOOK = "megacap_long"
LONG_SETS = ("reports/megacap_forward/decisions", "reports/megacap_ext/decisions")


def long_call_targets(positions: dict[str, int]) -> dict[str, float]:
    """Owner decision 2026-11-20 (docs/findings/red_day_fixes_2026-11-20.md section 5; amendment A2 of the prereg):
    every long call gets the same 1/N of the book, N = all the names decided today in both sets (21): the weight the
    deciding ledger (sgt.megacap.longonly) gives a call, so the paper book moves like the ledger that decides it and
    its -5% stop means about -5% in the book. Until then megacap_targets sized it (1% at risk, up to 25% a stock) and
    the book swung about 2.4 times the ledger. Rounded DOWN to 0.01%: all names long is never more than the book."""
    n = len(positions)
    return {s: (math.floor(1e4 / n) / 1e4 if p > 0 else 0.0) for s, p in positions.items()}


def cmd_megacap_long(db: OpsStore, now: datetime | None = None) -> int:
    """Long calls only (prereg_megacap_long_forward_2026-11-13): the +1 positions of BOTH forward sets as the paper
    book 'megacap_long', each call 1/N of the book (long_call_targets), auto-executed. No order unless both sets hold
    a live 15:50 decision for today (fail closed: a half-universe book is not the pre-registered one)."""
    now_et = now or datetime.now(ET)
    positions: dict[str, int] = {}
    fill = None
    for folder in LONG_SETS:
        dec, bad = latest_decision(folder)
        f = model_fill(dec, now_et) if dec else None
        if f is None or (fill is not None and f != fill):
            print(f"megacap_long: no live decision for today in {folder} (book trades only when both sets are live)"
                  + (f": {bad}" if bad else ""))
            flat_without_decision(db, LONG_BOOK, "megacap long stock picks", now_et)   # no fresh call: nothing is held on
            return 1 if bad else 0
        fill = f
        positions.update({s: (1 if int(v["position"]) > 0 else 0) for s, v in dec["positions"].items()})
    if done(db, f"megacap_long:{fill}"):
        print(f"megacap_long {fill}: already proposed")
        return 0
    # Audit 2026-11-15: the prereg's stop rule ("stop at any time if the ledger's cumulative net falls below -5%") was
    # only printed in the digest; the book kept trading. Below the stop every target is flat: what is held is closed
    # at today's close and no new long call is taken. A ledger that cannot be read reports no sessions and no stop.
    from sgt.megacap import longonly

    lo = longonly.ledger(Path("reports"))
    stopped = bool(lo.get("stop"))
    label = f"megacap long stock picks {fill:%m-%d}"
    if stopped:
        targets = {s: 0.0 for s in positions}
        label += f" STOPPED (ledger {lo['total']:+.1%}, below the {longonly.STOP:.0%} stop rule): flat"
    else:
        targets = long_call_targets(positions)
    sms = Sms()
    try:
        res = book.propose(db, sms.send, strategy=LONG_BOOK, targets=targets, fill_session=fill,
                           deadline=deadline(fill), label=label, auto_all=True)
        mark_done(db, f"megacap_long:{fill}")
        model_books.record(db, LONG_BOOK, fill, model_books.APPLIED, book.fmt_targets(res["auto"]) or "no change")
    finally:
        sms.close()
    print(f"megacap_long {fill}: {res}")
    return 0


def done(db: OpsStore, key: str) -> bool:
    return db.flag(f"done:{key}") is not None


def mark_done(db: OpsStore, key: str) -> None:
    """Set only after a proposal succeeded, so a failed run is retried by the next cron pass."""
    db.set_flag(f"done:{key}", "1")


def latest_decision(folder: str | Path) -> tuple[dict | None, str | None]:
    """(the newest decision in ``folder``, None) or (None, why it cannot be read). 2026-12-02: the book steps used to
    ``json.loads`` the newest file directly, so a file cut short by a killed write raised BEFORE
    ``flat_without_decision`` could run: the step whose job is to close an expired call depended on a readable new
    one. An unreadable file is no decision: the caller closes what the book holds (inside the live slot) and returns
    non-zero, so the job log and the failure text name it. No decision file at all is (None, None), as before."""
    files = sorted(Path(folder).glob("*.json"))
    if not files:
        return None, None
    dec = model_books.read_decision(files[-1])
    return (dec, None) if dec is not None else (None, f"{files[-1]} cannot be read as a decision")


LIVE_SLOT = timedelta(minutes=10)                # the live decision run: the last ten minutes of the session (15:50)


def flat_without_decision(db: OpsStore, strategy: str, name: str, now_et: datetime) -> bool:
    """A one-day model call that is not renewed is not a position (owner review 2026-11-16). The 15:50 decision of the
    15-name set crashed on 11-13; the book wrote no order and so kept Thursday's calls through Friday's close and all
    of Monday: AMD and JPM long and TSLA and ORCL short on a day the model had called all four flat. When the live run
    has no valid decision for today, whatever the book holds is closed at today's close (fail closed), once per
    session, with a text. Only inside the live slot: the evening and morning passes never flatten. True when the
    closing orders were written."""
    today = now_et.date()
    cal = default_calendar()
    if not cal.is_session(today):
        return False
    close = cal.bounds(today).rth_close
    if not close - LIVE_SLOT <= now_et < close:
        return False
    held = book.projected(db, strategy)                 # after orders already waiting: a second pass finds nothing
    if not held:
        if (model_books.state(db, strategy, today) or {}).get("state") != model_books.CLOSED:
            model_books.record(db, strategy, today, model_books.CLOSED, "no live decision; the book held nothing")
        return False
    sms = Sms()
    try:
        res = book.propose(db, sms.send, strategy=strategy, targets={s: 0.0 for s in held}, fill_session=today,
                           deadline=deadline(today), auto_all=True,
                           label=f"{name} {today:%m-%d} NO DECISION today, closing what it holds")
    finally:
        sms.close()
    model_books.record(db, strategy, today, model_books.CLOSED,
                       "no live decision; closed at the close: " + ", ".join(sorted(held)))
    print(f"{strategy} {today}: no live decision, flat at the close: {res}")
    return True


def model_fill(dec: dict, now_et: datetime) -> date | None:
    """Fill session for a daily-model decision (2026-11-09 fix): the model's trade is close(d) -> close(d+1), so a
    decision written live at 15:50 fills at TODAY's close. A batch decision (written after the close) would trade the
    signal one session late: it is recorded for the forward test but never sent to the book."""
    d = date.fromisoformat(dec["date"])
    if dec.get("mode") != "realtime" or now_et.date() != d:
        return None
    cal = default_calendar()
    if not cal.is_session(d):
        return None
    close = cal.bounds(d).rth_close           # adversarial pass 4 (P4-3): early closes (13:00) too, not only 16:00
    try:                                      # P4-1: the book and the forward test's void rule must agree
        written = datetime.fromisoformat(str(dec["written_at"]).replace("Z", "+00:00")).astimezone(ET)
    except (KeyError, TypeError, ValueError):
        return None                           # fail closed: no provable write time, no trade
    if (now_et >= close or written.date() != d or written >= close
            or (written.hour, written.minute) > MODEL_VOID_AFTER):
        return None
    return d


def cmd_megacap(db: OpsStore, now: datetime | None = None) -> int:
    now_et = now or datetime.now(ET)
    dec, bad = latest_decision("reports/megacap_forward/decisions")
    if dec is None:
        if not bad:
            print("no megacap decisions")
            return 0
        print(f"megacap: {bad}: no decision; the book closes what it holds in the live slot")
        flat_without_decision(db, "megacap", "megacap", now_et)
        return 1
    d = date.fromisoformat(dec["date"])
    fill = model_fill(dec, now_et)
    if fill is None or done(db, f"megacap:{d}"):
        print(f"megacap {d}: already proposed, or not a live decision before today's close (book trades live only)")
        if fill is None:
            flat_without_decision(db, "megacap", "megacap", now_et)
        return 0
    positions = {s: int(v["position"]) for s, v in dec["positions"].items()}
    targets = megacap_targets(positions)
    sms = Sms()
    try:
        # Owner 2026-11-09: "execute more trades ... from the alphas": model calls trade automatically (paper).
        res = book.propose(db, sms.send, strategy="megacap", targets=targets, fill_session=fill,
                           deadline=deadline(fill), label=f"megacap {d:%m-%d}", auto_all=True)
        over = book.propose(db, sms.send, strategy=OVERLAY, targets=overlay_targets(positions), fill_session=fill,
                            deadline=deadline(fill), label=f"overlay {d:%m-%d}", auto_all=True)
        mark_done(db, f"megacap:{d}")
        model_books.record(db, "megacap", fill, model_books.APPLIED, book.fmt_targets(res["auto"]) or "no change")
    finally:
        sms.close()
    print(f"megacap {d}: {res}; overlay: {over}")
    return 0


OVERLAY = "megacap_overlay"


def overlay_targets(positions: dict[str, int]) -> dict[str, float]:
    """prereg_megacap_overlay_2026-11-06 as a paper book: hold every name equally; cash on the model's short days."""
    w = round(1.0 / max(len(positions), 1), 4)
    return {s: (0.0 if p < 0 else w) for s, p in positions.items()}


def cmd_megacap_ext(db: OpsStore, now: datetime | None = None) -> int:
    """Extended daily-model forward test (prereg_megacap_ext_forward_2026-11-09): the other 15 names as the
    approved book strategy 'megacap_ext'. Identical to cmd_megacap (auto_all, same MEGACAP_SIZING caps via
    megacap_targets); no timing overlay (that stays specific to the six-name overlay prereg)."""
    now_et = now or datetime.now(ET)
    dec, bad = latest_decision("reports/megacap_ext/decisions")
    if dec is None:
        if not bad:
            print("no megacap_ext decisions")
            return 0
        print(f"megacap_ext: {bad}: no decision; the book closes what it holds in the live slot")
        flat_without_decision(db, "megacap_ext", "megacap 15", now_et)
        return 1
    d = date.fromisoformat(dec["date"])
    fill = model_fill(dec, now_et)
    if fill is None or done(db, f"megacap_ext:{d}"):
        print(f"megacap_ext {d}: already proposed, or not a live decision before today's close (book trades live only)")
        if fill is None:
            flat_without_decision(db, "megacap_ext", "megacap 15", now_et)
        return 0
    positions = {s: int(v["position"]) for s, v in dec["positions"].items()}
    targets = megacap_targets(positions)
    sms = Sms()
    try:
        res = book.propose(db, sms.send, strategy="megacap_ext", targets=targets, fill_session=fill,
                           deadline=deadline(fill), label=f"megacap_ext {d:%m-%d}", auto_all=True)
        mark_done(db, f"megacap_ext:{d}")
        model_books.record(db, "megacap_ext", fill, model_books.APPLIED, book.fmt_targets(res["auto"]) or "no change")
    finally:
        sms.close()
    print(f"megacap_ext {d}: {res}")
    return 0


# --- 2026-12-02 (owner): a valid decision is not applied until its book orders are written -----------------------------
# Until now each book step ran once at 15:50. A step that raised (a failed price request behind the sizing, a locked
# database) left the book holding yesterday's calls with a valid decision on file, and nothing tried again: the evening
# and morning passes never trade (a decision fills only at its own session's close). The steps are idempotent (a "done"
# mark is set only after the orders are written; a proposal equal to what is already scheduled writes nothing), so
# they are retried inside the live slot, and what is left failing at the end is escalated, never marked done.
BOOK_STEPS = (("megacap", "megacap", lambda db, now: cmd_megacap(db, now=now)),
              ("megacap_ext", "megacap 15", lambda db, now: cmd_megacap_ext(db, now=now)),
              (LONG_BOOK, "megacap long stock picks", lambda db, now: cmd_megacap_long(db, now=now)))
RETRY_EVERY = 15.0                       # seconds between passes over the steps that raised
RETRY_MARGIN = timedelta(seconds=25)     # the last retry starts at least this long before the close
MAX_PASSES = 45                          # more than the ten-minute slot holds at RETRY_EVERY: the loop always ends
STEP_TEXT_CAP = 3
EXPOSURE_TEXT_CAP = 2                    # the post-close exposure text: one a session (13:05 or 16:05), its own limit


def in_live_slot(now_et: datetime, margin: timedelta = timedelta(0)) -> bool:
    cal = default_calendar()
    if not cal.is_session(now_et.date()):
        return False
    close = cal.bounds(now_et.date()).rth_close
    return close - LIVE_SLOT <= now_et < close - margin


def live_calls(strategy: str, now_et: datetime) -> dict[str, int] | None:
    """Today's valid live calls for ``strategy`` from every decision folder it needs, or None when any is missing,
    unreadable, void or not today's (the test ``model_fill`` applies). Long calls only for the long-call book."""
    calls: dict[str, int] = {}
    for folder in model_books.BOOKS[strategy]:
        dec, _bad = latest_decision(Path("reports") / folder)
        if dec is None or model_fill(dec, now_et) is None:
            return None
        calls.update({s: int(v["position"]) for s, v in dec["positions"].items()})
    return {s: (1 if p > 0 else 0) for s, p in calls.items()} if strategy == LONG_BOOK else calls


def close_unrenewed(db: OpsStore, strategy: str, name: str, err: str, tries: int, now_et: datetime) -> str:
    """Last resort for one book, at the end of the live slot's retries. Returns the line for the failure text.

    Valid decision, failed book step: the decision is a valid signal and is not erased. What the book holds and the
    decision does NOT renew (called flat, or the other way) is closed at today's close, the existing rule (owner
    2026-11-16); a held name the decision renews is kept at the size it has (it could not be re-sized); a new call
    could not be sized and is not opened. The session is recorded as failed, not done, and every part is named.
    No valid decision and the closing step itself failed: nothing more can be written; recorded and named."""
    today = now_et.date()
    held = book.projected(db, strategy)
    if not in_live_slot(now_et):       # the close passed while retrying: an order written now would be retrospective
        detail = (f"book step failed after {tries} tries ({err}) and the session closed before it succeeded; "
                  f"nothing more was written; still holds {book.fmt_targets(held) or 'nothing'}")
        model_books.record(db, strategy, today, model_books.FAILED, detail)
        return f"{name}: {detail}."
    calls = live_calls(strategy, now_et)
    if calls is None:
        detail = (f"no live decision and the closing step failed after {tries} tries ({err}); still holds "
                  f"{book.fmt_targets(held) or 'nothing'}")
        model_books.record(db, strategy, today, model_books.FAILED, detail)
        return f"{name}: {detail}."
    drop = {s: 0.0 for s, w in held.items() if calls.get(s, 0) * w <= 0}
    kept = sorted(set(held) - set(drop))
    missed = sorted(s for s, p in calls.items() if p != 0 and s not in held)
    try:
        if drop:        # targets name the WHOLE book (a name left out is a target of zero): kept names at their size
            book.propose(db, lambda _t: None, strategy=strategy,
                         targets={s: (0.0 if s in drop else w) for s, w in held.items()}, fill_session=today,
                         deadline=deadline(today), auto_all=True,
                         label=f"{name} {today:%m-%d} book step failed, closing what today's decision does not renew")
        closed = f"closed at the close (not renewed): {', '.join(sorted(drop)) or 'none'}"
    except Exception as exc:  # noqa: BLE001 - recorded and texted below; nothing else can be written
        log.exception("%s: closing the unrenewed calls failed", strategy)
        closed = f"closing the unrenewed calls FAILED too ({type(exc).__name__}): still held {', '.join(sorted(drop))}"
    detail = (f"decision valid, book step failed after {tries} tries ({err}); {closed}; kept at the size held "
              f"(renewed): {', '.join(kept) or 'none'}; called but not opened: {', '.join(missed) or 'none'}")
    model_books.record(db, strategy, today, model_books.FAILED, detail)
    return f"{name}: {detail}."


def cmd_model_books(db: OpsStore, now: datetime | None = None, *, only: tuple[str, ...] | None = None,
                    final: bool = True, sleep=time.sleep, clock=None) -> int:
    """Run the model-book steps; inside the live slot retry the ones that raise until they succeed or the slot ends.
    ``final=False`` (the first pass of the 15:50 job, six-name book only): one try, a failure is printed and left to
    the full pass that follows. Outside the live slot no step trades, so there is one pass and no last resort.
    Returns non-zero when a step still fails at the end (the job is then logged and texted as failed) or a step
    reported an unreadable decision."""
    clock = clock or (lambda: now or datetime.now(ET))
    started_in_slot = in_live_slot(clock())
    pending = [st for st in BOOK_STEPS if only is None or st[0] in only]
    errors: dict[str, str] = {}
    rc = tries = 0
    while pending:
        tries += 1
        failed = []
        for strategy, name, fn in pending:
            try:
                rc = max(rc, fn(db, clock()))
                errors.pop(strategy, None)
            except Exception as exc:  # noqa: BLE001 - retried below; escalated if it never succeeds
                log.exception("%s: book step failed (try %d)", strategy, tries)
                errors[strategy] = f"{type(exc).__name__}: {exc}"[:160]
                failed.append((strategy, name, fn))
        pending = failed
        if not pending or not final or tries >= MAX_PASSES or not in_live_slot(clock(), RETRY_MARGIN):
            break
        sleep(RETRY_EVERY)
    if not pending:
        return rc
    if not final:
        for strategy, _name, _fn in pending:
            print(f"{strategy}: book step failed ({errors[strategy]}); the full pass of this job retries it")
        return rc
    if not started_in_slot:               # no step trades outside the live slot: said, failed, nothing to close
        for strategy, _name, _fn in pending:
            print(f"!!! {strategy}: book step failed outside the live slot ({errors[strategy]}); nothing trades there")
        return 1
    now_et = clock()
    lines = [close_unrenewed(db, strategy, name, errors[strategy], tries, now_et) for strategy, name, _fn in pending]
    for line in lines:
        print("!!! " + line)
    sms = Sms()
    try:
        text_guard.send_capped(db, sms.send, "model_book_step_text", STEP_TEXT_CAP,
                               "[SGT] MODEL BOOK STEP FAILED. " + " ".join(lines)
                               + " The book does not match today's decision; tonight's report names it.",
                               "model-book failure")
    finally:
        sms.close()
    return 1


def cmd_lifecycle(db: OpsStore, now: datetime | None = None) -> int:
    """After the close: any model book that holds calls no applied live decision of today backs is texted, once per
    session, with the dollars held and what happens next. Nothing is closed here: the paper book cannot fill after
    the close. The next session's 09:20 ET job (``cmd_model_recover``, owner 2026-12-02) closes what is not renewed
    at that session's open, unless recovery is switched off. The nightly digest repeats the line."""
    now_et = now or datetime.now(ET)
    today = now_et.date()
    cal = default_calendar()
    if not cal.is_session(today) or now_et < cal.bounds(today).rth_close:
        print(f"lifecycle {today}: no closed session to check yet")
        return 0
    lines = model_books.open_problems(db, today)
    if not lines:
        print(f"lifecycle {today}: every model book's holdings are backed by today's applied live decision")
        return 0
    for line in lines:
        print("!!! " + line)
    if db.flag(f"lifecycle_text:{today}") is not None:
        return 0
    sms = Sms()
    try:
        # its own event and limit: three step-failure texts at 15:50 must not use up this one (review 2026-12-02)
        got = text_guard.send_capped(db, sms.send, "model_book_exposure_text", EXPOSURE_TEXT_CAP,
                                     "[SGT] MODEL BOOK HOLDS CALLS NOBODY RENEWED. " + " ".join(s + "." for s in lines)
                                     + " Nothing is closed tonight.", "model-book failure")
    finally:
        sms.close()
    if got != "sent":
        return 1
    db.set_flag(f"lifecycle_text:{today}", "1")
    return 0


RECOVERY_LEAD = timedelta(minutes=15)     # the recovery job may write from 09:15 ET ...
MOO_CUTOFF = timedelta(minutes=2)         # ... until 09:28 ET: after it an opening print was not available to an order
RECOVERY_TEXT_CAP = 2


def _recovery_line(strategy: str, p: dict) -> str:
    """The text line for one book's recovery, from a plan or from its stored record (the same keys)."""
    kept = f"; kept (renewed): {', '.join(sorted(p['kept']))}" if p["kept"] else ""
    missed = f"; called and not opened: {', '.join(p['not_opened'])}" if p["not_opened"] else ""
    return (f"{strategy}: closing {book.fmt_targets(p['drop'])} at today's open ({p['why']}); carried overnight "
            f"${p['carried_long_usd']:,.0f} long, ${p['carried_short_usd']:,.0f} short{kept}{missed}")


def cmd_model_recover(db: OpsStore, now: datetime | None = None) -> int:
    """Next-open recovery of the three daily model books (owner 2026-12-02; proposal B, rules 1 to 7 in
    docs/findings/model_book_recovery_proposal_2026-12-02.md). Paper books only.

    A book that came out of the previous session holding calls no applied live decision of that session backs has
    them closed at today's official open: everything when there was no valid decision; only what the decision does
    not renew when a valid decision was not applied (renewed holdings stay at their size, a new call is not opened).
    The book's current state decides (``model_books.recovery_plan``), so nothing renewed is closed and nothing is
    written twice. An order is written only between 09:15 and 09:28 ET of a session: before the window there is
    nothing to do yet, after it the opening print was not available to an order, so nothing is written and the
    exposure stays report-only until the 15:50 run (recorded, texted and a failed job, once; the cutoff is judged
    again at the moment of the write). A book not marked through the previous session is not touched.
    What was done, the dollars carried overnight and the fill assumption go to the recovery record, and one text.
    Returns non-zero when a book needed recovery and did not get it."""
    now_et = now or datetime.now(ET)
    today = now_et.date()
    cal = default_calendar()
    if not cal.is_session(today):
        print(f"model recovery {today}: not a session")
        return 0
    opens_at = cal.bounds(today).rth_open
    plans, broken = [], []
    for s in model_books.BOOKS:
        try:
            p = model_books.recovery_plan(db, s, today)
        except Exception as exc:  # noqa: BLE001 - one book's plan failing must not stop the others; said, failed job
            log.exception("%s: the recovery plan could not be built", s)
            print(f"!!! model recovery {today}: {s}: the plan could not be built ({type(exc).__name__}); see the log")
            broken.append(s)
            continue
        if p:
            plans.append(p)
    if not plans and broken:
        return 1
    if not plans:
        print(f"model recovery {today}: every model book's holdings are backed by the last session's applied decision")
        return 0
    if db.flag(model_books.RECOVERY_OFF) is not None:
        for p in plans:
            print(f"model recovery {today}: switched off; {p['strategy']} still holds {book.fmt_targets(p['held'])} "
                  f"({p['why']}); report only")
        return 0
    clock = (lambda: now) if now is not None else (lambda: datetime.now(ET))
    late_from = cal.bounds(today).rth_close - LIVE_SLOT
    rc, lines = (1 if broken else 0), []

    def not_recovered(p: dict, old: dict, at: datetime) -> None:
        """From 09:28 nothing is written (once per book and session: recorded, texted, failed job)."""
        nonlocal rc
        strategy = p["strategy"]
        detail = (f"the recovery window (09:15 to 09:28 ET) had passed at {at:%H:%M:%S} ET: nothing written; "
                  + (f"still holds {book.fmt_targets(p['held'])} until the 15:50 run" if at < late_from else
                     "today's closing run governs what it holds now"))
        if old.get("state") != model_books.BLOCKED or "window" not in old.get("detail", ""):
            model_books.record_recovery(db, p, model_books.BLOCKED, detail)
            lines.append(f"{strategy}: NOT recovered: {detail}")
            rc = 1
        print(f"!!! model recovery {today}: {strategy}: {detail}")

    def one(p: dict) -> None:
        nonlocal rc
        strategy, day = p["strategy"], date.fromisoformat(p["session"])
        old = model_books.recovery(db, strategy, day) or {}
        if old.get("state") in (model_books.ORDERED, model_books.NOTHING):
            print(f"model recovery {today}: {strategy} already handled ({old['state']})")
            if old["state"] == model_books.ORDERED and db.flag(f"recovery_text:{today}") is None:
                lines.append(_recovery_line(strategy, old))       # its text did not go out: this run tries again
            return
        if p["ordered"]:        # the exits are in the book and the record is not (a run died between the two): the
            model_books.record_recovery(db, p, model_books.ORDERED)       # record is completed, nothing is written
            print(f"model recovery {today}: {_recovery_line(strategy, p)} (exits already written; record completed)")
            lines.append(_recovery_line(strategy, p))
            return
        if now_et < opens_at - RECOVERY_LEAD:
            print(f"model recovery {today}: {strategy} holds {book.fmt_targets(p['held'])} ({p['why']}); "
                  f"the 09:20 ET run closes what is not renewed at today's open")
            return
        if now_et >= opens_at - MOO_CUTOFF:
            return not_recovered(p, old, now_et)
        if p["blocked"]:
            model_books.record_recovery(db, p, model_books.BLOCKED, p["blocked"])
            print(f"!!! model recovery {today}: {strategy}: {p['blocked']}; nothing written")
            lines.append(f"{strategy}: NOT recovered: {p['blocked']}")
            rc = 1
            return
        kept = f"; kept (renewed): {', '.join(sorted(p['kept']))}" if p["kept"] else ""
        missed = f"; called and not opened: {', '.join(p['not_opened'])}" if p["not_opened"] else ""
        if not p["drop"]:
            model_books.record_recovery(db, p, model_books.NOTHING, f"nothing to close{kept}{missed}")
            print(f"model recovery {today}: {strategy}: nothing to close ({p['why']}){kept}{missed}")
            return
        at = clock()            # the cutoff is judged at the write, not at the start of a slow run (review 2026-12-02)
        if at >= opens_at - MOO_CUTOFF:
            return not_recovered(p, old, at)
        book.schedule_open_exits(db, strategy, sorted(p["drop"]), day,
                                 f"{strategy} {day:%m-%d} recovery at the open ({p['why']})")
        model_books.record_recovery(db, p, model_books.ORDERED)
        print(f"model recovery {today}: {_recovery_line(strategy, p)}")
        lines.append(_recovery_line(strategy, p))

    for p in plans:
        try:
            one(p)
        except Exception as exc:  # noqa: BLE001 - one book's failure must not skip the others; said, failed job
            log.exception("%s: next-open recovery failed", p["strategy"])
            print(f"!!! model recovery {today}: {p['strategy']}: failed ({type(exc).__name__}); see the log")
            lines.append(f"{p['strategy']}: recovery step FAILED ({type(exc).__name__}); the 09:24 run tries again")
            rc = 1
    if lines and db.flag(f"recovery_text:{today}") is None:
        sms = Sms()
        try:
            got = text_guard.send_capped(db, sms.send, "model_book_recovery_text", RECOVERY_TEXT_CAP,
                                         "[SGT] MODEL BOOK RECOVERY (paper). " + ". ".join(lines)
                                         + ". Fill = the listing exchange's opening-auction print, an assumption "
                                           "of the paper book, not an observed execution. Tonight's report has the "
                                           "prints and dollars.",
                                         "model-book failure")
        finally:
            sms.close()
        if got == "sent":
            db.set_flag(f"recovery_text:{today}", "1")
        else:
            rc = 1
    return rc


def tom_role(d: date) -> str | None:
    """'entry' on the 2nd-to-last session of a month, 'exit' on the 3rd session (anomalies A3 windows)."""
    cal = default_calendar()
    if not cal.is_session(d):
        return None
    month = [date(d.year, d.month, k) for k in range(1, 32) if _valid(d.year, d.month, k)]
    sessions = [x for x in month if cal.is_session(x)]
    if len(sessions) >= 2 and d == sessions[-2]:
        return "entry"
    if len(sessions) >= 3 and d == sessions[2]:
        return "exit"
    return None


def _valid(y: int, m: int, k: int) -> bool:
    try:
        date(y, m, k)
        return True
    except ValueError:
        return False


def cmd_tom(db: OpsStore) -> int:
    now = datetime.now(ET)
    d, role = now.date(), tom_role(now.date())
    if role is None or d < TOM_FIRST_ENTRY or now >= deadline(d) or done(db, f"tom:{d}"):
        print(f"tom {d}: nothing to do ({role})")
        return 0
    sms = Sms()
    try:
        # owner 2026-11-09: tested books trade automatically (no approval text that can be missed)
        res = book.propose(db, sms.send, strategy="tom", targets={"SPY": 1.0 if role == "entry" else 0.0},
                           fill_session=d, deadline=deadline(d), label=f"turn-of-month {role}", auto_all=True)
        mark_done(db, f"tom:{d}")
    finally:
        sms.close()
    print(f"tom {d} {role}: {res}")
    return 0


def cmd_etf(db: OpsStore) -> int:
    now = datetime.now(ET)
    sms = Sms()
    try:
        for p in sorted(Path("reports/forward").glob("20??-??.json")):
            fill = fill_session_for(now)
            if done(db, f"etf:{p.stem}"):
                continue
            weights = json.loads(p.read_text())["weights"]
            for sleeve, w in weights.items():
                book.propose(db, sms.send, strategy=f"etf:{sleeve}", targets={k: float(v) for k, v in w.items()},
                             fill_session=fill, deadline=deadline(fill), label=f"ETF {sleeve} {p.stem}",
                             auto_all=True)
            mark_done(db, f"etf:{p.stem}")
            print(f"etf {p.stem}: proposed {list(weights)} for {fill}")
    finally:
        sms.close()
    # 2026-12-02: a month with no snapshot (the data gate refused the signal) changes nothing here: the sleeves keep
    # what they hold. Said in this log every night, and in the nightly report's "needs" block (digest.etf_needs).
    for line in digest.etf_needs(now.date()):
        print("!!! " + line)
    return 0


def cmd_pilot(db: OpsStore) -> int:
    """Real-money 60/40 + turn-of-month at Schwab (sgt.pilot.book_real); off unless SGT_PILOT_SCHWAB=1."""
    if not pilot_runtime.enabled():
        return 0

    async def go() -> list[str]:
        sms = Sms()
        handle = pilot_runtime.PilotHandle(db, sms.send)
        try:
            pilot = await handle.get()
            if pilot is None:
                return ["schwab not connected"]
            await handle.login_check()
            return await book_real.run(pilot, db, sms.send, pilot_runtime.iex_marks,
                                       strategies=pilot_runtime.book_strategies())
        finally:
            await handle.close()
            sms.close()
    out = asyncio.run(go())
    if out:
        print("pilot:", "; ".join(out))
    return 0


def cmd_book_legs(db: OpsStore, closes=None) -> int:
    """One-off (2026-11-15): per-symbol dollars for the sessions the daily books marked before ``book_legs`` existed,
    so their trade cards add up to the books. No text is sent. Safe to run again: sessions that have rows are skipped;
    a session that cannot be replayed to the cent is listed in the log and left alone (its cards keep the older
    estimate: a handled outcome, not a job failure, so the exit code stays 0)."""
    n, problems = book.backfill_legs(db, closes or daily_closes)
    print(f"book legs: {n} rows written, {len(problems)} sessions not replayed")
    for p in problems:
        print("  !", p)
    return 0


# One table for the command line: the names argparse accepts ARE this table's keys. 2026-12-03: "modelrecover" was added
# to the dispatch and not to a separate list of accepted names, so the deployed job exited 2 at boot (a failure text,
# no order). A command cannot be in one and not the other any more; a test runs every name the job runner uses.
COMMANDS = {"poll": cmd_poll, "digest": cmd_digest, "megacap": cmd_megacap, "megacapext": cmd_megacap_ext,
            "megacaplong": cmd_megacap_long, "tom": cmd_tom, "etf": cmd_etf, "pilot": cmd_pilot, "summary": cmd_summary,
            "weekly": cmd_weekly, "booklegs": cmd_book_legs, "modelbooks": cmd_model_books,
            "modelbooksfirst": lambda d: cmd_model_books(d, only=("megacap",), final=False),
            "lifecycle": cmd_lifecycle, "modelrecover": cmd_model_recover, "followups": cmd_followups}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("cmd", choices=sorted(COMMANDS))
    args = ap.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)
    db = OpsStore()
    return COMMANDS[args.cmd](db)


if __name__ == "__main__":
    raise SystemExit(main())
