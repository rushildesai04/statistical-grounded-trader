"""What the alert books do when the live market-data feed cannot be read (`feed-failure-v1`, 2026-12-10).

docs/findings/proposal_realtime_feed_shadow_2026-11-27.md, section 7 (owner 2026-11-27: "explicitly mark the position
unmonitored and its outcome uncertain. No silent fallback or claim of protection."), and owner 2026-12-10: "Block
new entries when required data is unavailable; mark affected open positions unmonitored and notify through the
existing failure path. Recovery must be explicit and tested, with no silent fallback." Also: "Refusing an
unauthorized SIP setting must not silently strand existing positions or stop unrelated monitoring. Separate failed
entry readiness from position-state reconciliation and failure notification."

Three things are kept apart:

1. ENTRY READINESS (``Health``). The feed is ``ok``, ``unavailable`` (it stopped answering) or ``refused`` (the
   configured feed may not be read at all: ``live_feed.LiveFeedError``). It is judged per PASS of a book, from the
   live requests that pass made: a pass whose live requests all failed is a failed pass, and FAILED_PASSES failed
   passes in a row make the feed unavailable (measure M9 of the trial: "no run of failed looks longer than two
   passes without the alarm having fired"). While it is not ``ok`` no new paper trade is opened.
2. POSITION-STATE RECONCILIATION (``Guard.step``). It runs every pass whatever the feed's state, on the database
   alone: an open paper position gets an UNMONITORED span when the feed stops (no exit check runs and none is
   simulated; no other feed is read), an alert whose registered entry minute ends while the feed is away is recorded
   as not entered for that reason, and the span is closed, with how long the book was blind, when the feed is back.
3. NOTIFICATION. One text when the feed stops and one when it is back, through the same sender the nightly failure
   texts use (``sgt.ops.sms.notify``), at most MAX_TEXTS a day; an audit line and a flag the nightly report reads.

RECOVERY IS EXPLICIT: the feed is ``ok`` again only after RECOVER_PASSES probes in a row have answered (one small
request of the configured feed per pass while it is away). A refused configuration never recovers by itself: it
needs the setting changed and a restart. Nothing here reads another feed, closes a position, or books a price.

The two thresholds are implementation choices of this version, named as that: they are not tuned on results and are
listed for the owner's approval in the proposal's section 12.
"""
from __future__ import annotations

import json
import logging
import threading
from datetime import datetime
from typing import Callable

from sgt.ops.store import OpsStore, iso, utcnow

log = logging.getLogger(__name__)
RULE = "feed-failure-v1 2026-12-10"
OK, UNAVAILABLE, REFUSED = "ok", "unavailable", "refused"
FAILED_PASSES = 2            # failed passes in a row before the feed is called unavailable (M9: within two passes)
RECOVER_PASSES = 2           # answered probes in a row before it is called back
MAX_TEXTS = 4                # feed texts an ET day (a flapping feed cannot flood the phone; the report still says all)
FLAG = "feed_state"          # JSON for the nightly report: {"state", "since", "why"}; "" when ok
LAST_FLAG = "feed_last_outage"
FAIL_HTTP = (401, 403, 429)  # and every 5xx: the feed did not serve the request (a 404 / 422 is about one symbol)
SKIP_REASON = "live feed unavailable at its entry: not entered (no other feed was read)"
TABLES = ("fade_trades", "long_trades")


class Health:
    """Entry readiness, judged per pass. Thread-safe: the short and the long book each call ``pass_done``."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self.state, self.since, self.why = OK, None, ""
        self._ok = self._bad = 0             # live requests since the last pass ended
        self._last_why = ""
        self._failed = self._good = 0        # consecutive failed passes / answered probes
        self.answered = False                # has any live request of this process been answered yet

    def note(self, ok: bool, why: str = "") -> None:
        """One live request's outcome (called by ``watched``)."""
        with self._lock:
            if ok:
                self._ok += 1
            else:
                self._bad += 1
                self._last_why = why[:80]

    def refuse(self, why: str, now: datetime) -> None:
        with self._lock:
            self.state, self.since, self.why = REFUSED, now, why[:300]

    def blocked(self) -> bool:
        return self.state != OK

    def pass_done(self, now: datetime) -> str | None:
        """Close one pass of a book. Returns "down" when this pass made the feed unavailable, else None."""
        with self._lock:
            ok, bad, self._ok, self._bad = self._ok, self._bad, 0, 0
            if self.state != OK:
                return None
            if bad and not ok:
                self._failed += 1
                if self._failed >= FAILED_PASSES:
                    self.state, self.since, self.why, self._good = UNAVAILABLE, now, self._last_why, 0
                    return "down"
            elif ok:
                self._failed = 0
            if ok:
                self.answered = True
            return None

    def probe_done(self, ok: bool, now: datetime) -> str | None:
        """One probe while unavailable. Returns "up" when this probe brought the feed back, else None."""
        with self._lock:
            self._ok = self._bad = 0                      # a probe is not a book's request
            if self.state != UNAVAILABLE:
                return None
            self._good = self._good + 1 if ok else 0
            if self._good >= RECOVER_PASSES:
                self.state, self._failed, self.answered = OK, 0, True
                return "up"
            return None


