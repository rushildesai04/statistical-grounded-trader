"""What the owner's broker accounts hold, as the runner last read them: the reader of ``reports/brokers/holdings.json``.

Owner brief 2026-12-18 (#69): "A disabled SGT order switch does not establish that my broker accounts have no
holdings. For supported connections, show authorized read-only account and position information, with source and
freshness. Where the runner cannot access a connection, display 'unavailable' or 'local connection only', rather than
empty balances or positions. Distinguish existing broker holdings, SGT-managed positions, and whether SGT may submit
orders."

The scheduled link check (``sgt.brokers.connect.runner``) writes the file from the one read-only request it already
makes. This module imports nothing from the connection package and holds no credential. It turns the file and the
link state into rows for the Books page. The file is treated as hostile bytes: bounded, strictly typed, and an
absent or unusable value is "not given", never zero. Nothing here reaches a book, a study or a total.
"""
from __future__ import annotations

import json
import math
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

from sgt.brokers import link_state

NAME = "holdings.json"
MAX_BYTES = 2_000_000
MAX_ACCOUNTS, MAX_POSITIONS = 10, 200
STALE = timedelta(hours=30)              # the check runs twice a day: older than this is said as not current
ET = ZoneInfo("America/New_York")
# who can read an account from this server, in the owner's words (never an empty table in place of one of these)
READ, LOCAL_ONLY, NOT_LINKED, UNAVAILABLE = "read by this server", "local connection only", "not linked", "unavailable"
LOCAL_ONLY_WHY = ("This broker's connection lives on the Mac only: this server cannot read it, so its balances and "
                  "positions are not shown here. They are not zero.")
NOT_LINKED_WHY = ("No sign-in for this broker has been handed to this server: its balances and positions are not shown "
                  "here. They are not zero. A connection on the Mac, if there is one, is local only.")
# whether SGT has ANY code path that could send an order to this broker (the switch itself is in the link state)
ORDER_PATH = {"schwab": True, "webull": False, "robinhood": False}


def _text(x: object, limit: int) -> str:
    return re.sub(r"[^\x20-\x7e]", "?", str(x))[:limit]


def _num(x: object) -> float | None:
    if isinstance(x, bool) or not isinstance(x, (int, float)):
        return None
    return float(x) if math.isfinite(x) and abs(x) < 1e12 else None


def _t(x: object) -> datetime | None:
    if not isinstance(x, str) or len(x) > 40:
        return None
    try:
        t = datetime.fromisoformat(x.replace("Z", "+00:00"))
    except ValueError:
        return None
    return t if t.tzinfo else None


def _et(t: datetime | None) -> str | None:
    return f"{t.astimezone(ET):%a %m-%d %H:%M} ET" if t else None


def read(path: Path) -> dict:
    """The snapshot file, or {} when it is missing, too large, or not what the check writes."""
    try:
        raw = Path(path).read_bytes()
        data = json.loads(raw) if len(raw) <= MAX_BYTES else {}
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) and isinstance(data.get("brokers"), dict) else {}


def _account(a: object) -> dict | None:
    if not isinstance(a, dict):
        return None
    positions = []
    raw = a.get("positions") if isinstance(a.get("positions"), list) else []
    for p in raw[:MAX_POSITIONS]:
        if isinstance(p, dict):
            positions.append({"symbol": _text(p.get("symbol") or "?", 32), "asset": _text(p.get("asset") or "not given", 24),
                              "qty": _num(p.get("qty")), "value": _num(p.get("value")),
                              "avg_price": _num(p.get("avg_price")), "sgt_qty": 0})
    more = a.get("more_positions")
    return {"label": _text(a.get("label") or "account", 40), "type": _text(a.get("type") or "not given", 20),
            "cash": _num(a.get("cash")), "available": _num(a.get("available")), "value": _num(a.get("value")),
            "positions": positions,
            "more_positions": (more if isinstance(more, int) and not isinstance(more, bool) and 0 <= more < 100_000 else 0)
            + max(0, len(raw) - MAX_POSITIONS)}


def rows(snapshot: dict, links: dict, now: datetime, sgt_positions: dict[str, float] | None = None) -> list[dict]:
    """One row per broker for the page. ``links`` is the link state (``link_state.read``); ``sgt_positions`` maps a
    symbol to the quantity this system's own real-money ledger holds (empty today): it is shown beside the broker's
    figure and never subtracted from it, because the ledger does not say which account holds it."""
    brokers = snapshot.get("brokers") if isinstance(snapshot.get("brokers"), dict) else {}
    link_rows = links.get("links") if isinstance(links.get("links"), dict) else {}
    switch_on = links.get("order_path") == "on"
    out = []
    for b, title in link_state.TITLES.items():
        link = link_rows.get(b) if isinstance(link_rows.get(b), dict) else {}
        stage = link.get("stage") if link.get("stage") in link_state.STAGES else link_state.NOT_LINKED
        e = brokers.get(b) if isinstance(brokers.get(b), dict) else None
        if not ORDER_PATH.get(b):
            orders = "no: SGT has no order path for this broker"
        elif switch_on:
            orders = "YES: the real-order switch was ON at the last link check"
        else:
            orders = "no: the real-order switch is off (and the order path needs its own sign-in, which is not on this server)"
        row = {"broker": b, "title": title, "orders": orders, "orders_on": bool(ORDER_PATH.get(b) and switch_on),
               "source": None, "as_of": None, "checked": _et(_t(link.get("checked_at"))), "current": False,
               "why": "", "accounts": []}
        if stage == link_state.NOT_SUPPORTED:
            out.append({**row, "access": LOCAL_ONLY, "why": LOCAL_ONLY_WHY})
            continue
        if stage == link_state.NOT_LINKED:
            out.append({**row, "access": NOT_LINKED, "why": NOT_LINKED_WHY})
            continue
        as_of = _t(e.get("as_of")) if e else None
        accounts = [x for x in (_account(a) for a in (e.get("accounts") if e and isinstance(e.get("accounts"), list) else [])[:MAX_ACCOUNTS]) if x]
        if e is None or as_of is None:
            out.append({**row, "access": UNAVAILABLE,
                        "why": _text((e or {}).get("why") or "this server has not read the accounts yet (the link check "
                                     "reads them twice a day); balances and positions are not shown. They are not zero.", 300)})
            continue
        for a in accounts:
            for p in a["positions"]:
                p["sgt_qty"] = float((sgt_positions or {}).get(p["symbol"], 0) or 0)
        fresh = bool(e.get("refreshed") is True) and now - as_of <= STALE
        why = "" if fresh else _text(e.get("why") or f"not refreshed since {_et(as_of)}", 300)
        out.append({**row, "access": READ, "source": _text(e.get("source") or "read-only", 120), "as_of": _et(as_of),
                    "age_hours": round(max(0.0, (now - as_of).total_seconds() / 3600), 1), "current": fresh,
                    "why": "" if fresh else "NOT CURRENT: " + why, "accounts": accounts})
    return out
