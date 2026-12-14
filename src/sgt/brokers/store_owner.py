"""Whose a private store is: a process that is not the store's own user reads, makes and writes nothing there.

2026-12-14 (owner: "Do not rely on a future deployment restart to repair ownership"). On the runner every scheduled
job, hand-over and check runs as the unprivileged job user (``deploy/fly/entrypoint.sh`` drops to it before anything
else), while a command typed over ``fly ssh`` is root. A diagnostic script run that way asked for a Schwab token at
08:07 ET; the renewal replaced the link file, the new file belonged to root with mode 0600, and the 08:20 ET link check
(the job user) stopped with PermissionError until a restart re-owned the volume. The stores now refuse the wrong user
before they touch anything, so that state cannot be made through this code. A store is never re-owned from here: the
job user cannot do it, and root is refused.
"""
from __future__ import annotations

import os
from pathlib import Path


class WrongUser(PermissionError):
    """This process is not the user the private store belongs to. Nothing was read, made or written."""


def _say(what: str, uid: int, me: int) -> str:
    return (f"{what} belongs to user id {uid} and this process runs as user id {me}: on the runner every command goes "
            "through /app/deploy/entrypoint.sh, which runs it as the job user; nothing was read or written")


def gap(root: Path, *inside: str) -> str:
    """"" when the store at ``root`` (and each named entry in it that exists) belongs to the user running this process;
    else the sentence that says whose it is. A store that is not made yet is refused only to root inside another
    user's folder: that is the one way a store is born with the wrong owner."""
    me, p = os.geteuid(), Path(root)
    made = False
    for cand in (p, *(p / n for n in inside)):
        try:
            uid = os.stat(cand).st_uid
        except FileNotFoundError:
            continue
        made = True
        if uid != me:
            return _say(f"the private store ({cand.name})", uid, me)
    if not made and me == 0:
        for parent in p.parents:
            try:
                uid = os.stat(parent).st_uid
            except FileNotFoundError:
                continue
            return _say(f"the folder the private store would be made in ({parent.name})", uid, me) if uid != 0 else ""
    return ""


def require(root: Path, *inside: str) -> None:
    why = gap(root, *inside)
    if why:
        raise WrongUser(why)
