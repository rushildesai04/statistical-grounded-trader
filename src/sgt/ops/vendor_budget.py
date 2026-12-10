"""The market-data vendor's request allowance, shared by every process on this host (`vendor-budget-v1`, 2026-12-10).

Owner 2026-12-10: "Enforce the aggregate request budget. One request per second in one tool is insufficient if
other processes share the same allowance. Coordinate or reserve capacity so diagnostics cannot starve trading
readers. Prioritize monitoring and document retry/backoff behavior."

The vendor counts requests per minute for the account's keys (its documentation: ``X-RateLimit-Limit`` "Request
limit per minute", ``X-RateLimit-Remaining``, ``X-RateLimit-Reset``; HTTP 429 "You hit the rate limit"; 200 a minute
on the plan on record). The listener's books, the scheduled jobs and every diagnostic use the same keys, so a burst
from any one of them is refused for all of them, and a refused live read is a failed look of an open position
(2026-12-10, 01:35 ET: an unpaced evaluator check passed the limit for under a minute, off-hours).

THREE CLASSES, by the client a request is sent on (``client(klass)`` / ``transport(klass)``):

- ``monitor``: the listener's two books (stop and exit checks, entry reads, the feed probe) and its official-tape stop
  check. NEVER held and never refused here: the request is counted and sent. Counting can never fail it either: if
  the shared ledger cannot be locked or read, the request goes and the miss is logged.
- ``background``: the listener's research loops and the scheduled jobs (settle, the execution model, charts, the
  pre-open check, the model books). Sent while this host's requests of the last 60 s are under BACKGROUND_SHARE of
  the limit and the vendor's own remaining count, when it was seen in the last FRESH_S, is above BACKGROUND_FLOOR.
- ``diagnostic``: evaluators, the trial capture, studies, checks run by hand. Sent while the last 60 s are under
  DIAGNOSTIC_SHARE of the limit and the vendor's remaining count is above DIAGNOSTIC_FLOOR.

So at least 40% of the allowance is never available to a job and 70% never to a diagnostic. The limit itself is
the vendor's header when one has been seen (a plan change moves every ceiling with it), else DEFAULT_LIMIT.

RETRY AND BACKOFF, all of it:
- ``monitor``: no wait and no retry here. A vendor refusal (429) is returned to the book as it is: its next pass is
  the retry, and ``feed_health`` counts the failed look (two failed passes stop entries and mark positions
  unmonitored). Nothing is asked of another feed.
- ``background``: a request over its ceiling waits, in steps of at most STEP_S, for the window to move; after
  BACKGROUND_WAIT_S it is refused with ``BudgetRefused`` (an ``httpx.TransportError``: the job's own failure
  handling sees a request that could not be made, never an empty answer).
- ``diagnostic``: the same with DIAGNOSTIC_WAIT_S.
- After ANY class sees a 429, the lower classes are held: ``background`` until the vendor's reset time (at least
  HOLD_BACKGROUND_S), ``diagnostic`` for HOLD_DIAGNOSTIC_S. A refused request is never re-sent by this module.

The ledger is one small JSON file under ``reports/ops`` guarded by ``flock``; it holds per-second counts of the last
minute by class, the vendor's last headers, the day's peak minute and the day's refusals. Where the folder does not
exist (a laptop, the test suite) the counts are kept in this process only. The vendor's remaining count also covers
what this ledger cannot see: a process on another machine using the same keys lowers it, and the lower classes
yield to it.

What this is not: a guarantee. The vendor's limit is the vendor's; a process that builds its own client without this
module is not held by it (its use still shows in the vendor's remaining count). The constants are implementation
choices of this version, set before any measurement of the ledger, and are not tuned on trading results.
"""
from __future__ import annotations

import fcntl
import json
import logging
import os
import threading
import time
from pathlib import Path
from typing import Callable

import httpx

log = logging.getLogger(__name__)
RULE = "vendor-budget-v1 2026-12-10"
HOST = "data.alpaca.markets"
MONITOR, BACKGROUND, DIAGNOSTIC = "monitor", "background", "diagnostic"
CLASSES = (MONITOR, BACKGROUND, DIAGNOSTIC)
DEFAULT_LIMIT = 200                       # requests a minute on the plan on record, until the vendor's header says
WINDOW_S = 60
BACKGROUND_SHARE, DIAGNOSTIC_SHARE = 0.60, 0.30       # of the limit: the host's last 60 s must be under this to send
BACKGROUND_FLOOR, DIAGNOSTIC_FLOOR = 0.25, 0.50       # of the limit: the vendor's remaining count must be above this
FRESH_S = 15.0                            # how long a seen "remaining" count is believed
STEP_S = 2.0
BACKGROUND_WAIT_S, DIAGNOSTIC_WAIT_S = 20.0, 45.0
HOLD_BACKGROUND_S, HOLD_DIAGNOSTIC_S = 10.0, 60.0
LOCK_TRIES, LOCK_GAP_S = 4, 0.001         # monitor: a few milliseconds for the lock, then the request goes uncounted
ROOT = Path("reports/ops")
NAME = "vendor_budget.json"


