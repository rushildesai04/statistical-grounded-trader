"""The site's Desk page (owner 2026-12-23, brief #73): every alert of the recent sessions followed through the same
five steps, with the recorded reason at the step where it stopped, so the owner can see what went right and wrong.

    heard -> rules -> quote -> traded -> result

One static file, built from the operations database and served by ``sgt.ops.chartserver`` at ``/<token>/desk``.
Read-only, no network, no price lookup. Nothing here is computed for a decision: it is a view of what the books
already recorded. The channel id and the message id are never read (named columns only).

What each step means, from ``fade_trades.status``:

    filtered   stopped at the rules (the recorded reason says which rule)
    skipped    passed the rules, stopped at the quote check (no print, halted)
    other      passed both: a paper short was opened; ``net`` is set once the nightly settle booked it

A session with no alert at all is shown as such (2026-12-21 and 12-22 arrived silent and no page said so).
"""
from __future__ import annotations

import json
import logging
from datetime import datetime
from pathlib import Path

from sgt.ops import theme
from sgt.ops.charts import DOC_HEAD, STOP, finite
from sgt.ops.store import OpsStore

log = logging.getLogger(__name__)
TEMPLATE = Path(__file__).with_name("templates") / "desk.html"
SCRIPT = Path(__file__).with_name("templates") / "desk.js"      # the page's own script, put in at build time
# Borrow groups (prereg_fade_high_fee_2026-12-23): the fact recorded AT the alert from IBKR's stock-loan list.
HF_FEE = 100.0                # % a year; fixed by that registration, not tuned here
# Results by borrow group are shown for the sample the idea was found in only. Later alerts are counted, and their
# results are held for the registered read at 60 (nothing is computed before it).
HOLD_AFTER = "2026-12-18"
SESSIONS = 20                 # sessions on the page: about one month
MAX_ALERTS = 2500             # bound on rows sent to the browser (a busy session has about 40)
MAX_TEXT = 160
STAGES = ("heard", "rules", "quote", "traded", "result")
# the names the Books page uses (sgt.ops.positions); an unknown key is shown as it is
BOOK_NAMES = {"megacap": "Megacap long / short", "megacap_ext": "Megacap extended", "megacap_overlay": "Megacap overlay",
              "megacap_long": "Megacap long stock picks", "tom": "Turn-of-month SPY", "etf:B_6040": "60 / 40 benchmark",
              "etf:F1_dual_momentum": "ETF dual momentum", "etf:F2_6040_trend": "ETF 60 / 40 trend"}
ALERT_COLS = ("id", "symbol", "session", "alert_type", "posted_at", "status", "reason", "weight", "est_entry",
              "est_entry_at", "est_exit", "est_exit_at", "entry_ts", "entry", "cover", "cost_rt", "gross", "net",
              "settled_at", "edited", "ib_avail", "ib_fee")


def stage_of(status: str, net) -> str:
    """The step an alert reached. ``result`` only when the settle booked a net figure."""
    if status == "filtered":
        return "rules"
    if status == "skipped":
        return "quote"
    return "result" if net is not None else "traded"


def cohort_of(avail, fee) -> str:
    """The borrow group of an alert: ``hf`` shares on offer at HF_FEE or more, ``lf`` shares on offer below it (a fee
    that was not published counts as below), ``none`` no shares, ``unknown`` no fact recorded."""
    if avail is None:
        return "unknown"
    if avail <= 0:
        return "none"
    return "hf" if fee is not None and fee >= HF_FEE else "lf"


def _text(v, n: int = MAX_TEXT):
    return None if v is None else str(v)[:n]


def _sessions(c) -> list[str]:
    """The last trading sessions the books know: every session a daily book marked, plus any session with an alert.
    The daily books mark every session, so a day the alert channel was silent is still in the list."""
    rows = c.execute("SELECT session FROM book_nav UNION SELECT session FROM fade_trades ORDER BY session DESC LIMIT ?",
                     (SESSIONS,)).fetchall()
    return sorted(r[0] for r in rows)


def _alerts(c, first: str) -> list[dict]:
    rows = c.execute(f"SELECT {', '.join(ALERT_COLS)} FROM fade_trades WHERE session >= ? ORDER BY posted_at DESC LIMIT ?",
                     (first, MAX_ALERTS)).fetchall()
    out = []
    for r in rows:
        d = dict(zip(ALERT_COLS, r))
        d["stage"] = stage_of(d["status"], d["net"])
        d["cohort"] = cohort_of(d["ib_avail"], d["ib_fee"])
        for k in ("symbol", "alert_type", "status", "reason"):
            d[k] = _text(d[k], 24 if k == "symbol" else MAX_TEXT)
        out.append(d)
    return out[::-1]


