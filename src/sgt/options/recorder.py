"""Options data recorder: feasibility and data quality only (docs/findings/options_arm_plan_2026-12-02.md, Stage 2).

The one decision it serves: is the Stage 1 selection rule operable on every name every session, and is our capture
reliable, so that a later paid month on exchange quotes would give a valid executable comparison from its first day?

What it never does, by construction:
- it sends no order: ``ReadOnly`` has one method, a GET;
- it stores no option price (bid, ask, mid, last, print), on either leg: the free feed's quotes are modified by the
  vendor and two stored prices of one contract a session apart would be one subtraction away from a number that
  reads as an option return (owner: "Do not calculate an 'options edge' from non-executable quotes"). Option quotes
  are reduced to the measures in ``OPTION_FIELDS`` before anything is written, and ``write_once`` refuses any other
  field;
- it touches no book, ledger or registered study, and writes only under its own folder;
- it does not compete with the trading loop for the shared request limit: two requests at the capture second, the
  contract lists before the 15:50 job, the rest after the close; a rate refusal ends the run.

Three short steps a session, each checking the exchange calendar: prepare (20 minutes before the close), capture
(5 minutes before the close), after (20 minutes after it). A file named OFF in the folder stops every step, with no
restart.
"""
from __future__ import annotations

import json
import os
import time
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Callable
from zoneinfo import ZoneInfo

import httpx

from sgt.ops import vendor_budget
from sgt.options import contracts as oc

ET = ZoneInfo("America/New_York")
ROOT = Path("reports/options_recorder")
# = sgt.megacap.live.TICKERS + EXT_TICKERS (a test pins them together; not imported, to keep this package apart)
NAMES = ("AAPL", "AMZN", "GOOGL", "MSFT", "META", "NVDA", "RDDT", "TSLA", "AMD", "AVGO", "COST", "JPM", "LLY", "MA",
         "NFLX", "ORCL", "UNH", "V", "WMT", "XOM", "AAOI")
VERSION = 1
STOCK_FEED, OPTION_FEED = "iex", "indicative"
PREPARE_LEAD, CAPTURE_LEAD, AFTER_LAG = timedelta(minutes=20), timedelta(minutes=5), timedelta(minutes=20)
PREPARE_WINDOW = timedelta(minutes=13)       # prepare may start from 20 to 7 minutes before the close
CAPTURE_WINDOW = timedelta(seconds=45)       # a capture that starts later than this is recorded as missed
MAX_REQUESTS, SPACING_S, TIMEOUT_S, MAX_BYTES, MAX_PAGES = 60, 0.5, 5.0, 5_000_000, 3
LISTS_KEPT_DAYS = 7                          # the contract-list cache is working data, not a record
FIRST_SESSION = date(2026, 12, 3)            # the first session with all three steps scheduled: from here on a step
                                             # that leaves no file is a failure to report, not "still to come"
# The ONLY things kept about an option quote. No price can be rebuilt from them.
OPTION_FIELDS = ("present", "two_sided", "bid_positive", "crossed", "width_pct", "bid_size", "ask_size",
                 "bid_exchange", "ask_exchange", "condition", "age_s")
# What is kept of a contract record. The vendor's record also carries the contract's last close price: not kept.
LIST_FIELDS = ("symbol", "underlying_symbol", "root_symbol", "type", "style", "strike_price", "expiration_date", "size",
               "status", "tradable", "open_interest", "open_interest_date")
PRICE_WORDS = ("price", "px", "bid", "ask", "mid", "last", "close", "bp", "ap", "p", "premium")
NOT_A_PRICE = ("strike_price",)              # a contract's strike is its identity, not a quote


class RateLimited(RuntimeError):
    """The vendor refused a request for rate: the run ends at once (the trading loop shares the limit)."""


