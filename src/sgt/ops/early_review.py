"""The registered early look of the alert short book, read by the runner and texted to the owner once.

Owner 2026-12-15: "Text me the first-25 result automatically when ready. After the ledger reaches at least 25
qualifying members: 1. Evaluate the first 25 using the registered definition. 2. Save the result and recommended next
action. 3. Send one concise, readable text through the existing sender, with a link to the full report." "Do not read
extra outcomes to generate the recommendation." "If evaluation fails, record the failure and send one actionable
notice rather than a guessed result."

What is read: ``exec_book.early`` only, i.e. the plain mean of the first 25 trades of the registered sample
(docs/findings/exec_baseline_2026-11-21.md, section 6: "pause if under -5%. A pause is a question to the owner. The
early look can never keep a book, and no other number is acted on before the review point"). The recommendation is a
function of that one number and the registered line. Nothing here pauses, sizes or changes a book: a pause is the
owner's answer. No other outcome is opened: no later trade, no sealed study, no diagnostic sample.

``run`` is idempotent and runs after the nightly ledger job and before the nightly report: not due -> the count is
kept; due and never read -> the result is saved (``OUT``, the report page) and its text queued (``tracked_text``:
once, receipt followed, bounded retries); read before -> nothing is sent again, unless a trade priced (or priced again) later has
changed the first 25 and moved the average across the line (a correction, at most CORRECTIONS_MAX). A check that cannot be completed gives
no number: the fault is kept and one notice is queued.
"""
from __future__ import annotations

import json
import logging
import math
import os
import tempfile
from datetime import datetime
from pathlib import Path

from sgt.fast import exec_book
from sgt.fast.fade_rule import ET
from sgt.ops import approvals, tracked_text
from sgt.ops.store import OpsStore, iso, utcnow

log = logging.getLogger(__name__)

RULE = "early-review-v1 2026-12-15"
BOOK = "short"
KEY, FAIL_KEY, CHANGE_KEY = "first25_short", "first25_short_failed", "first25_short_changed"
FLAG = "early_review:short"              # JSON: the count seen, what was read and texted, a fault
OUT = Path("reports/followups/first25_short.json")
PAGE_KIND = "review"
CORRECTIONS_MAX = 3                      # correction texts at most (a conclusion that keeps changing is then only reported)
NET_ABS_MAX = 3.0                        # a modeled result is a fraction; a larger one means a damaged or re-scaled row
POPULATION = ("the first {en} trades of the alert short book from sessions {since} on that the nightly ledger "
              "labelled MODELED (no exclusion flag), in the order they were made")
# Owner 2026-12-16: "The first-25 text should give the exact scoped command when recommending a pause. Do not pause
# automatically." Until then no command paused this book alone and the text said "Tell Claude".
SCOPED_PAUSE = (f"To pause only NEW alert shorts, text {approvals.SHORTS_PAUSE}: open shorts keep their stops and "
                f"timers, every other book keeps trading, and {approvals.SHORTS_RESUME} (it sends a code) allows them "
                "again. PAUSE alone stops every book. The runner never pauses anything by itself.")


class NotReadable(RuntimeError):
    """The early look is due and cannot be given as a number (the reason is the message)."""


def evaluate(path: Path = exec_book.LEDGER, today: str | None = None) -> dict:
    """``exec_book.early`` of the short book, checked against the review's own reading of the same ledger. Raises
    NotReadable when the two disagree or a result of the first trades is not a plausible fraction."""
    e = exec_book.early(BOOK, path)
    if not e["due"]:
        return e
    v = exec_book.review(BOOK, path, today)
    if v["n"] != e["n"]:
        raise NotReadable(f"the review counts {v['n']} trades and the early look {e['n']}")
    if v["state"].startswith(("collecting", "EARLY LOOK")) and v["state"].startswith("EARLY LOOK") != e["crossed"]:
        raise NotReadable("the review's state and the first-trades average disagree")
    nets = [t[2] for t in e["trades"]]
    if len(nets) != e["need"] or not all(isinstance(x, float) and math.isfinite(x) and abs(x) <= NET_ABS_MAX for x in nets):
        raise NotReadable("a result among the first trades is not a plausible fraction")
    return e


