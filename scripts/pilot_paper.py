"""Execution-path rehearsal for the real-money Pilot, at the Alpaca PAPER venue (2026-12-18, owner brief #68 W4).

The real-money Pilot (src/sgt/pilot/) has never sent an order to any broker. This runs the SAME Pilot + book_real
against Alpaca's paper endpoint (real order objects, the broker's simulated fills) so order submission,
acknowledgments, cancellation, rejection, restart recovery and position reconciliation are exercised end to end.
Nothing here can reach a live / real-money endpoint: the venue refuses any adapter that is not paper (see
``sgt.pilot.paper_venue.AlpacaPaperVenue``).

Usage (run as the job user, never root):
    python scripts/pilot_paper.py run     # one rehearsal pass of book_real for TOM, auto-approved, no texts
    python scripts/pilot_paper.py check   # the lifecycle check (regular session only); 1 share of SPY, ends flat
    python scripts/pilot_paper.py state   # write reports/pilot_paper/state.json (the site reads it)

Every command does nothing when reports/pilot_paper/OFF exists. The rehearsal ledger (reports/pilot_paper/ledger.db)
and the check ledger (reports/pilot_paper/check.db) are separate files so they never mix; targets are read from the
ops db the other jobs use (reports/ops/ops.db).
"""
from __future__ import annotations

import argparse
import asyncio
import json
import logging
import os
import time
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from sgt.brokers.alpaca import AlpacaBroker
from sgt.core import runas
from sgt.core.interfaces import BrokerRejectedError
from sgt.core.secrets import get_secret
from sgt.intraday.calendar import default_calendar
from sgt.ops.store import OpsStore, iso, utcnow
from sgt.pilot import book_real, ledger
from sgt.pilot import runtime as pilot_runtime
from sgt.pilot.executor import LONG_ALLOW, Pilot, tick
from sgt.pilot.ledger import CapRefused
from sgt.pilot.paper_venue import AlpacaPaperVenue

log = logging.getLogger(__name__)
ET = ZoneInfo("America/New_York")

DIR = Path("reports/pilot_paper")
OFF = DIR / "OFF"
LEDGER_DB = DIR / "ledger.db"
CHECK_DB = DIR / "check.db"
STATE = DIR / "state.json"
CHECK_LATEST = DIR / "check_latest.json"

RULE = "pilot-paper-v1 2026-12-18"
VENUE = "alpaca paper"
MAX_SECONDS = 170.0                 # the check's wall-clock budget (< 3 minutes)
POLL_INTERVAL = 2.0                 # sleep between fill polls (polite to the shared paper account)

# Verbatim (owner brief #68): what this rehearsal does NOT prove. Surfaced on the site via state.json.
LIMITATIONS = [
    "paper venue: the broker's simulated fills; this shows order handling, not real fills, queue position or real "
    "liquidity",
    "the paper venue fills partially at random (its documentation: 10% of eligible orders): a partial fill cannot "
    "be produced on demand there and none was seen in the 2026-12-18 check; partial fills are TESTED against a "
    "simulated broker, not observed",
    "no order is sent in the paper account the monthly 60/40 paper record shares: the lifecycle check and the "
    "rehearsal pass run only in a paper account of their own (its own key pair); until one exists they refuse",
    "the real broker's own order endpoint has never been exercised: its first order is part of the activation "
    "decision",
]


# --------------------------------------------------------------------------- guards / io
def _refuse_root() -> None:
    """Refuse to run as root: runner state belongs to the job user (sgt.core.runas)."""
    geteuid = getattr(os, "geteuid", None)
    if geteuid is not None and geteuid() == 0:
        raise SystemExit("pilot_paper must not run as root: " + runas.HOW)


def _skip() -> bool:
    """True when the command must do nothing: OFF switch present."""
    if OFF.exists():
        log.info("pilot_paper: OFF file present (%s); doing nothing", OFF)
        return True
    return False


