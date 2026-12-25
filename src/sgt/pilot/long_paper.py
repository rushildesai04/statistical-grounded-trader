"""Megacap long stock picks sent to a broker PAPER venue (owner brief #70, 2026-12-19).

What this is: the execution rehearsal of the registered standalone long-only forward test
(docs/findings/prereg_megacap_long_forward_2026-11-13.md, simulated book ``megacap_long``). It decides NOTHING. It
reads the weights the simulated book's own orders give (the +1 calls of both forward sets, 1/N each, the -5% stop,
"no live decision = flat": all of that is already inside those orders) and turns the same weights into whole-share
orders at a paper venue. The registration, the deciding ledger (``sgt.megacap.longonly``) and the simulated book are
not touched and never read anything from here.

What is recorded, per order: the intended order (decision mark, limit, shares) BEFORE anything is sent, the broker's
acknowledgment, cumulative fills, the terminal state, and after every pass a reconciliation of this ledger's shares
against the broker's. ``compare`` lays the result beside the simulated book (close print vs the paper venue's fill).

Execution conventions (this layer's own, not decision rules; each is a recorded difference from the simulated book):
- the book fills at the official close; the order here is a marketable DAY limit sent in the last minutes, 0.2%
  through the last trade (a market-on-close order cannot be used: its cutoff is before the 15:50 decision);
- whole shares on this rehearsal's own equity (BASE at the start, then cash + shares at marks);
- a call that is renewed keeps its shares; it is resized only when the difference is worth RESIZE_BAND of the leg
  (the book holds weights constant, which is a daily resize at no cost);
- one order per symbol, session and slot: an order the venue did not fill is recorded unfilled, never chased.

Fail closed: no venue = plan mode (intended orders are recorded and assumed filled at the decision mark, labelled as
such, in a file of its own); a symbol outside the decision universe, a missing mark, an order above the leg cap or a
reconciliation mismatch stops entries (exits continue). The venue class itself refuses anything but the paper host.
"""
from __future__ import annotations

import inspect
import json
import logging
import math
import re
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Any, Callable

from sgt.core.interfaces import BrokerRejectedError
from sgt.core.types import OrderIntent, OrderStatus, OrderType, Side, TimeInForce
from sgt.ops import book, model_books
from sgt.ops.store import OpsStore, iso, utcnow
from sgt.pilot.executor import tick

log = logging.getLogger(__name__)

BOOK = "megacap_long"
RULE = "long-paper-v1 2026-12-19"
BASE = 100_000.0                 # the simulated book's own starting value, so the two are compared like for like
THROUGH = 0.002                  # limit sits 0.2% through the decision mark (same as the turn-of-month pilot)
MAX_FROM_MARK = 0.02
MIN_TRADE = 50.0                 # dollars: a smaller difference is not an order
RESIZE_BAND = 0.10               # a renewed call is resized only when off by this share of its leg
LEG_CAP = 0.10                   # one order may not exceed this share of equity (a 1/21 leg is 4.8%)
GROSS_CAP = 1.0                  # the targets together may not exceed the equity (long only, no leverage)
LIVE_SLOT = timedelta(minutes=10)        # = sms_control.LIVE_SLOT: the book's own orders are written in it
CUTOFF = timedelta(seconds=75)           # nothing new is sent this close to the bell
OPEN_AFTER = timedelta(seconds=60)       # next-open exits: sent from one minute after the open ...
OPEN_SLOT = timedelta(minutes=20)        # ... for this long
UNSENT_AFTER = timedelta(minutes=2)
KILL = "lp_kill"
OPEN_STATES = ("intended", "working", "unknown")
TERMINAL = {OrderStatus.CANCELED: "canceled", OrderStatus.REJECTED: "rejected", OrderStatus.EXPIRED: "expired"}
_SYM = re.compile(r"[A-Z][A-Z0-9.]{0,9}")

