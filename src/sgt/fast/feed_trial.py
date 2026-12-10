"""Full-tape trial capture (`feed-trial-capture-v2`): the raw record for the paid-feed comparison, kept ready.

Owner 2026-12-04: "Prepare the data trial so it can begin immediately after entitlement is available: configuration,
access checks, isolated capture, failure handling, and rollback. No influence on live decisions during comparison.
Explicit feed identifiers and source/receipt timestamps. No silent fallback."

The comparison itself was defined before any data on 2026-11-27 (`feed-shadow-sip-v1`,
docs/findings/proposal_realtime_feed_shadow_2026-11-27.md, section 5: ten full sessions, measures M1 to M10). This
module is only its capture, and it differs from that text in one way, stated in the proposal's amendment of
2026-12-04: it does not sit inside the listener. The Stage 0 recorder taps the long book's candle reader and is
switched off by the owner; this capture is a separate process that makes its own requests, so nothing here runs in a
book's thread and the recorder stays off.

What it is not, and how that is kept true:
- it runs only when a file named ON is in its folder (the owner's go, once the entitlement exists) and no file
  named OFF is; without ON it makes no request at all;
- it is its own process with its own HTTP client; it opens the operations database READ-ONLY, per pass, to learn
  which stocks the books are looking at; it writes only under its own folder; no book, text, total, registered
  calculation or settle reads anything it writes;
- every read carries the feed's identifier (``sip-v1`` the full tape, ``iex-v0`` the one exchange the live path
  reads), when the request was sent, when the answer arrived (our clock), and the vendor's own time stamp of each
  trade, quote and candle (the source time);
- NO FALLBACK: a full-tape request that is refused or fails is recorded as that. The one-exchange read of the same
  pass is stored under its own identifier and is never a substitute; when the full tape is refused for entitlement
  the capture stops for the day and says so;
- it is bounded: at most MAX_SYMBOLS stocks a pass (the ones left out are counted), at most MAX_PER_MINUTE requests
  a minute, a timeout on every request, a size cap on every answer and on the day's file, a floor of free disk;
- it switches ITSELF off (writes OFF with the reason) after MAX_FAILS failed passes in a row, when the day's file or
  the disk passes its limit: off until a person has looked;
- one capture at a time: a second start the same day (cron, a restart, a manual run) finds the first one's lock
  and makes no request;
- rollback: create OFF (no restart, no deploy). To END the trial also remove ON. What was captured stays.

VERSION 2 (2026-12-10, before any capture exists; owner: "Make the latency criterion measurable. Sampling every
approximately 15 seconds cannot reliably adjudicate a 15-second delivery bound. Improve isolated capture timing ...
within existing request limits. Preserve the fixed threshold."). Measure M2 asks whether a minute's closed candle is
held within 15 s of the minute's end; looks 15 s apart can only say "somewhere in a 15 s interval". So between two
passes the capture now makes MINUTE-END LOOKS: from LOOK_FROM_S after each minute's end, one candle request every
LOOK_S for the long-watched stocks that do not hold that minute's candle yet, until all hold it or LOOK_FOR_S has
passed. A candle's arrival is then known to within one look (about a second plus the request's own time), on both
sides of the 15 s bound, and a candle that has not arrived by 20 s is PROVED later rather than undecided. Each read
also records the vendor's own ``Date`` header, so the evaluator can check the clock the receipt times are read from.
The threshold is the evaluator's constant and is not touched. Cost: at most LOOK_FOR_S / LOOK_S requests a minute on
top of a pass's five, inside MAX_PER_MINUTE (the capture's own bound, raised from 24 to 60 for this) and inside the
host's shared budget (``sgt.ops.vendor_budget``, class ``diagnostic``: never ahead of a book's read).
"""
from __future__ import annotations

import fcntl
import json
import logging
import shutil
import sqlite3
import time
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Callable

import httpx

from sgt.fast import fade, long_shadow
from sgt.fast.fade_rule import STOP
from sgt.intraday.calendar import default_calendar
from sgt.ops import vendor_budget

