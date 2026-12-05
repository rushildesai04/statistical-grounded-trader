"""The site's Books page (owner 2026-12-05): one static file, built from ``sgt.ops.positions`` and served by
``sgt.ops.chartserver`` at ``/<token>/books``. No network, no price lookup, nothing written but the page.

The owner-setup list shown on it (``config/owner_setup.json``) is a separate thing from the nightly report's
"needs you" block: that block is for operational alerts (something is failing or due); the setup list is what only
the owner can do to open a new capability (a broker sign-in, a vendor message). Nothing on that list is a failure.
"""
from __future__ import annotations

import json
import logging
from datetime import datetime
from pathlib import Path

from sgt.ops import positions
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
            out.append({"id": str(it["id"])[:40], "title": str(it["title"])[:80], "action": str(it["action"])[:MAX_TEXT],
                        "since": str(it.get("since") or "")[:10]})
        return out
    except FileNotFoundError:
        return []
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        log.warning("owner setup list %s unreadable", path)
        return []


def setup_line(path: Path = SETUP) -> str | None:
    """One short line for the nightly report, on its own and never inside "needs you". It is the same every night
    while the list is unchanged, so it carries the count only: the items and their steps are on the Books page."""
    items = setup_items(path)
    if not items:
        return None
    return f"Setup waiting on you: {len(items)} (not alerts; nothing is failing). List and steps: site, Books page."


def render(data: dict) -> str:
    payload = json.dumps(finite(data), allow_nan=False).replace("<", "\\u003c")   # untrusted text can never end the script
    return DOC_HEAD + TEMPLATE.read_text().replace("/*BOOKS*/null", payload, 1)


def build(db: OpsStore, now: datetime, root: Path | None = None) -> str:
    return render(positions.build(db, now, root, setup=setup_items()))
