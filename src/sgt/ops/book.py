"""Approved book (2026-11-02): the owner's paper P&L, holding only what was approved by SMS.

Strategies propose target weights for a fill session (positions change at that session's close).
Exits and reductions apply automatically (blocking an exit amplifies losses; same rule as
sgt.risk.manager); entries, increases and sign flips need an approval before the deadline. The
pre-registered research records are untouched: this book is a separate ledger.

Marking: weights are held constant between fills (daily-rebalanced), close-to-close returns, 5 bp
on turnover at each fill. A missing close blocks that strategy's settlement (fail closed, reported).

2026-12-02 (owner: next-open recovery, docs/findings/model_book_recovery_proposal_2026-12-02.md): an EXIT may fill at
its session's official opening print instead of the close (``schedule_open_exits``). Such a holding earns previous
close -> open that session and nothing after; its turnover is charged at the open, the close's turnover separately.
Exits only: an entry or a resize at the open would need a second leg on the new weight, which this ledger does not
carry. The price is the opening-auction print of the stock's listing exchange, given by the caller on the same
adjustment basis as the closes (NOT a daily bar's "open": on 2026-11-30 that was 31 bp from JPM's auction print and
on 2026-12-02 59 bp from LLY's, which opened at 09:32:36). That print as the fill is an ASSUMPTION of the paper book
(a market-on-open order entered before the exchange cutoff), recorded as such by the caller. No substitute price is
ever used. Two failures are kept apart: the source of prints could not be READ (it raises): the book's settlement
stops and tries again the next night, like a missing close; the source answered and has NO print for a symbol (the
vendor's records held none for NVDA on 2026-12-01): that exit is not filled at the open; the holding is carried
through the session and closed at that session's close, as it was before this rule existed, and the order and the
night's problems say so. Books with no such order are marked exactly as before.
"""
from __future__ import annotations

import json
import math
from datetime import date, datetime, timedelta
from typing import Callable

import pandas as pd

from sgt.ops import approvals
from sgt.ops.store import OpsStore, utcnow

NAV0 = 100_000.0
COST_BP = 5.0
EPS = 1e-9

ClosesFn = Callable[[list[str], date, date], pd.DataFrame]   # index: session dates, columns: symbols
OpensFn = Callable[[list[str], date], dict[str, float]]      # one session's official opening prints; absent = none
AT_OPEN = "open"
NO_PRINT = "close:no-open-print"       # an exit meant for the open that had no opening print: filled at the close


def at_open(order) -> bool:
    return (order["fill_at"] or "close") == AT_OPEN


def holdings(db: OpsStore, strategy: str) -> tuple[dict[str, float], float, str | None]:
    with db.tx() as c:
        r = c.execute("SELECT * FROM book_nav WHERE strategy=? ORDER BY session DESC LIMIT 1", (strategy,)).fetchone()
    return (json.loads(r["holdings"]), r["nav"], r["session"]) if r else ({}, NAV0, None)


def projected(db: OpsStore, strategy: str) -> dict[str, float]:
    """Holdings after every scheduled (not yet filled) order is applied in fill order."""
    h = dict(holdings(db, strategy)[0])
    with db.tx() as c:
        for o in c.execute("SELECT symbol, target FROM book_orders WHERE strategy=? AND status='scheduled' "
                           "ORDER BY fill_session, id", (strategy,)):
            h[o["symbol"]] = o["target"]
    return {s: w for s, w in h.items() if abs(w) > EPS}


def split(cur: dict[str, float], targets: dict[str, float]) -> tuple[dict[str, float], dict[str, float]]:
    """(auto, ask): reductions/exits apply automatically; entries/increases/flips need approval."""
    auto, ask = {}, {}
    for s in sorted(set(cur) | set(targets)):
        h, t = cur.get(s, 0.0), targets.get(s, 0.0)
        if abs(t - h) <= EPS:
            continue
        if abs(t) <= EPS or (h * t > 0 and abs(t) < abs(h)):
            auto[s] = t
        elif h * t < 0:
            auto[s], ask[s] = 0.0, t
        else:
            ask[s] = t
    return auto, ask


def _insert(c, strategy: str, orders: dict[str, float], fill_session: date, source: str,
            approval_id: int | None, label: str, fill_at: str | None = None) -> None:
    for s, w in orders.items():
        c.execute("INSERT INTO book_orders(strategy, symbol, target, fill_session, source, approval_id, status, "
                  "created_at, label, fill_at) VALUES (?,?,?,?,?,?,'scheduled',?,?,?)",
                  (strategy, s, float(w), fill_session.isoformat(), source, approval_id, utcnow().isoformat(), label,
                   fill_at))


