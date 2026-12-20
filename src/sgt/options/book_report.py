"""The site's report for the simulated options book (owner brief #68, 2026-12-18): the ledger rendered to the exact
JSON contract the site reads. One concern (ledger -> report); the strategy's rules and SPEC live in ``tom_call``.

Kept apart from ``tom_call`` so the strategy module stays one concern and under ~500 lines. ``tom_call.step`` imports
this lazily to avoid an import cycle (this module imports ``tom_call`` for SPEC and the window helpers).
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from sgt.intraday.calendar import default_calendar
from sgt.options import book as bk
from sgt.options import chain as ch
from sgt.options import tom_call as tc

# Included verbatim (owner brief #68): the book is simulated and a quote is never a fill.
# The ledger keeps "open"/"closed" for a leg that acted; the site's order row says "priced" (2026-12-18 review: the
# site reader accepts only these words, and a simulated leg is a quote taken as a price, never a fill).
_ORDER_STATUS = {"open": "priced", "closed": "priced", "not_opened": "not_opened", "not_closed": "not_closed"}

LIMITATIONS = [
    "simulated: priced at quotes, no order sent, no fill observed",
    "one contract at the displayed ask / bid is assumed available; displayed size units are not verified",
    "Schwab's terms for automated storage and display of its quotes have not been read by us (their pages refuse "
    "automated reading)",
    "about 12 events a year: many months before the comparison with the underlying says anything",
    "fee is the advertised price ($0.65 per contract per side); regulatory fees are not included and not verified at a "
    "trade",
    # Owner brief #69, 2026-12-19: the precise economic claim, on the report and in the doc.
    "The turn-of-month test was run on SPY shares. It is not evidence that the call earns after option spreads, time "
    "decay and fees; this book exists to measure exactly that.",
]

DRILL_NOTE = ("machinery drill: synthetic event dates, live quotes; not a strategy event and not performance")


def _next_for_report(open_positions: list[dict], today, ec: Any) -> dict:
    if open_positions:
        p = open_positions[-1]
        return {"entry_session": p["entry_session"], "exit_session": p["exit_session"],
                "note": f"holding {p['contract']}; exit on the third session, expiration {p['expiration']}"}
    return ec.next_window(today)


def step_on(book: bk.Book, now: datetime, cal: Any = None) -> str:
    """The one-line note the runner's job reads before it starts the interpreter (2026-12-18): "daily" while a
    contract is held (a mark and a possible exit every session), else the date of the next entry session. The job
    skips the step only when this is a date after today, so a missing or stale note costs a run, never an action."""
    cal = cal or default_calendar()
    if book.open_position() is not None:
        return "daily"
    return tc.next_window(now.astimezone(tc.ET).date(), cal).get("entry_session") or "daily"


def write_step_on(report_path, book: bk.Book, now: datetime, cal: Any = None) -> None:
    from pathlib import Path
    path = Path(report_path).with_name("step_on")
    tmp = path.with_name(f".{path.name}.tmp")
    tmp.write_text(step_on(book, now, cal) + "\n")
    tmp.replace(path)


def _ratio(num: float | None, den: float | None) -> float | None:
    return round(num / den, 4) if (num is not None and den) else None


def _event_row(e: dict) -> dict:
    """One event with its performance on both bases and its explicit cost lines (owner brief #69). Premium capital =
    premium paid + entry fee; underlying exposure = contracts x 100 x the underlying ask at entry. The broker-reported
    delta is kept only as a labelled vendor figure; null when the chain gave none."""
    premium = e.get("premium_paid")
    entry_fee = e.get("entry_fee")
    total_fees = e.get("fees")
    pnl = e.get("option_pnl")
    qty = e.get("qty")
    uea = e.get("underlying_entry_ask")
    exposure = round(qty * 100 * uea, 2) if (qty and uea) else None
    premium_capital = round((premium or 0.0) + (entry_fee or 0.0), 2) if premium is not None else None
    option_max_loss = round((premium or 0.0) + (total_fees or 0.0), 2) if premium is not None else None
    return {"event": e["event"], "entry_session": e["entry_session"], "exit_session": e["exit_session"],
            "contract": e["contract"], "qty": qty, "status": e["status"], "premium_paid": premium,
            "entry_fee": entry_fee, "fees": total_fees, "option_pnl": pnl, "stock_pnl": e.get("stock_pnl"),
            "return_on_premium": _ratio(pnl, premium_capital), "return_on_exposure": _ratio(pnl, exposure),
            "option_capital": premium_capital, "option_max_loss": option_max_loss,
            "stock_capital": exposure, "stock_max_loss": exposure, "underlying_exposure": exposure,
            "broker_delta": e.get("entry_delta"), "entry_spread": e.get("entry_spread"),
            "exit_spread": e.get("exit_spread"), "underlying_entry_ask": uea,
            "underlying_exit_bid": e.get("underlying_exit_bid")}


def _comparison(event_rows: list[dict]) -> dict:
    closed = [r for r in event_rows if r["status"] == "closed"]
    option_net = round(sum(r["option_pnl"] for r in closed if r["option_pnl"] is not None), 2)
    stock_net = round(sum(r["stock_pnl"] for r in closed if r["stock_pnl"] is not None), 2)
    premium_capital = round(sum(r["option_capital"] for r in closed if r["option_capital"] is not None), 2)
    exposure = round(sum(r["underlying_exposure"] for r in closed if r["underlying_exposure"] is not None), 2)
    opt_max_loss = round(sum(r["option_max_loss"] for r in closed if r["option_max_loss"] is not None), 2)
    stock_capital = round(sum(r["stock_capital"] for r in closed if r["stock_capital"] is not None), 2)
    rop = [r["return_on_premium"] for r in closed if r["return_on_premium"] is not None]
    note = (f"{len(closed)} event(s) closed; the option vs the same notional of SPY shares from the same two snapshots. "
            + (f"Return on premium (leverage, not selection): {', '.join(f'{r:+.1%}' for r in rop)}."
               if rop else "Return on premium (leverage, not selection) is reported once an event closes.")
            + " Same-notional matches the exposure, not the capital at risk: the option risks "
              f"${opt_max_loss:,.0f} (premium + fees), the shares ${stock_capital:,.0f} (the full notional).")
    return {"events_closed": len(closed), "option_net": option_net, "stock_net": stock_net,
            "premium_capital": premium_capital, "underlying_exposure": exposure,
            "return_on_premium": _ratio(option_net, premium_capital),
            "return_on_exposure": _ratio(option_net, exposure),
            "option_max_loss": opt_max_loss, "stock_capital": stock_capital, "note": note}


def _entry_verdict(o: dict | None, passed: bool) -> tuple[str, str]:
    if not passed:
        return "incomplete", "the entry session has not closed yet"
    if o is None:
        return "problem", "no entry record was written for this session"
    status, reason = o.get("status"), o.get("reason")
    if status in ("open", "closed"):
        return "verified", "entry recorded (priced)"
    if status == "not_opened" and ch.is_unavailable(reason):
        return "problem", f"entry not opened, {reason}"      # no data is a problem to report, never a clean refusal
    if status == "not_opened" and reason:
        return "verified", f"entry not opened: {reason}"
    return "problem", f"entry record present but no reason (status {status})"


def _exit_verdict(ev: dict | None, o: dict | None, passed: bool) -> tuple[str, str]:
    if not passed:
        return "incomplete", "the exit session has not closed yet"
    if ev is None:
        return "verified", "no event for this window (nothing was entered)"
    if ev.get("status") == "not_opened":
        return "verified", "no position to exit (the entry was not opened)"
    if ev.get("status") == "closed":
        return "verified", "exit recorded (closed)"
    if o is not None and o.get("status") == "closed":
        return "verified", "exit recorded (closed)"
    if o is not None and o.get("status") == "not_closed" and ch.is_unavailable(o.get("reason")):
        return "problem", f"exit not closed, retried next session, {o['reason']}"
    if o is not None and o.get("status") == "not_closed" and o.get("reason"):
        return "verified", f"exit not closed, retried next session: {o['reason']}"
    return "problem", "the position is still held but no exit record was written for this session"


def _verify(book: bk.Book, now: datetime, ec: Any, lookback_days: int = 14) -> tuple[list[dict], list[str]]:
    """For each registered / drill entry and exit session in the recent lookback whose snapshot has closed, the one
    record the ledger should hold. Three answers only: verified / problem / incomplete (not closed yet). A problem is
    surfaced in the report's errors and, through ``digest.options_needs``, in the nightly 'needs you' block."""
    from datetime import timedelta
    checks: list[dict] = []
    problems: list[str] = []
    today = now.astimezone(tc.ET).date()
    by_id = {e["event"]: e for e in book.events()}
    for d in range(lookback_days, -1, -1):
        day = today - timedelta(days=d)
        role = ec.role(day)
        if role not in ("entry", "exit"):
            continue
        win = ec.snapshot_window(day)
        if win is None:
            continue
        _due, close = win
        passed = now >= close
        if role == "entry":
            key = ec.event_for_entry(day)
            state, detail = _entry_verdict(book.order(f"{key}:entry"), passed)
        else:
            key = ec.event_for_exit(day)
            state, detail = _exit_verdict(by_id.get(key), book.order(f"{key}:exit"), passed)
        checks.append({"session": day.isoformat(), "role": role, "state": state, "detail": detail})
        if state == "problem":
            problems.append(f"{ec.kind} {role} session {day.isoformat()}: {detail}")
    return checks, problems


def build_report(book: bk.Book, now: datetime, cal: Any = None, *, extra_errors: list[str] | None = None,
                 switched_off: bool = False, kind: str = "book", events: Any = None) -> dict:
    cal = cal or default_calendar()
    ec = events or tc.book_calendar(cal)
    kind = getattr(ec, "kind", kind)
    today = now.astimezone(tc.ET).date()
    positions = book.positions()
    open_positions = [p for p in positions if p["status"] in ("open", "not_closed")]
    events_rows = book.events()
    orders = book.orders()
    marks = book.marks()

    realized = round(sum(e["option_pnl"] for e in events_rows
                         if e["status"] == "closed" and e["option_pnl"] is not None), 2)
    cost_open = unreal = mark_val = fees_open = 0.0
    pos_out: list[dict] = []
    for p in open_positions:
        basis = (p["premium_paid"] or 0.0) + (p["entry_fee"] or 0.0)
        mv = (p["qty"] or 0) * 100 * (p["mark_bid"] or 0.0)
        cost_open += basis
        mark_val += mv
        unreal += mv - basis
        fees_open += p["entry_fee"] or 0.0
        exposure = round((p["qty"] or 0) * 100 * (p["underlying_entry_ask"] or 0.0), 2)
        pos_out.append({"contract": p["contract"], "underlying": p["underlying"], "type": "CALL", "strike": p["strike"],
                        "expiration": p["expiration"], "multiplier": p["multiplier"], "qty": p["qty"],
                        "entry_price": p["entry_price"], "entry_at": p["entry_at"], "mark_bid": p["mark_bid"],
                        "mark_mid": p["mark_mid"], "mark_at": p["mark_at"], "feed": p["feed"],
                        "stale": bool(p["mark_stale"]), "unrealized": round(mv - basis, 2),
                        "days_to_expiration": p["days_to_expiration"], "broker_delta": p["entry_delta"],
                        "underlying_exposure": exposure, "underlying_entry_ask": p["underlying_entry_ask"]})
    cash = round(tc.SPEC.capital + realized - cost_open, 2)
    value = round(cash + mark_val, 2)
    fees_total = round(sum(e["fees"] for e in events_rows
                          if e["status"] == "closed" and e["fees"] is not None) + fees_open, 2)

    event_out = [_event_row(e) for e in events_rows]
    comparison = _comparison(event_out)

    checks, problems = _verify(book, now, ec)

    state = "flat"
    if open_positions:
        state = "stale" if any(p["mark_stale"] for p in open_positions) else "open"
    nxt = _next_for_report(open_positions, today, ec)
    if switched_off:
        nxt = {**nxt, "note": "the book is switched off (OFF file present); step takes no action. " + nxt["note"]}

    limitations = list(LIMITATIONS)
    errors = list(extra_errors or []) + problems
    out = {
        "rule": tc.RULE, "kind": kind, "generated_at": now.astimezone(timezone.utc).isoformat(timespec="seconds"),
        "strategy": {"key": tc.SPEC.key, "name": tc.SPEC.name, "underlying": tc.SPEC.underlying, "spec": tc.spec_rows()},
        "capital": tc.SPEC.capital, "cash": cash, "value": value, "state": state, "next": nxt,
        "positions": pos_out,
        "orders": [{"id": o["id"], "event": o["event"], "contract": o["contract"],
                    "side": str(o["side"] or "").upper(), "qty": o["qty"],
                    "status": _ORDER_STATUS.get(o["status"]), "reason": o["reason"], "decided_at": o["decided_at"],
                    "quote_at": o["quote_at"], "price": o["price"], "fee": o["fee"],
                    "underlying_bid": o["underlying_bid"], "underlying_ask": o["underlying_ask"]} for o in orders],
        "events": event_out,
        "marks": [{"session": m["session"], "value": m["value"], "day": m["day_label"], "quote_at": m["quote_at"],
                   "stale": bool(m["stale"])} for m in marks],
        "realized": realized, "unrealized": round(unreal, 2), "fees": fees_total,
        "comparison": comparison, "checks": checks,
        "limitations": limitations, "errors": errors,
    }
    if kind == "drill":
        out["kind_note"] = DRILL_NOTE
    return out
