"""evidence-collector-v1: an append-only record of when each observation about an alert first appeared.

What it reads: the ops database, read-only. ``alert_events`` (every alert the listener handled, with the status and
reason the book gave it at intake, entered or refused or not a tested kind) and, for an alert that has a row, an
ALLOWLIST of that row's columns: the observations the listener already makes (borrow list, news gate, the
every-alert context read, beta, the print and timing of the entry decision). No exit, result or outcome column is on
the list, and watching an alert stops WATCH_S after it was received.

What it writes: lines in ``reports/evidence/obs.<UTC day>.jsonl``, each stamped ``at`` = when THIS process first saw
the value (within one poll, POLL_S, of when the listener wrote it) and, where the row carries one, ``system_at`` =
the listener's own time for it. A value seen in the first look at a row is marked ``baseline`` (it was already
there). Lines are never rewritten. Headline text is not copied: its length and a digest are (the text stays where
the listener already keeps it); whether the news vendor's terms allow the text to be sent anywhere is unresolved.

What it never does: make a request, write to the ops database, collect an alert whose window it missed (it says
"not collected" with the alert's own times and stops there), or delete anything. Bounds: MAX_ACTIVE alerts watched at
once (beyond that an alert is recorded as "not watched: at capacity"), DAY_BYTES a day and TOTAL_BYTES in all (then
it stops writing and says so). Off switch: the file ``reports/evidence/OFF`` (no restart; while it exists nothing is
read, and what was missed is never collected afterwards).
"""
from __future__ import annotations

import hashlib
import json
import logging
import resource
import sqlite3
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

log = logging.getLogger(__name__)
RULE = "evidence-collector-v1 2026-12-15"
ROOT, DB = Path("reports/evidence"), Path("reports/ops/ops.db")
OFF_NAME, CURSOR_NAME, STATUS_NAME = "OFF", "cursor.json", "status.json"
LOOK_GAP_S = 5.0                                # a longer stretch without a look is written on every watch it crossed
COLUMNS_EVERY = 60                              # polls between two reads of which columns the row has
CUT_SHORT = "cut short: the collector restarted before the watch ended"
POLL_S, WATCH_S, STATUS_EVERY_S = 1.0, 660.0, 30.0
MAX_ACTIVE, MAX_NEW_PER_POLL, MAX_CATCH_UP = 64, 50, 200
DAY_BYTES, TOTAL_BYTES, MAX_VALUE = 20_000_000, 500_000_000, 1_500
# source -> the row's columns that are that source's observation. Nothing about an exit or a result is here.
GROUPS: dict[str, tuple[str, ...]] = {
    "book_decision": ("status", "reason", "entry_elig", "entry_rule", "event_ref", "event_rule"),
    "feed": ("feed",),
    "borrow": ("ib_avail", "ib_fee", "ib_snap", "ib_received", "ib_read_at", "alp_etb", "alp_shortable"),
    "news_gate": ("news_own", "news_earn", "news_head"),
    "context": ("ctx_at", "ctx_note", "ctx_news_own", "ctx_news_earn", "ctx_head", "news_kind", "filing_dilution",
                "filing_form", "filing_8k", "st_n60", "st_n15", "st_span", "st_bull", "st_bear", "st_watch", "rd_rank",
                "rd_mentions", "rd_upvotes", "rd_mentions_prev", "ctx_meta"),
    "beta": ("beta",),
    "quote": ("entry_wait", "est_print_at", "est_entry", "est_entry_at", "entry_feed", "entry_look", "entry_evidence"),
}
# a row in one of these states has an OUTCOME: its status and reason now say how the trade ended (a stop, the timer).
# From the first look that finds one, the book's status and reason are never read again; every other source goes on
# being read to the watch's ordinary end, so a source that lands late is recorded for a closed trade as for an open one.
# What this does NOT hide (review 2026-12-15, round 2): a trade's end can still be INFERRED from what is missing in
# two cases. (a) The first look at a row comes after its end: no book_decision line exists at all. (b) Entry and end
# both fall between two looks: the last status on record is "pending" beside an entry print. Both need a stretch
# without looks, and every such stretch is on the record by a rule that does not depend on any outcome: a watch seen
# late is marked LATE at its start, and a gap over LOOK_GAP_S writes a ``look_gap`` line on every watch it crossed.
# ``pack`` marks those watches "not usable"; an evaluation that drops them drops them for the collector's uptime,
# not for how a trade went. Left open: an entry and an end inside one gap of under LOOK_GAP_S.
OUTCOME_STATES = ("est_closed", "settled", "void")
HASHED = ("news_head", "ctx_head")              # vendor text: length and digest only
PARSED = ("feed", "entry_feed", "entry_look", "ctx_meta")     # JSON the listener wrote: kept as objects
SYSTEM_AT = {"context": "ctx_at", "borrow": "ib_read_at", "quote": "est_entry_at"}
WATCHED, LATE, MISSED, FULL, NO_ROW = ("watched", "watched from a late start", "not collected: the collector was not "
                                       "running or was off during this alert's window (never collected afterwards)",
                                       "not watched: the collector was at capacity", "no row to watch: the book "
                                       "gave this alert no row (see intake_status)")