def schedule_open_exits(db: OpsStore, strategy: str, symbols: list[str], session: date, label: str,
                        source: str = "recovery") -> list[str]:
    """Schedule exits (target zero) of ``symbols`` at ``session``'s official open. Once per book and session: when
    the book already has an order at that open (written by an earlier run), nothing is written and [] is returned;
    the check and the insert share one transaction. A symbol the book does not hold is refused (ValueError): this
    function closes, it never opens. The caller decides WHEN it may be called (before the open); ``settle`` voids
    an open order whose session it has already marked."""
    already = "SELECT 1 FROM book_orders WHERE strategy=? AND fill_session=? AND fill_at=? AND status!='void'"
    key = (strategy, session.isoformat(), AT_OPEN)
    with db.tx() as c:
        if c.execute(already, key).fetchone():
            return []
    held = projected(db, strategy)
    missing = sorted(s for s in symbols if s not in held)
    if missing:
        raise ValueError(f"{strategy}: cannot exit {missing} at the open: not held")
    with db.tx() as c:
        if c.execute(already, key).fetchone():          # a concurrent run wrote them between the two looks
            return []
        _insert(c, strategy, {s: 0.0 for s in sorted(symbols)}, session, source, None, label, fill_at=AT_OPEN)
    db.audit("open_exits", strategy=strategy, symbols=sorted(symbols), fill_session=session, source=source)
    return sorted(symbols)


def fmt_targets(t: dict[str, float]) -> str:
    return ", ".join(f"{s} {'flat' if abs(w) <= EPS else ('long' if w > 0 else 'short') + f' {abs(w):.0%}'}"
                     for s, w in t.items())


def propose(db: OpsStore, send, *, strategy: str, targets: dict[str, float], fill_session: date,
            deadline: datetime, label: str, now: datetime | None = None, auto_all: bool = False) -> dict:
    """``auto_all`` (owner decision 2026-11-09 for the model books): every order is scheduled without an approval
    text; the owner is informed. Otherwise entries / increases / flips wait for an SMS approval."""
    now = now or utcnow()
    for s, w in targets.items():
        if not math.isfinite(w) or abs(w) > 1.0:
            raise ValueError(f"{strategy}: target {s}={w} outside [-1, 1]")
    auto, ask = split(projected(db, strategy), targets)
    if auto_all:
        auto, ask = {**auto, **ask}, {}
    with db.tx() as c:
        _insert(c, strategy, auto, fill_session, "auto", None, label)
    aid = None
    if ask:
        aid = approvals.request(db, send, strategy=strategy, kind="book", period=fill_session.isoformat(),
                                summary=f"{label}: enter at {fill_session:%m-%d} close: {fmt_targets(ask)}"
                                        + (f". Auto: {fmt_targets(auto)}" if auto else ""),
                                payload={"targets": ask, "fill_session": fill_session.isoformat(), "label": label},
                                expires_at=deadline, now=now)
    elif auto:
        try:
            send(f"[SGT] {label}: auto at {fill_session:%m-%d} close: {fmt_targets(auto)}")
        except Exception as exc:  # noqa: BLE001 - informational; the orders are already scheduled
            db.audit("notify_failed", strategy=strategy, error=type(exc).__name__)
    db.audit("propose", strategy=strategy, auto=auto, ask=ask, approval_id=aid, fill_session=fill_session)
    return {"auto": auto, "ask": ask, "approval_id": aid}


def apply_approved(db: OpsStore, row, now: datetime | None = None) -> str:
    """Schedule an approved book request's orders (once)."""
    if not approvals.claim(db, row["id"], now):
        return "already handled"
    p = json.loads(row["payload"])
    with db.tx() as c:
        _insert(c, row["strategy"], {s: float(w) for s, w in p["targets"].items()},
                date.fromisoformat(p["fill_session"]), "approved", row["id"], p.get("label", row["strategy"]))
    approvals.finish(db, row["id"], True, f"scheduled for {p['fill_session']} close")
    return f"scheduled for {p['fill_session']} close"


