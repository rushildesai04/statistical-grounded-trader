"""The Books page as the overview of the whole trading system (owner brief 2026-12-18, W2).

This module holds the parts of the page that ``sgt.ops.positions`` does not: the per-book status registry
(status, evidence, next decision, material limitations), the six-section grouping and its order, the realized /
unrealized split, the headline's cumulative and not-added blocks, and the readers for the three sections that are
not the simulated books themselves:

- the LIVE BROKER section (real money): the real-money pilot ledger if its tables exist in the ops database
  (``pilot_positions`` / ``pilot_orders``; they do not exist today). It never lists the owner's own holdings,
  account numbers or balances; the pilot ledger holds only what this system itself traded.
- the BROKER PAPER section (execution rehearsal): ``reports/pilot_paper/state.json``, a paper venue's simulated
  fills, written by another workstream.
- the OPTIONS section: ``reports/options_book/book.json``, a simulated option book priced at quotes with no order
  sent, written by another workstream.

The two files are untrusted bytes: bounded (<= 2 MB), strictly typed, lists capped; anything unknown or invalid
makes the section say "could not be read" rather than raising, and nothing is ever rendered as raw HTML (the page
escapes every string through JSON and ``textContent`` as it already does). Pure reads; no network.
"""
from __future__ import annotations

import json
import logging
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from sgt.ops.store import OpsStore

log = logging.getLogger(__name__)

# The six sections, in the fixed order the page shows them. Each book of the simulated / research / yardstick
# groups carries a ``group`` id (``annotate`` sets it); the other three groups are file- or database-backed.
GROUPS: list[dict] = [
    {"id": "live_broker", "title": "Live broker accounts (real money)",
     "desc": "Real orders placed at a connected broker with real money. Capital here is real; it is never summed "
             "with the simulated books below."},
    {"id": "pilot_paper", "title": "Broker paper orders (execution rehearsal)",
     "desc": "Paper venue: the broker's simulated fills; shows order handling, not real fills."},
    {"id": "simulated", "title": "Simulated strategies",
     "desc": "Each is its own simulated $100,000 book. The report's headline adds their daily dollars; it is not "
             "one funded account."},
    {"id": "options", "title": "Options",
     "desc": "Simulated: priced at quotes, no order sent. Genuine option contracts and their records appear here "
             "once an options book is running."},
    {"id": "research", "title": "Research and measurement",
     "desc": "Measured for evidence; never added to the headline."},
    {"id": "yardsticks", "title": "Yardsticks",
     "desc": "Benchmarks for comparison; never added to the headline."},
]
GROUP_IDS = [g["id"] for g in GROUPS]

NO_REAL_POSITION = ("No position has been opened by this system at a broker. Real order submission is switched off.")
OPTIONS_LABEL = "simulated: priced at quotes, no order sent"
OPTIONS_DRILL_LABEL = "machinery drill: synthetic event dates, live quotes; not a strategy event and not performance"
PILOT_PAPER_LABEL = "paper venue: the broker's simulated fills; shows order handling, not real fills"