class BudgetRefused(httpx.TransportError):
    """A background or diagnostic request was not sent: the shared allowance is kept for monitoring."""


def _day(now: float) -> str:
    return time.strftime("%Y-%m-%d", time.gmtime(now))


class Budget:
    """The shared ledger. ``path`` None keeps the counts in this process only."""

    def __init__(self, path: Path | None, *, clock: Callable[[], float] = time.time,
                 sleep: Callable[[float], None] = time.sleep) -> None:
        self.path, self._clock, self._sleep = path, clock, sleep
        self._mem: dict = {}
        self._mu = threading.Lock()
        self._warned = 0.0

    # ---- the ledger ------------------------------------------------------------------------------------------------

    def _with(self, fn: Callable[[dict, float], object], *, patient: bool):
        """Run ``fn(state, now)`` on the ledger under its lock and store what it left. ``patient`` False (monitor):
        a few tries for the lock, then give up (returns None) rather than wait."""
        now = self._clock()
        if self.path is None:
            with self._mu:
                return fn(self._mem, now)
        fd = os.open(self.path, os.O_RDWR | os.O_CREAT, 0o666)
        try:
            try:
                os.fchmod(fd, 0o666)                       # the listener, the jobs and a root shell all write it
            except OSError:
                pass
            for i in range(LOCK_TRIES if not patient else 2000):
                try:
                    fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                    break
                except BlockingIOError:
                    if not patient and i == LOCK_TRIES - 1:
                        return None
                    time.sleep(LOCK_GAP_S)
            else:
                return None
            raw = os.read(fd, 200_000)
            try:
                st = json.loads(raw) if raw else {}
            except ValueError:
                st = {}                                    # a torn write: the minute's counts start again
            if not isinstance(st, dict):
                st = {}
            out = fn(st, now)
            data = json.dumps(st, separators=(",", ":")).encode()
            os.lseek(fd, 0, os.SEEK_SET)
            os.write(fd, data)
            os.ftruncate(fd, len(data))
            return out
        finally:
            os.close(fd)                                   # closing the descriptor frees the lock

    @staticmethod
    def _prune(st: dict, now: float) -> dict:
        sec = st.get("sec") if isinstance(st.get("sec"), dict) else {}
        keep = {}
        for k, v in sec.items():
            try:
                if now - WINDOW_S < int(k) <= now + 5 and isinstance(v, dict):
                    keep[k] = v
            except ValueError:
                continue
        st["sec"] = keep
        day = _day(now)
        if (st.get("day") or {}).get("date") != day:
            st["day"] = {"date": day, "peak": 0, "peak_at": None, "peak_by": {}, "sent": {}, "held": {}, "refused": {},
                         "vendor_429": 0}
        return keep

    @staticmethod
    def _totals(sec: dict) -> dict:
        out = {k: 0 for k in CLASSES}
        for v in sec.values():
            for k in CLASSES:
                out[k] += int(v.get(k) or 0)
        return out

    @staticmethod
    def limit_of(st: dict) -> int:
        v = st.get("limit")
        return int(v) if isinstance(v, int) and v > 0 else DEFAULT_LIMIT

    def _blocked(self, st: dict, now: float, klass: str) -> float:
        """0 when a request of ``klass`` may go now, else the seconds to wait before looking again."""
        if klass == MONITOR:
            return 0.0
        hold = float((st.get("hold") or {}).get(klass) or 0)
        if hold > now:
            return hold - now
        limit = self.limit_of(st)
        share, floor = ((BACKGROUND_SHARE, BACKGROUND_FLOOR) if klass == BACKGROUND else
                        (DIAGNOSTIC_SHARE, DIAGNOSTIC_FLOOR))
        sec = st.get("sec") or {}
        if sum(self._totals(sec).values()) >= share * limit:
            oldest = min((int(k) for k in sec), default=int(now))
            return max(0.5, oldest + WINDOW_S - now)
        rem = st.get("remaining") or {}
        if isinstance(rem.get("n"), int) and now - float(rem.get("at") or 0) <= FRESH_S and rem["n"] <= floor * limit:
            reset = float(rem.get("reset") or 0)
            return max(0.5, min(reset - now if reset > now else STEP_S, WINDOW_S))
        return 0.0

    def _count(self, st: dict, now: float, klass: str) -> None:
        sec = st["sec"]
        b = sec.setdefault(str(int(now)), {})
        b[klass] = int(b.get(klass) or 0) + 1
        tot = self._totals(sec)
        day = st["day"]
        day["sent"][klass] = int(day["sent"].get(klass) or 0) + 1
        if sum(tot.values()) > int(day.get("peak") or 0):
            day.update(peak=sum(tot.values()), peak_at=int(now), peak_by=tot)

    # ---- what a client calls ---------------------------------------------------------------------------------------

    def take(self, klass: str) -> None:
        """Before a request. ``monitor``: counted, never held, never raises. The others: wait as documented, then
        ``BudgetRefused``."""
        if klass == MONITOR:
            try:
                def go(st, now):
                    self._prune(st, now)
                    self._count(st, now, MONITOR)
                    return True
                if self._with(go, patient=False) is None:
                    self._warn("the ledger was busy: a monitoring request went uncounted")
            except Exception as exc:  # noqa: BLE001 - counting must never cost a book its look
                self._warn(f"the ledger could not be written ({type(exc).__name__}): a monitoring request went uncounted")
            return
        limit_s = BACKGROUND_WAIT_S if klass == BACKGROUND else DIAGNOSTIC_WAIT_S
        waited, held = 0.0, False
        while True:
            def go(st, now):
                self._prune(st, now)
                wait = self._blocked(st, now, klass)
                if wait <= 0:
                    self._count(st, now, klass)
                    if held:
                        st["day"]["held"][klass] = int(st["day"]["held"].get(klass) or 0) + 1
                    return 0.0
                if waited >= limit_s:
                    st["day"]["refused"][klass] = int(st["day"]["refused"].get(klass) or 0) + 1
                return wait
            try:
                wait = self._with(go, patient=True)
            except OSError as exc:
                if klass == DIAGNOSTIC:                    # fail closed: a diagnostic never goes on an unknown budget
                    raise BudgetRefused(f"vendor budget: the ledger could not be read ({type(exc).__name__}); "
                                        "a diagnostic request is not sent without it") from exc
                self._warn(f"the ledger could not be read ({type(exc).__name__}): a job's request went uncounted")
                return
            if wait is None:
                wait = STEP_S                              # the lock was never free: look again, inside the same bound
            if wait <= 0:
                return
            if waited >= limit_s:
                raise BudgetRefused(f"vendor budget: {klass} request not sent after waiting {waited:.0f} s (the shared "
                                    "allowance is kept for monitoring)")
            step = min(STEP_S, max(0.1, wait), max(0.1, limit_s - waited))
            self._sleep(step)
            waited, held = waited + step, True

    def seen(self, klass: str, status: int, headers) -> None:
        """After an answer: the vendor's own limit and remaining count, and a refusal (429) holds the lower classes."""
        def num(name: str):
            try:
                return int(float(headers.get(name)))
            except (TypeError, ValueError):
                return None
        limit, rem, reset = num("x-ratelimit-limit"), num("x-ratelimit-remaining"), num("x-ratelimit-reset")
        if limit is None and rem is None and status != 429:
            return

        def go(st, now):
            self._prune(st, now)
            if limit and limit > 0:
                st["limit"] = limit
            if rem is not None:
                st["remaining"] = {"n": rem, "at": now, "reset": reset}
            if status == 429:
                st["day"]["vendor_429"] = int(st["day"].get("vendor_429") or 0) + 1
                until = float(reset) if reset and now < reset <= now + WINDOW_S else now
                hold = st.setdefault("hold", {})
                hold[BACKGROUND] = max(float(hold.get(BACKGROUND) or 0), until, now + HOLD_BACKGROUND_S)
                hold[DIAGNOSTIC] = max(float(hold.get(DIAGNOSTIC) or 0), until, now + HOLD_DIAGNOSTIC_S)
            return True
        try:
            self._with(go, patient=klass != MONITOR)
        except Exception as exc:  # noqa: BLE001 - reading a header must never cost anybody their answer
            self._warn(f"the vendor's headers could not be recorded ({type(exc).__name__})")

    def snapshot(self) -> dict:
        """The ledger now (read under the lock, changed only by pruning): for the status command and the report."""
        def go(st, now):
            self._prune(st, now)
            return {"limit": self.limit_of(st), "limit_from_vendor": isinstance(st.get("limit"), int),
                    "last_60s": self._totals(st["sec"]), "remaining": st.get("remaining"), "hold": st.get("hold") or {},
                    "day": dict(st["day"]), "now": now}
        return self._with(go, patient=True) or {}

    def _warn(self, msg: str) -> None:
        now = time.monotonic()
        if now - self._warned > 60:
            self._warned = now
            log.warning("vendor budget: %s", msg)