log = logging.getLogger(__name__)
VERSION = "feed-trial-capture-v2"
ROOT = Path("reports/feed_trial")
OPS_DB = Path("reports/ops/ops.db")
ON_NAME, OFF_NAME = "ON", "OFF"
FEEDS = {"sip": "sip-v1", "iex": "iex-v0"}       # the request's feed value -> the identifier on every record
FULL, FREE = "sip", "iex"
PASS_S, IDLE_S = 15.0, 30.0                      # a pass every 15 s while a book is looking at something; else idle
MAX_SYMBOLS = 12
MAX_PER_MINUTE = 60                              # requests; the paid plan allows 10,000 a minute, the free one 200
LOOK_S, LOOK_FROM_S, LOOK_FOR_S = 1.0, 0.3, 20.0  # minute-end looks: spacing, first one after the minute, last one
TIMEOUT_S, MAX_BYTES = 5.0, 2_000_000           # per step of a request, and the most bytes of an answer that are read
TOTAL_S = 8.0                                    # the whole request, however slowly its bytes arrive
LOCK_NAME = ".run.lock"                          # one capture at a time (cron start, boot start, a manual run)
MAX_FAILS = 8                                    # failed passes in a row before it switches itself off
MAX_DAY_BYTES = 150_000_000
MIN_FREE_BYTES = 500_000_000
WATCH = timedelta(minutes=110)                   # how long after an alert the long book can still act on it
ENTRY = timedelta(minutes=6)                     # the short's entry window after the alert
BARS_BACK = timedelta(minutes=12)
REFUSED = (401, 403)


class Budget(RuntimeError):
    """The minute's request budget is used up: the rest of the pass is not sent."""


class Reader:
    """GET only, bounded in rate, time and size. ``get`` never raises for an ordinary failure."""

    def __init__(self, data_url: str, key: str, secret: str, *, http: httpx.Client | None = None,
                 clock: Callable[[], float] = time.monotonic) -> None:
        self._base = data_url.rstrip("/")
        self._http = http or vendor_budget.client(vendor_budget.DIAGNOSTIC, timeout=TIMEOUT_S, headers={"APCA-API-KEY-ID": key, "APCA-API-SECRET-KEY": secret})
        self._clock, self._sent = clock, []
        self.server_date: str | None = None             # the vendor's own Date header of the last answer (its clock)

    def get(self, path: str, **params: object) -> tuple[int, dict | None]:
        now = self._clock()
        self._sent = [t for t in self._sent if now - t < 60.0]
        if len(self._sent) >= MAX_PER_MINUTE:
            raise Budget(path)
        self._sent.append(now)
        started, raw = self._clock(), bytearray()
        try:
            # read as a stream: an answer over MAX_BYTES or slower than TOTAL_S is dropped before it is all in memory
            self.server_date = None
            with self._http.stream("GET", self._base + path,
                                   params={k: v for k, v in params.items() if v is not None}) as r:
                self.server_date = str(r.headers.get("date") or "")[:40] or None
                if r.status_code != 200:
                    return r.status_code, None
                for chunk in r.iter_bytes():
                    raw += chunk
                    if len(raw) > MAX_BYTES:
                        return 413, None
                    if self._clock() - started > TOTAL_S:
                        return 0, None
        except httpx.HTTPError:
            return 0, None
        try:
            body = json.loads(bytes(raw))
        except ValueError:
            return 200, None
        return 200, body if isinstance(body, dict) else None

    def close(self) -> None:
        self._http.close()


def reader() -> Reader:
    from sgt.config import get_settings
    from sgt.core.secrets import get_secret

    return Reader(get_settings().alpaca_data_url, get_secret("alpaca_key_id"), get_secret("alpaca_secret_key"))


def iso(t: datetime) -> str:
    return t.astimezone(timezone.utc).isoformat(timespec="milliseconds")


def state(root: Path = ROOT) -> str:
    """"off" (an OFF file: wins over everything), "on" (an ON file), or "inactive" (neither: the default)."""
    if (root / OFF_NAME).exists():
        return "off"
    return "on" if (root / ON_NAME).exists() else "inactive"


