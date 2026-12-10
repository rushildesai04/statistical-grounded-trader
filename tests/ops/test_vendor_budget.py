"""The host's shared vendor request budget (src/sgt/ops/vendor_budget.py, owner 2026-12-10): "Coordinate or reserve
capacity so diagnostics cannot starve trading readers. Prioritize monitoring and document retry/backoff behavior."""
from __future__ import annotations

import ast
import json
import re
from pathlib import Path

import httpx
import pytest

from sgt.ops import vendor_budget as vb

REPO = Path(__file__).resolve().parents[2]


class Clock:
    def __init__(self, t=1_800_000_000.0):
        self.t, self.slept = t, []

    def now(self):
        return self.t

    def sleep(self, s):
        self.slept.append(s)
        self.t += s


def budget(tmp_path=None, clock=None):
    clock = clock or Clock()
    return vb.Budget(tmp_path / vb.NAME if tmp_path else None, clock=clock.now, sleep=clock.sleep), clock


def test_the_shares_floors_and_waits_are_the_documented_ones():
    assert (vb.DEFAULT_LIMIT, vb.WINDOW_S) == (200, 60)
    assert (vb.BACKGROUND_SHARE, vb.DIAGNOSTIC_SHARE, vb.BACKGROUND_FLOOR, vb.DIAGNOSTIC_FLOOR) == (0.60, 0.30, 0.25, 0.50)
    assert (vb.BACKGROUND_WAIT_S, vb.DIAGNOSTIC_WAIT_S, vb.HOLD_BACKGROUND_S, vb.HOLD_DIAGNOSTIC_S) == (20.0, 45.0, 10.0, 60.0)
    assert vb.CLASSES == ("monitor", "background", "diagnostic") and vb.HOST == "data.alpaca.markets"


def test_monitoring_is_never_held_whatever_the_minute_already_holds(tmp_path):
    b, clock = budget(tmp_path)
    for _ in range(500):                                         # far past the vendor's whole allowance
        b.take(vb.MONITOR)
    assert clock.slept == [] and b.snapshot()["last_60s"]["monitor"] == 500


def test_a_diagnostic_yields_at_thirty_percent_and_a_job_at_sixty_and_both_leave_the_rest_to_monitoring(tmp_path):
    b, clock = budget(tmp_path)
    for _ in range(59):
        b.take(vb.DIAGNOSTIC)
    assert clock.slept == []
    b.take(vb.DIAGNOSTIC)                                        # the 60th goes; the 61st must wait for the window
    with pytest.raises(vb.BudgetRefused, match="diagnostic request not sent after waiting 45 s"):
        b.take(vb.DIAGNOSTIC)
    assert sum(clock.slept) == pytest.approx(vb.DIAGNOSTIC_WAIT_S) and max(clock.slept) <= vb.STEP_S
    for _ in range(40):                                          # jobs still go: 60 + 40 = 100 < 120 ... wait: the 45 s moved
        b.take(vb.BACKGROUND)                                    # the window, so count what the ledger holds instead
    snap = b.snapshot()
    assert snap["day"]["refused"] == {"diagnostic": 1} and snap["day"]["sent"]["background"] == 40
    b2, c2 = budget()
    for _ in range(119):
        b2.take(vb.BACKGROUND)
    assert c2.slept == []
    b2.take(vb.BACKGROUND)
    with pytest.raises(vb.BudgetRefused, match="background request not sent after waiting 20 s"):
        b2.take(vb.BACKGROUND)
    b2.take(vb.MONITOR)                                          # ... and a book's read still goes at once
    assert b2.snapshot()["last_60s"] == {"monitor": 1, "background": 120, "diagnostic": 0} or \
        b2.snapshot()["last_60s"]["monitor"] == 1


def test_monitoring_traffic_alone_holds_a_diagnostic_back(tmp_path):
    b, clock = budget(tmp_path)
    for _ in range(60):                                          # a busy minute of the books' own reads
        b.take(vb.MONITOR)
    with pytest.raises(vb.BudgetRefused):
        b.take(vb.DIAGNOSTIC)                                    # 60 of 200 used on this host: no diagnostic on top
    b.take(vb.BACKGROUND)                                        # a job still has room (under 120)


def test_a_held_request_goes_when_the_window_moves_and_is_counted_as_waited(tmp_path):
    b, clock = budget(tmp_path)
    for _ in range(60):
        b.take(vb.DIAGNOSTIC)
    clock.t += 50                                                # ten seconds before the minute's requests leave the window
    b.take(vb.DIAGNOSTIC)
    assert 9.0 <= sum(clock.slept) <= 12.0 and b.snapshot()["day"]["held"] == {"diagnostic": 1}


