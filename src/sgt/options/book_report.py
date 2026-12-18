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
    "fee is the advertised price, not one verified at a trade",
]


def _next_for_report(open_positions: list[dict], today, cal: Any) -> dict:
    if open_positions:
        p = open_positions[-1]
        return {"entry_session": p["entry_session"], "exit_session": p["exit_session"],
                "note": f"holding {p['contract']}; exit on the third session, expiration {p['expiration']}"}
    return tc.next_window(today, cal)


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


def build_report(book: bk.Book, now: datetime, cal: Any = None, *, extra_errors: list[str] | None = None,
                 switched_off: bool = False) -> dict:
    cal = cal or default_calendar()
    today = now.astimezone(tc.ET).date()
    positions = book.positions()
    open_positions = [p for p in positions if p["status"] in ("open", "not_closed")]
    events = book.events()
    orders = book.orders()
    marks = book.marks()

    realized = round(sum(e["option_pnl"] for e in events if e["status"] == "closed" and e["option_pnl"] is not None), 2)
    cost_open = unreal = mark_val = fees_open = 0.0
    pos_out: list[dict] = []
    for p in open_positions:
        basis = (p["premium_paid"] or 0.0) + (p["entry_fee"] or 0.0)
        mv = (p["qty"] or 0) * 100 * (p["mark_bid"] or 0.0)
        cost_open += basis
        mark_val += mv
        unreal += mv - basis
        fees_open += p["entry_fee"] or 0.0
        pos_out.append({"contract": p["contract"], "underlying": p["underlying"], "type": "CALL", "strike": p["strike"],
                        "expiration": p["expiration"], "multiplier": p["multiplier"], "qty": p["qty"],
                        "entry_price": p["entry_price"], "entry_at": p["entry_at"], "mark_bid": p["mark_bid"],
                        "mark_mid": p["mark_mid"], "mark_at": p["mark_at"], "feed": p["feed"],
                        "stale": bool(p["mark_stale"]), "unrealized": round(mv - basis, 2),
                        "days_to_expiration": p["days_to_expiration"]})
    cash = round(tc.SPEC.capital + realized - cost_open, 2)
    value = round(cash + mark_val, 2)
    fees_total = round(sum(e["fees"] for e in events if e["status"] == "closed" and e["fees"] is not None) + fees_open, 2)

    closed = [e for e in events if e["status"] == "closed"]
    option_net = round(sum(e["option_pnl"] for e in closed if e["option_pnl"] is not None), 2)
    stock_net = round(sum(e["stock_pnl"] for e in closed if e["stock_pnl"] is not None), 2)
    rop = [round(e["option_pnl"] / e["premium_paid"], 4) for e in closed
           if e["option_pnl"] is not None and e["premium_paid"]]
    cmp_note = (f"{len(closed)} event(s) closed; option vs the same notional of SPY shares from the same two snapshots. "
                + (f"Return on premium (leverage, not selection): {', '.join(f'{r:+.1%}' for r in rop)}."
                   if rop else "Return on premium (leverage, not selection) is reported once an event closes."))

    state = "flat"
    if open_positions:
        state = "stale" if any(p["mark_stale"] for p in open_positions) else "open"
    nxt = _next_for_report(open_positions, today, cal)
    if switched_off:
        nxt = {**nxt, "note": "the book is switched off (OFF file present); step takes no action. " + nxt["note"]}

    return {
        "rule": tc.RULE, "generated_at": now.astimezone(timezone.utc).isoformat(timespec="seconds"),
        "strategy": {"key": tc.SPEC.key, "name": tc.SPEC.name, "underlying": tc.SPEC.underlying, "spec": tc.spec_rows()},
        "capital": tc.SPEC.capital, "cash": cash, "value": value, "state": state, "next": nxt,
        "positions": pos_out,
        "orders": [{"id": o["id"], "event": o["event"], "contract": o["contract"],
                    "side": str(o["side"] or "").upper(), "qty": o["qty"],
                    "status": _ORDER_STATUS.get(o["status"]), "reason": o["reason"], "decided_at": o["decided_at"], "quote_at": o["quote_at"],
                    "price": o["price"], "fee": o["fee"], "underlying_bid": o["underlying_bid"],
                    "underlying_ask": o["underlying_ask"]} for o in orders],
        "events": [{"event": e["event"], "entry_session": e["entry_session"], "exit_session": e["exit_session"],
                    "contract": e["contract"], "qty": e["qty"], "status": e["status"], "premium_paid": e["premium_paid"],
                    "fees": e["fees"], "option_pnl": e["option_pnl"], "stock_pnl": e["stock_pnl"]} for e in events],
        "marks": [{"session": m["session"], "value": m["value"], "day": m["day_label"], "quote_at": m["quote_at"],
                   "stale": bool(m["stale"])} for m in marks],
        "realized": realized, "unrealized": round(unreal, 2), "fees": fees_total,
        "comparison": {"events_closed": len(closed), "option_net": option_net, "stock_net": stock_net, "note": cmp_note},
        "limitations": list(LIMITATIONS), "errors": list(extra_errors or []),
    }
