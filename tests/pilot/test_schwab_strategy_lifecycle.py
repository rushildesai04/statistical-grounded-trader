"""Full turn-of-month (tom) strategy lifecycle through the REAL Pilot + book_real + the REAL
SchwabBroker, driven by an OFFLINE fake Schwab Trader API (tests/brokers/schwab_fake.py).

Schwab has no sandbox, so this is TESTED behaviour against a faithful double, never behaviour
verified at Schwab. It exercises the strategy end to end on the venue-specific adapter the real
pilot will use: owner approval (no auto-approve on a real venue), a limit entry, a partial then a
full fill, hold, the exit sell to flat, restart between submit and fill, an entry that expires
unfilled, a broker reject, the kill flag, the realized-loss stop, reconciliation, and the pilot
ledger's own-quantity cap that keeps an exit off the owner's own shares.
"""
from __future__ import annotations

import sys
import unicodedata
from datetime import datetime, timezone
from pathlib import Path

import pytest

# tests/brokers is not a package on the path by default; add it so the fake imports.
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "brokers"))

from schwab_fake import FakeSchwab, connected_broker       # noqa: E402

from sgt.core.interfaces import BrokerRejectedError        # noqa: E402
from sgt.ops import approvals                               # noqa: E402
from sgt.ops.store import OpsStore, iso                     # noqa: E402
from sgt.pilot import book_real, ledger                     # noqa: E402
from sgt.pilot.executor import Pilot                        # noqa: E402
from sgt.pilot.ledger import CapRefused                     # noqa: E402

UTC = timezone.utc
TRADE_HASH = "H-TRADE"
MARKS = {"SPY": 600.0, "IEF": 95.0}
ASK = datetime(2026, 11, 9, 15, 0, tzinfo=UTC)             # 10:00 ET
EXEC = datetime(2026, 11, 9, 20, 46, tzinfo=UTC)          # 15:46 ET (inside the close window)
ASK2 = datetime(2026, 11, 10, 15, 0, tzinfo=UTC)
EXEC2 = datetime(2026, 11, 10, 20, 46, tzinfo=UTC)
ENTRY_CID = "pilot:tom:20261109:SPY0"


def _norm(t: str) -> str:
    return unicodedata.normalize("NFKC", t)


class Env:
    def __init__(self, tmp_path: Path, *, trade_positions=None, trade_cash=50_000.0) -> None:
        self.db = OpsStore(tmp_path / "ops.db")
        self.fake = FakeSchwab(now=ASK)
        self.fake.add_account("98761234", TRADE_HASH, cash=trade_cash, positions=trade_positions)
        self.broker = connected_broker(self.fake, "1234")
        self.now = ASK
        # default adapter_lookup = the real Schwab idempotency ledger (crash-restart recovery)
        self.pilot = Pilot(self.db, self.broker, clock=lambda: self.now)
        self.texts: list[str] = []
        ledger.init(self.db)

    async def setup(self) -> None:
        await self.broker.connect()
        assert self.broker._account_hash == TRADE_HASH

    async def run(self, now: datetime, **kw):
        self.now = now
        self.fake.set_now(now)
        return await book_real.run(self.pilot, self.db, self.texts.append, lambda syms: dict(MARKS),
                                   now=now, strategies=("tom",), **kw)

    async def sync(self):
        return await self.pilot.sync()

    def approve(self, strategy: str = "tom", ok: bool = True) -> None:
        period = self.now.astimezone(approvals.ET).date().isoformat()
        row = approvals.latest(self.db, f"pilot:{strategy}", period)
        with self.db.tx() as c:
            c.execute("UPDATE approvals SET status=? WHERE id=?",
                      ("approved" if ok else "rejected", row["id"]))

    def schedule_tom(self, session: str, target: float) -> None:
        with self.db.tx() as c:
            c.execute("INSERT INTO book_orders(strategy, symbol, target, fill_session, source, status, "
                      "created_at) VALUES ('tom','SPY',?,?,'approved','scheduled',?)",
                      (target, session, iso(ASK)))

    def working_oids(self) -> list[str]:
        return [oid for oid, o in self.fake.orders.items() if o["status"] == "WORKING"]


@pytest.fixture
async def env(tmp_path):
    e = Env(tmp_path)
    await e.setup()
    try:
        yield e
    finally:
        await e.broker.close()


