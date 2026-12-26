"""Variant short-ssr-limit-v1 (H1): the MECHANICS-ONLY validation of its fill model.

    python scripts/ssr_limit.py validate RAW.json            # prints one JSON document; reads nothing else
    python scripts/ssr_limit.py nightly                      # on the runner, after the ledger's append: sealed

Registration: docs/findings/prereg_short_price_test_limit_2026-11-22.md, Amendment 1, "Validation of the fill model,
before any return is looked at". ``RAW.json`` holds, per event, the official standing quote at the decision + 1 s and
+ 5 s and the official prints of the order's life, as fetched once and stored. This command:
1. builds every order and asserts its tick check;
2. runs a second pass over the same stored quotes and prints and requires identical fills;
3. prints, for the first five events by date, the raw quotes and prints a person needs to check the fills by hand;
4. reports the share of events with no usable quote and of prints dropped as ineligible, by reason.
It computes NO entry-to-exit result and NO total of fills across events (Amendment 3, section 7), and opens no file
but the one named. Each event is shown under both order sizes of Amendment 3; an event the book never sized says so.
The variant's forward figures stay sealed.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))

from sgt.fast import ssr_limit as sl  # noqa: E402
from sgt.fast import ssr_limit_walk as walk  # noqa: E402

MAX_BYTES = 200_000_000                      # the raw file, bounded
FIXED_USD = 5_000.0                          # Amendment 3: the fixed research size, dollars per event
FIXED, OPERATIONAL = "fixed research size", "operational size"
NOT_ASSESSABLE = "not assessable (operational size)"    # a missing RECORD: never a failed fill, never a result of 0
NOT_MEASURED = "not measured (data)"
NOT_IN_SAMPLE = "not in the sample"
LATE = "arrived late (not in the sample)"    # appeared among the candidates after the walk had passed its place
DIAGNOSTIC = "DIAGNOSTIC ONLY: the size rests on a reconstruction; it never counts toward the threshold"
HAND = 5                                     # the first five events by date are checked by hand


def operational(weight, weight_at, decided: pd.Timestamp, value, value_note: str) -> dict:
    """Amendment 3, section 2: the operational size's two inputs, each with whether it was RECORDED AT THE TIME.
    ``weight_at``: when the decision record wrote the weight (None: only the row holds it, or nothing does).
    ``value``: the short book's value at the decision as computed NOW from stored rows: a reconstruction, labelled.
    Assessable only when both inputs were recorded before the order; today the book's value never is."""
    num = lambda x: isinstance(x, (int, float)) and not isinstance(x, bool) and x == x and x > 0  # noqa: E731
    w = float(weight) if num(weight) else None
    at = pd.to_datetime(weight_at, utc=True, errors="coerce") if weight_at is not None else pd.NaT
    in_time = w is not None and not pd.isna(at) and at <= decided
    v = float(value) if num(value) else None
    why = ("no weight was recorded for this alert (the book never sized it)" if w is None else
           "the weight is stored on the row but no record written before the order confirms it" if not in_time else
           "the book's value at the decision was not recorded at the time; only a present-day reconstruction exists")
    return {"status": NOT_ASSESSABLE, "assessable": False, "why": why,
            "weight": w, "weight_recorded_at": None if pd.isna(at) else at,
            "weight_is": "recorded at the time (decision record)" if in_time else "not confirmed as recorded before the order",
            "book_value": v, "book_value_is": f"RECONSTRUCTION, {value_note}",
            "diagnostic_usd": w * v if w is not None and v is not None else None}


def _plain(o):
    return o.isoformat() if isinstance(o, pd.Timestamp) else str(o)


def _quote(v) -> dict | None:
    """A stored vendor quote row -> the model's quote; None when there was none or the request failed."""
    if not isinstance(v, dict) or "error" in v:
        return None
    num = lambda k: float(v[k]) if isinstance(v.get(k), (int, float)) and not isinstance(v.get(k), bool) else 0.0  # noqa: E731
    return {"bid": num("bp"), "ask": num("ap"), "bid_size": num("bs"), "ask_size": num("as"), "t": v.get("t")}


