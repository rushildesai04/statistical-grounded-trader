"""Which venue the long rehearsal sends to (owner 2026-12-25: IBKR is the default venue, and the longs must be able
to switch between IBKR and Webull by one setting).

The choice is one small file beside the rehearsal's ledgers. Each venue keeps its OWN ledger file, so the record of
one venue is never mixed with another's and a switch can be refused while the venue being left still holds shares or
an open order. Nothing here talks to a broker: this module only names venues and guards the switch.

A venue being named here does not make it connected. ``ibkr_paper`` has no venue class yet (the account does not
exist and IBKR's retail access needs a logged-in gateway: decision pending), so choosing it leaves the rehearsal in
plan mode, where nothing is sent.
"""
from __future__ import annotations

import os
from pathlib import Path

from sgt.ops.store import OpsStore

ALPACA, WEBULL, IBKR = "alpaca_paper", "webull_paper", "ibkr_paper"
NAMES = (IBKR, WEBULL, ALPACA)
DEFAULT = IBKR
CHOICE_FILE = "venue"
LABELS = {ALPACA: "Alpaca paper account", WEBULL: "Webull simulated account (their test environment)",
          IBKR: "IBKR paper account"}


class SwitchRefused(Exception):
    """The venue was not changed; the message says why."""


def chosen(directory: Path) -> str:
    """The venue in force. No file = the default. A file that does not hold a known name is an error, never a guess."""
    try:
        name = (directory / CHOICE_FILE).read_text(encoding="utf-8").strip()
    except FileNotFoundError:
        return DEFAULT
    if name not in NAMES:
        raise ValueError(f"{directory / CHOICE_FILE} does not hold a known venue name")
    return name


def ledger_path(directory: Path, name: str) -> Path:
    """One ledger per venue. Alpaca keeps the file name it had before venues existed."""
    if name not in NAMES:
        raise ValueError(f"unknown venue {name!r}")
    return directory / ("ledger.db" if name == ALPACA else f"ledger_{name}.db")


def holding(db_path: Path) -> list[str]:
    """What a venue's ledger still holds: its symbols with shares and its orders not yet closed. No file = nothing."""
    if not db_path.exists():
        return []
    from sgt.pilot import long_paper as lp                    # late: long_paper imports nothing from here
    db = OpsStore(db_path)
    out = [f"{s}: {q} shares" for s, (q, _) in sorted(lp.positions(db).items()) if q]
    with db.read() as c:
        out += [f"order {r[0]} is {r[1]}" for r in c.execute(
            "SELECT client_order_id, status FROM lp_orders WHERE status IN ('intended','working','unknown') AND "
            "mode='venue' ORDER BY intended_at")]
    return out


def choose(directory: Path, name: str) -> str:
    """Set the venue. Refused while the venue being left holds shares or an open order: a switch must never leave a
    position behind at a venue that nothing is watching. Returns the previous venue."""
    if name not in NAMES:
        raise SwitchRefused(f"unknown venue {name!r}; known: {', '.join(NAMES)}")
    before = chosen(directory)
    if before == name:
        return before
    left = holding(ledger_path(directory, before))
    if left:
        raise SwitchRefused(f"{before} still holds: " + "; ".join(left[:6]))
    directory.mkdir(parents=True, exist_ok=True)
    tmp = directory / (CHOICE_FILE + ".tmp")
    tmp.write_text(name + "\n", encoding="utf-8")
    os.replace(tmp, directory / CHOICE_FILE)
    return before
