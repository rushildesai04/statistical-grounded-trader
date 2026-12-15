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
import re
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
# increase through normal monitoring; no further dedicated audit is needed.") ----
WATCH_FLAG = "ai_off_watch"                     # JSON: the token counters' sum and the time the watch began
WATCH_LOGS = (Path("reports/fast/listener.log"), Path("reports/insights/run.log"))   # every process that could ask
VENDOR_HOST = b"api.openai.com"
TAIL_BYTES = 4_000_000                          # of each log: a night's lines many times over
_STAMP = re.compile(rb"^(\d{4}-\d\d-\d\d \d\d:\d\d:\d\d)")
OFF_CLEAN = "analysis off (no requests)"


def _tokens(db) -> int:
    with db.read() as c:
        return sum(int(r[0] or 0) for r in c.execute("SELECT value FROM flags WHERE key LIKE 'ai_tokens:%'"))


def _vendor_lines(logs, since: datetime) -> int:
    """Request lines naming the model vendor's host, stamped after ``since``, in the tail of each log. The logs stamp
    their lines in the process's local time, so ``since`` is compared in that time."""
    mark, n = since.astimezone().strftime("%Y-%m-%d %H:%M:%S").encode(), 0
    for p in logs:
        try:
            with open(p, "rb") as f:
                f.seek(max(0, os.path.getsize(p) - TAIL_BYTES))
                data = f.read()
        except OSError:
            continue                            # a log that is not there holds no request line
        for raw in data.split(b"\n"):
            m = _STAMP.match(raw)
            if m and m.group(1) > mark and VENDOR_HOST in raw:
                n += 1
    return n


def off_watch(db, now: datetime | None = None, logs=WATCH_LOGS, path: Path | None = None) -> str:
    """The nightly report's words about the analysis while it is OFF. The first call after it went off notes the
    token counters' sum and the time. Every later call compares: a higher sum, or a request line naming the vendor in
    the listener's or the nightly job's log since then, is said in full, every night, until the switch is turned on
    (which ends the watch). What it cannot see: the vendor's billing, and a process that neither counts nor logs."""
    now = now or datetime.now(timezone.utc)
    if on(path):
        if db.flag(WATCH_FLAG):
            db.set_flag(WATCH_FLAG, "")
        return ""
    total = _tokens(db)
    try:
        was = json.loads(db.flag(WATCH_FLAG) or "")
        since, base = datetime.fromisoformat(was["at"]), int(was["sum"])
    except (ValueError, KeyError, TypeError):
        db.set_flag(WATCH_FLAG, json.dumps({"sum": total, "at": now.isoformat()}))
        return OFF_CLEAN
    seen = _vendor_lines(logs, since)
    if total <= base and not seen:
        return OFF_CLEAN
    what = ([f"the token counter rose by {total - base:,}"] if total > base else []) + \
           ([f"{seen} request line{'s' if seen != 1 else ''} to the model vendor in the logs"] if seen else [])
    return f"⚠️ analysis is OFF, yet since {since:%Y-%m-%d %H:%M} UTC " + " and ".join(what) + ": unexpected, not explained"
