"""Synthetic lifecycle scenarios for the simulated options book, run against the REAL step / book / report code
(owner brief #69, 2026-12-19).

The point is to exercise the whole registered path - contract selection, session timing, quote freshness and size,
multipliers, whole-contract sizing, entry, management, exit, expiry, restart recovery and missing data - NOW, on a
throwaway ledger, instead of discovering a lifecycle defect at the first real event on 2026-12-30. ``scripts/options_book.py
scenarios`` calls :func:`run`; a pytest mirrors every case.

Everything here is stdlib + the book's own modules, so it runs on the throttled runner too (no test-only imports). The
synthetic chain builder is a fabricated Schwab chain body in the shape observed 2026-12-18; nothing here is a real quote.
"""
from __future__ import annotations

import json
import shutil
import tempfile
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Callable

from sgt.options import book as bk
from sgt.options import chain as ch
from sgt.options import tom_call as tc

UTC = timezone.utc
ENTRY = datetime(2026, 12, 30, 20, 56, tzinfo=UTC)      # 15:56 ET, inside the registered entry window
EXIT = datetime(2027, 1, 6, 20, 56, tzinfo=UTC)         # 15:56 ET on the planned exit session
HELD = "SPY   270115C00705000"                          # the 705 call, 2027-01-15, the default body selects
EVENT = "opt:tom_call:2027-01"


# --------------------------------------------------------------------------------------------------------------------
# Synthetic chain builder (fabricated numbers, the 2026-12-18 shape). Mirrors tests/options/fixtures/chainfix.py but
# lives in src so the suite runs on the runner.
# --------------------------------------------------------------------------------------------------------------------

def ms(dt: datetime) -> int:
    return int(dt.timestamp() * 1000)


def underlying(*, bid: float = 719.95, ask: float = 720.05, bid_size: float = 10, ask_size: float = 12,
               quote_ms: int | None = None, delayed: bool = False) -> dict:
    q = quote_ms if quote_ms is not None else ms(datetime(2027, 1, 6, 20, 55, tzinfo=UTC))
    mid = (bid + ask) / 2
    return {"bid": bid, "ask": ask, "bidSize": bid_size, "askSize": ask_size, "last": mid, "mark": mid,
            "delayed": delayed, "quoteTime": q, "tradeTime": q}


def option(strike: float, exp: str, *, bid: float = 12.0, ask: float = 12.4, bid_size: float = 25, ask_size: float = 30,
           quote_ms: int | None = None, multiplier: float = 100.0, non_standard: bool = False, exercise: str = "A",
           root: str = "SPY", mini: bool = False, deliverable: float = 100.0, delta: float = 0.52,
           dte: int = 28, itm: bool = False, symbol: str | None = None) -> dict:
    q = quote_ms if quote_ms is not None else ms(datetime(2027, 1, 6, 20, 55, tzinfo=UTC))
    sym = symbol or f"SPY   {exp.replace('-', '')[2:]}C{int(strike * 1000):08d}"
    mid = (bid + ask) / 2
    return {"symbol": sym, "bid": bid, "ask": ask, "bidSize": bid_size, "askSize": ask_size, "last": mid, "mark": mid,
            "totalVolume": 120, "openInterest": 800, "delta": delta, "volatility": 18.5, "daysToExpiration": dte,
            "multiplier": multiplier, "nonStandard": non_standard, "expirationType": "S", "exerciseType": exercise,
            "settlementType": "P", "inTheMoney": itm, "mini": mini, "optionRoot": root,
            "optionDeliverablesList": [{"symbol": "SPY", "assetType": "EQUITY", "deliverableUnits": deliverable}],
            "quoteTimeInLong": q, "tradeTimeInLong": q, "expirationDate": exp + "T00:00:00.000+00:00",
            "lastTradingDay": q, "exchangeName": "OPR"}


def body(underlying_q: dict, exp_map: dict, *, status: str = "SUCCESS", is_delayed: bool = False) -> dict:
    callmap: dict = {}
    for key, strikes in exp_map.items():
        k = key if ":" in key else f"{key}:28"
        callmap[k] = {f"{s:.1f}": (recs if isinstance(recs, list) else [recs]) for s, recs in strikes.items()}
    return {"status": status, "isDelayed": is_delayed, "underlying": underlying_q, "callExpDateMap": callmap}


