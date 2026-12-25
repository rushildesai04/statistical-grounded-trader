"""scripts/long_paper.py: plan mode without an account, account verification, guards (2026-12-19, brief #70)."""
from __future__ import annotations

import asyncio
import importlib.util
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

import pytest

from sgt.ops import book_status, model_books
from sgt.ops.store import OpsStore

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location("long_paper_script", ROOT / "scripts" / "long_paper.py")
script = importlib.util.module_from_spec(spec)
sys.modules["long_paper_script"] = script
spec.loader.exec_module(script)

IN_SLOT = datetime(2026, 12, 21, 20, 53, tzinfo=timezone.utc)          # 15:53 ET, a session


@pytest.fixture
def paths(tmp_path, monkeypatch):
    d = tmp_path / "long_paper"
    for name, val in (("DIR", d), ("OFF", d / "OFF"), ("LEDGER_DB", d / "ledger.db"), ("PLAN_DB", d / "plan.db"),
                      ("STATE", d / "state.json")):
        monkeypatch.setattr(script, name, val)
    ops = OpsStore(tmp_path / "ops.db")
    monkeypatch.setattr(script, "OpsStore", lambda p=None: ops if p is None else OpsStore(p))
    monkeypatch.setattr(script, "utcnow", lambda: IN_SLOT)
    monkeypatch.setattr(script, "_marks", lambda syms: {s: 200.0 for s in syms})
    monkeypatch.delenv("SGT_SECRET_ALPACA_PILOT_KEY_ID", raising=False)
    monkeypatch.delenv("SGT_SECRET_ALPACA_PILOT_SECRET_KEY", raising=False)
    # the developer's keychain must never decide a test (a stored Webull key would reach the network)
    monkeypatch.setattr(script, "get_secret", lambda n, required=True: os.environ.get("SGT_SECRET_" + n.upper()))
    return d, ops


def _book(ops):
    with ops.tx() as c:
        c.execute("INSERT INTO book_orders(strategy, symbol, target, fill_session, source, status, created_at, label) "
                  "VALUES ('megacap_long','AAPL',0.0476,'2026-12-21','auto','scheduled','x','x')")
    model_books.record(ops, "megacap_long", IN_SLOT.date(), model_books.APPLIED, "t")


def test_refuses_root(monkeypatch):
    monkeypatch.setattr(script.os, "geteuid", lambda: 0)
    with pytest.raises(SystemExit):
        script.cmd_run()


def test_off_switch(paths):
    d, _ = paths
    d.mkdir()
    (d / "OFF").write_text("")
    assert script.cmd_run() == 0 and not (d / "state.json").exists()


def test_without_an_account_the_pass_plans_and_sends_nothing(paths, monkeypatch):
    d, ops = paths
    _book(ops)

    def boom(*a, **k):
        raise AssertionError("no broker may be built in plan mode")
    monkeypatch.setattr(script, "AlpacaBroker", boom)
    assert script.cmd_run() == 0
    st = json.loads((d / "state.json").read_text())
    assert st["mode"] == "plan" and "nothing is sent" in st["account"]
    assert st["orders"][0]["mode"] == "plan" and st["orders"][0]["broker_order_id"] is None
    assert (d / "plan.db").exists() and not (d / "ledger.db").exists()
    sec = book_status.long_paper_section(d.parent)
    assert sec["present"] and sec["mode"] == "plan" and sec["orders"][0]["symbol"] == "AAPL"
    assert script.cmd_run() == 0                                            # idempotent
    assert len(json.loads((d / "state.json").read_text())["orders"]) == 1


class _Resp:
    def __init__(self, body):
        self._b = body

    def json(self):
        return self._b


class _Acct:
    is_paper = paper = True
    _base_url = "https://paper-api.alpaca.markets"
    account_id = "x"

    def __init__(self, aid, status="ACTIVE", positions=()):
        self.aid, self.status, self.positions = aid, status, list(positions)

    async def _request(self, method, path, **k):
        return _Resp({"id": self.aid, "status": self.status} if path == "/v2/account" else self.positions)

    def _raise_for_status(self, resp, ctx):
        return None

    async def close(self):
        return None


