"""The site's report page (owner 2026-12-08: "move long historical statistics, indicator readings, research samples,
benchmark comparisons, and technical diagnostics to the site or an optional detailed report"; "keep price sources
and detailed provenance accessible through the site").

Since that date the texts are short (``sgt.fast.brief``, ``sgt.ops.day_brief``). What they no longer carry is not
dropped: it is kept here, word for word as it used to be texted.

- the nightly report in full (``sgt.ops.digest.build``), as the 20:50 job built it;
- the midnight summary in full (``sgt.ops.summary.build``);
- every entry card of the last sessions (``fade_texts.ask_text``, ``long_book.entry_text``), kept at the entry.

A static page, rebuilt by the two jobs that write its text; the chart server only reads the file (same secret path,
same headers, GET / HEAD). Everything shown is text of our own jobs, and it is still put on the page as DATA: escaped,
bounded in size, never markup. Nothing here reads a price, decides, sizes or changes a record.
"""
from __future__ import annotations

import html
import json
import logging
import os
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Callable

from sgt.ops import chartserver, pagefile, theme
from sgt.ops.sms_style import plain
from sgt.ops.store import OpsStore, iso

log = logging.getLogger(__name__)

PAGE = Path("reports/charts/report.html")
STATE = Path("reports/charts/report.json")      # the last full texts, by kind (the two jobs run hours apart)
KINDS = {"night": "Nightly report, in full", "midnight": "Midnight summary, in full"}
# 2026-12-15 (sgt.ops.early_review): a section that exists only once its text does, shown above the nightly report
EXTRA = {"review": "Registered early look of the alert short book"}
CARD_EVENT = "entry_card"                        # audit.event of a kept entry card
CARD_MAX = 3000                                  # characters of a kept card
AUDIT_ROOM = 3800                                # OpsStore.audit cuts its JSON at 4,000: a card is shortened to fit whole
TEXT_MAX = 60_000                                # characters of one kept text (the report is about 10,000)
STATE_MAX = 400_000                              # bytes of the state file that are read back
CARD_DAYS = 5                                    # calendar days of entry cards shown
CARDS_MAX = 120                                  # entry cards shown at most


def keep_card(db: OpsStore, book: str, ref: int, symbol: str, build: Callable[[], str]) -> None:
    """Keep one entry card for the page. ``build`` makes the card (it reads the database, so it runs in here: a card
    that cannot be built or kept is logged and never stops the entry or its text). Stored unstyled and whole: a card
    that would not fit the audit row is shortened here, at a line, so the row always holds valid JSON."""
    try:
        # a line that carries the site's secret link is dropped (the page sits behind that link; the secret is not
        # copied into the audit table). The entry cards carry none today; a public chart link stays.
        card = without_link(plain(str(build())), chartserver.link())[:CARD_MAX]
        while card and len(json.dumps({"book": book, "ref": ref, "symbol": symbol, "card": card})) > AUDIT_ROOM:
            card = card[:max(0, len(card) - 200)].rsplit("\n", 1)[0]
        db.audit(CARD_EVENT, book=book, ref=ref, symbol=symbol, card=card)
    except Exception:  # noqa: BLE001 - a copy for the site; the trade and its text stand without it
        log.exception("entry card of %s %s not kept", book, symbol)


def cards(db: OpsStore, since: datetime, limit: int = CARDS_MAX) -> list[dict]:
    """Kept entry cards since ``since``, newest first. A row that cannot be read is skipped."""
    with db.read() as c:
        rows = c.execute("SELECT at, detail FROM audit WHERE event=? AND at>=? ORDER BY id DESC LIMIT ?",
                         (CARD_EVENT, iso(since), int(limit))).fetchall()
    out = []
    for r in rows:
        try:
            d = json.loads(r["detail"])
        except (TypeError, ValueError):
            continue
        if isinstance(d, dict) and isinstance(d.get("card"), str):
            out.append({"at": r["at"], "book": str(d.get("book") or ""), "symbol": str(d.get("symbol") or ""),
                        "card": d["card"]})
    return out


