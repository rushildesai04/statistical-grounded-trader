"""The one strategy of the simulated options book: "tom_call" (owner brief #68, 2026-12-18).

Rules fixed 2026-12-18 BEFORE any outcome exists, and held in one ``SPEC`` structure that both this code and the site
report read. The underlying signal is the turn-of-month SPY window (registered test A3). Nothing here sends an order:
it prices a long SPY call at the chain's quotes and books it against holding the same notional of SPY at the same two
snapshots. A quote is never a fill; the word "executable" and the word "edge" are not used. No model value (delta, IV,
theoretical price) enters any rule or dollar result; delta is kept only as a labelled vendor model figure.

The window rule is reimplemented here as a pure function on the exchange calendar; a test pins it equal to
``scripts.sms_control.tom_role`` for every date 2026-11-01 .. 2027-12-31.
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from typing import Any, Callable

from sgt.options import book as bk
from sgt.options import calendar as oc
from sgt.options import chain as ch

ET = oc.ET

# The turn-of-month window helpers moved to ``sgt.options.calendar`` (2026-12-19, to keep this module under ~500 lines
# and to let a drill hand in a different event calendar). Re-exported so every existing import keeps working and the
# ``tom_role`` == ``sms_control.tom_role`` test is unchanged.
tom_role = oc.tom_role
exit_month_of_entry = oc.exit_month_of_entry
event_key = oc.event_key
exit_session_for_month = oc.exit_session_for_month
entry_session_for_exit_month = oc.entry_session_for_exit_month
next_window = oc.next_window

FEE_PER_CONTRACT = 0.65     # Schwab's advertised online options price; regulatory fees not included; not verified at a trade
RULE = "options-book-v1 2026-12-18"


@dataclass(frozen=True)
class Spec:
    key: str = "tom_call"
    name: str = "Turn-of-month SPY call"
    underlying: str = "SPY"
    capital: float = 100_000.0              # its own simulated book; never combined with any other book
    moneyness: float = 0.98                 # highest listed strike at or below this share of the underlying mid
    exp_min_days_after_exit: int = 7        # nearest listed expiration at least this many calendar days after the exit
    exp_window_days: int = 21               # the chain is fetched over exit+7 .. exit+21
    strike_count: int = 120
    underlying_max_age_s: float = 5.0
    underlying_max_width: float = 0.001     # 0.1% of mid
    option_max_age_s: float = 5.0
    option_max_width: float = 0.05          # 5% of mid
    premium_cap: float = 0.05               # premium above 5% of capital: not opened
    fee_per_contract: float = FEE_PER_CONTRACT
    snapshot_lead_min: int = 5              # 5 minutes before the regular close up to the close
    forced_exit_days_before_exp: int = 2


SPEC = Spec()


def book_calendar(cal: Any = None) -> oc.EventCalendar:
    """The real book's event calendar: the turn-of-month window on the exchange calendar, built from the live SPEC so
    the two never drift. ``step`` uses this when no other event calendar is handed in (a drill hands in its own)."""
    return oc.EventCalendar(cal, lead_min=SPEC.snapshot_lead_min,
                            exp_min_days_after_exit=SPEC.exp_min_days_after_exit, exp_window_days=SPEC.exp_window_days)


def snapshot_window(day: date, cal: Any = None) -> tuple[datetime, datetime] | None:
    """Kept for backward compatibility; delegates to the calendar module with the SPEC lead."""
    from sgt.options.calendar import default_calendar
    return oc.snapshot_window(day, cal or default_calendar(), SPEC.snapshot_lead_min)


def spec_rows() -> list[list[str]]:
    """The spec as [label, text] rows for the report. The numbers below are the SPEC fields, said in words once."""
    s = SPEC
    return [
        ["signal", "Turn-of-month SPY (registered test A3): enter on the second-to-last session of a month, plan to "
                   "exit on the third session of the next month."],
        ["snapshot", f"Act in the last {s.snapshot_lead_min} minutes before the regular close; the first usable quote "
                     "acts, later minutes of the same session do nothing for that leg."],
        ["contract", "SPY standard CALL only (multiplier 100, not non-standard, American, root SPY, 100 SPY "
                     "deliverable, not mini); anything else is refused and counted."],
        ["expiration", f"The nearest listed expiration at least {s.exp_min_days_after_exit} calendar days after the "
                       "planned exit session; none listed, the position is not opened."],
        ["strike", f"The highest listed strike at or below {s.moneyness:.0%} of the underlying mid; none, not opened. "
                   "No fallback."],
        ["underlying quote", f"Usable only when bid>0, ask>=bid, age<={s.underlying_max_age_s:g}s, and width<="
                             f"{s.underlying_max_width:.1%} of mid."],
        ["option quote", f"Usable only when bid>0, ask>=bid, age<={s.option_max_age_s:g}s, and width<="
                         f"{s.option_max_width:.0%} of mid; entry also needs ask size>0, exit bid size>0."],
        ["size", f"floor(capital / (100 x underlying ask)) contracts; 0 is not opened. Premium above "
                 f"{s.premium_cap:.0%} of capital is not opened. Book capital is a constant ${s.capital:,.0f}."],
        ["entry/exit", "Buy at the snapshot ASK, sell at the exit snapshot BID. No stop, no roll, no add, never "
                       "exercised by us."],
        ["fee", f"${s.fee_per_contract:.2f} per contract per side (Schwab's advertised online options price; "
                "regulatory fees not included; not verified at a trade)."],
        ["not closed", f"If the exit session passes with no usable bid, the position stays open and retries each "
                       f"following session; from {s.forced_exit_days_before_exp} days before expiration the width rule "
                       "is dropped (bid>0 only); on the expiration day's last minute, or any later session, it is booked at "
                       "max(bid,0) (0 when the contract has no quote: the lower bound). A new entry is not "
                       "opened while an earlier contract is still held."],
        ["comparison", "Each event reports, from the SAME two snapshots: the option (ask in, bid out, fees), the same "
                       "notional of SPY shares (no fee), and no trade (0). Return on premium is leverage, not "
                       "selection."],
    ]


# --------------------------------------------------------------------------------------------------------------------
# Selection and quote rules (pure).
# --------------------------------------------------------------------------------------------------------------------

def select_expiration(chain: ch.Chain, exit_session: date) -> date | None:
    floor = exit_session + timedelta(days=SPEC.exp_min_days_after_exit)
    exps = sorted({o.expiration for o in chain.options if o.expiration >= floor})
    return exps[0] if exps else None


def select_strike(chain: ch.Chain, expiration: date, underlying_mid: float) -> ch.OptionQuote | None:
    cap = SPEC.moneyness * underlying_mid
    at = [o for o in chain.options if o.expiration == expiration and o.strike <= cap]
    if not at:
        return None
    best = max(o.strike for o in at)
    return next(o for o in at if o.strike == best)


def underlying_usable(u: ch.Underlying, received_at: datetime) -> tuple[bool, str]:
    if u.bid <= 0 or u.ask < u.bid:
        return False, "underlying quote one-sided or crossed"
    qa = u.quote_at()
    if qa is None:
        return False, "underlying quote has no time"
    age = (received_at - qa).total_seconds()
    if age > SPEC.underlying_max_age_s or age < -SPEC.underlying_max_age_s:
        return False, f"underlying quote stale ({age:.1f}s)"
    if u.mid <= 0 or (u.ask - u.bid) / u.mid > SPEC.underlying_max_width:
        return False, "underlying quote too wide"
    return True, ""


def option_usable(o: ch.OptionQuote, received_at: datetime, *, side: str, forced: bool = False) -> tuple[bool, str]:
    if o.bid <= 0:
        return False, "option has no bid"
    if o.ask < o.bid:
        return False, "option quote crossed"
    qa = o.quote_at()
    if qa is None:
        return False, "option quote has no time"
    age = (received_at - qa).total_seconds()
    if age > SPEC.option_max_age_s or age < -SPEC.option_max_age_s:
        return False, f"option quote stale ({age:.1f}s)"
    if forced:                                           # forced exit: width and size gates dropped (bid>0 only)
        return True, ""
    if o.mid > 0 and (o.ask - o.bid) / o.mid > SPEC.option_max_width:
        return False, "option quote too wide"
    if side == "entry" and not (o.ask_size and o.ask_size > 0):
        return False, "no ask size on entry"
    if side == "exit" and not (o.bid_size and o.bid_size > 0):
        return False, "no bid size on exit"
    return True, ""


def size_contracts(capital: float, underlying_ask: float) -> int:
    if underlying_ask <= 0:
        return 0
    return int(math.floor(capital / (100 * underlying_ask)))


# --------------------------------------------------------------------------------------------------------------------
# step: the once-a-minute action. Idempotent; never raises on hostile chain bytes.
# --------------------------------------------------------------------------------------------------------------------

Fetch = Callable[..., ch.Fetched]      # fetch(from_date, to_date, strike=None)


def _iso(t: datetime | None) -> str | None:
    return t.astimezone(timezone.utc).isoformat(timespec="milliseconds") if t else None


def _day_label(day: date, entry_session: date, exit_session: date, expiration: date) -> str:
    if day == expiration:
        return "expiration"
    if day == entry_session:
        return "entry"
    if day == exit_session:
        return "exit"
    return "hold"


def step(now: datetime, *, book: bk.Book, fetch: Fetch, report_path, off_path, cal: Any = None,
         events: oc.EventCalendar | None = None) -> str:
    """One minute's decision. ``now`` is the decided-at moment (tz-aware). Writes the report before returning.

    ``events`` is the event calendar: the real book leaves it None and gets the turn-of-month calendar (unchanged
    behaviour). A machinery drill hands in its own ``EventCalendar`` so a synthetic entry/exit pair stands in for the
    window WITHOUT monkeypatching this function. The report is labelled with ``events.kind`` ("book" or "drill")."""
    ec = events or book_calendar(cal)
    errors: list[str] = []
    try:
        msg = _step_body(now, book, fetch, off_path, ec, errors)
    except Exception as exc:  # noqa: BLE001 - a step never raises; the failure is a stored reason and a returned line
        errors.append(f"step error: {type(exc).__name__}: {exc}")
        msg = f"step error recorded: {type(exc).__name__}"
    from sgt.options import book_report      # lazy: book_report imports this module, so importing it at top would cycle
    rep = book_report.build_report(book, now, ec.cal, extra_errors=errors, switched_off=_is_off(off_path), kind=ec.kind)
    bk.write_json(report_path, rep)
    book_report.write_step_on(report_path, book, now, ec.cal)
    return msg


def _is_off(off_path) -> bool:
    from pathlib import Path
    return Path(off_path).exists()


def _step_body(now: datetime, book: bk.Book, fetch: Fetch, off_path, ec: oc.EventCalendar, errors: list[str]) -> str:
    if _is_off(off_path):
        return "switched off (OFF file present): no action taken"
    day = now.astimezone(ET).date()
    if not ec.is_session(day):
        return f"{day}: not a session"
    win = ec.snapshot_window(day)
    if win is None:
        return f"{day}: not a session"
    due, close = win
    if now < due or now >= close:
        return f"{day}: outside the snapshot window"

    role = ec.role(day)
    open_pos = book.open_position()
    entry_due = False
    entry_event = None
    entry_exit_session: date | None = None
    if role == "entry":
        key = ec.event_for_entry(day)
        if open_pos is None:
            entry_event = key
            entry_exit_session = ec.exit_session_for_entry(day)
            entry_due = book.execution(f"{key}:entry") is None
        elif open_pos["event"] != key and book.event(key) is None:
            # an earlier position is still open: stored, never silent
            _skip_entry(now, book, day, key, ec.exit_session_for_entry(day))

    if not entry_due and open_pos is None:
        return f"{day}: nothing to do (no entry due, no open position)"

    held_strike = open_pos["strike"] if open_pos is not None else None
    fetched = fetch(*ec.chain_dates(day, role, open_pos), strike=held_strike)
    msgs: list[str] = []
    if entry_due and entry_event is not None:
        msgs.append(_try_entry(now, book, fetched, day, entry_event, entry_exit_session))
    open_pos = book.open_position()
    if open_pos is not None:
        msgs.append(_manage(now, book, fetched, day, open_pos, close))
    return f"{day}: " + "; ".join(m for m in msgs if m)


def _skip_entry(now: datetime, book: bk.Book, day: date, event: str, exit_session: date | None) -> None:
    """An entry session that arrives while the previous event's contract is still held (its exit never found a usable
    bid): the new event is stored as not opened with that reason (2026-12-18 review). One position at a time."""
    reason = "the previous event's contract is still held"
    book.record_order(f"{event}:entry", {"event": event, "side": "buy", "status": "not_opened", "reason": reason,
                                         "decided_at": _iso(now), "updated_at": _iso(datetime.now(timezone.utc))})
    book.upsert_event(event, {"entry_session": day.isoformat(),
                              "exit_session": exit_session.isoformat() if exit_session else day.isoformat(),
                              "status": "not_opened", "reason": reason})


def _order_base(now: datetime, fetched: ch.Fetched, u: ch.Underlying | None) -> dict:
    return {"decided_at": _iso(now), "request_at": _iso(fetched.request_at), "received_at": _iso(fetched.received_at),
            "execution_delay_s": round((fetched.received_at - now).total_seconds(), 3),
            "underlying_bid": u.bid if u else None, "underlying_ask": u.ask if u else None,
            "updated_at": _iso(datetime.now(timezone.utc))}


def _try_entry(now: datetime, book: bk.Book, fetched: ch.Fetched, day: date, event: str,
               exit_session: date | None) -> str:
    order_id = f"{event}:entry"
    entry_session = day
    chain = fetched.chain
    u = chain.underlying if chain else None

    def refuse(reason: str, contract: str | None = None, opt: ch.OptionQuote | None = None) -> str:
        book.record_order(order_id, {**_order_base(now, fetched, u), "event": event, "side": "buy",
                                     "contract": contract, "qty": None, "status": "not_opened", "reason": reason,
                                     "quote_at": _iso(opt.quote_at()) if opt else None, "price": None, "fee": None,
                                     "bid_size": opt.bid_size if opt else None, "ask_size": opt.ask_size if opt else None,
                                     "delta": opt.delta if opt else None})
        if book.event(event) is None or (book.event(event) or {}).get("status") not in ("open", "closed"):
            book.upsert_event(event, {"entry_session": entry_session.isoformat(),
                                      "exit_session": exit_session.isoformat() if exit_session else None,
                                      "contract": contract, "qty": None, "status": "not_opened", "reason": reason,
                                      "premium_paid": None, "fees": None, "option_pnl": None, "stock_pnl": None,
                                      "underlying_entry_ask": u.ask if u else None, "expiration": None,
                                      "entry_fee": None, "entry_delta": opt.delta if opt else None,
                                      "entry_spread": None, "exit_spread": None})
        return f"entry not opened: {reason}"

    if chain is None or u is None:
        return refuse(fetched.reason or "no chain")
    ok, why = underlying_usable(u, fetched.received_at)
    if not ok:
        return refuse(why)
    if exit_session is None:
        return refuse("no exit session on the calendar")
    exp = select_expiration(chain, exit_session)
    if exp is None:
        return refuse("no expiration")
    opt = select_strike(chain, exp, u.mid)
    if opt is None:
        return refuse("no strike")
    ok, why = option_usable(opt, fetched.received_at, side="entry")
    if not ok:
        return refuse(why, opt.symbol, opt)
    qty = size_contracts(SPEC.capital, u.ask)
    if qty < 1:
        return refuse("capital below one contract's notional", opt.symbol, opt)
    premium = qty * 100 * opt.ask
    if premium > SPEC.premium_cap * SPEC.capital:
        return refuse("premium above the cap", opt.symbol, opt)

    fee = round(qty * SPEC.fee_per_contract, 2)
    # Cost lines (dollars), stored at entry so the report never recomputes a quote: the half-spread paid crossing the
    # ask (ask - mid) and the vendor's reported delta (kept only as a labelled model figure, never used in a rule).
    entry_spread = round(max(opt.ask - opt.mid, 0.0) * qty * 100, 2)
    entry_delta = opt.delta
    base = _order_base(now, fetched, u)
    book.record_order(order_id, {**base, "event": event, "side": "buy", "contract": opt.symbol, "qty": qty,
                                 "status": "open", "reason": "opened", "quote_at": _iso(opt.quote_at()),
                                 "price": opt.ask, "fee": fee, "bid_size": opt.bid_size, "ask_size": opt.ask_size,
                                 "delta": opt.delta})
    book.record_execution(order_id, {**base, "event": event, "side": "buy", "contract": opt.symbol, "qty": qty,
                                     "price": opt.ask, "fee": fee, "quote_at": _iso(opt.quote_at()),
                                     "bid_size": opt.bid_size, "ask_size": opt.ask_size})
    book.open_the_position({"event": event, "contract": opt.symbol, "underlying": SPEC.underlying, "type": "CALL",
                            "strike": opt.strike, "expiration": exp.isoformat(), "multiplier": opt.multiplier,
                            "qty": qty, "entry_price": opt.ask, "entry_at": _iso(now), "entry_fee": fee,
                            "premium_paid": round(premium, 2), "underlying_entry_ask": u.ask,
                            "entry_session": entry_session.isoformat(), "exit_session": exit_session.isoformat(),
                            "status": "open", "days_to_expiration": opt.days_to_expiration, "entry_delta": entry_delta})
    book.upsert_event(event, {"entry_session": entry_session.isoformat(), "exit_session": exit_session.isoformat(),
                              "contract": opt.symbol, "qty": qty, "status": "open", "reason": None,
                              "premium_paid": round(premium, 2), "fees": fee, "option_pnl": None, "stock_pnl": None,
                              "underlying_entry_ask": u.ask, "underlying_exit_bid": None, "expiration": exp.isoformat(),
                              "intrinsic": None, "note": None, "entry_fee": fee, "entry_delta": entry_delta,
                              "entry_spread": entry_spread, "exit_spread": None})
    return f"entry opened: {qty} x {opt.symbol} at ask {opt.ask}"


def _manage(now: datetime, book: bk.Book, fetched: ch.Fetched, day: date, pos: dict, close: datetime) -> str:
    event = pos["event"]
    contract = pos["contract"]
    expiration = date.fromisoformat(pos["expiration"])
    exit_session = date.fromisoformat(pos["exit_session"])
    entry_session = date.fromisoformat(pos["entry_session"])
    chain = fetched.chain
    opt = next((o for o in chain.options if o.symbol == contract), None) if chain else None
    received = fetched.received_at
    label = _day_label(day, entry_session, exit_session, expiration)

    # -- the session's one mark (liquidation value at the bid; carried stale when no usable quote) --
    mark_fresh = opt is not None and opt.bid > 0 and opt.ask >= opt.bid and opt.quote_at() is not None \
        and abs((received - opt.quote_at()).total_seconds()) <= SPEC.option_max_age_s
    if mark_fresh:
        mb, mm, mat, stale = opt.bid, opt.mid, _iso(opt.quote_at()), False
    else:
        mb, mm, mat, stale = pos.get("mark_bid"), pos.get("mark_mid"), pos.get("mark_at"), True
    dte = (expiration - day).days
    book.record_mark(event, day.isoformat(), value=mb, mid=mm, quote_at=mat, stale=stale, day_label=label)
    book.set_position_mark(event, mark_bid=mb, mark_mid=mm, mark_at=mat, stale=stale, days_to_expiration=dte,
                           feed="schwab-chain")

    if day < exit_session:
        return f"holding {contract}; marked ({'stale' if stale else 'fresh'})"

    # -- exit window (on or after the planned exit session) --
    forced = dte <= SPEC.forced_exit_days_before_exp
    last_minute = now >= close - timedelta(seconds=60)
    if opt is not None:
        ok, why = option_usable(opt, received, side="exit", forced=forced)
        if ok:
            note = "forced exit (near expiration)" if forced else "exit at the planned window"
            return _book_exit(now, book, fetched, pos, opt.bid, opt, note=note)
    else:
        why = "the held contract is not in the chain"

    # Expiration: the last snapshot minute of the expiration day, or any later session (2026-12-18 review: a position
    # that passed its expiration with no usable quote would otherwise stay "held" for ever and block every later
    # entry). Booked at max(bid, 0); with no quote for the contract that is 0, the lower bound of a long option,
    # and the note says so. Intrinsic value is shown as information only when the underlying quote is there.
    if day > expiration or (day == expiration and last_minute):
        bid = opt.bid if (opt is not None and opt.bid > 0) else 0.0
        u = chain.underlying if chain else None
        intrinsic = round(max((u.mid if u else 0.0) - pos["strike"], 0.0) * pos["qty"] * 100, 2) if u else None
        note = "expired in the book" if opt is not None else \
            "expired in the book with no quote for the contract: booked at 0, the lower bound"
        return _book_exit(now, book, fetched, pos, max(bid, 0.0), opt, note=note, intrinsic=intrinsic)

    book.set_position_status(event, "not_closed")
    u = chain.underlying if chain else None
    book.record_order(f"{event}:exit", {**_order_base(now, fetched, u), "event": event, "side": "sell",
                                        "contract": contract, "qty": pos["qty"], "status": "not_closed",
                                        "reason": why, "quote_at": _iso(opt.quote_at()) if opt else None,
                                        "price": None, "fee": None, "bid_size": opt.bid_size if opt else None,
                                        "ask_size": opt.ask_size if opt else None, "delta": opt.delta if opt else None})
    return f"exit not closed ({why}); retries next session"


def _book_exit(now: datetime, book: bk.Book, fetched: ch.Fetched, pos: dict, exit_bid: float,
               opt: ch.OptionQuote | None, *, note: str, intrinsic: float | None = None) -> str:
    event = pos["event"]
    order_id = f"{event}:exit"
    qty = pos["qty"]
    fee = round(qty * SPEC.fee_per_contract, 2)
    u = fetched.chain.underlying if fetched.chain else None
    underlying_bid = u.bid if u else None
    proceeds = qty * 100 * exit_bid
    total_fees = round((pos["entry_fee"] or 0.0) + fee, 2)
    option_pnl = round(proceeds - pos["premium_paid"] - total_fees, 2)
    stock_pnl = round(qty * 100 * (underlying_bid - pos["underlying_entry_ask"]), 2) if underlying_bid is not None else None
    # Half-spread given up crossing to the bid (mid - bid) in dollars; None when no live quote backed the exit.
    exit_spread = round(max(opt.mid - exit_bid, 0.0) * qty * 100, 2) if opt is not None else None
    ev0 = book.event(event) or {}
    base = _order_base(now, fetched, u)
    book.record_order(order_id, {**base, "event": event, "side": "sell", "contract": pos["contract"], "qty": qty,
                                 "status": "closed", "reason": note, "quote_at": _iso(opt.quote_at()) if opt else None,
                                 "price": exit_bid, "fee": fee, "bid_size": opt.bid_size if opt else None,
                                 "ask_size": opt.ask_size if opt else None, "delta": opt.delta if opt else None})
    book.record_execution(order_id, {**base, "event": event, "side": "sell", "contract": pos["contract"], "qty": qty,
                                     "price": exit_bid, "fee": fee, "quote_at": _iso(opt.quote_at()) if opt else None,
                                     "bid_size": opt.bid_size if opt else None, "ask_size": opt.ask_size if opt else None})
    book.set_position_mark(event, mark_bid=exit_bid, mark_mid=opt.mid if opt else None, mark_at=_iso(opt.quote_at()) if opt else None,
                           stale=False, days_to_expiration=None, feed="schwab-chain")
    book.set_position_status(event, "closed")
    book.upsert_event(event, {"entry_session": pos["entry_session"], "exit_session": pos["exit_session"],
                              "contract": pos["contract"], "qty": qty, "status": "closed", "reason": note,
                              "premium_paid": pos["premium_paid"], "fees": total_fees, "option_pnl": option_pnl,
                              "stock_pnl": stock_pnl, "underlying_entry_ask": pos["underlying_entry_ask"],
                              "underlying_exit_bid": underlying_bid, "expiration": pos["expiration"],
                              "intrinsic": intrinsic, "note": note, "entry_fee": pos.get("entry_fee"),
                              "entry_delta": ev0.get("entry_delta"), "entry_spread": ev0.get("entry_spread"),
                              "exit_spread": exit_spread})
    return f"{note}: sold {qty} x {pos['contract']} at bid {exit_bid} (option ${option_pnl}, stock ${stock_pnl})"