def settle(db: OpsStore, closes: ClosesFn, through: date, opens: OpensFn | None = None) -> tuple[list[dict], list[str]]:
    """Mark every strategy through ``through`` (a session whose close is final). Returns (fills, problems).
    ``opens``: one session's official opening prints, asked only for a session on which a book has an exit
    scheduled at the open; a symbol it does not return has no print (the settlement of that book stops)."""
    fills, problems = [], []
    with db.tx() as c:
        strategies = [r[0] for r in c.execute("SELECT DISTINCT strategy FROM book_orders")]
    for strat in strategies:
        h, nav, last = holdings(db, strat)
        with db.tx() as c:
            orders = c.execute("SELECT * FROM book_orders WHERE strategy=? AND status='scheduled' AND fill_session<=? "
                               "ORDER BY fill_session, id", (strat, through.isoformat())).fetchall()
        if not orders and not h:
            continue
        live = []
        for o in orders:
            if last and o["fill_session"] <= last:          # its session is already marked: never back-fill
                with db.tx() as c:
                    c.execute("UPDATE book_orders SET status='void' WHERE id=?", (o["id"],))
                problems.append(f"{strat}: {o['symbol']} order for {o['fill_session']} arrived after marking; voided")
            else:
                live.append(dict(o))
        start = date.fromisoformat(last) if last else min((date.fromisoformat(o["fill_session"]) for o in live),
                                                          default=through)
        syms = sorted(set(h) | {o["symbol"] for o in live})
        px = closes(syms, start - timedelta(days=10), through)
        days = [pd.Timestamp(i).date() for i in px.index]
        px.index = days
        if opens is None and any(at_open(o) for o in live):
            problems.append(f"{strat}: an order fills at the open and no opening prices were given; settlement stopped")
            continue
        for i, d in enumerate(days):
            if not ((d > start) if last else (d >= start)) or d > through:
                continue
            todays = [o for o in live if o["fill_session"] <= d.isoformat()]   # first close on/after its session
            # An exit at the open belongs to its own session only: it is never moved to a later open or to a close.
            refused = [o for o in todays if at_open(o) and (o["fill_session"] != d.isoformat() or abs(o["target"]) > EPS
                                                           or o["symbol"] not in h)]
            for o in refused:
                with db.tx() as c:
                    c.execute("UPDATE book_orders SET status='void' WHERE id=?", (o["id"],))
                problems.append(f"{strat}: {o['symbol']} exit at the {o['fill_session']} open could not be applied "
                                f"(not that session, not an exit, or not held); voided")
            todays = [o for o in todays if o not in refused]
            live = [o for o in live if o not in refused]
            first = [o for o in todays if at_open(o)]
            try:
                got = opens(sorted({o["symbol"] for o in first}), d) if first else {}
            except Exception as exc:  # noqa: BLE001 - reported; nothing is filled; the next settlement tries again
                problems.append(f"{strat}: opening prints of {d} could not be read ({type(exc).__name__}); "
                                f"settlement stopped")
                break
            for o in first:
                if not (math.isfinite(got.get(o["symbol"], math.nan)) and got[o["symbol"]] > 0):
                    with db.tx() as c:
                        c.execute("UPDATE book_orders SET fill_at=? WHERE id=?", (NO_PRINT, o["id"]))
                    o["fill_at"] = NO_PRINT
                    problems.append(f"{strat}: no opening print of its listing exchange for {o['symbol']} on {d}: "
                                    f"NOT closed at the open; carried through the session and closed at its close")
            first = [o for o in first if at_open(o)]
            out_at = {o["symbol"]: float(got[o["symbol"]]) for o in first}
            need = list(h) + [o["symbol"] for o in todays]
            prev = days[i - 1] if i > 0 else None
            if any(s not in px.columns or not (px.at[d, s] > 0) for s in need) or \
                    (h and (prev is None or any(not (px.at[prev, s] > 0) for s in h))):
                problems.append(f"{strat}: missing close on {d} for {need}; settlement stopped")
                break
            # a holding exited at the open earns previous close -> open; every other one close to close, as before
            move = {s: out_at.get(s, px.at[d, s]) / px.at[prev, s] - 1 for s in h}
            r = sum(w * move[s] for s, w in h.items()) if h else 0.0
            mid = {s: w for s, w in h.items() if s not in out_at}          # the book between the open and the close
            new = dict(mid)
            for o in todays:
                if not at_open(o):
                    new[o["symbol"]] = o["target"]
            new = {s: w for s, w in new.items() if abs(w) > EPS}
            turnover = (sum(abs(h[s]) for s in out_at)
                        + sum(abs(new.get(s, 0) - mid.get(s, 0)) for s in set(new) | set(mid)))
            nav_new = nav * (1 + r - turnover * COST_BP / 1e4)
            with db.tx() as c:
                c.execute("INSERT INTO book_nav(strategy, session, nav, ret, holdings) VALUES (?,?,?,?,?)",
                          (strat, d.isoformat(), nav_new, nav_new / nav - 1, json.dumps(new)))
                # 2026-11-15: what each held symbol made this session, in the book's own dollars, so a trade card
                # can add up to the book exactly (sgt.ops.model_trades); same transaction as the mark it explains.
                c.executemany("INSERT INTO book_legs(strategy, session, symbol, weight, usd, close) VALUES (?,?,?,?,?,?)",
                              [(strat, d.isoformat(), s, w, w * nav * move[s], float(px.at[d, s]))
                               for s, w in h.items()])
                for o in todays:
                    price = out_at[o["symbol"]] if at_open(o) else float(px.at[d, o["symbol"]])
                    c.execute("UPDATE book_orders SET status='filled', fill_price=? WHERE id=?", (price, o["id"]))
                    fills.append({"strategy": strat, "symbol": o["symbol"], "target": o["target"],
                                  "price": price, "session": d.isoformat(), "at": "open" if at_open(o) else "close",
                                  "source": o["source"], "label": o["label"]})
            live = [o for o in live if o not in todays]
            h, nav, last = new, nav_new, d.isoformat()
    return fills, problems