def watched(client, health: Health, feed: Callable[[], str]):
    """``client`` with every LIVE request's outcome noted on ``health``. A live request is a GET under /v2/stocks
    that names the configured live feed; the official-tape reads and the news reads are not live reads and are not
    counted. The request itself is passed through unchanged: nothing is retried and nothing is asked elsewhere."""
    class Watched:
        def __getattr__(self, name):
            return getattr(client, name)

        def get(self, path, *a, **kw):
            params = kw.get("params") or {}
            try:
                live = str(path).startswith("/v2/stocks") and params.get("feed") == feed()
            except ValueError:                             # a refused configuration: nothing is a live read
                live = False
            try:
                r = client.get(path, *a, **kw)
            except Exception as exc:
                if live:
                    health.note(False, type(exc).__name__)
                raise
            if live:
                code = getattr(r, "status_code", 0)
                bad = code in FAIL_HTTP or code >= 500
                health.note(not bad, f"HTTP {code}" if bad else "")
            return r
    return Watched()


def spans(v) -> list[dict]:
    """``unmonitored`` of a trade row read back: its list of spans ([] when absent or unreadable)."""
    try:
        d = json.loads(v) if isinstance(v, str) and v else {}
    except ValueError:
        return []
    got = d.get("spans") if isinstance(d, dict) else None
    return [s for s in got if isinstance(s, dict)] if isinstance(got, list) else []


def blind_minutes(v) -> float | None:
    """Total minutes a trade was unmonitored; None when it never was. An open span counts as not known yet (inf)."""
    got = spans(v)
    if not got:
        return None
    if any(s.get("to") is None for s in got):
        return float("inf")
    return round(sum(float(s.get("blind_s") or 0) for s in got) / 60.0, 1)


def _open_rows(c, table: str) -> list[dict]:
    return [dict(r) for r in c.execute(f"SELECT id, symbol, unmonitored FROM {table} WHERE status='open'")]  # noqa: S608


def mark(db: OpsStore, now: datetime, why: str) -> list[str]:
    """Open an UNMONITORED span on every open paper position that has none open. Returns the symbols marked."""
    out = []
    with db.tx() as c:
        for table in TABLES:
            for r in _open_rows(c, table):
                got = spans(r["unmonitored"])
                if any(s.get("to") is None for s in got):
                    continue
                got.append({"from": iso(now), "to": None, "why": why[:120]})
                c.execute(f"UPDATE {table} SET unmonitored=? WHERE id=? AND status='open'",  # noqa: S608
                          (json.dumps({"rule": RULE, "spans": got}), r["id"]))
                out.append(f"{r['symbol']} {'short' if table == 'fade_trades' else 'long'}")
    return out


def close_spans(db: OpsStore, now: datetime) -> list[str]:
    """Close every open span (the feed is back, or the position is no longer open): the row records how long the
    book was blind. Returns "SYMBOL N min" for each."""
    out = []
    with db.tx() as c:
        for table in TABLES:
            rows = [dict(r) for r in c.execute(f"SELECT id, symbol, unmonitored FROM {table} WHERE unmonitored LIKE "  # noqa: S608
                                               "'%\"to\": null%'")]
            for r in rows:
                got = spans(r["unmonitored"])
                for s in got:
                    if s.get("to") is None:
                        try:
                            blind = max(0.0, (now - datetime.fromisoformat(s["from"])).total_seconds())
                        except (KeyError, TypeError, ValueError):
                            blind = None
                        s["to"], s["blind_s"] = iso(now), None if blind is None else round(blind, 1)
                        out.append(f"{r['symbol']} " + ("?" if blind is None else f"{blind / 60:.0f} min"))
                c.execute(f"UPDATE {table} SET unmonitored=? WHERE id=?",  # noqa: S608
                          (json.dumps({"rule": RULE, "spans": got}), r["id"]))
    return out


