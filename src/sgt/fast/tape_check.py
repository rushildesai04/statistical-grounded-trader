"""Official-tape stop check for the live fade (owner 2026-11-17, decision 3A).

The live book watches the free feed. On a thin name that feed can miss a whole move: MPU 2026-11-17 traded $2.05 on
the official tape at 10:54, above the $1.848 stop, while the free feed printed 12 one-minute bars in the hour (highest
$1.80). The book held to its 60-minute timer and texted -12.1%; the official result was the stop, about -21%.

The official one-minute bars are free once about 15 minutes old. Every minute this check reads them for each live
short and applies the trade's OWN stop level to them:
- a trade still open whose stop the official tape crossed is closed there (reason ``LATE``) and texted;
- a trade the book closed on its timer (or on the owner's NO) AFTER the official tape had crossed its stop is
  corrected to the stop and a correction is texted, once.
So the texted estimate and the site agree with the official result within about a quarter of an hour instead of at
the nightly settle. Nothing official changes: the settle still computes its own result from the same tape.

The entry minute's own bar is not read (inside one minute the order of the entry and the high is unknown; the live
monitor covers that minute). ``bars`` is external data: anything that is not a sane bar is ignored, and a failure for
one trade never stops the others.
"""
from __future__ import annotations

import json
import logging
from datetime import datetime, timedelta
from typing import Callable

import pandas as pd

from sgt.fast import brief, est_costs
from sgt.fast.fade import WEIGHT, day_est_parts, exit_source_safe, exposure, nav
from sgt.fast.fade_rule import ET, STOP, VETO_EXIT
from sgt.ops import chartserver
from sgt.ops.store import OpsStore, iso, utcnow

log = logging.getLogger(__name__)
DELAY = timedelta(minutes=16)            # an official minute bar is final and free this long after it started
RECHECK = timedelta(minutes=25)          # a closed trade's last minutes arrive this late at most: checked until then
LATE = "stop (official tape, seen late)"
SRC = "official tape, one-minute candle, read once it is free (about 16 minutes old)"
AT_LEVEL = "candle start, not a print time: the cover is the stop level (the candle's high reached it)"
AT_OPEN = "candle start, not a print time: the cover is the candle's open (it opened above the stop)"
CORRECTABLE = ("60 min", "close", VETO_EXIT)        # exits the live feed chose; a live "stop" is already the stop
MAX_ROWS = 60
Bars = Callable[[str, datetime, datetime], pd.DataFrame]   # (symbol, start, end) -> official 1-minute bars, ts = start
REPLACED = ("est_exit", "est_exit_at", "reason", "est_last", "est_last_print_at")   # what a revision overwrites
# Owner 2026-12-07 (ICCM): "A retrospective replay close must remain distinguishable from an observed live paper
# exit." On the row it is: the reason ``LATE`` and the revision record. The decision line now says it in so many
# words, with the two times apart (``exit_at`` = the candle's start, in the past; ``decided_at`` = when the position
# left the live state) and what the booking did to the state the gates read.
BASIS = "retrospective: booked by rule from an official candle, after the fact; not an exit our feed saw"
# Owner 2026-12-10 (decision F1): "retain delayed official-stop reconstruction as a labeled accounting assumption.
# Preserve the original live observations, detection time, and state-transition evidence. Never describe it as
# protective execution." The booking also runs while the live feed is unavailable (the check reads the official
# tape's delayed candles, not the live feed): the decision line then says the position was unmonitored when it was
# booked. What is kept, and where: the live observations it replaced (``exit_rev`` / the ``was_*`` facts), when the
# check decided (``decided_at``, ``official_tape_read_at``), and what the booking did to the state (``effects``).
ASSUMPTION = ("accounting assumption: a stop booked from the official tape about a quarter of an hour after the fact is "
              "a reconstructed result at a rule price; no order was working at that price and nothing was protected")


