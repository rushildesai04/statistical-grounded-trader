"""scripts/pilot_paper.py: OFF / root guards, the state.json contract, and the lifecycle check driven against a
simulated paper exchange (no network). The check's cleanup must leave the ledger flat even when a case fails."""
from __future__ import annotations

import os
import sys
from datetime import datetime, timezone
from pathlib import Path

import pytest

from sgt.core.interfaces import BrokerRejectedError
from sgt.core.types import OrderAck, OrderStatus, Side
from sgt.ops.store import OpsStore
from sgt.pilot import ledger
from sgt.pilot.executor import Pilot

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
import pilot_paper  # noqa: E402

TS = datetime(2026, 12, 18, 15, 0, tzinfo=timezone.utc)
SPY_MARK = 600.0


class Exchange:
    """A tiny in-memory stand-in for the Alpaca paper exchange, shared across venue instances (restart case)."""

    def __init__(self, *, seed_spy=5, reject_subpenny=True, reject_suffix=None):
        self.mark = SPY_MARK
        self.orders: dict[str, dict] = {}            # broker id -> order
        self.positions: dict[str, int] = {"SPY": seed_spy}   # other holdings already in the shared account
        self._n = 0
        self.reject_subpenny = reject_subpenny
        self.reject_suffix = reject_suffix

    def find(self, cid):
        return next((o for o in self.orders.values() if o["cid"] == cid), None)


class SimPaperVenue:
    """Implements the executor.Broker protocol plus signed_positions / count_orders / lookup over an Exchange."""

    account_id = "sim-paper"

    def __init__(self, ex: Exchange):
        self.ex = ex

    async def submit(self, intent):
        ex = self.ex
        existing = ex.find(intent.client_order_id)
        if existing is not None:
            return self._ack(existing)                # idempotent on client_order_id
        cid, limit = intent.client_order_id, intent.limit_price
        if ex.reject_suffix and cid.endswith(ex.reject_suffix):
            raise BrokerRejectedError("simulated reject")
        if limit is not None and ex.reject_subpenny and round(limit, 2) != round(limit, 4):
            raise BrokerRejectedError("sub-penny limit rejected")
        ex._n += 1
        o = {"bid": f"sim-{ex._n}", "cid": cid, "symbol": intent.symbol, "side": intent.side.value,
             "qty": intent.qty, "cum": 0, "avg": None, "status": OrderStatus.WORKING}
        ex.orders[o["bid"]] = o
        is_buy = intent.side is Side.BUY
        marketable = limit is None or (limit >= ex.mark if is_buy else limit <= ex.mark)
        if marketable:
            o.update(cum=intent.qty, avg=limit if limit is not None else ex.mark, status=OrderStatus.FILLED)
            ex.positions[intent.symbol] = ex.positions.get(intent.symbol, 0) + (intent.qty if is_buy else -intent.qty)
        return self._ack(o)

    async def cancel(self, cid):
        o = self.ex.find(cid)
        if o and o["status"] is OrderStatus.WORKING:
            o["status"] = OrderStatus.CANCELED
        return OrderAck(cid, o["bid"] if o else "", OrderStatus.CANCELED, TS)

    async def order_snapshot(self, bid, cid):
        o = self.ex.orders[bid]
        return self._ack(o), o["cum"], o["avg"]

    async def order_snapshots(self):
        return {bid: (self._ack(o), o["cum"], o["avg"]) for bid, o in self.ex.orders.items()
                if o["cid"].startswith("pilot:")}

    async def signed_positions(self):
        return {s: q for s, q in self.ex.positions.items() if q}

    async def count_orders(self, cid):
        return sum(1 for o in self.ex.orders.values() if o["cid"] == cid)

    def lookup(self, cid):
        o = self.ex.find(cid)
        return (cid, o["bid"], {}) if o else None

    def _ack(self, o):
        side = Side.BUY if o["side"] == "buy" else Side.SELL
        return OrderAck(o["cid"], o["bid"], o["status"], TS, symbol=o["symbol"], side=side,
                        remaining_qty=o["qty"] - o["cum"])