_shared: Budget | None = None
_shared_mu = threading.Lock()


def ledger_path(env=None, cwd_root: Path = ROOT) -> Path | None:
    """Where the host's ledger is. The runner's data folder (``SGT_HOME``, set in the image for every process, a
    shell included) comes FIRST, so a check started from another working directory still shares the one ledger
    (found 2026-12-10: a diagnostic run from /app would have counted alone). Then ``reports/ops`` under the working
    directory. None where neither exists (a laptop, the test suite): counts are then kept in this process only."""
    home = str((os.environ if env is None else env).get("SGT_HOME") or "").strip()
    for root in ([Path(home) / "reports" / "ops"] if home else []) + [cwd_root]:
        if root.is_dir():
            return root / NAME
    return None


def shared() -> Budget:
    """This process's handle on the host's ledger (``ledger_path``)."""
    global _shared
    with _shared_mu:
        if _shared is None:
            _shared = Budget(ledger_path())
        return _shared


class Transport(httpx.HTTPTransport):
    """An ordinary transport whose requests to the vendor's data host pass the budget first. Requests to any other
    host are untouched."""

    def __init__(self, klass: str, budget: Budget | None = None, **kw) -> None:
        if klass not in CLASSES:
            raise ValueError(f"vendor budget class {klass!r}: use one of {CLASSES}")
        super().__init__(**kw)
        self.klass, self._budget = klass, budget

    def handle_request(self, request: httpx.Request) -> httpx.Response:
        if request.url.host != HOST:
            return super().handle_request(request)
        budget = self._budget or shared()
        budget.take(self.klass)
        response = super().handle_request(request)
        budget.seen(self.klass, response.status_code, response.headers)
        return response