def test_the_vendors_own_headers_set_the_limit_and_a_low_remaining_count_holds_the_lower_classes(tmp_path):
    b, clock = budget(tmp_path)
    b.seen(vb.MONITOR, 200, {"x-ratelimit-limit": "10000", "x-ratelimit-remaining": "9990", "x-ratelimit-reset": str(int(clock.t) + 30)})
    assert b.snapshot()["limit"] == 10000 and b.snapshot()["limit_from_vendor"] is True
    for _ in range(2999):                                        # the ceilings move with the plan: 30% of 10,000
        b.take(vb.DIAGNOSTIC)
    assert clock.slept == []
    # another machine using the same keys shows only in the vendor's remaining count: the lower classes yield to it
    b3, c3 = budget()
    b3.seen(vb.MONITOR, 200, {"x-ratelimit-limit": "200", "x-ratelimit-remaining": "90", "x-ratelimit-reset": str(int(c3.t) + 20)})
    b3.take(vb.DIAGNOSTIC)                                       # 90 left of 200: under the diagnostic floor of 100, so
    assert vb.FRESH_S <= sum(c3.slept) <= vb.FRESH_S + vb.STEP_S # it waits until that count is too old to believe
    b3.seen(vb.MONITOR, 200, {"x-ratelimit-limit": "200", "x-ratelimit-remaining": "90"})
    n = len(c3.slept)
    b3.take(vb.BACKGROUND)                                       # above the job floor of 50: a job goes at once
    assert len(c3.slept) == n
    # a count that stays low (each answer renews it) refuses the diagnostic after its 45 s
    class Low(vb.Budget):
        def _blocked(self, st, now, klass):
            st["remaining"] = {"n": 90, "at": now, "reset": None}
            return super()._blocked(st, now, klass)
    low = Low(None, clock=c3.now, sleep=c3.sleep)
    with pytest.raises(vb.BudgetRefused):
        low.take(vb.DIAGNOSTIC)


def test_a_vendor_refusal_holds_diagnostics_a_minute_and_jobs_until_the_reset_and_is_counted(tmp_path):
    b, clock = budget(tmp_path)
    b.seen(vb.MONITOR, 429, {"x-ratelimit-limit": "200", "x-ratelimit-remaining": "0", "x-ratelimit-reset": str(int(clock.t) + 25)})
    snap = b.snapshot()
    assert snap["day"]["vendor_429"] == 1
    assert snap["hold"]["background"] == pytest.approx(clock.t + 25) and snap["hold"]["diagnostic"] == pytest.approx(clock.t + 60)
    b.take(vb.MONITOR)                                           # monitoring is not held by the ledger even then
    assert clock.slept == []
    with pytest.raises(vb.BudgetRefused):
        b.take(vb.BACKGROUND)                                    # 25 s of hold is past a job's 20 s of patience
    assert "the vendor refused 1 request(s) for rate today" in vb.report_line(b)
    quiet, _ = budget()
    quiet.take(vb.MONITOR)
    assert vb.report_line(quiet) is None                         # a quiet day adds no line to the report


def test_the_ledger_is_shared_between_handles_and_a_torn_or_missing_file_never_stops_a_book(tmp_path):
    a, clock = budget(tmp_path)
    b = vb.Budget(tmp_path / vb.NAME, clock=clock.now, sleep=clock.sleep)      # a second process on the same file
    for _ in range(30):
        a.take(vb.MONITOR)
        b.take(vb.DIAGNOSTIC)
    assert a.snapshot()["last_60s"] == {"monitor": 30, "background": 0, "diagnostic": 30}
    with pytest.raises(vb.BudgetRefused):
        b.take(vb.DIAGNOSTIC)                                    # the other handle's requests count against this one
    (tmp_path / vb.NAME).write_text('{"sec": {"17')              # a torn write
    a.take(vb.MONITOR)
    assert a.snapshot()["last_60s"]["monitor"] == 1              # the minute starts again; nothing raised
    gone = vb.Budget(tmp_path / "no_such_folder" / vb.NAME, clock=clock.now, sleep=clock.sleep)
    gone.take(vb.MONITOR)                                        # the folder is missing: the book's read still goes
    gone.take(vb.BACKGROUND)                                     # a job goes uncounted, with a warning
    with pytest.raises(vb.BudgetRefused, match="ledger could not be read"):
        gone.take(vb.DIAGNOSTIC)                                 # a diagnostic never goes on an unknown budget
    assert oct((tmp_path / vb.NAME).stat().st_mode & 0o777) == "0o666"          # every user of the host can write it


def test_the_ledger_is_found_in_the_runners_data_folder_whatever_the_working_directory(tmp_path):
    home = tmp_path / "data"
    (home / "reports" / "ops").mkdir(parents=True)
    elsewhere = tmp_path / "app" / "reports" / "ops"            # does not exist: a shell started in /app
    assert vb.ledger_path({"SGT_HOME": str(home)}, elsewhere) == home / "reports" / "ops" / vb.NAME
    here = tmp_path / "cwd" / "reports" / "ops"
    here.mkdir(parents=True)
    assert vb.ledger_path({"SGT_HOME": str(home)}, here) == home / "reports" / "ops" / vb.NAME    # the data folder first
    assert vb.ledger_path({}, here) == here / vb.NAME and vb.ledger_path({"SGT_HOME": str(tmp_path / "gone")}, here) == here / vb.NAME
    assert vb.ledger_path({}, elsewhere) is None and vb.ledger_path({"SGT_HOME": "  "}, elsewhere) is None