SCHEMA = """
CREATE TABLE IF NOT EXISTS lp_orders(
  client_order_id TEXT PRIMARY KEY, session TEXT NOT NULL, slot TEXT NOT NULL, symbol TEXT NOT NULL,
  side TEXT NOT NULL, qty INTEGER NOT NULL, mark REAL NOT NULL, limit_price REAL NOT NULL, weight REAL NOT NULL,
  mode TEXT NOT NULL, status TEXT NOT NULL, broker_order_id TEXT, ack_status TEXT, ack_at TEXT,
  filled_qty INTEGER NOT NULL DEFAULT 0, avg_price REAL, first_fill_at TEXT, done_at TEXT, reason TEXT,
  intended_at TEXT NOT NULL, updated_at TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS ix_lp_orders_session ON lp_orders(session, status);
CREATE TABLE IF NOT EXISTS lp_positions(symbol TEXT PRIMARY KEY, qty INTEGER NOT NULL, cost REAL NOT NULL,
  updated_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS lp_passes(
  id INTEGER PRIMARY KEY AUTOINCREMENT, session TEXT NOT NULL, slot TEXT NOT NULL, at TEXT NOT NULL,
  mode TEXT NOT NULL, outcome TEXT NOT NULL, targets TEXT, equity REAL, sent INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS lp_recon(
  id INTEGER PRIMARY KEY AUTOINCREMENT, at TEXT NOT NULL, ok INTEGER NOT NULL, problems TEXT NOT NULL,
  others INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS lp_nav(session TEXT PRIMARY KEY, equity REAL NOT NULL, cash REAL NOT NULL,
  marks TEXT NOT NULL, at TEXT NOT NULL);
"""


class Refused(Exception):
    """An order this rehearsal must not send; ``str(e)`` is the recorded reason."""


@dataclass(frozen=True)
class Leg:
    symbol: str
    side: str            # BUY / SELL
    qty: int
    mark: float
    limit: float
    weight: float        # the simulated book's target weight for the symbol


def init(db: OpsStore) -> None:
    with db.tx() as c:
        for stmt in filter(str.strip, SCHEMA.split(";")):
            c.execute(stmt)


def order_id(session: date, slot: str, symbol: str) -> str:
    if slot not in ("close", "open") or not _SYM.fullmatch(symbol):
        raise ValueError(f"bad order id part {slot!r} {symbol!r}")
    return f"lp:{session:%Y%m%d}:{slot}:{symbol}"


# --------------------------------------------------------------------------- the simulated book's targets
def book_targets(ops: OpsStore, session: date, slot: str) -> tuple[dict[str, float] | None, str]:
    """The weights the simulated book holds once every order of its own that is due by this slot has filled.

    ``close``: only after the book's live-slot step recorded what it did for ``session`` (applied / closed / failed
    with its last-resort closes); before that the book has not spoken and nothing is sent. ``open``: only when the
    book has an exit scheduled at this session's official open (the next-open recovery rule). Returns (None, why)
    when there is nothing to act on. Weights are read, never recomputed: the book's orders ARE the decision."""
    day = session.isoformat()
    h = dict(book.holdings(ops, BOOK)[0])
    with ops.read() as c:
        rows = c.execute("SELECT symbol, target, fill_session, fill_at FROM book_orders WHERE strategy=? AND "
                         "status='scheduled' AND fill_session<=? ORDER BY fill_session, id", (BOOK, day)).fetchall()
    if slot == "close":
        st = model_books.state(ops, BOOK, session)
        if st is None:
            return None, "the book's live-slot step has not recorded this session yet"
        for o in rows:
            h[o["symbol"]] = float(o["target"])
        why = f"book step {st.get('state')}"
    else:
        due = [o for o in rows if o["fill_session"] == day and (o["fill_at"] or "close") == book.AT_OPEN]
        if not due:
            return None, "the book has no exit scheduled at this open"
        for o in rows:
            if o["fill_session"] < day or (o["fill_at"] or "close") == book.AT_OPEN:
                h[o["symbol"]] = float(o["target"])
        why = "next-open exits: " + ", ".join(sorted(o["symbol"] for o in due))
    out = {s: w for s, w in h.items() if abs(w) > book.EPS}
    if any(w < 0 for w in out.values()):
        return None, "the book shows a short weight; this rehearsal is long only (refused, nothing sent)"
    return out, why


