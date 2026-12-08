"""The entry cards kept for the site's report page (2026-12-08). Since that date the entry TEXT is the short one of
``sgt.fast.brief``; what the long card used to say is still built, and is kept unstyled in the audit table. Tests that
checked the card's content in the text check it here."""
from __future__ import annotations

import json


def cards(db) -> list[str]:
    with db.read() as c:
        rows = c.execute("SELECT detail FROM audit WHERE event='entry_card' ORDER BY id").fetchall()
    return [json.loads(r[0])["card"] for r in rows]


def card(db, i: int = -1) -> str:
    return cards(db)[i]