# --------------------------------------------------------------------------- full lifecycle
async def test_full_lifecycle_approval_partial_fill_hold_exit_flat(env):
    """Entry session -> owner approval required -> limit order -> partial fill -> filled -> hold ->
    exit session -> sell -> flat, all through the real adapter against the fake venue."""
    env.schedule_tom("2026-11-09", 1.0)
    assert await env.run(ASK) == ["tom: asked"]                       # approval REQUIRED on a real venue
    assert "REAL turn-of-month SPY" in _norm(env.texts[-1])
    assert approvals.latest(env.db, "pilot:tom", "2026-11-09")["status"] == "pending"

    # approved but before the close window: nothing sent
    env.approve("tom")
    assert await env.run(datetime(2026, 11, 9, 19, 0, tzinfo=UTC)) == []
    assert env.fake.posts == 0

    # in the close window: one limit BUY of 3 SPY ($2,000 sub-cap / $600, less headroom)
    out = await env.run(EXEC)
    assert out and env.fake.posts == 1
    oid = env.working_oids()[0]
    assert ledger.get(env.db, ENTRY_CID)["broker_order_id"] == oid

    # partial fill, then the rest: each applied once, position ends at 3
    env.fake.fill(oid, 1, 601.2)
    await env.sync()
    assert ledger.get(env.db, ENTRY_CID)["filled_qty"] == 1
    assert {p.symbol: p.qty for p in ledger.positions(env.db, "tom")} == {"SPY": 1}
    env.fake.fill(oid, 2, 601.2)
    await env.sync()
    assert ledger.get(env.db, ENTRY_CID)["status"] == "filled"
    assert {p.symbol: p.qty for p in ledger.positions(env.db, "tom")} == {"SPY": 3}
    assert env.fake.net(TRADE_HASH, "SPY") == 3                        # moved at the broker too

    # hold: next session, schedule still 1.0 -> no change, nothing sent
    posts = env.fake.posts
    assert await env.run(ASK2) == []
    assert env.fake.posts == posts

    # exit day: schedule goes to 0 -> a SELL goes out in the window with NO approval, then flat
    env.schedule_tom("2026-11-10", 0.0)
    out = await env.run(EXEC2)
    assert out and approvals.latest(env.db, "pilot:tom", "2026-11-10") is None   # exits need no approval
    sell_oid = env.working_oids()[0]
    assert env.fake.orders[sell_oid]["orderLegCollection"][0]["instruction"] == "SELL"
    env.fake.fill(sell_oid, 3, 598.8)
    await env.sync()
    assert ledger.positions(env.db, "tom") == []                      # flat
    assert env.fake.net(TRADE_HASH, "SPY") == 0
    assert await env.pilot.reconcile() == []


# --------------------------------------------------------------------------- restart between submit and fill
async def test_restart_between_submit_and_fill_no_second_order(env, tmp_path):
    env.schedule_tom("2026-11-09", 1.0)
    await env.run(ASK)
    env.approve("tom")
    await env.run(EXEC)
    oid = env.working_oids()[0]
    posts = env.fake.posts

    # a fresh Pilot + fresh adapter on the SAME ledgers (crash-restart)
    broker2 = connected_broker(env.fake, "1234")
    await broker2.connect()
    pilot2 = Pilot(env.db, broker2, clock=lambda: EXEC)
    env.fake.fill(oid, 3, 601.2)                                      # the order filled at the broker meanwhile
    cid2 = await pilot2.place(strategy="tom", decision="20261109", leg="SPY0", symbol="SPY", side="BUY",
                              qty=3, marks=MARKS, limit_price=ledger.get(env.db, ENTRY_CID)["limit_price"])
    assert cid2 == ENTRY_CID and env.fake.posts == posts             # NO second POST
    assert len(env.fake.orders) == 1
    await pilot2.sync()                                               # exposure follows broker state
    assert {p.symbol: p.qty for p in ledger.positions(env.db, "tom")} == {"SPY": 3}
    await broker2.close()


# --------------------------------------------------------------------------- entry expires unfilled
async def test_nonmarketable_entry_expires_budget_released_then_retries(env):
    env.schedule_tom("2026-11-09", 1.0)
    await env.run(ASK)
    env.approve("tom")
    await env.run(EXEC)
    oid = env.working_oids()[0]
    assert ledger.exposure(env.db, MARKS, "tom") > 0                  # budget held while working

    env.fake.expire(oid)                                             # DAY limit lapses at the close
    await env.sync()
    assert ledger.get(env.db, ENTRY_CID)["status"] == "expired"
    assert ledger.positions(env.db, "tom") == []
    assert ledger.exposure(env.db, MARKS, "tom") == 0                # budget released

    # next session: the schedule still wants SPY, so a fresh approval is asked (new period)
    env.schedule_tom("2026-11-10", 1.0)
    assert await env.run(ASK2) == ["tom: asked"]
    assert approvals.latest(env.db, "pilot:tom", "2026-11-10")["status"] == "pending"