def pct(x: float, line: float) -> str:
    """``x`` as a percentage with one decimal, or more when one decimal would print the line itself for another
    number ("-5.0%" for -4.96% beside "not under -5%" would read as a contradiction)."""
    out = f"{x:+.1%}"
    for d in (1, 2, 3):
        out = f"{x:+.{d}%}"
        if x == line or out != f"{line:+.{d}%}":
            break
    return out


def words(e: dict) -> dict:
    """The threshold conclusion, the recommended next step and what is asked of the owner: from the mean and the
    registered line alone."""
    of, line = e["of"], f"{e['under']:.0%}"
    if e["n"] >= of:
        action = f"read the {of}-trade review in the nightly report: it is due and it decides"
        need = "No decision needed on this early look."
    elif e["crossed"]:
        action = "pause new alert shorts (paper) while you decide"
        need = (f"Decision needed: pause them, or keep collecting to the {of}-trade review? To pause only new "
                f"alert shorts, text {approvals.SHORTS_PAUSE} (open shorts keep their exits; nothing pauses by itself).")
    else:
        action = f"keep collecting on paper to the {of}-trade review ({e['n']} of {of} so far)"
        need = "No decision needed from you."
    k = len(e.get("awaiting") or ())
    return {"conclusion": f"That is {'' if e['crossed'] else 'not '}under the registered {line} pause line.",
            "action": action, "need": need,
            "wait": f" {k} earlier trade{'' if k == 1 else 's'} still await{'s' if k == 1 else ''} pricing and could "
                    "change this." if k else ""}


def text(e: dict, corrected: bool = False) -> str:
    """The one text (owner's format, 2026-12-15). The site's link is a mark here; it is put in at the send."""
    w = words(e)
    head = ("SGT short review, corrected (an earlier trade was priced later)" if corrected else "SGT short review")
    return (f"{head}: the first {e['need']} qualifying trades averaged {pct(e['mean'], e['under'])} after the model's "
            f"costs. {w['conclusion']}{w['wait']} Recommended next step: {w['action']}. {w['need']} "
            f"Details: {tracked_text.LINK_MARK}")


def failure_text(why: str) -> str:
    return ("SGT short review: the first-25 check could not be completed, so no result is given. Cause: "
            f"{why[:140]}. It runs again after the next nightly ledger run. Needs you: ask Claude to look at the fault "
            f"(log reports/followups/run.log). Details: {tracked_text.LINK_MARK}")


def _when(at: str | None) -> str:
    try:
        return f"{datetime.fromisoformat(str(at)).astimezone(ET):%a %m-%d %H:%M} ET"
    except ValueError:
        return "time not on record"


def page(e: dict, at: str, corrected: bool = False) -> str:
    """The full account for the site's report page (plain text; the page escapes it)."""
    w, t = words(e), e["trades"]
    out = [f"Registered early look of the alert short book, read by the runner {_when(at)}"
           + (" (corrected: a trade priced later entered the first trades)" if corrected else ""),
           "",
           "Population: " + POPULATION.format(en=e["need"], since=exec_book.REVIEW_FROM)
           + f": #{t[0][1]} ({t[0][0]}) to #{t[-1][1]} ({t[-1][0]}). {e['n']} such trades are counted so far.",
           f"Result: average {pct(e['mean'], e['under'])} a trade (the plain mean of the {e['need']} modeled results).",
           f"What the figure is: {exec_book.COSTS}; {exec_book.FEASIBILITY}.",
           f"Registered pause line: an average under {e['under']:.0%}. This average is "
           f"{'' if e['crossed'] else 'not '}under it.",
           f"Recommended next step: {w['action']}.",
           w["need"],
           f"What this look is not: the early look can never keep a book, and no other number is acted on before the "
           f"review point ({e['of']} trades). A recommendation here follows from the one average above and the "
           "registered line; no later trade and no other study was read for it. Nothing was paused or changed by the "
           "runner: a pause is your decision.",
           SCOPED_PAUSE]
    if e.get("awaiting"):
        out.append("Still to be priced: #" + ", #".join(str(i) for i in e["awaiting"]) + " were made before the last "
                   "of these trades and are in the ledger without market data. If the ledger prices one of them it "
                   "enters the first trades; the runner then reads the look again and texts once if the conclusion "
                   "changes.")
    out += ["", f"The {e['need']} trades (session, trade, modeled result):"]
    out += [f"  {d}  #{i}  {x:+.2%}" for d, i, x in t]
    return "\n".join(out)