_EVENTS = ("SELECT rowid AS rid, message_id, symbol, alert_type, posted_at, received_at, via, recovered_at, status, "
           "reason, fade_id FROM alert_events WHERE rowid>? ORDER BY rowid LIMIT ?")


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _iso(t: datetime) -> str:
    return t.isoformat()


def _when(s: object) -> datetime | None:
    try:
        t = datetime.fromisoformat(str(s))
    except ValueError:
        return None
    return t if t.tzinfo else None


def event_id(row) -> str:
    """The alert's stable identifier: its message number, stock and kind (never the channel)."""
    return f"{row['message_id']}:{row['symbol']}:{row['alert_type']}"


def _value(col: str, v: object) -> object:
    if v is None:
        return None
    if col in HASHED:
        s = str(v)
        return {"chars": len(s), "sha256_16": hashlib.sha256(s.encode()).hexdigest()[:16]}
    if col in PARSED:
        try:
            return json.loads(v) if isinstance(v, str) and len(v) <= 20_000 else {"unparsed_chars": len(str(v))}
        except ValueError:
            return {"unparsed_chars": len(str(v))}
    return v[:MAX_VALUE] if isinstance(v, str) else v


class Collector:
    def __init__(self, root: Path = ROOT, db_path: Path = DB, clock=utcnow) -> None:
        self.root, self.db_path, self.clock = Path(root), Path(db_path), clock
        self.root.mkdir(parents=True, exist_ok=True)
        self._cols: tuple[str, ...] | None = None
        self.missing_cols: list[str] = []
        self.active: dict[str, dict] = {}           # event id -> its watch
        self.cursor: int | None = self._read_cursor()
        self.was_off = False
        self.started_at = clock()
        self.polls = self.poll_errors = self.dropped = 0
        self.poll_ms: list[float] = []
        self.stopped_writing: tuple[str, str] | None = None      # ("day" | "total", words)
        self._status_at = 0.0
        self._last_error = ""
        self._last_look: datetime | None = None     # the clock at the last poll that read the database
        self.day, self.today = "", {}
        self.total_bytes = sum(p.stat().st_size for p in self.root.glob("obs.*.jsonl"))
        # what the last two days' files already hold: an alert is written once, and a watch that a restart cut short
        # is closed as cut short (2026-12-15 review: it used to look like a full watch that saw nothing)
        self.known: set[str] = set()
        cut: dict[str, None] = {}
        for day in ((self.started_at - timedelta(days=1)).strftime("%Y-%m-%d"), self.started_at.strftime("%Y-%m-%d")):
            for x in lines(self.root, day):
                if x.get("kind") == "event":
                    self.known.add(x["event"])
                    if x.get("watch") in (WATCHED, LATE):
                        cut[x["event"]] = None
                elif x.get("kind") == "close":
                    cut.pop(x.get("event"), None)
        self._roll(self.started_at)
        for ev in cut:
            self._write(self.started_at, {"kind": "close", "event": ev, "why": CUT_SHORT})
        if self.cursor is not None:
            self._write(self.started_at, {"kind": "note", "note": "the collector started", "watches_cut_short": len(cut)})

    # ---- files ----
    def _file(self, day: str) -> Path:
        return self.root / f"obs.{day}.jsonl"

    def _roll(self, now: datetime) -> None:
        day = now.strftime("%Y-%m-%d")
        if day == self.day:
            return
        self.day = day
        self.today = {"alerts": 0, "watched": 0, "not_collected": 0, "at_capacity": 0, "no_row": 0, "observations": 0,
                      "lines": 0, "bytes": 0}
        if self.stopped_writing and self.stopped_writing[0] == "day":
            self.stopped_writing = None              # the day's bound was the old day's
        p = self._file(day)
        if p.exists():                               # a restart inside the day: the counts are what the file holds
            with open(p, "rb") as f:
                for raw in f:
                    self.today["lines"] += 1
                    self.today["bytes"] += len(raw)
                    try:
                        self._count(json.loads(raw))
                    except ValueError:
                        continue

    def _count(self, line: dict) -> None:
        kind = line.get("kind")
        if kind == "obs":
            self.today["observations"] += 1
        elif kind == "gap":
            self.today["not_collected"] += int(line.get("alerts") or 0)
        elif kind == "event":
            self.today["alerts"] += 1
            w = line.get("watch")
            key = ("watched" if w in (WATCHED, LATE) else "not_collected" if w == MISSED else "at_capacity" if w == FULL
                   else "no_row")
            self.today[key] += 1

    def _write(self, now: datetime, line: dict) -> bool:
        """Append one line. False when a storage bound stops it (counted, and said in the status)."""
        self._roll(now)
        raw = (json.dumps({"v": RULE, "at": _iso(now), **line}, sort_keys=True, default=str) + "\n").encode()
        if self.stopped_writing is None and self.today["bytes"] + len(raw) > DAY_BYTES:
            self.stopped_writing = ("day", f"the day's file reached {DAY_BYTES:,} bytes")
        if self.stopped_writing is None and self.total_bytes + len(raw) > TOTAL_BYTES:
            self.stopped_writing = ("total", f"the record reached {TOTAL_BYTES:,} bytes in all")
        if self.stopped_writing is not None:
            self.dropped += 1
            return False
        with open(self._file(self.day), "ab") as f:
            f.write(raw)
        self.today["lines"] += 1
        self.today["bytes"] += len(raw)
        self.total_bytes += len(raw)
        self._count(line)
        return True

    def _read_cursor(self) -> int | None:
        try:
            v = json.loads((self.root / CURSOR_NAME).read_text())["rowid"]
            return int(v) if isinstance(v, int) and v >= 0 else None
        except (OSError, ValueError, KeyError, TypeError):
            return None

    def _save(self, name: str, obj: dict) -> None:
        tmp = self.root / (name + ".tmp")
        tmp.write_text(json.dumps(obj, sort_keys=True, default=str))
        tmp.replace(self.root / name)

    def _move(self, rowid: int, now: datetime) -> None:
        self.cursor = int(rowid)
        self._save(CURSOR_NAME, {"rowid": self.cursor, "at": _iso(now)})

    # ---- the database, read-only ----
    def _open(self) -> sqlite3.Connection:
        """A read-only connection for ONE poll, closed at its end. Not kept open: the listener's own connections then
        open and close exactly as they did before this process existed (which connection is the last to close decides
        when SQLite folds its write-ahead log back, and that timing is the listener's to keep)."""
        c = sqlite3.connect(f"file:{self.db_path}?mode=ro", uri=True, timeout=1.0, isolation_level=None)
        c.row_factory = sqlite3.Row
        try:
            if self._cols is None or self.polls % COLUMNS_EVERY == 0:
                have = {r[1] for r in c.execute("PRAGMA table_info(fade_trades)")}
                want = [col for cols in GROUPS.values() for col in cols]
                self._cols = tuple(col for col in want if col in have)
                self.missing_cols = [col for col in want if col not in have]
        except sqlite3.Error:
            c.close()
            raise
        return c

    # ---- one poll ----
    def off(self) -> bool:
        return (self.root / OFF_NAME).exists()

    def poll(self) -> None:
        now = self.clock()
        t0 = time.monotonic()
        self.polls += 1
        c = None
        try:
            if self.off():
                if not self.was_off:
                    self.was_off = True
                    self._status_at = 0.0            # a switch is said in the status at once
                    for ev in list(self.active):
                        self._close(now, ev, "the collector was switched off", actual=True)
                    self._last_look = None
                    self._write(now, {"kind": "note", "note": "switched off: nothing is read until the OFF file is removed"})
            else:
                c = self._open()
                if self.was_off:                     # what arrived while off is never collected: the record resumes here
                    self.was_off = False
                    self._status_at = 0.0
                    top = int(c.execute("SELECT COALESCE(MAX(rowid), 0) FROM alert_events").fetchone()[0])
                    if self.cursor is not None and top > self.cursor:
                        n = c.execute("SELECT COUNT(*) FROM alert_events WHERE rowid>?", (self.cursor,)).fetchone()[0]
                        self._write(now, {"kind": "gap", "from_rowid": self.cursor + 1, "to_rowid": top, "alerts": int(n),
                                          "reason": MISSED})
                        self._move(top, now)
                    self._write(now, {"kind": "note", "note": "switched on again"})
                self._new_alerts(c, now)
                self._look(c, now)
                self._last_look = now
        except sqlite3.Error as exc:
            self.poll_errors += 1
            self._last_error = type(exc).__name__
            if self.poll_errors in (1, 10, 100) or self.poll_errors % 1000 == 0:
                log.warning("ops database not read (%s so far): %s", self.poll_errors, type(exc).__name__)
        finally:
            if c is not None:
                try:
                    c.close()
                except sqlite3.Error:
                    pass
            self.poll_ms.append((time.monotonic() - t0) * 1000.0)
            if len(self.poll_ms) > 600:
                del self.poll_ms[:300]
            if time.monotonic() - self._status_at >= STATUS_EVERY_S:
                self.write_status(now)

    def _new_alerts(self, c: sqlite3.Connection, now: datetime) -> None:
        if self.cursor is None:                      # the first start ever: the record begins here, nothing before it
            top = c.execute("SELECT COALESCE(MAX(rowid), 0) FROM alert_events").fetchone()[0]
            self._move(int(top), now)
            self._write(now, {"kind": "note", "note": "the record starts here: alerts handled before this moment are not in it",
                              "after_rowid": self.cursor})
            return
        rows = c.execute(_EVENTS, (self.cursor, MAX_NEW_PER_POLL)).fetchall()
        if not rows:
            return
        behind = c.execute("SELECT COUNT(*) FROM alert_events WHERE rowid>?", (self.cursor,)).fetchone()[0]
        if behind > MAX_CATCH_UP:                    # a long absence: one line for the stretch, never a replay of it
            top = c.execute("SELECT MAX(rowid) FROM alert_events").fetchone()[0]
            keep = c.execute("SELECT MIN(rowid) FROM alert_events WHERE rowid>? AND received_at>=?",
                             (self.cursor, _iso(now - timedelta(seconds=WATCH_S)))).fetchone()[0]
            upto = (int(keep) - 1) if keep is not None else int(top)
            if upto > self.cursor:
                n = c.execute("SELECT COUNT(*) FROM alert_events WHERE rowid>? AND rowid<=?", (self.cursor, upto)).fetchone()[0]
                self._write(now, {"kind": "gap", "from_rowid": self.cursor + 1, "to_rowid": upto, "alerts": int(n),
                                  "reason": MISSED})
                self._move(upto, now)
            rows = c.execute(_EVENTS, (self.cursor, MAX_NEW_PER_POLL)).fetchall()
        for r in rows:
            ev, received = event_id(r), _when(r["received_at"])
            posted = _when(r["posted_at"])
            age = (now - received).total_seconds() if received else None
            if ev in self.known:
                watch = None                         # already written (a stop between a line and its cursor): once only
            elif r["fade_id"] is None:
                watch = NO_ROW
            elif age is None or age > WATCH_S:
                watch = MISSED
            elif len(self.active) >= MAX_ACTIVE:
                watch = FULL
            else:
                watch = LATE if age > 3 * POLL_S + 2.0 else WATCHED
            if watch is not None:
                self.known.add(ev)
                self._write(now, {
                    "kind": "event", "event": ev, "symbol": r["symbol"], "alert_type": r["alert_type"],
                    "posted_at": r["posted_at"], "received_at": r["received_at"], "via": r["via"],
                    "recovered_at": r["recovered_at"], "intake_status": r["status"],
                    "intake_reason": (r["reason"] or None) and str(r["reason"])[:300], "row": r["fade_id"],
                    "receipt_delay_s": round((received - posted).total_seconds(), 1) if received and posted else None,
                    "seen_after_receipt_s": round(age, 2) if age is not None else None, "watch": watch})
                if watch in (WATCHED, LATE):
                    self.active[ev] = {"row": int(r["fade_id"]), "received": received, "seen": {}, "sources": set(),
                                       "first": True, "frozen": False, "added": now,
                                       "until": received + timedelta(seconds=WATCH_S)}
            self._move(r["rid"], now)

    def _look(self, c: sqlite3.Connection, now: datetime) -> None:
        if not self.active:
            return
        gap = (now - self._last_look).total_seconds() if self._last_look is not None else None
        if gap is not None and gap > LOOK_GAP_S:         # every watch the gap crossed, whatever became of its trade
            for ev, a in self.active.items():
                if a["added"] < now:
                    self._write(now, {"kind": "look_gap", "event": ev, "seconds": round(gap, 1),
                                      "after_receipt_s": round((now - a["received"]).total_seconds(), 2)})
        ids = sorted({a["row"] for a in self.active.values()})
        marks = ",".join("?" * len(ids))
        rows = {r["id"]: r for r in c.execute(
            f"SELECT id, {', '.join(self._cols)} FROM fade_trades WHERE id IN ({marks})", ids)}   # noqa: S608 - fixed names
        for ev, a in list(self.active.items()):
            r = rows.get(a["row"])
            if r is not None and r["status"] in OUTCOME_STATES:
                a["frozen"] = True                   # from here on the book's status and reason are never read again
            if r is not None:
                for source, cols in GROUPS.items():
                    if a["frozen"] and source == "book_decision":
                        continue
                    cur = {col: r[col] for col in cols if col in self._cols and r[col] is not None}
                    changed = sorted(col for col, v in cur.items() if a["seen"].get(col) != v)
                    if not changed:
                        continue
                    a["seen"].update(cur)
                    a["sources"].add(source)
                    sys_col = SYSTEM_AT.get(source)
                    self._write(now, {
                        "kind": "obs", "event": ev, "source": source, "changed": changed, "baseline": a["first"],
                        "after_receipt_s": round((now - a["received"]).total_seconds(), 2),
                        "system_at": cur.get(sys_col) if sys_col else None,
                        "values": {col: _value(col, v) for col, v in cur.items()}})
                a["first"] = False
            if now >= a["until"]:
                self._close(now, ev, "the watch window ended")

    def _close(self, now: datetime, ev: str, why: str, actual: bool = False) -> None:
        a = self.active.pop(ev)
        self._write(now, {"kind": "close", "event": ev, "why": why, "sources_seen": sorted(a["sources"]),
                          "never_seen": sorted(set(GROUPS) - a["sources"]),
                          "watched_s": round((now - a["received"]).total_seconds(), 1) if actual else WATCH_S})

    # ---- what it is doing ----
    def status(self, now: datetime | None = None) -> dict:
        now = now or self.clock()
        ms = sorted(self.poll_ms)
        ru = resource.getrusage(resource.RUSAGE_SELF)
        return {"rule": RULE, "state": "off" if self.off() else "on", "started_at": _iso(self.started_at),
                "updated_at": _iso(now), "cursor": self.cursor, "day": self.day, "today": dict(self.today),
                "active": len(self.active), "polls": self.polls, "poll_errors": self.poll_errors,
                "last_error": self._last_error or None, "lines_not_written": self.dropped,
                "stopped_writing": self.stopped_writing[1] if self.stopped_writing else None,
                "columns_not_in_the_database": self.missing_cols, "record_bytes": self.total_bytes,
                "poll_ms": {"median": round(ms[len(ms) // 2], 2), "max": round(ms[-1], 2)} if ms else None,
                "cpu_s": round(time.process_time(), 2), "max_rss_kb_or_bytes": ru.ru_maxrss,
                "vendor_requests": 0, "limits": {"active": MAX_ACTIVE, "day_bytes": DAY_BYTES, "total_bytes": TOTAL_BYTES,
                                                 "watch_s": WATCH_S, "poll_s": POLL_S}}

    def write_status(self, now: datetime | None = None) -> None:
        self._status_at = time.monotonic()
        try:
            self._save(STATUS_NAME, self.status(now))
        except OSError:
            log.exception("evidence status not written")


def run(collector: Collector | None = None, sleep=time.sleep, turns: int | None = None) -> None:
    """The process's loop: one poll every POLL_S. A poll that fails is counted and the next one runs."""
    c = collector or Collector()
    log.info("%s started; cursor %s; state %s", RULE, c.cursor, "off" if c.off() else "on")
    n = 0
    try:
        while turns is None or n < turns:
            t0 = time.monotonic()
            try:
                c.poll()
            except Exception:  # noqa: BLE001 - a record: one bad poll must never end the collector; logged, counted
                c.poll_errors += 1
                if c.poll_errors in (1, 10, 100) or c.poll_errors % 1000 == 0:
                    log.exception("evidence poll failed (%s so far)", c.poll_errors)
            n += 1
            sleep(max(0.05, POLL_S - (time.monotonic() - t0)))
    finally:
        c.write_status()


# ---- reading the record (derived, never stored) ----
def lines(root: Path = ROOT, day: str | None = None) -> list[dict]:
    out = []
    for p in sorted(Path(root).glob(f"obs.{day or '*'}.jsonl")):
        with open(p, "rb") as f:
            for raw in f:
                try:
                    out.append(json.loads(raw))
                except ValueError:
                    continue
    return out


def pack(record: list[dict], event: str, deadline: datetime) -> dict:
    """What the record shows was available for ``event`` at ``deadline``: per source, the newest observation first
    seen at or before it. Everything else is one list, "not available at the deadline": whether a source turned up
    later is itself information from after the deadline and is not given. ``usable``: False when the watch started
    late or a gap in looking fell at or before the deadline (the record may be missing what a look would have seen);
    both depend on the collector's uptime and never on what became of a trade."""
    head = next((x for x in record if x.get("kind") == "event" and x.get("event") == event), None)
    have: dict[str, dict] = {}
    gaps = []
    for x in record:
        if x.get("event") != event or x.get("kind") not in ("obs", "look_gap"):
            continue
        t = _when(x["at"])
        if t is None or t > deadline:
            continue
        if x["kind"] == "obs":
            have[x["source"]] = x
        else:
            gaps.append(x["seconds"])
    why = ([f"the watch is '{(head or {}).get('watch')}'"] if (head or {}).get("watch") != WATCHED else []) + \
          ([f"{len(gaps)} gap(s) in looking before the deadline (longest {max(gaps)} s)"] if gaps else [])
    return {"event": head, "deadline": _iso(deadline), "available": have,
            "not_available_at_the_deadline": sorted(set(GROUPS) - set(have)), "usable": not why, "not_usable_because": why}


def _median(v: list[float]) -> float | None:
    """The median of a SORTED list (2026-12-15: ``report`` gave the upper of the two middle values of an even count)."""
    n = len(v)
    return None if not n else v[n // 2] if n % 2 else (v[n // 2 - 1] + v[n // 2]) / 2


def report(record: list[dict], at_s: tuple[float, ...] = (20.0, 60.0, 120.0)) -> dict:
    """Coverage and timing of a stretch of the record: per source, how many watched alerts had it within N seconds of
    receipt (a value already on the row at the first look counts from that look), and the median seconds to it."""
    events = {x["event"]: x for x in record if x.get("kind") == "event"}
    watched = [e for e, x in events.items() if x.get("watch") in (WATCHED, LATE)]
    first: dict[str, dict[str, float]] = {s: {} for s in GROUPS}
    for x in record:
        if x.get("kind") == "obs" and x["event"] in events and x["event"] not in first[x["source"]]:
            first[x["source"]][x["event"]] = float(x["after_receipt_s"])
    by = {}
    for s, got in first.items():
        v = sorted(got[e] for e in watched if e in got)
        by[s] = {"alerts_with_it": len(v), "median_s": _median(v), "max_s": v[-1] if v else None,
                 **{f"within_{int(n)}s": sum(x <= n for x in v) for n in at_s}}
    reasons: dict[str, int] = {}
    for x in events.values():
        k = f"{x.get('intake_status')}: {(x.get('intake_reason') or '')[:48]}".rstrip(": ")
        reasons[k] = reasons.get(k, 0) + 1
    watch: dict[str, int] = {}
    for x in events.values():
        watch[x.get("watch")] = watch.get(x.get("watch"), 0) + 1
    seen = sorted(float(x["seen_after_receipt_s"]) for x in events.values() if x.get("seen_after_receipt_s") is not None
                  and x.get("watch") == WATCHED)
    cut = {x.get("event") for x in record if x.get("kind") == "close" and x.get("why") == CUT_SHORT}
    gapped = {x.get("event") for x in record if x.get("kind") == "look_gap"}
    return {"alerts": len(events), "watched": len(watched), "watches_cut_short": len(cut & set(watched)),
            "watches_with_a_gap_in_looking": len(gapped & set(watched)),
            "by_watch": watch, "by_intake": reasons, "sources": by,
            "gaps": [x for x in record if x.get("kind") == "gap"],
            "alert_seen_after_receipt_s": {"median": _median(seen), "max": seen[-1]} if seen else None}


def report_line(root: Path = ROOT, now: datetime | None = None, hours: float = 24.0) -> list[str]:
    """One line for the nightly report: the record's last ``hours`` counted from the files themselves (so a restart
    or a new UTC day loses nothing), and from the collector's status whether it is running. Nothing when the record
    does not exist here (a laptop, the tests)."""
    root, now = Path(root), now or utcnow()
    if not root.is_dir():
        return []
    try:
        s = json.loads((root / STATUS_NAME).read_text())
        updated = _when(s["updated_at"])
    except (OSError, ValueError, KeyError, TypeError):
        return ["⚠️ evidence record: no readable status (the collector has not run, or its status file is damaged)"]
    since, rec = now - timedelta(hours=hours), []
    for day in sorted({since.strftime("%Y-%m-%d"), now.strftime("%Y-%m-%d")}):
        rec += [x for x in lines(root, day) if (_when(x.get("at")) or since) >= since]
    ev = [x for x in rec if x.get("kind") == "event"]
    missed = sum(x.get("watch") == MISSED for x in ev) + sum(int(x.get("alerts") or 0) for x in rec if x.get("kind") == "gap")
    cut = sum(1 for x in rec if x.get("kind") == "close" and x.get("why") == CUT_SHORT)
    counts = (f"last {hours:.0f} h: {len(ev)} alerts, {sum(x.get('watch') in (WATCHED, LATE) for x in ev)} watched, "
              f"{sum(x.get('kind') == 'obs' for x in rec)} observations")
    gapped = len({x.get("event") for x in rec if x.get("kind") == "look_gap"})
    bad = ([f"{missed} not collected"] if missed else []) + ([f"{cut} watches cut short by a restart"] if cut else []) + \
          ([f"{gapped} watches with a gap in looking over {LOOK_GAP_S:.0f} s"] if gapped else []) + \
          ([f"{sum(x.get('watch') == FULL for x in ev)} not watched (at capacity)"] if any(x.get("watch") == FULL for x in ev) else []) + \
          ([f"writing stopped: {s['stopped_writing']}"] if s.get("stopped_writing") else []) + \
          ([f"{s['poll_errors']} failed reads since its start"] if s.get("poll_errors") else [])
    age = (now - updated).total_seconds() if updated else None
    if s.get("state") == "off":
        bad.insert(0, "OFF now (file reports/evidence/OFF): alerts are not collected")
    elif age is None or age > 300:
        bad.insert(0, f"the collector has not reported since {str(s.get('updated_at'))[:19]} UTC: alerts since then are not collected")
    return [("⚠️ " if bad else "") + "evidence record (record only; no model, no vendor request), " + counts
            + ("; " + "; ".join(bad) if bad else "")]
