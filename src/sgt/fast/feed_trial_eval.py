"""Evaluator of the full-tape trial (`feed-trial-eval-v2`): the capture's records against the measures fixed before
any data (docs/findings/proposal_realtime_feed_shadow_2026-11-27.md, section 5, M1 to M10, and its amendment of
2026-12-04, M11).

Owner 2026-12-10: "Build the trial evaluator against the existing fixed measures. Test it with synthetic captures
and available delayed data. Handle missing observations, insufficient samples, partial sessions, and revisions
explicitly. Do not alter thresholds after seeing results."

What it reads: ``reports/feed_trial/<day>.capture.jsonl`` and ``<day>.status.json`` (``sgt.fast.feed_trial``), and,
through two readers handed in by the caller, the official record after the fact (finished candles and prints) and
the live book's own rows. It reads no trade result and decides nothing: no book, text, total or registered figure
reads what it writes.

How each thing the owner named is handled:
- THRESHOLDS are the constants below, copied from the proposal. A test pins every one of them. The evaluator has no
  parameter that moves one, and it never derives one from the records it is reading.
- MISSING OBSERVATIONS are counted and named per measure (``missing``): a minute nobody was watching, a look whose
  request failed, an official record that could not be read. A measure whose inputs were not supplied is
  ``not computable`` with the input named: never a pass and never a zero.
- INSUFFICIENT SAMPLES: a per-alert measure with no failure in n events bounds the failure rate at about 3 / n
  (amendment, point 4). It is ``not demonstrated`` while that bound is above what its criterion allows; the
  criterion's number is not changed to fit the sample, and a small clean sample is not a pass.
- PARTIAL SESSIONS (started after the open, ended before the close, restarted, not entitled) are listed with the
  reason and do not count toward the ten full sessions. No measure but the health counters (M9, M10) is read before
  ten full sessions exist; ``rehearsal=True`` reads them anyway and labels the whole report a rehearsal.
- REVISIONS: the vendor recalculates a minute's candle after it is first sent. A candle whose values changed between
  two looks is counted (M4, ``revised``); M2 times the first look that held the candle, M4 compares its last version.

Every status is one of: ``pass``, ``fail``, ``reported`` (no pass / fail line exists for it), ``not demonstrated``,
``not decidable``, ``not computable``, ``not read`` (the trial is not complete).
"""
from __future__ import annotations

import json
import math
import re
from collections import Counter
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path
from typing import Callable, Protocol

VERSION = "feed-trial-eval-v2 2026-12-10"
FULL_ID, FREE_ID = "sip-v1", "iex-v0"
# ---- the fixed criteria (proposal section 5 and amendment; pinned by tests/fast/test_feed_trial_eval.py) -------------
SESSIONS_MIN, SESSIONS_MAX, ALERTS_MIN = 10, 20, 40
PASS_S = 15.0                                   # the long book's pass; "one pass" in M2, M6, M11
M2_WITHIN_S, M2_SHARE = 15.0, 0.995             # structural
M2_TIGHT_S, M2_TIGHT_SHARE = 5.0, 0.95          # provisional: reported, not a pass / fail line
CLOCK_TOL_S = 2.0                               # a validity check of the receipt clock (not a measure's threshold)
M3_MISSING_SHARE = 0.005
M5_AGREE_SHARE = 0.95
M6_LONG_S, M6_SHORT_S, M6_SHARE = 17.0, 12.0, 0.95      # one pass plus 2 s; structural
M6_NONE_LATER_S = 60.0                          # provisional
M7_QUOTE_OLD_S, M7_TAPE_RECENT_S, M7_NO_TRADE_S, M7_SHARE = 2.0, 10.0, 90.0, 0.99     # provisional: reported
M9_FAILED_RUN = 2
M10_PEAK_SHARE, M10_PASS_SLOWER = 0.25, 0.10
ENTRY_WINDOW = timedelta(minutes=5)
MINUTE = timedelta(minutes=1)
REFUSED = (401, 403)
LIST_MAX = 25                                   # cases listed per measure (every case is counted)
# trade conditions that never set a candle's open, high, low or close (``sgt.decision.intrabar``; odd lot = "I")
try:
    from sgt.decision.intrabar import EXCLUDED_CONDITIONS as NOT_PRICE_SETTING
except Exception:  # pragma: no cover - the list is part of the repository
    NOT_PRICE_SETTING = frozenset("IWCNR47QO6MUZPHV")


class Official(Protocol):
    """The official record after the fact. Each method returns None when it could not be read (never a guess)."""
    def bars(self, symbol: str, day: date) -> "list[dict] | None": ...          # finished one-minute candles: t o h l c
    def trades(self, symbol: str, start: datetime, end: datetime) -> "list[dict] | None": ...    # t p s c


class Live(Protocol):
    """The live book's own rows of a session (read-only)."""
    def longs(self, day: date) -> "dict[int, dict] | None": ...   # fade id -> {"kind", "fill_minute", "exit"} or {}


_STAMP = re.compile(r"^(\d{4}-\d\d-\d\dT\d\d:\d\d(?::\d\d)?)(?:\.(\d+))?(Z|[+-]\d\d:?\d\d)?$")


def _t(x) -> datetime | None:
    """A vendor or capture time stamp as an aware UTC datetime; None when it is not one, or carries no zone. The
    vendor stamps nanoseconds: the digits past microseconds are dropped (never rounded up into the next second)."""
    if isinstance(x, datetime):
        return x.astimezone(timezone.utc) if x.tzinfo else None
    m = _STAMP.match(x.strip()) if isinstance(x, str) else None
    if m is None or m.group(3) is None:
        return None
    zone = "+00:00" if m.group(3) == "Z" else m.group(3)
    try:
        d = datetime.fromisoformat(m.group(1) + (f".{m.group(2)[:6]}" if m.group(2) else "") + zone)
    except ValueError:
        return None
    return d.astimezone(timezone.utc)


