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

import os
from datetime import datetime, timezone
from pathlib import Path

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
