"""Lifecycle check of the daily model books (2026-12-02, after the missed close of 2026-12-01).

A daily-model call is held close(t) -> close(t+1) and is not a position unless today's live 15:50 decision renews it
(owner review 2026-11-16). ``flat_without_decision`` enforces that inside the last ten minutes of the session; nothing
checked it afterwards, so a path that skipped the step (11-13: a crashed decision; 12-01: a guard on the month's model
file) left the book holding expired calls and the next session's return read like a model result.

This module writes no order and decides no liquidation. It answers, for a book and a session, "is what the book holds
after that close backed by a valid live decision of that session, and was that decision applied to the book?", so the
reports can name a book that carries expired calls and label the return made on them.

2026-12-02 (owner): a valid decision does not count as applied until its book orders are written. The book steps
(scripts/sms_control.py) record what they did per book and session (``record``): applied, closed, or failed. A live
decision with no "done" mark is reported as not applied, with the dollars held.

2026-12-02 (owner, the same evening): next-open recovery is adopted for these three paper books (proposal B in
docs/findings/model_book_recovery_proposal_2026-12-02.md). ``recovery_plan`` says, before a session's open, what a
book holds that no applied live decision of the session before backs and which of it the rule closes at that open;
it still writes no order (scripts/sms_control.py ``cmd_model_recover`` does, through ``book.schedule_open_exits``).
What was done, the dollars carried overnight and the assumption behind the fill are kept in their own record
(``record_recovery``), apart from the decision record and from the book's marks.
"""
from __future__ import annotations

import json
from datetime import date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from sgt.intraday.calendar import default_calendar
from sgt.ops.store import OpsStore, utcnow

ET = ZoneInfo("America/New_York")
VOID_AFTER = (15, 55)       # = sgt.megacap.live.VOID_AFTER (a test pins the two together)
EPS = 1e-9
# book -> the decision folders (under the reports root) that must ALL hold a live decision for the book to trade
BOOKS: dict[str, tuple[str, ...]] = {
    "megacap": ("megacap_forward/decisions",),
    "megacap_ext": ("megacap_ext/decisions",),
    "megacap_long": ("megacap_forward/decisions", "megacap_ext/decisions"),
}


APPLIED = "applied"              # a valid live decision and its book orders are written
CLOSED = "closed"                # no valid live decision: what the book held is closed at that session's close
FAILED = "book_step_failed"      # the book step raised on every try inside the live slot; the detail says what was done

RECOVERY_OFF = "model_recovery_off"      # flag: any value switches next-open recovery off (report only, as before)
ORDERED = "ordered"                      # exits are scheduled at the session's official open
NOTHING = "nothing_to_close"             # everything the book holds is renewed by the valid decision: kept
BLOCKED = "blocked"                      # the rule applied and nothing was written; the detail says why
# What the paper fill at the open assumes. Kept with every recovery record: it is not an observed execution.
ASSUMPTION = ("paper fill at the listing exchange's opening-auction print: assumes a market-on-open order entered "
              "before the exchange cutoff received that print; auction imbalance and size are not modelled; 5 bp cost "
              "as at any fill; not a broker fill")


def record(db: OpsStore, strategy: str, session: date, state: str, detail: str = "") -> None:
    """What the live-slot book step did for ``strategy`` on ``session`` (one flag per book and session, last word
    wins: a later successful try replaces an earlier failure)."""
    db.set_flag(f"lifecycle:{strategy}:{session}",
                json.dumps({"state": state, "detail": detail[:400], "at": utcnow().isoformat()}))


def state(db: OpsStore, strategy: str, session: date) -> dict | None:
    raw = db.flag(f"lifecycle:{strategy}:{session}")
    try:
        return json.loads(raw) if raw else None
    except ValueError:
        return None


def read_decision(path: Path) -> dict | None:
    """The decision in ``path``, or None when the file is missing, cut short, not JSON, or not shaped like a decision
    (a date and a position per name). An unreadable file is NO decision: callers fail closed on it."""
    try:
        dec = json.loads(Path(path).read_text())
        date.fromisoformat(dec["date"])
        pos = dec["positions"]
        if not isinstance(pos, dict) or not pos:
            return None
        for v in pos.values():
            int(v["position"])
    except (OSError, ValueError, KeyError, TypeError):
        return None
    return dec


