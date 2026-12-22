"""State file and book comparison for the megacap long paper rehearsal (owner brief #70, 2026-12-19).

Reads the rehearsal ledger (``sgt.pilot.long_paper``) and, read-only, the simulated book's own records in the ops
db (``book_orders.fill_price`` = the close print the book filled at; ``book_legs`` = its dollars per name;
``book_nav``). Writes nothing but the dict it returns. Every figure names what it is: a paper venue's simulated
fill shows order handling and a quote-time price, not a real fill, queue position or liquidity.
"""
from __future__ import annotations

import json
from typing import Any

from sgt.ops.store import OpsStore, iso, utcnow
from sgt.pilot import long_paper as lp

MAX_ORDERS = 80
LIMITATIONS = [
    "paper venue: the broker's simulated fills; this shows order handling and a quote-time price, not a real fill, "
    "queue position or liquidity",
    "the simulated book fills at the official close; these orders are marketable limits sent minutes before it, so "
    "the two prices differ by design: that difference is what the comparison measures",
    "the paper venue charges no commission and applies no regulatory fee; a real account would pay the fees on sells",
    "plan mode (no account of the rehearsal's own yet): intended orders only, assumed filled at the decision mark; "
    "nothing was sent anywhere",
]


# Why an order exists (owner brief #72, 2026-12-22). The rehearsal starts flat while the book may already hold
# positions, and it resizes drifted shares: neither is a decision the book made that day. Derived from the book's own
# order record (never deleted), so it holds for orders recorded before this label existed.
STRATEGY = "strategy order (the book wrote its own order for this symbol on this session)"
CATCH_UP = "catch-up to a holding the book already had (initialization / resize, not a signal of this session)"


def order_kind(ops: OpsStore, symbol: str, session: str) -> str:
    with ops.read() as c:
        own = c.execute("SELECT 1 FROM book_orders WHERE strategy=? AND symbol=? AND fill_session=? LIMIT 1",
                        (lp.BOOK, symbol, session)).fetchone()
    return STRATEGY if own is not None else CATCH_UP


def _orders(db: OpsStore, n: int = MAX_ORDERS, ops: OpsStore | None = None) -> list[dict]:
    with db.read() as c:
        rows = c.execute("SELECT * FROM lp_orders ORDER BY intended_at DESC LIMIT ?", (n,)).fetchall()
    out = [{k: r[k] for k in r.keys()} for r in rows]
    for o in out:
        o["kind"] = order_kind(ops, o["symbol"], o["session"]) if ops is not None else None
    return out


def compare(db: OpsStore, ops: OpsStore) -> dict:
    """Per filled order: the paper fill against the simulated book's fill price for the same symbol and session.

    ``cost_bp`` > 0 = the paper fill was worse than the book's close print (bought higher / sold lower). Orders of
    the open slot are compared with the book's open-exit price. An order the book has not settled yet (no fill
    price) is counted as pending, never guessed.

    2026-12-22 (first production pass, 12-21): the rehearsal starts flat while the book already holds positions, so
    its first orders bring it up to holdings the book bought on EARLIER sessions. The book has no order of its own for
    that symbol and session, so there is no print to compare with and there never will be: such an order is counted
    as ``no_book_order`` (not comparable), not as awaiting a settlement that cannot come."""
    with db.read() as c:
        orders = c.execute("SELECT * FROM lp_orders ORDER BY session, symbol").fetchall()
        navs = c.execute("SELECT session, equity FROM lp_nav ORDER BY session").fetchall()
    rows: list[dict] = []
    pending = unfilled = no_book = 0
    for o in orders:
        if not o["filled_qty"] or not o["avg_price"]:
            unfilled += o["status"] in ("canceled", "rejected", "expired")
            continue
        with ops.read() as c:
            b = c.execute("SELECT fill_price, fill_at FROM book_orders WHERE strategy=? AND symbol=? AND "
                          "fill_session=? AND status='filled' AND fill_price IS NOT NULL ORDER BY id DESC LIMIT 1",
                          (lp.BOOK, o["symbol"], o["session"])).fetchone()
        if b is None or not b["fill_price"]:
            if order_kind(ops, o["symbol"], o["session"]) == CATCH_UP:
                no_book += 1                             # the book did not trade this symbol on this session
            else:
                pending += 1
            continue
        ref = float(b["fill_price"])
        sign = 1 if o["side"] == "BUY" else -1
        rows.append({"session": o["session"], "symbol": o["symbol"], "side": o["side"], "qty": o["filled_qty"],
                     "paper_price": round(o["avg_price"], 4), "book_price": round(ref, 4),
                     "decision_mark": round(o["mark"], 4), "mode": o["mode"],
                     "cost_bp": round(sign * (o["avg_price"] / ref - 1) * 1e4, 2),
                     "partial": o["filled_qty"] < o["qty"]})
    notional = sum(r["qty"] * r["book_price"] for r in rows)
    out: dict[str, Any] = {
        "compared_orders": len(rows), "awaiting_book_settlement": pending, "no_book_order": no_book,
        "not_filled": unfilled, "rows": rows[-40:],
        "cost_bp_weighted": (round(sum(r["cost_bp"] * r["qty"] * r["book_price"] for r in rows) / notional, 2)
                             if notional else None),
        "book_assumed_cost_bp": 5.0,
    }
    if navs:
        # Common starting point (owner brief #72, 2026-12-22): the CLOSE of the rehearsal's first session, when its
        # catch-up orders have brought it to the book's holdings. Both returns run from that close. The first
        # session itself is initialization and is in neither figure: the book held its positions all that day, the
        # rehearsal only from minutes before the close, and no earlier fill is invented for it.
        first, last = navs[0], navs[-1]
        with ops.read() as c:
            b0 = c.execute("SELECT nav FROM book_nav WHERE strategy=? AND session=?",
                           (lp.BOOK, first["session"])).fetchone()
            b1 = c.execute("SELECT nav, session FROM book_nav WHERE strategy=? AND session<=? ORDER BY session DESC "
                           "LIMIT 1", (lp.BOOK, last["session"])).fetchone()
        out["since"] = first["session"]
        out["start"] = f"close of {first['session']} (initialization session, in neither return)"
        out["sessions_since_start"] = max(len(navs) - 1, 0)
        out["paper_return"] = round(last["equity"] / first["equity"] - 1, 6) if first["equity"] else None
        out["book_return"] = (round(b1["nav"] / b0["nav"] - 1, 6) if b0 and b1 and b0["nav"] else None)
        out["book_through"] = b1["session"] if b1 else None
        out["paper_through"] = last["session"]
    return out