class _DummyBroker:
    async def close(self):
        return None


@pytest.fixture
def paths(tmp_path, monkeypatch):
    """Point every pilot_paper path at a throwaway dir so tests never touch the real reports/ volume."""
    d = tmp_path / "pilot_paper"
    monkeypatch.setattr(pilot_paper, "DIR", d)
    monkeypatch.setattr(pilot_paper, "OFF", d / "OFF")
    monkeypatch.setattr(pilot_paper, "LEDGER_DB", d / "ledger.db")
    monkeypatch.setattr(pilot_paper, "CHECK_DB", d / "check.db")
    monkeypatch.setattr(pilot_paper, "STATE", d / "state.json")
    monkeypatch.setattr(pilot_paper, "CHECK_LATEST", d / "check_latest.json")
    return d


# --------------------------------------------------------------------------- guards
def test_refuse_root(monkeypatch):
    monkeypatch.setattr(os, "geteuid", lambda: 0, raising=False)
    with pytest.raises(SystemExit):
        pilot_paper._refuse_root()


def test_off_switch_does_nothing(paths, monkeypatch):
    paths.mkdir(parents=True)
    (paths / "OFF").write_text("")
    # a broker that would blow up if reached proves the OFF switch returns before any venue work
    monkeypatch.setattr(pilot_paper, "_new_broker", lambda: 1 / 0)
    assert pilot_paper.cmd_state() == 0
    assert pilot_paper.cmd_run() == 0
    assert pilot_paper.cmd_check() == 0
    assert not (paths / "state.json").exists()


# --------------------------------------------------------------------------- shared account
async def test_the_pass_names_what_the_account_holds_for_another_record(paths):
    """2026-12-18: the one paper account also carries the monthly 60/40 paper record. The rehearsal pass must not
    hold SPY there across its rebalance sessions, so it reports the symbols the account holds beyond its own ledger."""
    ledger_db = OpsStore(paths / "ledger.db")
    ledger.init(ledger_db)
    assert await pilot_paper._shared_holdings(SimPaperVenue(Exchange(seed_spy=78)), ledger_db) == ["SPY"]
    assert await pilot_paper._shared_holdings(SimPaperVenue(Exchange(seed_spy=0)), ledger_db) == []
    ledger.reserve(ledger_db, client_order_id="pilot:tom:x:b", strategy="tom", symbol="SPY", side="BUY", qty=2,
                   limit_price=600.0, marks={"SPY": 600.0})
    ledger.working(ledger_db, "pilot:tom:x:b", "sim-1")
    ledger.fill(ledger_db, "pilot:tom:x:b", 2, 600.0)
    assert await pilot_paper._shared_holdings(SimPaperVenue(Exchange(seed_spy=2)), ledger_db) == []   # only its own
    assert await pilot_paper._shared_holdings(SimPaperVenue(Exchange(seed_spy=80)), ledger_db) == ["SPY"]

    class Unreadable(SimPaperVenue):
        async def signed_positions(self):
            raise RuntimeError("broker down")
    assert await pilot_paper._shared_holdings(Unreadable(Exchange()), ledger_db) is None


def test_the_pass_sends_nothing_on_a_shared_account(paths, monkeypatch, tmp_path, capsys):
    ex = Exchange(seed_spy=78)
    monkeypatch.chdir(tmp_path)                               # OpsStore() = reports/ops/ops.db under the temp dir
    monkeypatch.setattr(pilot_paper, "_dedicated", lambda: True)   # the second guard: even with its own key pair
    monkeypatch.setattr(pilot_paper, "_new_broker", lambda: _DummyBroker())

    async def _fake_venue(broker):
        return SimPaperVenue(ex)
    monkeypatch.setattr(pilot_paper, "_venue_or_none", _fake_venue)
    monkeypatch.setattr(pilot_paper.pilot_runtime, "iex_marks", lambda syms: {"SPY": 600.0})

    async def boom(*a, **k):
        raise AssertionError("book_real.run must not be reached on a shared account")
    monkeypatch.setattr(pilot_paper.book_real, "run", boom)
    assert pilot_paper.cmd_run() == 0
    assert "holds SPY for another record" in capsys.readouterr().out
    assert ex.orders == {} and ex.positions == {"SPY": 78}