# --------------------------------------------------------------------------- broker reject recorded
async def test_broker_reject_is_recorded_and_budget_released(env):
    env.fake.queue_post("reject", status=400, message="order not accepted")
    with pytest.raises(BrokerRejectedError):
        await env.pilot.place(strategy="tom", decision="d", leg="e", symbol="SPY", side="BUY", qty=1,
                              marks=MARKS, limit_price=601.2)
    assert ledger.get(env.db, "pilot:tom:d:e")["status"] == "rejected"
    assert ledger.exposure(env.db, MARKS) == 0
    assert env.fake.posts == 1 and not env.fake.orders


# --------------------------------------------------------------------------- kill flag
async def test_kill_flag_blocks_entry_allows_exit(env):
    buy = await env.pilot.place(strategy="tom", decision="k", leg="b", symbol="SPY", side="BUY", qty=3,
                                marks=MARKS, limit_price=601.2)
    env.fake.fill(env.working_oids()[0], 3, 601.2)
    await env.sync()
    assert {p.symbol: p.qty for p in ledger.positions(env.db, "tom")} == {"SPY": 3}

    ledger.kill(env.db)
    with pytest.raises(CapRefused, match="paused"):
        await env.pilot.place(strategy="tom", decision="k", leg="b2", symbol="SPY", side="BUY", qty=1,
                              marks=MARKS, limit_price=601.2)
    # the exit still goes out while the kill flag is set
    exit_cid = await env.pilot.place(strategy="tom", decision="k", leg="s", symbol="SPY", side="SELL",
                                     qty=3, marks=MARKS, limit_price=598.8)
    sell_oid = next(oid for oid, o in env.fake.orders.items()
                    if o["orderLegCollection"][0]["instruction"] == "SELL")
    env.fake.fill(sell_oid, 3, 598.8)
    await env.sync()
    assert ledger.get(env.db, exit_cid)["status"] == "filled"
    assert ledger.positions(env.db, "tom") == []
    assert buy == "pilot:tom:k:b"


# --------------------------------------------------------------------------- realized-loss stop
async def test_loss_stop_blocks_new_entries_but_exits_continue(env):
    # seed two filled tom orders: bought 3 @700, sold 3 @630 -> realized -$210 (over the $200 stop)
    with env.db.tx() as c:
        for cid, side, px in (("pilot:tom:20261001:SPY0", "BUY", 700.0),
                              ("pilot:tom:20261006:SPY0", "SELL", 630.0)):
            c.execute("INSERT INTO pilot_orders(client_order_id, strategy, symbol, side, qty, limit_price, "
                      "order_type, opening, status, filled_qty, avg_price, created_at, updated_at) VALUES "
                      "(?, 'tom', 'SPY', ?, 3, ?, 'limit', ?, 'filled', 3, ?, ?, ?)",
                      (cid, side, px, int(side == "BUY"), px, iso(ASK), iso(ASK)))
    assert ledger.realized(env.db, "tom") == -210.0

    env.schedule_tom("2026-11-09", 1.0)
    assert await env.run(ASK) == ["tom: loss limit reached, no entry"]
    assert await env.run(EXEC) == ["tom: loss limit reached, no entry"]
    stops = [t for t in env.texts if "stopped" in _norm(t)]
    assert len(stops) == 1 and "$210" in stops[0] and "$200" in stops[0] and "Exits continue" in stops[0]
    assert env.fake.posts == 0 and approvals.latest(env.db, "pilot:tom", "2026-11-09") is None

    # a position it still holds is still exited
    with env.db.tx() as c:
        c.execute("INSERT INTO pilot_positions VALUES ('tom','SPY',2,600,?)", (iso(ASK),))
    env.fake.accounts[TRADE_HASH]["positions"]["SPY"] = FakeSchwab._position("SPY", long=2, avg=600.0)
    env.schedule_tom("2026-11-10", 0.0)
    await env.run(EXEC2)
    sell_oid = next(oid for oid, o in env.fake.orders.items()
                    if o["orderLegCollection"][0]["instruction"] == "SELL")
    assert env.fake.orders[sell_oid]["orderLegCollection"][0]["quantity"] == 2


