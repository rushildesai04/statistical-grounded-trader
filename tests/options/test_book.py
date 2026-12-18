"""The options-book ledger (sgt.options.book): deterministic ids make a repeated minute idempotent; a leg acts once;
state transitions are stored; the JSON report is written atomically; a root process is refused."""
from __future__ import annotations

import json

import pytest

from sgt.core import runas
from sgt.options import book as bk


def _book(tmp_path):
    return bk.Book(tmp_path / "options_book" / "book.db")


def _order_fields(status="not_opened", reason="no strike"):
    return {"event": "opt:tom_call:2027-01", "side": "buy", "contract": None, "qty": None, "status": status,
            "reason": reason, "decided_at": "2026-12-30T20:56:00Z", "request_at": None, "quote_at": None,
            "received_at": None, "execution_delay_s": None, "price": None, "fee": None, "underlying_bid": None,
            "underlying_ask": None, "bid_size": None, "ask_size": None, "delta": None, "updated_at": None}


def test_record_order_is_idempotent_and_counts_attempts(tmp_path):
    with _book(tmp_path) as b:
        oid = "opt:tom_call:2027-01:entry"
        b.record_order(oid, _order_fields(reason="no strike"))
        b.record_order(oid, _order_fields(reason="opened", status="open"))
        rows = b.orders()
        assert len(rows) == 1
        assert rows[0]["attempts"] == 2
        assert rows[0]["status"] == "open" and rows[0]["reason"] == "opened"


def test_execution_acts_once(tmp_path):
    with _book(tmp_path) as b:
        oid = "opt:tom_call:2027-01:entry"
        f = {"event": "opt:tom_call:2027-01", "side": "buy", "contract": "SPY   270115C00705000", "qty": 1,
             "price": 12.4, "fee": 0.65, "decided_at": None, "request_at": None, "quote_at": None, "received_at": None,
             "execution_delay_s": None, "underlying_bid": 719.95, "underlying_ask": 720.05, "bid_size": 25, "ask_size": 30}
        assert b.record_execution(oid, f) is True
        assert b.record_execution(oid, {**f, "price": 99.9}) is False       # a later minute does nothing
        ex = b.execution(oid)
        assert ex["price"] == 12.4 and ex["qty"] == 1


def test_position_lifecycle_and_marks(tmp_path):
    with _book(tmp_path) as b:
        b.open_the_position({"event": "opt:tom_call:2027-01", "contract": "C1", "underlying": "SPY", "type": "CALL",
                             "strike": 705.0, "expiration": "2027-01-15", "multiplier": 100.0, "qty": 1,
                             "entry_price": 12.4, "entry_at": "2026-12-30T20:56:00Z", "entry_fee": 0.65,
                             "premium_paid": 1240.0, "underlying_entry_ask": 720.05, "entry_session": "2026-12-30",
                             "exit_session": "2027-01-06", "status": "open", "days_to_expiration": 16})
        assert b.open_position()["contract"] == "C1"
        b.record_mark("opt:tom_call:2027-01", "2026-12-30", value=12.0, mid=12.2, quote_at="t", stale=False, day_label="entry")
        b.record_mark("opt:tom_call:2027-01", "2026-12-30", value=12.5, mid=12.6, quote_at="t2", stale=False, day_label="entry")
        assert len(b.marks()) == 1          # (event, session) is unique: one mark per session
        b.set_position_mark("opt:tom_call:2027-01", mark_bid=12.5, mark_mid=12.6, mark_at="t2", stale=False,
                            days_to_expiration=15, feed="schwab-chain")
        b.set_position_status("opt:tom_call:2027-01", "closed")
        assert b.open_position() is None


def test_write_json_atomic(tmp_path):
    p = tmp_path / "out" / "book.json"
    bk.write_json(p, {"a": 1, "b": [1, 2]})
    assert json.loads(p.read_text()) == {"a": 1, "b": [1, 2]}
    assert not list(p.parent.glob(".*.tmp"))


def test_root_is_refused(tmp_path, monkeypatch):
    def boom(path, euid=None):
        raise runas.WrongUser("refused: this process is root")
    monkeypatch.setattr(bk.runas, "check", boom)
    with pytest.raises(runas.WrongUser):
        bk.Book(tmp_path / "options_book" / "book.db")