def event(e: dict) -> dict:
    """One event's mechanics: baseline latency and the labelled stress latency, under each candidate size."""
    decided = pd.Timestamp(e["decided_at"])
    out = {"symbol": e["symbol"], "session": e["session"], "decided_at": decided, "flags": e.get("flags"),
           "data_errors": [x for x in (e.get("trades_error"),) if x]
           + [f"quote {k}: {v['error']}" for k, v in (e.get("quotes") or {}).items() if isinstance(v, dict) and "error" in v]}
    quotes = e.get("quotes") if isinstance(e.get("quotes"), dict) else {}
    for lat in (sl.LATENCY, sl.STRESS_LATENCY):
        if str(lat.total_seconds()) not in quotes:
            out["data_errors"].append(f"quote {lat.total_seconds()}: not fetched")
    if not isinstance(e.get("trades"), list):
        out["data_errors"].append("prints: not fetched")
    prints_bad = sl.parse_prints(e["trades"])[1] if isinstance(e.get("trades"), list) else 0
    if prints_bad:
        out["data_errors"].append(f"prints: {prints_bad} unreadable rows")
    out["measured"] = not out["data_errors"]        # a failed request is never read as "no quote" or "no print"
    if not out["measured"]:
        return {**out, "status": NOT_MEASURED}
    raw = e.get("operational") if isinstance(e.get("operational"), dict) else {}
    op = operational(raw.get("weight"), raw.get("weight_recorded_at"), decided, raw.get("book_value"),
                     "computed when the raw file was fetched, from short trades settled before the decision as stored then")
    out["operational"] = op
    for name, lat in (("baseline 1 s", sl.LATENCY), ("stress 5 s", sl.STRESS_LATENCY)):
        q = _quote(quotes[str(lat.total_seconds())])
        usd = op["diagnostic_usd"]
        out[name] = {FIXED: sl.mechanics(q, e["trades"], decided, latency=lat, usd=FIXED_USD),
                     OPERATIONAL: {"status": NOT_ASSESSABLE, "why": op["why"],
                                   **({"diagnostic": DIAGNOSTIC, "mechanics": sl.mechanics(q, e["trades"], decided, latency=lat, usd=usd)}
                                      if usd else {})}}
    return out


def hand(e: dict, m: dict) -> dict:
    """What a person needs to check one event's baseline fills against the raw tape: the quotes around the submission
    and every print of the order's life that is at or above the limit, each with why it does or does not count."""
    base = m["baseline 1 s"][FIXED]
    out = {"symbol": e["symbol"], "session": e["session"], "submitted_at": base["submitted_at"],
           "quotes_around": [{k: r.get(k) for k in ("t", "bp", "bs", "ap", "as")} for r in (e.get("quote_series") or [])
                             if isinstance(r, dict)][-12:], "order": base["order"], "why": base.get("why")}
    if base["order"]:
        prints, _ = sl.parse_prints(e.get("trades"))
        t0, lim = base["submitted_at"].value, sl.units(base["limit"])
        end = t0 + (sl.GOOD_FOR + sl.CANCEL_LAG).value
        out["limit"], out["prints_at_or_above_the_limit"] = base["limit"], [
            {"after_s": round((p.ns - t0) / 1e9, 3), "px": p.px, "size": p.size, "tape": p.tape, "conds": "".join(p.conds),
             "vs_limit": "above" if sl.units(p.px) > lim else "at", "official": sl.official(p), "ineligible": sl.ineligible(p)}
            for p in prints if t0 < p.ns <= end and sl.units(p.px) >= lim][:60]
    return out