# Each book's status, evidence, next decision and material unresolved limitations (owner brief 2026-12-18). The
# wording is evidence-sensitive: it carries no running numbers and is not embellished here. ``rank`` orders the
# simulated group (lower first); it is None for research and yardstick books, which are never ranked candidates.
STATUS: dict[str, dict] = {
    "tom": {
        "rank": 1,
        "status": "advance: first candidate for a real-money pilot; activation request in preparation, no real "
                  "order sent",
        "evidence": "registered test passed on 321 windows 2000 to 2026: +0.258% a window after 2 bp, lower bound "
                    "+0.011%, both halves positive (prereg_anomalies_2026-10-31, A3)",
        "next": "the owner's activation decision; forward record read at 24 windows (late 2028)",
        "limits": ["few forward windows: they decide nothing yet",
                   "small: about +3.1% a year on the capital in the test, invested about 19% of sessions",
                   "simulated fills at the official close; a real order would be a limit order in the last 15 minutes",
                   "this card is a simulated $100,000; the pilot design is $2,000"],
    },
    "megacap_long": {
        "rank": 2,
        "status": "continue evaluating",
        "evidence": "registered forward test since 2026-11-13; 2018 to 2026 out of sample its long picks averaged "
                    "+0.23% (motivation only)",
        "next": "registered read 2027-04-30 (stops earlier at -5%)",
        "limits": ["short forward sample",
                   "its registration says: no real money on this test alone",
                   "simulated fills at the close after a 15:50 ET decision",
                   "5 bp per change of weight is an assumed cost"],
    },
    "fade": {
        "rank": 3,
        "status": "under its registered review; no automatic priority",
        "evidence": "the tested rule made +1.12% a trade in its test and reads about zero forward; negative as traded",
        "next": "registered review at 50 short trades (keep needs mean > 0 and lower bound > -2%); forward record "
                "read at 300 alerts",
        "limits": ["a short needs a borrow that was never established (no locate source); both linked Schwab "
                   "accounts are cash accounts",
                   "three records kept apart: live estimate, settled replay, execution model (MODELED is a label, "
                   "not a fill)",
                   "prices from a one-exchange feed during the session"],
    },
    "long": {
        "rank": 4,
        "status": "measurement only since 2026-11-17; ranking of 2026-12-18 recommends retiring it at its "
                  "registered review unless that review says keep",
        "evidence": "negative in every record, tests included",
        "next": "registered review at 30 trades",
        "limits": ["no positive test behind it", "one-exchange feed"],
    },
    "megacap": {
        "rank": None,
        "status": "continue evaluating (research; not in the headline)",
        "evidence": "registered forward test of the daily model on six names; the 2018 to 2026 backtest failed its "
                    "bar (Sharpe 0.81 < 1.0)",
        "next": "registered reads 2027-04-30 and 2027-10-29 (stops earlier at -5%)",
        "limits": ["holds short positions: a real version needs a margin account with short approval",
                   "short forward sample with single-day swings of several percent",
                   "the deciding record is its registered ledger (reports/megacap_forward/marks.csv), not this sized "
                   "paper book"],
    },
    "megacap_ext": {
        "rank": None,
        "status": "continue evaluating (research; not in the headline)",
        "evidence": "registered 300 symbol-day read (reached 2026-12-07): cumulative net +1.14%, above zero, so "
                    "CONTINUE (recorded late, 2026-12-18)",
        "next": "continues as a forward test beside the six-name test",
        "limits": ["holds short positions: a real version needs a margin account with short approval",
                   "the 2018 to 2026 backtest on these names failed (about +3% a year)",
                   "the deciding record is its registered ledger (reports/megacap_ext/marks.csv), not this sized "
                   "paper book"],
    },
    "megacap_overlay": {
        "rank": None,
        "status": "research record; no live plan",
        "evidence": "forward only (prereg_megacap_overlay_2026-11-06)",
        "next": "its registered read at 300 symbol-days",
        "limits": ["holds every name most days: mostly market exposure"],
    },
    "scan": {
        "rank": None,
        "status": "paused by the owner",
        "evidence": "five trades",
        "next": "none while paused",
        "limits": ["too few trades to say anything"],
    },
    "etf:B_6040": {
        "rank": None, "status": "yardstick: a comparison line, not a strategy candidate",
        "evidence": "-", "next": "none", "limits": [],
    },
    "etf:F1_dual_momentum": {
        "rank": None, "status": "yardstick: a comparison line, not a strategy candidate",
        "evidence": "-", "next": "none", "limits": [],
    },
    "etf:F2_6040_trend": {
        "rank": None, "status": "yardstick: a comparison line, not a strategy candidate",
        "evidence": "-", "next": "none", "limits": [],
    },
}

_ET = ZoneInfo("America/New_York")
MAX_BYTES = 2_000_000          # a section file larger than this is treated as unreadable
MAX_LIST = 500                 # most entries read from any one list in a file
MAX_TEXT = 400                 # characters kept from any one string
MAX_SPEC = 40                  # rows in a strategy's rule table, limitation / error lists


# --- small strict coercions for untrusted file bytes ---------------------------------------------------------
def _s(x, limit: int = MAX_TEXT) -> str | None:
    return str(x)[:limit] if isinstance(x, str) and x else None