def transport(klass: str) -> Transport:
    return Transport(klass)


def client(klass: str, **kw) -> httpx.Client:
    """``httpx.Client(**kw)`` whose vendor requests are counted, and held when ``klass`` must yield."""
    return httpx.Client(transport=Transport(klass), **kw)


def get(klass: str, url: str, **kw) -> httpx.Response:
    """One GET, as ``httpx.get``, through the budget (for code that makes single requests without a client)."""
    timeout = kw.pop("timeout", 20.0)
    with httpx.Client(transport=Transport(klass), timeout=timeout) as c:
        return c.get(url, **kw)


def report_line(budget: Budget | None = None) -> str | None:
    """For the nightly report, ONLY when something was held back, refused, or refused by the vendor today (UTC day
    of the ledger); None on a quiet day. The full figures: ``python scripts/vendor_budget.py``."""
    try:
        snap = (budget or shared()).snapshot()
    except Exception:  # noqa: BLE001 - a report line must never fail the report
        return None
    day = snap.get("day") or {}
    refused, n429 = day.get("refused") or {}, int(day.get("vendor_429") or 0)
    if not n429 and not sum(int(v or 0) for v in refused.values()):
        return None
    return (f"vendor requests ({RULE.split()[0]}; limit {snap.get('limit')} a minute): the vendor refused {n429} "
            f"request(s) for rate today; not sent, to keep the allowance for monitoring: "
            f"{int(refused.get(BACKGROUND) or 0)} job, {int(refused.get(DIAGNOSTIC) or 0)} diagnostic. Peak minute "
            f"{day.get('peak')} requests on this host. A refused monitoring read is a failed look (the feed line says "
            "what followed)")


def status_text(budget: Budget | None = None) -> str:
    snap = (budget or shared()).snapshot()
    day, rem = snap.get("day") or {}, snap.get("remaining") or {}
    lim = snap.get("limit")
    return "\n".join([
        f"vendor request budget ({RULE})",
        f"  limit: {lim} a minute ({'the vendor header' if snap.get('limit_from_vendor') else 'default: no header seen yet'})",
        f"  ceilings: background sends under {BACKGROUND_SHARE * lim:.0f} in the last 60 s, diagnostic under "
        f"{DIAGNOSTIC_SHARE * lim:.0f}; monitoring is never held",
        f"  last 60 s on this host: {snap.get('last_60s')}",
        f"  vendor's remaining count: {rem.get('n')} (seen {snap.get('now', 0) - float(rem.get('at') or 0):.0f} s ago)"
        if rem else "  vendor's remaining count: not seen yet",
        f"  today (UTC {day.get('date')}): sent {day.get('sent')}, waited then sent {day.get('held')}, not sent "
        f"{day.get('refused')}, vendor refusals (429) {day.get('vendor_429')}",
        f"  peak minute today: {day.get('peak')} requests {day.get('peak_by')}",
    ])