def _entry_body(received_at: datetime, *, under_bid: float = 719.95, under_ask: float = 720.05,
                exps: dict | None = None) -> dict:
    q = ms(received_at - timedelta(seconds=1))
    u = underlying(bid=under_bid, ask=under_ask, quote_ms=q)
    em = exps if exps is not None else {
        "2027-01-08:2": {700.0: option(700, "2027-01-08", quote_ms=q)},            # before exit+7: excluded
        "2027-01-15:9": {700.0: option(700, "2027-01-15", bid=15.0, ask=15.4, quote_ms=q),
                         705.0: option(705, "2027-01-15", bid=12.0, ask=12.4, bid_size=25, ask_size=30, quote_ms=q),
                         710.0: option(710, "2027-01-15", bid=9.0, ask=9.4, quote_ms=q)},
        "2027-01-22:16": {705.0: option(705, "2027-01-22", quote_ms=q)},
    }
    return body(u, em)


def _exit_body(received_at: datetime, *, opt_bid: float = 15.0, opt_ask: float = 15.3, bid_size: float = 20,
               under_bid: float = 730.0, under_ask: float = 730.1, age: int = 1, strike: float = 705.0) -> dict:
    q = ms(received_at - timedelta(seconds=age))
    u = underlying(bid=under_bid, ask=under_ask, quote_ms=q)
    o = option(strike, "2027-01-15", bid=opt_bid, ask=opt_ask, bid_size=bid_size, ask_size=22, quote_ms=q)
    return body(u, {"2027-01-15:9": {strike: o}})


# --------------------------------------------------------------------------------------------------------------------
# Fetch stand-ins (the step is handed a fetch callable; no network here).
# --------------------------------------------------------------------------------------------------------------------

def fetch_from(bodyobj: dict, received_at: datetime, request_at: datetime | None = None) -> Callable:
    chain, why = ch.parse_chain(bodyobj, "SPY")
    rq = request_at or received_at

    def fetch(_from, _to, strike=None):
        fetch.strikes.append(strike)
        return ch.Fetched(chain, why, rq, received_at)
    fetch.strikes = []
    return fetch


def none_fetch(reason: str, now: datetime) -> Callable:
    def fetch(_from, _to, strike=None):
        return ch.Fetched(None, reason, now, now)
    return fetch


def raise_fetch() -> Callable:
    def fetch(_from, _to, strike=None):
        raise ValueError("vendor went sideways")
    return fetch


# --------------------------------------------------------------------------------------------------------------------
# Case harness.
# --------------------------------------------------------------------------------------------------------------------

@dataclass
class Result:
    name: str
    ok: bool
    detail: str


class _H:
    """One case's throwaway ledger. The step always writes a report; the harness reads it back for assertions."""

    def __init__(self, root: Path, name: str) -> None:
        self.dir = root / name
        self.dir.mkdir(parents=True, exist_ok=True)
        self.report = self.dir / "book.json"
        self.off = self.dir / "OFF"
        self.book = bk.Book(self.dir / "book.db")

    def step(self, now: datetime, fetch: Callable) -> str:
        return tc.step(now, book=self.book, fetch=fetch, report_path=self.report, off_path=self.off)

    def rep(self) -> dict:
        return json.loads(self.report.read_text())

    def close(self) -> None:
        self.book.close()

    def reopen(self) -> None:
        self.book.close()
        self.book = bk.Book(self.dir / "book.db")


def _check(cond: bool, detail: str) -> None:
    if not cond:
        raise AssertionError(detail)


# --------------------------------------------------------------------------------------------------------------------
# Cases. Each asserts the stored ledger rows AND the written report, not just a return value.
# --------------------------------------------------------------------------------------------------------------------

