"""Displayed size against the execution model's orders (src/sgt/fast/exec_depth.py, `exec-depth-v1`; owner
2026-12-10): "report order quantity, available quantity, and unfilled uncertainty ... Do not invent liquidity beyond
the quote or rewrite the frozen ledger."""
from __future__ import annotations

import json

import pandas as pd
import pytest

from sgt.fast import exec_depth as ed
from sgt.fast.est_costs import LOCATE

T_IN, T_OUT = "2026-12-01 15:00:01+00:00", "2026-12-01 16:00:02+00:00"


def row(tid, book="short", entry=2.0, exit_px=1.8, net=0.095, reason="60 min", label="MODELED", session="2026-12-01",
        ref=2.0, **model):
    m = {"status": "ok", "entry_at": T_IN, "exit_at": T_OUT, "entry": entry, "exit": exit_px, "entry_how": "quote",
         "exit_how": "quote", "net": net, "reason": reason, **model}
    return {"book": book, "id": tid, "symbol": f"S{tid}", "session": session, "label": label, "flags": ["thin"],
            "model": m, "orig": {"est_entry": ref}}


def quotes(table):
    """``table``: {(symbol, instant): (bid, bid_size, ask, ask_size)}; anything else has no quote on record."""
    asked = []

    def quote(symbol, at):
        asked.append((symbol, at))
        got = table.get((symbol, str(at)))
        if got is None:
            return None
        return {"bid": got[0], "bid_size": got[1], "ask": got[2], "ask_size": got[3], "t": str(at)}
    quote.asked = asked
    return quote


def ledger(tmp_path, rows):
    p = tmp_path / "ledger.jsonl"
    p.write_text("".join(json.dumps(r) + "\n" for r in rows))
    return p


def test_an_order_larger_than_the_quote_is_filled_only_to_the_displayed_size_on_each_side():
    # $1,250 at a $2.00 reference = 625 shares. 400 displayed on the bid at the entry; 300 on the offer at the exit.
    q = quotes({("S1", T_IN): (2.0, 400, 2.02, 900), ("S1", T_OUT): (1.78, 5000, 1.8, 300)})
    r = ed.trade(row(1), 0.0125, q, 0.05)
    assert r["status"] == "read" and r["order_shares"] == 625.0 and r["order_usd"] == 1250.0
    assert r["entry_depth"] == {"status": "read", "px": 2.0, "displayed": 400.0, "quote_at": T_IN}     # a SELL meets the bid
    assert r["exit_depth"]["px"] == 1.8 and r["exit_depth"]["displayed"] == 300.0                     # a BUY meets the offer
    assert (r["filled_in"], r["entry_shortfall"], r["filled_out"], r["exit_shortfall"]) == (400.0, 225.0, 300.0, 100.0)
    assert r["entry_displayed_share"] == 0.64 and r["both_sides_share"] == 0.48
    # priced: only the 300 shares displayed on both sides, at the frozen model's own prices, less the locate on them
    assert r["priced_usd"] == pytest.approx(300 * (2.0 - 1.8) - LOCATE * 300 * 2.0)
    assert r["frozen_model_usd"] == pytest.approx(1250.0 * 0.095)
    assert [str(a) for _, a in q.asked] == [T_IN, T_OUT]                                             # the ledger's own instants


def test_a_long_takes_the_offer_in_and_the_bid_out_and_pays_no_locate():
    q = quotes({("S2", T_IN): (4.98, 50, 5.0, 60), ("S2", T_OUT): (5.2, 40, 5.22, 999)})
    r = ed.trade(row(2, book="long", entry=5.0, exit_px=5.2, net=0.04, ref=5.0), 0.005, q, 0.05)
    assert r["order_shares"] == 100.0 and (r["filled_in"], r["filled_out"], r["exit_shortfall"]) == (60.0, 40.0, 20.0)
    assert r["priced_usd"] == pytest.approx(40 * 0.2)