def switch_off(root: Path, why: str, now: datetime) -> None:
    root.mkdir(parents=True, exist_ok=True)
    (root / OFF_NAME).write_text(f"{iso(now)} {VERSION} switched itself off: {why}\n")
    log.error("feed trial capture switched itself off: %s", why)


def _status(root: Path, day: date, rec: dict) -> None:
    root.mkdir(parents=True, exist_ok=True)
    tmp = root / f".{day}.status.tmp"
    tmp.write_text(json.dumps({"v": VERSION, "day": day.isoformat(), **rec}))
    tmp.replace(root / f"{day}.status.json")


def watched(db_path: Path, now: datetime) -> tuple[list[dict], int]:
    """(the stocks the books are looking at now, how many were left out by MAX_SYMBOLS). Read-only: the database is
    opened with ``mode=ro`` and closed again. Open positions first, then entries being decided, then long watches;
    inside each, the newest alert first. Each stock once, with every role it has and what a later reader needs to
    judge a stop or an entry minute (a level and a time: no result)."""
    session = now.astimezone(fade.ET).date().isoformat()
    c = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True, timeout=2.0)
    c.row_factory = sqlite3.Row
    try:
        c.execute("PRAGMA query_only = ON")
        c.execute("BEGIN")                               # one snapshot for the four reads below (a reader's lock only)
        out: dict[str, dict] = {}

        def add(symbol: str, rank: int, role: dict) -> None:
            s = out.setdefault(symbol, {"symbol": symbol, "rank": rank, "roles": []})
            s["rank"] = min(s["rank"], rank)
            s["roles"].append(role)
        for r in c.execute("SELECT id, symbol, est_entry, est_entry_at FROM fade_trades WHERE session=? AND "
                           "status='open' AND est_entry IS NOT NULL ORDER BY id DESC", (session,)):
            add(r["symbol"], 0, {"role": "short open", "id": r["id"], "stop": r["est_entry"] * (1 + STOP),
                                 "since": r["est_entry_at"]})
        for r in c.execute("SELECT id, symbol, stop, entry_ts FROM long_trades WHERE session=? AND status='open' "
                           "ORDER BY id DESC", (session,)):
            add(r["symbol"], 0, {"role": "long open", "id": r["id"], "stop": r["stop"], "since": r["entry_ts"]})
        for r in c.execute("SELECT id, symbol, posted_at FROM fade_trades WHERE session=? AND status IN "
                           "('pending','ask') AND posted_at>=? ORDER BY id DESC", (session, iso_db(now - ENTRY))):
            posted = datetime.fromisoformat(r["posted_at"])
            add(r["symbol"], 1, {"role": "short entry", "id": r["id"], "posted": r["posted_at"],
                                 "entry_minute": iso(fade.entry_start(posted))})
        q = ("SELECT id, symbol, posted_at FROM fade_trades f WHERE session=? AND posted_at>=? AND "
             + long_shadow.QUALIFY + " AND " + long_shadow.FIRST + " AND NOT EXISTS (SELECT 1 FROM long_trades t "
             "WHERE t.fade_id=f.id) ORDER BY id DESC")
        for r in c.execute(q, (session, iso_db(now - WATCH), *long_shadow.QUALIFY_ARGS, *long_shadow.QUALIFY_ARGS)):
            add(r["symbol"], 2, {"role": "long watch", "id": r["id"], "posted": r["posted_at"]})
    finally:
        c.close()
    ordered = sorted(out.values(), key=lambda s: s["rank"])            # stable: newest first inside a rank
    return ordered[:MAX_SYMBOLS], max(0, len(ordered) - MAX_SYMBOLS)


def iso_db(t: datetime) -> str:
    return t.astimezone(timezone.utc).isoformat()