def validate(doc: dict) -> dict:
    events = sorted(doc["events"], key=lambda e: (e["session"], e["decided_at"]))
    every, second = [event(e) for e in events], [event(e) for e in events]
    same = json.dumps(every, default=_plain, sort_keys=True) == json.dumps(second, default=_plain, sort_keys=True)
    first = [m for m in every if m["measured"]]
    base = [m["baseline 1 s"][FIXED] for m in first]
    for b in base:                                                 # 1. the tick check, by assertion on every order
        assert not b["order"] or sl.units(b["limit"]) - sl.units(b["bid"]) >= sl.tick_units(b["limit"]), "tick check"
    dropped, prints = {}, 0
    for b in base:
        prints += b.get("prints", 0)
        for k, v in (b.get("dropped") or {}).items():
            dropped[k] = dropped.get(k, 0) + v
    return {"variant": sl.VARIANT, "what": "mechanics only: no entry-to-exit result is computed", "events": len(every),
            "measured": len(first), "not_measured": len(every) - len(first), "raw_fetched_at": doc.get("fetched_at"),
            "checks": {"1 tick check holds on every order": True, "2 second pass identical": same,
                       "3 hand checks": f"the first {HAND} events by date, below",
                       "4 no usable quote": {"events": sum(1 for b in base if not b["order"]), "of": len(base),
                                             "why": sorted({b["why"] for b in base if not b["order"]})},
                       "4 prints dropped as ineligible": {"dropped": sum(dropped.values()), "of_prints": prints,
                                                          "by_reason": dict(sorted(dropped.items())),
                                                          "note": sl.ROUND_LOT_NOTE},
                       "corrections": sorted({b["corrections"] for b in base if "corrections" in b})},
            "data_errors": {f"{m['symbol']} {m['session']}": m["data_errors"] for m in every if m["data_errors"]},
            "operational_size": {"assessable": sum(1 for m in first if m["operational"]["assessable"]),
                                 "not_assessable": sum(1 for m in first if not m["operational"]["assessable"]),
                                 "why": sorted({m["operational"]["why"] for m in first})},
            "per_event": every,
            "hand_checks": [hand(e, m) if m["measured"] else {"symbol": e["symbol"], "session": e["session"],
                                                               "not measured": m["data_errors"]}
                            for e, m in list(zip(events, every))[:HAND]]}


# --- the sealed nightly step (the forward cohort) ----------------------------------------------------------------------
# Registration, "Operation": computed after the baseline's nightly append, in its own step; it writes only its own
# file. Amendment 3, section 7: the log line states counts only. Nothing here is shown anywhere else.

COHORT_FROM, SAMPLE_N = "2026-11-23", 30
SEALED = Path("reports/ssr_limit/sealed.jsonl")
SEALED_MAX_BYTES = 50_000_000
OPS_DB = "reports/ops/ops.db"
LOCATE_NOTE = "locate assumed 0.5%, applied at the read (Amendment 2); every figure here is gross"


def candidates(ev: pd.DataFrame, got: pd.DataFrame, why: dict | None = None) -> list[dict]:
    """The forward record's events from COHORT_FROM that have a stored receipt time, in the order they were decided
    (the later of the receipt and the tested minute's start), each once per stock and session. Events received more
    than five minutes after posting are not events at that timing (the baseline's rule)."""
    from sgt.fast import fade

    ev = ev[(ev.status == "ok") & (ev.session.astype(str) >= COHORT_FROM)]
    got = got.assign(posted_at=pd.to_datetime(got.posted_at, utc=True, format="ISO8601"))
    got = got.sort_values("created_at").drop_duplicates(["symbol", "posted_at"])
    ev = ev.merge(got, on=["symbol", "posted_at"], how="left")
    out = []
    why = {} if why is None else why          # for every usable event that is NOT a candidate: the rule that left it out
    for r in ev[ev.created_at.isna()].itertuples(index=False):
        why[walk.key(r.symbol, str(r.session))] = walk.NO_RECEIPT
    for r in ev[ev.created_at.notna()].itertuples(index=False):
        posted = pd.Timestamp(r.posted_at)
        received = pd.to_datetime(r.created_at, utc=True)
        decided = max(received, pd.Timestamp(fade.entry_start(posted.to_pydatetime())))
        if decided - posted > pd.Timedelta(fade.MAX_ENTRY_DELAY):
            why[walk.key(r.symbol, str(r.session))] = walk.RECEIVED_LATE
            continue
        w = getattr(r, "weight", None)
        out.append({"symbol": r.symbol, "session": str(r.session), "alert_type": r.alert_type, "posted_at": posted,
                    "received_at": received, "decided_at": decided,
                    "weight": float(w) if w is not None and pd.notna(w) else None,
                    "weight_at": getattr(r, "weight_at", None) if pd.notna(getattr(r, "weight_at", None)) else None,
                    "ib_avail": float(r.ib_avail) if pd.notna(r.ib_avail) else None,
                    "bar_priced_net": float(r.tested_net) if pd.notna(getattr(r, "tested_net", float("nan"))) else None})
    out.sort(key=lambda e: (e["decided_at"], e["symbol"]))
    keys = [(e["symbol"], e["session"]) for e in out]
    assert len(keys) == len(set(keys)), "an event appears twice: it would be counted twice"
    return out