def _n(x) -> float | None:
    return float(x) if isinstance(x, (int, float)) and not isinstance(x, bool) and x == x and abs(x) != float("inf") \
        else None


def _i(x) -> int | None:
    return int(x) if isinstance(x, int) and not isinstance(x, bool) else None


def _b(x) -> bool:
    return x is True


def _enum(x, allowed: set[str]) -> str | None:
    return x if isinstance(x, str) and x in allowed else None


def _t(x) -> str | None:
    """A time from a section file as the page shows times: an ISO string in New York time. The files stamp UTC and
    the page prints the first sixteen characters beside the letters "ET" (2026-12-18, seen on the deployed page:
    22:59 UTC was shown as "22:59 ET"). A value with no zone, or one that does not parse, is not shown at all:
    a time whose zone is unknown must not be labelled."""
    if not isinstance(x, str) or not x or len(x) > 40:
        return None
    try:
        t = datetime.fromisoformat(x)
    except ValueError:
        return None
    if t.tzinfo is None:
        return None
    return t.astimezone(_ET).isoformat(timespec="seconds")


def _list(x, cap: int = MAX_LIST) -> list:
    return x[:cap] if isinstance(x, list) else []


def _strs(x, cap: int = MAX_SPEC) -> list[str]:
    return [t for t in (_s(v) for v in _list(x, cap)) if t is not None]


def _load(path: Path):
    """Parsed JSON of a bounded section file, or raise. FileNotFoundError means the file is simply not there yet;
    OSError / ValueError means it is present but unreadable."""
    if not path.exists():
        raise FileNotFoundError(path)
    if path.stat().st_size > MAX_BYTES:
        raise ValueError("too large")
    return json.loads(path.read_text(errors="replace"))


# --- grouping, registry, splits ------------------------------------------------------------------------------
def annotate(books: list[dict], episodes: list[dict]) -> None:
    """Attach to each book its section group, its status-registry entry, and its realized / unrealized split.
    Mutates ``books`` in place; never raises (a book kind that cannot be split shows "not split", not a guess)."""
    from sgt.ops import positions as P

    cat_group = {P.TRADING: "simulated", P.EXPERIMENT: "research", P.YARDSTICK: "yardsticks"}
    open_by_book: dict[str, float] = {}
    for e in episodes:
        if e.get("status") == "open" and _n(e.get("result")) is not None:
            open_by_book[e["book"]] = open_by_book.get(e["book"], 0.0) + float(e["result"])
    for b in books:
        reg = STATUS.get(b.get("key"))
        b["registry"] = dict(reg) if reg else None
        b["rank"] = reg["rank"] if reg else None
        b["group"] = cat_group.get(b.get("category"))
        # realized / unrealized in dollars, with the pricing time already on the book (mark_at / last_mark).
        if b.get("error") or _n(b.get("total")) is None:
            b["realized"], b["unrealized"], b["split"] = None, None, False
        else:
            unreal = open_by_book.get(b["key"], 0.0)
            b["unrealized"] = unreal
            b["realized"] = float(b["total"]) - unreal
            b["split"] = True


def group_id(book: dict) -> str | None:
    """The section a simulated / research / yardstick book belongs to (``annotate`` stores it on the book)."""
    return book.get("group")


def headline_extra(books: list[dict]) -> dict:
    """The two blocks that go beside the headline: the cumulative total since each headline book's first session,
    and the books that are NOT added (research and yardsticks) with their own day and cumulative figures. The
    not-added figures are never summed, here or on the page."""
    cumulative = {b["key"]: _n(b.get("total")) for b in books if b.get("headline") and not b.get("error")}
    not_added = [{"key": b["key"], "name": b.get("name"), "group": b.get("group"),
                  "day": _n(b.get("day")), "total": _n(b.get("total"))}
                 for b in books if not b.get("headline") and not b.get("error")]
    return {"cumulative": cumulative, "not_added": not_added}