def _read(api: Reader, kind: str, feed: str, symbols: list[str], now_fn: Callable[[], datetime], **extra) -> dict:
    """One request and its record: feed identifier, sent and received (our clock), HTTP status, and the vendor's
    items with their own time stamps untouched."""
    path = {"trade": "/v2/stocks/trades/latest", "quote": "/v2/stocks/quotes/latest", "bars": "/v2/stocks/bars"}[kind]
    sent = now_fn()
    status, body = api.get(path, symbols=",".join(symbols), feed=feed, **extra)
    got = now_fn()
    key = {"trade": "trades", "quote": "quotes", "bars": "bars"}[kind]
    items = (body or {}).get(key) if status == 200 else None
    return {"feed": FEEDS[feed], "kind": kind, "sent": iso(sent), "received": iso(got), "http": status,
            "server_date": getattr(api, "server_date", None),
            "ok": status == 200 and isinstance(items, dict), "items": items if isinstance(items, dict) else None}


def one_pass(api: Reader, stocks: list[dict], now_fn: Callable[[], datetime]) -> dict:
    """The reads of one pass. The full tape first (it is what is being measured), then the one-exchange feed under
    its own identifier. Nothing read on one feed is ever written under the other's."""
    symbols = [s["symbol"] for s in stocks]
    candles = candle_symbols(stocks)
    reads = []
    try:
        for feed in (FULL, FREE):
            reads.append(_read(api, "trade", feed, symbols, now_fn))
            reads.append(_read(api, "quote", feed, symbols, now_fn))
        if candles:
            start = (now_fn() - BARS_BACK).astimezone(timezone.utc).isoformat(timespec="seconds")
            reads.append(_read(api, "bars", FULL, candles, now_fn, timeframe="1Min", start=start, limit=1000))
    except Budget:
        reads.append({"feed": None, "kind": "budget", "ok": False, "http": None,
                      "note": f"the minute's {MAX_PER_MINUTE} requests were used: the rest of this pass was not sent"})
    return {"reads": reads}


def candle_symbols(stocks: list[dict]) -> list[str]:
    return [s["symbol"] for s in stocks if any(r["role"].startswith("long") for r in s["roles"])]


def _holds(items: dict | None, symbol: str, minute: datetime) -> bool:
    for b in (items or {}).get(symbol) or []:
        try:
            if datetime.fromisoformat(str(b.get("t")).replace("Z", "+00:00")) == minute:
                return True
        except (AttributeError, ValueError):
            continue
    return False


def between_passes(api: Reader, out, candles: list[str], now_fn: Callable[[], datetime],
                   sleep: Callable[[float], None], pending: dict[str, set], count: list[int]) -> int | None:
    """From one pass to the next (PASS_S): the minute-end looks (version 2, see the module text). Each look is one
    line of the day's file: ``{"look": n, "minute": ..., "symbols": [...], "reads": [one candle read]}``. Returns
    the HTTP status when the full tape was refused for entitlement in a look (the caller stops the capture)."""
    due = now_fn() + timedelta(seconds=PASS_S)
    while True:
        now = now_fn()
        left = (due - now).total_seconds()
        if left <= 0:
            return None
        end = now.replace(second=0, microsecond=0)          # the minute that ended most recently
        since = (now - end).total_seconds()
        if candles and LOOK_FROM_S <= since <= LOOK_FOR_S:
            key = iso(end)
            if key not in pending:
                for old in [k for k in pending if k != key]:
                    del pending[old]
                pending[key] = set(candles)
            want = sorted(pending[key])
            if want:
                minute = end - timedelta(minutes=1)
                try:
                    r = _read(api, "bars", FULL, want, now_fn, timeframe="1Min",
                              start=minute.astimezone(timezone.utc).isoformat(timespec="seconds"), limit=1000)
                except Budget:
                    r = {"feed": None, "kind": "budget", "ok": False, "http": None,
                         "note": f"the minute's {MAX_PER_MINUTE} requests were used: this minute's looks stopped"}
                    pending[key].clear()
                count[0] += 1
                out.write(json.dumps({"look": count[0], "minute": iso(minute), "symbols": want, "reads": [r]},
                                     default=str) + "\n")
                out.flush()
                if r.get("http") in REFUSED:
                    return r["http"]
                if r.get("ok"):
                    pending[key] -= {sym for sym in want if _holds(r.get("items"), sym, minute)}
                sleep(max(0.05, min(LOOK_S, left)))
                continue
        # nothing to look at now: wait for the next pass or the next minute's first look, whichever is first
        wait = LOOK_FROM_S - since if since < LOOK_FROM_S else 60.0 + LOOK_FROM_S - since
        sleep(max(0.05, min(left, wait) if candles else left))