def _state(path: Path) -> dict:
    try:
        if path.stat().st_size > STATE_MAX:
            log.error("report state is over %d bytes: started again", STATE_MAX)
            return {}
        d = json.loads(path.read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except FileNotFoundError:
        return {}
    except (OSError, ValueError):
        log.exception("report state unreadable: started again")
        return {}


def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(dir=path.parent, prefix=path.stem + ".", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(text)
        os.replace(name, path)
    except BaseException:
        Path(name).unlink(missing_ok=True)
        raise


def without_link(text: str, link: str) -> str:
    """``text`` without any line that carries the site's secret link (the page sits behind that link already)."""
    return "\n".join(ln for ln in text.split("\n") if not (link and link in ln)) if link else text


TEMPLATE = """<title>SGT Report</title>
<!--SGT-FONTS-->
<style>
/*SGT-TOKENS*/
.wrap { max-width: 960px; margin: 0 auto; padding: 18px 16px 60px; }
h1 { font: 700 26px var(--display, system-ui); margin: 18px 0 6px; }
h2 { font: 600 17px var(--display, system-ui); margin: 28px 0 4px; }
.when, .lede { color: var(--muted, #8a93a6); font-size: 13px; margin: 0 0 8px; }
pre { white-space: pre-wrap; overflow-wrap: anywhere; font: 400 13px/1.55 var(--mono, ui-monospace, monospace);
      background: var(--panel, #11151d); border: 1px solid var(--rule, #232a36); border-radius: 10px; padding: 14px;
      margin: 0 0 10px; }
details { margin: 0 0 8px; } summary { cursor: pointer; font: 600 14px var(--body, system-ui); padding: 6px 0; }
nav.tabs { display: flex; }
/*SGT-POLISH*/
</style>
<script>/*SGT-THEME-EARLY*/</script>
</head>
<body>
<div class="wrap">
  <nav class="tabs" aria-label="Pages">
    <a id="nav-tape" href="#">Fade Tape</a>
    <a id="nav-books" href="#">Books</a>
    <a id="nav-lab" href="#">Lab</a>
    <a href="#top" aria-current="page">Report</a>
  </nav>
  <div id="top">
    <h1>Full report</h1>
    <p class="lede">The detail the texts no longer carry, word for word. Every book is paper: no figure here is a
      broker fill. A past average is a description of the record, not a forecast for any trade.</p>
  </div>
<!--BODY-->
</div>
<script>
(function () {                               // the other pages sit beside this one, under the same secret path
  var base = location.pathname.replace(/\\/report\\/?$/, "/");
  [["nav-tape", ""], ["nav-books", "books"], ["nav-lab", "lab"]].forEach(function (p) {
    var a = document.getElementById(p[0]); if (a) a.setAttribute("href", base + p[1]); });
})();
</script>
</body>
</html>
"""


def _et(at: str) -> str:
    try:
        from sgt.fast.fade_rule import ET

        return f"{datetime.fromisoformat(at).astimezone(ET):%a %m-%d %H:%M} ET"
    except (TypeError, ValueError):
        return "time not on record"


def render(state: dict, kept: list[dict]) -> str:
    """The page. Every text is escaped; nothing from a text becomes markup."""
    body: list[str] = []
    for kind, title in EXTRA.items():
        sec = state.get(kind) if isinstance(state.get(kind), dict) else None
        if sec and isinstance(sec.get("text"), str):
            body += [f"<h2>{html.escape(title)}</h2>", f'<p class="when">Built {html.escape(_et(str(sec.get("at"))))}</p>',
                     f"<pre>{html.escape(sec['text'])}</pre>"]
    for kind, title in KINDS.items():
        sec = state.get(kind) if isinstance(state.get(kind), dict) else None
        body.append(f"<h2>{html.escape(title)}</h2>")
        if not sec or not isinstance(sec.get("text"), str):
            body.append('<p class="when">Not written yet.</p>')
            continue
        body.append(f'<p class="when">Built {html.escape(_et(str(sec.get("at"))))}</p>')
        body.append(f"<pre>{html.escape(sec['text'])}</pre>")
    body.append(f"<h2>Entry cards, last {CARD_DAYS} days</h2>")
    body.append('<p class="when">What was known at each entry, as the entry text used to carry it.</p>'
                if kept else '<p class="when">None kept yet.</p>')
    for k in kept:
        head = f"{k['symbol']} {k['book']} · {_et(k['at'])}"
        body.append(f"<details><summary>{html.escape(head)}</summary><pre>{html.escape(k['card'])}</pre></details>")
    from sgt.ops.charts import DOC_HEAD

    return DOC_HEAD + theme.apply(TEMPLATE).replace("<!--BODY-->", "\n".join(body), 1)


def update(db: OpsStore, kind: str | None, text: str | None, now: datetime, *, page: Path = PAGE,
           state: Path = STATE) -> bool:
    """Keep ``text`` as the latest of its ``kind`` (None: only rebuild) and rebuild the page. Never raises: the page
    is a copy for reading, and the job that calls this has a text to send. False = not rebuilt (logged)."""
    try:
        if now.tzinfo is None:
            now = now.replace(tzinfo=timezone.utc)
        st = _state(state)
        if kind is not None:
            if kind not in KINDS and kind not in EXTRA:
                raise ValueError(f"unknown report kind {kind!r}")
            st[kind] = {"at": iso(now), "text": plain(str(text or ""))[:TEXT_MAX]}     # unstyled: searchable
            _write(state, json.dumps({k: st[k] for k in (*KINDS, *EXTRA) if k in st}))
        pagefile.publish(page, render(st, cards(db, now - timedelta(days=CARD_DAYS))), now)
        return True
    except Exception:  # noqa: BLE001 - said in the log; the texts go out without the page
        log.exception("report page not rebuilt")
        return False
