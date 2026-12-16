"""Checks that were waiting on a person, run by the runner until each has happened once (owner 2026-12-15).

"Automate the remaining checks on the runner so they complete without an open chat or another monitor." "Persist
progress across restarts, run checks when their prerequisites exist, and mark each complete once verified. Do not
induce a trade or require a human to retrieve outputs." "For the other checks, consolidate successful completion into
the normal report; text separately only for a material failure or required action."

Four items, each with its trigger and its evidence:

- ``evidence``: the evidence record captured a regular-hours alert and a TRADED alert to the end of their watch, the
  record matches the database and holds no outcome (``sgt.evidence.verify``), with the collector's cost since its
  start. Read each night by the nightly report (20:50 ET).
- ``entry_look``: the first real entry whose record carries the newest entry-check version (``fade.ENTRY_LOOK_RULE``),
  with its timing. Read each night by the nightly report.
- ``ai_window``: the first night the analysis-off watch reports a VERIFIED window (``sgt.ai.switch.off_check``; a
  started watch or an incomplete one is not that). Taken from the report's own AI line.
- the first-25 short review (``sgt.ops.early_review``): read after the nightly ledger run; its line is shown here.

Owner 2026-12-16: "Complete the scheduled self-test automatically and verify the actual send and carrier receipt.
Report its outcome through the existing workflow." and "report unresolved delivery without blindly resending":

- ``selftest``: the newest test text queued through ``tracked_text`` (key ``selftest_<date>``): done when the carrier's
  receipt says delivered; a fault when it could not be delivered or its delivery is not known. Shown only when a
  test text was ever queued.
- ``texts``: every other tracked text whose delivery is not confirmed (unknown, unresolved, failed, no receipt),
  named once per state, and every night for as long as it is unknown. No text is sent about a text.

Nothing here waits for, asks for or causes a trade: every check reads records that the books and the collector write
anyway. ``lines`` only READS (the report may fail to send); ``commit`` stores what the report said, after it was
sent, so a completion is reported exactly once and a report that never went out reports it again. A material fault
is texted once per item through ``tracked_text``; a check that has simply not happened yet is one "waiting" line.
"""
from __future__ import annotations

import json
import logging
from datetime import datetime
from pathlib import Path

from sgt.fast.fade_rule import ET
from sgt.ops import early_review, tracked_text
from sgt.ops.store import OpsStore, iso

log = logging.getLogger(__name__)

FLAG = "followups"                       # JSON: item -> {"state", "at", "said", "reported"}
MARK = "followups"                       # key in the report's ``marks`` (stored by ``commit`` after the send)
COMPLETE, WAITING, FAULT, UPDATE = "complete", "waiting", "fault", "update"
ENTRY_SINCE = "2026-12-16"               # the first session whose entries are all made under entry-look-v2
#                                          (it went live 2026-12-15 16:18 ET, after that day's last entry)
NAMES = {"evidence": "evidence capture in regular hours", "entry_look": "first entry under the newest entry check",
         "ai_window": "first verified analysis-off window"}
REVIEW = "review"
SELFTEST, TEXTS = "selftest", "texts"
SELFTEST_PREFIX = "selftest_"            # tracked-text keys of the send-path test texts
SELFTEST_TITLE = "send-path self-test (one test text)"
BRIEF = {**NAMES, SELFTEST: "send-path self-test", REVIEW: "first-25 short review", TEXTS: "a text's delivery"}
SEEN_MAX = 100                           # text keys remembered as already named
SAID_MAX = 900
MARKS = {COMPLETE: "✅ done", FAULT: "⚠️ FAULT", WAITING: "waiting"}


def _load(db: OpsStore) -> dict:
    try:
        st = json.loads(db.flag(FLAG) or "{}")
    except ValueError:
        log.error("followups state unreadable: every check is read again")
        st = {}
    return st if isinstance(st, dict) else {}


def _et(at: object) -> str:
    try:
        return f"{datetime.fromisoformat(str(at)).astimezone(ET):%a %m-%d %H:%M} ET"
    except ValueError:
        return "time not on record"