def _num(x) -> float | None:
    try:
        v = float(x)
    except (TypeError, ValueError):
        return None
    return v if math.isfinite(v) else None


def bound95(n: int) -> float | None:
    """With no failure in n events, the failure rate is under about 3 / n at 95% confidence (None for n = 0)."""
    return None if n <= 0 else min(1.0, 3.0 / n)


@dataclass
class Session:
    day: date
    headers: list[dict] = field(default_factory=list)
    passes: list[dict] = field(default_factory=list)
    status: dict = field(default_factory=dict)
    torn: int = 0                                  # lines that could not be read (a torn write is counted, not hidden)
    problem: str | None = None                     # why this session is not a full one (None = full)
    looks: list[dict] = field(default_factory=list)  # capture v2: the minute-end candle looks between two passes


def load(root: Path, day: date) -> Session:
    s = Session(day)
    p = Path(root) / f"{day}.capture.jsonl"
    if p.exists():
        for line in p.read_text(errors="replace").splitlines():
            if not line.strip():
                continue
            try:
                rec = json.loads(line)
            except ValueError:
                s.torn += 1
                continue
            if not isinstance(rec, dict):
                s.torn += 1
            elif "pass" in rec and isinstance(rec.get("reads"), list):
                s.passes.append(rec)
            elif "look" in rec and isinstance(rec.get("reads"), list):
                s.looks.append(rec)
            elif "start" in rec:
                s.headers.append(rec)
    st = Path(root) / f"{day}.status.json"
    if st.exists():
        try:
            got = json.loads(st.read_text())
            s.status = got if isinstance(got, dict) else {}
        except ValueError:
            s.torn += 1
    return s


def sessions(root: Path) -> list[Session]:
    days = sorted({date.fromisoformat(p.name[:10]) for p in Path(root).glob("????-??-??.*")
                   if p.name[:10].count("-") == 2})
    return [load(root, d) for d in days]


def judge(s: Session, bounds: Callable[[date], "tuple[datetime, datetime] | None"]) -> Session:
    """Mark a session full or partial, with the reason (``problem``). ``bounds(day)`` -> (open, close) or None."""
    b = bounds(s.day)
    if s.status.get("state") == "not entitled":
        s.problem = "not entitled: nothing captured"
    elif not s.headers:
        s.problem = "no capture file, or no header in it"
    elif b is None:
        s.problem = "no session on this date by the exchange calendar"
    else:
        start = min((_t(h.get("start")) for h in s.headers if _t(h.get("start"))), default=None)
        ended = str(s.status.get("ended") or "")
        if start is None:
            s.problem = "the capture's start time cannot be read"
        elif start > b[0]:
            s.problem = f"started after the open ({start:%H:%M:%S} UTC)"
        elif ended != "the close":
            s.problem = f"did not run to the close ({ended or 'no end recorded'})"
        elif len(s.headers) > 1:
            s.problem = f"restarted inside the session ({len(s.headers)} starts)"
        elif s.torn:
            s.problem = f"{s.torn} unreadable line(s)"
        else:
            s.problem = None
    return s


# ---- small readers of a pass ----------------------------------------------------------------------------------------

def _reads(p: dict, feed: str, kind: str) -> list[dict]:
    return [r for r in p.get("reads") or [] if isinstance(r, dict) and r.get("feed") == feed and r.get("kind") == kind]


def _item(p: dict, feed: str, kind: str, symbol: str) -> tuple[dict | None, datetime | None]:
    """(the item of ``symbol`` in this pass's read of ``kind`` on ``feed``, when the answer arrived)."""
    for r in _reads(p, feed, kind):
        items = r.get("items") if r.get("ok") else None
        if isinstance(items, dict) and isinstance(items.get(symbol), (dict, list)):
            return items[symbol], _t(r.get("received"))
    return None, None


def _roles(p: dict, prefix: str) -> list[tuple[str, dict]]:
    return [(s["symbol"], r) for s in p.get("stocks") or [] if isinstance(s, dict)
            for r in s.get("roles") or [] if isinstance(r, dict) and str(r.get("role", "")).startswith(prefix)]


def _result(name: str, status: str, **kw) -> dict:
    return {"measure": name, "status": status, **kw}


def _share(a: int, b: int) -> float | None:
    return None if b <= 0 else a / b


# ---- M1 -------------------------------------------------------------------------------------------------------------

def m1(ss: list[Session]) -> dict:
    probes = refused = malformed = 0
    not_entitled = []
    for s in ss:
        for h in s.headers:
            probes += 1
            if not (h.get("access") or {}).get("entitled"):
                not_entitled.append(s.day.isoformat())
        if s.status.get("state") == "not entitled" and s.day.isoformat() not in not_entitled:
            not_entitled.append(s.day.isoformat())
        for p in s.passes:
            for r in p.get("reads") or []:
                if r.get("feed") != FULL_ID:
                    continue
                probes += 1
                if r.get("http") in REFUSED:
                    refused += 1
                elif r.get("ok"):
                    for v in (r.get("items") or {}).values():
                        rows = v if isinstance(v, list) else [v]
                        need = {"trade": ("t", "p"), "quote": ("t", "bp", "ap"), "bars": ("t", "o", "h", "l", "c")}[r["kind"]]
                        if any(not isinstance(x, dict) or _t(x.get("t")) is None
                               or any(_num(x.get(k)) is None for k in need[1:]) for x in rows):
                            malformed += 1
    if not probes:
        return _result("M1", "not computable", missing="no capture record", n=0)
    bad = refused or malformed or not_entitled
    return _result("M1", "fail" if bad else "pass", n=probes, refused=refused, malformed=malformed,
                   not_entitled=sorted(set(not_entitled)),
                   criterion="every probe answers 200 with the expected fields; one refusal for entitlement fails")