def _load(db: OpsStore) -> dict:
    try:
        st = json.loads(db.flag(FLAG) or "{}")
    except ValueError:
        log.error("early review state unreadable: started again (a text already queued stays queued once)")
        st = {}
    return st if isinstance(st, dict) else {}


def _write(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(dir=path.parent, prefix=path.stem + ".", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=1)
        os.replace(name, path)
    except BaseException:
        Path(name).unlink(missing_ok=True)
        raise


def _keep(db: OpsStore, e: dict, now: datetime, out: Path, corrected: bool) -> dict:
    """Save the result (file, report page) and return what the state keeps of it."""
    from sgt.ops import report_page

    body, w = text(e, corrected), words(e)
    _write(out, {"rule": RULE, "book": BOOK, "evaluated_at": iso(now), "corrected": corrected,
                 "population": POPULATION.format(en=e["need"], since=exec_book.REVIEW_FROM),
                 "trades": e["trades"], "mean": e["mean"], "threshold": e["under"], "crossed": e["crossed"],
                 "counted_now": e["n"], "review_at": e["of"], "awaiting_pricing": e["awaiting"],
                 "costs": exec_book.COSTS, "threshold_conclusion": w["conclusion"], "recommended_next_step": w["action"],
                 "decision_needed": w["need"], "text": body})
    if not report_page.update(db, PAGE_KIND, page(e, iso(now), corrected), now):
        log.error("early review: the report page was not rebuilt (the result is saved and texted)")
    return {"at": iso(now), "ids": [t[1] for t in e["trades"]], "mean": e["mean"], "crossed": e["crossed"],
            "n": e["n"], "text": body}


def _fail(db: OpsStore, st: dict, now: datetime, why: str) -> str:
    log.error("early review not readable: %s", why)
    st["failure"] = {"at": iso(now), "why": why[:200], "first_at": (st.get("failure") or {}).get("first_at") or iso(now)}
    db.set_flag(FLAG, json.dumps(st))
    db.audit("early_review_failed", book=BOOK, why=why[:200])
    tracked_text.queue(db, FAIL_KEY, failure_text(why), now)       # once, whatever the number of failing nights
    return f"FAILED: {why} (no result given; notice {tracked_text.said(tracked_text.load(db, FAIL_KEY))})"


def run(db: OpsStore, now: datetime | None = None, path: Path = exec_book.LEDGER, out: Path = OUT) -> str:
    """One pass (see the module text). Returns one line for the job's log; never a result that was not saved. A
    fault anywhere in the pass is kept and said once: it never ends the job that runs this, and never gives a number."""
    now = now or utcnow()
    st = _load(db)
    try:
        return _run(db, st, now, path, out)
    except NotReadable as exc:
        return _fail(db, st, now, str(exc))
    except Exception as exc:  # noqa: BLE001 - recorded and said once; never a guessed result
        log.exception("early review failed")
        return _fail(db, st, now, f"the check raised {type(exc).__name__}")


def _run(db: OpsStore, st: dict, now: datetime, path: Path, out: Path) -> str:
    e = evaluate(path, now.astimezone(ET).date().isoformat())
    if e["n"] == 0 and int(st.get("seen_n") or 0) > 0:
        raise NotReadable(f"the ledger holds no qualifying trade now, {st['seen_n']} on an earlier night")
    st.update(rule=RULE, n=e["n"], need=e["need"], checked_at=iso(now), seen_n=max(e["n"], int(st.get("seen_n") or 0)))
    st.pop("failure", None)
    if not e["due"]:
        db.set_flag(FLAG, json.dumps(st))
        return f"not due: {e['n']} of {e['need']} qualifying trades"
    read = st.get("read") if isinstance(st.get("read"), dict) else None
    if read is None:
        st["read"] = _keep(db, e, now, out, corrected=False)
        st["told"] = e["crossed"]
        db.set_flag(FLAG, json.dumps(st))
        db.audit("early_review_read", book=BOOK, mean=e["mean"], crossed=e["crossed"], n=e["n"])
        tracked_text.queue(db, KEY, st["read"]["text"], now)
        return f"READ: first {e['need']} average {pct(e['mean'], e['under'])}, crossed={e['crossed']}; text queued"
    tracked_text.queue(db, KEY, read["text"], now)                 # a stop between the save and the queue: queued now
    ids = [t[1] for t in e["trades"]]
    last = st["change"] if isinstance(st.get("change"), dict) else read      # what was read last: trades and average
    if ids != last.get("ids") or not math.isclose(e["mean"], float(last.get("mean")), abs_tol=1e-9):
        k = int(st.get("corrections") or 0)
        told = st.get("told", read.get("crossed"))
        flipped = bool(told) != e["crossed"] and k < CORRECTIONS_MAX
        st["change"] = {**_keep(db, e, now, out, corrected=True), "flipped": flipped}
        if flipped:                                                 # the conclusion the owner was given no longer holds
            st.update(told=e["crossed"], corrections=k + 1)
        db.set_flag(FLAG, json.dumps(st))
        db.audit("early_review_changed", book=BOOK, mean=e["mean"], crossed=e["crossed"], flipped=flipped)
        if flipped:
            tracked_text.queue(db, f"{CHANGE_KEY}_{k + 1}", st["change"]["text"], now)
        return f"CHANGED: the first {e['need']} trades or their results are not the ones read before; conclusion changed={flipped}"
    if isinstance(st.get("change"), dict) and st["change"].get("flipped"):   # as above: a stop before the queue
        tracked_text.queue(db, f"{CHANGE_KEY}_{int(st.get('corrections') or 1)}", st["change"]["text"], now)
    db.set_flag(FLAG, json.dumps(st))
    return f"already read {str(read.get('at'))[:16]}: {e['n']} of {e['of']} counted"


def line(db: OpsStore) -> tuple[str, bool]:
    """(one line for the nightly report, whether this item is finished: read and its text DELIVERED). A text closed
    without a receipt, or not delivered, never finishes it: the line stays in the report with what the carrier said."""
    st = _load(db)
    read, fault = st.get("read"), st.get("failure")
    en, under = exec_book.EARLY[BOOK]
    name = f"first-{en} short review"
    if isinstance(fault, dict):
        return (f"⚠️ {name}: the check could not be completed {_when(fault.get('at'))} ({fault.get('why')}); no result "
                f"is given; it runs again after the next ledger run; notice "
                f"{tracked_text.said(tracked_text.load(db, FAIL_KEY))}"), False
    if not isinstance(read, dict):
        n = st.get("n")
        return (f"{name}: waiting, " + (f"{n} of {en} qualifying trades" if isinstance(n, int) else "not counted yet")
                + " (read by the runner after the nightly ledger run that counts the "
                f"{en}th; the result is texted once)"), False
    sent = tracked_text.load(db, KEY)
    out = (f"{name}: read {_when(read.get('at'))}, average {pct(float(read['mean']), under)}, "
           f"{'under' if read.get('crossed') else 'not under'} the registered {under:.0%} pause line (detail on the "
           f"report page); text {tracked_text.said(sent)}")
    ch = st.get("change")
    if isinstance(ch, dict):
        out += (f"; ⚠️ read again {_when(ch.get('at'))} after an earlier trade was priced: average "
                f"{pct(float(ch['mean']), under)}, {'under' if ch.get('crossed') else 'not under'} the line"
                + ("; correction text "
                   + tracked_text.said(tracked_text.load(db, f"{CHANGE_KEY}_{int(st.get('corrections') or 1)}"))
                   if ch.get("flipped") else
                   " (same conclusion, no second text)"))
    return out, bool(sent and sent.get("phase") == tracked_text.DELIVERED)