def evidence(db: OpsStore, now: datetime) -> tuple[str, str]:
    """(state, words) of the evidence capture check."""
    from sgt.evidence import collector as ec
    from sgt.evidence import verify

    root = Path(db.path).resolve().parent.parent / "evidence"
    if not root.is_dir():
        return WAITING, "no evidence record here"
    try:
        status = json.loads((root / ec.STATUS_NAME).read_text())
    except (OSError, ValueError):
        status = None
    with db.read() as c:
        v = verify.check(ec.lines(root), status, c, now)
    col = v["collector"]
    cost = ""
    if col.get("polls") is not None:
        cost = (f" Collector since its last start ({(col.get('up_s') or 0) / 3600:.1f} h): {col['polls']:,} reads, "
                f"{col.get('poll_errors') or 0} failed"
                + (f", median {col['poll_ms_median']:.1f} ms (longest {col['poll_ms_max']:.0f} ms)"
                   if col.get("poll_ms_median") is not None and col.get("poll_ms_max") is not None else "")
                + (f", CPU {col['cpu_s']:.0f} s = {col['cpu_share']:.2%} of one core" if col.get("cpu_share") is not None else "")
                + (f", memory about {col['rss_mb']:.0f} MB" if col.get("rss_mb") is not None else "")
                + "; it makes no vendor request.")
    if v["faults"]:
        return FAULT, "; ".join(v["faults"]) + "." + cost
    if col["off"]:
        return WAITING, "the collector is switched OFF (file reports/evidence/OFF): nothing is captured"
    if not v["complete"]:
        return WAITING, (f"so far {v['regular']} regular-hours and {len(v['traded'])} traded alert(s) watched to the end "
                         f"of their watch, of {v['watched']} watched in all (one of each is needed)")
    t = v["traded"][0]
    notes = ([f"{v['times_out_of_order']} time(s) out of order"] if v["times_out_of_order"] else []) + \
            ([f"{v['watches_with_a_gap_in_looking']} watch(es) with a gap in looking"] if v["watches_with_a_gap_in_looking"] else []) + \
            ([f"{v['watches_cut_short']} watch(es) cut short by a restart"] if v["watches_cut_short"] else [])
    return COMPLETE, (
        f"{v['regular']} regular-hours alert{'' if v['regular'] == 1 else 's'} watched to the end, {len(v['traded'])} "
        f"traded. First traded: {t['symbol']} (book row {t['row']}, received {_et(t['received_at'])}), watched "
        f"{t['watched_s']:.0f} s, seen: {', '.join(t['sources_seen']) or 'nothing'}; never seen: "
        f"{', '.join(t['never_seen']) or 'nothing'}. All {v['watched']} watched alerts are the database's alerts "
        "(stock, kind, posted, received, book row); the record holds no column outside its allowlist and no outcome "
        "state." + (" Noted: " + "; ".join(notes) + "." if notes else "") + cost
        + " A complete capture says the collector worked, not that what it collects predicts anything.")


def entry_look(db: OpsStore, now: datetime) -> tuple[str, str]:
    """(state, words): the first entered short whose record carries the newest entry-check version."""
    from sgt.fast.fade import ENTRY_LOOK_RULE

    with db.read() as c:
        rows = c.execute("SELECT id, symbol, session, entry_look FROM fade_trades WHERE session>=? AND est_entry_at IS "
                         "NOT NULL AND est_entry>0 AND status IN ('open','est_closed','settled') ORDER BY id LIMIT 200",
                         (ENTRY_SINCE,)).fetchall()
    old = []
    for r in rows:
        try:
            rec = json.loads(r["entry_look"]) if r["entry_look"] else None
        except ValueError:
            rec = None
        if not isinstance(rec, dict) or rec.get("rule") != ENTRY_LOOK_RULE:
            old.append(f"#{r['id']} {r['symbol']} {r['session']}")
            continue
        num = lambda k: rec[k] if isinstance(rec.get(k), (int, float)) and not isinstance(rec.get(k), bool) else None  # noqa: E731
        first, gap, lag, looks = num("first_look_after_start_s"), num("longest_gap_s"), num("decided_after_print_s"), num("looks")
        said = (f"#{r['id']} {r['symbol']} ({r['session']}) entered under {ENTRY_LOOK_RULE}: "
                + (f"first check {first:.1f} s into its minute" if first is not None else "first check time not on record")
                + (f", {looks:.0f} check{'' if looks == 1 else 's'}" if looks is not None else "")
                + (f", longest gap between two {gap:.1f} s" if gap is not None else "")
                + (f", decided {lag:.1f} s after the print used" if lag is not None else "")
                + f" ({str(rec.get('waited') or 'wait not on record')[:60]}). The 2 s between checks is a target, not a "
                  "guaranteed maximum; one entry shows the record is written, not how the book performs.")
        if old:
            said += f" ⚠️ Earlier entries without that record: {', '.join(old[:5])}."
        return COMPLETE, said
    if old:
        return FAULT, (f"{len(old)} real entr{'y' if len(old) == 1 else 'ies'} since {ENTRY_SINCE} carr"
                       f"{'ies' if len(old) == 1 else 'y'} no {ENTRY_LOOK_RULE} record ({', '.join(old[:5])}): the "
                       "new entry check did not write its timing for them")
    return WAITING, f"no real entry since {ENTRY_SINCE[5:]} yet"