UNKNOWN_RETRY_DAYS = 3        # a price-test status that cannot be read is retried this long before the baseline's reading applies


def member(api, e: dict, now: pd.Timestamp | None = None) -> tuple[str, dict]:
    """Is this event one of the sample's? ("yes" | "no" | "undetermined", details). The baseline's own test: the
    price-test flag at the decision + 1 s, and a rule-conforming event at the baseline's entry there ($1 to 50, 09:30
    to 15:44 ET, within five minutes of the post). A failed request leaves it undetermined, never "no"."""
    from sgt.fast import exec_model as em
    from sgt.fast import fade

    at = e["decided_at"] + sl.LATENCY
    try:
        day, (pc, pl, ppc) = api.day(e["symbol"], e["session"]), api.prior(e["symbol"], e["session"])
        rth = day[day.rth]
        basis = {"prior_close": pc, "prior_low": pl, "close_before_prior": ppc,
                 "low_before_entry": float(rth[rth.ts + em.MINUTE <= at].low.min()) if len(rth[rth.ts + em.MINUTE <= at]) else None}
        flag = em.ssr(rth, at, pc, pl, ppc)
        if flag is None:
            # No prior close came back. That is a real state (a first day of trading) and also what a short or
            # malformed answer looks like (review 2026-11-30): it is retried for UNKNOWN_RETRY_DAYS, the walk waiting,
            # and only then read as the baseline reads it (unknown = not flagged), marked as decided after retries.
            age = ((now or pd.Timestamp.now(tz="UTC")) - e["decided_at"]).total_seconds() / 86_400
            if age < UNKNOWN_RETRY_DAYS:
                return "undetermined", {"why": "price-test status unknown: no prior close returned yet"}
            return "no", {"why": f"price-test status unknown after {UNKNOWN_RETRY_DAYS} days of retries", "ssr_basis": basis}
        if not flag:
            return "no", {"why": "no price test", "ssr_basis": basis}
        entry = em.fill(api.tape(e["symbol"], e["session"]), e["symbol"], "sell", at)
    except em.NoData as exc:
        return "undetermined", {"why": str(exc)[:120]}
    if entry.how != "last" and entry.px > 0:
        # 2026-12-26: the session's own hours (was a fixed 09:30-15:44: on the half day 2026-11-27 three alerts after
        # the 13:00 close were admitted). The walk of this registration ended at 30 of 30 before this change; no
        # sample member is added, removed or re-decided by it.
        if not (fade.PRICE_MIN <= entry.px <= fade.PRICE_MAX and fade.in_entry_window(entry.at.to_pydatetime())) \
                or entry.at - e["posted_at"] > pd.Timedelta(fade.MAX_ENTRY_DELAY):
            return "no", {"why": "not an event at the baseline's entry", "ssr_basis": basis}
    return "yes", {"ssr_basis": basis}


def book_value(c, decided: pd.Timestamp) -> float:
    """The short book's value at ``decided``: its starting value compounded over the short trades settled BEFORE it."""
    from sgt.fast import fade

    v = fade.NAV0
    for w, net, at in c.execute("SELECT weight, net, settled_at FROM fade_trades WHERE status='settled' ORDER BY settled_at, id"):
        if at and w is not None and net is not None and pd.to_datetime(at, utc=True) < decided:
            v *= 1 + w * net
    return float(v)