def _atomic_write_json(path: Path, obj: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(obj, indent=2, default=str), encoding="utf-8")
    os.replace(tmp, path)


def _log_send(text: str) -> None:
    """A ``send`` that only logs: the rehearsal sends no SMS (owner brief #68)."""
    log.info("pilot_paper (no text sent): %s", text)


# A paper account of the rehearsal's own (owner brief 2026-12-18 #69: "Resolve the shared-paper-account issue before
# another rehearsal ... do not repeat trades in a shared account merely to demonstrate progress"). Alpaca lets a user
# open a further paper account from the dashboard; each has its own key pair. Until both names are stored, nothing
# here sends an order: `check` and `run` refuse, `state` reads the shared account and says so.
DEDICATED_KEYS = ("alpaca_pilot_key_id", "alpaca_pilot_secret_key")
NO_OWN_ACCOUNT = ("not run: no order is sent in the paper account the 60/40 paper record shares; the rehearsal needs "
                  "a paper account of its own (key pair " + " / ".join(DEDICATED_KEYS) + " not stored)")


def _dedicated() -> bool:
    """True when the rehearsal's own paper account key pair is stored (keychain or the runner's secrets)."""
    return all(get_secret(n, required=False) for n in DEDICATED_KEYS)


def _new_broker() -> AlpacaBroker:
    if _dedicated():
        return AlpacaBroker("alpaca_paper_pilot", paper=True, key_names=DEDICATED_KEYS)
    return AlpacaBroker("alpaca_paper", paper=True)


async def _venue_or_none(broker: AlpacaBroker) -> AlpacaPaperVenue | None:
    try:
        await broker.connect()
        return AlpacaPaperVenue(broker)
    except Exception as exc:  # noqa: BLE001 - connect/guard failures are recorded, never crash the job
        log.error("pilot_paper: paper venue not available: %s", type(exc).__name__)
        return None


async def _shared_holdings(venue: AlpacaPaperVenue, ledger_db: OpsStore) -> list[str] | None:
    """The symbols the pilot may buy that this account holds for someone else (broker quantity differs from the
    pilot's own ledger). None = the broker's positions could not be read. 2026-12-18: the one paper account carries
    the monthly 60/40 paper record, whose rebalance plans from the account's SPY and cash; a rehearsal position held
    there for days would change that record's plan. The pass runs only on an account that holds nothing else in
    these symbols."""
    try:
        broker = await venue.signed_positions()
    except Exception as exc:  # noqa: BLE001 - unreadable positions = do not trade (fail closed)
        log.error("pilot_paper: broker positions unreadable: %s", type(exc).__name__)
        return None
    own: dict[str, int] = {}
    for p in ledger.positions(ledger_db):
        own[p.symbol] = own.get(p.symbol, 0) + p.qty
    return sorted(sym for sym in LONG_ALLOW if broker.get(sym, 0) != own.get(sym, 0))


# --------------------------------------------------------------------------- state.json
def _orders(ledger_db: OpsStore, n: int) -> list[dict]:
    with ledger_db.read() as c:
        rows = c.execute(
            "SELECT client_order_id, symbol, side, qty, limit_price, status, filled_qty, avg_price, created_at, "
            "updated_at, reason FROM pilot_orders ORDER BY updated_at DESC, created_at DESC LIMIT ?", (n,)).fetchall()
    return [{"client_order_id": r["client_order_id"], "symbol": r["symbol"], "side": r["side"], "qty": r["qty"],
             "limit_price": r["limit_price"], "status": r["status"], "filled_qty": r["filled_qty"],
             "avg_price": r["avg_price"], "created_at": r["created_at"], "updated_at": r["updated_at"],
             "reason": r["reason"]} for r in rows]