def ai_window(kind: str | None, said: str) -> tuple[str, str]:
    from sgt.ai import switch

    if kind == switch.SAID_VERIFIED:
        return COMPLETE, said
    if kind == switch.SAID_DETECTED:
        return FAULT, said
    return WAITING, ("the watch has no complete window yet" if kind in (switch.SAID_STARTED, switch.SAID_INCOMPLETE)
                     else "analysis is ON or the watch could not be read: no off-window to verify")


def selftest(db: OpsStore) -> tuple[str, str, bool, str] | None:
    """(state, words, whether the text is closed, its key) of the newest send-path test text; None when none was
    ever queued."""
    sts = tracked_text.states(db, SELFTEST_PREFIX)
    if not sts:
        return None
    st = max(sts, key=lambda s: str(s.get("queued_at") or ""))
    said = f"test text {st['key'][len(SELFTEST_PREFIX):]}: {tracked_text.said(st)}"
    if st["phase"] == tracked_text.DELIVERED:
        return COMPLETE, (said + f"; sent {_et(st.get('sent_at') or st.get('sending_at'))}, receipt read "
                          f"{_et(st.get('closed_at'))}. The real send and the carrier's receipt both worked on the "
                          "path the first-25 result will use."), True, st["key"]
    if st["phase"] in tracked_text.NOT_CONFIRMED:
        return FAULT, said, st["phase"] in tracked_text.CLOSED, st["key"]
    return WAITING, said, False, st["key"]


def texts(db: OpsStore, seen: dict) -> tuple[str, dict] | None:
    """(words, the keys named so far) for tracked texts whose delivery is not confirmed and that no other line
    names; None when there is nothing new to say. An unknown one is said every night for as long as it is unknown."""
    own = (SELFTEST_PREFIX, early_review.KEY)        # the self-test and the review's texts have their own lines
    bad = [s for s in tracked_text.states(db)
           if s["phase"] in tracked_text.NOT_CONFIRMED and not str(s["key"]).startswith(own)]
    say = [s for s in bad if s["phase"] == tracked_text.UNKNOWN or seen.get(s["key"]) != s["phase"]]
    if not say:
        return None
    said = "; ".join(f"{s['key']}: {tracked_text.said(s)}" for s in say[:5])
    said += f"; and {len(say) - 5} more" if len(say) > 5 else ""
    kept = {**seen, **{s["key"]: s["phase"] for s in say}}
    return said, dict(list(kept.items())[-SEEN_MAX:])