def case_contract_selection(h: _H) -> str:
    h.step(ENTRY, fetch_from(_entry_body(ENTRY), ENTRY))
    pos = h.book.open_position()
    _check(pos is not None and pos["contract"] == HELD, "the 705 2027-01-15 call was not selected")
    _check(pos["expiration"] == "2027-01-15", "expiration is not the nearest >= exit+7 (01-08 should be excluded)")
    _check(pos["strike"] == 705.0, "strike is not the highest <= 98% of the underlying mid")
    rep = h.rep()
    _check(rep["positions"] and rep["positions"][0]["contract"] == HELD, "the report does not carry the held contract")
    return "nearest expiration >= exit+7 and highest strike <= 98% of mid selected, in ledger and report"


def case_non_standard_refused(h: _H) -> str:
    variants = {"non-standard": dict(non_standard=True), "mini": dict(mini=True),
                "wrong multiplier": dict(multiplier=10.0), "wrong root": dict(root="SPYW"),
                "wrong deliverable": dict(deliverable=10.0), "european": dict(exercise="E")}
    for label, kw in variants.items():
        b = body(underlying(quote_ms=ms(ENTRY - timedelta(seconds=1))),
                 {"2027-01-15:9": {705.0: option(705, "2027-01-15", quote_ms=ms(ENTRY - timedelta(seconds=1)), **kw)}})
        chain, why = ch.parse_chain(b, "SPY")
        _check(why == "" and chain is not None, f"{label}: a chain of one odd contract should still parse")
        _check(len(chain.options) == 0 and chain.non_standard_count == 1,
               f"{label}: the odd contract was not refused and counted")
    all_odd = body(underlying(quote_ms=ms(ENTRY - timedelta(seconds=1))),
                   {"2027-01-15:9": {705.0: option(705, "2027-01-15", mini=True,
                                                   quote_ms=ms(ENTRY - timedelta(seconds=1)))}})
    h.step(ENTRY, fetch_from(all_odd, ENTRY))
    _check(h.book.open_position() is None, "a chain of only non-standard contracts opened a position")
    o = h.book.order(f"{EVENT}:entry")
    _check(o is not None and o["status"] == "not_opened" and o["reason"] in ("no expiration", "no strike"),
           "a non-standard-only chain was not recorded as not opened with a reason")
    return "non-standard / mini / wrong multiplier / root / deliverable / exercise all refused and counted"


def case_before_window(h: _H) -> str:
    before = datetime(2026, 12, 30, 15, 0, tzinfo=UTC)          # 10:00 ET, long before the 15:55 window
    line = h.step(before, none_fetch("unused", before))
    _check("outside the snapshot window" in line, f"a step before the window acted or misreported: {line}")
    _check(h.book.order(f"{EVENT}:entry") is None, "a step before the window wrote an order")
    _check(h.report.exists(), "the report was not written before the window")
    return "before 15:55 the step takes no action and writes no order"


def case_first_usable_acts_later_noop(h: _H) -> str:
    h.step(ENTRY, fetch_from(_entry_body(ENTRY), ENTRY))
    _check(h.book.execution(f"{EVENT}:entry") is not None, "the first usable quote did not act")
    later = ENTRY + timedelta(minutes=2)
    h.step(later, fetch_from(_entry_body(later), later))
    entries = [o for o in h.book.orders() if o["id"] == f"{EVENT}:entry"]
    _check(len(entries) == 1 and h.book.open_position()["qty"] == 1, "a later minute acted a second time")
    return "the first usable quote acts; a later minute in the same window does nothing"


def case_half_day_window(h: _H) -> str:
    from sgt.options.calendar import default_calendar
    cal = default_calendar()
    half = next((date(2026, 11, d) for d in range(23, 31) if cal.is_session(date(2026, 11, d))
                 and cal.bounds(date(2026, 11, d)).rth_close.astimezone(tc.ET).hour < 16), None)
    _check(half is not None, "no half day found in late November 2026 to test")
    win = tc.snapshot_window(half)
    _check(win is not None, "the half day has no snapshot window")
    due, close = win
    _check(close.astimezone(tc.ET).strftime("%H:%M") == "13:00" and due.astimezone(tc.ET).strftime("%H:%M") == "12:55",
           f"half-day window is not 12:55-13:00 ET ({half}: {due}..{close})")
    return f"half day {half} window is 12:55-12:59 ET (close 13:00)"