# --------------------------------------------------------------------------- ledger arithmetic
def positions(db: OpsStore) -> dict[str, tuple[int, float]]:
    with db.read() as c:
        return {r["symbol"]: (r["qty"], r["cost"]) for r in
                c.execute("SELECT symbol, qty, cost FROM lp_positions WHERE qty != 0 ORDER BY symbol")}


def cash(db: OpsStore) -> float:
    """BASE less what filled buys paid plus what filled sells received (the paper venue charges no commission)."""
    with db.read() as c:
        rows = c.execute("SELECT side, filled_qty, avg_price FROM lp_orders WHERE filled_qty>0 AND avg_price "
                         "IS NOT NULL").fetchall()
    return BASE + sum((1 if r["side"] == "SELL" else -1) * r["filled_qty"] * r["avg_price"] for r in rows)


def equity(db: OpsStore, marks: dict[str, float]) -> float:
    """Cash plus shares at ``marks``; a holding with no mark counts at its cost (said in the pass record)."""
    return cash(db) + sum(q * (marks.get(s) or cost) for s, (q, cost) in positions(db).items())


def _fill(db: OpsStore, cid: str, cum: int, avg: float, now: datetime) -> int:
    """Apply a fill report by cumulative quantity; a replay applies nothing. Returns the newly applied shares."""
    with db.tx() as c:
        o = c.execute("SELECT * FROM lp_orders WHERE client_order_id=?", (cid,)).fetchone()
        if o is None or cum > o["qty"] or not math.isfinite(avg) or avg <= 0:
            raise ValueError(f"bad fill for {cid}: {cum} @ {avg}")
        delta = cum - o["filled_qty"]
        if delta <= 0:
            return 0
        px = (cum * avg - o["filled_qty"] * (o["avg_price"] or 0.0)) / delta
        p = c.execute("SELECT qty, cost FROM lp_positions WHERE symbol=?", (o["symbol"],)).fetchone()
        old, cost = (p["qty"], p["cost"]) if p else (0, 0.0)
        new = old + delta if o["side"] == "BUY" else old - delta
        if new < 0:
            raise ValueError(f"fill {cid} would leave {o['symbol']} short")
        if o["side"] == "BUY":
            cost = (old * cost + delta * px) / new
        c.execute("INSERT INTO lp_positions(symbol, qty, cost, updated_at) VALUES (?,?,?,?) ON CONFLICT(symbol) DO "
                  "UPDATE SET qty=excluded.qty, cost=excluded.cost, updated_at=excluded.updated_at",
                  (o["symbol"], new, cost if new else 0.0, iso(now)))
        done = cum == o["qty"]
        c.execute("UPDATE lp_orders SET filled_qty=?, avg_price=?, status=?, first_fill_at=COALESCE(first_fill_at, ?),"
                  " done_at=COALESCE(done_at, ?), updated_at=? WHERE client_order_id=?",
                  (cum, avg, "filled" if done else o["status"], iso(now), iso(now) if done else None, iso(now), cid))
        return delta


def _close(db: OpsStore, cid: str, status: str, reason: str, now: datetime) -> None:
    with db.tx() as c:
        c.execute("UPDATE lp_orders SET status=?, reason=?, done_at=?, updated_at=? WHERE client_order_id=? AND "
                  "status IN ('intended','working','unknown')", (status, reason[:300], iso(now), iso(now), cid))