class ReadOnly:
    """The recorder's whole access to the vendor: GET, bounded in count, spacing, time and size. No other verb."""

    def __init__(self, trading_url: str, data_url: str, key: str, secret: str, *, sleep: Callable[[float], None] = time.sleep,
                 http: httpx.Client | None = None, spacing: float = SPACING_S) -> None:
        self._base = {"trading": trading_url.rstrip("/"), "data": data_url.rstrip("/")}
        self._http = http or vendor_budget.client(vendor_budget.BACKGROUND, timeout=TIMEOUT_S, headers={"APCA-API-KEY-ID": key, "APCA-API-SECRET-KEY": secret})
        self._sleep, self._spacing, self.requests = sleep, spacing, 0

    def get(self, base: str, path: str, **params: object) -> tuple[int, dict | None]:
        """(HTTP status, parsed object or None). Never raises for an ordinary failure: status 0 means no answer."""
        if self.requests >= MAX_REQUESTS:
            return 0, None
        if self.requests:
            self._sleep(self._spacing)
        self.requests += 1
        try:
            r = self._http.get(self._base[base] + path, params={k: v for k, v in params.items() if v is not None})
        except httpx.HTTPError:
            return 0, None
        if r.status_code == 429:
            raise RateLimited(path)
        if r.status_code != 200 or len(r.content) > MAX_BYTES:
            return r.status_code, None
        try:
            body = r.json()
        except ValueError:
            return r.status_code, None
        return 200, body if isinstance(body, dict) else None

    def close(self) -> None:
        self._http.close()


def client() -> ReadOnly:
    from sgt.config import get_settings
    from sgt.core.secrets import get_secret

    st = get_settings()
    return ReadOnly(st.alpaca_paper_url, st.alpaca_data_url, get_secret("alpaca_key_id"), get_secret("alpaca_secret_key"))


# --- small helpers ------------------------------------------------------------------------------------------------------

def iso(t: datetime) -> str:
    return t.astimezone(timezone.utc).isoformat(timespec="milliseconds")


def parse_time(v: object) -> datetime | None:
    """A vendor time stamp (nanoseconds, trailing Z) as an aware datetime, or None."""
    try:
        s = str(v).replace("Z", "+00:00")
        head, _, frac = s.partition(".")
        if frac:
            digits = "".join(ch for ch in frac.split("+")[0].split("-")[0] if ch.isdigit())[:6]
            s = f"{head}.{digits or '0'}+00:00"
        t = datetime.fromisoformat(s)
        return t if t.tzinfo else t.replace(tzinfo=timezone.utc)
    except (TypeError, ValueError):
        return None


def session_close(day: date) -> datetime | None:
    from sgt.intraday.calendar import default_calendar

    cal = default_calendar()
    return cal.bounds(day).rth_close if cal.is_session(day) else None


def previous_session(day: date) -> date | None:
    from sgt.intraday.calendar import default_calendar

    cal, x = default_calendar(), day - timedelta(days=1)
    for _ in range(10):
        if cal.is_session(x):
            return x
        x -= timedelta(days=1)
    return None


def off(root: Path) -> bool:
    return (root / "OFF").exists()


def check_no_option_price(rec: object, where: str = "") -> None:
    """Raise when ``rec`` carries anything shaped like an option price. Two rules, applied to the whole record:
    an ``option`` object holds only the data-quality measures, as plain values; and no key anywhere is a price
    word, except inside ``underlying`` (the STOCK quote, which the selection rule consumed and which is kept)."""
    if isinstance(rec, dict):
        stock = ".underlying" in where
        for k, v in rec.items():
            key = str(k)
            if where.endswith(".option"):                  # the whitelist is the whole rule here
                if key not in OPTION_FIELDS:
                    raise ValueError(f"option field {key!r} is not a data-quality measure")
                if isinstance(v, (dict, list)):
                    raise ValueError(f"option field {key!r} must be a plain value")
                continue
            if not stock and key not in NOT_A_PRICE and any(w in key.lower().split("_") for w in PRICE_WORDS):
                raise ValueError(f"price field {key!r} at {where or 'top'}")
            check_no_option_price(v, f"{where}.{key}")
    elif isinstance(rec, list):
        for v in rec:
            check_no_option_price(v, where)