def was_live(dec: dict) -> bool:
    """True when ``dec`` is a valid live decision of its own date: realtime, stamped that day before the close and not
    after 15:55 ET (the pre-registered void rule). The same test ``sms_control.model_fill`` applies at 15:50, without
    its "is it still today" part, so it can be asked about a past session."""
    try:
        d = date.fromisoformat(dec["date"])
        written = datetime.fromisoformat(str(dec["written_at"]).replace("Z", "+00:00")).astimezone(ET)
    except (KeyError, TypeError, ValueError):
        return False
    cal = default_calendar()
    if dec.get("mode") != "realtime" or not cal.is_session(d):
        return False
    close = cal.bounds(d).rth_close
    return written.date() == d and written < close and (written.hour, written.minute) <= VOID_AFTER


def previous_session(d: date) -> date | None:
    cal, x = default_calendar(), d - timedelta(days=1)
    for _ in range(10):
        if cal.is_session(x):
            return x
        x -= timedelta(days=1)
    return None


def held_after(db: OpsStore, strategy: str, session: date) -> dict[str, float]:
    """What the book holds after ``session``'s close: its latest mark on or before that session, then every order
    still scheduled to fill by that close (so a closing order written at 15:50 counts before the evening mark)."""
    with db.tx() as c:
        r = c.execute("SELECT holdings FROM book_nav WHERE strategy=? AND session<=? ORDER BY session DESC LIMIT 1",
                      (strategy, session.isoformat())).fetchone()
        h = json.loads(r["holdings"] or "{}") if r else {}
        for o in c.execute("SELECT symbol, target FROM book_orders WHERE strategy=? AND status='scheduled' "
                           "AND fill_session<=? ORDER BY fill_session, id", (strategy, session.isoformat())):
            h[o["symbol"]] = o["target"]
    return {s: float(w) for s, w in h.items() if abs(float(w)) > EPS}


def calls_of(strategy: str, session: date, root: Path = Path("reports")) -> dict[str, int] | None:
    """The calls of ``session``'s valid live decision(s) for ``strategy`` (every folder the book needs), or None when
    any of them is missing, unreadable or was not live."""
    called: dict[str, int] = {}
    if strategy not in BOOKS:
        return None
    for folder in BOOKS[strategy]:
        dec = read_decision(Path(root) / folder / f"{session}.json")
        if dec is None or not was_live(dec):
            return None
        called.update({s: int(v["position"]) for s, v in dec["positions"].items()})
    return called


def unbacked(db: OpsStore, strategy: str, session: date, root: Path = Path("reports")) -> str | None:
    """Why what ``strategy`` held after ``session``'s close is NOT backed by a live decision of that session, or None
    when it is (or the book held nothing, or the book is not a daily model book). Three cases are named:
    no valid live decision for the session in a folder the book needs; a valid decision whose book orders were never
    written (no "done" mark: the decision is a valid signal that was not applied, which is a different failure from
    having no decision); and a held name the decision called flat or the other way. A name the decision called and
    the book does not hold is not flagged: sizing may reject it."""
    folders = BOOKS.get(strategy)
    if not folders:
        return None
    held = held_after(db, strategy, session)
    if not held:
        return None
    called = calls_of(strategy, session, root)
    if called is None:
        return f"no live decision {session:%m-%d}"
    if db.flag(f"done:{strategy}:{session}") is None:
        st = state(db, strategy, session) or {}
        return (f"the {session:%m-%d} decision was valid but was not applied to the book"
                + (" (book step failed)" if st.get("state") == FAILED else " (book step did not run)"))
    against = sorted(s for s, w in held.items() if called.get(s, 0) * w <= 0)
    if against:
        return f"{', '.join(against)} held against the {session:%m-%d} decision"
    return None


def carried(db: OpsStore, strategy: str, session: date, root: Path = Path("reports")) -> str | None:
    """Label for the book's return ON ``session``: the reason when it was made on calls no live decision of the
    session before backed (so it is not a model result), else None."""
    prev = previous_session(session)
    why = unbacked(db, strategy, prev, root) if prev else None
    rec = recovery(db, strategy, session) if why else None
    if rec and rec.get("state") == ORDERED:       # carried overnight only: closed at this session's open
        why += f"; {', '.join(sorted(rec['drop']))} closed at the {session:%m-%d} open"
    return why


def exposure(db: OpsStore, strategy: str, session: date) -> tuple[dict[str, float], float]:
    """(what the book holds after ``session``'s close, the book's value at its latest mark on or before it)."""
    with db.tx() as c:
        r = c.execute("SELECT nav FROM book_nav WHERE strategy=? AND session<=? ORDER BY session DESC LIMIT 1",
                      (strategy, session.isoformat())).fetchone()
    return held_after(db, strategy, session), float(r["nav"]) if r else 0.0