# --------------------------------------------------------------------------- planning (pure)
def plan(targets: dict[str, float], held: dict[str, int], marks: dict[str, float], eq: float,
         exits_only: bool = False) -> tuple[list[Leg], list[str]]:
    """Whole-share orders that move ``held`` to ``targets`` x ``eq``. Returns (legs, notes). Exits first.

    A held symbol with no mark cannot be priced: it is named in the notes and left (never sold blind). A target
    with no mark is skipped and named. Gross above GROSS_CAP refuses every entry (the targets are not this book's)."""
    legs: list[Leg] = []
    notes: list[str] = []
    gross = sum(w for w in targets.values() if w > 0)
    entries_ok = gross <= GROSS_CAP + 1e-9 and math.isfinite(eq) and eq > 0
    if not entries_ok:
        notes.append(f"entries refused: targets sum to {gross:.2f} of equity {eq:,.0f}")
    for s in sorted(set(held) | set(targets)):
        have, w = held.get(s, 0), targets.get(s, 0.0)
        if not _SYM.fullmatch(s):
            notes.append(f"{s!r}: not a valid symbol, skipped")
            continue
        px = marks.get(s)
        if px is None or not math.isfinite(px) or px <= 0:
            if have or w > 0:
                notes.append(f"{s}: no price, no order")
            continue
        want = int(eq * w // px) if w > 0 and entries_ok else (0 if w <= 0 else have)
        diff = want - have
        if diff == 0:
            continue
        if want > 0 and have > 0 and abs(diff) * px < max(MIN_TRADE, RESIZE_BAND * w * eq):
            continue                                       # renewed call, inside the band: shares kept
        if diff > 0:
            if exits_only:
                continue
            if diff * px < MIN_TRADE:
                continue
            if diff * px > LEG_CAP * eq + 1e-9:
                notes.append(f"{s}: buy of ${diff * px:,.0f} is over the leg cap, refused")
                continue
            legs.append(Leg(s, "BUY", diff, px, tick(px * (1 + THROUGH), up=True), w))
        else:
            legs.append(Leg(s, "SELL", -diff, px, tick(px * (1 - THROUGH), up=False), w))
    legs.sort(key=lambda g: (g.side != "SELL", g.symbol))
    return legs, notes


# --------------------------------------------------------------------------- the rehearsal
class LongPaper:
    """``venue`` = a paper venue (``paper_venue.AlpacaPaperVenue``, ``webull_venue.WebullPaperVenue``) or None: plan
    mode, nothing is sent. Which one is chosen in ``sgt.pilot.venues``."""

    def __init__(self, db: OpsStore, venue: Any | None, *, clock: Callable[[], datetime] = utcnow) -> None:
        self.db, self.venue, self.clock = db, venue, clock
        self.mode = "venue" if venue is not None else "plan"
        init(db)

    # ---- one pass
    async def run_pass(self, ops: OpsStore, marks_fn: Callable[[list[str]], dict[str, float]], slot: str,
                       session: date) -> dict:
        """Sync, reconcile, then send what the simulated book's weights need in ``slot``. Idempotent: a second pass
        of the same slot finds every order already recorded and sends nothing."""
        now = self.clock()
        await self.sync()
        problems = await self.reconcile()
        targets, why = book_targets(ops, session, slot)
        if targets is None:
            return self._pass(session, slot, now, f"nothing to do: {why}", None, None, 0)
        held = {s: q for s, (q, _) in positions(self.db).items()}
        marks = marks_fn(sorted(set(held) | set(targets)))
        eq = equity(self.db, marks)
        killed = self.db.flag(KILL) == "1"
        legs, notes = plan(targets, held, marks, eq, exits_only=slot == "open" or killed)
        if killed:
            notes.append("entries stopped: this ledger and the broker disagreed (reconciliation); exits continue")
        sent = 0
        for leg in legs:
            try:
                sent += await self._order(session, slot, leg, now)
            except Refused as e:
                notes.append(f"{leg.symbol}: {e}")
        outcome = f"{why}; {sent} order(s) " + ("sent" if self.mode == "venue" else "planned (nothing sent)")
        if notes or problems:
            outcome += "; " + "; ".join(notes + problems)
        return self._pass(session, slot, now, outcome, targets, eq, sent)

    def _pass(self, session: date, slot: str, now: datetime, outcome: str, targets: dict | None, eq: float | None,
              sent: int) -> dict:
        with self.db.tx() as c:
            c.execute("INSERT INTO lp_passes(session, slot, at, mode, outcome, targets, equity, sent) VALUES "
                      "(?,?,?,?,?,?,?,?)", (session.isoformat(), slot, iso(now), self.mode, outcome[:1000],
                                            json.dumps(targets, sort_keys=True) if targets is not None else None,
                                            eq, sent))
        return {"session": session.isoformat(), "slot": slot, "mode": self.mode, "outcome": outcome, "sent": sent}

    async def _order(self, session: date, slot: str, leg: Leg, now: datetime) -> int:
        """Record the intended order, then send it. Returns 1 when a new order was recorded, 0 when it existed."""
        cid = order_id(session, slot, leg.symbol)
        if abs(leg.limit / leg.mark - 1) > MAX_FROM_MARK:
            raise Refused(f"limit {leg.limit} too far from last {leg.mark}")
        if leg.side == "SELL" and leg.qty > positions(self.db).get(leg.symbol, (0, 0.0))[0]:
            raise Refused("sell exceeds this ledger's own shares")
        with self.db.tx() as c:
            if c.execute("SELECT 1 FROM lp_orders WHERE client_order_id=?", (cid,)).fetchone():
                return 0
            c.execute("INSERT INTO lp_orders(client_order_id, session, slot, symbol, side, qty, mark, limit_price, "
                      "weight, mode, status, intended_at, updated_at) VALUES (?,?,?,?,?,?,?,?,?,?,'intended',?,?)",
                      (cid, session.isoformat(), slot, leg.symbol, leg.side, leg.qty, leg.mark, leg.limit, leg.weight,
                       self.mode, iso(now), iso(now)))
        if self.venue is None:                              # plan mode: assumed filled at the decision mark, labelled
            with self.db.tx() as c:
                c.execute("UPDATE lp_orders SET status='working', ack_status='planned: not sent' WHERE "
                          "client_order_id=?", (cid,))
            _fill(self.db, cid, leg.qty, leg.mark, now)
            return 1
        await self._submit(cid)
        return 1

    def _intent(self, row: Any) -> OrderIntent:
        return OrderIntent(
            client_order_id=row["client_order_id"], account_id=self.venue.account_id, symbol=row["symbol"],
            side=Side.BUY if row["side"] == "BUY" else Side.SELL, qty=int(row["qty"]), order_type=OrderType.LIMIT,
            limit_price=row["limit_price"], tif=TimeInForce.DAY, extended_hours=False, strategy_id="long-paper",
            reason=row["client_order_id"], created_at=datetime.fromisoformat(row["intended_at"]))

    async def _submit(self, cid: str) -> None:
        with self.db.read() as c:
            row = c.execute("SELECT * FROM lp_orders WHERE client_order_id=?", (cid,)).fetchone()
        now = self.clock()
        try:
            ack = await self.venue.submit(self._intent(row))
        except BrokerRejectedError as e:
            _close(self.db, cid, "rejected", f"broker rejected: {type(e).__name__}: {str(e)[:200]}", now)
            return
        except Exception as e:  # noqa: BLE001 - outcome not known: kept open, resolved by sync from the broker
            log.warning("long paper submit %s: outcome unknown (%s)", cid, type(e).__name__)
            with self.db.tx() as c:
                c.execute("UPDATE lp_orders SET status='unknown', reason=?, updated_at=? WHERE client_order_id=?",
                          (f"submit outcome unknown: {type(e).__name__}", iso(now), cid))
            return
        at = self.clock()
        with self.db.tx() as c:
            c.execute("UPDATE lp_orders SET status='working', broker_order_id=?, ack_status=?, ack_at=?, updated_at=? "
                      "WHERE client_order_id=?", (ack.broker_order_id, str(ack.message)[:60], iso(at), iso(at), cid))
        if ack.status in TERMINAL:
            _close(self.db, cid, TERMINAL[ack.status], str(ack.message)[:200], at)

    # ---- broker truth
    async def sync(self) -> int:
        """Bring every open order up to date from the venue. Returns how many orders were looked at."""
        if self.venue is None:
            return 0
        with self.db.read() as c:
            rows = c.execute("SELECT * FROM lp_orders WHERE status IN ('intended','working','unknown') AND "
                             "mode='venue' ORDER BY intended_at").fetchall()
        for row in rows:
            cid, now, bid = row["client_order_id"], self.clock(), row["broker_order_id"]
            if not bid:
                prior = self.venue.lookup(cid)
                if inspect.isawaitable(prior):              # 2026-12-25: a venue may answer the lookup async
                    prior = await prior
                if prior is not None and prior[1]:
                    bid = prior[1]
                    with self.db.tx() as c:
                        c.execute("UPDATE lp_orders SET status='working', broker_order_id=?, ack_status=?, ack_at=?, "
                                  "updated_at=? WHERE client_order_id=?", (bid, "found at the broker", iso(now),
                                                                           iso(now), cid))
                elif prior is None:
                    if now - datetime.fromisoformat(row["intended_at"]) > UNSENT_AFTER:
                        _close(self.db, cid, "expired", "never reached the broker", now)
                    continue
                else:
                    continue                                # could not be confirmed either way: stays open
            ack, cum, avg = await self.venue.order_snapshot(bid, cid)
            if cum and avg:
                _fill(self.db, cid, min(cum, int(row["qty"])), avg, now)
            if ack.status in TERMINAL:
                _close(self.db, cid, TERMINAL[ack.status], str(ack.message)[:200], now)
        return len(rows)

    async def reconcile(self) -> list[str]:
        """This ledger's shares must EQUAL the broker's in every symbol it has ever traded. A difference seen twice
        with a sync between sets the stop flag: entries stop, exits continue. Other symbols in the account are
        counted, not judged (another record may hold them)."""
        if self.venue is None:
            return []
        problems: list[str] = []
        others = 0
        for _ in range(2):
            await self.sync()
            broker = await self.venue.signed_positions()
            own = {s: q for s, (q, _) in positions(self.db).items()}
            with self.db.read() as c:
                ever = {r[0] for r in c.execute("SELECT DISTINCT symbol FROM lp_orders WHERE mode='venue'")}
            problems = [f"{s}: this ledger {own.get(s, 0)}, broker {broker.get(s, 0)}" for s in sorted(ever | set(own))
                        if own.get(s, 0) != broker.get(s, 0)]
            others = sum(1 for s in broker if s not in ever and s not in own)
            if not problems:
                break
        if problems:
            self.db.set_flag(KILL, "1")
        with self.db.tx() as c:
            c.execute("INSERT INTO lp_recon(at, ok, problems, others) VALUES (?,?,?,?)",
                      (iso(self.clock()), int(not problems), json.dumps(problems), others))
        return problems

    def mark_nav(self, session: date, marks: dict[str, float], source: str) -> None:
        with self.db.tx() as c:
            c.execute("INSERT INTO lp_nav(session, equity, cash, marks, at) VALUES (?,?,?,?,?) ON CONFLICT(session) "
                      "DO UPDATE SET equity=excluded.equity, cash=excluded.cash, marks=excluded.marks, at=excluded.at",
                      (session.isoformat(), equity(self.db, marks), cash(self.db), source, iso(self.clock())))


def slot_for(now: datetime, rth_open: datetime, rth_close: datetime) -> str | None:
    """``close`` inside the book's live slot (until CUTOFF before the bell), ``open`` shortly after the open."""
    if rth_close - LIVE_SLOT <= now < rth_close - CUTOFF:
        return "close"
    if rth_open + OPEN_AFTER <= now < rth_open + OPEN_SLOT:
        return "open"
    return None
