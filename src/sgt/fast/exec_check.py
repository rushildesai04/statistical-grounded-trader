"""Execution check (system audit 2026-11-21, docs/findings/system_audit_2026-11-21.md): what the official record
assumes against what the bot could have done. Two measurements, nightly, from OFFICIAL bars.

1. Shorts. The official result sells at the open of the first minute at or after alert + 10 s (the tested timing).
   The channel's alerts reach the listener 12 to 40 s after they are posted (median by session), so on 9 of the first
   29 shorts the alert arrived AFTER that minute had opened: the official price could not be had. For every settled
   short this stores the same rule (20% stop, 60 minutes, costs, locate) from the first official regular-hours minute
   starting at or after the bot's own decision (``est_entry_at``): ``dec_entry`` / ``dec_net``, or ``dec_note`` when the
   tape has no such minute. A real market order sent at the decision fills inside the decision's minute, so the truth
   lies between the official figure and this one; both are shown.
2. Longs. An official stop exit is booked at the stop price (the minute's open when it opened below it). A stop
   order in a thin stock that is falling fills lower. ``long_trades.stop_low`` is the low of the official minute of
   each stop exit: the worst price of that minute, so the official figure and the figure at that low bracket the fill.

A MEASUREMENT: never part of a book value, a total or a trade text; one line in the nightly summary. Written once per
trade. ``bars`` is external data: a missing or malformed day is retried for LOOKBACK_DAYS and then left empty.
"""
from __future__ import annotations

import json
import logging
import math
from datetime import date, datetime, timedelta
from typing import Callable

import pandas as pd

from sgt.fast import would_have
from sgt.fast.fade import ET
from sgt.ops.store import OpsStore, utcnow

log = logging.getLogger(__name__)
RthBars = Callable[[str, str], "pd.DataFrame | None"]   # (symbol, session) -> official regular-hours 1-minute bars
Cost = Callable[[str, datetime, float], float]
NO_MINUTE = "no official minute after the bot's decision"
# 2026-11-25: for an alert the live book recorded instead of shorting because its registered entry minute had passed
# (``fade.SUBSTITUTE_REASON``), what the official bars show afterwards. The live book could not know this in time.
OFF_SUBSTITUTE = "official tape traded in the registered entry minute: a later entry would have been a substitute"
OFF_DELAYED = "official tape first traded {at} ET, after the registered minute: the registered rule enters there; the live book could not confirm it in time"
OFF_NONE = "no official bar within 5 minutes of the alert: not an event under the registered rule"
ENTRY_REACTION, ENTRY_LIMIT = timedelta(seconds=10), timedelta(minutes=5)
LOOKBACK_DAYS, MAX_ROWS = 14, 200
# Owner 2026-12-07 (first-event rule, ``sgt.fast.first_event``): what the official bars show for a headline NEWS alert
# under the REGISTERED event rules (``telegram_alert_test.attach_trades`` / ``primary_events``: the first official
# minute at or after alert + 10 s, starting within 5 minutes, inside 09:30 to the last entry minute, opening at $1 to
# $50; edited messages are excluded). Written once per NEWS row, beside the live qualification (``event_q``), never
# over it (the two can differ: live reads the free feed's print, this reads the official bar's open). When the NEWS alert IS a registered event, every short that was TAKEN on a later alert of that stock-day
# gets ``event_note``: it lies outside the tested population (the tested event of the day was the NEWS alert, which
# the no-news rule leaves out). That is how the shorts taken before the rule existed are identified (4 of the 35
# from 2026-11-10 to 2026-12-07). A record: no status, price, result or review membership is changed.
EVENT_YES, EVENT_NO = "registered event: ", "not a registered event: "
EVENT_NOTE = ("shorted on an alert posted after the stock's registered event of the day (NEWS alert, row #{id}): outside "
              "the tested population; taken before first-event-v1 or without live knowledge of that event. Status, "
              "result and review membership unchanged")
