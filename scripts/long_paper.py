"""Megacap long stock picks at the Alpaca PAPER venue: the execution rehearsal (2026-12-19, owner brief #70).

The registered standalone long-only test (simulated book ``megacap_long``) decides; this sends the same weights as
paper orders and records intended order -> acknowledgment -> fills -> reconciliation -> difference from the
simulated book. See ``sgt.pilot.long_paper`` for the rules of this layer. Nothing here can reach a live endpoint:
the venue class refuses any host but the paper one.

    python scripts/long_paper.py run      # one pass (the slot is taken from the clock); then writes the state file
    python scripts/long_paper.py state    # sync + reconcile + write reports/long_paper/state.json (no order)
    python scripts/long_paper.py keys     # ON THE MAC, once: store the rehearsal account's key pair (hidden prompts)
    python scripts/long_paper.py verify   # booleans: is the rehearsal account a different account, active, empty?
    python scripts/long_paper.py resume   # after a reconciliation stop: entries on again only if a fresh check is clean

Two modes, kept in two files that never mix:
- plan  (no key pair of the rehearsal's own stored): intended orders are recorded, nothing is sent
        (reports/long_paper/plan.db);
- venue (key pair stored AND the account verified different from the one the 60/40 paper record shares):
        orders go to that paper account (reports/long_paper/ledger.db).
Every command does nothing when reports/long_paper/OFF exists. Run as the job user, never root.
"""
from __future__ import annotations

import argparse
import asyncio
import getpass
import hashlib
import json
import logging
import os
import subprocess
import time
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from sgt.brokers.alpaca import AlpacaBroker
from sgt.core import runas
from sgt.core.secrets import get_secret, set_secret
from sgt.intraday.calendar import default_calendar
from sgt.ops.store import OpsStore, utcnow
from sgt.pilot import long_paper as lp
from sgt.pilot import long_paper_report as report
from sgt.pilot import runtime as pilot_runtime
from sgt.pilot.paper_venue import AlpacaPaperVenue

log = logging.getLogger(__name__)
ET = ZoneInfo("America/New_York")

DIR = Path("reports/long_paper")
OFF = DIR / "OFF"
LEDGER_DB = DIR / "ledger.db"
PLAN_DB = DIR / "plan.db"
STATE = DIR / "state.json"
# One paper account for the rehearsals (owner brief #69 named the pair for the turn-of-month rehearsal; the two never
# share a symbol: that one trades SPY / IEF, this one the 21 megacap names, and each reconciles its own symbols).
KEYS = ("alpaca_pilot_key_id", "alpaca_pilot_secret_key")
SHARED = ("alpaca_key_id", "alpaca_secret_key")
VERIFIED = "lp_account_fp"           # flag in the ledger: fingerprint of the verified rehearsal account
FILL_WAIT = 20.0                     # seconds a pass waits for the venue's fills before it writes the state
ACCOUNT_PLAN = "none yet: plan mode, nothing is sent (the rehearsal's own paper account key pair is not stored)"
ACCOUNT_VENUE = "a paper account of the rehearsal's own (verified different from the 60/40 record's account)"


def _refuse_root() -> None:
    geteuid = getattr(os, "geteuid", None)
    if geteuid is not None and geteuid() == 0:
        raise SystemExit("long_paper must not run as root: " + runas.HOW)


def _write(path: Path, obj: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(obj, indent=2, default=str), encoding="utf-8")
    os.replace(tmp, path)


def _stored() -> bool:
    return all(get_secret(n, required=False) for n in KEYS)


def _fp(account_id: str) -> str:
    return hashlib.sha256(account_id.encode()).hexdigest()[:16]


async def _account(broker: AlpacaBroker) -> dict:
    """GET /v2/account -> {"id", "status", "blocked"}; raises on any failure (callers fail closed)."""
    resp = await broker._request("GET", "/v2/account", retry=True)
    broker._raise_for_status(resp, "account")
    body = resp.json()
    aid = str(body.get("id") or "")
    if not aid:
        raise ValueError("the account answer has no id")
    return {"id": aid, "status": str(body.get("status", ""))[:40],
            "blocked": bool(body.get("trading_blocked")) or bool(body.get("account_blocked"))}