def unmonitored_note(r: dict) -> str | None:
    """For the decision line: was the position unmonitored (live feed unavailable) when this booking was made?
    None when it never was."""
    from sgt.fast import feed_health

    m = feed_health.blind_minutes(r.get("unmonitored"))
    if m is None:
        return None
    return ("the live feed was unavailable and the position was unmonitored when this was booked" if m == float("inf")
            else f"the position had been unmonitored for {m:g} min earlier (live feed unavailable)")


def effects(was_open: bool, before: tuple[int, float] | None, after: tuple[int, float] | None) -> dict:
    """What one booking changed in the state that trading decisions read, for the decision line. A correction of a
    trade the live book had already closed changes none of it. Counts that could not be read are left out."""
    out = {"position_state": "open -> closed at decided_at" if was_open else "unchanged (already closed live)",
           "long_lock_on_stock": "released at decided_at" if was_open else "unchanged (released at the live exit)"}
    if before is not None and after is not None:
        out.update(open_before=before[0], open_after=after[0], gross_before=round(before[1], 6),
                   gross_after=round(after[1], 6))
    return out


def _exposure(db: OpsStore) -> tuple[int, float] | None:
    try:
        return exposure(db)
    except Exception:  # noqa: BLE001 - a record of the state: failing to read it must never stop the correction
        log.exception("exposure not read for the decision line")
        return None


def revision(r: dict, src: dict) -> str | None:
    """The record of ONE revision of a live exit by this check, as JSON for ``exit_rev``: what the check read (the
    same six facts as the ``exit_*`` columns, without the prefix) and the row's values it replaced. Never raises: a
    record that cannot be built is logged and left empty, and the revision itself goes ahead."""
    try:
        return json.dumps({"by": "official-tape stop check", "decided_at": src.get("exit_decided_at"),
                           "src": src.get("exit_src"), "src_px": src.get("exit_src_px"),
                           "src_at": src.get("exit_src_at"), "src_age_s": src.get("exit_src_age_s"),
                           "note": src.get("exit_src_note"), "replaced": {k: r.get(k) for k in REPLACED}},
                          default=str)[:2000]
    except Exception:  # noqa: BLE001 - a record: failing to build it must never stop the correction
        log.exception("revision record not built for fade %s", r.get("id"))
        return None


def first_cross(bars: pd.DataFrame | None, after: datetime, before: datetime, level: float) -> tuple[datetime, float] | None:
    """The first official bar starting in (the entry's minute, ``before``) whose high reaches ``level``: (bar start,
    cover price). The cover is the stop level, or the bar's open when it opened above it (a gap). Malformed rows are
    dropped."""
    if bars is None or not len(bars) or not {"ts", "open", "high"} <= set(bars.columns):
        return None
    f = bars[["ts", "open", "high"]].copy()
    f["ts"] = pd.to_datetime(f.ts, utc=True, errors="coerce")
    for c in ("open", "high"):
        f[c] = pd.to_numeric(f[c], errors="coerce")
    f = f.dropna()
    start = pd.Timestamp(after).floor("min") + pd.Timedelta(minutes=1)        # the minute after the entry's own
    f = f[(f.ts >= start) & (f.ts < pd.Timestamp(before)) & (f.open > 0) & (f.high >= f.open)].sort_values("ts")
    hit = f[f.high >= level]
    if hit.empty:
        return None
    b = hit.iloc[0]
    return b.ts.to_pydatetime(), float(max(level, b.open))


def _blind(r: dict) -> float | None:
    from sgt.fast import feed_health

    return feed_health.blind_minutes(r.get("unmonitored"))


def _rows(db: OpsStore, now: datetime) -> list[dict]:
    marks = ",".join("?" * len(CORRECTABLE))
    # A read (2026-11-24): under tx() this select held the write lock 0.37 s on 11-24, with the long book's exit check
    # and the context pass waiting behind it.
    with db.read() as c:
        return [dict(r) for r in c.execute(
            "SELECT * FROM fade_trades WHERE est_entry IS NOT NULL AND est_entry_at IS NOT NULL AND (status='open' OR "
            f"(status='est_closed' AND reason IN ({marks}) AND est_exit_at>=?)) ORDER BY id LIMIT ?",
            (*CORRECTABLE, iso(now - RECHECK - DELAY), MAX_ROWS))]