# --- live broker (real money) --------------------------------------------------------------------------------
def live_broker_section(db: OpsStore) -> dict:
    """The real-money pilot ledger, if its tables exist in the ops database. It lists only what this system itself
    traded: never the owner's own holdings, account numbers or balances. Missing tables (the case today) or an
    empty ledger -> the plain "no position" message. An unreadable ledger is named, never raised."""
    try:
        with db.read() as c:
            have = {r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            if not {"pilot_positions", "pilot_orders"} <= have:
                return {"none": True, "message": NO_REAL_POSITION}
            positions = [{"strategy": _s(r["strategy"], 40), "symbol": _s(r["symbol"], 16), "qty": _i(r["qty"])}
                         for r in c.execute("SELECT strategy, symbol, qty FROM pilot_positions LIMIT 200")]
            orders = c.execute("SELECT count(*) FROM pilot_orders").fetchone()[0]
    except Exception:  # noqa: BLE001 - named on the page; one section never blanks the whole page
        log.exception("books page: real-money pilot ledger unreadable")
        return {"error": "the real-money pilot ledger could not be read"}
    if not positions and not orders:
        return {"none": True, "message": NO_REAL_POSITION}
    return {"none": False, "positions": positions, "orders": int(orders),
            "note": "Real orders placed by this system; its own positions only."}


# --- broker paper orders (execution rehearsal) ---------------------------------------------------------------
def pilot_paper_section(root: Path) -> dict:
    """``<reports>/pilot_paper/state.json`` (a paper venue's simulated fills). Missing -> not running yet; corrupt,
    oversized or wrong-shaped -> could not be read."""
    path = Path(root) / "pilot_paper" / "state.json"      # root = the reports folder, as positions.build derives it
    try:
        data = _load(path)
    except FileNotFoundError:
        return {"present": False, "missing": "not running yet"}
    except (OSError, ValueError):
        log.warning("books page: pilot-paper state %s unreadable", path)
        return {"present": False, "error": "could not be read"}
    try:
        if not isinstance(data, dict):
            raise ValueError("not an object")
        return {"present": True, "label": PILOT_PAPER_LABEL,
                "rule": _s(data.get("rule")), "generated_at": _t(data.get("generated_at")),
                "venue": _s(data.get("venue"), 60), "strategy": _s(data.get("strategy"), 60),
                "account": _s(data.get("account"), 160),
                "cap": _n(data.get("cap")), "kill": _b(data.get("kill")),
                "positions": [{"symbol": _s(p.get("symbol"), 16), "qty": _i(p.get("qty")),
                               "cost": _n(p.get("cost")), "mark": _n(p.get("mark")), "value": _n(p.get("value"))}
                              for p in _list(data.get("positions")) if isinstance(p, dict)],
                "orders": [{"client_order_id": _s(o.get("client_order_id"), 60), "symbol": _s(o.get("symbol"), 16),
                            "side": _s(o.get("side"), 16), "qty": _i(o.get("qty")),
                            "limit_price": _n(o.get("limit_price")), "status": _s(o.get("status"), 24),
                            "filled_qty": _i(o.get("filled_qty")), "avg_price": _n(o.get("avg_price")),
                            "created_at": _t(o.get("created_at")), "updated_at": _t(o.get("updated_at")),
                            "reason": _s(o.get("reason"))}
                           for o in _list(data.get("orders")) if isinstance(o, dict)],
                "reconcile": _reconcile(data.get("reconcile")),
                "check": _check(data.get("check")),
                "limitations": _strs(data.get("limitations")), "errors": _strs(data.get("errors"))}
    except Exception:  # noqa: BLE001 - hostile bytes: the section says so, never raises
        log.warning("books page: pilot-paper state %s had an unexpected shape", path)
        return {"present": False, "error": "could not be read"}


LONG_PAPER_LABEL = ("megacap long stock picks at a paper venue: the simulated book's own orders sent as paper orders; "
                    "order handling and a quote-time price, not real fills")


def long_paper_section(root: Path) -> dict:
    """``<reports>/long_paper/state.json`` (owner brief 2026-12-19 #70). Missing -> not running yet; corrupt,
    oversized or wrong-shaped -> could not be read. Strict and bounded like the section above."""
    path = Path(root) / "long_paper" / "state.json"
    try:
        data = _load(path)
    except FileNotFoundError:
        return {"present": False, "missing": "not running yet"}
    except (OSError, ValueError):
        log.warning("books page: long-paper state %s unreadable", path)
        return {"present": False, "error": "could not be read"}
    try:
        if not isinstance(data, dict):
            raise ValueError("not an object")
        cmp_ = data.get("compare") if isinstance(data.get("compare"), dict) else {}
        rec = data.get("reconcile")
        return {"present": True, "label": LONG_PAPER_LABEL, "rule": _s(data.get("rule")),
                "generated_at": _t(data.get("generated_at")), "mode": _s(data.get("mode"), 40),
                "account": _s(data.get("account"), 160), "equity": _n(data.get("equity")), "cash": _n(data.get("cash")),
                "stopped": _b(data.get("stopped")),
                "positions": [{"symbol": _s(p.get("symbol"), 16), "qty": _i(p.get("qty")), "cost": _n(p.get("cost")),
                               "mark": _n(p.get("mark")), "value": _n(p.get("value"))}
                              for p in _list(data.get("positions")) if isinstance(p, dict)],
                "orders": [{"session": _s(o.get("session"), 12), "slot": _s(o.get("slot"), 8),
                            "symbol": _s(o.get("symbol"), 16), "side": _s(o.get("side"), 8), "qty": _i(o.get("qty")),
                            "mark": _n(o.get("mark")), "limit_price": _n(o.get("limit_price")),
                            "mode": _s(o.get("mode"), 8), "status": _s(o.get("status"), 24),
                            "kind": ("catch-up" if str(o.get("kind") or "").startswith("catch-up") else
                                     "strategy" if str(o.get("kind") or "").startswith("strategy") else None),
                            "ack_status": _s(o.get("ack_status"), 60), "filled_qty": _i(o.get("filled_qty")),
                            "avg_price": _n(o.get("avg_price")), "intended_at": _t(o.get("intended_at")),
                            "ack_at": _t(o.get("ack_at")), "reason": _s(o.get("reason"))}
                           for o in _list(data.get("orders")) if isinstance(o, dict)],
                "passes": [{"session": _s(x.get("session"), 12), "slot": _s(x.get("slot"), 8), "at": _t(x.get("at")),
                            "outcome": _s(x.get("outcome"), 400)}
                           for x in _list(data.get("passes")) if isinstance(x, dict)],
                "reconcile": ({**_reconcile(rec), "others": _i(rec.get("other_symbols_in_account"))}
                              if isinstance(rec, dict) else None),
                "compare": {"compared_orders": _i(cmp_.get("compared_orders")),
                            "awaiting": _i(cmp_.get("awaiting_book_settlement")),
                            "no_book_order": _i(cmp_.get("no_book_order")),
                            "not_filled": _i(cmp_.get("not_filled")),
                            "cost_bp_weighted": _n(cmp_.get("cost_bp_weighted")),
                            "book_assumed_cost_bp": _n(cmp_.get("book_assumed_cost_bp")),
                            "since": _s(cmp_.get("since"), 12), "start": _s(cmp_.get("start"), 80),
                            "sessions_since_start": _i(cmp_.get("sessions_since_start")), "paper_return": _n(cmp_.get("paper_return")),
                            "book_return": _n(cmp_.get("book_return")),
                            "paper_through": _s(cmp_.get("paper_through"), 12),
                            "book_through": _s(cmp_.get("book_through"), 12)},
                "limitations": _strs(data.get("limitations")), "errors": _strs(data.get("errors"))}
    except Exception:  # noqa: BLE001 - hostile bytes: the section says so, never raises
        log.warning("books page: long-paper state %s had an unexpected shape", path)
        return {"present": False, "error": "could not be read"}


def _reconcile(x) -> dict | None:
    if not isinstance(x, dict):
        return None
    return {"at": _t(x.get("at")), "ok": _b(x.get("ok")), "problems": _strs(x.get("problems"))}


def _check(x) -> dict | None:
    if not isinstance(x, dict):
        return None
    return {"at": _t(x.get("at")), "passed": _i(x.get("passed")), "total": _i(x.get("total")),
            "cases": [{"name": _s(ca.get("name"), 80), "ok": _b(ca.get("ok")), "detail": _s(ca.get("detail"))}
                      for ca in _list(x.get("cases"), MAX_SPEC) if isinstance(ca, dict)]}


# --- options book --------------------------------------------------------------------------------------------
def options_section(root: Path) -> dict:
    """The simulated options book (``<reports>/options_book/book.json``) plus, under ``drill``, the machinery drill
    (``drill/book.json``) as a separate clearly-labelled sub-block. Each is read strictly and bounded; a drill row can
    never mix into the real book here because they are two files, parsed apart."""
    reports = Path(root) / "options_book"
    main = _parse_options(reports / "book.json", OPTIONS_LABEL, "no options book file yet")
    main["drill"] = _parse_options(reports / "drill" / "book.json", OPTIONS_DRILL_LABEL, _drill_missing(reports / "drill"))
    return main


def _drill_missing(folder: Path) -> str:
    """What to say while the drill has no report file: a drill that is planned and has not reached its entry session
    is named with its dates (2026-12-19: the page said "no drill has run yet" for two days beside a started plan)."""
    try:
        plan = _load(folder / "plan.json")
        if isinstance(plan, dict) and not (folder / "done").exists():
            entry, exit_ = _s(plan.get("entry"), 12), _s(plan.get("exit"), 12)
            if entry and exit_:
                return (f"drill planned: synthetic entry {entry}, exit {exit_}; its first report is written at the "
                        "entry session (not performance)")
    except (OSError, ValueError):
        pass
    return "no drill has run yet"


def _parse_options(path: Path, label: str, missing_msg: str) -> dict:
    """One options-book report file (the real book or a drill), strict and bounded. Missing -> not present; corrupt,
    oversized or wrong-shaped -> could not be read. Every contract-level record is a plain, bounded, typed value."""
    try:
        data = _load(path)
    except FileNotFoundError:
        return {"present": False, "missing": missing_msg}
    except (OSError, ValueError):
        log.warning("books page: options file %s unreadable", path)
        return {"present": False, "error": "could not be read"}
    try:
        if not isinstance(data, dict):
            raise ValueError("not an object")
        return {"present": True, "label": label, "kind": _enum(data.get("kind"), {"book", "drill"}),
                "kind_note": _s(data.get("kind_note")),
                "rule": _s(data.get("rule")), "generated_at": _t(data.get("generated_at")),
                "strategy": _strategy(data.get("strategy")),
                "capital": _n(data.get("capital")), "cash": _n(data.get("cash")), "value": _n(data.get("value")),
                "state": _enum(data.get("state"), {"flat", "open", "stale"}),
                "next": _opt_next(data.get("next")),
                "positions": [_opt_position(p) for p in _list(data.get("positions")) if isinstance(p, dict)],
                "orders": [_opt_order(o) for o in _list(data.get("orders")) if isinstance(o, dict)],
                "events": [_opt_event(e) for e in _list(data.get("events")) if isinstance(e, dict)],
                "marks": [_opt_mark(m) for m in _list(data.get("marks")) if isinstance(m, dict)],
                "checks": [_opt_check(c) for c in _list(data.get("checks"), MAX_SPEC) if isinstance(c, dict)],
                "realized": _n(data.get("realized")), "unrealized": _n(data.get("unrealized")),
                "fees": _n(data.get("fees")), "comparison": _opt_comparison(data.get("comparison")),
                "limitations": _strs(data.get("limitations")), "errors": _strs(data.get("errors"))}
    except Exception:  # noqa: BLE001 - hostile bytes: the section says so, never raises
        log.warning("books page: options file %s had an unexpected shape", path)
        return {"present": False, "error": "could not be read"}


def _strategy(x) -> dict | None:
    if not isinstance(x, dict):
        return None
    return {"key": _s(x.get("key"), 60), "name": _s(x.get("name"), 120), "underlying": _s(x.get("underlying"), 16),
            "spec": [[_s(row[0], 80) or "", _s(row[1]) or ""]
                     for row in _list(x.get("spec"), MAX_SPEC)
                     if isinstance(row, list) and len(row) == 2]}


def _opt_next(x) -> dict | None:
    if not isinstance(x, dict):
        return None
    return {"entry_session": _s(x.get("entry_session"), 10), "exit_session": _s(x.get("exit_session"), 10),
            "note": _s(x.get("note"))}


def _opt_position(p: dict) -> dict:
    return {"contract": _s(p.get("contract"), 40), "underlying": _s(p.get("underlying"), 16),
            "type": _enum(p.get("type"), {"CALL", "PUT"}), "strike": _n(p.get("strike")),
            "expiration": _s(p.get("expiration"), 10), "multiplier": _n(p.get("multiplier")),
            "qty": _i(p.get("qty")), "entry_price": _n(p.get("entry_price")), "entry_at": _t(p.get("entry_at")),
            "mark_bid": _n(p.get("mark_bid")), "mark_mid": _n(p.get("mark_mid")), "mark_at": _t(p.get("mark_at")),
            "feed": _s(p.get("feed"), 40), "stale": _b(p.get("stale")), "unrealized": _n(p.get("unrealized")),
            "days_to_expiration": _i(p.get("days_to_expiration")), "broker_delta": _n(p.get("broker_delta")),
            "underlying_exposure": _n(p.get("underlying_exposure")),
            "underlying_entry_ask": _n(p.get("underlying_entry_ask"))}


def _opt_order(o: dict) -> dict:
    return {"id": _s(o.get("id"), 60), "event": _s(o.get("event"), 60), "contract": _s(o.get("contract"), 40),
            "side": _enum(o.get("side"), {"BUY", "SELL"}), "qty": _i(o.get("qty")),
            "status": _enum(o.get("status"), {"priced", "not_opened", "not_closed"}), "reason": _s(o.get("reason")),
            "decided_at": _t(o.get("decided_at")), "quote_at": _t(o.get("quote_at")),
            "price": _n(o.get("price")), "fee": _n(o.get("fee")),
            "underlying_bid": _n(o.get("underlying_bid")), "underlying_ask": _n(o.get("underlying_ask"))}


def _opt_event(e: dict) -> dict:
    return {"event": _s(e.get("event"), 60), "entry_session": _s(e.get("entry_session"), 10),
            "exit_session": _s(e.get("exit_session"), 10), "contract": _s(e.get("contract"), 40),
            "qty": _i(e.get("qty")), "status": _enum(e.get("status"), {"open", "closed", "not_opened"}),
            "premium_paid": _n(e.get("premium_paid")), "entry_fee": _n(e.get("entry_fee")), "fees": _n(e.get("fees")),
            "option_pnl": _n(e.get("option_pnl")), "stock_pnl": _n(e.get("stock_pnl")),
            "return_on_premium": _n(e.get("return_on_premium")), "return_on_exposure": _n(e.get("return_on_exposure")),
            "option_capital": _n(e.get("option_capital")), "option_max_loss": _n(e.get("option_max_loss")),
            "stock_capital": _n(e.get("stock_capital")), "underlying_exposure": _n(e.get("underlying_exposure")),
            "broker_delta": _n(e.get("broker_delta")), "entry_spread": _n(e.get("entry_spread")),
            "exit_spread": _n(e.get("exit_spread"))}


def _opt_mark(m: dict) -> dict:
    return {"session": _s(m.get("session"), 10), "value": _n(m.get("value")), "day": _s(m.get("day"), 20),
            "quote_at": _t(m.get("quote_at")), "stale": _b(m.get("stale"))}


def _opt_check(c: dict) -> dict:
    return {"session": _s(c.get("session"), 10), "role": _enum(c.get("role"), {"entry", "exit"}),
            "state": _enum(c.get("state"), {"verified", "problem", "incomplete"}), "detail": _s(c.get("detail"))}


def _opt_comparison(x) -> dict | None:
    if not isinstance(x, dict):
        return None
    return {"events_closed": _i(x.get("events_closed")), "option_net": _n(x.get("option_net")),
            "stock_net": _n(x.get("stock_net")), "premium_capital": _n(x.get("premium_capital")),
            "underlying_exposure": _n(x.get("underlying_exposure")),
            "return_on_premium": _n(x.get("return_on_premium")), "return_on_exposure": _n(x.get("return_on_exposure")),
            "option_max_loss": _n(x.get("option_max_loss")), "stock_capital": _n(x.get("stock_capital")),
            "note": _s(x.get("note"))}
