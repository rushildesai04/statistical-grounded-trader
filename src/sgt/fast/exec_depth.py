"""Displayed size against the execution model's orders: a conservative-depth reading, PREPARED FOR REVIEW
(`exec-depth-v1 2026-12-10`). Not adopted; reads the frozen ledger and never writes it.

Owner 2026-12-10: "Address execution depth as a readiness blocker. For the 14 of 16 shorts exceeding displayed
size, report order quantity, available quantity, and unfilled uncertainty. Prepare a separately versioned
partial-fill/conservative-depth model for review. Do not invent liquidity beyond the quote or rewrite the frozen
ledger."

THE FROZEN MODEL (``exec_model`` v1, the registered baseline) fills the WHOLE order at the standing best bid or
offer one second after the decision and flags the fill "thin" when the displayed size was smaller than the order.
It keeps the flag and not the sizes. This module re-reads the same official quote at the same instants the ledger
already holds (``model.entry_at``, ``model.exit_at``) and writes down, per trade:

- the ORDER: weight x the paper book / the booked reference price, the ledger's own arithmetic from the same inputs;
- the DISPLAYED size on the side the order takes, at the entry instant and at the exit instant (shares; the
  vendor's reference: quote sizes are "in shares (round lots prior to November 3, 2025)");
- ``filled_in``  = min(order, displayed at the entry): what the quote shows could be filled at the model's price;
- ``filled_out`` = min(filled_in, displayed at the exit): what the quote shows could be closed at the model's price;
- ``entry_shortfall`` = order - filled_in: shares the frozen model fills that NO displayed quote stood for. Under
  this reading they are not opened. Their real outcome is unknown: filled deeper at a worse price, later, or never;
- ``exit_shortfall`` = filled_in - filled_out: shares that would be open with NO displayed quote to close them at
  the model's exit instant. No price is assigned to them. For a short at its stop this is the dangerous part: the
  position still has to be bought back, at a price this record does not know;
- ``priced_usd``: the result in dollars of the part displayed on BOTH sides, at the frozen model's own prices,
  less the assumed locate on that part for a short. Nothing beyond the quote is given a price.

WHAT THIS IS AND IS NOT. The percentage result per filled share is the frozen model's own: the prices do not change.
What changes is how many dollars the quote supports, and how much of each position has no displayed exit. A
displayed quote is still not a fill: it can be gone before an order arrives, and hidden size can exist; this reading
takes neither into account in either direction. It walks no book (the vendor gives the top level only), reads no
later quote, and uses no print as liquidity. An exit the frozen model did not fill at a quote (a halt's next trade,
a resting limit at a target) has no displayed size to read: ``exit_depth`` says so and the row is left out of the
both-sides figures by name. Locate fees, borrow, impact and listed fees are outside it, as they are outside the
frozen model's label.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Callable

import pandas as pd

from sgt.fast import exec_book
from sgt.fast.est_costs import LOCATE

VERSION = "exec-depth-v1 2026-12-10"
BOOK_USD = 100_000.0                       # scripts/exec_ledger.py BOOK: order size = weight x this
OUT = Path("reports/exec_model/depth_v1.jsonl")
QuoteAt = Callable[[str, pd.Timestamp], "dict | None"]


def _num(x) -> float | None:
    return float(x) if isinstance(x, (int, float)) and not isinstance(x, bool) and x == x else None


def _ts(x) -> pd.Timestamp | None:
    try:
        t = pd.Timestamp(str(x))
    except (TypeError, ValueError):
        return None
    if t is pd.NaT:
        return None
    return t.tz_localize("UTC") if t.tzinfo is None else t.tz_convert("UTC")


def _side(q: dict | None, taking: str) -> dict:
    """The displayed size an order ``taking`` "bid" (a sell) or "ask" (a buy) meets, as read; never guessed."""
    if not isinstance(q, dict):
        return {"status": "no quote on record at that instant"}
    px, size = _num(q.get(taking)), _num(q.get(f"{taking}_size"))
    if px is None or px <= 0 or size is None or size < 0:
        return {"status": "the quote has no usable price or size on that side"}
    return {"status": "read", "px": px, "displayed": size, "quote_at": str(q.get("t"))[:35]}


def trade(row: dict, weight: float | None, quote: QuoteAt, default_weight: float) -> dict:
    """One ledger row under the conservative-depth reading. ``weight``: the trade's own weight from the operations
    database (None: the default is used and the record says so). Never raises for a missing piece: each is a status."""
    m, orig = row.get("model") or {}, row.get("orig") or {}
    book, sym = row.get("book"), row.get("symbol")
    out = {"v": VERSION, "book": book, "id": row.get("id"), "symbol": sym, "session": row.get("session"),
           "ledger_label": row.get("label"), "ledger_flags": list(row.get("flags") or []),
           "ledger_net": _num(m.get("net")), "reason": m.get("reason")}
    ref = _num(orig.get("est_entry"))
    w = weight if weight is not None and weight > 0 else default_weight
    out["weight"], out["weight_source"] = w, "the trade's row" if weight is not None and weight > 0 else "default (row had none)"
    if m.get("status") != "ok" or ref is None or ref <= 0:
        return {**out, "status": "the frozen model has no priced result for this trade"}
    order = w * BOOK_USD / ref
    out["order_shares"] = round(order, 1)
    e_at, x_at, e_px, x_px = _ts(m.get("entry_at")), _ts(m.get("exit_at")), _num(m.get("entry")), _num(m.get("exit"))
    if e_at is None or x_at is None or e_px is None or x_px is None:
        return {**out, "status": "the ledger row lacks an entry or exit instant or price"}
    out["order_usd"] = round(order * e_px, 2)
    take_in, take_out = ("bid", "ask") if book == "short" else ("ask", "bid")
    if m.get("entry_how") != "quote":
        return {**out, "status": f"the frozen model's entry was not a quote fill ({m.get('entry_how')}): no displayed size to read"}
    try:
        ent = _side(quote(sym, e_at), take_in)
    except Exception as exc:  # noqa: BLE001 - external data: a failed read is a status, never a number
        ent = {"status": f"the entry quote could not be read ({type(exc).__name__})"}
    out["entry_depth"] = ent
    if ent["status"] != "read":
        return {**out, "status": "entry quote not read"}
    filled_in = min(order, ent["displayed"])
    out.update(filled_in=round(filled_in, 1), entry_shortfall=round(order - filled_in, 1),
               entry_displayed_share=round(filled_in / order, 4))
    if m.get("exit_how") != "quote":
        out["exit_depth"] = {"status": f"the frozen model's exit was not a quote fill ({m.get('exit_how')}): no displayed "
                                       "size to read"}
        return {**out, "status": "entry read; exit has no displayed size"}
    try:
        ext = _side(quote(sym, x_at), take_out)
    except Exception as exc:  # noqa: BLE001
        ext = {"status": f"the exit quote could not be read ({type(exc).__name__})"}
    out["exit_depth"] = ext
    if ext["status"] != "read":
        return {**out, "status": "entry read; exit quote not read"}
    filled_out = min(filled_in, ext["displayed"])
    per_share = (e_px - x_px) if book == "short" else (x_px - e_px)
    cost = LOCATE * filled_out * e_px if book == "short" else 0.0
    out.update(filled_out=round(filled_out, 1), exit_shortfall=round(filled_in - filled_out, 1),
               both_sides_share=round(filled_out / order, 4),
               priced_usd=round(filled_out * per_share - cost, 2),
               frozen_model_usd=round(order * e_px * (_num(m.get("net")) or 0.0), 2))
    return {**out, "status": "read"}


def _median(xs: list[float]) -> float | None:
    xs = sorted(xs)
    if not xs:
        return None
    n = len(xs)
    return xs[n // 2] if n % 2 else (xs[n // 2 - 1] + xs[n // 2]) / 2


def summary(recs: list[dict], book: str) -> dict:
    """The counted sample of ``book`` under this reading. Every count names what it is out of."""
    mine = [r for r in recs if r.get("book") == book]
    ent = [r for r in mine if (r.get("entry_depth") or {}).get("status") == "read"]
    both = [r for r in mine if r.get("status") == "read"]
    out = {"book": book, "trades": len(mine), "entry_quote_read": len(ent), "both_sides_read": len(both),
           "not_read": [f"{r.get('symbol')} #{r.get('id')}: {r.get('status')}" for r in mine if r.get("status") != "read"]}
    if ent:
        out.update(
            order_usd=round(sum(r["order_usd"] for r in ent), 0),
            entry_displayed_usd=round(sum(r["filled_in"] * r["entry_depth"]["px"] for r in ent), 0),
            orders_fully_displayed_at_entry=sum(r["entry_shortfall"] <= 0 for r in ent),
            orders_with_nothing_displayed_at_entry=sum(r["filled_in"] <= 0 for r in ent),
            median_entry_displayed_share=_median([r["entry_displayed_share"] for r in ent]),
            median_entry_displayed_usd=_median([r["entry_depth"]["displayed"] * r["entry_depth"]["px"] for r in ent]),
            sizes_all_multiples_of_100=all(r["entry_depth"]["displayed"] % 100 == 0 for r in ent))
    if both:
        out.update(
            both_sides_order_usd=round(sum(r["order_usd"] for r in both), 0),
            both_sides_displayed_usd=round(sum(r["filled_out"] * r["entry_depth"]["px"] for r in both), 0),
            orders_fully_displayed_both_sides=sum(r["entry_shortfall"] <= 0 and r["exit_shortfall"] <= 0 for r in both),
            trades_with_exit_shortfall=sum(r["exit_shortfall"] > 0 for r in both),
            exit_shortfall_usd=round(sum(r["exit_shortfall"] * r["exit_depth"]["px"] for r in both), 0),
            stops_with_exit_shortfall=sum(r["exit_shortfall"] > 0 and r.get("reason") == "stop" for r in both),
            stops=sum(r.get("reason") == "stop" for r in both),
            median_both_sides_share=_median([r["both_sides_share"] for r in both]),
            frozen_model_usd=round(sum(r["frozen_model_usd"] for r in both), 0),
            priced_usd=round(sum(r["priced_usd"] for r in both), 0))
    return out


def text(recs: list[dict], book: str) -> str:
    s = summary(recs, book)
    if not s["trades"]:
        return f"{book}: no counted trade in the ledger"
    usd = lambda v: "n/a" if v is None else f"${v:,.0f}"            # noqa: E731
    pct = lambda v: "n/a" if v is None else f"{v:.0%}"              # noqa: E731
    lines = [f"{book} book, the registered review's counted trades ({VERSION}; a reading for review, not adopted; "
             f"the frozen ledger is not changed):",
             f"  counted trades: {s['trades']}; entry quote read for {s['entry_quote_read']}; both sides read for "
             f"{s['both_sides_read']}"]
    if s["entry_quote_read"]:
        lines += [f"  entry (of the {s['entry_quote_read']} read): orders ${s['order_usd']:,.0f} in all; displayed at the "
                  f"model's price ${s['entry_displayed_usd']:,.0f} ({pct(s['entry_displayed_usd'] / s['order_usd'])}); "
                  f"fully displayed {s['orders_fully_displayed_at_entry']}; nothing displayed "
                  f"{s['orders_with_nothing_displayed_at_entry']}; median share of an order displayed "
                  f"{pct(s['median_entry_displayed_share'])}; median displayed {usd(s['median_entry_displayed_usd'])}"]
    if s["both_sides_read"]:
        lines += [f"  both sides (of the {s['both_sides_read']} read): orders ${s['both_sides_order_usd']:,.0f}; displayed at "
                  f"entry AND exit ${s['both_sides_displayed_usd']:,.0f} "
                  f"({pct(s['both_sides_displayed_usd'] / s['both_sides_order_usd'])}); fully displayed on both sides "
                  f"{s['orders_fully_displayed_both_sides']}; median share {pct(s['median_both_sides_share'])}",
                  f"  opened but with no displayed exit at the model's instant: {s['trades_with_exit_shortfall']} trades, "
                  f"${s['exit_shortfall_usd']:,.0f} of position (no price assigned); of the {s['stops']} stop exits, "
                  f"{s['stops_with_exit_shortfall']} had such a shortfall",
                  f"  dollars: frozen model (whole order at the top of the book) ${s['frozen_model_usd']:+,.0f}; the part "
                  f"displayed on both sides ${s['priced_usd']:+,.0f}. The difference is size the quote did not show, "
                  "not a different price"]
    lines += [f"  not read: {x}" for x in s["not_read"]]
    return "\n".join(lines)


def run(quote: QuoteAt, weights: dict[tuple[str, object], float], default_weight: dict[str, float],
        ledger: Path = exec_book.LEDGER, books=("short", "long")) -> list[dict]:
    """Every counted trade of the registered reviews (``exec_book._sample``: label MODELED, from REVIEW_FROM), read
    from the frozen ledger and re-read against the official quote. Returns the records; writes nothing."""
    held = {(r["book"], r["id"]): r for r in exec_book.rows(ledger)}
    out = []
    for book in books:
        for _session, tid, _net in exec_book._sample(book, ledger):
            row = held.get((book, tid))
            if row is not None:
                out.append(trade(row, weights.get((book, tid)), quote, default_weight[book]))
    return out


def write(recs: list[dict], path: Path = OUT) -> None:
    """Append the records to this reading's OWN file (one line a trade; a later line of the same trade wins)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a") as fh:
        for r in recs:
            fh.write(json.dumps(r, default=str) + "\n")