def refused(p: dict) -> int | None:
    """The HTTP status when the FULL tape was refused for entitlement in this pass, else None."""
    return next((r["http"] for r in p["reads"] if r.get("feed") == FEEDS[FULL] and r.get("http") in REFUSED), None)


def failed(p: dict) -> bool:
    """A pass fails when any full-tape read of it did not answer, or when the minute's budget cut the pass short (a
    read that was never sent is not a read that answered). The one-exchange reads do not decide it."""
    full = [r for r in p["reads"] if r.get("feed") == FEEDS[FULL]]
    return not full or any(not r["ok"] for r in full) or any(r.get("kind") == "budget" for r in p["reads"])


def access(api: Reader, now_fn: Callable[[], datetime]) -> dict:
    """The check before anything is captured: one full-tape quote and one full-tape trade request. ``entitled`` is
    True only when both answered 200 with items."""
    a = _read(api, "quote", FULL, ["AAPL"], now_fn)
    b = _read(api, "trade", FULL, ["AAPL"], now_fn)
    return {"entitled": a["ok"] and b["ok"], "quote_http": a["http"], "trade_http": b["http"], "at": a["sent"]}


def run(api: Reader, root: Path = ROOT, db_path: Path = OPS_DB, *, now_fn: Callable[[], datetime] | None = None,
        sleep: Callable[[float], None] = time.sleep, max_passes: int | None = None) -> str:
    """Capture one session. Returns one line saying what happened. Never raises for an ordinary failure."""
    now_fn = now_fn or (lambda: datetime.now(timezone.utc))
    now = now_fn()
    day = now.astimezone(fade.ET).date()
    st = state(root)
    if st != "on":
        return f"feed trial {day}: {st} ({'an OFF file is present' if st == 'off' else 'no ON file'}): no request made"
    cal = default_calendar()
    if not cal.is_session(day):
        return f"feed trial {day}: not a session"
    b = cal.bounds(day)
    if now >= b.rth_close:
        return f"feed trial {day}: the session is over"
    root.mkdir(parents=True, exist_ok=True)
    lock = (root / LOCK_NAME).open("w")                 # held until this function returns; the kernel frees it if we die
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        lock.close()
        return f"feed trial {day}: another capture is already running: this one made no request"
    try:
        return _session(api, root, db_path, day, b, now_fn, sleep, max_passes)
    finally:
        lock.close()