def write_once(path: Path, rec: dict) -> bool:
    """Write ``rec`` whole or not at all; False (nothing written) when the file exists: a row is never rewritten.
    Refuses a record that carries anything shaped like an option price (``check_no_option_price``)."""
    check_no_option_price(rec)
    if path.exists():
        return False
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.{os.getpid()}.tmp")     # per process: two runs never share a temp file
    tmp.write_text(json.dumps(rec, separators=(",", ":")))
    os.replace(tmp, path)
    return True


def read(path: Path) -> dict | None:
    try:
        rec = json.loads(path.read_text())
    except (OSError, ValueError):
        return None
    return rec if isinstance(rec, dict) else None


def quality(q: object, received: datetime) -> dict:
    """An option quote reduced to data-quality measures. The prices are read here and dropped here."""
    if not isinstance(q, dict):
        return {"present": False}
    try:
        b, a = float(q.get("bp") or 0), float(q.get("ap") or 0)
    except (TypeError, ValueError):
        return {"present": False}
    two = b > 0 and a > 0
    t = parse_time(q.get("t"))

    def size(v: object) -> int | None:
        try:
            return int(v)                                                # type: ignore[call-overload]
        except (TypeError, ValueError):
            return None
    return {"present": True, "two_sided": two, "bid_positive": b > 0, "crossed": two and a < b,
            "width_pct": round((a - b) / ((a + b) / 2), 4) if two and a >= b else None,
            "bid_size": size(q.get("bs")), "ask_size": size(q.get("as")),
            "bid_exchange": str(q.get("bx"))[:4] if q.get("bx") else None,
            "ask_exchange": str(q.get("ax"))[:4] if q.get("ax") else None,
            "condition": str(q.get("c")).strip()[:4] or None if q.get("c") is not None else None,
            "age_s": round((received - t).total_seconds(), 3) if t else None}


def slim(c: oc.Contract) -> dict:
    return {"symbol": c.symbol, "expiration": c.expiration.isoformat(), "strike": c.strike, "size": c.size,
            "root": c.root, "open_interest": c.open_interest, "open_interest_date": c.open_interest_date}


# --- step 1: the contract lists, before the 15:50 job ---------------------------------------------------------------------

def fetch_list(api: ReadOnly, name: str, day: date) -> tuple[list[dict], bool, int]:
    """(raw contract records, whole list read?, last HTTP status) for ``name``'s calls in the expiration window."""
    out: list[dict] = []
    token = None
    for _ in range(MAX_PAGES):
        status, body = api.get("trading", "/v2/options/contracts", underlying_symbols=name, type="call",
                               expiration_date_gte=(day + timedelta(days=oc.MIN_DAYS)).isoformat(),
                               expiration_date_lte=(day + timedelta(days=oc.MAX_DAYS)).isoformat(),
                               limit=1000, page_token=token)
        if body is None:
            return out, False, status
        rows = body.get("option_contracts")
        if not isinstance(rows, list):
            return out, False, status
        out += [{k: r.get(k) for k in LIST_FIELDS} for r in rows if isinstance(r, dict)]   # the record's prices are dropped
        token = body.get("next_page_token")
        if not token:
            return out, True, status
    return out, False, 200                      # more pages than the bound: not the whole list


def prepare(api: ReadOnly, day: date, now: datetime, root: Path = ROOT) -> str:
    close = session_close(day)
    if close is None or not (close - PREPARE_LEAD <= now < close - PREPARE_LEAD + PREPARE_WINDOW):
        return "not the prepare window"
    path = root / f"{day}.lists.json"
    if path.exists():
        return "lists already read today"
    lists: dict[str, dict] = {}
    try:
        for name in NAMES:
            rows, whole, status = fetch_list(api, name, day)
            lists[name] = {"complete": whole, "status": status, "contracts": rows}
    except RateLimited:
        for name in NAMES:
            lists.setdefault(name, {"complete": False, "status": 429, "contracts": []})
    write_once(path, {"v": VERSION, "day": day.isoformat(), "read_at": iso(now), "requests": api.requests, "lists": lists})
    for old in sorted(root.glob("*.lists.json")):                       # working data: keep a week
        try:
            if (day - date.fromisoformat(old.name[:10])).days > LISTS_KEPT_DAYS:
                old.unlink()
        except (ValueError, OSError):
            pass
    whole_n = sum(1 for v in lists.values() if v["complete"])
    return f"lists read for {whole_n} of {len(NAMES)} names in {api.requests} requests"