def open_problems(db: OpsStore, session: date, root: Path = Path("reports")) -> list[str]:
    """One line per model book that, after ``session``'s close, holds calls no applied live decision of that session
    backs. The line states the dollars held and what happens to them: with next-open recovery on (owner 2026-12-02)
    the 09:20 ET job of the next session closes what is not renewed at that session's official open, and the
    overnight move is carried in full; with it switched off nothing closes them before the next closing run. Either
    way this is unintended exposure, and its return is not a model call."""
    from sgt.ops.book import fmt_targets

    nxt = ("nothing closes it before the book's next closing run (next-open recovery is switched off)"
           if db.flag(RECOVERY_OFF) is not None else
           "the 09:20 ET recovery job closes what is not renewed at the next session's official open (paper "
           "assumption); the overnight move is carried in full")
    out = []
    for strategy in BOOKS:
        why = unbacked(db, strategy, session, root)
        if why:
            held, nav = exposure(db, strategy, session)
            long_usd = sum(w for w in held.values() if w > 0) * nav
            short_usd = -sum(w for w in held.values() if w < 0) * nav
            out.append(f"{strategy} holds {fmt_targets(held)} after the {session:%m-%d} close: {why}. Unintended "
                       f"exposure ${long_usd:,.0f} long, ${short_usd:,.0f} short (paper); {nxt}; its return is not "
                       f"a model call")
    return out


# --- next-open recovery (owner 2026-12-02) ---------------------------------------------------------------------------

def recovery_plan(db: OpsStore, strategy: str, today: date, root: Path = Path("reports")) -> dict | None:
    """What next-open recovery would do for ``strategy`` at ``today``'s open, or None when the book needs none (what
    it holds is backed by the applied live decision of the session before, or it holds nothing).

    The plan is built from the book's CURRENT state, not from last night's report: the latest mark plus every order
    still scheduled (``book.projected``), so an exit already written (by the live slot's last resort, or by an
    earlier run of this job) is not written again and a holding the valid decision renews is never closed.
    ``drop``: holdings with no valid decision behind them, or that the valid decision called flat or the other way.
    ``kept``: holdings the valid decision renews; they stay at the size held. ``ordered``: names whose exit at
    today's open is already in the book. ``not_opened``: calls of the valid
    decision the book does not hold; they are NOT opened (entering at the next open is a different trade from the
    registered close-to-close call). ``blocked``: why nothing may be written although the rule applies."""
    from sgt.ops import book

    prev = previous_session(today)
    if prev is None or strategy not in BOOKS:
        return None
    why = unbacked(db, strategy, prev, root)
    if not why:
        return None
    _marked, nav, last = book.holdings(db, strategy)
    # Exits at today's open that are already in the book (a run that wrote them and died before its record, review
    # 2026-12-02): they are part of THIS recovery and are never written again. The plan is then rebuilt from what
    # the book held after the previous close, which is what that run saw: the current state no longer shows the
    # names it closed, and after tonight's mark it shows today's own orders too.
    with db.read() as c:
        ordered = sorted(r["symbol"] for r in c.execute(
            "SELECT symbol FROM book_orders WHERE strategy=? AND fill_session=? AND fill_at IN ('open', ?) "
            "AND source='recovery' AND status!='void'", (strategy, today.isoformat(), book.NO_PRINT)))
        base = c.execute("SELECT nav FROM book_nav WHERE strategy=? AND session=?",
                         (strategy, prev.isoformat())).fetchone()
    held = held_after(db, strategy, prev) if ordered else book.projected(db, strategy)
    if ordered and base is not None:
        nav = base["nav"]                    # the dollars carried are the previous close's, also after tonight's mark
    calls = calls_of(strategy, prev, root)
    drop = {s: w for s, w in held.items() if calls is None or calls.get(s, 0) * w <= 0}
    kept = {s: w for s, w in held.items() if s not in drop}
    blocked = None
    if last != prev.isoformat() and not ordered:
        blocked = (f"the book is marked through {last or 'no session'}, not through {prev}: its holdings cannot be "
                   f"reconciled before the open")
    return {"strategy": strategy, "session": today.isoformat(), "prev": prev.isoformat(), "why": why,
            "held": held, "drop": drop, "kept": kept, "nav": float(nav), "ordered": ordered,
            # the long-call book only ever opens long calls; the other two open either side
            "not_opened": sorted(s for s, p in (calls or {}).items()
                                 if (p > 0 if strategy == "megacap_long" else p != 0) and s not in held),
            "carried_long_usd": sum(w for w in drop.values() if w > 0) * nav,
            "carried_short_usd": -sum(w for w in drop.values() if w < 0) * nav, "blocked": blocked}