# --------------------------------------------------------------------------- reconcile
async def test_reconcile_reports_mismatch_and_tolerates_owner_positions(tmp_path):
    # mismatch: the pilot thinks it holds 3 SPY, the broker shows 0; AAPL (owner) is unrelated
    (tmp_path / "a").mkdir()
    (tmp_path / "b").mkdir()
    env = Env(tmp_path / "a", trade_positions={"AAPL": (100, 190.0)})
    await env.setup()
    try:
        with env.db.tx() as c:
            c.execute("INSERT INTO pilot_positions VALUES ('tom','SPY',3,600,?)", (iso(ASK),))
        problems = await env.pilot.reconcile()
        assert problems == ["SPY: pilot +3, Schwab +0"]
        assert env.db.flag(ledger.KILL_FLAG) == "1"
    finally:
        await env.broker.close()

    # clean: the broker now holds the pilot's 3 SPY plus the owner's AAPL -> no problem
    env2 = Env(tmp_path / "b", trade_positions={"SPY": (3, 600.0), "AAPL": (100, 190.0)})
    await env2.setup()
    try:
        with env2.db.tx() as c:
            c.execute("INSERT INTO pilot_positions VALUES ('tom','SPY',3,600,?)", (iso(ASK),))
        assert await env2.pilot.reconcile() == []                    # owner AAPL tolerated
        assert env2.db.flag(ledger.KILL_FLAG) != "1"
    finally:
        await env2.broker.close()


# --------------------------------------------------------------------------- ledger cap vs owner shares
async def test_exit_never_sells_the_owners_own_shares(tmp_path):
    """The broker account holds 10 SPY (3 the system bought + 7 the owner's own). The adapter alone
    caps a SELL at the broker long (10); the PILOT LEDGER caps it at the pilot's own 3, so an exit can
    never reach the owner's shares. Counterpart to tests/brokers/test_schwab_lifecycle.py."""
    env = Env(tmp_path, trade_positions={"SPY": (10, 600.0)})
    await env.setup()
    try:
        with env.db.tx() as c:
            c.execute("INSERT INTO pilot_positions VALUES ('tom','SPY',3,600,?)", (iso(ASK),))
        with pytest.raises(CapRefused, match="exceeds the pilot's own 3"):
            await env.pilot.place(strategy="tom", decision="x", leg="over", symbol="SPY", side="SELL",
                                  qty=10, marks=MARKS, limit_price=598.8)
        assert env.fake.posts == 0                                   # refused before any POST
        # selling only the pilot's own 3 is allowed and reaches the broker
        await env.pilot.place(strategy="tom", decision="x", leg="ok", symbol="SPY", side="SELL",
                              qty=3, marks=MARKS, limit_price=598.8)
        assert env.fake.posts == 1
    finally:
        await env.broker.close()