def case_non_entry_day_nothing(h: _H) -> str:
    quiet = datetime(2026, 12, 18, 20, 56, tzinfo=UTC)         # a session, in the window, neither entry nor exit
    line = h.step(quiet, none_fetch("unused", quiet))
    _check("nothing to do" in line, f"a non-entry day with no position acted: {line}")
    _check(not h.book.orders(), "a non-entry day wrote an order")
    return "a session that is neither entry nor exit, with no open position, does nothing"


def case_quote_freshness(h: _H) -> str:
    stale = _entry_body(ENTRY)
    stale["underlying"]["quoteTime"] = ms(ENTRY - timedelta(seconds=30))       # 30 s old: refused
    h.step(ENTRY, fetch_from(stale, ENTRY))
    o = h.book.order(f"{EVENT}:entry")
    _check(h.book.open_position() is None and o["status"] == "not_opened" and "stale" in o["reason"],
           "a stale underlying quote was not refused with a reason")
    m2 = ENTRY + timedelta(minutes=1)
    h.step(m2, fetch_from(_entry_body(m2), m2))                                 # fresh next minute: acts
    _check(h.book.open_position()["contract"] == HELD and h.book.order(f"{EVENT}:entry")["attempts"] == 2,
           "a fresh quote in the next minute did not act after a stale refusal")
    return "a quote older than 5 s is refused with a reason and retried the next minute"


def case_quote_size_gates(h: _H) -> str:
    no_ask = _entry_body(ENTRY)
    no_ask["callExpDateMap"]["2027-01-15:9"]["705.0"][0]["askSize"] = 0        # no ask size: cannot enter
    h.step(ENTRY, fetch_from(no_ask, ENTRY))
    _check(h.book.open_position() is None and h.book.order(f"{EVENT}:entry")["reason"] == "no ask size on entry",
           "ask size 0 did not refuse the entry")
    # a clean entry, then an exit whose bid size is 0: cannot exit, retried
    h2 = _H(h.dir.parent, h.dir.name + "_b")
    try:
        h2.step(ENTRY, fetch_from(_entry_body(ENTRY), ENTRY))
        h2.step(EXIT, fetch_from(_exit_body(EXIT, bid_size=0), EXIT))
        pos = h2.book.open_position()
        _check(pos is not None and pos["status"] == "not_closed", "bid size 0 did not keep the position open")
        _check(h2.book.order(f"{EVENT}:exit")["reason"] == "no bid size on exit", "the exit reason was not recorded")
    finally:
        h2.close()
    return "ask size 0 refuses the entry; bid size 0 refuses the exit, each with a reason"


def case_width_limit(h: _H) -> str:
    wide = _entry_body(ENTRY)
    o705 = wide["callExpDateMap"]["2027-01-15:9"]["705.0"][0]
    o705["bid"], o705["ask"] = 10.0, 11.0                                      # ~9.5% of mid: over the 5% limit
    h.step(ENTRY, fetch_from(wide, ENTRY))
    _check(h.book.open_position() is None, "a too-wide option opened a position")
    _check(h.book.order(f"{EVENT}:entry")["reason"] == "option quote too wide", "the width refusal reason is wrong")
    return "an option wider than 5% of its mid is refused"


def case_whole_contract_sizing(h: _H) -> str:
    exps = {"2027-01-15:9": {48.0: option(48, "2027-01-15", bid=1.96, ask=2.0, bid_size=25, ask_size=30,
                                          quote_ms=ms(ENTRY - timedelta(seconds=1)))}}
    b = _entry_body(ENTRY, under_bid=49.98, under_ask=50.02, exps=exps)        # qty = floor(100k / (100*50.02))
    h.step(ENTRY, fetch_from(b, ENTRY))
    pos = h.book.open_position()
    want = tc.size_contracts(tc.SPEC.capital, 50.02)
    _check(pos is not None and pos["qty"] == want and want > 1, f"sizing is not floor(capital/notional) ({want})")
    return f"whole-contract sizing is floor(capital / (100 x underlying ask)) = {want}"