def test_the_same_account_as_the_shared_one_is_not_verified(monkeypatch):
    monkeypatch.setattr(script, "AlpacaPaperVenue", lambda b: object())
    same = asyncio.run(script.account_check(own=_Acct("A"), shared=_Acct("A")))
    assert same["verified"] is False and "SAME account" in same["why"]
    ok = asyncio.run(script.account_check(own=_Acct("B"), shared=_Acct("A")))
    assert ok["verified"] is True and ok["different_account"] and ok["positions_in_account"] == 0
    assert "B" not in json.dumps(ok).replace("different", "")              # a fingerprint, never the id
    inactive = asyncio.run(script.account_check(own=_Acct("B", status="ONBOARDING"), shared=_Acct("A")))
    assert inactive["verified"] is False


def test_stored_keys_but_unverified_account_sends_nothing(paths, monkeypatch):
    d, ops = paths
    _book(ops)
    monkeypatch.setenv("SGT_SECRET_ALPACA_PILOT_KEY_ID", "k")
    monkeypatch.setenv("SGT_SECRET_ALPACA_PILOT_SECRET_KEY", "s")
    monkeypatch.setenv("SGT_SECRET_ALPACA_KEY_ID", "k")
    monkeypatch.setenv("SGT_SECRET_ALPACA_SECRET_KEY", "s")

    async def acct(broker):
        return {"id": "SAME", "status": "ACTIVE", "blocked": False}

    async def chk(**k):
        return {"verified": False, "why": "it is the SAME account as the 60/40 paper record's"}
    monkeypatch.setattr(script, "_account", acct)
    monkeypatch.setattr(script, "account_check", chk)
    d.mkdir(parents=True, exist_ok=True)
    (d / "venue").write_text("alpaca_paper\n")           # the default venue is IBKR since 2026-12-25
    assert script.cmd_run() == 0
    st = json.loads((d / "state.json").read_text())
    assert st["orders"] == [] and any("SAME account" in e for e in st["errors"]) and st["mode"] != "plan"


def test_section_degrades(tmp_path):
    assert book_status.long_paper_section(tmp_path) == {"present": False, "missing": "not running yet"}
    (tmp_path / "long_paper").mkdir()
    (tmp_path / "long_paper" / "state.json").write_text("[1]")
    assert book_status.long_paper_section(tmp_path) == {"present": False, "error": "could not be read"}


def test_the_nightly_check_is_silent_before_the_first_state_file_and_when_switched_off(tmp_path):
    from datetime import date

    from sgt.ops import digest
    ops = OpsStore(tmp_path / "ops.db")
    day = date(2026, 12, 21)
    assert digest.long_paper_needs(ops, day, root=tmp_path) == []
    d = tmp_path / "long_paper"
    d.mkdir()
    (d / "state.json").write_text(json.dumps({"passes": [], "reconcile": {"ok": False, "problems": ["AAPL: x"]}}))
    assert "disagree" in digest.long_paper_needs(ops, day, root=tmp_path)[0]
    model_books.record(ops, "megacap_long", day, model_books.APPLIED, "t")
    assert any("no close pass" in x for x in digest.long_paper_needs(ops, day, root=tmp_path))
    (d / "OFF").write_text("")
    assert digest.long_paper_needs(ops, day, root=tmp_path) == []


def test_the_default_venue_is_ibkr_and_with_no_connection_nothing_is_sent(paths, monkeypatch, capsys):
    """Owner 2026-12-25: IBKR is the default venue. It has no connection yet, so stored Alpaca keys change nothing:
    the pass stays in plan mode and never builds a broker."""
    d, ops = paths
    _book(ops)
    monkeypatch.setenv("SGT_SECRET_ALPACA_PILOT_KEY_ID", "k")
    monkeypatch.setenv("SGT_SECRET_ALPACA_PILOT_SECRET_KEY", "s")

    def boom(*a, **k):
        raise AssertionError("no broker may be built for a venue that has no connection")
    monkeypatch.setattr(script, "AlpacaBroker", boom)
    monkeypatch.setattr(script, "WebullClient", boom)
    assert script.cmd_run() == 0
    st = json.loads((d / "state.json").read_text())
    assert st["mode"] == "plan" and st["venue"] == "ibkr_paper" and not (d / "ledger_ibkr_paper.db").exists()
    assert script.main(["venue"]) == 0 and "ibkr_paper" in capsys.readouterr().out


