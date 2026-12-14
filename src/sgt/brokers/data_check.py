"""The nightly report's one line about a broker market-data check (owner 2026-12-13: a measurement reaches the owner
through an existing report, never only a file). It reads the records ``sgt.brokers.connect.schwab_data`` writes and
nothing else: no network, no secret, and no import of the connection package (the report must not depend on it).
"""
from __future__ import annotations

import json
from pathlib import Path

ROOT = Path("reports/brokers/schwab_data")


def _plain(text: object, limit: int = 20) -> str:
    return "".join(c if " " <= c <= "~" else "?" for c in str(text))[:limit]


def report_line(day: str, root: Path = ROOT) -> str | None:
    """One line for the nightly report, only on a day the check ran: counts with their denominators, and the place
    the record is kept. None on any other day."""
    try:
        paths = sorted(root.glob(f"{day}_*.json"))
        recs = [json.loads(p.read_text()) for p in paths[-6:]]
    except (OSError, ValueError):
        return "Schwab data check: today's record could not be read"
    recs = [r for r in recs if isinstance(r, dict)]
    done = [r["summary"] for r in recs if isinstance(r.get("summary"), dict) and r["summary"].get("status") == "done"]
    if not recs:
        return None
    if not done:
        return f"Schwab data check: ran {len(recs)} time(s) today, none completed ({_plain(recs[-1].get('status'))})"
    s = done[-1]
    n = {k: s.get(k) if isinstance(s.get(k), int) else "?" for k in ("schwab_trade_newer", "compared", "rounds_served", "rounds", "realtime_true", "looks")}
    newer = (f"; its last trade was newer than our feed's on {n['schwab_trade_newer']} of {n['compared']} looks"
             if s.get("compared") else "")
    return (f"Schwab data check ({len(done)} of {len(recs)} run(s) completed; session {'open' if s.get('session_open') is True else 'not confirmed open'}): "
            f"quotes on {n['rounds_served']} of {n['rounds']} looks, marked real time on {n['realtime_true']} of {n['looks']}{newer}. "
            "A measurement of one day, not a decision")