def test_nothing_beyond_the_quote_is_priced_and_every_missing_piece_is_a_status_never_a_number():
    full = quotes({("S3", T_IN): (2.0, 10_000, 2.02, 10_000), ("S3", T_OUT): (1.78, 10_000, 1.8, 10_000)})
    r = ed.trade(row(3), 0.0125, full, 0.05)
    assert (r["entry_shortfall"], r["exit_shortfall"], r["both_sides_share"]) == (0.0, 0.0, 1.0)     # never more than the order
    none = ed.trade(row(4), 0.0125, quotes({}), 0.05)
    assert none["status"] == "entry quote not read" and "priced_usd" not in none and "filled_in" not in none
    zero = ed.trade(row(5), 0.0125, quotes({("S5", T_IN): (2.0, 0, 2.02, 100), ("S5", T_OUT): (1.78, 100, 1.8, 100)}), 0.05)
    assert zero["filled_in"] == 0.0 and zero["entry_shortfall"] == 625.0 and zero["priced_usd"] == 0.0
    halted = ed.trade(row(6, exit_how="trade"), 0.0125, quotes({("S6", T_IN): (2.0, 700, 2.02, 100)}), 0.05)
    assert halted["status"] == "entry read; exit has no displayed size" and halted["filled_in"] == 625.0
    assert "not a quote fill (trade)" in halted["exit_depth"]["status"] and "priced_usd" not in halted
    assert ed.trade(row(7, status="no_data"), 0.0125, full, 0.05)["status"].startswith("the frozen model has no priced result")
    assert ed.trade(row(8, entry_how="trade"), 0.0125, full, 0.05)["status"].startswith("the frozen model's entry was not a quote fill")

    def broken(symbol, at):
        raise RuntimeError("vendor away")
    assert ed.trade(row(9), 0.0125, broken, 0.05)["entry_depth"]["status"] == "the entry quote could not be read (RuntimeError)"
    used = ed.trade(row(10), None, full, 0.05)                                                       # the row had no weight
    assert used["weight"] == 0.05 and used["weight_source"] == "default (row had none)" and used["order_shares"] == 2500.0


def test_the_reading_covers_the_registered_sample_only_and_never_touches_the_ledger(tmp_path):
    rows = [row(1), row(2, label="UNRESOLVED"), row(3, session="2026-11-20"), row(4, book="long", entry=5.0, exit_px=5.2, ref=5.0)]
    path = ledger(tmp_path, rows)
    before = path.read_bytes()
    q = quotes({("S1", T_IN): (2.0, 400, 2.02, 900), ("S1", T_OUT): (1.78, 5000, 1.8, 300),
                ("S4", T_IN): (4.98, 500, 5.0, 500), ("S4", T_OUT): (5.2, 500, 5.22, 500)})
    recs = ed.run(q, {("short", 1): 0.0125, ("long", 4): 0.005}, {"short": 0.05, "long": 0.05}, ledger=path)
    assert [(r["book"], r["id"]) for r in recs] == [("short", 1), ("long", 4)]     # counted trades from the review's start only
    assert path.read_bytes() == before                                             # the frozen ledger is not written
    out = tmp_path / "exec_model" / "depth_v1.jsonl"
    ed.write(recs, out)
    assert [json.loads(x)["v"] for x in out.read_text().splitlines()] == [ed.VERSION, ed.VERSION] and path.read_bytes() == before
    s = ed.summary(recs, "short")
    assert (s["trades"], s["entry_quote_read"], s["both_sides_read"]) == (1, 1, 1)
    assert s["order_usd"] == 1250 and s["entry_displayed_usd"] == 800 and s["orders_fully_displayed_at_entry"] == 0
    assert s["trades_with_exit_shortfall"] == 1 and s["exit_shortfall_usd"] == 180 and s["sizes_all_multiples_of_100"] is True
    text = ed.text(recs, "short")
    assert "a reading for review, not adopted" in text and "no price assigned" in text and "not a different price" in text
    assert ed.text([], "short") == "short: no counted trade in the ledger"
    assert pd.Timestamp(T_IN) == ed._ts(T_IN) and ed._ts("soon") is None