# --- step 2: the capture, five minutes before the close -------------------------------------------------------------------

def capture(api: ReadOnly, day: date, now: datetime, root: Path = ROOT, clock: Callable[[], datetime] | None = None) -> str:
    clock = clock or (lambda: datetime.now(timezone.utc))
    close = session_close(day)
    if close is None:
        return "not a session"
    due = close - CAPTURE_LEAD
    path = root / f"{day}.capture.json"
    if path.exists():
        return "already captured today"
    if now < due:
        return "before the capture second"
    late = (now - due).total_seconds()
    base = {"v": VERSION, "day": day.isoformat(), "due": iso(due), "started": iso(now), "start_offset_s": round(late, 3),
            "stock_feed": STOCK_FEED, "option_feed": OPTION_FEED}
    if now >= due + CAPTURE_WINDOW:
        if now < close + timedelta(hours=8):                             # said once, the same day
            write_once(path, {**base, "status": "missed", "rows": [], "exit": []})
        return f"missed: started {late:.0f} s after the capture second"
    lists = (read(root / f"{day}.lists.json") or {}).get("lists") or {}
    prev_day = previous_session(day)
    prev = read(root / f"{prev_day}.capture.json") if prev_day else None
    held = [r["selected"] for r in (prev or {}).get("rows", []) if isinstance(r, dict) and r.get("selected")]
    rows, status_note = [], "ok"
    try:
        s_status, s_body = api.get("data", "/v2/stocks/quotes/latest", symbols=",".join(NAMES), feed=STOCK_FEED)
        s_at = clock()
        quotes = (s_body or {}).get("quotes") if s_body else None
        quotes = quotes if isinstance(quotes, dict) else {}
        for name in NAMES:
            q = quotes.get(name) if isinstance(quotes.get(name), dict) else {}
            mid, why = oc.usable_mid(q.get("bp"), q.get("ap"), parse_time(q.get("t")), s_at)
            row = {"name": name, "underlying": {"bid": q.get("bp"), "ask": q.get("ap"), "bid_size": q.get("bs"),
                                                 "ask_size": q.get("as"), "quoted_at": q.get("t"), "received": iso(s_at),
                                                 "feed": STOCK_FEED, "http": s_status, "mid": mid, "not_usable": why},
                   "selected": None, "outcome": oc.NO_QUOTE, "non_standard": 0, "option": None}
            lst = lists.get(name) if isinstance(lists.get(name), dict) else None
            parsed = [c for c in (oc.parse(r) for r in (lst or {}).get("contracts", [])) if c is not None]
            row["non_standard"] = sum(1 for c in parsed if not c.standard)
            if mid is not None:
                if not lst or not lst.get("complete"):
                    row["outcome"] = oc.NO_LIST
                else:
                    pick, outcome = oc.select([c for c in parsed if c.underlying == name], day, mid)
                    row["outcome"], row["selected"] = outcome, slim(pick) if pick else None
            rows.append(row)
        want = [r["selected"]["symbol"] for r in rows if r["selected"]] + [h["symbol"] for h in held if h.get("symbol")]
        o_quotes: dict = {}
        o_status, o_at = None, clock()
        if want:
            o_status, o_body = api.get("data", "/v1beta1/options/quotes/latest", symbols=",".join(sorted(set(want))[:100]),
                                       feed=OPTION_FEED)
            o_at = clock()
            got = (o_body or {}).get("quotes") if o_body else None
            o_quotes = got if isinstance(got, dict) else {}
        for r in rows:
            if r["selected"]:
                r["option"] = quality(o_quotes.get(r["selected"]["symbol"]), o_at)
                r["option_received"], r["option_http"] = iso(o_at), o_status
        exits = [{"name": h.get("root"), "contract": h, "from_day": prev_day.isoformat() if prev_day else None,
                  "option": quality(o_quotes.get(h.get("symbol")), o_at), "option_received": iso(o_at),
                  "option_http": o_status} for h in held if h.get("symbol")]
    except RateLimited:
        status_note, exits = "rate limited: run ended", []
    write_once(path, {**base, "status": status_note, "finished": iso(clock()), "requests": api.requests,
                      "previous_day": prev_day.isoformat() if prev_day else None, "rows": rows, "exit": exits})
    return f"captured {len(rows)} names, {sum(1 for r in rows if r['selected'])} selected, {len(exits)} exit legs, {status_note}"


