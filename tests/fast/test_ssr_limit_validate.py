"""scripts/ssr_limit.py validate: the mechanics-only validation of variant short-ssr-limit-v1 over a stored raw file."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
import ssr_limit as job  # noqa: E402

T = pd.Timestamp("2026-11-04T16:31:00Z")


def quote(at, bid=2.00, ask=2.05):
    return {"t": at.isoformat(), "bp": bid, "bs": 5, "ap": ask, "as": 3}


def trade(after_s, px, size=100, conds=("@",), tape="C"):
    return {"t": (T + pd.Timedelta(seconds=1 + after_s)).isoformat(), "p": px, "s": size, "c": list(conds), "z": tape}


def ev(symbol="AAA", session="2026-11-04", decided=T, trades=None, quotes=None, **more):
    q = {"1.0": quote(decided), "5.0": quote(decided + pd.Timedelta(seconds=4))} if quotes is None else quotes
    return {"symbol": symbol, "session": session, "decided_at": decided.isoformat(), "flags": ["ssr"],
            "quotes": q, "trades": [] if trades is None else trades, "trades_error": None, **more}


def doc(*events):
    return {"fetched_at": "2026-11-30T21:30:00+00:00", "events": list(events)}


def test_validation_reports_the_four_checks_and_no_result():
    d = doc(ev(trades=[trade(5, 2.06, 3000), trade(6, 2.06, 50, ("@", "I")), trade(9, 2.05, 500)]),
            ev("BBB", "2026-11-06", quotes={"1.0": None, "5.0": None}))
    r = job.validate(d)
    assert r["events"] == 2 and r["measured"] == 2 and r["not_measured"] == 0
    c = r["checks"]
    assert c["1 tick check holds on every order"] is True and c["2 second pass identical"] is True
    assert c["4 no usable quote"] == {"events": 1, "of": 2, "why": ["no quote"]}
    assert c["4 prints dropped as ineligible"] == {"dropped": 1, "of_prints": 3, "by_reason": {"odd lot": 1}}
    big, small = r["fills_baseline"]["test size, 5% of the book"], r["fills_baseline"]["live size at the 25% scale"]
    assert big["as_written"] == {"full": 1, "partial": 0, "none": 1} and big["as_specified"] == {"full": 1, "partial": 0, "none": 1}
    assert small["as_specified"]["full"] == 1
    text = json.dumps(r, default=str)
    assert not any(k in text for k in ('"net"', '"gross"', '"exit"', '"cover"')), "mechanics only: no entry-to-exit result"


def test_the_size_decides_full_or_partial_and_both_candidates_are_shown():
    r = job.validate(doc(ev(trades=[trade(5, 2.06, 1000)])))                 # 1,000 shares through the 2.05 limit
    assert r["fills_baseline"]["test size, 5% of the book"]["as_specified"]["partial"] == 1     # $5,000 = 2,439 shares
    assert r["fills_baseline"]["live size at the 25% scale"]["as_specified"]["full"] == 1       # $1,250 = 610 shares


def test_a_failed_request_is_not_measured_never_no_quote_or_no_print():
    d = doc(ev(quotes={"1.0": {"error": "status 500"}, "5.0": quote(T)}),
            ev("BBB", trades=[trade(5, 2.06, 3000)], trades_error="page bound reached"),
            ev("CCC", quotes={"1.0": quote(T)}),                                     # the stress quote was never fetched
            {"symbol": "DDD", "session": "2026-11-04", "decided_at": T.isoformat(), "quotes": {"1.0": None, "5.0": None}})
    r = job.validate(d)
    assert r["measured"] == 0 and r["not_measured"] == 4 and r["checks"]["4 no usable quote"]["events"] == 0
    assert set(r["data_errors"]) == {"AAA 2026-11-04", "BBB 2026-11-04", "CCC 2026-11-04", "DDD 2026-11-04"}
    assert r["data_errors"]["DDD 2026-11-04"] == ["prints: not fetched"]
    assert r["hand_checks"][0]["not measured"] == ["quote 1.0: status 500"]


def test_hand_checks_are_the_first_five_by_date_with_every_print_at_or_above_the_limit():
    events = [ev(f"S{i}", f"2026-11-{10 - i:02d}", trades=[trade(5, 2.06, 300), trade(6, 2.05, 100), trade(7, 2.04, 100),
                                                          trade(8, 2.07, 100, ("B",), "A")],
                 quote_series=[quote(T - pd.Timedelta(seconds=1)), quote(T)]) for i in range(7)]
    r = job.validate(doc(*events))
    assert [h["session"] for h in r["hand_checks"]] == ["2026-11-04", "2026-11-05", "2026-11-06", "2026-11-07", "2026-11-08"]
    h = r["hand_checks"][0]
    assert h["limit"] == 2.05 and len(h["quotes_around"]) == 2
    assert [(p["px"], p["vs_limit"], p["official"], p["ineligible"]) for p in h["prints_at_or_above_the_limit"]] == [
        (2.06, "above", True, None), (2.05, "at", True, None), (2.07, "above", False, "average price")]


def test_the_command_exits_nonzero_when_an_event_is_not_measured(tmp_path, capsys):
    good, bad = tmp_path / "good.json", tmp_path / "bad.json"
    good.write_text(json.dumps(doc(ev())))
    bad.write_text(json.dumps(doc(ev(trades_error="status 429"))))
    assert job.main(["validate", str(good)]) == 0 and json.loads(capsys.readouterr().out)["measured"] == 1
    assert job.main(["validate", str(bad)]) == 1
    capsys.readouterr()
    junk = tmp_path / "junk.json"
    junk.write_text("[1, 2]")
    assert job.main(["validate", str(junk)]) == 2