def case_premium_cap(h: _H) -> str:
    exps = {"2027-01-15:9": {48.0: option(48, "2027-01-15", bid=4.8, ask=5.0, bid_size=25, ask_size=30,
                                          quote_ms=ms(ENTRY - timedelta(seconds=1)))}}
    b = _entry_body(ENTRY, under_bid=49.98, under_ask=50.02, exps=exps)        # ~20 x 100 x 5 = 10k > 5% of 100k
    h.step(ENTRY, fetch_from(b, ENTRY))
    _check(h.book.open_position() is None, "a premium over the cap opened a position")
    _check(h.book.order(f"{EVENT}:entry")["reason"] == "premium above the cap", "the premium-cap reason is wrong")
    return "a premium above 5% of capital is not opened"


def case_entry_priced_ask_plus_fee(h: _H) -> str:
    h.step(ENTRY, fetch_from(_entry_body(ENTRY), ENTRY))
    ex = h.book.execution(f"{EVENT}:entry")
    ev = h.book.event(EVENT)
    _check(ex["price"] == 12.4, "the entry was not priced at the ask")
    _check(ev["entry_fee"] == round(ev["qty"] * tc.SPEC.fee_per_contract, 2), "the entry fee is not $0.65 per contract")
    _check(ev["premium_paid"] == round(ev["qty"] * 100 * 12.4, 2), "premium is not qty x 100 x ask")
    rep = h.rep()
    _check(rep["orders"][0]["status"] == "priced", "the report does not show the order as priced")
    return "entry is priced at the ask with a $0.65-per-contract fee; the report says priced, never filled"


def case_daily_mark_and_stale(h: _H) -> str:
    h.step(ENTRY, fetch_from(_entry_body(ENTRY), ENTRY))                        # entry-day mark: fresh 12.0 bid
    hold = datetime(2027, 1, 4, 20, 56, tzinfo=UTC)                             # a holding session, empty chain
    empty = body(underlying(quote_ms=ms(hold - timedelta(seconds=1))), {"2027-01-15:9": {}})
    h.step(hold, fetch_from(empty, hold))
    marks = {m["session"]: m for m in h.book.marks()}
    _check(marks["2027-01-04"]["stale"] == 1 and marks["2027-01-04"]["value"] == 12.0,
           "the mark was not carried at the last bid and flagged stale")
    _check(h.book.open_position()["mark_stale"] == 1, "the position mark is not flagged stale")
    rep = h.rep()
    _check(any(m["session"] == "2027-01-04" and m["stale"] for m in rep["marks"]), "the report mark is not stale")
    return "a session with no usable quote carries the last bid as a mark and flags it stale"


def case_exit_at_bid(h: _H) -> str:
    h.step(ENTRY, fetch_from(_entry_body(ENTRY), ENTRY))
    h.step(EXIT, fetch_from(_exit_body(EXIT, opt_bid=15.0, under_bid=730.0), EXIT))
    ev = h.book.event(EVENT)
    _check(ev["status"] == "closed" and h.book.execution(f"{EVENT}:exit")["price"] == 15.0, "exit not at the bid")
    _check(ev["option_pnl"] == round(1 * 100 * 15.0 - 1240.0 - 1.30, 2), "option P&L after fees is wrong")
    _check(ev["stock_pnl"] == round(1 * 100 * (730.0 - 720.05), 2), "same-notional stock P&L is wrong")
    rep = h.rep()
    e = rep["events"][0]
    _check(e["return_on_premium"] is not None and e["return_on_exposure"] is not None,
           "the report does not carry both performance bases")
    return "exit is priced at the bid; P&L on premium capital and on underlying exposure both reported"