class Guard:
    """Reconciliation and notification, once per pass of the SHORT book (the one loop that always runs).

    ``step`` returns True when the books must not run their feed-reading passes now. ``skip_entries(db, now)``
    records the alerts whose entry window ended while the feed was away (``fade.feed_skip``); ``probe()`` makes one
    small request of the configured feed and says whether it answered; ``send(text)`` is the failure texts' sender.
    Every database step is tried on its own: a failure of one is logged and never stops the others."""

    def __init__(self, db: OpsStore, health: Health, *, probe: Callable[[], bool], send: Callable[[str], object],
                 skip_entries: Callable[[OpsStore, datetime], object] | None = None,
                 heartbeat: Callable[[datetime], object] | None = None) -> None:
        self.db, self.health, self.probe, self.send = db, health, probe, send
        self.skip_entries, self.heartbeat = skip_entries, heartbeat
        self._told = None                                 # the state the owner was last told about
        self._stale = True                                # spans left open by an earlier process: closed on proof

    def _try(self, what: str, fn, *a):
        try:
            return fn(*a)
        except Exception:  # noqa: BLE001 - each step alone; the pass and the other steps go on
            log.exception("feed guard: %s failed", what)
            return None

    def _text(self, text: str, now: datetime) -> None:
        day = now.astimezone().date().isoformat()
        key = f"feed_texts:{day}"
        n = int(self._try("text count", self.db.flag, key) or 0)
        if n >= MAX_TEXTS:
            log.warning("feed guard: text not sent (the day's %s feed texts are used): %s", MAX_TEXTS, text[:80])
            return
        self._try("text count", self.db.set_flag, key, str(n + 1))
        self._try("text", self.send, text)

    def step(self, now: datetime | None = None) -> bool:
        now = now or utcnow()
        h = self.health
        turned = h.pass_done(now)
        if h.state == OK:
            # a span left open by an earlier process is closed only once THIS process has had a live request
            # answered: being started is not evidence that the feed is there
            if (self._stale and h.answered) or self._told is not None:
                back = self._try("closing spans", close_spans, self.db, now) or []
                if self._told is not None:
                    self._try("flag", self.db.set_flag, FLAG, "")
                    self._try("audit", lambda: self.db.audit("feed_back", at=iso(now), unmonitored=back))
                    self._text("[SGT] Live market data is answering again. Entries and exit checks have resumed."
                               + (" Unmonitored meanwhile, so their estimates are uncertain: " + ", ".join(back) + "."
                                  if back else " No paper position was open meanwhile."), now)
                self._stale, self._told = False, None
            return False
        # not ok: no entry is opened and no exit check runs; the database steps below read no feed
        if self.heartbeat is not None:
            self._try("heartbeat", self.heartbeat, now)       # the listener is alive: this is a feed alarm, not that one
        marked = self._try("marking", mark, self.db, now, f"{h.state}: {h.why}") or []
        if self.skip_entries is not None:
            self._try("entry skips", self.skip_entries, self.db, now)
        if self._told != h.state or turned:
            self._told = h.state
            since = iso(h.since or now)
            self._try("flag", self.db.set_flag, FLAG, json.dumps({"state": h.state, "since": since, "why": h.why}))
            self._try("flag", self.db.set_flag, LAST_FLAG, json.dumps({"state": h.state, "since": since, "why": h.why}))
            self._try("audit", lambda: self.db.audit("feed_down", state=h.state, since=since, why=h.why, marked=marked))
            head = ("the configured feed may not be read (the setting is refused)" if h.state == REFUSED else
                    f"the feed stopped answering ({h.why or 'no answer'})")
            self._text("[SGT] 🚨 Live market data unavailable: " + head + ". No new paper trade is opened. "
                       + ("Open and NOT monitored until it is back (no exit check, outcome uncertain): "
                          + ", ".join(marked) + ". " if marked else "No paper position is open. ")
                       + "No other feed is read in its place."
                       + (" It needs the setting changed and a restart." if h.state == REFUSED else ""), now)
        if h.state == UNAVAILABLE:
            ok = bool(self._try("probe", self.probe))
            if h.probe_done(ok, now) == "up":
                return self.step(now)                        # reconcile and tell in the same pass
        return True


def report_line(db: OpsStore, session: str) -> str | None:
    """For the nightly report: the feed's state now, and the day's positions that were unmonitored at any point."""
    try:
        state = json.loads(db.flag(FLAG) or "{}")
    except ValueError:
        state = {}
    with db.read() as c:
        rows = [(t, dict(r)) for t in TABLES for r in c.execute(
            f"SELECT symbol, unmonitored FROM {t} WHERE session=? AND unmonitored IS NOT NULL", (session,))]  # noqa: S608
    blind = []
    for t, r in rows:
        m = blind_minutes(r["unmonitored"])
        if m is not None:
            blind.append(f"{r['symbol']} {'short' if t == 'fade_trades' else 'long'} "
                         + ("still unmonitored" if m == float("inf") else f"{m:g} min"))
    if not state and not blind:
        return None
    head = (f"live market data {state.get('state')} since {str(state.get('since'))[11:16]} UTC "
            f"({state.get('why') or 'no reason recorded'}): no new paper trade is opened, no other feed is read"
            if state else "live market data answered at the last check")
    return (f"feed ({RULE.split()[0]}): {head}. Positions unmonitored today, estimates uncertain: "
            + (", ".join(blind) if blind else "none"))
