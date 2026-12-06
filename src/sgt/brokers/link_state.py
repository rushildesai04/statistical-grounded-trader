"""What the cloud runner's broker links are, as last checked: the reader of ``reports/brokers/runner_link.json``.

The scheduled check (``sgt.brokers.connect.runner``) writes that file with no secret in it. The site's Books page
and the nightly report read it through this module, which imports nothing from the connection package and holds no
credential: it turns the file into the words shown. A link's state never reaches a book, a study or a total.

Owner 2026-12-05: "show the actual connection state"; "revocation, reconnect, expiry, and failure reporting";
"separate operational alerts from owner setup actions". So: a broker that was never linked is a SETUP item (the
site's setup list, one count line in the report). A link that existed and lapsed, was refused, keeps failing or is
due for its weekly sign-in is an operational line under NEEDS YOU.
"""
from __future__ import annotations

import json
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

STATE = Path("reports/brokers/runner_link.json")
MAX_STATE = 64_000
# the stage words of sgt.brokers.connect.core (a test pins that they are the same) and the runner's own
CONNECTED, EXPIRED, REFUSED = "connected", "expired", "refused by the broker"
NOT_LINKED, NOT_SUPPORTED, UNVERIFIED = "not linked", "not supported on the runner", "could not be verified"
STAGES = (CONNECTED, EXPIRED, REFUSED, NOT_LINKED, NOT_SUPPORTED, UNVERIFIED)
SOON, STALE, FAILS = timedelta(hours=36), timedelta(hours=30), 3
TITLES = {"schwab": "Charles Schwab", "webull": "Webull", "robinhood": "Robinhood"}
SHOWN = ("account identity", "positions and balances", "market data", "options data", "shortable / locate", "orders")
ET = ZoneInfo("America/New_York")
SAFE = "Trades are unaffected: no book reads a broker."


def _text(x: object, limit: int) -> str:
    return re.sub(r"[^\x20-\x7e]", "?", str(x))[:limit]


def _t(x: object) -> datetime | None:
    try:
        t = datetime.fromisoformat(str(x).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return None
    return t if t.tzinfo else t.replace(tzinfo=timezone.utc)


def _et(t: datetime | None) -> str | None:
    return f"{t.astimezone(ET):%a %m-%d %H:%M} ET" if t else None


def read(path: Path = STATE) -> dict:
    """The state file, or {} when it is missing, too large, or not what the check writes."""
    try:
        raw = Path(path).read_bytes()
        data = json.loads(raw) if len(raw) <= MAX_STATE else {}
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) and isinstance(data.get("links"), dict) else {}


def verdict(text: object) -> str:
    """A capability as one word for the site: never the sentence (it can name the last digits of an account)."""
    m = re.match(r"(yes|unavailable|not verified|disabled here)", str(text))
    return m.group(1) if m else "not verified"


def rows(state: dict, now: datetime) -> list[dict]:
    """One row per broker for the site: plain bounded text, a tone, no identifier of an account."""
    out = []
    links = state.get("links") if isinstance(state.get("links"), dict) else {}
    written = _t(state.get("written_at"))
    for b, title in TITLES.items():
        r = links.get(b) if isinstance(links.get(b), dict) else {}
        stage = r.get("stage") if r.get("stage") in STAGES else NOT_LINKED
        due, checked, last_ok = _t(r.get("expires_at")), _t(r.get("checked_at")), _t(r.get("last_ok_at"))
        tone = {CONNECTED: "ok", EXPIRED: "bad", REFUSED: "bad", UNVERIFIED: "wait"}.get(stage, "plain")
        words = {CONNECTED: "connected, read-only"}.get(stage, stage)     # short: a status is one glance (the rest is the detail)
        if stage == CONNECTED and due is not None and due - now <= SOON:
            tone, words = "wait", "connected; sign-in due soon"
        caps = r.get("capabilities") if isinstance(r.get("capabilities"), dict) else {}
        out.append({"broker": b, "title": title, "stage": stage, "words": words, "tone": tone,
                    "detail": _text(r.get("detail") or "", 300) if stage in (NOT_SUPPORTED, UNVERIFIED, EXPIRED, REFUSED)
                    else "no sign-in has been handed to this server" if stage == NOT_LINKED else "",
                    "checked": _et(checked), "last_ok": _et(last_ok), "due": _et(due) if stage == CONNECTED else None,
                    "caps": [[k, verdict(caps[k])] for k in SHOWN if k in caps] if stage == CONNECTED else []})
    return [{"written": _et(written), "order_path": "on" if state.get("order_path") == "on" else "off",
             "ever": bool(state)}] + out


def needs(state: dict, now: datetime) -> list[str]:
    """The lines for the nightly report's NEEDS YOU block: only a link that exists and needs the owner. A broker
    that was never linked adds nothing here (it is a setup item)."""
    out: list[str] = []
    links = state.get("links") if isinstance(state.get("links"), dict) else {}
    live = {b: r for b, r in links.items() if b in TITLES and isinstance(r, dict)
            and r.get("stage") in (CONNECTED, EXPIRED, REFUSED, UNVERIFIED)}
    for b, r in live.items():
        title, stage = TITLES[b], r["stage"]
        again = f"On the Mac: python scripts/broker_setup.py connect {b} (it hands the new sign-in to the runner)."
        if stage == EXPIRED:
            out.append(f"{title} runner link: the sign-in lapsed. {again} {SAFE}")
        elif stage == REFUSED:
            out.append(f"{title} runner link: the broker refused the stored sign-in (revoked or changed). {again} {SAFE}")
        elif stage == UNVERIFIED and int(r.get("fails") or 0) >= FAILS:
            ok = _et(_t(r.get("last_ok_at")))
            out.append(f"{title} runner link: not verified for {int(r['fails'])} checks in a row"
                       f"{f' (last good {ok})' if ok else ''}. {SAFE}")
        elif stage == CONNECTED:
            due = _t(r.get("expires_at"))
            if due is not None and due - now <= SOON:
                out.append(f"{title} sign-in due by {_et(due)}. {again}")
    written = _t(state.get("written_at"))
    if live and (written is None or now - written > STALE):
        out.append(f"broker link check has not run since {_et(written) or 'an unknown time'}: the links are not being "
                   f"renewed. {SAFE}")
    return out