def case_exit_not_closed_retry(h: _H) -> str:
    h.step(ENTRY, fetch_from(_entry_body(ENTRY), ENTRY))
    h.step(EXIT, fetch_from(_exit_body(EXIT, opt_bid=0.0), EXIT))               # no bid: cannot close
    _check(h.book.open_position()["status"] == "not_closed", "a no-bid exit did not keep the position open")
    _check(h.book.order(f"{EVENT}:exit")["status"] == "not_closed", "the not_closed order was not recorded")
    nxt = datetime(2027, 1, 7, 20, 56, tzinfo=UTC)
    h.step(nxt, fetch_from(_exit_body(nxt, opt_bid=16.0, opt_ask=16.4), nxt))
    _check(h.book.event(EVENT)["status"] == "closed" and h.book.open_position() is None, "the retry did not close")
    return "an exit with no usable bid stays open and closes on a later session"


def case_forced_exit(h: _H) -> str:
    h.step(ENTRY, fetch_from(_entry_body(ENTRY), ENTRY))
    h.step(EXIT, fetch_from(_exit_body(EXIT, opt_bid=0.0), EXIT))
    d = datetime(2027, 1, 13, 20, 56, tzinfo=UTC)                              # 2 calendar days before 01-15 expiry
    wide = _exit_body(d, opt_bid=14.0, opt_ask=30.0, bid_size=0)               # huge width, no size: only forced takes
    h.step(d, fetch_from(wide, d))
    ev = h.book.event(EVENT)
    _check(ev["status"] == "closed" and "forced" in ev["note"], "forced exit near expiration did not fire")
    _check(ev["option_pnl"] == round(1 * 100 * 14.0 - 1240.0 - 1.30, 2), "forced exit P&L is wrong")
    return "from 2 days before expiration the width/size gates drop and the position is forced out at the bid"


def case_past_expiration_lower_bound(h: _H) -> str:
    h.step(ENTRY, fetch_from(_entry_body(ENTRY), ENTRY))
    late = datetime(2027, 1, 19, 20, 55, 30, tzinfo=UTC)                       # a session after the 01-15 expiry
    line = h.step(late, none_fetch("chain request did not succeed (status 400)", late))
    ev = h.book.event(EVENT)
    _check(ev["status"] == "closed" and "lower bound" in ev["note"] and "lower bound" in line, "no lower-bound booking")
    _check(ev["option_pnl"] == round(0.0 - 1240.0 - 1.30, 2) and h.book.execution(f"{EVENT}:exit")["price"] == 0.0,
           "a past-expiration contract was not booked at max(bid, 0) = 0")
    _check(h.book.open_position() is None, "a past-expiration contract still blocks the book")
    return "a contract past its expiration with no quote is booked at 0 (the lower bound) and frees the book"


def case_restart_same_minute_one_order(h: _H) -> str:
    h.step(ENTRY, fetch_from(_entry_body(ENTRY), ENTRY))
    h.step(ENTRY, fetch_from(_entry_body(ENTRY), ENTRY))                       # the exact same minute again
    entries = [o for o in h.book.orders() if o["id"] == f"{EVENT}:entry"]
    _check(len(entries) == 1 and len(h.book.positions()) == 1, "the same minute run twice produced a second order")
    _check(h.book.execution(f"{EVENT}:entry")["price"] == 12.4, "the execution changed on the repeat")
    return "the same minute run twice leaves exactly one order, one execution, one position"


def case_restart_entry_write_is_atomic(h: _H) -> str:
    """A half-written event (an order and an execution with no position) must be impossible. ``open_entry`` runs the
    whole entry in one transaction, so if any statement fails every row rolls back. Forced here with a malformed event
    (NULL entry_session, which the events table forbids): the order must NOT survive."""
    base = {"event": EVENT, "side": "buy", "contract": HELD, "qty": 1, "status": "open", "reason": "opened"}
    position = {"event": EVENT, "contract": HELD, "underlying": "SPY", "type": "CALL", "strike": 705.0,
                "expiration": "2027-01-15", "multiplier": 100.0, "qty": 1, "entry_price": 12.4,
                "entry_at": "2026-12-30T20:56:00+00:00", "entry_fee": 0.65, "premium_paid": 1240.0,
                "underlying_entry_ask": 720.05, "entry_session": "2026-12-30", "exit_session": "2027-01-06",
                "status": "open", "days_to_expiration": 16}
    bad_event = {"entry_session": None, "exit_session": "2027-01-06", "status": "open"}      # entry_session NOT NULL
    raised = False
    try:
        h.book.open_entry(f"{EVENT}:entry", base, {**base, "price": 12.4, "fee": 0.65}, position, EVENT, bad_event)
    except Exception:  # noqa: BLE001 - the whole transaction must roll back
        raised = True
    _check(raised, "a malformed entry did not raise")
    _check(h.book.order(f"{EVENT}:entry") is None and h.book.open_position() is None and h.book.event(EVENT) is None,
           "a failed entry left a half-written row: the write is NOT atomic")
    return "an entry that fails mid-write rolls back whole: no order without its position, event or execution"


