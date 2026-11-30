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


def fill(r, i, model="as_specified", lat="baseline 1 s"):
    return r["per_event"][i][lat][job.FIXED][model]["fill"]


def test_validation_reports_the_four_checks_no_result_and_no_total_of_fills():
    d = doc(ev(trades=[trade(5, 2.06, 3000), trade(6, 2.06, 50, ("@", "I")), trade(9, 2.05, 500)]),
            ev("BBB", "2026-11-06", quotes={"1.0": None, "5.0": None}))
    r = job.validate(d)
    assert r["events"] == 2 and r["measured"] == 2 and r["not_measured"] == 0
    c = r["checks"]
    assert c["1 tick check holds on every order"] is True and c["2 second pass identical"] is True
    assert c["4 no usable quote"] == {"events": 1, "of": 2, "why": ["no quote"]}
    assert c["4 prints dropped as ineligible"] == {"dropped": 1, "of_prints": 3, "by_reason": {"odd lot": 1}, "note": job.sl.ROUND_LOT_NOTE}
    assert c["corrections"] == [job.sl.CORRECTIONS_UNAVAILABLE]
    assert fill(r, 0) == "full" and fill(r, 0, "as_written") == "full" and fill(r, 1) == "none"
    text = json.dumps(r, default=str)
    assert not any(k in text for k in ('"net"', '"gross"', '"exit"', '"cover"')), "mechanics only: no entry-to-exit result"
    assert not any(k in r for k in ("fills", "fills_baseline", "fill_rate", "filled")), "no total of fills across events"


def test_the_operational_size_is_never_assessable_here_and_a_reconstructed_size_is_only_a_labelled_diagnostic():
    """Amendment 3: the book's value at the decision was not recorded at the time, so the operational size is NOT
    ASSESSABLE for every event; where a weight exists the fills under the reconstructed size are shown as a diagnostic."""
    sized = ev(trades=[trade(5, 2.06, 1000)], operational={"weight": 0.0125, "book_value": 98_000.0})   # $1,225 = 598 shares
    never = ev("BBB", trades=[trade(5, 2.06, 1000)])
    bad = ev("CCC", trades=[trade(5, 2.06, 1000)], operational={"weight": None, "book_value": 98_000.0})
    r = job.validate(doc(sized, never, bad))
    assert [fill(r, i) for i in range(3)] == ["partial"] * 3                 # 1,000 shares through against $5,000 = 2,439
    op = r["per_event"][0]["baseline 1 s"][job.OPERATIONAL]
    assert op["status"] == "not assessable (operational size)" and op["diagnostic"].startswith("DIAGNOSTIC ONLY")
    assert op["mechanics"]["as_specified"]["fill"] == "full"
    assert r["per_event"][0]["operational"]["assessable"] is False
    assert r["per_event"][0]["operational"]["book_value_is"].startswith("RECONSTRUCTION")
    assert r["per_event"][0]["operational"]["weight_is"] == "not confirmed as recorded before the order"   # no stamp in the raw file
    for i in (1, 2):
        op = r["per_event"][i]["baseline 1 s"][job.OPERATIONAL]
        assert op == {"status": "not assessable (operational size)", "why": "no weight was recorded for this alert (the book never sized it)"}
    assert r["operational_size"]["assessable"] == 0 and r["operational_size"]["not_assessable"] == 3 and r["measured"] == 3


def test_a_weight_counts_as_recorded_at_the_time_only_with_a_record_from_before_the_order():
    d = T
    early = job.operational(0.0125, (d - pd.Timedelta(seconds=20)).isoformat(), d, 99_000.0, "today")
    late = job.operational(0.0125, (d + pd.Timedelta(seconds=1)).isoformat(), d, 99_000.0, "today")
    none = job.operational(0.0125, None, d, 99_000.0, "today")
    assert early["weight_is"] == "recorded at the time (decision record)" and early["diagnostic_usd"] == 0.0125 * 99_000.0
    assert early["assessable"] is False and "book's value at the decision was not recorded" in early["why"]   # still a reconstruction
    for x in (late, none):
        assert x["weight_is"] == "not confirmed as recorded before the order" and x["assessable"] is False
    for junk in (None, 0, -1, True, "0.01", float("nan")):
        assert job.operational(junk, None, d, 99_000.0, "today")["diagnostic_usd"] is None


def test_unreadable_print_rows_make_the_event_not_measured():
    r = job.validate(doc(ev(trades=[trade(5, 2.06, 1000), {"t": "x"}])))
    assert r["not_measured"] == 1 and r["per_event"][0]["status"] == "not measured (data)"
    assert r["data_errors"] == {"AAA 2026-11-04": ["prints: 1 unreadable rows"]}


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
