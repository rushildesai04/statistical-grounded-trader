"""What every book holds now, what it traded before, and how each position changed (owner 2026-12-05: "I need to see
what each book holds now, what it traded previously, and how those positions changed").

Data for the site's Books page. Nothing here is a second set of accounts: the daily books are read through
``model_trades.episodes`` (the book's own orders, marks and per-symbol dollars), the alert books from their own trade
rows walked along the book the way ``fade.nav`` / ``long_book.nav`` compound them, decisions from the decision files
and the lifecycle record (``model_books``). Pure reads; no network; no price is looked up.

Three things are kept apart on purpose:

- a CHANGE is an order the book filled (open, increase, reduce, close; a reversal is a close and an open at the same
  fill). A session on which the book kept its weight has no change: it is shown on the position's timeline as
  "renewed" (that day's valid live decision still called it) or "carried" (no valid decision backed it), never as a
  purchase;
- an order still WAITING for its fill is listed as waiting, with no price and no dollars;
- a RESULT is the book's own figure. A closed position's is final. An open one's is its marked result to the last
  close the book booked. The daily books keep target weights and mark every holding to the close each session: they
  record no shares and no realized figure for a partial reduction, and none is made up here.

What does not exist is said, not filled in: every book is paper (no broker record); the megacap long stock picks are
stock positions, not option contracts; the options recorder stores data-quality counts and holds no position.
"""
from __future__ import annotations

import json
import logging
from datetime import date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from sgt.fast import est_costs, fade, long_book
from sgt.intraday.calendar import default_calendar
from sgt.ops import digest, model_books, model_trades
from sgt.ops.book import COST_BP, EPS, NAV0
from sgt.ops.store import OpsStore

log = logging.getLogger(__name__)
ET = ZoneInfo("America/New_York")
TRADING, EXPERIMENT, YARDSTICK = "Trading books", "Experiments and measurements", "Yardsticks"
SETTLE_LAG = timedelta(hours=5)             # the nightly settle (20:50 ET) follows a 16:00 close by under five hours
MAX_TIMELINE = 400                          # sessions on one position's timeline (a monthly ETF holding has ~250 a year)
MAX_SERIES = 260                            # sessions of a book's value drawn on its card (about a year)
HEADLINE_SESSIONS = 8                       # sessions in the page's "report headline by session" table
DAILY_COST = f"the book's {COST_BP:g} bp on every change of weight, charged on the book's value before that day's mark"
MODEL_POLICY = ("re-decided every session at 15:50 ET and booked at that close (paper); kept while the day's valid live "
                "decision still calls it; with no valid decision it is closed at the next session's official open "
                "(paper assumption)")

# book -> (name on the site, instrument, exit policy, first session the renewed / carried label can be trusted)
DAILY = {
    "megacap_long": ("Megacap long stock picks (21 names)",
                     "stock, long only. The daily model calls the stock up; no option contract is involved",
                     MODEL_POLICY, "2026-11-16"),
    "tom": ("Turn-of-month SPY", "ETF (SPY), long only",
            "bought at the close of the second-to-last session of a month, sold at the close of the third session of "
            "the next", None),
    "megacap": ("Megacap model test (6 names)", "stock, long and short", MODEL_POLICY, "2026-11-09"),
    "megacap_ext": ("Megacap model test (15 more names)", "stock, long and short", MODEL_POLICY, "2026-11-10"),
    "megacap_overlay": ("Megacap overlay (hold, step aside on short calls)", "stock, long only",
                        "holds each name; steps aside at the close of a day the model calls it short", None),
    "etf:B_6040": ("60/40 benchmark", "ETFs, long only", "monthly weights; held between", None),
    "etf:F1_dual_momentum": ("Dual momentum ETFs", "ETFs, long only", "monthly weights; held between", None),
    "etf:F2_6040_trend": ("60/40 with trend filter", "ETFs, long only", "monthly weights; held between", None),
}
# the one-line form of an exit policy for the positions table (the full text is on the position's own detail)
SHORT_POLICY = {MODEL_POLICY: "re-decided at 15:50 ET every session", "monthly weights; held between": "monthly weights"}


def _short(policy: str) -> str:
    return SHORT_POLICY.get(policy, policy if len(policy) <= 60 else policy[:57].rsplit(" ", 1)[0] + " ...")


def _kind(instrument: str) -> str:
    """'stock, long only. A ...' -> 'stock' (the table's short form; the full description is on the book and detail)."""
    return instrument.split(",")[0].split("(")[0].strip()
