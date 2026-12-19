"""The site's Books page (owner 2026-12-05): one static file, built from ``sgt.ops.positions`` and served by
``sgt.ops.chartserver`` at ``/<token>/books``. No network, no price lookup, nothing written but the page.

The owner-setup list shown on it (``config/owner_setup.json``) is a separate thing from the nightly report's
"needs you" block: that block is for operational alerts (something is failing or due); the setup list is what only
the owner can do to open a new capability (a broker sign-in, a vendor message). Nothing on that list is a failure.
"""
from __future__ import annotations

import json
import logging
import re
from datetime import datetime
from pathlib import Path

from sgt.brokers import holdings_state, link_state
from sgt.ops import positions, theme
from sgt.ops.charts import DOC_HEAD, finite
from sgt.ops.store import OpsStore

log = logging.getLogger(__name__)
TEMPLATE = Path(__file__).with_name("templates") / "books.html"
SETUP = Path(__file__).resolve().parents[3] / "config" / "owner_setup.json"      # /app/config on the runner
MAX_SETUP_BYTES, MAX_SETUP_ITEMS, MAX_TEXT = 50_000, 20, 400


def setup_items(path: Path = SETUP) -> list[dict]:
    """The owner's open setup actions: [{id, title, action, since}], bounded and plain text. A missing or malformed
    file is an empty list (logged): the list is information, it never stops a page or a report."""
    try:
        if path.stat().st_size > MAX_SETUP_BYTES:
            raise ValueError("too large")
        raw = json.loads(path.read_text())
        items = raw["items"]
        out = []
        for it in items[:MAX_SETUP_ITEMS]:
            if it.get("done"):
                continue
            link = str(it.get("link") or "")
            out.append({"id": str(it["id"])[:40], "title": str(it["title"])[:80], "action": str(it["action"])[:MAX_TEXT],
                        "since": str(it.get("since") or "")[:10],
                        # a broker item carries the state as last recorded here (the runner cannot see the Mac's
                        # keychain) and the broker's own official page; only an https link to a listed host is kept
                        "kind": "broker" if it.get("kind") == "broker" else "action",
                        "state": str(it.get("state") or "")[:120],
                        "link": link if _official(link) else ""})
        return out
    except FileNotFoundError:
        return []
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        log.warning("owner setup list %s unreadable", path)
        return []


OFFICIAL_HOSTS = ("developer.schwab.com", "www.webull.com", "developer.webull.com", "robinhood.com", "alpaca.markets")


def _official(link: str) -> bool:
    """True for an https link whose host is one of the listed official sites (a setup file can never put another
    address, a script address or the site's own secret path on the page)."""
    m = re.fullmatch(r"https://([a-z0-9.-]+)(/[A-Za-z0-9._~/-]*)?", link)
    return bool(m) and m.group(1) in OFFICIAL_HOSTS


def setup_line(path: Path = SETUP) -> str | None:
    """One short line for the nightly report, on its own and never inside "needs you". It is the same every night
    while the list is unchanged, so it carries the count only: the items and their steps are on the Books page."""
    items = setup_items(path)
    if not items:
        return None
    return f"Setup waiting on you: {len(items)} (not alerts; nothing is failing). List and steps: site, Books page."


def render(data: dict) -> str:
    payload = json.dumps(finite(data), allow_nan=False).replace("<", "\\u003c")   # untrusted text can never end the script
    return DOC_HEAD + theme.apply(TEMPLATE.read_text()).replace("/*BOOKS*/null", payload, 1)   # theme first


def broker_links(now: datetime, reports: Path) -> tuple[list[dict], list[str]]:
    """(the runner's broker links as rows for the page, the lines that need the owner). What the scheduled check on
    this machine last wrote, with no secret in it; an unreadable state is an empty table (logged), never a stopped
    page. A broker never linked is not in the second list: that is a setup step, shown in the setup cards."""
    try:
        state = link_state.read(reports / "brokers" / "runner_link.json")
        return link_state.rows(state, now), link_state.needs(state, now)
    except Exception:  # noqa: BLE001 - the page still builds; the table says nothing rather than something wrong
        log.exception("books page: broker link state unreadable")
        return [], []


def broker_accounts(now: datetime, reports: Path, live_broker: dict | None = None) -> dict:
    """What the owner's broker accounts hold as this server last read them (read-only), one row per broker, with
    the source and the time of the read. A broker this server cannot read is said as such ("local connection only",
    "not linked", "unavailable"): never an empty table. ``live_broker`` is this system's own real-money ledger
    section: its quantities are shown beside the broker's, per symbol. Unreadable -> named, never a stopped page."""
    try:
        own: dict[str, float] = {}
        for p in ((live_broker or {}).get("positions") or []):
            if isinstance(p, dict) and p.get("symbol") and isinstance(p.get("qty"), (int, float)):
                own[p["symbol"]] = own.get(p["symbol"], 0.0) + float(p["qty"])
        folder = reports / "brokers"
        return {"rows": holdings_state.rows(holdings_state.read(folder / holdings_state.NAME),
                                            link_state.read(folder / "runner_link.json"), now, own)}
    except Exception:  # noqa: BLE001 - the page still builds; the section says it could not be read
        log.exception("books page: broker holdings unreadable")
        return {"rows": [], "error": "the broker accounts could not be read for this build"}


def build(db: OpsStore, now: datetime, root: Path | None = None) -> str:
    data = positions.build(db, now, root, setup=setup_items())
    reports = Path(root) if root is not None else Path(db.path).resolve().parent.parent
    data["links"], data["link_needs"] = broker_links(now, reports)
    data["broker_accounts"] = broker_accounts(now, reports, data.get("live_broker"))
    return render(data)