# Owner 2026-12-09 (first-event-v2): an alert the short book refused for borrow at its entry is the stock's event of
# the day as well. Such a row gets the same official stamp, but only when a short WAS taken on a later alert of that
# stock-day (the one thing the stamp is for: JZ 2026-12-08, fade 839 after row 829); the live rule prevents new ones.
EVENT_NOTE_BORROW = ("shorted on an alert posted after the stock's registered event of the day (an alert refused for "
                     "borrow, row #{id}): outside the tested population; taken before first-event-v2 or without live "
                     "knowledge of that event. Status, result and review membership unchanged")
BORROW_SINCE, BORROW_PER_RUN = "2026-11-16", 5          # the borrow rule began 2026-11-16
NEWS_SINCE, NEWS_PER_RUN, NEWS_GIVE_UP_DAYS = "2026-11-09", 15, 5    # F6 began 2026-11-09; a few rows a night
REREAD = 50                                             # settled shorts with both figures at which the pair is reread


def _utc(x) -> pd.Timestamp | None:
    t = pd.to_datetime(x, utc=True, errors="coerce")
    return None if pd.isna(t) else t


def _day(bars: RthBars, symbol: str, session: str) -> pd.DataFrame | None:
    f = bars(symbol, session)
    if f is None or not len(f) or not {"ts", "open", "high", "low", "close"} <= set(f.columns):
        return None
    f = f.assign(ts=pd.to_datetime(f.ts, utc=True, errors="coerce")).dropna(subset=["ts"])
    return f.sort_values("ts").reset_index(drop=True) if len(f) else None


def run(db: OpsStore, bars: RthBars, cost_fn: Cost, now: datetime | None = None) -> list[str]:
    """Fill the two measurements for settled trades that do not have them yet. One short line per trade written."""
    now = now or utcnow()
    since = (now.astimezone(ET).date() - timedelta(days=LOOKBACK_DAYS)).isoformat()
    with db.tx() as c:
        shorts = [dict(r) for r in c.execute(
            "SELECT id, symbol, session, est_entry_at FROM fade_trades WHERE status='settled' AND dec_net IS NULL AND "
            "dec_note IS NULL AND est_entry_at IS NOT NULL AND session>=? ORDER BY id LIMIT ?", (since, MAX_ROWS))]
        longs = [dict(r) for r in c.execute(
            "SELECT id, symbol, session, exit_ts FROM long_trades WHERE status='settled' AND exit_reason='stop' AND "
            "stop_low IS NULL AND exit_ts IS NOT NULL AND session>=? ORDER BY id LIMIT ?", (since, MAX_ROWS))]
    out = []
    for r in shorts:
        try:
            line = _short(db, r, bars, cost_fn)
        except Exception:  # noqa: BLE001 - a measurement: one trade failing never blocks the others; retried
            log.exception("execution check failed for short %s", r["id"])
            continue
        if line:
            out.append(line)
    for r in longs:
        try:
            line = _long(db, r, bars)
        except Exception:  # noqa: BLE001 - as above
            log.exception("execution check failed for long %s", r["id"])
            continue
        if line:
            out.append(line)
    from sgt.fast import fade

    with db.read() as c:
        bases = [dict(r) for r in c.execute(
            "SELECT t.id, t.symbol, t.session, t.entry_ts, t.setup_info, f.posted_at FROM long_trades t JOIN fade_trades f ON "
            "f.id=t.fade_id WHERE t.kind='L8' AND t.entry_ts IS NOT NULL AND t.setup_official IS NULL AND t.status IN "
            "('est_closed','settled','void') AND t.session>=? ORDER BY t.id LIMIT ?", (since, MAX_ROWS))]
    for r in bases:
        try:
            line = _base(db, r, bars)
        except Exception:  # noqa: BLE001 - as above
            log.exception("setup evidence failed for long %s", r["id"])
            continue
        if line:
            out.append(line)
    with db.read() as c:
        subs = [dict(r) for r in c.execute(
            "SELECT id, symbol, session, posted_at FROM fade_trades WHERE status='skipped' AND reason=? AND "
            "entry_official IS NULL AND session>=? ORDER BY id LIMIT ?", (fade.SUBSTITUTE_REASON, since, MAX_ROWS))]
    for r in subs:
        try:
            line = _substitute(db, r, bars)
        except Exception:  # noqa: BLE001 - as above
            log.exception("entry evidence failed for alert %s", r["id"])
            continue
        if line:
            out.append(line)
    # A few rows a night (one bar read each). First the NEWS alerts with a short taken later the same stock-day (the
    # rows this record exists to identify), then the newest; within a night, in posting order.
    with db.read() as c:
        news = [dict(r) for r in c.execute(
            "SELECT n.id, n.symbol, n.session, n.posted_at, n.edited, n.event_q FROM fade_trades n WHERE n.alert_type='news' AND "
            "n.status='filtered' AND n.reason=? AND n.event_official IS NULL AND n.session>=? ORDER BY EXISTS(SELECT 1 "
            "FROM fade_trades t WHERE t.symbol=n.symbol AND t.session=n.session AND t.posted_at>n.posted_at AND "
            "t.est_entry IS NOT NULL) DESC, n.id DESC LIMIT ?", (fade.NEWS_REASON, NEWS_SINCE, NEWS_PER_RUN))]
        marks = ",".join("?" * len(fade.BORROW_REASONS))
        news += [dict(r) | {"borrow": True} for r in c.execute(
            "SELECT n.id, n.symbol, n.session, n.posted_at, n.edited, n.event_q FROM fade_trades n WHERE "
            f"n.status='filtered' AND n.reason IN ({marks}) AND n.event_official IS NULL AND n.session>=? AND EXISTS("  # noqa: S608
            "SELECT 1 FROM fade_trades t WHERE t.symbol=n.symbol AND t.session=n.session AND t.posted_at>n.posted_at "
            "AND t.est_entry IS NOT NULL) ORDER BY n.id DESC LIMIT ?", (*fade.BORROW_REASONS, BORROW_SINCE, BORROW_PER_RUN))]
    for r in sorted(news, key=lambda x: (x["posted_at"], x["id"])):
        try:
            line = _news_event(db, r, bars, now)
        except Exception:  # noqa: BLE001 - as above
            log.exception("registered-event evidence failed for news alert %s", r["id"])
            continue
        if line:
            out.append(line)
    return out