# ---- M2, and the candles every later measure uses -------------------------------------------------------------------

def _candles(s: Session) -> dict:
    """Per symbol: the looks at its candles, in the order they were received.
    {"looks": [(sent, received, {minute: bar})], "failed": n}. A pass's candle read is a look; so is each
    minute-end look of capture v2 (for the symbols that look asked for)."""
    out: dict[str, dict] = {}

    def add(want, r) -> None:
        got_at = _t(r.get("received"))
        if got_at is None:
            return
        sent = _t(r.get("sent")) or got_at
        items = r.get("items") if r.get("ok") else None
        for sym in want:
            d = out.setdefault(sym, {"looks": [], "failed": 0})
            if not isinstance(items, dict):
                d["failed"] += 1                            # a look whose request failed shows nothing: counted
                continue
            bars = {}
            for b in items.get(sym) or []:
                m = _t(b.get("t")) if isinstance(b, dict) else None
                if m is not None:
                    bars[m] = b
            d["looks"].append((sent, got_at, bars))
    for p in s.passes:
        want = {sym for sym, _ in _roles(p, "long")}
        for r in _reads(p, FULL_ID, "bars"):
            add(want, r)
    for lk in s.looks:
        want = {str(x) for x in lk.get("symbols") or []}
        for r in lk.get("reads") or []:
            if isinstance(r, dict) and r.get("kind") in ("bars", "budget"):
                add(want, r)
    for d in out.values():
        d["looks"].sort(key=lambda x: x[1])
    return out


def clock_check(ss: list[Session]) -> dict:
    """The clock the receipt times are read from, against the vendor's own ``Date`` header (whole seconds) on the
    same answers: ``received - Date`` lies in [0, 1 s + the answer's travel] when the two clocks agree."""
    lo = hi = None
    n = 0
    for s in ss:
        for rec in list(s.passes) + list(s.looks):
            for r in rec.get("reads") or []:
                if not isinstance(r, dict) or not r.get("server_date"):
                    continue
                got = _t(r.get("received"))
                try:
                    srv = parsedate_to_datetime(str(r["server_date"]))
                except (TypeError, ValueError):
                    continue
                if got is None or srv is None:
                    continue
                if srv.tzinfo is None:
                    srv = srv.replace(tzinfo=timezone.utc)
                d = (got - srv).total_seconds()
                lo, hi, n = d if lo is None else min(lo, d), d if hi is None else max(hi, d), n + 1
    if not n:
        return {"checked": 0, "ok": None, "note": "no answer carried the vendor's Date header: the clock is not checked"}
    ok = lo >= -CLOCK_TOL_S and hi <= 1.0 + CLOCK_TOL_S
    return {"checked": n, "ok": ok, "received_minus_vendor_date_s": [round(lo, 2), round(hi, 2)],
            "tolerance": f"inside [-{CLOCK_TOL_S:g}, {1 + CLOCK_TOL_S:g}] s"}


