"""scripts/long_paper.py: plan mode without an account, account verification, guards (2026-12-19, brief #70)."""
from __future__ import annotations

import asyncio
import importlib.util
import json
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


def test_the_venue_command_switches_and_refuses_while_shares_are_held(paths, monkeypatch, capsys):
    from sgt.pilot import long_paper as lp
    from sgt.pilot import venues
    d, ops = paths
    assert script.main(["venue", "webull_paper"]) == 0 and venues.chosen(d) == "webull_paper"
    db = OpsStore(venues.ledger_path(d, "webull_paper"))
    lp.init(db)
    with db.tx() as c:
        c.execute("INSERT INTO lp_orders(client_order_id, session, slot, symbol, side, qty, mark, limit_price, weight, "
                  "mode, status, intended_at, updated_at) VALUES ('lp:20261221:close:AAPL','2026-12-21','close','AAPL',"
                  "'BUY',5,200,201,0.05,'venue','working','2026-12-21T20:55:00+00:00','2026-12-21T20:55:00+00:00')")
    assert script.main(["venue", "ibkr_paper"]) == 1 and venues.chosen(d) == "webull_paper"
    assert "NOT changed" in capsys.readouterr().out
    with db.tx() as c:
        c.execute("UPDATE lp_orders SET status='canceled'")
    assert script.main(["venue", "ibkr_paper"]) == 0 and venues.chosen(d) == "ibkr_paper"
    (d / "venue").write_text("somewhere_else\n")
    try:
        venues.chosen(d)
        raise AssertionError("an unknown venue name was accepted")
    except ValueError:
        pass