def case_restart_new_process_continues(h: _H) -> str:
    h.step(ENTRY, fetch_from(_entry_body(ENTRY), ENTRY))
    _check(h.book.open_position()["contract"] == HELD, "entry did not open before the restart")
    h.reopen()                                                                 # a new process on the same ledger file
    hold = datetime(2027, 1, 4, 20, 56, tzinfo=UTC)
    h.step(hold, fetch_from(_exit_body(hold, opt_bid=13.0, opt_ask=13.3), hold))
    _check(h.book.open_position()["contract"] == HELD, "the new process lost the held position")
    h.reopen()
    h.step(EXIT, fetch_from(_exit_body(EXIT, opt_bid=15.0), EXIT))
    _check(h.book.event(EVENT)["status"] == "closed", "the new process did not close the held position at exit")
    return "a new process continues the held position across restarts and closes it at the exit"


def case_missing_data(h: _H) -> str:
    # 1) the fetch raises: the step records the error, writes the report, does not crash
    line = h.step(ENTRY, raise_fetch())
    _check("step error" in line, f"a raising fetch was not caught: {line}")
    _check(any("vendor went sideways" in e for e in h.rep()["errors"]), "the raised error is not in the report")
    # 2) an empty chain (no expirations) on a fresh ledger: not opened with a reason, no crash
    h2 = _H(h.dir.parent, h.dir.name + "_empty")
    try:
        empty = {"status": "SUCCESS", "isDelayed": False,
                 "underlying": underlying(quote_ms=ms(ENTRY - timedelta(seconds=1))), "callExpDateMap": {}}
        h2.step(ENTRY, fetch_from(empty, ENTRY))
        _check(h2.book.open_position() is None and h2.book.order(f"{EVENT}:entry")["status"] == "not_opened",
               "an empty chain did not record not_opened")
    finally:
        h2.close()
    # 3) no underlying quote: parse fails, recorded as the reason
    h3 = _H(h.dir.parent, h.dir.name + "_nound")
    try:
        nound = {"status": "SUCCESS", "isDelayed": False, "underlying": None, "callExpDateMap": {}}
        h3.step(ENTRY, fetch_from(nound, ENTRY))
        _check(h3.book.order(f"{EVENT}:entry")["status"] == "not_opened", "a chain with no underlying was not refused")
    finally:
        h3.close()
    # 4) a held contract missing from the chain at exit: not_closed, then a later session with it closes
    h4 = _H(h.dir.parent, h.dir.name + "_gone")
    try:
        h4.step(ENTRY, fetch_from(_entry_body(ENTRY), ENTRY))
        h4.step(EXIT, fetch_from(_exit_body(EXIT, strike=710.0), EXIT))         # only a 710 is present, not the held 705
        _check(h4.book.order(f"{EVENT}:exit")["reason"] == "the held contract is not in the chain",
               "a held contract missing from the chain was not recorded")
        nxt = datetime(2027, 1, 7, 20, 56, tzinfo=UTC)
        h4.step(nxt, fetch_from(_exit_body(nxt, opt_bid=15.0), nxt))
        _check(h4.book.event(EVENT)["status"] == "closed", "the next run did not proceed after a missing contract")
    finally:
        h4.close()
    return "a raising fetch, empty chain, missing underlying and a vanished held contract are each recorded, no crash"