ALERT = {
    "fade": ("Alert fade (shorts)", "stock, short", TRADING,
             "stop 20% above the entry, or cover 60 minutes after it; always the same day",
             "settled result = the official bars replayed by the tested rule, after round-trip cost and an assumed "
             "0.5% locate fee; until the nightly settle it is a live estimate"),
    "long": ("Alert long book", "stock, long", TRADING,
             "the setup's own stop, target or time exit; always the same day",
             "settled result = the live order replayed on the official bars, after round-trip cost; until the nightly "
             "settle it is a live estimate"),
    "scan": ("Scanner (paused by the owner)", "stock, short", EXPERIMENT,
             "stop 20% above the entry, or cover 60 minutes after it", "as the alert fade; five trades, then paused"),
}
# 2026-12-05 (owner: "show each book's allocated capital alongside its dollar P&L and percentage return"; "for
# turn-of-month SPY, display the current $100,000 simulated allocation and distinguish the $2,000 pilot design. Do not
# silently resize it"). Every book is its own simulated $100,000 (``sgt.ops.book.NAV0``; the alert books compound from
# the same figure): nothing here changes a size, it only says the size each book already runs at. How much of that
# capital a book uses is READ from its own records (``_use``), never restated from a rule in prose. The pilot figure
# is the real-money design's (docs/research/live_pilot_schwab_2026-11-05.md, its table: "turn-of-month SPY | $2,000");
# the pilot was never enabled, so no result on this site is at that size.
PILOT = {"tom": {"usd": 2000.0, "note": "The real-money pilot design sizes this strategy at $2,000. The pilot is not "
                 "enabled and this paper book was never resized to it: every figure here is on the simulated "
                 "$100,000, which is why its days are large beside the other books'."}}


def _use_daily(rows: list[dict]) -> dict:
    """How much of its capital a daily book has had invested, from its own marks: gross weight at the last mark and
    the most on any session, and the largest single holding ever."""
    gross, top = [], 0.0
    for r in rows:
        h = [abs(v) for v in json.loads(r["holdings"] or "{}").values()]
        gross.append(sum(h))
        top = max([top] + h)
    return {"kind": "holdings", "now": gross[-1] if gross else 0.0, "peak": max(gross, default=0.0), "largest": top}


def _use_alert(rows: list[dict], walk: dict[int, dict]) -> dict:
    """The share of the book each settled trade was booked at: the smallest, the largest and the latest."""
    ws = [(r["weight"] if r["weight"] is not None else fade.WEIGHT) for r in rows if r["id"] in walk]
    return {"kind": "per trade", "n": len(ws), "low": min(ws, default=None), "high": max(ws, default=None),
            "last": ws[-1] if ws else None}


# What the combined headline is, said on the page beside it (owner 2026-12-05). No ledger keeps one shared account
# across the books (each ``book_nav`` chain and each alert book compounds alone), so no combined return exists.
COMBINED = ("The headline adds the dollars of separate simulated books, each run on its own $100,000. It is not the "
            "return of one shared account: no combined, capital-constrained account is kept, so the books never "
            "compete for the same cash and no combined percentage is shown. A percentage on this page is always one "
            "book's dollars on that book's own $100,000.")
RELIABLE = [
    "Daily books: orders, marks and per-symbol dollars from each book's first session. Per-symbol dollars of sessions "
    "before 2026-11-15 were replayed from daily closes afterwards (each within $1 of the book).",
    "Renewed / carried labels: from the first live 15:50 decision of each model book (megacap 2026-11-09, the 15 more "
    "names 2026-11-10, long stock picks 2026-11-16). Before 2026-11-09 the megacap test traded the previous evening's "
    "batch decision, approved by text: those sessions are not classified.",
    "The applied / closed / failed record of the 15:50 book step: from 2026-12-03.",
    "Alert books: every trade row from 2026-11-04 (shorts) and 2026-11-10 (longs). The line-by-line decision record "
    "starts 2026-11-23; trades before it show their prices and times only.",
    "No broker record exists: every book here is paper. Shares are not recorded by the daily books (they keep "
    "target weights), so none are shown for them.",
    "Execution model: each settled alert trade's line from the nightly model ledger (from 2026-11-22) is shown on "
    "the trade's detail, beside the settled result and never instead of it. A trade settled tonight is modeled later "
    "the same night.",
    "Alert trades: dollars are what the book booked, in its own settlement order, so a book's trades add up to its "
    "value and a figure never changes once booked. A trade settled or restated later than its day is flagged "
    "\"booked late\" with both amounts (NTCL of 2026-11-05, booked 11-20: $45.00 apart). The Fade Tape cards show the "
    "same booked figure since 2026-12-05; before that they used the book's value before the trade's day.",
]


EXEC_LEDGER = Path("exec_model") / "ledger.jsonl"      # scripts/exec_ledger.py --append, nightly; read-only here
MAX_LEDGER_BYTES, MAX_LEDGER_LINES = 5_000_000, 20_000
MODEL_LABELS = {
    "MODELED": "priced by the execution model (an estimate: latency, queue position and depth are assumed)",
    "UNRESOLVED": "priced, but kept out of the modeled average: short-sale restriction, no borrow, no data, or an exit "
                  "with no trade",
    "NO TRADE": "no trade under the model: the order would not have been sent",
}


