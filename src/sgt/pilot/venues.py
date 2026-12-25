"""Which venue the long rehearsal sends to (owner 2026-12-25: IBKR is the default venue, and the longs must be able
to switch between IBKR and Webull by one setting).

The choice is one small file beside the rehearsal's ledgers. Each venue keeps its OWN ledger file, so the record of
one venue is never mixed with another's and a switch can be refused while the venue being left still holds shares or
an open order. Nothing here talks to a broker: this module only names venues and guards the switch.

A venue being named here does not make it connected. ``ibkr_paper`` has a venue class since 2026-12-25
(``sgt.pilot.ibkr_venue``, tested offline only), but the account does not exist yet and IBKR needs a gateway signed in
on a machine with a screen: until the paper account id is stored, choosing it leaves the rehearsal in plan mode, where
nothing is sent.
"""
from __future__ import annotations

import contextlib
import fcntl
import os
import time
from pathlib import Path
from typing import Iterator

from sgt.ops.store import OpsStore

ALPACA, WEBULL, IBKR = "alpaca_paper", "webull_paper", "ibkr_paper"
NAMES = (IBKR, WEBULL, ALPACA)
DEFAULT = IBKR
CHOICE_FILE = "venue"
LOCK_FILE = "lock"
LABELS = {ALPACA: "Alpaca paper account", WEBULL: "Webull simulated account (their test environment)",
          IBKR: "IBKR paper account"}


class SwitchRefused(Exception):
    """The venue was not changed; the message says why."""


class Busy(Exception):
    """Another long-rehearsal command holds the directory's lock."""


@contextlib.contextmanager
def locked(directory: Path, wait_s: float = 0.0) -> Iterator[None]:
    """One long-rehearsal command at a time per directory (2026-12-25, owner brief #76). A pass reads the venue once
    and then sends orders; without this a switch could be checked against the ledger while that pass was still
    sending to the venue being left. The operating system drops the lock when the process ends, however it ends."""
    directory.mkdir(parents=True, exist_ok=True)
    fd = os.open(directory / LOCK_FILE, os.O_RDWR | os.O_CREAT, 0o600)
    try:
        deadline = time.monotonic() + wait_s
        while True:
            try:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except BlockingIOError:
                if time.monotonic() >= deadline:
                    raise Busy("another long_paper command is running in this directory") from None
                time.sleep(0.25)
        yield
    finally:
        os.close(fd)


def chosen(directory: Path) -> str:
    """The venue in force. No file = the default. A file that does not hold a known name is an error, never a guess."""
    try:
        name = (directory / CHOICE_FILE).read_text(encoding="utf-8").strip()
    except FileNotFoundError:
        # No choice was ever made here. Before venues existed the only venue was Alpaca, so a directory whose Alpaca
        # ledger was ever sent to stays on Alpaca: the new default must never walk away from what it holds or owes.
        return ALPACA if ever_sent(ledger_path(directory, ALPACA)) else DEFAULT
    if name not in NAMES:
        raise ValueError(f"{directory / CHOICE_FILE} does not hold a known venue name")
    return name


def ledger_path(directory: Path, name: str) -> Path:
    """One ledger per venue. Alpaca keeps the file name it had before venues existed."""
    if name not in NAMES:
        raise ValueError(f"unknown venue {name!r}")
    return directory / ("ledger.db" if name == ALPACA else f"ledger_{name}.db")


def ever_sent(db_path: Path) -> bool:
    """Has this venue's ledger ever recorded an order meant for the broker? False = nothing can be owed there."""
    if not db_path.exists():
        return False
    with OpsStore(db_path).read() as c:
        if not c.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='lp_orders'").fetchone():
            return False
        return c.execute("SELECT 1 FROM lp_orders WHERE mode='venue' LIMIT 1").fetchone() is not None


def holding(db_path: Path) -> list[str]:
    """What a venue's ledger still holds: its symbols with shares and its orders not yet closed. No file = nothing."""
    if not ever_sent(db_path):
        return []
    from sgt.pilot import long_paper as lp                    # late: long_paper imports nothing from here
    db = OpsStore(db_path)
    out = [f"{s}: {q} shares" for s, (q, _) in sorted(lp.positions(db).items()) if q]
    with db.read() as c:
        out += [f"order {r[0]} is {r[1]}" for r in c.execute(
            "SELECT client_order_id, status FROM lp_orders WHERE status IN ('intended','working','unknown') AND "
            "mode='venue' ORDER BY intended_at")]
    return out


def choose(directory: Path, name: str, *, broker_clear: bool | None = None) -> str:
    """Set the venue. Refused while the venue being left holds shares or an open order: a switch must never leave a
    position behind at a venue that nothing is watching. Returns the previous venue.

    The ledger alone is not proof (it can be stale: a fill after a recorded cancel, an order closed as never sent
    that did arrive). So when the venue being left was ever sent to, the caller must have asked the BROKER and pass
    ``broker_clear=True``: the ledger equals the broker's positions and the broker shows no working order of ours.
    Anything else (not asked, could not be asked, not clear) refuses the switch."""
    if name not in NAMES:
        raise SwitchRefused(f"unknown venue {name!r}; known: {', '.join(NAMES)}")
    before = chosen(directory)
    if before == name:
        return before
    left = holding(ledger_path(directory, before))
    if left:
        raise SwitchRefused(f"{before} still holds: " + "; ".join(left[:6]))
    if ever_sent(ledger_path(directory, before)) and broker_clear is not True:
        raise SwitchRefused(f"{before} was sent orders and the broker has not confirmed that nothing is left there")
    directory.mkdir(parents=True, exist_ok=True)
    tmp = directory / (CHOICE_FILE + ".tmp")
    tmp.write_text(name + "\n", encoding="utf-8")
    os.replace(tmp, directory / CHOICE_FILE)
    return before
