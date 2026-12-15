"""The one switch for optional model analysis: per-trade reviews, note re-reviews and the weeknight report.

Owner 2026-12-14: "Turn off the token-consuming trade commentary, reviews, narratives, and other optional OpenAI
analysis ... a persistent toggle, default OFF ... OFF must prevent requests, including queued commentary and automatic
catch-up." The analysis explains closed paper trades; no order, size, stop or rule reads it (nothing under sgt.fast,
sgt.megacap, sgt.pilot or sgt.allocation imports sgt.ai or reads its tables), so OFF changes no trade.

OFF is the default: there is no file. ON is the file ``reports/ai/ON`` in the working directory (``/data/sgt`` on the
runner), read at every use, so it takes effect with no deploy and no restart:

    turn on    fly ssh console -a sgt-runner -C "/app/deploy/entrypoint.sh ai on"
    turn off   fly ssh console -a sgt-runner -C "/app/deploy/entrypoint.sh ai off"
    state      fly ssh console -a sgt-runner -C "/app/deploy/entrypoint.sh ai state"

ON has a start: the file's modification time. Only a trade that closed, or a note that was saved, at or after it is
ever sent, so turning it on spends nothing on what happened while it was off. The key is not touched by this switch.
"""
from __future__ import annotations

import json
import logging
import os
from datetime import datetime, timezone
from pathlib import Path

log = logging.getLogger(__name__)

ON_FILE = Path("reports/ai/ON")
OFF_WORDS = "off (switch reports/ai/ON absent; no request is made)"


def since(path: Path | None = None) -> datetime | None:
    """None = OFF. Otherwise the instant the analysis was turned on. Anything that is not a plain readable file there
    (missing, a folder, an unreadable entry) is OFF: the switch fails closed."""
    p = Path(path) if path is not None else ON_FILE
    try:
        s = os.stat(p)
    except OSError:
        return None
    if not os.path.isfile(p):
        return None
    return datetime.fromtimestamp(s.st_mtime, timezone.utc)


def on(path: Path | None = None) -> bool:
    return since(path) is not None


def turn(state: str, path: Path | None = None) -> str:
    """The hand command behind ``entrypoint.sh ai on|off|state``. Returns the line to print."""
    p = Path(path) if path is not None else ON_FILE
    if state == "on":
        if since(p) is None:                      # an existing ON keeps its start: turning on twice never moves it back
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text("")
        return f"AI analysis: ON since {since(p):%Y-%m-%d %H:%M} UTC (only trades and notes from then on)"
    if state == "off":
        p.unlink(missing_ok=True)
        return "AI analysis: " + OFF_WORDS
    at = since(p)
    return f"AI analysis: ON since {at:%Y-%m-%d %H:%M} UTC" if at else "AI analysis: " + OFF_WORDS


if __name__ == "__main__":
    import sys

    arg = sys.argv[1] if len(sys.argv) > 1 else "state"
    if arg not in ("on", "off", "state"):
        raise SystemExit("usage: python -m sgt.ai.switch on|off|state")
    print(turn(arg))


# ---- while OFF: a watch the nightly report reads (owner 2026-12-15: "Report any unexpected request or counter
# increase through normal monitoring"; "distinguish: verified zero requests within a stated observation window; a
# detected request or token increase; missing or incomplete monitoring evidence. Missing logs must not produce 'no
# requests'.") ----
WATCH_FLAG = "ai_off_watch"                     # JSON: where the watch stands (see off_watch)
WATCH_LOGS = (Path("reports/fast/listener.log"), Path("reports/insights/run.log"))   # every process that could ask
VENDOR_HOST = b"api.openai.com"
CHUNK = 1 << 20
SAID_VERIFIED, SAID_DETECTED, SAID_INCOMPLETE, SAID_STARTED = "verified", "detected", "incomplete", "started"


def _tokens(db) -> int:
    with db.read() as c:
        return sum(int(r[0] or 0) for r in c.execute("SELECT value FROM flags WHERE key LIKE 'ai_tokens:%'"))


def _size(p) -> int | None:
    """The log's size, or None when it is not a readable file (missing evidence, never an empty log)."""
    try:
        return os.path.getsize(p) if os.path.isfile(p) else None
    except OSError:
        return None


def _vendor_lines(p, start: int, end: int) -> int:
    """Lines naming the model vendor's host between two byte offsets of a log (read in chunks: bounded memory). Only
    counted: no line is kept, returned or logged."""
    n, tail = 0, b""
    with open(p, "rb") as f:
        f.seek(start)
        left = end - start
        while left > 0:
            buf = f.read(min(CHUNK, left))
            if not buf:
                break
            left -= len(buf)
            lines = (tail + buf).split(b"\n")
            tail = lines.pop()
            n += sum(1 for line in lines if VENDOR_HOST in line)
    return n + (1 if VENDOR_HOST in tail else 0)