def news_event_on(day: pd.DataFrame, posted: pd.Timestamp, session: str, edited: bool = False) -> str:
    """A headline NEWS alert under the registered event rules, from official bars: EVENT_YES / EVENT_NO + why."""
    from sgt.fast import fade

    if edited:
        return EVENT_NO + "the channel edited the message (edited alerts are excluded)"
    after = day[day.ts >= posted + ENTRY_REACTION]
    if after.empty or after.ts.iloc[0] - posted > ENTRY_LIMIT:
        return EVENT_NO + "no official bar within 5 minutes of the alert"
    t0, o = after.ts.iloc[0].tz_convert(ET), float(after.open.iloc[0])
    if not fade.FIRST_ENTRY <= t0.time() <= fade.last_entry(date.fromisoformat(session)):
        return EVENT_NO + f"entry bar {t0:%H:%M} ET is outside the entry hours"
    if not fade.PRICE_MIN <= o <= fade.PRICE_MAX:
        return EVENT_NO + f"entry bar {t0:%H:%M} ET opened at {o:g}, outside $1-50"
    return EVENT_YES + f"entry bar {t0:%H:%M} ET, open {o:g}"


def _news_event(db: OpsStore, r: dict, bars: RthBars, now: datetime) -> str | None:
    """Stamp one NEWS row with what the official bars show, once; mark the shorts taken after a registered event."""
    posted, day = _utc(r["posted_at"]), _day(bars, r["symbol"], r["session"])
    if posted is None:
        return None
    if day is None:                                        # no bars yet: retried for a few days, then said, not guessed
        old = (now.astimezone(ET).date() - date.fromisoformat(r["session"])).days > NEWS_GIVE_UP_DAYS
        what = UNKNOWN + "no official bars could be read for that day" if old else None
    else:
        what = news_event_on(day, posted, r["session"], bool(r.get("edited")))
    if what is None:
        return None
    with db.tx() as c:
        if c.execute("UPDATE fade_trades SET event_official=? WHERE id=? AND event_official IS NULL",
                     (what[:300], r["id"])).rowcount != 1:
            return None
        later = []
        if what.startswith(EVENT_YES):
            later = [x[0] for x in c.execute(
                "SELECT id FROM fade_trades WHERE symbol=? AND session=? AND posted_at>? AND est_entry IS NOT NULL AND "
                "event_note IS NULL ORDER BY id", (r["symbol"], r["session"], r["posted_at"]))]
            # the stock-day's event is its EARLIEST stamped registered event (this one, unless an earlier one is
            # stamped): a headline NEWS alert, or since first-event-v2 an alert refused for borrow
            first = c.execute("SELECT id, alert_type FROM fade_trades WHERE symbol=? AND session=? AND "
                              "event_official LIKE ? ORDER BY posted_at, id LIMIT 1",
                              (r["symbol"], r["session"], EVENT_YES + "%")).fetchone()
            note = (EVENT_NOTE if first["alert_type"] == "news" else EVENT_NOTE_BORROW).format(id=first["id"])
            for i in later:
                c.execute("UPDATE fade_trades SET event_note=?, event_ref=COALESCE(event_ref, ?) WHERE id=? AND "
                          "event_note IS NULL", (note, first["id"], i))
    at = posted.tz_convert(ET).strftime("%H:%M:%S")
    live = f" (live record: {r['event_q']})" if r.get("event_q") else ""       # both kept; neither replaces the other
    kind = "alert refused for borrow" if r.get("borrow") else "NEWS alert"
    return (f"{r['symbol']} {kind} {r['session']} {at} ET: {what}{live}"
            + (f"; {len(later)} short(s) taken after it marked outside the tested population (#"
               + ", #".join(str(i) for i in later) + ")" if later else ""))