def exec_model(root: Path) -> dict[tuple[str, int], dict]:
    """The execution model's own line for each settled alert trade (docs/findings/exec_model_2026-11-21.md), keyed by
    (book, trade id); the last line written for a trade wins. Shown beside the settled result, never instead of it
    and never added up here. A missing or unreadable ledger is an empty answer (logged): the page then says a trade
    is not modeled. Bounded, and every field checked: a line of another shape is skipped."""
    path = Path(root) / EXEC_LEDGER
    out: dict[tuple[str, int], dict] = {}
    try:
        if path.stat().st_size > MAX_LEDGER_BYTES:
            raise ValueError("too large")
        lines = path.read_text(errors="replace").splitlines()[-MAX_LEDGER_LINES:]
    except FileNotFoundError:
        return out
    except (OSError, ValueError):
        log.warning("execution-model ledger %s unreadable", path)
        return out
    num = lambda x: float(x) if isinstance(x, (int, float)) and not isinstance(x, bool) and x == x else None  # noqa: E731
    for line in lines:
        try:
            r = json.loads(line)
            book, tid, label, m = r["book"], r["id"], r["label"], r["model"]
        except (ValueError, KeyError, TypeError):
            continue
        if book not in ("short", "long") or not isinstance(tid, int) or isinstance(tid, bool) \
                or label not in MODEL_LABELS or not isinstance(m, dict):
            continue
        flags = r.get("flags") if isinstance(r.get("flags"), list) else []
        out[(book, tid)] = {"label": label, "means": MODEL_LABELS[label], "net": num(m.get("net")),
                            "gross": num(m.get("gross")), "entry": num(m.get("entry")), "exit": num(m.get("exit")),
                            "entry_at": _iso(_dt(m.get("entry_at"))), "exit_at": _iso(_dt(m.get("exit_at"))),
                            "flags": [str(f)[:24] for f in flags[:8]],
                            "written": _iso(_dt(r.get("written_at")))}
    return out


def category(strategy: str) -> str:
    g = digest.group(strategy)
    return YARDSTICK if g == digest.YARD else EXPERIMENT if g == digest.MEASURE else TRADING


def _iso(t: datetime | None) -> str | None:
    return t.astimezone(ET).isoformat(timespec="seconds") if t else None