class _Venue:
    """A broker stand-in for the switch check: its positions and working orders are what the test says."""
    account_id = "acct"

    def __init__(self, pos=None, working=None, fail=False):
        self.pos, self.working, self.fail, self.closed = pos or {}, working or [], fail, False

    async def signed_positions(self):
        if self.fail:
            raise OSError("connection lost")
        return dict(self.pos)

    async def working_orders(self):
        return list(self.working)

    async def close(self):
        self.closed = True


def _sent_ledger(d, name, status="canceled", shares=0):
    from sgt.pilot import long_paper as lp
    from sgt.pilot import venues
    db = OpsStore(venues.ledger_path(d, name))
    lp.init(db)
    with db.tx() as c:
        c.execute("INSERT INTO lp_orders(client_order_id, session, slot, symbol, side, qty, mark, limit_price, weight, "
                  "mode, status, intended_at, updated_at) VALUES ('lp:20261221:close:AAPL','2026-12-21','close','AAPL',"
                  "'BUY',5,200,201,0.05,'venue',?,'2026-12-21T20:55:00+00:00','2026-12-21T20:55:00+00:00')", (status,))
        if shares:
            c.execute("INSERT INTO lp_positions(symbol, qty, cost, updated_at) VALUES ('AAPL',?,200,'x')", (shares,))
    return db


def _with_venue(monkeypatch, venue, why="not reachable"):
    async def fake(db, name=None):
        return (venue, venue, None) if venue is not None else (None, None, why)
    monkeypatch.setattr(script, "_venue", fake)


def test_a_switch_is_refused_while_the_ledger_holds_an_order_and_allowed_once_the_broker_confirms(paths, monkeypatch, capsys):
    from sgt.pilot import venues
    d, ops = paths
    assert script.main(["venue", "webull_paper"]) == 0 and venues.chosen(d) == "webull_paper"   # never sent: free
    db = _sent_ledger(d, "webull_paper", status="working")
    _with_venue(monkeypatch, _Venue())
    assert script.main(["venue", "ibkr_paper"]) == 1 and venues.chosen(d) == "webull_paper"
    assert "NOT changed" in capsys.readouterr().out
    with db.tx() as c:
        c.execute("UPDATE lp_orders SET status='canceled'")
    assert script.main(["venue", "ibkr_paper"]) == 0 and venues.chosen(d) == "ibkr_paper"
    (d / "venue").write_text("somewhere_else\n")
    with pytest.raises(ValueError):
        venues.chosen(d)


@pytest.mark.parametrize("venue, said", [
    (_Venue(pos={"AAPL": 5}), "disagree"),                       # stale ledger: closed as canceled, the broker filled it
    (_Venue(working=["lp:20261221:close:AAPL"]), "working order"),   # closed here, still open at the broker
    (_Venue(fail=True), "cannot ask"),                           # the broker did not answer
    (None, "cannot ask"),                                        # the venue could not be opened at all
])
def test_a_stale_ledger_cannot_carry_a_switch_the_broker_is_asked(paths, monkeypatch, capsys, venue, said):
    """Owner brief #76: the ledger says nothing is held, the broker says otherwise (or cannot say). No switch."""
    from sgt.pilot import venues
    d, ops = paths
    (d).mkdir(parents=True, exist_ok=True)
    (d / "venue").write_text("webull_paper\n")
    _sent_ledger(d, "webull_paper")
    _with_venue(monkeypatch, venue)
    assert script.main(["venue", "ibkr_paper"]) == 1 and venues.chosen(d) == "webull_paper"
    assert said in capsys.readouterr().out
    with pytest.raises(venues.SwitchRefused):                    # and the guard itself, without the command around it
        venues.choose(d, "ibkr_paper")