def process(api, e: dict, value: float, stamp: str) -> dict:
    """One event of the sample: the order, both fill models at both latencies under the fixed size (and, labelled as
    a diagnostic, under the reconstructed operational size where a weight was recorded), and the frozen fade from each
    distinct fill. Any failed or unreadable request makes the whole event "not measured (data)". An unexpected error
    does too, and is recorded by its TYPE only: no message, so nothing it was holding reaches a log."""
    from sgt.fast import exec_model as em

    sym, decided = e["symbol"], e["decided_at"]
    head = {"variant": sl.VARIANT, "symbol": sym, "session": e["session"], "decided_at": decided}
    try:
        op = operational(e["weight"], e.get("weight_at"), decided, value,
                         f"computed {stamp[:10]} from short trades settled before the decision as stored that day")
        out = {**head, "prints_version": sl.PRINTS, "alert_type": e["alert_type"], "posted_at": e["posted_at"],
               "received_at": e["received_at"], "ib_avail": e["ib_avail"],
               "on_list": None if e["ib_avail"] is None else e["ib_avail"] > 0,
               "bar_priced_net": e["bar_priced_net"], "locate": LOCATE_NOTE, "fixed_usd": FIXED_USD, "operational": op}

        def prints(a: pd.Timestamp, z: pd.Timestamp) -> list:
            try:
                got, bad = sl.parse_prints(api.raw_trades(sym, a, z))
            except em.NoData as exc:
                raise sl.NoData(str(exc)) from exc
            if bad:
                raise sl.NoData(f"prints: {bad} unreadable rows")
            return got

        def quote(at: pd.Timestamp):
            try:
                return api.quote(sym, at)
            except em.NoData as exc:
                raise sl.NoData(str(exc)) from exc
        tape = api.tape(sym, e["session"])
        mkt = sl.Market(quote, prints, tape.bars, tape.close)
        window = api.raw_trades(sym, decided + sl.LATENCY, decided + sl.STRESS_LATENCY + sl.GOOD_FOR + sl.CANCEL_LAG
                                + pd.Timedelta(microseconds=1))
        if sl.parse_prints(window)[1]:
            raise sl.NoData("prints: unreadable rows in the order's window")
        done: dict = {}

        def one(q, lat, usd) -> dict:
            m = sl.mechanics(q, window, decided, latency=lat, usd=usd)
            for model in ("as_written", "as_specified", "sensitivity_at_or_above"):
                f = m[model]
                if f["fill"] != "none":
                    key = (f["at"], lat)
                    if key not in done:
                        done[key] = sl.outcome(mkt, m["limit"], f["at"], latency=lat)
                    f["outcome"] = done[key]
            return m
        out["by_latency"] = {}
        for name, lat in (("baseline 1 s", sl.LATENCY), ("stress 5 s", sl.STRESS_LATENCY)):
            q = quote(decided + lat)
            usd = op["diagnostic_usd"]
            out["by_latency"][name] = {
                FIXED: one(q, lat, FIXED_USD),
                OPERATIONAL: {"status": NOT_ASSESSABLE, "why": op["why"],
                              **({"diagnostic": DIAGNOSTIC, "mechanics": one(q, lat, usd)} if usd else {})}}
    except (sl.NoData, em.NoData) as exc:
        return {**head, "status": NOT_MEASURED, "why": str(exc)[:120]}
    except Exception as exc:  # noqa: BLE001 - never a traceback with data in a log: the type, and the event is retried
        return {**head, "status": NOT_MEASURED, "why": f"error ({type(exc).__name__})"}
    return {**out, "status": "measured"}


def sealed_rows(path: Path = SEALED) -> dict[tuple[str, str], dict]:
    """The last line written for each event. A missing file is no lines; a damaged line is skipped (the event is then
    simply measured again). Reads only what the step itself needs to know: which events are already final."""
    out: dict[tuple[str, str], dict] = {}
    if not path.exists() or path.stat().st_size > SEALED_MAX_BYTES:
        return out
    for ln in path.read_text().splitlines():
        try:
            r = json.loads(ln)
            out[(r["symbol"], r["session"])] = {"status": r["status"], "decided_at": r.get("decided_at"),
                                                "written_at": r.get("written_at")}
        except (ValueError, KeyError, TypeError):
            continue
    return out