def _note(db: OpsStore):
    """Where a text that fell back to a stand-in is recorded (imported late, when used: text_guard imports the book)."""
    def note(what: str, exc: BaseException) -> None:
        from sgt.ops import text_guard

        text_guard.fallback_note(db)(what, exc)
    return note


def check(db: OpsStore, send, bars: Bars, now: datetime | None = None) -> int:
    """One pass over the live shorts. Returns how many were closed or corrected."""
    from sgt.fast.fade_texts import out_text

    now, n = now or utcnow(), 0
    for r in _rows(db, now):
        try:
            entry, started = float(r["est_entry"]), datetime.fromisoformat(r["est_entry_at"])
            was_open = r["status"] == "open"
            until = now - DELAY if was_open else min(datetime.fromisoformat(r["est_exit_at"]), now - DELAY)
            if until <= started:
                continue
            hit = first_cross(bars(r["symbol"], started, until), started, until, entry * (1 + STOP))
            if hit is None:
                continue
            at, px = hit
            # 2026-11-27. ``est_exit_at`` stays the candle's start, as before; the time this check decided is on
            # record beside it. The cover is a rule price off a candle, not a print: the note says which.
            # - A trade still OPEN gets its first exit estimate here: its provenance goes in the ``exit_*`` columns.
            # - A trade the live book already closed is REVISED: its ``exit_*`` columns (the live look's own
            #   observation) are not touched.
            # Either way ``exit_rev`` holds what this check read and every value it replaced on the row, the last
            # live mark and its print time included (owner: "Do not overwrite the evidence needed to explain a
            # revision").
            src = exit_source_safe(now, SRC, px, at)
            if src:                                  # empty = the record could not be built (logged); the stop stands
                src["exit_src_note"] = AT_OPEN if px > entry * (1 + STOP) + 1e-9 else AT_LEVEL
            rev = revision(r, src)
            before = _exposure(db)
            with db.tx() as c:
                if was_open:
                    done = c.execute(
                        "UPDATE fade_trades SET status='est_closed', est_exit=?, est_exit_at=?, est_last=?, "
                        "est_last_print_at=NULL, reason=?, exit_decided_at=?, exit_src=?, exit_src_px=?, "
                        "exit_src_at=?, exit_src_age_s=?, exit_src_note=?, exit_rev=? "
                        "WHERE id=? AND status=? AND reason IS NOT ?",
                        (px, iso(at), px, LATE, src.get("exit_decided_at"), src.get("exit_src"),
                         src.get("exit_src_px"), src.get("exit_src_at"), src.get("exit_src_age_s"),
                         src.get("exit_src_note"), rev, r["id"], r["status"], LATE)).rowcount == 1
                else:
                    done = c.execute(
                        "UPDATE fade_trades SET status='est_closed', est_exit=?, est_exit_at=?, est_last=?, "
                        "est_last_print_at=NULL, reason=?, exit_rev=? WHERE id=? AND status=? AND reason IS NOT ?",
                        (px, iso(at), px, LATE, rev, r["id"], r["status"], LATE)).rowcount == 1
                if done and was_open:        # a NO after the exit is answered "already closed", never acted on
                    c.execute("UPDATE approvals SET status='expired', decided_at=?, result='trade closed' WHERE "
                              "strategy=? AND kind='fadeexit' AND status='pending'", (iso(now), f"fade:{r['id']}"))
            if not done:
                continue
            n += 1
            db.decide("short", r["id"], r["symbol"], r["status"], "est_closed", LATE, None, exit=px, exit_at=iso(at),
                      official_tape_read_at=iso(now), was=r.get("reason"), was_exit=r.get("est_exit"),
                      was_exit_at=r.get("est_exit_at"), src=src.get("exit_src"), src_note=src.get("exit_src_note"),
                      basis=BASIS, assumption=ASSUMPTION, unmonitored=unmonitored_note(r), decided_at=iso(now),
                      was_last=r.get("est_last"),
                      was_last_print_at=r.get("est_last_print_at"), effects=effects(was_open, before, _exposure(db)))
            cost = est_costs.cost("short", r["symbol"], r["est_entry_at"], entry) or 0.0
            g = (entry - px) / entry - cost
            v = nav(db)
            usd = g * (r["weight"] or WEIGHT) * v
            # 2026-12-08: the short texts of ``sgt.fast.brief`` (``out_text`` / ``correction_text`` are the earlier,
            # longer wordings). A stop booked afterwards is a reconstructed result, never an observed close.
            level = entry * (1 + STOP)
            if was_open:
                day = day_est_parts(db, r["session"])
                send(brief.safe(
                    lambda: brief.exit_text(
                        "short", r["symbol"], usd=usd, pct=g, cost=cost, entry=entry, exit_px=px, why=LATE, stop=level,
                        late={"at": at, "found_at": now, "last": r.get("est_last"),
                              "last_at": r.get("est_last_print_at"), "open_through": px > level + 1e-9},
                        blind_min=_blind(r),
                        day=brief.day_words("shorts", day["closed"][0], day["closed"][1] * v, day["open"][0],
                                            day["open"][1] * v), link=chartserver.link()),
                    lambda: out_text(r, entry, px, LATE, usd, day["closed"][1] * v, day["closed"][0], cost=cost,
                                     open_day=(day["open"][0], day["open"][1] * v)),
                    f"late stop {r['symbol']}", note=_note(db),
                    compact=lambda: brief.basic(f"{r['symbol']} short: reconstructed result (stop seen late)", [
                        ("result about", f"{brief.signed(usd)} ({g:+.1%})"), ("official tape crossed the stop at", f"{at.astimezone(ET):%H:%M} ET"),
                        ("price used, by rule, not a fill", px)], chartserver.link())))
            else:
                send(brief.safe(
                    lambda: brief.correction(
                        "short", r["symbol"], usd=usd, pct=g, was_pct=(entry - float(r["est_exit"])) / entry - cost,
                        cost=cost, at=at, stop=level, exit_px=px, link=chartserver.link()),
                    lambda: correction_text(r, entry, px, at, g, usd, cost), f"correction {r['symbol']}", note=_note(db),
                    compact=lambda: brief.basic(f"Correction: {r['symbol']} short", [
                        ("now about", f"{brief.signed(usd)} ({g:+.1%})"), ("the official tape shows the stop traded at", f"{at.astimezone(ET):%H:%M} ET"),
                        ("price used, by rule, not a fill", px)], chartserver.link())))
        except Exception:  # noqa: BLE001 - one trade failing never stops the others; logged with its id
            log.exception("official-tape check failed for fade %s", r.get("id"))
    return n


def correction_text(r: dict, entry: float, px: float, at: datetime, g: float, usd: float, cost: float) -> str:
    """The one text that replaces a result already texted from the free feed."""
    was_px = float(r["est_exit"])
    was = (entry - was_px) / entry - cost
    sign = lambda x: ("+" if x >= 0 else "-") + f"${abs(x):,.0f}"  # noqa: E731
    return (f"[SGT] ✏️ CORRECTION · {r['symbol']} short: the stop was hit at {at.astimezone(ET):%H:%M} ET on the "
            f"official tape, before our cover. The free live feed did not show it.\n"
            f"Result: {g:+.1%} ({sign(usd)}), not the {was:+.1%} texted earlier. Paper short reference ${entry:.4g}; "
            f"reconstructed exit by rule at ${px:.4g}, not an observed fill (the estimated cover was ${was_px:.4g}, "
            f"later).\n"
            f"Estimate after about {cost:.1%} costs; the official number comes tonight.")