def test_a_switch_and_a_pass_never_run_at_the_same_time(paths, monkeypatch, capsys):
    """Owner brief #76: replacing the file atomically is not enough; a pass that already read the old venue must
    finish before the venue can change, and a second pass skips instead of running beside the first."""
    from sgt.pilot import venues
    d, ops = paths
    monkeypatch.setattr(script, "LOCK_WAIT", 0.0)
    monkeypatch.setattr(venues.time, "sleep", lambda s: None)
    with venues.locked(d):                                       # a pass is running
        monkeypatch.setattr(venues.time, "monotonic", iter(range(0, 1000, 10)).__next__)
        assert script.main(["venue", "webull_paper"]) == 1 and venues.chosen(d) == "ibkr_paper"
        assert script.cmd_run() == 0 and script.cmd_state() == 0 and not (d / "state.json").exists()
    out = capsys.readouterr().out
    assert "NOT changed" in out and out.count("skipped") == 2
    monkeypatch.undo()
    with venues.locked(d):                                       # the lock is free again once the holder is done
        pass


def test_the_new_default_never_walks_away_from_an_alpaca_ledger_that_was_sent_orders(paths):
    from sgt.pilot import venues
    d, ops = paths
    assert venues.chosen(d) == "ibkr_paper"
    _sent_ledger(d, "alpaca_paper", status="filled", shares=5)
    assert venues.chosen(d) == "alpaca_paper" and venues.holding(venues.ledger_path(d, "alpaca_paper"))


def test_a_venue_that_was_sent_orders_and_lost_its_connection_is_not_plan_mode(paths, monkeypatch):
    """Owner brief #76: plan mode on purpose and a lost venue are different. With the keys gone, the venue's own
    ledger stays on the page with the error and what it holds; nothing is planned or sent behind it."""
    d, ops = paths
    _book(ops)
    d.mkdir(parents=True, exist_ok=True)
    (d / "venue").write_text("webull_paper\n")
    _sent_ledger(d, "webull_paper", status="filled", shares=5)
    assert script.cmd_run() == 0
    st = json.loads((d / "state.json").read_text())
    assert st["mode"] == "venue (not connected)" and st["venue"] == "webull_paper" and not (d / "plan.db").exists()
    assert any("not stored" in e and "AAPL: 5 shares" in e for e in st["errors"])
    assert [p["symbol"] for p in st["positions"]] == ["AAPL"] and st["last_pass"] is None


def test_ibkr_with_its_account_stored_but_no_gateway_sends_nothing_and_says_so(paths, monkeypatch):
    """2026-12-25: the IBKR venue exists. With the paper account id stored and no gateway answering, the pass is NOT
    a plan pass: nothing is sent, nothing is booked at a decision mark, and the state names the missing connection."""
    d, ops = paths
    _book(ops)
    monkeypatch.setenv("SGT_SECRET_IBKR_PAPER_ACCOUNT", "DU111")
    built = []

    class Down:
        def __init__(self, *a, **k):
            built.append((a, k))
            raise ConnectionError("no gateway")
    monkeypatch.setattr(script, "IBKRBroker", Down)
    assert script.cmd_run() == 0
    st = json.loads((d / "state.json").read_text())
    assert built and built[0][1] == {"paper": True}
    assert st["venue"] == "ibkr_paper" and st["mode"] != "plan" and st["orders"] == []
    assert any("ibkr paper venue not available" in e for e in st["errors"])
    assert "DU111" not in (d / "state.json").read_text()                  # the account id is never written out


def test_ibkr_refuses_a_gateway_that_answers_for_another_account(paths, monkeypatch):
    d, ops = paths
    _book(ops)
    monkeypatch.setenv("SGT_SECRET_IBKR_PAPER_ACCOUNT", "DU111")
    closed = []

    class V:
        account_id = "ibkr_paper"

        async def close(self):
            closed.append(1)

    async def opened(adapter, **k):
        return V()
    monkeypatch.setattr(script, "IBKRBroker", lambda *a, **k: object())
    monkeypatch.setattr(script.IBKRPaperVenue, "open", staticmethod(opened))
    db = OpsStore(d / "x.db")
    d.mkdir(parents=True, exist_ok=True)
    db.set_flag(script.VERIFIED, "someone-else")
    got = asyncio.run(script._ibkr_venue(db))
    assert got[:2] == (None, None) and "different account" in got[2] and closed == [1]