# --------------------------------------------------------------------------- state.json contract
async def test_state_json_matches_the_contract(paths, monkeypatch):
    monkeypatch.setattr(pilot_paper.pilot_runtime, "iex_marks", lambda syms: {"SPY": 600.0})
    ledger_db = OpsStore(paths / "ledger.db")
    ledger.init(ledger_db)
    ledger.reserve(ledger_db, client_order_id="pilot:tom:x:b", strategy="tom", symbol="SPY", side="BUY", qty=1,
                   limit_price=600.0, marks={"SPY": 600.0})
    ledger.working(ledger_db, "pilot:tom:x:b", "sim-1")
    ledger.fill(ledger_db, "pilot:tom:x:b", 1, 600.0)
    venue = SimPaperVenue(Exchange(seed_spy=5))
    payload = await pilot_paper._build_state(ledger_db, venue)

    assert set(payload) == {"rule", "generated_at", "venue", "account", "strategy", "cap", "positions", "orders",
                            "reconcile", "check", "kill", "limitations", "errors"}
    assert payload["rule"] == "pilot-paper-v1 2026-12-18"
    assert payload["venue"] == "alpaca paper" and payload["strategy"] == "tom"
    assert payload["cap"] == 2000.0 and payload["kill"] is False and payload["check"] is None
    assert payload["limitations"] == pilot_paper.LIMITATIONS and payload["errors"] == []
    assert set(payload["positions"][0]) == {"symbol", "qty", "cost", "mark", "value"}
    assert set(payload["orders"][0]) == {"client_order_id", "symbol", "side", "qty", "limit_price", "status",
                                         "filled_qty", "avg_price", "created_at", "updated_at", "reason"}
    assert set(payload["reconcile"]) == {"at", "ok", "problems"}
    assert payload["reconcile"]["ok"] is True                 # broker SPY 5 >= pilot 1

    # atomic write round-trips and the file holds exactly the payload (the site reads this file)
    import json
    pilot_paper._atomic_write_json(paths / "state.json", payload)
    assert json.loads((paths / "state.json").read_text()) == json.loads(json.dumps(payload, default=str))


async def test_state_reconcile_fails_closed_without_a_broker(paths, monkeypatch):
    monkeypatch.setattr(pilot_paper.pilot_runtime, "iex_marks", lambda syms: {"SPY": 600.0})
    ledger_db = OpsStore(paths / "ledger.db")
    payload = await pilot_paper._build_state(ledger_db, None)
    assert payload["reconcile"]["ok"] is False and payload["reconcile"]["problems"] == ["broker not connected"]


# --------------------------------------------------------------------------- the lifecycle check
async def test_check_runs_the_lifecycle_and_ends_flat(paths, monkeypatch):
    ex = Exchange(seed_spy=5)
    venue = SimPaperVenue(ex)
    monkeypatch.setattr(pilot_paper, "_new_broker", lambda: _DummyBroker())

    async def _fake_venue(broker):
        return SimPaperVenue(ex)                              # restart venue shares the same exchange state
    monkeypatch.setattr(pilot_paper, "_venue_or_none", _fake_venue)

    check_db = OpsStore(paths / "check.db")
    pilot = Pilot(check_db, venue, adapter_lookup=venue.lookup, venue_name="alpaca paper")
    result = await pilot_paper._check(pilot, venue, check_db, {"SPY": 600.0})
    names = {c["name"]: c["ok"] for c in result["cases"]}
    assert result["total"] == 8 and result["passed"] == 8 and names["kill_flag"] is True
    assert result["flat"] is True and ledger.positions(check_db) == []
    assert ex.positions.get("SPY", 0) == 5                    # broker SPY net back to the start