def off_check(db, now: datetime | None = None, logs=WATCH_LOGS, path: Path | None = None) -> tuple[str, str, str | None]:
    """The nightly report's words about the analysis while it is OFF, as ``(kind, words, state)``. It READS only:
    ``state`` is what the caller stores under WATCH_FLAG once the report has been sent (None: nothing to store), so a
    report that is built and not sent, or built twice, moves nothing (``off_watch`` checks and stores in one step).
    Three answers that are never mixed, and a fourth for the night the watch begins:

    - ``verified``: between the watch's start and now, every log was there and was read from where the last check
      stopped, no line in them names the model vendor, and the token counters' sum did not rise. The window is said.
    - ``detected``: a request line to the vendor, or a higher counter sum. Said in full every night, with the counts,
      until the switch is turned on. Never re-based.
    - ``incomplete``: a log is missing or unreadable, or is shorter than where the last check stopped (replaced or
      cut). Nothing is concluded for that window: the words are never "no requests". The watch then starts again
      from this moment, so the next night's window is stated from here.
    - ``started``: the first check after the analysis went off; there is no window yet.

    The watch keeps, per log, the byte offset it has read to, so each night reads only what was written since and the
    window has no gap however long it runs. What it cannot see: the vendor's billing, and a process that neither
    counts tokens nor writes one of these logs. Turning the analysis on ends the watch (``("", "")``)."""
    now = now or datetime.now(timezone.utc)
    if on(path):
        return "", "", ("" if db.flag(WATCH_FLAG) else None)
    total, names = _tokens(db), [str(p) for p in logs]
    sizes = {n: _size(n) for n in names}

    fresh = json.dumps({"at": now.isoformat(), "sum": total, "seen": 0,
                        "logs": {n: z for n, z in sizes.items() if z is not None}})
    try:
        was = json.loads(db.flag(WATCH_FLAG) or "")
        since, base, seen, at = datetime.fromisoformat(was["at"]), int(was["sum"]), int(was["seen"]), dict(was["logs"])
    except (ValueError, KeyError, TypeError):
        missing = [Path(n).name for n, z in sizes.items() if z is None]
        return (SAID_STARTED, f"analysis off; request watch started {now:%m-%d %H:%M} UTC, first window in the next report"
                + (f" (not readable now: {', '.join(missing)})" if missing else ""), fresh)
    window = f"{since:%m-%d %H:%M} to {now:%m-%d %H:%M} UTC"
    gaps = []
    for n in names:
        z, name = sizes[n], Path(n).name
        if z is None:
            gaps.append(f"{name} missing or unreadable")
        elif n not in at:
            gaps.append(f"{name} was not readable when the watch began")
        elif z < int(at[n]):
            gaps.append(f"{name} is shorter than at the last check (replaced or cut)")
        else:
            try:
                seen += _vendor_lines(n, int(at[n]), z)
                at[n] = z
            except OSError:
                gaps.append(f"{name} could not be read")
    rose = total - base
    if seen or rose > 0:                        # a detection outranks a gap and is kept: said until the switch is turned on
        kept = json.dumps({"at": since.isoformat(), "sum": base, "seen": seen,
                           "logs": {**at, **{n: z for n, z in sizes.items() if z is not None and n not in at}}})
        what = ([f"{seen} request line{'s' if seen != 1 else ''} to the model vendor in the logs"] if seen else []) + \
               ([f"the token counter rose by {rose:,}"] if rose > 0 else [])
        return (SAID_DETECTED, f"⚠️ analysis is OFF, yet {window}: " + " and ".join(what) + " (unexpected)"
                + (f"; also not checked: {'; '.join(gaps)}" if gaps else ""), kept)
    if gaps:                                    # nothing is concluded for this window; the next one starts here
        return (SAID_INCOMPLETE, f"⚠️ analysis off; request check incomplete for {window}: {'; '.join(gaps)}. Not a "
                "confirmation of no requests (token counter unchanged); the watch starts again now", fresh)
    return (SAID_VERIFIED, f"analysis off; no request and no counter change, {window} ({len(names)} logs read in full, "
            "token counters; billing not visible)", json.dumps({"at": since.isoformat(), "sum": base, "seen": 0, "logs": at}))


def off_watch(db, now: datetime | None = None, logs=WATCH_LOGS, path: Path | None = None) -> tuple[str, str]:
    """``off_check`` and the store of its state in one step, for a caller that has nothing to send first."""
    kind, words, state = off_check(db, now, logs, path)
    if state is not None:
        db.set_flag(WATCH_FLAG, state)
    return kind, words
