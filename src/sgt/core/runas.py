"""Runner state belongs to one user: the job user. A process running as root is refused before it changes it.

Owner 2026-12-16: "prevent diagnostic probes from creating runner state as root again: use the job-user wrapper
consistently and check ownership before mutations. Repair the cause rather than relying on cleanup after each probe."

Every scheduled job runs as the unprivileged user ``sgt`` (``deploy/fly/entrypoint.sh`` drops to it). A hand command
over ``fly ssh`` starts as ROOT. Root can write anywhere, so nothing stopped it: on 2026-12-14 a root probe rewrote
the Schwab link file and the next link check (user sgt) stopped with PermissionError; on 2026-12-16 a root ``mkdir``
made a report folder the job user could not write to. Both were repaired by hand afterwards.

``check(path)`` looks at who owns the place a write is about to go to (the path, or its nearest existing parent) and
raises ``WrongUser`` when this process is root and that place belongs to somebody else. ``OpsStore`` calls it before
it creates or migrates anything, and every job and every probe that changes runner state opens that store first. The
right way to run a hand command is ``entrypoint.sh as-job <command>``: the whole command, as the job user.

A user other than root needs no check: the file system refuses it already.
"""
from __future__ import annotations

import os
from pathlib import Path

HOW = "run it as the job user: /app/deploy/entrypoint.sh as-job <command>"


class WrongUser(PermissionError):
    """Root was about to change state that belongs to another user."""


def check(path: Path | str, euid: int | None = None) -> None:
    """Raise ``WrongUser`` when this process is root and ``path`` (or its nearest existing parent) is not root's."""
    if euid is None:
        geteuid = getattr(os, "geteuid", None)       # not on every platform
        if geteuid is None:
            return
        euid = geteuid()
    if euid != 0:
        return
    p = Path(path)
    while True:
        try:
            owner = p.stat().st_uid
            break
        except FileNotFoundError:
            if p.parent == p:
                return
            p = p.parent
    if owner != 0:
        raise WrongUser(f"refused: this process is root and {p} belongs to user id {owner}; {HOW}")