def lines(db: OpsStore, now: datetime, marks: dict | None, ai: tuple[str | None, str] = (None, "")) -> list[str]:
    """The block for the nightly report: every item not yet reported as complete. A READ: what it found goes into
    ``marks[MARK]`` and is stored by ``commit`` once the report has been sent. Nothing when every item is done."""
    st, new, out = _load(db), {}, []
    for name, title in NAMES.items():
        cur = st.get(name) if isinstance(st.get(name), dict) else {}
        if cur.get("state") == COMPLETE and cur.get("reported"):
            continue
        try:
            state, said = (ai_window(*ai) if name == "ai_window" else
                           evidence(db, now) if name == "evidence" else entry_look(db, now))
        except Exception:  # noqa: BLE001 - said, never dropped: a check that cannot be read is not "waiting"
            log.exception("followup %s could not be read", name)
            state, said = WAITING, "⚠️ the check could not be read tonight (fault logged)"
        at = iso(now)
        new[name] = {"state": state, "said": said[:SAID_MAX], "at": at}
        out.append(f"• {title}: {MARKS[state]}: {said}")
    cur = st.get(SELFTEST) if isinstance(st.get(SELFTEST), dict) else {}
    try:
        got = selftest(db)
    except Exception:  # noqa: BLE001 - as above
        log.exception("self-test state could not be read")
        got = (WAITING, "⚠️ its state could not be read tonight (fault logged)", False, "")
    # said until its outcome was in a report that was sent; a LATER test text (another key) is a new item
    told = cur.get("reported") and (cur.get("state") == COMPLETE or cur.get("final")) and \
        (got is None or cur.get("key") == got[3])
    if got is not None and not told:
        new[SELFTEST] = {"state": got[0], "said": got[1][:SAID_MAX], "at": iso(now), "final": got[2], "key": got[3]}
        out.append(f"• {SELFTEST_TITLE}: {MARKS[got[0]]}: {got[1]}")
    cur = st.get(TEXTS) if isinstance(st.get(TEXTS), dict) else {}
    try:
        got = texts(db, cur.get("seen") if isinstance(cur.get("seen"), dict) else {})
    except Exception:  # noqa: BLE001 - as above
        log.exception("tracked texts could not be read")
        got = ("their states could not be read tonight (fault logged)", {})
    if got is not None:
        new[TEXTS] = {"state": FAULT, "said": got[0][:SAID_MAX], "at": iso(now), "seen": got[1]}
        out.append(f"• ⚠️ text delivery not confirmed (nothing is sent again without evidence): {got[0]}")
    was = st.get(REVIEW) if isinstance(st.get(REVIEW), dict) else {}
    try:
        said, done = early_review.line(db)
    except Exception:  # noqa: BLE001 - as above
        log.exception("early review line could not be read")
        said, done = "⚠️ first-25 short review: its state could not be read tonight (fault logged)", False
    if not was.get("reported"):
        # a result whose text the carrier did not deliver (or never confirmed) is a warning, not a completion
        lost = not done and any(w in said for w in ("NOT delivered", "no delivery receipt", "could not be completed",
                                                    "UNRESOLVED", "NOT KNOWN"))
        new[REVIEW] = {"state": COMPLETE if done else FAULT if lost else WAITING, "said": said[:SAID_MAX], "at": iso(now)}
        out.append(f"• {said}")
    elif was.get("said") != said[:SAID_MAX]:             # reported as done, and its words changed since (a correction)
        new[REVIEW] = {"state": UPDATE, "said": said[:SAID_MAX], "at": iso(now)}
        out.append(f"• {said}")
    if marks is not None:
        marks[MARK] = new
    return ["automatic checks (run by the runner; each is reported once when it has happened):"] + out if out else []


def brief(new: dict | None) -> str | None:
    """One sentence for the short nightly text: what completed or faulted tonight. None when nothing did."""
    new = new or {}
    done = [BRIEF.get(k, k) for k, v in new.items() if v.get("state") == COMPLETE]
    bad = [BRIEF.get(k, k) + (" (its text or its check)" if k == REVIEW else "") for k, v in new.items()
           if v.get("state") == FAULT]
    said = ([f"⚠️ automatic check fault: {'; '.join(bad)}"] if bad else []) + \
           ([f"✅ automatic check{'s' if len(done) > 1 else ''} done: {'; '.join(done)}"] if done else [])
    return ". ".join(said) + " (report page)." if said else None


def commit(db: OpsStore, new: dict | None, now: datetime) -> None:
    """Store what tonight's SENT report said: a completion is marked reported, a fault is texted once per item."""
    if not isinstance(new, dict) or not new:
        return
    st = _load(db)
    for name, v in new.items():
        cur = st.get(name) if isinstance(st.get(name), dict) else {}
        keep = {**v, "reported": v["state"] in (COMPLETE, UPDATE) or bool(v.get("final"))}
        if v["state"] != COMPLETE and cur.get("first_at"):
            keep["first_at"] = cur["first_at"]
        keep.setdefault("first_at", v["at"])
        st[name] = keep
        if v["state"] == COMPLETE:
            db.audit("followup_complete", item=name, said=v["said"][:600])
        elif v["state"] == FAULT and name in NAMES:
            try:
                tracked_text.queue(db, f"followup_fault:{name}", (
                    f"SGT automatic check: {NAMES[name]} found a fault. {v['said'][:260]} Needs you: ask Claude to look "
                    f"at it. Details: {tracked_text.LINK_MARK}"), now)
            except Exception:  # noqa: BLE001 - the fault is in the report that was just sent; the text is the extra
                log.exception("followup fault text for %s not queued", name)
    db.set_flag(FLAG, json.dumps(st))