async def test_check_cleanup_leaves_ledger_flat_when_a_case_fails(paths, monkeypatch):
    # The exit of the kill-flag case is refused at the broker: that case fails and its share must be flattened.
    ex = Exchange(seed_spy=5, reject_suffix=":c8s")
    venue = SimPaperVenue(ex)
    monkeypatch.setattr(pilot_paper, "_new_broker", lambda: _DummyBroker())

    async def _fake_venue(broker):
        return SimPaperVenue(ex)                              # restart venue shares the same exchange state
    monkeypatch.setattr(pilot_paper, "_venue_or_none", _fake_venue)

    check_db = OpsStore(paths / "check.db")
    pilot = Pilot(check_db, venue, adapter_lookup=venue.lookup, venue_name="alpaca paper")
    result = await pilot_paper._check(pilot, venue, check_db, {"SPY": 600.0})
    names = {c["name"]: c["ok"] for c in result["cases"]}
    assert names["kill_flag"] is False and result["passed"] == 7
    assert result["flat"] is True and result["remaining"] == [] and ledger.positions(check_db) == []
    assert ex.positions.get("SPY", 0) == 5                    # cleanup sold the leftover share; net back to start


# --------------------------------------------------------------------------- a paper account of its own (brief #69)
def _no_venue(monkeypatch):
    monkeypatch.setattr(pilot_paper, "_new_broker", lambda: 1 / 0)          # reaching the broker at all is the failure

    async def never(*a, **k):
        raise AssertionError("no venue call is allowed")
    monkeypatch.setattr(pilot_paper, "_venue_or_none", never)


def test_the_check_and_the_pass_send_nothing_without_a_paper_account_of_their_own(paths, monkeypatch, tmp_path, capsys):
    """Owner brief 2026-12-18 #69: "do not repeat trades in a shared account merely to demonstrate progress"."""
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(pilot_paper, "get_secret", lambda name, required=True: None)
    _no_venue(monkeypatch)
    assert pilot_paper._dedicated() is False
    assert pilot_paper.cmd_check() == 0 and pilot_paper.cmd_run() == 0
    out = capsys.readouterr().out
    assert out.count(pilot_paper.NO_OWN_ACCOUNT) == 2 and "alpaca_pilot_key_id" in out
    assert not (paths / "check_latest.json").exists()


def test_one_stored_name_of_the_pair_is_not_an_account(monkeypatch):
    monkeypatch.setattr(pilot_paper, "get_secret", lambda name, required=True: "k" if name == "alpaca_pilot_key_id" else None)
    assert pilot_paper._dedicated() is False
    monkeypatch.setattr(pilot_paper, "get_secret", lambda name, required=True: "k")
    assert pilot_paper._dedicated() is True


def test_with_its_own_key_pair_the_rehearsal_builds_the_broker_on_that_pair_and_never_on_the_shared_one(monkeypatch):
    seen = []

    class Recorder:
        def __init__(self, account_id, paper, key_names=None):
            seen.append((account_id, paper, key_names))
    monkeypatch.setattr(pilot_paper, "AlpacaBroker", Recorder)
    monkeypatch.setattr(pilot_paper, "_dedicated", lambda: True)
    pilot_paper._new_broker()
    monkeypatch.setattr(pilot_paper, "_dedicated", lambda: False)
    pilot_paper._new_broker()
    assert seen == [("alpaca_paper_pilot", True, pilot_paper.DEDICATED_KEYS), ("alpaca_paper", True, None)]


async def test_the_state_file_says_which_paper_account_it_read(paths, monkeypatch):
    ledger_db = OpsStore(paths / "ledger.db")
    ledger.init(ledger_db)
    monkeypatch.setattr(pilot_paper, "_dedicated", lambda: False)
    shared = await pilot_paper._build_state(ledger_db, None)
    assert "60/40 paper record shares" in shared["account"] and "no order is sent" in shared["account"]
    monkeypatch.setattr(pilot_paper, "_dedicated", lambda: True)
    assert (await pilot_paper._build_state(ledger_db, None))["account"] == "a paper account of the rehearsal's own"
    assert any("TESTED against a simulated broker, not observed" in x for x in shared["limitations"])