def _session(api: Reader, root: Path, db_path: Path, day: date, b, now_fn: Callable[[], datetime],
             sleep: Callable[[float], None], max_passes: int | None) -> str:
    now = now_fn()
    chk = access(api, now_fn)
    if not chk["entitled"]:
        _status(root, day, {"state": "not entitled", **chk, "passes": 0})
        return (f"feed trial {day}: NOT ENTITLED (full-tape quote HTTP {chk['quote_http']}, trade HTTP "
                f"{chk['trade_http']}): nothing captured; no other feed was read in its place")
    path = root / f"{day}.capture.jsonl"
    n = fails = bad = dropped_max = 0
    pending: dict[str, set] = {}
    looks = [0]
    end = "the pass limit of this run"                  # replaced below by whatever really ended it
    torn = path.exists() and path.stat().st_size > 0 and not path.read_bytes().endswith(b"\n")
    with path.open("a") as out:
        # a restart inside the session appends: a line the earlier run did not finish is closed first
        out.write(("\n" if torn else "") + json.dumps({"v": VERSION, "day": day.isoformat(), "start": iso(now),
                                                       "access": chk, "feeds": FEEDS, "pass_s": PASS_S,
                                                       "look_s": LOOK_S, "look_for_s": LOOK_FOR_S}) + "\n")
        while max_passes is None or n < max_passes:
            now = now_fn()
            if now >= b.rth_close:
                end = "the close"
                break
            if state(root) != "on":
                end = "switched off"
                break
            if now < b.rth_open:
                sleep(min(IDLE_S, max(1.0, (b.rth_open - now).total_seconds())))
                continue
            try:
                stocks, dropped = watched(db_path, now)
            except sqlite3.Error as exc:
                stocks, dropped = [], 0
                log.warning("feed trial: the operations database could not be read (%s)", type(exc).__name__)
            if not stocks:
                sleep(IDLE_S)
                continue
            n += 1
            dropped_max = max(dropped_max, dropped)
            try:
                p = one_pass(api, stocks, now_fn)
            except Exception as exc:  # noqa: BLE001 - a capture: whatever breaks is recorded as a failed pass
                log.exception("feed trial pass failed")
                p = {"reads": [], "error": type(exc).__name__}
            out.write(json.dumps({"pass": n, "at": iso(now), "stocks": stocks, "left_out": dropped, **p},
                                 default=str) + "\n")
            out.flush()
            code = refused(p)
            if code is not None:
                end = f"the full tape was refused (HTTP {code}) during the session: capture stopped, no fallback"
                break
            fails = fails + 1 if failed(p) else 0
            bad += failed(p)
            if fails >= MAX_FAILS:
                end = f"{MAX_FAILS} failed passes in a row"
                switch_off(root, end, now_fn())
                break
            if path.stat().st_size > MAX_DAY_BYTES or shutil.disk_usage(root).free < MIN_FREE_BYTES:
                end = "the day's file or the disk passed its limit"
                switch_off(root, end, now_fn())
                break
            code = between_passes(api, out, candle_symbols(stocks), now_fn, sleep, pending, looks)
            if code is not None:
                end = f"the full tape was refused (HTTP {code}) during the session: capture stopped, no fallback"
                break
    _status(root, day, {"state": "captured", "ended": end, "passes": n, "failed_passes": bad, "looks": looks[0],
                        "most_left_out": dropped_max, "finished": iso(now_fn())})
    return f"feed trial {day}: {n} passes, {bad} failed, most stocks left out in a pass {dropped_max}; ended: {end}"


def report_line(day: date, root: Path = ROOT) -> str | None:
    """The capture's health for the nightly report, or None when the trial is inactive (the default). Counts only."""
    if state(root) == "inactive" and not (root / f"{day}.status.json").exists():
        return None
    head = "feed trial capture (records only; decides nothing)"
    if state(root) == "off":
        try:
            why = (root / OFF_NAME).read_text()[:160].strip()
        except OSError:
            why = ""
        return f"{head}: OFF" + (f" ({why})" if why else "")
    try:
        st = json.loads((root / f"{day}.status.json").read_text())
    except (OSError, ValueError):
        return f"{head}: no record for {day:%m-%d}" if default_calendar().is_session(day) else None
    if st.get("state") == "not entitled":
        return (f"{head}: NOT ENTITLED on {day:%m-%d} (quote HTTP {st.get('quote_http')}, trade HTTP "
                f"{st.get('trade_http')}); nothing captured")
    return (f"{head}: {st.get('passes')} passes on {day:%m-%d}, {st.get('failed_passes')} failed, most stocks left "
            f"out {st.get('most_left_out')}; ended: {st.get('ended')}")


def needs_line(day: date, root: Path = ROOT) -> str | None:
    """The line again when it is something to act on: it switched ITSELF off, it was not entitled, a session has no
    record, a run ended otherwise than at the close, or passes failed. Nothing when the trial is inactive, when a
    person switched it off (their act: the counts line says OFF), or on a clean day. Judged from the record, not
    from the line's wording."""
    line = report_line(day, root)
    if line is None:
        return None
    if state(root) == "off":
        return line if "switched itself off" in line else None
    try:
        st = json.loads((root / f"{day}.status.json").read_text())
    except (OSError, ValueError):
        return line
    clean = st.get("state") == "captured" and st.get("ended") == "the close" and st.get("failed_passes") == 0
    return None if clean else line