# Dollars a replayed session may differ from the stored book value. Not zero: a dividend restates every earlier adjusted
# close (rounded), which moved three sessions of the first two weeks by $0.10 to $0.40 on a $100,000 book.
LEGS_TOL = 1.0


def backfill_legs(db: OpsStore, closes: ClosesFn) -> tuple[int, list[str]]:
    """Per-symbol dollars (``book_legs``) for sessions marked before the table existed (2026-11-15), replayed from
    daily closes with the book's own arithmetic. Idempotent: a session that already has its rows is left alone. Fail
    closed: a session whose replay is more than LEGS_TOL from the stored book value writes nothing and is reported
    (its cards keep the older fill-to-fill estimate). Returns (rows written, problems)."""
    written, problems = 0, []
    with db.tx() as c:
        marks: dict[str, list[dict]] = {}
        for r in c.execute("SELECT strategy, session, nav, ret, holdings FROM book_nav ORDER BY strategy, session"):
            marks.setdefault(r["strategy"], []).append(dict(r))
        have = {(r["strategy"], r["session"]) for r in c.execute("SELECT DISTINCT strategy, session FROM book_legs")}
    for strat, rows in marks.items():
        todo = [(rows[i - 1], rows[i]) for i in range(1, len(rows))
                if (strat, rows[i]["session"]) not in have and json.loads(rows[i - 1]["holdings"])]
        if not todo:
            continue
        syms = sorted({s for before, _ in todo for s in json.loads(before["holdings"])})
        first, last = date.fromisoformat(todo[0][0]["session"]), date.fromisoformat(todo[-1][1]["session"])
        px = closes(syms, first - timedelta(days=10), last)
        px.index = [pd.Timestamp(i).date().isoformat() for i in px.index]
        at = {d: i for i, d in enumerate(px.index)}
        for before, row in todo:
            d, h, new = row["session"], json.loads(before["holdings"]), json.loads(row["holdings"])
            i = at.get(d)
            prev = px.index[i - 1] if i else None              # the close before, as settle used (None: no earlier bar)
            if prev is None or row["ret"] <= -1 or any(s not in px.columns or not (px.at[d, s] > 0) or not (px.at[prev, s] > 0) for s in h):
                problems.append(f"{strat}: no closes to replay {d}; its cards keep the estimate")
                continue
            base = row["nav"] / (1 + row["ret"])               # the value the session's returns and costs ran on
            legs = [(strat, d, s, w, w * base * (px.at[d, s] / px.at[prev, s] - 1), float(px.at[d, s]))
                    for s, w in h.items()]
            turnover = sum(abs(new.get(s, 0) - h.get(s, 0)) for s in set(new) | set(h))
            off = base + sum(x[4] for x in legs) - turnover * base * COST_BP / 1e4 - row["nav"]
            if abs(off) > LEGS_TOL:
                problems.append(f"{strat}: replay of {d} does not reproduce the book (${off:+,.2f}); its cards keep the estimate")
                continue
            with db.tx() as c:
                c.executemany("INSERT OR IGNORE INTO book_legs(strategy, session, symbol, weight, usd, close) "
                              "VALUES (?,?,?,?,?,?)", legs)
            written += len(legs)
    return written, problems