def nightly(api, cands: list[dict], ops, path: Path = SEALED, now: str | None = None, hist: dict | None = None) -> dict:
    """Walk the candidates in order; the first SAMPLE_N members are the sample. An event is written once it is
    measured; one that is "not measured (data)" is written as such and tried again on a later night. The walk stops
    at an event whose membership cannot be decided tonight: the order of the sample is never guessed."""
    have, n, counts = sealed_rows(path), 0, {"written": 0, "not_measured": 0, "arrived_late": 0, "selector_review": 0,
                                             "undetermined": None}
    # Where the walk has already been: the latest (decision time, symbol) it has written a line for. An event that
    # turns up among the candidates LATER with an earlier place (its bars or its receipt were stored after the walk
    # passed) is never slipped into the sample: it is recorded once as "arrived late", named at the read, and the
    # sample stays the events the walk met in order (owner 2026-11-30: no silent reordering, and no event admitted
    # on information that became available afterwards).
    passed = [(pd.to_datetime(v["decided_at"], utc=True), k[0], v.get("written_at") or "") for k, v in have.items() if v.get("decided_at")]
    frontier = max(passed)[:2] if passed else None
    path.parent.mkdir(parents=True, exist_ok=True)
    stamp = now or pd.Timestamp.now(tz="UTC").isoformat()

    def write(rec: dict) -> None:
        fd = os.open(path, os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o600)      # readable by its own user only
        with os.fdopen(fd, "a") as fh:
            fh.write(json.dumps({**rec, "written_at": stamp}, default=_plain) + "\n")
        os.chmod(path, 0o600)
    for e in cands:
        if n >= SAMPLE_N:
            break
        was = have.get((e["symbol"], e["session"]), {}).get("status")
        if was in (NOT_IN_SAMPLE, LATE):              # decided on an earlier night, from that night's finished data
            continue
        if was is None and frontier is not None and (e["decided_at"], e["symbol"]) < frontier:
            # When did the walk first write a line beyond this event's place? Then: why was the event not there?
            beyond = sorted(w for d, sym, w in passed if w and (d, sym) > (e["decided_at"], e["symbol"]))
            cause = walk.classify(e, beyond[0] if beyond else None, hist or {})
            write({"variant": sl.VARIANT, "symbol": e["symbol"], "session": e["session"], "decided_at": e["decided_at"],
                   "status": LATE, **cause})
            counts["arrived_late"] += 1
            counts["selector_review"] += cause["cause"] == walk.DEFECT
            continue
        why: dict = {}
        if was != "measured":
            is_member, why = member(api, e, pd.Timestamp(stamp))
            if is_member == "undetermined":
                counts["undetermined"] = f"{e['symbol']} {e['session']}"
                break
            if is_member == "no":
                write({"variant": sl.VARIANT, "symbol": e["symbol"], "session": e["session"], "decided_at": e["decided_at"],
                       "status": NOT_IN_SAMPLE, **why})
                continue
        n += 1
        if was == "measured":
            continue
        rec = {**process(api, e, book_value(ops, e["decided_at"]), stamp), "sample_index": n, **why}
        write(rec)
        counts["written" if rec["status"] == "measured" else "not_measured"] += 1
    counts["in_sample_so_far"] = n
    return counts


SEEN = Path("reports/ssr_limit/candidates.jsonl")     # what each night's step could see: keys and data states, no outcome


def seen_lines(path: Path = SEEN) -> list:
    if not path.exists() or path.stat().st_size > SEALED_MAX_BYTES:
        return []
    out = []
    for ln in path.read_text().splitlines():
        try:
            out.append(json.loads(ln))
        except ValueError:
            continue
    return out


def remember(snap: dict, path: Path = SEEN) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(path, os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o600)
    with os.fdopen(fd, "a") as fh:
        fh.write(json.dumps(snap, default=_plain) + "\n")


def line(c: dict) -> str:
    """The step's whole public output: counts. No symbol's price, no fill, no count of fills, no result."""
    wait = f"; stopped at {c['undetermined']}: its place in the sample could not be decided tonight (data)" if c["undetermined"] else ""
    late = f"; {c['arrived_late']} arrived after the walk had passed their place (recorded, not in the sample)" if c.get("arrived_late") else ""
    if c.get("selector_review"):
        late += (f"; ⚠️ {c['selector_review']} of them may have been MISSED BY THE SELECTOR (nothing shows the data was late): "
                 "needs review; the sample was not changed")
    return (f"sealed variant {sl.VARIANT}: {c['in_sample_so_far']} of {SAMPLE_N} events in the sample so far; "
            f"{c['written']} measured tonight, {c['not_measured']} not measured (data){late}{wait}. Sealed until the "
            f"{SAMPLE_N}th event or 2027-02-26.")