def m2(ss: list[Session]) -> dict:
    within = later = straddle = tight = n = 0
    unwatched = failed = 0
    worst, widths = [], []
    for s in ss:
        for sym, d in _candles(s).items():
            failed += d["failed"]
            looks = d["looks"]
            if not looks:
                continue
            first_look = looks[0][1]
            seen: set = set()
            for i, (_sent, at, bars) in enumerate(looks):
                for m in bars:
                    if m in seen:
                        continue
                    seen.add(m)
                    end = m + MINUTE
                    if end <= first_look:                   # closed before anybody looked: delivery not observable
                        unwatched += 1
                        continue
                    if at < end:                            # a candle sent before its minute ended: not a closed one
                        seen.discard(m)
                        continue
                    upper = (at - end).total_seconds()
                    # the look before, SENT after the minute's end, did not hold it: the candle was not there when
                    # that request left, which is the latest moment that look can vouch for
                    before = [snt for snt, _got, _ in looks[:i] if snt >= end]
                    lower = (before[-1] - end).total_seconds() if before else 0.0
                    n += 1
                    widths.append(upper - lower)
                    tight += upper <= M2_TIGHT_S
                    if upper <= M2_WITHIN_S:
                        within += 1
                    elif lower > M2_WITHIN_S:
                        later += 1
                        worst.append({"symbol": sym, "minute": m.isoformat(), "held_after_s": [round(lower, 1), round(upper, 1)]})
                    else:
                        straddle += 1
    clock = clock_check(ss)
    if not n:
        return _result("M2", "not computable", n=0, clock=clock, missing=f"no closed candle was first seen while watched "
                       f"({unwatched} closed before the first look, {failed} failed looks)")
    status = ("pass" if within / n >= M2_SHARE else "fail" if later / n > 1 - M2_SHARE else "not decidable")
    why = "'not decidable': too many candles were first held in an interval that contains the bound"
    if clock.get("ok") is False:
        # the receipt times cannot be placed against the minute's end: no count above proves anything either way
        status, why = "not decidable", ("'not decidable': the clock the receipt times are read from disagrees with the "
                                        "vendor's by more than the tolerance")
    widths.sort()
    return _result("M2", status, n=n, within=within, proved_later=later, interval_straddles=straddle,
                   share_within=round(within / n, 4), tight_share_reported=round(tight / n, 4),
                   interval_width_s={"median": round(widths[len(widths) // 2], 2), "widest": round(widths[-1], 2)},
                   clock=clock,
                   missing={"closed before the first look": unwatched, "failed looks": failed},
                   cases=worst[:LIST_MAX],
                   criterion=f"at least {M2_SHARE:.1%} held within {M2_WITHIN_S:.0f} s of the minute's end (structural); "
                             f"{M2_TIGHT_S:.0f} s at {M2_TIGHT_SHARE:.0%} is provisional and only reported",
                   note=why)


# ---- M3 and M4 ------------------------------------------------------------------------------------------------------

def bar_setting(trades: list[dict]) -> list[dict]:
    """The prints that set a VENDOR MINUTE CANDLE's prices, by the vendor's own documented table per tape
    (``print_rules.vendor_bar``, 2026-12-10): where a candle is compared with its prints, this is the rule the candle
    was built by. (The 2026-12-09 check used ``price_setting`` and found one open in 205 differing: an opening
    cross, which that list excludes and the vendor's candle, and both tape plans, include.)"""
    from sgt.fast import print_rules

    out = []
    for t in trades or []:
        if not isinstance(t, dict):
            continue
        p, sz = _num(t.get("p")), _num(t.get("s"))
        if p is None or sz is None or p <= 0 or sz <= 0 or not print_rules.vendor_bar(t.get("z"), t.get("c")):
            continue
        out.append(t)
    return out


def price_setting(trades: list[dict]) -> list[dict]:
    """The prints that set a candle's prices: a positive price and size, and no condition of NOT_PRICE_SETTING."""
    out = []
    for t in trades or []:
        if not isinstance(t, dict):
            continue
        p, sz = _num(t.get("p")), _num(t.get("s"))
        if p is None or sz is None or p <= 0 or sz <= 0 or set(t.get("c") or []) & NOT_PRICE_SETTING:
            continue
        out.append(t)
    return out


def adjudicate(live: dict | None, finished: dict | None, trades: list[dict] | None) -> str:
    """Which record a minute's prints support, on existence and range (high, low): "agree", "live wrong",
    "finished record wrong", "rule difference" (neither matches the price-setting prints), or "unadjudicated" (the
    prints could not be read)."""
    rng = lambda b: None if b is None else (_num(b.get("h")), _num(b.get("l")))     # noqa: E731
    a, b = rng(live), rng(finished)
    if a == b:
        return "agree"
    if trades is None:
        return "unadjudicated"
    ps = bar_setting(trades)
    truth = (max(float(t["p"]) for t in ps), min(float(t["p"]) for t in ps)) if ps else None
    if truth == b:
        return "live wrong"
    if truth == a:
        return "finished record wrong"
    return "rule difference"


def _watched_minutes(d: dict) -> list[datetime]:
    """The full minutes inside a symbol's watch: ended after its first look, and at or before its last look."""
    looks = [got for _, got, _ in d["looks"]]
    if len(looks) < 2:
        return []
    m = looks[0].replace(second=0, microsecond=0)
    out = []
    while m + MINUTE <= looks[-1]:
        if m + MINUTE > looks[0]:
            out.append(m)
        m += MINUTE
    return out


def m3_m4(ss: list[Session], official: Official | None) -> tuple[dict, dict]:
    if official is None:
        miss = "the official record (finished candles and prints) was not supplied"
        return _result("M3", "not computable", missing=miss), _result("M4", "not computable", missing=miss)
    no_trade = not_candle = missing = traded = unread = 0
    verdicts: Counter = Counter()
    revised = compared = 0
    cases3, cases4 = [], []
    for s in ss:
        for sym, d in _candles(s).items():
            fin_rows = official.bars(sym, s.day)
            fin = None if fin_rows is None else {_t(b.get("t")): b for b in fin_rows if isinstance(b, dict)}
            first: dict = {}
            last: dict = {}
            for _, _, bars in d["looks"]:
                for m, b in bars.items():
                    first.setdefault(m, b)
                    last[m] = b
            for m in _watched_minutes(d):
                if fin is None:
                    unread += 1
                    continue
                live, done = last.get(m), fin.get(m)
                prints = official.trades(sym, m, m + MINUTE) if (live is None or done is None or
                                                                 adjudicate(live, done, None) != "agree") else []
                if live is not None and first.get(m) is not None and any(
                        _num(first[m].get(k)) != _num(live.get(k)) for k in ("o", "h", "l", "c")):
                    revised += 1
                if live is None:
                    if prints is None:
                        unread += 1
                        continue
                    ps = bar_setting(prints)
                    if done is None and not prints:
                        no_trade += 1
                    elif done is None and not ps:
                        not_candle += 1
                        cases3.append({"symbol": sym, "minute": m.isoformat(), "class": "prints that form no candle",
                                       "conditions": sorted({c for t in prints for c in (t.get("c") or [])})})
                    else:
                        missing += 1
                        traded += 1
                        cases3.append({"symbol": sym, "minute": m.isoformat(), "class": "missing data"})
                    continue
                traded += 1
                compared += 1
                v = adjudicate(live, done, prints)
                verdicts[v] += 1
                if v != "agree":
                    cases4.append({"symbol": sym, "minute": m.isoformat(), "verdict": v})
    if not traded and not no_trade and not not_candle:
        why = f"no watched minute could be classified ({unread} without an official record)"
        return _result("M3", "not computable", missing=why), _result("M4", "not computable", missing=why)
    share = _share(missing, traded)
    r3 = _result("M3", "not computable" if share is None else "pass" if share <= M3_MISSING_SHARE else "fail",
                 n=traded, missing_data=missing, share_missing=None if share is None else round(share, 4),
                 verified_no_trade=no_trade, prints_that_form_no_candle=not_candle,
                 missing={"minutes without an official record": unread}, cases=cases3[:LIST_MAX],
                 criterion=f"missing data at most {M3_MISSING_SHARE:.1%} of watched traded minutes, every case listed")
    r4 = _result("M4", "reported", n=compared, verdicts=dict(verdicts), revised_between_looks=revised,
                 cases=cases4[:LIST_MAX], missing={"minutes without an official record": unread},
                 criterion="report with the adjudication; a 'finished record wrong' corrects nothing by itself")
    return r3, r4


# ---- M5 -------------------------------------------------------------------------------------------------------------

Decide = Callable[[list, dict], "tuple | None"]      # (candles, alert row) -> (kind, fill minute, exit reason) or None


def book_decide(bars: list[dict], row: dict) -> tuple | None:
    """What the long book's own functions give on a set of candles: (setup kind, fill minute, exit reason), or None
    when no setup fills. The same code the live book runs (``long_book.first_fill``), never a copy."""
    import pandas as pd

    from sgt.fast import long_book

    if not bars:
        return None
    f = pd.DataFrame([{"ts": pd.Timestamp(_t(b["t"])), "open": float(b["o"]), "high": float(b["h"]),
                       "low": float(b["l"]), "close": float(b["c"]), "volume": float(b.get("v") or 0)} for b in bars])
    f = f.sort_values("ts").reset_index(drop=True)
    got = long_book.first_fill(f, row, f.ts.iloc[-1])
    if got is None:
        return None
    s, t = got
    return s.kind, pd.Timestamp(t.entry_ts).floor("min").isoformat(), t.reason


def m5(ss: list[Session], official: Official | None, live: Live | None, decide: Decide = book_decide) -> dict:
    if official is None or live is None:
        return _result("M5", "not computable", missing="needs the official candles and the live book's own rows")
    n = full_ok = free_ok = unread = 0
    cases = []
    for s in ss:
        rows = live.longs(s.day)
        candles = _candles(s)
        alerts: dict[int, dict] = {}
        for p in s.passes:
            for sym, r in _roles(p, "long watch"):
                alerts.setdefault(int(r["id"]), {"id": int(r["id"]), "symbol": sym, "session": s.day.isoformat(),
                                                 "posted_at": r.get("posted")})
        for fid, row in alerts.items():
            fin = official.bars(row["symbol"], s.day)
            if fin is None or rows is None or fid not in rows:
                unread += 1                                   # still being watched at the close, or a record unread
                continue
            last: dict = {}
            for _, _, bars in candles.get(row["symbol"], {"looks": []})["looks"]:
                last.update(bars)
            try:
                truth = decide(fin, row)
                on_full = decide([last[m] for m in sorted(last)], row)
            except Exception as exc:  # noqa: BLE001 - one alert's failure is counted, never the whole measure
                unread += 1
                cases.append({"alert": fid, "symbol": row["symbol"], "error": type(exc).__name__})
                continue
            lv = rows[fid]
            on_free = (lv.get("kind"), lv.get("fill_minute"), lv.get("exit")) if lv.get("kind") else None
            n += 1
            full_ok += on_full == truth
            free_ok += on_free == truth
            if on_full != truth:
                cases.append({"alert": fid, "symbol": row["symbol"], "full tape": on_full, "official": truth, "free feed": on_free})
    if not n:
        return _result("M5", "not computable", n=0, missing=f"no alert could be compared ({unread} without a record)")
    share = full_ok / n
    b = bound95(n)
    if share < M5_AGREE_SHARE or full_ok <= free_ok:
        status = "fail"
    elif full_ok == n and b is not None and b > 1 - M5_AGREE_SHARE:
        status = "not demonstrated"
    else:
        status = "pass"
    return _result("M5", status, n=n, full_tape_agrees=full_ok, free_feed_agrees=free_ok, share=round(share, 4),
                   bound_if_no_failure=None if b is None else round(b, 3), missing={"alerts without a record": unread},
                   cases=cases[:LIST_MAX],
                   criterion=f"the full-tape candles agree with the official record in at least {M5_AGREE_SHARE:.0%} of "
                             "compared alerts AND in more of them than the free feed (paired)")


# ---- M6 -------------------------------------------------------------------------------------------------------------

def m6(ss: list[Session], official: Official | None) -> dict:
    if official is None:
        return _result("M6", "not computable", missing="needs the official prints")
    by: dict[str, list] = {"short": [], "long": []}
    free: dict[str, list] = {"short": [], "long": []}
    unread = never = 0
    cases = []
    for s in ss:
        trades: dict[tuple, dict] = {}
        for p in s.passes:
            for prefix in ("short open", "long open"):
                for sym, r in _roles(p, prefix):
                    k = (prefix.split()[0], int(r["id"]))
                    d = trades.setdefault(k, {"symbol": sym, "stop": _num(r.get("stop")), "since": _t(r.get("since")),
                                              "looks": []})
                    for feed in (FULL_ID, FREE_ID):
                        item, at = _item(p, feed, "trade", sym)
                        if isinstance(item, dict) and at is not None:
                            d["looks"].append((feed, at, _num(item.get("p")), _t(item.get("t"))))
        for (side, tid), d in trades.items():
            if d["stop"] is None or d["since"] is None or not d["looks"]:
                unread += 1
                continue
            last_look = max(a for _, a, _, _ in d["looks"])
            prints = official.trades(d["symbol"], d["since"], last_look)
            if prints is None:
                unread += 1
                continue
            through = (lambda px: px >= d["stop"]) if side == "short" else (lambda px: px <= d["stop"])
            t0 = min((_t(t.get("t")) for t in prints if _num(t.get("p")) is not None and through(float(t["p"]))
                      and _t(t.get("t")) is not None), default=None)
            if t0 is None:
                continue                                      # the tape never traded through this stop while watched
            for feed, store in ((FULL_ID, by), (FREE_ID, free)):
                seen = min((at for f, at, px, pt_ in d["looks"] if f == feed and px is not None and through(px)
                            and pt_ is not None and pt_ >= d["since"] and at >= t0), default=None)
                if seen is None:
                    if feed == FULL_ID:
                        never += 1
                        cases.append({"trade": f"{side} {tid}", "symbol": d["symbol"], "tape through the stop at": t0.isoformat(),
                                      "seen": "not while watched"})
                    store[side].append(float("inf"))
                else:
                    store[side].append((seen - t0).total_seconds())
    n = len(by["short"]) + len(by["long"])
    if not n:
        return _result("M6", "not computable", n=0, missing=f"no watched stop was traded through ({unread} without a record)")
    ok = sum(x <= M6_SHORT_S for x in by["short"]) + sum(x <= M6_LONG_S for x in by["long"])
    share, b = ok / n, bound95(n)
    status = ("fail" if share < M6_SHARE else "not demonstrated" if ok == n and b is not None and b > 1 - M6_SHARE else "pass")
    fin = lambda xs: [round(x, 1) for x in xs if x != float("inf")]      # noqa: E731
    return _result("M6", status, n=n, within=ok, share=round(share, 4), bound_if_no_failure=None if b is None else round(b, 3),
                   later_than_60s_reported=sum(x > M6_NONE_LATER_S for xs in by.values() for x in xs),
                   full_tape_delays_s={k: fin(v) for k, v in by.items()}, free_feed_delays_s={k: fin(v) for k, v in free.items()},
                   free_feed_never_seen=sum(x == float("inf") for xs in free.values() for x in xs),
                   missing={"trades without a record": unread, "not seen while watched (full tape)": never},
                   cases=cases[:LIST_MAX],
                   criterion=f"at least {M6_SHARE:.0%} within {M6_LONG_S:.0f} s (long) / {M6_SHORT_S:.0f} s (short) of the "
                             "tape's first print through the stop (structural); 'none later than 60 s' is provisional")


# ---- M7, M8, M11: the entry decisions -------------------------------------------------------------------------------

def _entry_looks(s: Session):
    """(alert id, symbol, entry minute, pass) for every pass that held a short alert inside its registered minute."""
    for p in s.passes:
        for sym, r in _roles(p, "short entry"):
            em = _t(r.get("entry_minute"))
            at = _t(p.get("at"))
            if em is not None and at is not None:
                yield int(r["id"]), sym, em, p, at


def m7_m8(ss: list[Session], sizes: dict | None) -> tuple[dict, dict]:
    n = stale = one_sided = no_halt_info = unread = 0
    covered = {"paper": 0, "full": 0}
    sized = 0
    cases = []
    for s in ss:
        for fid, sym, em, p, at in _entry_looks(s):
            if not em <= at < em + MINUTE:
                continue
            tr, got_t = _item(p, FULL_ID, "trade", sym)
            qu, got_q = _item(p, FULL_ID, "quote", sym)
            if not isinstance(tr, dict) or not isinstance(qu, dict) or got_t is None or got_q is None:
                unread += 1
                continue
            tt, qt = _t(tr.get("t")), _t(qu.get("t"))
            if tt is None or qt is None:
                unread += 1
                continue
            n += 1
            t_age, q_age = (got_t - tt).total_seconds(), (got_q - qt).total_seconds()
            bid, ask = _num(qu.get("bp")), _num(qu.get("ap"))
            both = bool(bid and ask and bid > 0 and ask > 0)
            one_sided += not both
            is_stale = (q_age > M7_QUOTE_OLD_S and t_age <= M7_TAPE_RECENT_S) or t_age > M7_NO_TRADE_S
            no_halt_info += t_age > M7_NO_TRADE_S          # the capture holds no trading-status channel
            stale += is_stale
            if is_stale and len(cases) < LIST_MAX:
                cases.append({"alert": fid, "symbol": sym, "trade_age_s": round(t_age, 1), "quote_age_s": round(q_age, 1)})
            if sizes and both:
                usd = sizes.get("short") or {}
                shown = _num(qu.get("bs"))
                if shown is not None and bid:
                    sized += 1
                    for k in ("paper", "full"):
                        want = (_num(usd.get(f"{k}_usd")) or 0) / bid
                        covered[k] += bool(want and shown >= want)
    if not n:
        miss = f"no look inside a registered entry minute held a full-tape trade and quote ({unread} looks without one)"
        return _result("M7", "not computable", n=0, missing=miss), _result("M8", "not computable", n=0, missing=miss)
    r7 = _result("M7", "reported", n=n, stale=stale, fresh_share=round(1 - stale / n, 4), one_sided=one_sided,
                 missing={"looks without a full-tape trade and quote": unread,
                          "no trade for 90 s, halt status not captured": no_halt_info},
                 cases=cases,
                 criterion=f"provisional: stale = quote older than {M7_QUOTE_OLD_S:.0f} s although the tape printed in the "
                           f"last {M7_TAPE_RECENT_S:.0f} s, or no trade for {M7_NO_TRADE_S:.0f} s without a halt status; "
                           f"{M7_SHARE:.0%} is a working figure. Reported, not a pass / fail line")
    r8 = (_result("M8", "not computable", missing="the order sizes (paper and full) were not supplied") if not sizes else
          _result("M8", "reported", n=sized, displayed_size_covers={k: v for k, v in covered.items()},
                  criterion="no pass / fail for the feed: displayed size is a fact about the market, an input to the "
                            "size plan and the execution model"))
    return r7, r8


def m11(ss: list[Session], official: Official | None) -> dict:
    alerts: dict[tuple, dict] = {}
    for s in ss:
        for fid, sym, em, p, at in _entry_looks(s):
            d = alerts.setdefault((s.day, fid), {"symbol": sym, "minute": em, "posted": None, "got": []})
            for sym2, r in _roles(p, "short entry"):
                if int(r["id"]) == fid:
                    d["posted"] = _t(r.get("posted"))
            tr, got = _item(p, FULL_ID, "trade", sym)
            if isinstance(tr, dict) and got is not None and _t(tr.get("t")) is not None:
                d["got"].append((_t(tr["t"]), got))
    if not alerts:
        return _result("M11", "not computable", n=0, missing="no short alert reached the entry step while captured")
    in_time = faults = late_ok = absent_ok = absent_late = unread = 0
    cases = []
    for (day, fid), d in alerts.items():
        em, end = d["minute"], d["minute"] + MINUTE
        if any(em <= tt < end and got < end for tt, got in d["got"]):
            in_time += 1
            continue
        if official is None:
            unread += 1
            continue
        prints = official.trades(d["symbol"], em, end)
        if prints is None:
            unread += 1
            continue
        ps = sorted(t0 for t0 in (_t(t.get("t")) for t in price_setting(prints)) if t0 is not None)
        if ps:
            if ps[0] < end - timedelta(seconds=PASS_S):       # stamped more than one pass before the minute's end
                faults += 1
                cases.append({"alert": fid, "symbol": d["symbol"], "first print": ps[0].isoformat(),
                              "class": "stamped more than one pass before the minute's end and not received in it"})
            else:
                late_ok += 1
            continue
        limit = (d["posted"] or em) + ENTRY_WINDOW
        later = official.trades(d["symbol"], end, limit)
        if later is None:
            unread += 1
            continue
        first = min((t0 for t0 in (_t(t.get("t")) for t in price_setting(later)) if t0 is not None), default=None)
        if first is None or any(tt >= first and got <= first + timedelta(seconds=PASS_S) for tt, got in d["got"]):
            absent_ok += 1
        else:
            absent_late += 1
            cases.append({"alert": fid, "symbol": d["symbol"], "first trade": first.isoformat(),
                          "class": "the tape's first trade within five minutes was not received within one pass"})
    n = len(alerts)
    return _result("M11", "reported", n=n, decidable_in_the_registered_minute=in_time,
                   print_in_the_last_pass_of_the_minute=late_ok, feed_or_transport_faults=faults,
                   no_trade_in_the_minute_then_received_in_time=absent_ok, then_not_received_in_time=absent_late,
                   bound_if_no_failure=None if bound95(n) is None else round(bound95(n), 3),
                   missing={"alerts without an official record": unread}, cases=cases[:LIST_MAX],
                   criterion="reported with counts; a print stamped more than one pass before the minute's end and not "
                             "received before it is a feed or transport fault and is listed. Counts eligibility that "
                             "becomes decidable; says nothing about what such entries make")


# ---- M9, M10 --------------------------------------------------------------------------------------------------------

def m9(ss: list[Session], forced_test: bool | None) -> dict:
    out: dict[str, Counter] = {FULL_ID: Counter(), FREE_ID: Counter()}
    longest = run = cut = 0
    left = 0
    for s in ss:
        run = 0
        for p in s.passes:
            left = max(left, int(p.get("left_out") or 0))
            full = [r for r in p.get("reads") or [] if r.get("feed") == FULL_ID]
            budget = any(r.get("kind") == "budget" for r in p.get("reads") or [])
            cut += budget
            for r in p.get("reads") or []:
                if r.get("feed") not in out:
                    continue
                h = r.get("http")
                k = ("ok" if r.get("ok") else "timeout or no answer" if h == 0 else "refused (401 / 403)" if h in REFUSED
                     else "rate limited (429)" if h == 429 else "server error (5xx)" if isinstance(h, int) and h >= 500
                     else "other")
                out[r["feed"]][k] += 1
            bad = not full or any(not r.get("ok") for r in full) or budget or bool(p.get("error"))
            run = run + 1 if bad else 0
            longest = max(longest, run)
    if not any(out[FULL_ID].values()) and not any(s.passes for s in ss):
        return _result("M9", "not computable", missing="no pass was captured")
    status = ("fail" if longest > M9_FAILED_RUN or forced_test is False else
              "not demonstrated" if forced_test is None else "pass")
    return _result("M9", status, requests={k: dict(v) for k, v in out.items()}, longest_run_of_failed_passes=longest,
                   passes_cut_by_the_request_budget=cut, most_stocks_left_out_of_a_pass=left,
                   forced_invalid_feed_test=("not run on the runner" if forced_test is None else
                                             "passed" if forced_test else "failed"),
                   criterion=f"no run of failed looks longer than {M9_FAILED_RUN} passes without the alarm having fired; "
                             "the forced invalid-feed test passes",
                   note="the capture records no alarm: a longer run is a fail here, and the live path's alarm is "
                        "`feed_health` (tested in the gate; the forced test on the runner is a separate step)")


def m10(ss: list[Session], plan_limit: int | None, cadence: dict | None, lock_waits: int | None) -> dict:
    per_min: Counter = Counter()
    for s in ss:
        for p in list(s.passes) + list(s.looks):            # every request the capture sent, the minute-end looks too
            for r in p.get("reads") or []:
                at = _t(r.get("sent")) if isinstance(r, dict) else None
                if at is not None:
                    per_min[at.replace(second=0, microsecond=0)] += 1
    if not per_min:
        return _result("M10", "not computable", missing="no request was recorded")
    peak = max(per_min.values())
    parts = {"peak": None if not plan_limit else peak / plan_limit < M10_PEAK_SHARE}
    slower = None
    if cadence and cadence.get("before") and cadence.get("trial"):
        p95 = lambda xs: sorted(xs)[max(0, math.ceil(0.95 * len(xs)) - 1)]     # noqa: E731
        slower = p95(cadence["trial"]) / p95(cadence["before"]) - 1
        parts["pass duration"] = slower <= M10_PASS_SLOWER
    if lock_waits is not None:
        parts["lock waits"] = lock_waits == 0
    known = [v for v in parts.values() if v is not None]
    not_given = [k for k, v in {"the plan's request limit": plan_limit, "the book's pass durations (before / trial)": cadence,
                                "the lock waits attributed to the capture": lock_waits}.items() if v is None]
    status = "fail" if any(v is False for v in known) else "not computable" if not_given else "pass"
    return _result("M10", status, peak_requests_a_minute=peak, plan_limit=plan_limit,
                   pass_duration_p95_change=None if slower is None else round(slower, 4), lock_waits=lock_waits,
                   missing=not_given,
                   criterion=f"peak requests under {M10_PEAK_SHARE:.0%} of the plan's limit; the book's pass duration at the "
                             f"95th percentile not more than {M10_PASS_SLOWER:.0%} above the sessions before; no new lock "
                             "wait attributed to the capture")


# ---- the whole report -----------------------------------------------------------------------------------------------

def evaluate(ss: list[Session], *, bounds: Callable[[date], "tuple[datetime, datetime] | None"],
             official: Official | None = None, live: Live | None = None, decide: Decide = book_decide,
             sizes: dict | None = None, plan_limit: int | None = None, cadence: dict | None = None,
             lock_waits: int | None = None, forced_test: bool | None = None, rehearsal: bool = False) -> dict:
    ss = [judge(s, bounds) for s in ss]
    full = [s for s in ss if s.problem is None]
    partial = [{"day": s.day.isoformat(), "why": s.problem} for s in ss if s.problem is not None]
    alerts = len({(s.day, int(r["id"])) for s in full for p in s.passes
                  for prefix in ("short entry", "long watch") for _, r in _roles(p, prefix)})
    need = SESSIONS_MIN if alerts >= ALERTS_MIN or len(full) < SESSIONS_MIN else min(SESSIONS_MAX, len(full) + 1)
    complete = len(full) >= need or len(full) >= SESSIONS_MAX
    health = [m9(ss, forced_test), m10(ss, plan_limit, cadence, lock_waits)]      # the health counters: always read
    if complete or rehearsal:
        m3, m4 = m3_m4(full if not rehearsal else ss, official)
        m7, m8 = m7_m8(full if not rehearsal else ss, sizes)
        use = full if not rehearsal else ss
        rest = [m1(ss), m2(use), m3, m4, m5(use, official, live, decide), m6(use, official), m7, m8, m11(use, official)]
    else:
        why = f"the trial is not complete: {len(full)} full session(s) of {need}"
        rest = [_result(m, "not read", missing=why) for m in ("M1", "M2", "M3", "M4", "M5", "M6", "M7", "M8", "M11")]
    order = {f"M{i}": i for i in range(1, 12)}
    return {"version": VERSION, "rehearsal": rehearsal, "complete": complete, "full_sessions": len(full),
            "sessions_needed": need, "alerts_compared": alerts, "partial_sessions": partial,
            "measures": sorted(rest + health, key=lambda r: order[r["measure"]]),
            "structural_failed": sorted(r["measure"] for r in rest if r["status"] == "fail"
                                        and r["measure"] in ("M1", "M2", "M3", "M5", "M6"))}


def text(rep: dict) -> str:
    """The report as lines for a person. Counts and statuses only; no result of any trade is in it."""
    head = [f"Full-tape trial, {rep['version']}" + (" - REHEARSAL: not the trial, nothing here is a trial result"
                                                    if rep["rehearsal"] else ""),
            f"Full sessions {rep['full_sessions']} of {rep['sessions_needed']} needed; alerts compared "
            f"{rep['alerts_compared']} (extended one session at a time to at most {SESSIONS_MAX} while under "
            f"{ALERTS_MIN}); " + ("complete" if rep["complete"] else "NOT complete: only M9 and M10 are read")]
    for p in rep["partial_sessions"]:
        head.append(f"  not a full session: {p['day']}: {p['why']}")
    for r in rep["measures"]:
        keep = {k: v for k, v in r.items() if k not in ("measure", "status", "criterion", "cases", "note") and v not in (None, {}, [])}
        head.append(f"{r['measure']}: {r['status'].upper()} | " + json.dumps(keep, default=str)
                    + (f" | criterion: {r['criterion']}" if r.get("criterion") else "")
                    + (f" | {r['note']}" if r.get("note") else ""))
        for c in r.get("cases") or []:
            head.append("    case: " + json.dumps(c, default=str))
    if rep["structural_failed"]:
        head.append("Structural criteria failed: " + ", ".join(rep["structural_failed"])
                    + " (proposal: cancel before the second charge unless a specific, cheap remedy is named)")
    head.append("A passed trial is a reason to consider a switch, not to make one; no measure here says a book makes money.")
    return "\n".join(head)