async def account_check(own: AlpacaBroker | None = None, shared: AlpacaBroker | None = None) -> dict:
    """Is the rehearsal's account a different, usable paper account? Booleans and a fingerprint only (never an id).

    Different = the two key pairs answer with different account ids. Either answer missing = not verified."""
    own = own or AlpacaBroker("alpaca_paper_rehearsal", paper=True, key_names=KEYS)
    shared = shared or AlpacaBroker("alpaca_paper", paper=True)
    try:
        AlpacaPaperVenue(own)                                # host + paper flag guard before any request
        a, b = await _account(own), await _account(shared)
        n_pos = len((await own._request("GET", "/v2/positions", retry=True)).json())
    except Exception as exc:  # noqa: BLE001 - not verified is the answer; the type is enough to diagnose
        return {"verified": False, "why": f"could not read both accounts: {type(exc).__name__}"}
    finally:
        await own.close()
        await shared.close()
    out = {"different_account": a["id"] != b["id"], "active": a["status"].upper() == "ACTIVE",
           "not_blocked": not a["blocked"], "positions_in_account": n_pos, "fingerprint": _fp(a["id"])}
    out["verified"] = out["different_account"] and out["active"] and out["not_blocked"]
    if not out["verified"]:
        out["why"] = ("it is the SAME account as the 60/40 paper record's" if not out["different_account"]
                      else "the account is not active or is blocked")
    return out


async def _venue(db: OpsStore) -> tuple[AlpacaBroker | None, AlpacaPaperVenue | None, str | None]:
    """The verified venue, or (None, None, why). The first run verifies against the shared account and stores the
    fingerprint; every later run only requires the same account to answer (a swapped key pair is refused)."""
    try:
        broker = AlpacaBroker("alpaca_paper_rehearsal", paper=True, key_names=KEYS)
        venue = AlpacaPaperVenue(broker)
        fp = _fp((await _account(broker))["id"])
    except Exception as exc:  # noqa: BLE001
        return None, None, f"paper venue not available: {type(exc).__name__}"
    known = db.flag(VERIFIED)
    if known is None:
        chk = await account_check()
        if not chk.get("verified") or chk.get("fingerprint") != fp:
            await broker.close()
            return None, None, "account not verified: " + str(chk.get("why", "fingerprint changed during the check"))
        db.set_flag(VERIFIED, fp)
        db.audit("long_paper_account_verified", fingerprint=fp)
    elif known != fp:
        await broker.close()
        return None, None, "the stored key pair now answers for a different account than the one verified; refused"
    return broker, venue, None


def _session_slot(now: datetime) -> tuple[object, str | None]:
    day = now.astimezone(ET).date()
    try:
        b = default_calendar().bounds(day)
    except ValueError:
        return day, None
    return day, lp.slot_for(now, b.rth_open, b.rth_close)


def _marks(symbols: list[str]) -> dict[str, float]:
    return pilot_runtime.iex_marks(symbols) if symbols else {}


async def _go(send: bool) -> dict:
    """One pass (``send``) or a sync-only refresh; always ends by building the state dict."""
    now = utcnow()
    session, slot = _session_slot(now)
    errors: list[str] = []
    ops = OpsStore()
    broker = venue = None
    why = None
    if _stored():
        db = OpsStore(LEDGER_DB)
        lp.init(db)
        broker, venue, why = await _venue(db)
        if venue is None:
            errors.append(why or "paper venue not available")
    else:
        db = OpsStore(PLAN_DB)
    mode = "venue" if venue is not None else ("plan" if not _stored() else "venue (not connected)")
    try:
        runner = lp.LongPaper(db, venue)
        result = None
        if send and slot is not None and (venue is not None or not _stored()):
            result = await runner.run_pass(ops, _marks, slot, session)
            deadline = time.monotonic() + FILL_WAIT
            while venue is not None and result["sent"] and time.monotonic() < deadline:
                await asyncio.sleep(2.0)
                if not await runner.sync():
                    break
        elif venue is not None:
            await runner.reconcile()
        marks: dict[str, float] = {}
        try:
            marks = _marks(sorted(lp.positions(db)))
        except Exception as exc:  # noqa: BLE001 - marks are best effort for the state file
            errors.append(f"marks: {type(exc).__name__}")
        if slot is None and session is not None and marks is not None:
            try:
                b = default_calendar().bounds(session)
                if now >= b.rth_close:
                    runner.mark_nav(session, marks, "last IEX trade after the close (not the official close)")
            except ValueError:
                pass
        st = report.state(db, ops, mode=mode, account=ACCOUNT_VENUE if venue is not None else ACCOUNT_PLAN,
                          marks=marks, errors=errors)
        st["last_pass"] = result
        return st
    finally:
        if broker is not None:
            await broker.close()