def state(db: OpsStore, ops: OpsStore | None, *, mode: str, account: str, marks: dict[str, float] | None = None,
          errors: list[str] | None = None) -> dict:
    """The dict written to ``reports/long_paper/state.json`` (the site and the nightly check read it)."""
    lp.init(db)
    marks = marks or {}
    pos = [{"symbol": s, "qty": q, "cost": round(cost, 4), "mark": marks.get(s),
            "value": round(q * (marks.get(s) or cost), 2)} for s, (q, cost) in lp.positions(db).items()]
    with db.read() as c:
        recon = c.execute("SELECT at, ok, problems, others FROM lp_recon ORDER BY id DESC LIMIT 1").fetchone()
        last = c.execute("SELECT session, slot, at, mode, outcome, sent FROM lp_passes ORDER BY id DESC LIMIT 6"
                         ).fetchall()
        counts = {r["status"]: r["n"] for r in c.execute("SELECT status, COUNT(*) n FROM lp_orders GROUP BY status")}
    out = {
        "rule": lp.RULE, "generated_at": iso(utcnow()), "strategy": lp.BOOK, "mode": mode, "account": account,
        "base": lp.BASE, "equity": round(lp.equity(db, marks), 2), "cash": round(lp.cash(db), 2),
        "positions": pos, "orders": _orders(db, ops=ops), "order_counts": counts,
        "passes": [{k: r[k] for k in r.keys()} for r in last],
        "reconcile": ({"at": recon["at"], "ok": bool(recon["ok"]), "problems": json.loads(recon["problems"]),
                       "other_symbols_in_account": recon["others"]} if recon else None),
        "stopped": db.flag(lp.KILL) == "1", "limitations": list(LIMITATIONS), "errors": list(errors or []),
    }
    if ops is not None:
        try:
            out["compare"] = compare(db, ops)
        except Exception as exc:  # noqa: BLE001 - the state file is still written; the gap is named
            out["compare"] = None
            out["errors"].append(f"comparison with the simulated book: {type(exc).__name__}")
    return out


def needs_lines(st: dict | None, expect_today: str | None) -> list[str]:
    """Problem lines for the nightly report: a reconciliation difference, an order whose outcome is unknown, or no
    pass recorded on a session the simulated book traded. ``st`` None = the state file is missing or unreadable."""
    if st is None:
        return ["megacap long paper rehearsal: no state file was written"]
    out = []
    rec = st.get("reconcile") or {}
    if rec and not rec.get("ok", True):
        out.append("megacap long paper rehearsal: its ledger and the paper broker disagree ("
                   + "; ".join(map(str, (rec.get("problems") or [])[:3])) + "); entries stopped")
    n = (st.get("order_counts") or {}).get("unknown", 0)
    if n:
        out.append(f"megacap long paper rehearsal: {n} order(s) with an unknown outcome at the paper broker")
    if expect_today and not any(p.get("session") == expect_today and p.get("slot") == "close"
                                for p in st.get("passes") or []):
        out.append(f"megacap long paper rehearsal: no close pass was recorded for {expect_today}")
    return out + [f"megacap long paper rehearsal: {e}" for e in (st.get("errors") or [])[:2]]