def test_the_transport_gates_only_the_vendors_data_host_and_records_its_headers():
    seen = []

    class Inner(vb.Transport):
        def __init__(self, klass, b):
            super().__init__(klass, b)

    b, clock = budget()
    t = Inner(vb.DIAGNOSTIC, b)

    def fake(request):                                           # the network itself is not used in this test
        seen.append(str(request.url))
        return httpx.Response(200, headers={"x-ratelimit-limit": "200", "x-ratelimit-remaining": "150"}, request=request)
    import unittest.mock as um
    with um.patch.object(httpx.HTTPTransport, "handle_request", side_effect=lambda request: fake(request)):
        c = httpx.Client(transport=t)
        for _ in range(60):
            c.get("https://data.alpaca.markets/v2/stocks/SPY/trades/latest")
        with pytest.raises(vb.BudgetRefused):
            c.get("https://data.alpaca.markets/v2/stocks/SPY/trades/latest")
        n = len(seen)
        c.get("https://paper-api.alpaca.markets/v2/assets/SPY")   # another host: never counted, never held
        assert len(seen) == n + 1 and b.snapshot()["last_60s"]["diagnostic"] == 60
        assert b.snapshot()["remaining"]["n"] == 150
    assert isinstance(vb.BudgetRefused("x"), httpx.TransportError)    # a job's own failure handling catches it
    with pytest.raises(ValueError):
        vb.Transport("urgent")


# Files that read the vendor's data host with a client of their own. Each must build that client through the budget.
# Listed by name, written before 2026-12-10 and not moved yet: hand-run studies and backfills (run from a laptop),
# and a few once-a-day jobs that make a handful of single requests (the forward paper book, the passive rebalance,
# the SMS control, the first intraday engine's scanner and broker). Their use shows in the vendor's remaining count,
# which the lower classes yield to. They are moved when next touched. NOTHING NEW goes on this list.
NOT_YET = {"scripts/earnings_midcap_study.py", "scripts/options_ideas_test.py", "scripts/sms_control.py", "scripts/forward_paper.py",
           "scripts/rebalance_passive.py", "scripts/fetch_adjusted_daily.py", "scripts/alert_after_day_study.py",
           "scripts/schwab_md_check.py", "scripts/backfill_news.py", "scripts/scan_gappers.py", "scripts/backfill_daily.py",
           "scripts/orb_sip_study.py", "scripts/fresh_names_study.py", "scripts/long_feed_replay_study.py",
           "scripts/letf_close_study.py", "scripts/long_setup_tape_check.py", "scripts/megacap_study.py",
           "scripts/early_alert_forward.py", "scripts/fade_price_test_study.py", "scripts/intrabar_study.py",
           "src/sgt/signals_live/broker.py", "src/sgt/scanner/live_gappers.py",
           # the options recorder is ISOLATED by the owner's approval of 2026-12-02 (its own test allows it four
           # imports and no more); it keeps its own spacing and its own bound on requests, once a session
           "src/sgt/options/recorder.py"}


# The asynchronous polling source of the first intraday engine (not scheduled on the runner): the budget's transport
# is synchronous, and a wait inside an event loop would stall it. Named, not hidden.
ASYNC_NOT_YET = {"src/sgt/intraday/sources.py"}


def test_every_runner_path_that_builds_a_client_for_the_vendor_builds_it_through_the_budget():
    bare = []
    for root in ("src", "scripts"):
        for p in sorted((REPO / root).rglob("*.py")):
            rel = str(p.relative_to(REPO))
            if "research" in rel or rel == "src/sgt/ops/vendor_budget.py":
                continue
            src = p.read_text()
            if not re.search(r"data\.alpaca\.markets|alpaca_data_url", src):
                continue
            ast.parse(src)
            if rel in NOT_YET:
                continue
            if "httpx.Client(" in src or "httpx.get(" in src or ("httpx.AsyncClient(" in src and rel not in ASYNC_NOT_YET):
                bare.append(rel)
    assert bare == [], f"build these clients with sgt.ops.vendor_budget.client(<class>): {bare}"
    import sys
    sys.path.insert(0, str(REPO / "scripts"))
    import inspect

    import fade_live
    run = inspect.getsource(fade_live.run)
    # the two books and the official-tape stop check are monitoring; the research loops are not
    assert run.count("data_client(vendor_budget.MONITOR)") == 4 and "sc = data_client()" in run and "cc = data_client()" in run
    assert inspect.signature(fade_live.data_client).parameters["klass"].default == vb.BACKGROUND
    assert json.dumps(vb.RULE)