def cmd_run() -> int:
    _refuse_root()
    if OFF.exists():
        return 0
    DIR.mkdir(parents=True, exist_ok=True)
    st = asyncio.run(_go(send=True))
    _write(STATE, st)
    print("long_paper run:", (st.get("last_pass") or {}).get("outcome", "outside the order slots: state refreshed"))
    return 0


def cmd_state() -> int:
    _refuse_root()
    if OFF.exists():
        return 0
    DIR.mkdir(parents=True, exist_ok=True)
    st = asyncio.run(_go(send=False))
    _write(STATE, st)
    print(f"long_paper state: mode {st['mode']}, {len(st['positions'])} positions, errors {len(st['errors'])}")
    return 0


def cmd_verify() -> int:
    if not _stored():
        print("long_paper verify: key pair not stored (" + " / ".join(KEYS) + ")")
        return 1
    chk = asyncio.run(account_check())
    chk.pop("fingerprint", None)
    print("long_paper verify:", json.dumps(chk, sort_keys=True))
    return 0 if chk.get("verified") else 1


def cmd_keys(stage_fly: bool = True, app: str = "sgt-runner") -> int:
    """Owner, on the Mac, once. Hidden prompts (nothing is echoed, logged or passed on a command line): the two
    values are tried against the PAPER host, checked to be a different account from the 60/40 record's, stored in the
    keychain, and staged for the runner (``fly secrets import --stage``: no restart; the next deploy applies them)."""
    key = getpass.getpass("Paper account API key id (hidden): ").strip()
    secret = getpass.getpass("Paper account secret key (hidden): ").strip()
    if not key or not secret or any(ch.isspace() for ch in key + secret):
        print("Nothing stored: an empty value or one with spaces.")
        return 2
    os.environ["SGT_SECRET_LP_TRY_KEY"], os.environ["SGT_SECRET_LP_TRY_SECRET"] = key, secret
    try:
        own = AlpacaBroker("alpaca_paper_rehearsal", paper=True, key_names=("lp_try_key", "lp_try_secret"))
        chk = asyncio.run(account_check(own=own))
    finally:
        os.environ.pop("SGT_SECRET_LP_TRY_KEY", None)
        os.environ.pop("SGT_SECRET_LP_TRY_SECRET", None)
    chk.pop("fingerprint", None)
    print("Checked at the paper host:", json.dumps(chk, sort_keys=True))
    if not chk.get("verified"):
        print("Nothing stored:", chk.get("why"))
        return 1
    set_secret(KEYS[0], key)
    set_secret(KEYS[1], secret)
    print("Stored in the keychain (values not shown): " + ", ".join(KEYS))
    if stage_fly:
        body = "".join(f"SGT_SECRET_{n.upper()}={v}\n" for n, v in zip(KEYS, (key, secret)))
        r = subprocess.run(["fly", "secrets", "import", "--stage", "-a", app], input=body, text=True, timeout=120,
                           capture_output=True)
        print("Staged for the runner (applied at the next deploy, no restart now)." if r.returncode == 0 else
              f"NOT staged for the runner (fly exit {r.returncode}); the keychain copy is stored.")
    return 0


def cmd_resume() -> int:
    """Clear the entries-stopped flag, only when a fresh reconciliation finds this ledger equal to the broker."""
    _refuse_root()
    if not _stored():
        print("long_paper resume: plan mode has no broker to reconcile with")
        return 1
    db = OpsStore(LEDGER_DB)
    lp.init(db)

    async def go() -> list[str] | None:
        broker, venue, why = await _venue(db)
        if venue is None:
            print("long_paper resume:", why)
            return None
        try:
            return await lp.LongPaper(db, venue).reconcile()
        finally:
            await broker.close()

    problems = asyncio.run(go())
    if problems is None or problems:
        print("long_paper resume: NOT cleared;", "; ".join(problems or ["venue not available"]))
        return 1
    db.set_flag(lp.KILL, "0")
    db.audit("long_paper_resumed")
    print("long_paper resume: ledger equals the broker; entries on again")
    return 0


COMMANDS = {"run": cmd_run, "state": cmd_state, "verify": cmd_verify, "keys": cmd_keys, "resume": cmd_resume}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("cmd", choices=sorted(COMMANDS))
    args = ap.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)
    return COMMANDS[args.cmd]()


if __name__ == "__main__":
    raise SystemExit(main())