# --- step 3: after the close ----------------------------------------------------------------------------------------------

def after(api: ReadOnly, day: date, now: datetime, root: Path = ROOT, clock: Callable[[], datetime] | None = None) -> str:
    clock = clock or (lambda: datetime.now(timezone.utc))
    close = session_close(day)
    if close is None or now < close + AFTER_LAG:
        return "not after the close yet"
    path = root / f"{day}.after.json"
    if path.exists():
        return "already done today"
    cap = read(root / f"{day}.capture.json")
    if not cap or cap.get("status") == "missed":
        return "no capture to follow up"
    todo = [("entry", r["selected"]) for r in cap.get("rows", []) if isinstance(r, dict) and r.get("selected")] + \
           [("exit", e["contract"]) for e in cap.get("exit", []) if isinstance(e, dict) and e.get("contract")]
    checks, note = [], "ok"
    try:
        for leg, c in todo:
            status, body = api.get("trading", f"/v2/options/contracts/{c['symbol']}")
            now_c = oc.parse(body) if body else None
            same = bool(now_c and now_c.standard and now_c.symbol == c["symbol"] and now_c.strike == c["strike"]
                        and now_c.size == c["size"] and now_c.root == c["root"]
                        and now_c.expiration.isoformat() == c["expiration"])
            checks.append({"leg": leg, "symbol": c["symbol"], "http": status, "listed": now_c is not None, "unchanged": same})
        symbols = sorted({c["symbol"] for _, c in todo})[:100]
        prints: dict = {}
        if symbols:
            status, body = api.get("data", "/v1beta1/options/trades", symbols=",".join(symbols), limit=1000,
                                   start=iso(close - timedelta(minutes=10)), end=iso(close))
            got_at = clock()
            trades = (body or {}).get("trades") if body else None
            for sym in symbols:
                ts = [t for t in (parse_time(x.get("t")) for x in (trades or {}).get(sym, []) if isinstance(x, dict)) if t]
                prints[sym] = {"http": status, "count": len(ts), "more_pages": bool((body or {}).get("next_page_token")),
                               "newest_age_s": round((got_at - max(ts)).total_seconds(), 1) if ts else None}
    except RateLimited:
        note, prints = "rate limited: run ended", {}
    write_once(path, {"v": VERSION, "day": day.isoformat(), "started": iso(now), "status": note, "requests": api.requests,
                      "contracts": checks, "prints": prints})
    return f"{len(checks)} contract records re-read, {sum(1 for c in checks if c['unchanged'])} unchanged, {note}"


# --- the one line in the nightly report (counts only) ---------------------------------------------------------------------