# Owner 2026-11-25: "Keep feed-only, tape-confirmed, timing-different, and unknown classifications distinct." Every
# stamp starts with exactly one of these; a row with no stamp yet (no official bars read) is unknown as well.
CONFIRMED, TIMING, FEED_ONLY, UNKNOWN = "tape-confirmed: ", "timing-different: ", "feed-only: ", "unknown: "
SETUP_CLASSES = (CONFIRMED, TIMING, FEED_ONLY, UNKNOWN)


def base_on(day: pd.DataFrame, posted: pd.Timestamp, ready: pd.Timestamp) -> str:
    """What official bars show for a base break the live book took at ``ready`` (the minute after its break candle).
    The live rule reads the free feed, which carries about 1% of the volume: its ranges are never wider than the
    tape's, so a base can qualify there and not on the tape (prereg_long_setup_tape_2026-11-22: the two agreed on 4 of
    22). This is the same detector on the official candles that had closed by ``ready``. Evidence, not a rule."""
    from sgt.fast import long_shadow
    from sgt.fast import patterns as pt

    hm = lambda t: pd.Timestamp(t).tz_convert(ET).strftime("%H:%M")  # noqa: E731
    seen = day[day.ts + pt.BAR <= ready].reset_index(drop=True)
    _, t0 = long_shadow.setups(seen, {"posted_at": posted.isoformat(), "status": "live"})
    if t0 is None:
        return UNKNOWN + "official tape: no start bar for this alert within its limits"
    found = pt.base_break(seen, t0)
    brk = ready - pt.BAR
    if found and found[0].ready == ready:
        i = found[0].info
        return (f"{CONFIRMED}official tape: the same base break at {hm(brk)} (base {i['base_low']:g} to {i['base_high']:g}, "
                f"{(i['base_high'] - i['base_low']) / i['base_low']:.2%} wide)")
    if found:
        return f"{TIMING}official tape: its first base break was at {hm(found[0].info['break_ts'])}, not {hm(brk)}"
    j = seen.index[seen.ts == brk]
    if not len(j):
        return f"{FEED_ONLY}official tape: no base break by {hm(brk)} and no official candle in that minute"
    j = int(j[0])
    a = int(seen.ts.searchsorted(brk - pt.BASE_MIN, side="left"))
    base = seen.iloc[a:j]
    if len(base) < pt.BASE_MIN_BARS:
        return f"{FEED_ONLY}official tape: no base break at {hm(brk)}: only {len(base)} candles in the 10 minutes before it"
    hi, lo, close = float(base.high.max()), float(base.low.min()), float(seen.close.iloc[j])
    vw = float(pt.session_vwap(seen)[j])
    why = []
    if lo > 0 and (hi - lo) / lo > pt.BASE_MAX_RANGE:
        why.append(f"the 10 minutes before it span {(hi - lo) / lo:.2%} ({lo:g} to {hi:g}; limit {pt.BASE_MAX_RANGE:.0%})")
    if not close > hi:
        why.append(f"its close {close:g} is not above their high {hi:g}")
    if not close > vw:
        why.append(f"its close {close:g} is not above session VWAP {vw:.4g}")
    if not brk <= t0 + pt.BASE_WATCH or not brk >= t0 + pt.BASE_MIN:
        why.append("it is outside the watch window on the tape's start bar")
    if not why:                                            # the detector said no and the parts do not show why
        return f"{UNKNOWN}official tape: no base break at {hm(brk)}, reason not reproduced"
    return f"{FEED_ONLY}official tape: no base break at {hm(brk)}: " + "; ".join(why)