def run_nightly() -> int:
    import sqlite3
    from datetime import datetime
    from zoneinfo import ZoneInfo

    import httpx
    from alert_fade_forward import CHANNEL, DB, forward_events
    from alert_fade_test import score
    from megacap_forward import last_complete_session
    from telegram_alert_test import load_alerts

    import exec_ledger as el
    from sgt.core.secrets import get_secret
    from sgt.fast import exec_model as em
    from sgt.intraday.store import ParquetBarStore

    class Api(el.Api):
        def raw_trades(self, symbol: str, start: pd.Timestamp, end: pd.Timestamp) -> list:
            """Every vendor trade row of the span, WITH its conditions and tape (the frozen ``trades`` drops them)."""
            rows, token = [], None
            for _ in range(el.TRADE_PAGES):
                p = {"feed": "sip", "start": start.isoformat(), "end": end.isoformat(), "limit": el.PAGE}
                if token:
                    p["page_token"] = token
                j = self._get(f"/v2/stocks/{symbol}/trades", p)
                got = j.get("trades")
                if got is not None and not isinstance(got, list):
                    raise em.NoData("trades: bad payload")
                rows += got or []
                token = j.get("next_page_token")
                if not isinstance(token, str) or not token:
                    return rows
            raise em.NoData("trades: more than the page bound in one span")

    import contextlib

    ops = sqlite3.connect(f"file:{OPS_DB}?mode=ro", uri=True)
    store = ParquetBarStore("data/alpaca")
    with contextlib.redirect_stdout(sys.stderr):                     # the research loaders print their own counts
        through = last_complete_session(datetime.now(ZoneInfo("America/New_York")))
        ev_all = forward_events(load_alerts(DB, CHANNEL), store, through, fill_bars=False)
        ev = ev_all[ev_all.status == "ok"].reset_index(drop=True)
        ev = ev.assign(tested_net=score(ev, store).net.to_numpy())
    # The weight, with the time the decision record wrote it (its "pending" line): a fact recorded at the time. A row
    # whose weight has no such line keeps the weight and no stamp, and is then not confirmed as recorded in time.
    cohort = ev_all[ev_all.session.astype(str) >= COHORT_FROM]
    not_ok = {walk.key(r.symbol, str(r.session)): str(r.status) for r in cohort[cohort.status != "ok"].itertuples(index=False)}
    got = pd.read_sql("SELECT f.symbol, f.posted_at, f.created_at, f.ib_avail, f.weight, "
                      "(SELECT MIN(d.at) FROM decisions d WHERE d.book='short' AND d.ref=f.id AND d.state_to='pending' "
                      " AND d.facts LIKE '%\"weight\"%') AS weight_at FROM fade_trades f", ops)
    h = {"APCA-API-KEY-ID": get_secret("alpaca_key_id"), "APCA-API-SECRET-KEY": get_secret("alpaca_secret_key")}
    excluded: dict = {}
    cands = candidates(ev, got, excluded)
    is_cand = {walk.key(e["symbol"], e["session"]) for e in cands}
    for r in cohort[cohort.status == "ok"].itertuples(index=False):        # usable, not a candidate, and no rule said why
        excluded.setdefault(walk.key(r.symbol, str(r.session)), walk.UNEXPLAINED) if walk.key(r.symbol, str(r.session)) not in is_cand else None
    stamp = pd.Timestamp.now(tz="UTC").isoformat()
    with httpx.Client(base_url=el.BASE, headers=h, timeout=el.TIMEOUT) as client:
        c = nightly(Api(client), cands, ops, now=stamp, hist=walk.history(seen_lines()))
    remember(walk.snapshot(stamp, str(through), cands, not_ok, excluded))       # after the walk: tonight is not its own evidence
    print(line(c))
    return 1 if c["not_measured"] or c["undetermined"] or c["selector_review"] else 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    v = sub.add_parser("validate", help="mechanics-only validation over a stored raw file")
    v.add_argument("raw", type=Path)
    sub.add_parser("nightly", help="the sealed nightly step on the runner (writes only its own file; prints counts)")
    args = ap.parse_args(argv)
    if args.cmd == "nightly":
        try:
            return run_nightly()
        except Exception as exc:  # noqa: BLE001 - the log must never carry what the step was holding: the type only
            print(f"sealed variant {sl.VARIANT}: stopped by an error ({type(exc).__name__}); no figure is shown. "
                  "The sealed file is unchanged by this failure beyond the lines already written.")
            return 1
    if args.raw.stat().st_size > MAX_BYTES:
        print("the raw file is larger than the bound", file=sys.stderr)
        return 2
    doc = json.loads(args.raw.read_text())
    if not isinstance(doc, dict) or not isinstance(doc.get("events"), list):
        print("not a raw validation file", file=sys.stderr)
        return 2
    res = validate(doc)
    print(json.dumps(res, default=_plain, indent=1))
    return 0 if res["checks"]["2 second pass identical"] and not res["not_measured"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