def _check_summary() -> dict | None:
    try:
        d = json.loads(CHECK_LATEST.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(d, dict):
        return None
    cases = [{"name": c.get("name"), "ok": bool(c.get("ok")), "detail": c.get("detail")}
             for c in d.get("cases", []) if isinstance(c, dict)]
    return {"at": d.get("at"), "cases": cases, "passed": int(d.get("passed", 0)), "total": int(d.get("total", 0))}


async def _reconcile_readonly(venue: AlpacaPaperVenue | None, ledger_db: OpsStore) -> dict:
    """Compare pilot positions with the broker's WITHOUT mutating state (same rule reconcile() uses)."""
    at = iso(utcnow())
    if venue is None:
        return {"at": at, "ok": False, "problems": ["broker not connected"]}
    try:
        broker = await venue.signed_positions()
    except Exception as exc:  # noqa: BLE001 - a snapshot must fail closed, not crash
        return {"at": at, "ok": False, "problems": [f"broker unavailable: {type(exc).__name__}"]}
    own: dict[str, int] = {}
    for p in ledger.positions(ledger_db):
        own[p.symbol] = own.get(p.symbol, 0) + p.qty
    problems = [f"{s}: pilot {q:+d}, broker {broker.get(s, 0):+d}" for s, q in sorted(own.items())
                if (q > 0 and broker.get(s, 0) < q) or (q < 0 and broker.get(s, 0) > q)]
    return {"at": at, "ok": not problems, "problems": problems}


async def _build_state(ledger_db: OpsStore, venue: AlpacaPaperVenue | None) -> dict:
    errors: list[str] = []
    ledger.init(ledger_db)
    positions = ledger.positions(ledger_db, "tom")
    syms = sorted({"SPY"} | {p.symbol for p in positions})
    try:
        marks = pilot_runtime.iex_marks(syms)
    except Exception as exc:  # noqa: BLE001 - marks are best-effort for the snapshot
        marks, _ = {}, errors.append(f"marks: {type(exc).__name__}")
    pos_out = []
    for p in positions:
        mark = marks.get(p.symbol)
        value = (mark if mark else p.cost) * p.qty
        pos_out.append({"symbol": p.symbol, "qty": p.qty, "cost": round(p.cost, 4),
                        "mark": round(mark, 4) if mark else None, "value": round(value, 2)})
    recon = await _reconcile_readonly(venue, ledger_db)
    if not recon["ok"] and venue is None:
        errors.append("reconcile: broker not connected")
    return {
        "rule": RULE, "generated_at": iso(utcnow()), "venue": VENUE, "strategy": "tom",
        "account": ("a paper account of the rehearsal's own" if _dedicated() else
                    "the paper account the 60/40 paper record shares: read only here, no order is sent in it"),
        "cap": float(ledger.SUBCAPS["tom"]), "positions": pos_out, "orders": _orders(ledger_db, 50),
        "reconcile": recon, "check": _check_summary(), "kill": ledger_db.flag(ledger.KILL_FLAG) == "1",
        "limitations": list(LIMITATIONS), "errors": errors,
    }


# --------------------------------------------------------------------------- lifecycle check
async def _poll_filled(pilot: Pilot, cid: str, deadline: float):
    """Sync until the order is terminal or the deadline passes; returns the latest ledger row."""
    while time.monotonic() < deadline:
        await pilot.sync()
        row = ledger.get(pilot.db, cid)
        if row is not None and row["status"] in ledger.TERMINAL:
            return row
        await asyncio.sleep(POLL_INTERVAL)
    await pilot.sync()
    return ledger.get(pilot.db, cid)


async def _check(pilot: Pilot, venue: AlpacaPaperVenue, check_db: OpsStore, marks: dict[str, float]) -> dict:
    """Exercise the order lifecycle with 1 share of SPY; always ends flat. Each case: ok + detail + timestamp."""
    deadline = time.monotonic() + MAX_SECONDS
    spy = float(marks["SPY"])
    stamp = utcnow().strftime("%Y%m%dT%H%M%S")               # decision id, fresh per run (no cross-run collisions)
    cases: list[dict] = []
    errors: list[str] = []

    def cid_of(leg: str) -> str:
        return ledger.order_id("tom", stamp, leg)

    async def run_case(name: str, fn):
        at = iso(utcnow())
        try:
            ok, detail = await fn()
        except Exception as exc:  # noqa: BLE001 - an unexpected failure is a recorded case, never an escape
            log.exception("pilot_paper check case %s failed", name)
            ok, detail = False, f"unexpected {type(exc).__name__}: {str(exc)[:200]}"
        cases.append({"name": name, "ok": bool(ok), "detail": str(detail)[:400], "at": at})

    # Start from a known-flat state (a prior crashed run may have left positions/orders here AND at the broker).
    try:
        if ledger.positions(check_db) or ledger.open_orders(check_db):
            await pilot.flatten(marks)
            await pilot.sync()
    except Exception as exc:  # noqa: BLE001
        errors.append(f"pre-clean: {type(exc).__name__}")
    ledger.kill(check_db, on=False)                          # flatten sets the kill flag; the check needs entries on
    start_spy = (await venue.signed_positions()).get("SPY", 0)

    # (1) accepted marketable limit buy -> acknowledged -> filled -> position 1 -> reconcile clean
    async def c1():
        cid = await pilot.place(strategy="tom", decision=stamp, leg="c1b", symbol="SPY", side="BUY", qty=1,
                                marks=marks, limit_price=tick(spy * 1.003, up=True))
        row = await _poll_filled(pilot, cid, deadline)
        if not (row and row["status"] == "filled"):
            return False, f"marketable buy not filled (status {row['status'] if row else 'missing'})"
        pos = {p.symbol: p.qty for p in ledger.positions(check_db, "tom")}
        if pos.get("SPY") != 1:
            return False, f"ledger position after fill: {pos}"
        problems = await pilot.reconcile()
        if problems:
            return False, f"reconcile not clean: {problems}"
        return True, f"acknowledged, filled 1 SPY @ {row['avg_price']}, ledger position 1, reconcile clean"

    # (2) non-marketable limit -> working -> cancel -> canceled at broker -> budget released
    async def c2():
        px = tick(spy * 0.981, up=False)                    # ~1.9% below the mark: inside the 2% rule, won't fill
        cid = await pilot.place(strategy="tom", decision=stamp, leg="c2b", symbol="SPY", side="BUY", qty=1,
                                marks=marks, limit_price=px)
        await pilot.sync()
        row = ledger.get(check_db, cid)
        during = ledger.exposure(check_db, marks, "tom")
        if row["status"] not in ledger.OPEN_STATES:
            return False, f"non-marketable order not working (status {row['status']})"
        await pilot.cancel(cid)
        row = ledger.get(check_db, cid)
        after = ledger.exposure(check_db, marks, "tom")
        if row["status"] != "canceled":
            return False, f"order not canceled at the broker (status {row['status']})"
        if after >= during - 1e-6:
            return False, f"budget not released (tom exposure {during:.0f} -> {after:.0f})"
        return True, f"working then canceled; budget released (tom exposure {during:.0f} -> {after:.0f})"

    # (3) broker-side reject handled: a sub-penny limit the venue refuses -> ledger row 'rejected', no new position
    async def c3():
        pos_before = {p.symbol: p.qty for p in ledger.positions(check_db, "tom")}
        px = round(spy, 2) + 0.001                          # sub-penny (3 dp) but within 2% of the mark
        cid = cid_of("c3b")
        try:
            await pilot.place(strategy="tom", decision=stamp, leg="c3b", symbol="SPY", side="BUY", qty=1,
                              marks=marks, limit_price=px)
        except BrokerRejectedError:
            row = ledger.get(check_db, cid)
            pos_after = {p.symbol: p.qty for p in ledger.positions(check_db, "tom")}
            if row and row["status"] == "rejected" and pos_after == pos_before:
                return True, "broker rejected the sub-penny limit; ledger row 'rejected', no new position, no escape"
            return False, f"after reject: row={row['status'] if row else None}, positions {pos_after}"
        return False, "the venue ACCEPTED a sub-penny limit (expected a broker reject) [VERIFY at the venue]"

    # (4) our own refusal before the broker: off-allowlist symbol + a limit > 2% from the mark -> CapRefused
    async def c4():
        try:
            await pilot.place(strategy="tom", decision=stamp, leg="c4b", symbol="QQQ", side="BUY", qty=1,
                              marks={**marks, "QQQ": 1.0}, limit_price=100.0)
        except CapRefused as exc:
            if ledger.get(check_db, cid_of("c4b")) is None:
                return True, f"refused before the broker (nothing sent): {str(exc)[:120]}"
            return False, "CapRefused but a ledger row was created"
        return False, "placed an off-allowlist / far-limit order (expected CapRefused)"

    # (5) restart recovery: rebuild Pilot/venue on the same ledger -> no second order at the broker; sync keeps it
    async def c5():
        c1cid = cid_of("c1b")
        row0 = ledger.get(check_db, c1cid)
        if not (row0 and row0["broker_order_id"]):
            return False, "case 1 order has no broker id to recover from"
        n_before = await venue.count_orders(c1cid)
        broker2 = _new_broker()
        try:
            venue2 = await _venue_or_none(broker2)
            if venue2 is None:
                return False, "could not rebuild the paper venue"
            pilot2 = Pilot(check_db, venue2, adapter_lookup=venue2.lookup, venue_name=VENUE)
            cid = await pilot2.place(strategy="tom", decision=stamp, leg="c1b", symbol="SPY", side="BUY", qty=1,
                                     marks=marks, limit_price=row0["limit_price"])
            n_after = await venue2.count_orders(c1cid)
            await pilot2.sync()
        finally:
            await broker2.close()
        pos = {p.symbol: p.qty for p in ledger.positions(check_db, "tom")}
        if cid != c1cid:
            return False, "restart derived a different client order id"
        if not (n_before == n_after == 1):
            return False, f"broker order count changed on restart ({n_before} -> {n_after}, expected 1)"
        if pos.get("SPY") != 1:
            return False, f"position after restart + sync: {pos}"
        return True, f"restart placed no second order ({n_after} at the broker); sync kept the position at 1"

    # (6) duplicate submit of the same client order id is deduplicated (at the venue)
    async def c6():
        c1cid = cid_of("c1b")
        intent = pilot._intent(ledger.get(check_db, c1cid))
        ack1 = await venue.submit(intent)
        ack2 = await venue.submit(intent)
        n = await venue.count_orders(c1cid)
        if ack1.broker_order_id != ack2.broker_order_id:
            return False, f"duplicate submit minted a new order ({ack1.broker_order_id} != {ack2.broker_order_id})"
        if n != 1:
            return False, f"broker holds {n} orders for the client id (expected 1)"
        return True, f"duplicate submit returned the same order {ack1.broker_order_id}; 1 order at the broker"

    # (7) close: sell the share -> flat in the ledger; broker net back to the check's start (sold only our share)
    async def c7():
        own = {p.symbol: p.qty for p in ledger.positions(check_db, "tom")}
        if own.get("SPY") != 1:
            return False, f"expected to hold 1 SPY to close, have {own}"
        cid = await pilot.place(strategy="tom", decision=stamp, leg="c7s", symbol="SPY", side="SELL", qty=1,
                                marks=marks, limit_price=tick(spy * 0.997, up=False))
        row = await _poll_filled(pilot, cid, deadline)
        if not (row and row["status"] == "filled"):
            return False, f"close sell not filled (status {row['status'] if row else 'missing'})"
        if ledger.positions(check_db, "tom"):
            return False, f"ledger not flat after close: {ledger.positions(check_db, 'tom')}"
        after = (await venue.signed_positions()).get("SPY", 0)
        if after != start_spy:
            return False, f"broker SPY net {start_spy} -> {after}, expected unchanged from the start"
        return True, f"sold 1 SPY; ledger flat; broker SPY net back to the start ({start_spy})"

    # (8) kill flag: an entry is refused and an exit still goes out
    async def c8():
        buy = await pilot.place(strategy="tom", decision=stamp, leg="c8b", symbol="SPY", side="BUY", qty=1,
                                marks=marks, limit_price=tick(spy * 1.003, up=True))
        row = await _poll_filled(pilot, buy, deadline)
        if not (row and row["status"] == "filled"):
            return False, f"setup buy not filled (status {row['status'] if row else 'missing'})"
        ledger.kill(check_db)
        entry_refused = False
        try:
            await pilot.place(strategy="tom", decision=stamp, leg="c8e", symbol="SPY", side="BUY", qty=1,
                              marks=marks, limit_price=tick(spy * 1.003, up=True))
        except CapRefused:
            entry_refused = True
        exit_cid = await pilot.place(strategy="tom", decision=stamp, leg="c8s", symbol="SPY", side="SELL", qty=1,
                                     marks=marks, limit_price=tick(spy * 0.997, up=False))
        erow = await _poll_filled(pilot, exit_cid, deadline)
        ledger.kill(check_db, on=False)
        flat = ledger.positions(check_db, "tom")
        if not entry_refused:
            return False, "the entry was NOT refused while the kill flag was set"
        if not (erow and erow["status"] == "filled"):
            return False, f"the exit did not fill while the kill flag was set ({erow['status'] if erow else 'missing'})"
        if flat:
            return False, f"not flat after the kill-flag exit: {flat}"
        return True, "kill flag set: entry refused, exit filled, flat"

    for name, fn in (("accepted_buy_filled", c1), ("non_marketable_cancel", c2), ("broker_reject", c3),
                     ("own_refusal", c4), ("restart_recovery", c5), ("duplicate_submit", c6),
                     ("close_flat", c7), ("kill_flag", c8)):
        await run_case(name, fn)

    # Always end flat: a failed middle case leaves the cleanup to here.
    remaining: list[str] = []
    try:
        ledger.kill(check_db, on=False)
        if ledger.positions(check_db) or ledger.open_orders(check_db):
            lines = await pilot.flatten(marks)
            await pilot.sync()
            leftover = ledger.positions(check_db)
            if leftover:
                remaining = [f"{p.symbol}:{p.qty}" for p in leftover]
                errors.append("cleanup left positions: " + ", ".join(remaining) + " (" + "; ".join(lines) + ")")
    except Exception as exc:  # noqa: BLE001
        errors.append(f"cleanup: {type(exc).__name__}")
    ledger.kill(check_db, on=False)

    passed = sum(1 for c in cases if c["ok"])
    return {"at": iso(utcnow()), "cases": cases, "passed": passed, "total": len(cases),
            "flat": not remaining, "remaining": remaining, "errors": errors, "limitations": list(LIMITATIONS),
            "note": "partial fills cannot be forced at the paper venue (see limitations); covered by unit tests "
                    "against a simulated broker in tests/pilot/test_executor.py"}


# --------------------------------------------------------------------------- commands
def cmd_run() -> int:
    """One rehearsal pass of book_real.run for TOM at the paper venue; auto-approved, no texts; writes state."""
    _refuse_root()
    if _skip():
        return 0
    DIR.mkdir(parents=True, exist_ok=True)
    if not _dedicated():
        print("pilot_paper run:", NO_OWN_ACCOUNT)
        return 0
    ops = OpsStore()                                         # targets: book_orders / holdings for TOM
    ledger_db = OpsStore(LEDGER_DB)                          # the pilot ledger (orders / positions / caps / kill)

    async def go() -> list[str]:
        broker = _new_broker()
        try:
            venue = await _venue_or_none(broker)
            if venue is None:
                return ["paper venue not connected"]
            ledger.init(ledger_db)
            shared = await _shared_holdings(venue, ledger_db)
            if shared is None:
                return ["not run: the paper account's positions could not be read"]
            if shared:
                return [f"not run: the paper account holds {', '.join(shared)} for another record (the monthly 60/40 "
                        "paper rebalance); the rehearsal pass needs a paper account of its own"]
            pilot = Pilot(ledger_db, venue, adapter_lookup=venue.lookup, venue_name=VENUE)
            return await book_real.run(pilot, ledger_db, _log_send, pilot_runtime.iex_marks,
                                       targets_db=ops, strategies=("tom",), auto_approve=True, venue=VENUE)
        finally:
            await broker.close()

    out = asyncio.run(go())
    cmd_state()
    print("pilot_paper run:", "; ".join(out) if out else "nothing to do")
    return 0


def cmd_check() -> int:
    """The lifecycle check (regular session only); own ledger store; 1 share of SPY; always ends flat."""
    _refuse_root()
    if _skip():
        return 0
    now = utcnow()
    try:
        b = default_calendar().bounds(now.astimezone(ET).date())
        in_rth = b.rth_open <= now < b.rth_close
    except ValueError:
        in_rth = False
    if not _dedicated():
        print("pilot_paper check:", NO_OWN_ACCOUNT)
        return 0
    if not in_rth:
        print("pilot_paper check: skipped (not a regular session)")
        return 0
    DIR.mkdir(parents=True, exist_ok=True)
    check_db = OpsStore(CHECK_DB)
    ledger.init(check_db)

    async def go() -> dict:
        broker = _new_broker()
        try:
            venue = await _venue_or_none(broker)
            if venue is None:
                return {"at": iso(utcnow()), "cases": [], "passed": 0, "total": 0, "flat": True,
                        "errors": ["paper venue not connected"], "limitations": list(LIMITATIONS)}
            try:
                marks = pilot_runtime.iex_marks(["SPY"])
            except Exception as exc:  # noqa: BLE001
                return {"at": iso(utcnow()), "cases": [], "passed": 0, "total": 0, "flat": True,
                        "errors": [f"marks: {type(exc).__name__}"], "limitations": list(LIMITATIONS)}
            if not marks.get("SPY"):
                return {"at": iso(utcnow()), "cases": [], "passed": 0, "total": 0, "flat": True,
                        "errors": ["no SPY mark from the data feed"], "limitations": list(LIMITATIONS)}
            pilot = Pilot(check_db, venue, adapter_lookup=venue.lookup, venue_name=VENUE)
            return await _check(pilot, venue, check_db, marks)
        finally:
            await broker.close()

    result = asyncio.run(go())
    stamp = utcnow().strftime("%Y%m%dT%H%M%S")
    _atomic_write_json(DIR / f"check_{stamp}.json", result)
    _atomic_write_json(CHECK_LATEST, result)
    cmd_state()
    print(f"pilot_paper check: {result.get('passed')}/{result.get('total')} passed, flat={result.get('flat')}")
    return 0


def cmd_state() -> int:
    """Write reports/pilot_paper/state.json atomically (the site reads it)."""
    _refuse_root()
    if _skip():
        return 0
    DIR.mkdir(parents=True, exist_ok=True)
    ledger_db = OpsStore(LEDGER_DB)

    async def go() -> dict:
        broker = _new_broker()
        try:
            venue = await _venue_or_none(broker)
            return await _build_state(ledger_db, venue)
        finally:
            await broker.close()

    payload = asyncio.run(go())
    _atomic_write_json(STATE, payload)
    print(f"pilot_paper state: reconcile ok={payload['reconcile']['ok']}, {len(payload['positions'])} positions")
    return 0


COMMANDS = {"run": cmd_run, "check": cmd_check, "state": cmd_state}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("cmd", choices=sorted(COMMANDS))
    args = ap.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)
    return COMMANDS[args.cmd]()


if __name__ == "__main__":
    raise SystemExit(main())