def _base(db: OpsStore, r: dict, bars: RthBars) -> str | None:
    posted, ready, day = _utc(r["posted_at"]), _utc(r["entry_ts"]), _day(bars, r["symbol"], r["session"])
    # The setup's own break candle when the row has it (rows from 2026-11-25): on a thin feed a buy at the NEXT candle
    # can be booked a minute or more after the break, and the entry time is then not the minute after the break.
    try:
        seen = json.loads(r.get("setup_info") or "{}")
        brk = _utc(seen.get("break_ts")) if isinstance(seen, dict) else None
    except (TypeError, ValueError):
        brk = None
    if brk is not None:
        ready = brk + pd.Timedelta(minutes=1)
    if posted is None or ready is None or day is None or "volume" not in day.columns:
        return None                                        # no bars yet: retried
    what = base_on(day, posted, ready)[:400]
    with db.tx() as c:
        done = c.execute("UPDATE long_trades SET setup_official=? WHERE id=? AND setup_official IS NULL",
                         (what, r["id"])).rowcount == 1
    return f"{r['symbol']} base break: {what}" if done else None


def _substitute(db: OpsStore, r: dict, bars: RthBars) -> str | None:
    """What the official bars show for an alert recorded under the 2026-11-25 entry rule: did the stock trade in its
    registered entry minute (the live entry would have been a substitute), first trade later (the registered rule
    enters there: an entry the live book gave up because it could not confirm the delay), or not within 5 minutes."""
    from sgt.fast import fade

    posted, day = _utc(r["posted_at"]), _day(bars, r["symbol"], r["session"])
    if posted is None or day is None:
        return None                                        # no bars yet: retried
    start = pd.Timestamp(fade.entry_start(posted.to_pydatetime()))
    after = day[day.ts >= posted + ENTRY_REACTION]
    if after.empty or after.ts.iloc[0] - posted > ENTRY_LIMIT:
        what = OFF_NONE
    elif after.ts.iloc[0] < start + pd.Timedelta(minutes=1):
        what = OFF_SUBSTITUTE
    else:
        what = OFF_DELAYED.format(at=after.ts.iloc[0].tz_convert(ET).strftime("%H:%M"))
    with db.tx() as c:
        done = c.execute("UPDATE fade_trades SET entry_official=? WHERE id=? AND entry_official IS NULL",
                         (what, r["id"])).rowcount == 1
    short = {OFF_SUBSTITUTE: "the official tape traded in its registered minute", OFF_NONE: "no official bar within 5 minutes"}
    return (f"{r['symbol']} recorded, not shorted: "
            + short.get(what, "the official tape first traded in a later minute")) if done else None