def record_recovery(db: OpsStore, plan: dict, state: str, detail: str = "") -> None:
    """The recovery record of one book and session: what was held, closed, kept and not opened, the dollars carried
    overnight on what is closed, and the assumption behind the fill. Its own flag (``recovery:<book>:<session>``) and
    an audit line; the decision record and the book's marks are not touched. Written once per outcome: a later run
    never replaces an ``ordered`` record."""
    key = f"recovery:{plan['strategy']}:{plan['session']}"
    old = recovery(db, plan["strategy"], date.fromisoformat(plan["session"]))
    if old and old.get("state") == ORDERED:
        return
    rec = {**{k: plan[k] for k in ("prev", "why", "held", "drop", "kept", "not_opened", "nav", "carried_long_usd",
                                   "carried_short_usd")},
           "state": state, "detail": detail[:400], "assumption": ASSUMPTION, "at": utcnow().isoformat()}
    db.set_flag(key, json.dumps(rec))
    db.audit("model_book_recovery", strategy=plan["strategy"], session=plan["session"], state=state,
             closed=sorted(plan["drop"]), kept=sorted(plan["kept"]), detail=detail[:200])


def recovery(db: OpsStore, strategy: str, session: date) -> dict | None:
    raw = db.flag(f"recovery:{strategy}:{session}")
    try:
        return json.loads(raw) if raw else None
    except ValueError:
        return None


def recovery_lines(db: OpsStore, session: date) -> list[str]:
    """One line per book with a recovery record for ``session``, for the nightly report: what was closed at the open,
    at which prints once the book is marked, the dollars carried overnight and what they made (previous close to
    open, from the book's own rows), what was kept, and the assumption. The overnight result is exposure nobody
    chose: it is stated on its own and never as a model result."""
    out = []
    for strategy in BOOKS:
        rec = recovery(db, strategy, session)
        if not rec:
            continue
        if rec["state"] != ORDERED:
            out.append(f"{strategy} recovery at the {session:%m-%d} open: {rec['state'].replace('_', ' ')}"
                       + (f" ({rec['detail']})" if rec.get("detail") else ""))
            continue
        names = sorted(rec["drop"])
        with db.read() as c:
            fills = {r["symbol"]: r for r in c.execute(
                "SELECT symbol, status, fill_price, fill_at FROM book_orders WHERE strategy=? AND fill_session=? "
                "AND source='recovery'", (strategy, session.isoformat()))}
            usd = {r["symbol"]: r["usd"] for r in c.execute(
                "SELECT symbol, usd FROM book_legs WHERE strategy=? AND session=?", (strategy, session.isoformat()))}
        filled = [s for s in names if fills.get(s) and fills[s]["status"] == "filled"]
        void = [s for s in names if fills.get(s) and fills[s]["status"] == "void"]
        late = [s for s in filled if fills[s]["fill_at"] != "open"]      # no opening print: closed at the close
        line = (f"{strategy} recovery: {', '.join(names)} (held after the {date.fromisoformat(rec['prev']):%m-%d} "
                f"close with {rec['why']}) ")
        if len(filled) == len(names):
            made = sum(usd.get(s, 0.0) for s in names)
            at_open = [s for s in names if s not in late]
            line += ((f"closed at the {session:%m-%d} open at "
                      + ", ".join(f"{s} {fills[s]['fill_price']:.2f}" for s in at_open) if at_open else "")
                     + ("; " if at_open and late else "")
                     + (f"NO opening print for {', '.join(late)}: carried through the session and closed at its "
                        f"close at " + ", ".join(f"{s} {fills[s]['fill_price']:.2f}" for s in late) if late else "")
                     + f"; carried ${rec['carried_long_usd']:,.0f} long, ${rec['carried_short_usd']:,.0f} "
                       f"short, which made ${made:+,.2f} before cost (not a model call)")
        elif void:
            line += f"NOT closed: the exit of {', '.join(void)} was voided (see problems)"
        else:
            line += f"ordered at the {session:%m-%d} open; not marked yet"
        if rec["kept"]:
            line += f"; kept (renewed by the decision): {', '.join(sorted(rec['kept']))}"
        if rec["not_opened"]:
            line += f"; called and not opened: {', '.join(rec['not_opened'])}"
        out.append(line + f". Assumption: {ASSUMPTION}")
    return out