def _dt(x) -> datetime | None:
    try:
        t = datetime.fromisoformat(str(x).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return None
    return t if t.tzinfo else t.replace(tzinfo=ZoneInfo("UTC"))


def _close(cal, session: str) -> datetime | None:
    try:
        return cal.bounds(date.fromisoformat(session)).rth_close
    except ValueError:
        return None


def _fill_time(cal, c: dict) -> datetime | None:
    try:
        b = cal.bounds(date.fromisoformat(c["session"]))
    except ValueError:
        return None
    return b.rth_open if c["at"] == "open" else b.rth_close


def expected_mark(cal, now: datetime) -> str | None:
    """The latest session the nightly settle should have booked by ``now``."""
    d = now.astimezone(ET).date()
    for _ in range(12):
        if cal.is_session(d) and cal.bounds(d).rth_close + SETTLE_LAG <= now:
            return d.isoformat()
        d -= timedelta(days=1)
    return None


PRICE_KIND = {"close": "official close", "open": "opening-auction print (assumed fill)",
              "close:no-open-print": "official close (meant for the open; no opening print)"}


_OLD_LONG_LABEL = "megacap long calls "


def _shown_label(label):
    """The order label as the page shows it. Orders stored before 2026-12-18 carry "megacap long calls MM-DD" (the book
    holds stock, never option contracts; owner brief #68); the stored row is left as written, the page says what it is."""
    if isinstance(label, str) and label.startswith(_OLD_LONG_LABEL):
        return "megacap long stock picks " + label[len(_OLD_LONG_LABEL):]
    return label


def _event(ep: dict, c: dict, cal, n: int, result: float | None = None) -> dict:
    waiting = c["status"] != "filled"
    return {"id": f"{ep['id']}:{n}", "ep": ep["id"], "book": ep["book"], "symbol": ep["symbol"], "side": ep["side"],
            "date": c["session"], "ts": _iso(_fill_time(cal, c)), "kind": c["kind"], "reversal": bool(c.get("reversal")),
            "w_from": c["w_from"], "w_to": c["w_to"], "usd": c["usd"], "price": None if waiting else c["price"],
            "price_kind": "not booked yet" if waiting else PRICE_KIND.get(c["at"], c["at"]),
            "cost": c["cost"], "result": result, "status": "waiting" if waiting else "filled",
            "source": c.get("source"), "label": _shown_label(c.get("label")), "orders": c.get("order_ids") or [],
            "decided": _iso(_dt(c.get("decided_at")))}


_seen: dict[tuple[str, str, str], tuple[dict | None, str | None]] = {}


def _calls(strategy: str, session: str, root: Path) -> tuple[dict | None, str | None]:
    """(the calls of that session's valid live decision, or None; the model month it names, when readable).
    Remembered for one build (``build`` clears it): a book's positions ask about the same sessions."""
    key = (strategy, session, str(root))
    if key not in _seen:
        _seen[key] = _calls_read(strategy, session, root)
    return _seen[key]


def _calls_read(strategy: str, session: str, root: Path) -> tuple[dict | None, str | None]:
    try:
        d = date.fromisoformat(session)
        called = model_books.calls_of(strategy, d, root)
        month = None
        for folder in model_books.BOOKS.get(strategy, ()):
            dec = model_books.read_decision(Path(root) / folder / f"{session}.json")
            if dec and isinstance(dec.get("model_month"), str):
                month = dec["model_month"]
        return called, month
    except Exception:  # noqa: BLE001 - logged; the timeline says the decision could not be read
        log.exception("decision of %s %s unreadable", strategy, session)
        return None, None


def _timeline(e: dict, ep: dict, days: list[str], legs: dict[str, float], root: Path, first_label: str | None,
              db: OpsStore) -> list[dict]:
    """One line per session the position existed: the day's dollars the book booked for it, the decision, and what
    was done (a change, or nothing: renewed / carried / held)."""
    by_day: dict[str, list[dict]] = {}
    for c in e["changes"]:
        by_day.setdefault(c["session"], []).append(c)
    end = e["exit_session"] or (days[-1] if days else e["entry_session"])
    held = [d for d in days if e["entry_session"] <= d <= end][-MAX_TIMELINE:]
    out, w = [], 0.0
    model = e["strategy"] in model_books.BOOKS
    for d in held:
        row = {"date": d, "booked": legs.get(d), "changes": [], "state": None, "decision": None, "rule": None}
        if model and first_label and d >= first_label:
            called, month = _calls(e["strategy"], d, root)
            row["rule"] = f"model month {month}" if month else None
            if called is None:
                row["decision"] = "no valid live decision"
            else:
                c = called.get(e["symbol"], 0)
                row["decision"] = "called " + ("long" if c > 0 else "short" if c < 0 else "flat")
            st = model_books.state(db, e["strategy"], date.fromisoformat(d))
            if st and st.get("state"):
                row["decision"] += f"; book step: {str(st['state']).replace('_', ' ')}"
        elif model:
            row["decision"] = "not classified (before this book's first live 15:50 decision)"
        for c in by_day.get(d, []):
            row["changes"].append({"kind": c["kind"], "reversal": bool(c.get("reversal")), "w_from": c["w_from"],
                                   "w_to": c["w_to"], "price": c["price"], "at": c["at"], "usd": c["usd"],
                                   "cost": c["cost"], "source": c.get("source")})
            w = c["w_to"]
        if not row["changes"] and abs(w) > EPS:
            if model and first_label and d >= first_label:
                called, _ = _calls(e["strategy"], d, root)
                if called is None:
                    row["state"] = "carried: no valid live decision that day (not a model call); no transaction"
                elif called.get(e["symbol"], 0) * w > 0:
                    row["state"] = "renewed: that day's decision still called it; no transaction"
                else:
                    row["state"] = "held against that day's decision; no transaction"
            else:
                row["state"] = "held; no transaction"
        out.append(row)
    return out


def daily(db: OpsStore, now: datetime, root: Path) -> tuple[list[dict], list[dict], list[dict]]:
    """(books, episodes, events) of the daily books."""
    cal = default_calendar()
    expect = expected_mark(cal, now)
    with db.read() as c:
        navs: dict[str, list[dict]] = {}
        for r in c.execute("SELECT strategy, session, nav, ret, holdings FROM book_nav ORDER BY strategy, session"):
            navs.setdefault(r["strategy"], []).append(dict(r))
        legs: dict[tuple[str, str], dict[str, float]] = {}
        for r in c.execute("SELECT strategy, session, symbol, usd FROM book_legs"):
            legs.setdefault((r["strategy"], r["symbol"]), {})[r["session"]] = r["usd"]
        voids = [dict(r) for r in c.execute("SELECT id, strategy, symbol, target, fill_session, fill_at, source, label, "
                                            "created_at FROM book_orders WHERE status='void' ORDER BY id")]
    books, episodes, events = [], [], []
    stale_of: dict[str, str | None] = {}
    for s in sorted(navs, key=lambda x: ([TRADING, EXPERIMENT, YARDSTICK].index(category(x)), x)):
        rows = navs[s]
        last = rows[-1]
        name, instrument, policy, _ = DAILY.get(s, (digest.name(s), "not described", "not described", None))
        holds = {k: v for k, v in json.loads(last["holdings"] or "{}").items() if abs(v) > EPS}
        stale = None
        if holds and expect and last["session"] < expect:
            stale = f"last marked at the {last['session']} close; the {expect} close is not booked yet"
        stale_of[s] = stale
        why = None
        if s in model_books.BOOKS and holds:
            try:
                why = model_books.unbacked(db, s, date.fromisoformat(last["session"]), root)
            except Exception:  # noqa: BLE001 - said on the page; never a silent pass
                log.exception("lifecycle check failed for %s", s)
                why = "the check that the holdings are backed by a decision could not run"
        series = [[r["session"], r["nav"], (r["nav"] - r["nav"] / (1 + r["ret"])) if r["ret"] > -1 else None]
                  for r in rows[-MAX_SERIES:]]
        books.append({"key": s, "name": name, "category": category(s), "kind": "daily", "instrument": instrument,
                      "series": series, "headline": digest.group(s) not in digest.NOT_COUNTED,
                      "policy": policy, "cost": DAILY_COST, "state": "on", "value": last["nav"],
                      "capital": NAV0, "ret": last["nav"] / NAV0 - 1, "use": _use_daily(rows), "pilot": PILOT.get(s),
                      "total": last["nav"] - NAV0, "since": rows[0]["session"], "last_mark": last["session"],
                      "mark_at": _iso(_close(cal, last["session"])),
                      "day": last["nav"] - last["nav"] / (1 + last["ret"]) if last["ret"] > -1 else None,
                      "holdings": holds, "stale": stale, "unbacked": why, "sessions": len(rows)})
    known = set(navs)
    for e in model_trades.episodes(db):
        s = e["strategy"]
        name, instrument, policy, first_label = DAILY.get(s, (digest.name(s), "not described", "not described", None))
        days = [r["session"] for r in navs.get(s, [])]
        ep = {"id": e["key"], "book": s, "symbol": e["symbol"], "side": e["side"], "instrument": instrument,
              "kind_short": _kind(instrument), "policy_short": _short(policy),
              "status": "waiting" if e["status"] == "scheduled" else e["status"],
              "opened": e["entry_session"], "opened_at": _iso(_close(cal, e["entry_session"])),
              "closed": e["exit_session"],
              "closed_at": _iso(_fill_time(cal, e["changes"][-1])) if e["exit_session"] else None,
              "entry_px": e["entry"], "exit_px": e["exit"], "weight_first": e["weight"], "weight": e["last_w"],
              "alloc": abs(e["last_w"]) * e["nav"] if e["status"] == "open" else None,
              "mark_px": e["last_px"] if e["status"] == "open" else None,
              "mark_at": _iso(_close(cal, e["last_at"])) if e["status"] == "open" and e["last_at"] else None,
              "result": e["usd"], "result_kind": {"closed": "realized", "open": "marked to the last booked close"}.get(
                  e["status"], "none yet"),
              "gross": e["gross"] if e["status"] == "closed" else (
                  (1 if e["side"] == "long" else -1) * (e["last_px"] / e["entry"] - 1)
                  if e["status"] == "open" and e["entry"] and e["last_px"] else None),
              "sessions": e["sessions"], "policy": policy, "cost": DAILY_COST, "flags": [], "last_decision": None,
              "waiting_note": (f"fills at the {e['entry_session']} " + ("open" if e["changes"][0]["at"] == "open" else "close")
                               if e["status"] == "scheduled" else None),
              "provenance": [f"order ids {', '.join(str(i) for c in e['changes'] for i in c['order_ids'])}",
                             f"first order written {e['decided_at']}",
                             "prices: the official closes the book booked at (paper; no broker fill)"
                             + ("; an exit at the open used the listing exchange's opening-auction print"
                                if any(c["at"] == "open" for c in e["changes"]) else "")]}
        if e.get("estimated"):
            ep["flags"].append({"k": "missing data", "t": "the book has no per-symbol row for a session of this "
                                "position: that stretch is an estimate (weight x book value x price change)"})
        for p in e.get("pending", []):
            ep["flags"].append({"k": "waiting", "t": f"an order to {p['kind']} it is waiting for the {p['session']} "
                                + ("open" if p["at"] == "open" else "close")})
        if e["status"] == "open":
            if stale_of.get(s):
                ep["flags"].append({"k": "stale", "t": stale_of[s]})
            if s not in known:
                ep["flags"].append({"k": "unresolved", "t": "the book has no mark yet"})
            if s in model_books.BOOKS and days:
                called, month = _calls(s, days[-1], root)
                if first_label and days[-1] >= first_label:
                    if called is None:
                        ep["last_decision"] = f"{days[-1]}: no valid live decision"
                        ep["flags"].append({"k": "carried", "t": f"no valid live decision on {days[-1]} backs it: "
                                            "carried, not a model call"})
                    else:
                        cv = called.get(e["symbol"], 0)
                        ep["last_decision"] = (f"{days[-1]}: called {'long' if cv > 0 else 'short' if cv < 0 else 'flat'}"
                                               + (f" (model month {month})" if month else ""))
                        if cv * e["last_w"] <= 0:
                            ep["flags"].append({"k": "unresolved", "t": f"held against the {days[-1]} decision"})
            else:
                ep["last_decision"] = next((_shown_label(c["label"]) for c in reversed(e["changes"]) if c.get("label")), None)
        ep["timeline"] = _timeline(e, ep, days, legs.get((s, e["symbol"]), {}), root, first_label, db)
        ep["changes"] = len(e["changes"])
        episodes.append(ep)
        for n, c in enumerate(e["changes"]):
            final = c["kind"] == "close" and e["status"] == "closed" and c is e["changes"][-1]
            events.append(_event(ep, c, cal, n, e["usd"] if final else None))
        for n, p in enumerate(e.get("pending", [])):
            events.append(_event(ep, p, cal, len(e["changes"]) + n))
    for o in voids:                                  # an order the book refused: listed, never counted as a change
        events.append({"id": f"void:{o['id']}", "ep": None, "book": o["strategy"], "symbol": o["symbol"],
                       "side": "long" if o["target"] > 0 else "short" if o["target"] < 0 else "flat",
                       "date": o["fill_session"], "ts": None, "kind": "void", "reversal": False, "w_from": None,
                       "w_to": o["target"], "usd": None, "price": None, "price_kind": "not applied", "cost": None,
                       "result": None, "status": "void", "source": o["source"], "label": _shown_label(o["label"]), "orders": [o["id"]],
                       "decided": _iso(_dt(o["created_at"]))})
    return books, episodes, events


ENTERED = ("open", "est_closed", "settled")
# the book's own settlement order, exactly as fade.nav / long_book.nav compound it
BOOK_ORDER = {"fade_trades": ("status='settled'", "settled_at, id"),
              "long_trades": ("status='settled' AND net IS NOT NULL", "id"),
              "scan_trades": ("status='settled'", "settled_at, id")}      # as scanner.nav (review 2026-12-05)


def _money(x: float) -> str:
    return f"{'-' if x < 0 else '+'}${abs(x):,.2f}"


def booked(db: OpsStore, table: str) -> dict[int, dict]:
    """The dollars the book booked for each settled trade of an alert book: {trade id: {usd, base, late, note}}.

    The book compounds its settled trades one after the other in its settlement order (``fade.nav`` /
    ``long_book.nav``); ``base`` is the value it had reached when it booked this one, ``usd`` = base x weight x net.
    These add up to the book's value exactly, and a trade's figure never changes once booked.

    2026-12-05 (owner: "explain the approximately $43 ... using exact source amounts"): the Fade Tape cards used the
    book's value before the trade's DAY instead. For a trade settled the same night the two differ by a few dollars.
    For one settled later (NTCL, a short of 2026-11-05 restated on 11-20: -21.44% at 5%) they differ by the move of
    the book in between: -$1,086.72 on $101,367.70 against the -$1,041.73 the book booked on $97,170.34, $45.00
    apart; and every card of a later day moved when it was restated. Both pages now show the booked figure; a trade
    booked late says so (``late``, ``note``) with both amounts."""
    where, order = BOOK_ORDER[table]
    with db.read() as c:
        rows = [dict(r) for r in c.execute(
            f"SELECT id, session, weight, net, settled_at FROM {table} WHERE {where} ORDER BY {order}")]  # noqa: S608 - fixed names
    out, v, newest = {}, NAV0, ""
    for r in rows:
        w = fade.WEIGHT if r["weight"] is None else r["weight"]      # the book's own factor; never a guess for a zero
        usd = v * w * r["net"]
        late = r["session"] < newest                     # booked after a trade of a later session
        at = _dt(r.get("settled_at"))
        # 2026-12-05 (owner: a late-booked trade's detail must tell apart its trade date, the date it was booked,
        # the booked dollars and any reconstructed comparison): the facts, each on its own, beside the sentence
        out[r["id"]] = {"usd": usd, "base": v, "late": late, "note": None, "session": r["session"],
                        "booked_at": _iso(at), "alt_base": None, "alt_usd": None}
        if late:
            before = NAV0
            for q in rows:                               # the book's value before this trade's own day, as fade.nav(through)
                if q["session"] < r["session"]:
                    before *= 1 + (fade.WEIGHT if q["weight"] is None else q["weight"]) * q["net"]
            day = f"{at.astimezone(ET):%Y-%m-%d %H:%M} ET" if at else ""
            other = before * w * r["net"]
            out[r["id"]].update(alt_base=before, alt_usd=other)
            out[r["id"]]["note"] = (
                f"booked late{f' ({day})' if day else ''}, after trades of later sessions: {_money(usd)} on the "
                f"book's value then (${v:,.2f}). On the book's value before its own day (${before:,.2f}) the same "
                f"result is {_money(other)}, {_money(abs(usd - other))[1:]} apart")
        v += usd
        newest = max(newest, r["session"])
    return out


def _alert_book(db: OpsStore, key: str, table: str, side: str, order_by: str, exit_col: str, now: datetime,
                journal: dict[int, list[dict]], modeled: dict[tuple[str, int], dict] | None = None,
                ) -> tuple[dict, list[dict], list[dict]]:
    name, instrument, cat, policy, cost = ALERT[key]
    with db.read() as c:
        have = {r[1] for r in c.execute(f"PRAGMA table_info({table})")}  # noqa: S608 - fixed names
        rows = [dict(r) for r in c.execute(
            f"SELECT * FROM {table} WHERE status IN ('ask','pending','open','est_closed','settled','void') "  # noqa: S608
            f"ORDER BY {order_by}")]
    walk = booked(db, table)                         # the one place the book's dollars are computed
    v = NAV0 + sum(x["usd"] for x in walk.values())  # the book's value after every settled trade
    eps, evs, day = [], [], {}
    for r in rows:
        w = r["weight"] or fade.WEIGHT
        settled = r["id"] in walk
        est_at = r.get("est_entry_at") or r.get("entry_ts")
        est = None if settled else est_costs.net(side, r["symbol"], est_at, r.get("est_entry"), r.get("est_exit"),
                                                 r.get("cost_rule"))
        usd = walk[r["id"]]["usd"] if settled else (v * w * est if est is not None else None)
        base = walk[r["id"]]["base"] if settled else v
        if settled:
            day[r["session"]] = day.get(r["session"], 0.0) + usd
        # ask / pending: the alert has a row and no entry yet. That is not a position: shown as waiting, no dollars.
        status = {"settled": "closed", "est_closed": "closed", "void": "void", "ask": "waiting",
                  "pending": "waiting"}.get(r["status"], "open")
        if status == "waiting":
            usd = None
        opened = _dt(r.get("entry_ts") if settled else est_at) or _dt(est_at)
        closed = _dt(r.get("exit_ts") or r.get("est_exit_at")) if status == "closed" else None
        entry_px = r.get("entry") if settled else r.get("est_entry")
        exit_px = (r.get(exit_col) if settled else r.get("est_exit")) if status == "closed" else None
        ep = {"id": f"{key}:{r['id']}", "book": key, "symbol": r["symbol"], "side": side, "instrument": instrument,
              "kind_short": _kind(instrument), "policy_short": _short(policy),
              "status": status, "opened": r["session"], "opened_at": _iso(opened), "closed": r["session"] if closed else None,
              "closed_at": _iso(closed), "entry_px": entry_px, "exit_px": exit_px, "weight_first": w, "weight": w,
              "alloc": w * base if status == "open" else None,      # an estimate's base: the value after the settled trades
              "mark_px": r.get("est_last") if status == "open" else None,
              "mark_at": _iso(now) if status == "open" and r.get("est_last") else None,
              "result": usd, "result_kind": "realized (official)" if settled else "live estimate" if usd is not None
              else "none yet", "gross": r.get("gross") if settled else None, "net": r.get("net") if settled else est,
              "sessions": 0, "policy": policy, "cost": cost, "flags": [], "last_decision": None,
              "live": {"entry": r.get("est_entry"), "entry_at": _iso(_dt(est_at)), "exit": r.get("est_exit"),
                       "exit_at": _iso(_dt(r.get("est_exit_at")))},
              "waiting_note": "waiting for its entry (an approval, or a first price)" if status == "waiting" else None,
              # the execution model's line for this trade, beside the settled result (None: not modeled, or not yet)
              "model": (modeled or {}).get((side, r["id"])) if key in ("fade", "long") and settled else None,
              "provenance": [f"{table} row {r['id']}"] + [f"{k}: {r[k]}" for k in (
                  "alert_type", "kind", "rules", "entry_rule", "calc", "via", "exit_reason") if k in have and r.get(k)]}
        if settled:
            bk = walk[r["id"]]
            ep["booking"] = {"session": bk["session"], "booked_at": bk["booked_at"], "usd": bk["usd"], "base": bk["base"],
                             "weight": w, "late": bk["late"], "alt_base": bk["alt_base"], "alt_usd": bk["alt_usd"],
                             "record": str(r.get("reason") or "")[:300] or None}
        if settled and walk[r["id"]]["late"]:
            ep["flags"].append({"k": "booked late", "t": walk[r["id"]]["note"]})
            ep["provenance"].append(walk[r["id"]]["note"])
        if r["status"] == "est_closed":
            ep["flags"].append({"k": "estimate", "t": "closed live; the official replay has not settled it yet"})
        if status == "open":
            ep["flags"].append({"k": "estimate", "t": "open: marked at the last live print the book saw; dollars are "
                                "on the book's value as of its last settled trade"})
        if status == "waiting":
            ep["flags"].append({"k": "waiting", "t": "not entered yet: no price and no dollars"})
        if r["status"] == "void":
            ep["flags"].append({"k": "void", "t": str(r.get("reason") or "no trade was possible on the official bars")})
        why = r.get("exit_reason") or (r.get("reason") if key != "long" else None)
        ep["timeline"] = [{"at": _iso(_dt(j["at"])), "text": f"{j['state_from'] or 'new'} -> {j['state_to'] or ''}"
                           + (f": {j['reason']}" if j.get("reason") else "")} for j in journal.get(r["id"], [])][:60]
        ep["changes"] = 2 if status == "closed" else 1
        eps.append(ep)
        common = {"ep": ep["id"], "book": key, "symbol": r["symbol"], "side": side, "date": r["session"],
                  "reversal": False, "source": r.get("alert_type") or r.get("kind"), "label": None,
                  "orders": [r["id"]], "decided": _iso(_dt(r.get("posted_at") or r.get("created_at")))}
        # Owner 2026-12-07: one vocabulary. A paper trade's entry is a reference price, its live exit an estimate,
        # an exit booked afterwards from the official tape a reconstruction; none is a fill.
        kind = "settled replay (official bars)" if settled else "live estimate"
        ref = kind if settled else ("paper buy reference" if side == "long" else "paper short reference") + " (live estimate)"
        late = str(r.get("reason") or "") == "stop (official tape, seen late)"
        out = kind if settled else ("reconstructed exit by rule, not an observed fill" if late else
                                    ("estimated sale" if side == "long" else "estimated cover") + " (live estimate)")
        if status == "waiting":
            evs.append({**common, "id": f"{ep['id']}:0", "ts": None, "kind": "open", "w_from": 0.0, "w_to":
                        (w if side == "long" else -w), "usd": None, "price": None, "price_kind": "not entered yet",
                        "cost": None, "result": None, "status": "waiting"})
        elif r["status"] != "void":
            evs.append({**common, "id": f"{ep['id']}:0", "ts": ep["opened_at"], "kind": "open", "w_from": 0.0, "w_to":
                        (w if side == "long" else -w), "usd": w * base, "price": entry_px, "price_kind": ref,
                        "cost": None, "result": None, "status": "filled" if settled else "estimate"})
        if status == "closed":
            evs.append({**common, "id": f"{ep['id']}:1", "ts": ep["closed_at"], "kind": "close", "w_from":
                        (w if side == "long" else -w), "w_to": 0.0, "usd": w * base, "price": exit_px,
                        "price_kind": out + (f"; {why}" if why else ""), "cost": None, "result": usd,
                        "status": "filled" if settled else "estimate"})
    off = {"fade": fade.is_off, "long": long_book.is_off}.get(key)
    last = max((r["session"] for r in rows if r["status"] == "settled"), default=None)
    run, series = NAV0, []
    for d in sorted(day):                             # per session: the dollars of that session's settled trades
        run += day[d]
        series.append([d, run, day[d]])
    book = {"key": key, "name": name, "category": cat, "kind": "alert", "instrument": instrument, "policy": policy,
            "series": series[-MAX_SERIES:], "headline": True,     # the nightly headline adds fade, longs and scanner
            "pending": sum(r["status"] in ("open", "est_closed") for r in rows),   # entered, not settled yet
            "cost": cost, "state": "paused" if key == "scan" else ("off" if off and off(db) else "on"), "value": v,
            "capital": NAV0, "ret": v / NAV0 - 1, "use": _use_alert(rows, walk), "pilot": PILOT.get(key),
            "total": v - NAV0, "since": rows[0]["session"] if rows else None, "last_mark": last, "mark_at": None,
            "day": day.get(last) if last else None, "holdings": {}, "stale": None, "unbacked": None,
            "sessions": len(day), "trades": sum(r["status"] == "settled" for r in rows)}
    return book, eps, evs


def alerts(db: OpsStore, now: datetime, root: Path | None = None) -> tuple[list[dict], list[dict], list[dict]]:
    modeled = exec_model(root) if root is not None else {}
    with db.read() as c:
        j: dict[str, dict[int, list[dict]]] = {"short": {}, "long": {}}
        for r in c.execute("SELECT at, book, ref, state_from, state_to, reason FROM decisions WHERE ref IS NOT NULL "
                           "ORDER BY id"):
            if r["book"] in j:
                j[r["book"]].setdefault(r["ref"], []).append(dict(r))
    books, eps, evs = [], [], []
    for key, table, side, order, exit_col, jk in (("fade", "fade_trades", "short", "settled_at IS NULL, settled_at, id",
                                                   "cover", "short"),
                                                  ("long", "long_trades", "long", "id", "exit", "long"),
                                                  ("scan", "scan_trades", "short", "id", "cover", "")):
        try:
            b, e, v = _alert_book(db, key, table, side, order, exit_col, now, j.get(jk, {}), modeled)
        except Exception:  # noqa: BLE001 - one book failing never blanks the page; logged and said on the page
            log.exception("alert book %s failed", key)
            books.append({"key": key, "name": ALERT[key][0], "category": ALERT[key][2], "kind": "alert",
                          "error": "this book's records could not be read"})
            continue
        books.append(b)
        eps += e
        evs += v
    return books, eps, evs


def headline(books: list[dict], n: int = HEADLINE_SESSIONS) -> list[dict]:
    """What each book the nightly report's headline adds made on each of the last ``n`` sessions, from the same
    per-session figures the cards draw (owner 2026-12-05: "show its headline contribution explicitly"). A book with
    no figure on a session is absent from that row (flat, or not marked), never a zero that was not booked. The
    report's own formula adds the books outside "measurement only" and "yardsticks", the two alert books and the
    scanner; nothing else is added here, and no group is ever added to another."""
    mine = [b for b in books if b.get("headline") and b.get("series")]
    days = sorted({s[0] for b in mine for s in b["series"]})[-n:]
    out = []
    for d in days:
        parts = {b["key"]: s[2] for b in mine for s in b["series"] if s[0] == d and s[2] is not None}
        out.append({"session": d, "parts": parts, "total": sum(parts.values())})
    return out


def build(db: OpsStore, now: datetime, root: Path | None = None, setup: list[dict] | None = None) -> dict:
    """The Books page payload. A section that cannot be read is said so on the page; the rest still builds."""
    root = Path(root) if root is not None else Path(db.path).resolve().parent.parent
    _seen.clear()
    out = {"generated": now.astimezone(ET).strftime("%a %b %-d, %-I:%M %p ET"), "asof": _iso(now), "books": [],
           "episodes": [], "events": [], "errors": [], "reliable": RELIABLE, "setup": setup or []}
    for label, fn in (("daily books", lambda: daily(db, now, root)), ("alert books", lambda: alerts(db, now, root))):
        try:
            b, e, v = fn()
        except Exception:  # noqa: BLE001 - logged; the page names the section that is missing
            log.exception("books page: %s failed", label)
            out["errors"].append(f"the {label} could not be read for this build")
            continue
        out["books"] += b
        out["episodes"] += e
        out["events"] += v
    out["headline"] = headline(out["books"])
    out["capital"] = {"each": NAV0, "combined_account": False, "note": COMBINED,
                      "headline_label": "sum of the day results of separate simulated books (not one account)"}
    # 2026-12-18 (owner brief, W2): the page is the overview of the whole system. book_status attaches each book's
    # section group, status registry and realized / unrealized split, and reads the three sections that are not the
    # simulated books themselves (live broker, broker-paper rehearsal, options). Each reader names its own failure.
    from sgt.ops import book_status
    out["groups"] = book_status.GROUPS
    try:
        book_status.annotate(out["books"], out["episodes"])
    except Exception:  # noqa: BLE001 - logged; the page still builds without the registry annotations
        log.exception("books page: book_status annotation failed")
        out["errors"].append("the book status registry could not be applied for this build")
    out["headline_extra"] = book_status.headline_extra(out["books"])
    out["options"] = book_status.options_section(root)
    out["pilot_paper"] = book_status.pilot_paper_section(root)
    out["long_paper"] = book_status.long_paper_section(root)
    out["live_broker"] = book_status.live_broker_section(db)
    order = [TRADING, EXPERIMENT, YARDSTICK]

    def _rank(b: dict) -> int:
        r = (b.get("registry") or {}).get("rank")
        return r if isinstance(r, int) else 999

    out["books"].sort(key=lambda b: (order.index(b["category"]) if b.get("category") in order else 9,
                                     _rank(b), b.get("kind") != "alert", b.get("key") or ""))
    out["events"].sort(key=lambda x: (x["date"] or "", x["ts"] or "", x["id"]), reverse=True)
    return out