def _short(db: OpsStore, r: dict, bars: RthBars, cost_fn: Cost) -> str | None:
    at, day = _utc(r["est_entry_at"]), _day(bars, r["symbol"], r["session"])
    if at is None or day is None:
        return None                                        # no decision time or no bars yet: retried
    o = would_have.short_from(day, at, r["symbol"], cost_fn)
    cols = {"dec_note": NO_MINUTE} if o is None or not math.isfinite(o["net"]) else \
        {"dec_entry": float(o["entry"]), "dec_net": float(o["net"])}
    keys = ", ".join(f"{k}=?" for k in cols)
    with db.tx() as c:                                     # fixed column names; written once
        done = c.execute(f"UPDATE fade_trades SET {keys} WHERE id=? AND dec_net IS NULL AND dec_note IS NULL",  # noqa: S608
                         (*cols.values(), r["id"])).rowcount == 1
    if not done:
        return None
    return f"{r['symbol']} short at the decision {cols['dec_net']:+.1%}" if "dec_net" in cols else f"{r['symbol']} short: no minute"


def _long(db: OpsStore, r: dict, bars: RthBars) -> str | None:
    at, day = _utc(r["exit_ts"]), _day(bars, r["symbol"], r["session"])
    if at is None or day is None:
        return None
    b = day[day.ts == at.floor("min")]
    if b.empty:
        return None
    low = float(b.low.iloc[0])
    if not math.isfinite(low) or low <= 0:
        return None
    with db.tx() as c:
        done = c.execute("UPDATE long_trades SET stop_low=? WHERE id=? AND stop_low IS NULL", (low, r["id"])).rowcount == 1
    return f"{r['symbol']} long stop minute low {low:.4g}" if done else None


def summary(db: OpsStore) -> dict:
    """The two measurements over everything recorded so far (the summary line and the site read this)."""
    with db.tx() as c:
        s = [dict(r) for r in c.execute(
            "SELECT net, dec_net, created_at, entry_ts FROM fade_trades WHERE status='settled' AND net IS NOT NULL AND "
            "dec_net IS NOT NULL")]
        lg = [dict(r) for r in c.execute(
            "SELECT entry, stop, exit, stop_low, net, cost_rt FROM long_trades WHERE status='settled' AND "
            "exit_reason='stop' AND stop_low IS NOT NULL AND entry > 0 AND exit > 0")]
    late = 0
    for r in s:
        got, bar = _utc(r["created_at"]), _utc(r["entry_ts"])
        late += int(got is not None and bar is not None and got > bar)
    n, m = len(s), len(lg)
    low_net = [min(r["stop_low"], r["exit"]) / r["entry"] - 1 - (r["cost_rt"] or 0.0) for r in lg]
    return {"shorts": n, "official": sum(r["net"] for r in s) / n if n else None,
            "decision": sum(r["dec_net"] for r in s) / n if n else None, "late": late,
            "long_stops": m, "stop_net": sum(r["net"] for r in lg) / m if m else None,
            "low_net": sum(low_net) / m if m else None,
            "below": sum(min(r["stop_low"], r["exit"]) / r["exit"] - 1 for r in lg) / m if m else None}


def line(db: OpsStore) -> str | None:
    """One line for the nightly summary; None while nothing is recorded."""
    s = summary(db)
    parts = []
    if s["shorts"]:
        parts.append(f"{s['shorts']} shorts official {s['official']:+.1%} a trade, {s['decision']:+.1%} from the minute "
                     f"after the bot decided; the alert reached us after the official entry minute on {s['late']}"
                     + (f" (reread at {REREAD})" if s["shorts"] < REREAD else " (REREAD DUE)"))
    if s["long_stops"]:
        parts.append(f"{s['long_stops']} long stop exits booked at the stop {s['stop_net']:+.1%} a trade, {s['low_net']:+.1%} "
                     f"at that minute's low (the low was {abs(s['below']):.1%} under the booked exit)")
    return "execution check (a measurement): " + "; ".join(parts) if parts else None