def report_line(day: date, root: Path = ROOT) -> str | None:
    """Counts for the nightly report, or None when the recorder has never run here. No dollars, no prices."""
    if not root.is_dir():
        return None
    head = "options recorder (data quality only, no prices)"
    if off(root):
        return f"{head}: OFF"
    cap = read(root / f"{day}.capture.json")
    if session_close(day) is None:
        return None
    if not cap:
        if day < FIRST_SESSION and not any(root.glob("*.capture.json")):   # before its first scheduled session
            return None
        return f"{head}: no capture today"
    if cap.get("status") == "missed":
        return f"{head}: capture missed (started {cap.get('start_offset_s')} s late)"
    rows = [r for r in cap.get("rows", []) if isinstance(r, dict)]
    usable = [r for r in rows if r.get("underlying", {}).get("mid") is not None]
    picked = [r for r in rows if r.get("selected")]
    two = sum(1 for r in picked if (r.get("option") or {}).get("two_sided"))
    exits = [e for e in cap.get("exit", []) if isinstance(e, dict)]
    why: dict[str, int] = {}
    for r in usable:
        if not r.get("selected"):
            why[str(r.get("outcome"))] = why.get(str(r.get("outcome")), 0) + 1
    line = (f"{head}: {len(rows)} of {len(NAMES)} names read {cap.get('start_offset_s')} s after the capture second; "
            f"underlying quote usable {len(usable)}; contract selected {len(picked)}; option quote two-sided {two}; "
            f"exit legs read {sum(1 for e in exits if (e.get('option') or {}).get('present'))} of {len(exits)}")
    if why:
        line += "; not selected: " + ", ".join(f"{k} {n}" for k, n in sorted(why.items()))
    if cap.get("status") != "ok":
        line += f"; {cap.get('status')}"
    return line



def problem_line(day: date, now: datetime, root: Path = ROOT) -> str | None:
    """What is wrong with ``day``'s recording MECHANICS, for the nightly report's "needs you" block, or None when
    every step that should have run by ``now`` left its file and the files are usable (2026-12-03, owner: "verify the
    first scheduled capture promptly ... do not wait 20 sessions to discover broken selection or missing records").
    Mechanics only: files present, how many names had a usable quote, a selected contract, a two-sided option quote.
    No price, no value, nothing the registered read after 20 sessions is about. Silent when the recorder is OFF (the
    counts line says OFF) and before the first scheduled session."""
    close = session_close(day)
    if close is None or day < FIRST_SESSION or not root.is_dir() or off(root):
        return None
    found: list[str] = []
    lists = read(root / f"{day}.lists.json") if now >= close - PREPARE_LEAD + PREPARE_WINDOW else {"skip": True}
    if lists is None:
        found.append("no contract lists were read (the step 20 minutes before the close left no file)")
    elif not lists.get("skip"):
        part = sum(1 for v in (lists.get("lists") or {}).values() if not (isinstance(v, dict) and v.get("complete")))
        if part:
            found.append(f"contract lists incomplete for {part} of {len(NAMES)} names")
    if now >= close:
        cap = read(root / f"{day}.capture.json")
        if cap is None:
            found.append("no capture (the step 5 minutes before the close left no file)")
        elif cap.get("status") == "missed":
            found.append(f"capture missed (started {cap.get('start_offset_s')} s late)")
        else:
            rows = [r for r in cap.get("rows", []) if isinstance(r, dict)]
            usable = [r for r in rows if (r.get("underlying") or {}).get("mid") is not None]
            picked = [r for r in rows if r.get("selected")]
            two = sum(1 for r in picked if (r.get("option") or {}).get("two_sided"))
            if cap.get("status") != "ok":
                found.append(f"capture ended early ({cap.get('status')})")
            if len(rows) < len(NAMES):
                found.append(f"only {len(rows)} of {len(NAMES)} names in the capture")
            if usable and not picked:
                found.append(f"no contract selected for any of the {len(usable)} names with a usable quote")
            if picked and not two:
                found.append(f"none of the {len(picked)} selected contracts had a two-sided option quote")
    if now >= close + timedelta(minutes=30) and read(root / f"{day}.after.json") is None:
        found.append("the after-close step left no file")
    return f"options recorder {day:%m-%d} (mechanics): " + "; ".join(found) if found else None