def _days(sessions: list[str], alerts: list[dict]) -> list[dict]:
    """One row per session: how many alerts reached each step, and the booked result as a share of the book."""
    days = {s: {"session": s, "heard": 0, "rules": 0, "quote": 0, "traded": 0, "result": 0, "wins": 0, "losses": 0,
                "stops": 0, "book_pct": 0.0, "open": 0} for s in sessions}
    for a in alerts:
        d = days.get(a["session"])
        if d is None:
            continue
        d["heard"] += 1
        if a["stage"] == "rules":
            d["rules"] += 1
        elif a["stage"] == "quote":
            d["quote"] += 1
        else:
            d["traded"] += 1
            if a["stage"] == "result":
                d["result"] += 1
                d["wins"] += a["net"] > 0
                d["losses"] += a["net"] <= 0
                d["stops"] += (a["reason"] or "").startswith("stop")
                d["book_pct"] += a["net"] * (a["weight"] or 0.0)
            else:
                d["open"] += 1
    return [days[s] for s in sessions]


def _books(c, first: str, days: list[dict]) -> list[dict]:
    """Every book over the same sessions, on its own capital: the daily books from their marks, the alert shorts from
    their booked trades. Simulated books; the figures are not summed into one account."""
    out = []
    by: dict[str, list] = {}
    for strategy, session, nav, ret in c.execute(
            "SELECT strategy, session, nav, ret FROM book_nav WHERE session >= ? ORDER BY strategy, session", (first,)):
        by.setdefault(strategy, []).append((session, nav, ret))
    for key, rows in by.items():
        cum, curve = 1.0, []
        for session, _nav, ret in rows:
            cum *= 1.0 + (ret or 0.0)
            curve.append([session, cum - 1.0])
        out.append({"key": key, "name": BOOK_NAMES.get(key, key), "sessions": len(rows), "ret": cum - 1.0, "curve": curve})
    cum, curve, n = 0.0, [], 0
    for d in days:
        if d["heard"]:
            n += 1
        cum += d["book_pct"]
        curve.append([d["session"], cum])
    out.append({"key": "fade", "name": "Alert shorts", "sessions": n, "ret": cum, "curve": curve})
    # the alert longs: their booked trades, each at its own share of the book (measurement book)
    per = dict(c.execute("SELECT session, SUM(net * COALESCE(weight, 0)) FROM long_trades WHERE net IS NOT NULL "
                         "AND session >= ? GROUP BY session", (first,)).fetchall())
    cum, curve = 0.0, []
    for d in days:
        cum += per.get(d["session"]) or 0.0
        curve.append([d["session"], cum])
    out.append({"key": "long", "name": "Alert longs", "sessions": len(per), "ret": cum, "curve": curve})
    return sorted(out, key=lambda b: -b["ret"])


def _feed(db: OpsStore, c, sessions: list[str], days: list[dict]) -> dict:
    """What the page can say about the alert channel from the books' own records: the last alert, the listener's last
    sign of life, the last hourly catch-up, and the sessions that arrived with no alert."""
    last = c.execute("SELECT max(posted_at) FROM fade_trades").fetchone()[0]
    catchup = {}
    try:
        catchup = json.loads(db.flag("alert_catchup") or "{}")
    except ValueError:
        log.warning("alert_catchup flag unreadable")
    return {"last_alert": last, "heartbeat": db.flag("fade_heartbeat"),
            "catchup_ok": catchup.get("ok") if isinstance(catchup, dict) else None,
            "catchup_at": _text(catchup.get("at"), 40) if isinstance(catchup, dict) else None,
            "silent": [d["session"] for d in days if d["heard"] == 0]}


def data(db: OpsStore, now: datetime) -> dict:
    errors: list[str] = []
    with db.read() as c:
        sessions = _sessions(c)
        first = sessions[0] if sessions else "9999-12-31"
        alerts = _alerts(c, first)
        days = _days(sessions, alerts)
        try:
            books = _books(c, first, days)
        except Exception as exc:  # noqa: BLE001 - said on the page; the alert record still shows
            log.exception("desk: book comparison failed")
            books, errors = [], [f"book comparison unavailable ({type(exc).__name__})"]
        feed = _feed(db, c, sessions, days)
    if len(alerts) >= MAX_ALERTS:
        errors.append(f"only the last {MAX_ALERTS} alerts are shown")
    return {"generated": now.isoformat(), "sessions": sessions, "stages": list(STAGES), "alerts": alerts, "days": days,
            "books": books, "feed": feed, "errors": errors, "stop": STOP, "hf_fee": HF_FEE, "hold_after": HOLD_AFTER}


def render(payload: dict) -> str:
    js = json.dumps(finite(payload), allow_nan=False).replace("<", "\\u003c")   # untrusted text can never end the script
    page = theme.apply(TEMPLATE.read_text()).replace("/*DESK-JS*/", SCRIPT.read_text(), 1)   # theme, then the script
    return DOC_HEAD + page.replace("/*DESK*/null", js, 1)                                       # the data last


def build(db: OpsStore, now: datetime) -> str:
    return render(data(db, now))
