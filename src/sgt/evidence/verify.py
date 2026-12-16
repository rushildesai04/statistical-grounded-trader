"""The evidence record checked against the trading database, by the runner (owner 2026-12-15: "Regular-hours evidence
capture, including the first traded alert and resource use under load", to complete "without an open chat").

Until now these checks were run by hand from a laptop after each capture. ``check`` is the same reading as a function:
for every watched alert of the record, is it the alert the database holds (identity), are its times in order, did its
watch end, does the record hold any column outside the allowlist or any outcome state (leak); and which of those
alerts came in regular hours and which were traded. The trade's row is read HERE, by the check, to know that an alert
was traded: nothing of it is written anywhere, and the record itself is never changed.

Reads only: the record's lines as given, a database connection the caller opened read-only. The ``channel`` column is
never selected. No judgement of what the record is worth: a complete capture says the collector worked, never that
what it collected predicts anything.
"""
from __future__ import annotations

import sqlite3
from datetime import datetime, time
from zoneinfo import ZoneInfo

from sgt.evidence import collector as ec

ET = ZoneInfo("America/New_York")
OPEN, CLOSE = time(9, 30), time(16, 0)
IDENTITY = (("symbol", "symbol"), ("alert_type", "alert_type"), ("posted_at", "posted_at"),
            ("received_at", "received_at"), ("row", "fade_id"))
TRADED = ("open", "est_closed", "settled")       # the book's row of a trade that was entered
STALE_S = 900.0                                  # a status this old in the evening: the collector is not running
CHECK_MAX = 5000                                 # watched alerts looked at (the newest)
NAMED = 5                                        # faulty alerts named


def regular(received: datetime) -> bool:
    t = received.astimezone(ET)
    return t.weekday() < 5 and OPEN <= t.time() < CLOSE


def collector_state(status: dict | None, now: datetime) -> dict:
    """The collector's own numbers from its status file, and what is wrong with it (empty: nothing)."""
    if not isinstance(status, dict):
        return {"faults": ["no readable status file"], "off": False}
    updated, started = ec._when(status.get("updated_at")), ec._when(status.get("started_at"))
    age = (now - updated).total_seconds() if updated else None
    up = (updated - started).total_seconds() if updated and started else None
    cpu, rss, ms = status.get("cpu_s"), status.get("max_rss_kb_or_bytes"), status.get("poll_ms") or {}
    off = status.get("state") == "off"
    faults = ([f"writing stopped: {str(status['stopped_writing'])[:80]}"] if status.get("stopped_writing") else []) + \
             ([f"{status['lines_not_written']} lines not written"] if status.get("lines_not_written") else []) + \
             ([f"no status since {str(status.get('updated_at'))[:19]} UTC"] if not off and (age is None or age > STALE_S) else [])
    num = lambda v: v if isinstance(v, (int, float)) and not isinstance(v, bool) else None  # noqa: E731
    return {"faults": faults, "off": off, "up_s": up, "polls": num(status.get("polls")),
            "poll_errors": num(status.get("poll_errors")), "poll_ms_median": num(ms.get("median")) if isinstance(ms, dict) else None,
            "poll_ms_max": num(ms.get("max")) if isinstance(ms, dict) else None, "cpu_s": num(cpu),
            "cpu_share": cpu / up if num(cpu) is not None and up and up > 0 else None,
            # kilobytes on the runner (Linux), bytes on a Mac: the field's own name says so
            "rss_mb": (rss / 1024 if rss < 5_000_000 else rss / 1_048_576) if num(rss) is not None else None}