# --------------------------------------------------------------------------- the activation preview step
def _smoke():
    import importlib.util
    spec = importlib.util.spec_from_file_location(
        "schwab_smoke", Path(__file__).resolve().parents[2] / "scripts" / "schwab_smoke.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


async def test_preview_step_sends_the_first_order_body_and_places_nothing(env):
    smoke = _smoke()
    intent = smoke.preview_intent(env.broker.account_id, 95.0, EXEC)
    out = await env.broker.preview(intent)
    body = env.fake.last_preview_body
    assert body["orderType"] == "LIMIT" and body["duration"] == "DAY" and body["session"] == "NORMAL"
    assert body["price"] == 95.19 and body["orderLegCollection"][0] == {
        "instruction": "BUY", "quantity": 1, "instrument": {"symbol": "IEF", "assetType": "EQUITY"}}
    assert env.fake.posts == 0 and not env.fake.orders and ledger.open_orders(env.db) == []
    lines = smoke.preview_lines(out)
    assert "accepted the order body" in lines[0] and smoke.PREVIEW_CAVEAT in lines[0]


def test_preview_wording_never_reads_as_an_order():
    smoke = _smoke()
    refused = smoke.preview_lines({"http": 400, "available": True, "accepted": False, "detail": "bad price"})
    absent = smoke.preview_lines({"http": 404, "available": False, "accepted": None, "detail": ""})
    silent = smoke.preview_lines({"http": None, "available": None, "accepted": None, "detail": "HTTP 503"})
    assert "REFUSED" in refused[0] and "bad price" in refused[1]
    assert "does not offer" in absent[0] and "says nothing about the order" in absent[0]
    assert "No verdict" in silent[0]
    # brief #71 (2026-12-19): the answer never asserts that Schwab placed nothing; it says how that is confirmed
    assert all(smoke.PREVIEW_CAVEAT in block[0] for block in (refused, absent, silent))
    assert not any("Nothing was placed" in line for block in (refused, absent, silent) for line in block)


def test_preview_refuses_without_the_activation_switch_and_never_sets_it(monkeypatch, capsys):
    """Owner brief #71 (2026-12-19): an undocumented POST of an order body is treated as able to create an order."""
    import os
    smoke = _smoke()
    monkeypatch.delenv(smoke.runtime.ENV, raising=False)
    monkeypatch.setattr(smoke.runtime, "PilotHandle", lambda *_a, **_k: pytest.fail("must not connect"))
    monkeypatch.setattr(smoke, "OpsStore", lambda *_a, **_k: pytest.fail("must not open the store"))
    monkeypatch.setattr(sys, "argv", ["schwab_smoke.py", "--preview"])
    assert smoke.main() == 2
    assert "effect is unverified" in capsys.readouterr().err
    assert os.environ.get(smoke.runtime.ENV) is None


def test_preview_and_real_money_cannot_be_combined(monkeypatch, capsys):
    smoke = _smoke()
    monkeypatch.setattr(sys, "argv", ["schwab_smoke.py", "--preview", "--real-money"])
    monkeypatch.setattr(smoke.asyncio, "run", lambda *_a, **_k: pytest.fail("must not start"))
    assert smoke.main() == 2 and "choose one" in capsys.readouterr().err


def test_the_read_only_check_reads_plainly_and_can_only_get(monkeypatch, capsys):
    """2026-12-19 (owner brief #70): preparation that cannot create an order must not wait for activation. The check
    builds the body locally and goes through the connection layer's client, which refuses anything but a GET."""
    import importlib.util
    spec = importlib.util.spec_from_file_location(
        "schwab_smoke_check", Path(__file__).resolve().parents[2] / "scripts" / "schwab_smoke.py")
    smoke = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(smoke)
    from sgt.brokers import schwab_mapping as mapping
    from sgt.brokers.connect import core, schwab as conn

    body = mapping.order_body(smoke.preview_intent("not-sent", 95.0, EXEC), "NORMAL")
    lines = smoke.check_lines({"IEF": {"assetMainType": "EQUITY", "assetSubType": "ETF"}},
                              [{"label": "12", "type": "CASH", "positions": 0, "cash": 10.0, "closing_only": False,
                                "orders": 0}], body, 95.0)
    text = "\n".join(lines)
    assert "match" in text and "cash covers this 1-share order: no" in text and "10.0" not in text
    assert lines[-1] == "GET requests only. No order was created, previewed or changed."
    assert "MISMATCH" in "\n".join(smoke.check_lines({"IEF": {"assetMainType": "BOND"}}, [], body, 95.0))

    sent: list[tuple[str, str]] = []

    class Http:
        def __init__(self, base, **k):
            pass

        def get(self, path, headers=None, params=None):
            sent.append(("GET", path))
            if path.endswith("/quotes"):
                return 200, {"IEF": {"assetMainType": "EQUITY", "assetSubType": "ETF", "quote": {"lastPrice": 95.0}}}
            if path.endswith("accountNumbers"):
                return 200, [{"accountNumber": "000012", "hashValue": "HASH"}]
            if path.endswith("/orders"):
                return 200, []
            return 200, {"securitiesAccount": {"type": "CASH", "positions": [],
                                               "currentBalances": {"cashAvailableForTrading": 500.0}}}

        def close(self):
            pass
    real = core.ReadOnlyHttp
    monkeypatch.setattr(core, "ReadOnlyHttp", Http)
    monkeypatch.setattr(conn, "_token", lambda *a, **k: ("tok", ""))
    assert smoke.check() == 0
    out = capsys.readouterr().out
    assert {m for m, _ in sent} == {"GET"} and "HASH" not in out and "000012" not in out and "500" not in out
    assert "cash covers this 1-share order: yes" in out
    with pytest.raises(PermissionError):                       # the real client: a POST to an order path never leaves
        real("https://x.example").post_token("/trader/v1/accounts/H/orders", headers={})