def case_entry_while_held_not_opened_once(h: _H) -> str:
    h.book.open_the_position({"event": EVENT, "contract": "SPY   270219C00705000", "underlying": "SPY", "type": "CALL",
                             "strike": 705.0, "expiration": "2027-02-19", "multiplier": 100.0, "qty": 1,
                             "entry_price": 12.4, "entry_at": "2026-12-30T20:56:00+00:00", "entry_fee": 0.65,
                             "premium_paid": 1240.0, "underlying_entry_ask": 720.05, "entry_session": "2026-12-30",
                             "exit_session": "2027-01-06", "status": "not_closed", "days_to_expiration": 51})
    d = datetime(2027, 1, 28, 20, 56, tzinfo=UTC)                              # the 2027-02 entry session
    h.step(d, fetch_from(_exit_body(d, opt_bid=0.0), d))
    ev = h.book.event("opt:tom_call:2027-02")
    _check(ev["status"] == "not_opened" and "still held" in ev["reason"], "a new entry while held was not stored")
    h.step(d + timedelta(minutes=1), fetch_from(_exit_body(d, opt_bid=0.0), d))
    _check(h.book.order("opt:tom_call:2027-02:entry")["attempts"] == 1, "the skip was stored more than once")
    _check(h.book.execution("opt:tom_call:2027-02:entry") is None, "a skipped entry wrote an execution")
    return "an entry due while an earlier contract is still held is stored not_opened once, never entered late"


CASES: list[tuple[str, Callable[[_H], str]]] = [
    ("contract selection", case_contract_selection),
    ("non-standard refused", case_non_standard_refused),
    ("session before window", case_before_window),
    ("first usable acts, later minute no-op", case_first_usable_acts_later_noop),
    ("half-day window", case_half_day_window),
    ("non-entry day does nothing", case_non_entry_day_nothing),
    ("quote freshness", case_quote_freshness),
    ("quote size gates", case_quote_size_gates),
    ("width limit", case_width_limit),
    ("whole-contract sizing", case_whole_contract_sizing),
    ("premium cap", case_premium_cap),
    ("entry priced at ask + fee", case_entry_priced_ask_plus_fee),
    ("daily mark and stale carry", case_daily_mark_and_stale),
    ("exit at the bid", case_exit_at_bid),
    ("exit not closed, retry", case_exit_not_closed_retry),
    ("forced exit near expiration", case_forced_exit),
    ("past expiration lower bound", case_past_expiration_lower_bound),
    ("restart: same minute, one order", case_restart_same_minute_one_order),
    ("restart: entry write is atomic", case_restart_entry_write_is_atomic),
    ("restart: new process continues", case_restart_new_process_continues),
    ("missing data", case_missing_data),
    ("entry while held: not opened once", case_entry_while_held_not_opened_once),
]


def results(root: Path | None = None) -> list[Result]:
    """Run every case on a throwaway ledger tree. Never touches the real ``reports/options_book``: each case gets its
    own temp folder, removed afterwards unless ``root`` is given (a test may keep it for inspection)."""
    tmp = Path(root) if root is not None else Path(tempfile.mkdtemp(prefix="opt_scenarios_"))
    out: list[Result] = []
    try:
        for name, fn in CASES:
            h = _H(tmp, name.replace(" ", "_").replace(":", "").replace(",", ""))
            try:
                detail = fn(h)
                out.append(Result(name, True, detail))
            except Exception as exc:  # noqa: BLE001 - a failing case is a FAIL line, never a suite crash
                out.append(Result(name, False, f"{type(exc).__name__}: {exc}"))
            finally:
                h.close()
    finally:
        if root is None:
            shutil.rmtree(tmp, ignore_errors=True)
    return out


def run(say: Callable[[str], None] = print) -> int:
    """Print one line per case and return 0 only when every case passes."""
    res = results()
    for r in res:
        say(f"{'PASS' if r.ok else 'FAIL'}  {r.name}: {r.detail}")
    passed = sum(1 for r in res if r.ok)
    say(f"options scenarios: {passed}/{len(res)} passed")
    return 0 if all(r.ok for r in res) else 1