def check(record: list[dict], status: dict | None, c: sqlite3.Connection, now: datetime) -> dict:
    """See the module text. ``complete``: at least one regular-hours alert and one traded alert were watched to the
    ordinary end of their watch, every watched alert is the database's alert, the record holds nothing outside the
    allowlist and no outcome state, and the collector is running and wrote every line. ``faults``: what is wrong (a
    reason to look), as opposed to what has simply not happened yet."""
    allowed = {col for cols in ec.GROUPS.values() for col in cols}
    events = [x for x in record if x.get("kind") == "event" and x.get("watch") in (ec.WATCHED, ec.LATE)
              and isinstance(x.get("event"), str)][-CHECK_MAX:]
    mine = {x["event"] for x in events}
    obs: dict[str, list[dict]] = {}
    closes: dict[str, dict] = {}
    gapped = set()
    for x in record:
        ev = x.get("event")
        if ev not in mine:
            continue
        if x.get("kind") == "obs":
            obs.setdefault(ev, []).append(x)
        elif x.get("kind") == "close":
            closes[ev] = x
        elif x.get("kind") == "look_gap":
            gapped.add(ev)
    received = [x["received_at"] for x in events if isinstance(x.get("received_at"), str)]
    held = {}
    if received:
        for r in c.execute("SELECT message_id, symbol, alert_type, posted_at, received_at, fade_id FROM alert_events "
                           "WHERE received_at>=?", (min(received),)):
            held[ec.event_id(r)] = r
    ids = sorted({int(x["row"]) for x in events if isinstance(x.get("row"), int)})
    trade = {}
    for k in range(0, len(ids), 500):
        part = ids[k:k + 500]
        for r in c.execute(f"SELECT id, status, est_entry FROM fade_trades WHERE id IN ({','.join('?' * len(part))})",  # noqa: S608 - marks only
                           part):
            trade[r["id"]] = r
    bad_id, leaks, bad_time, regular_n, traded, traded_open, cut = [], [], 0, 0, [], 0, 0
    for x in events:
        ev, r = x["event"], held.get(x["event"])
        if r is None or any(x.get(a) != r[b] for a, b in IDENTITY):
            bad_id.append(ev)
        got, posted, seen = ec._when(x.get("received_at")), ec._when(x.get("posted_at")), ec._when(x.get("at"))
        if not (got and posted and seen and posted <= got <= seen):
            bad_time += 1
        for o in obs.get(ev, []):
            vals = o.get("values") if isinstance(o.get("values"), dict) else {}
            at = ec._when(o.get("at"))
            if set(vals) - allowed or vals.get("status") in ec.OUTCOME_STATES:
                leaks.append(ev)
                break
            if got and (at is None or at < got):
                bad_time += 1
        end = closes.get(ev)
        done = end is not None and end.get("why") != ec.CUT_SHORT
        cut += end is not None and end.get("why") == ec.CUT_SHORT
        t = trade.get(x.get("row"))
        was = t is not None and t["status"] in TRADED and isinstance(t["est_entry"], (int, float)) and t["est_entry"] > 0
        if done and got and regular(got):
            regular_n += 1
        if was and done:
            traded.append({"event": ev, "row": x.get("row"), "symbol": str(x.get("symbol"))[:12],
                           "received_at": x.get("received_at"), "watched_s": end.get("watched_s"),
                           "sources_seen": list(end.get("sources_seen") or ())[:12],
                           "never_seen": list(end.get("never_seen") or ())[:12], "gap_in_looking": ev in gapped})
        traded_open += was and not done
    col = collector_state(status, now)
    faults = ([f"{len(bad_id)} watched alert(s) differ from the database's alert: {', '.join(bad_id[:NAMED])}"] if bad_id else []) + \
             ([f"{len(leaks)} alert(s) hold a column outside the allowlist or an outcome state: {', '.join(leaks[:NAMED])}"]
              if leaks else []) + col["faults"]
    return {"watched": len(events), "regular": regular_n, "traded": traded, "traded_watch_not_ended": traded_open,
            "identity_bad": bad_id[:NAMED], "leaks": leaks[:NAMED], "times_out_of_order": bad_time,
            "watches_with_a_gap_in_looking": len(gapped), "watches_cut_short": cut, "collector": col, "faults": faults,
            "complete": bool(regular_n and traded and not faults and not col["off"])}
