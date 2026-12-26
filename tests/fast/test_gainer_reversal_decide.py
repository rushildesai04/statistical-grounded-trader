"""scripts/gainer_reversal_decide.py on SYNTHETIC bars, lists and quotes (no vendor call, no real outcome)."""
from __future__ import annotations

import binascii
import gzip
import sys
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
import gainer_reversal_decide as d  # noqa: E402
import gainer_reversal_study as g  # noqa: E402

SESSIONS = [x.strftime("%Y-%m-%d") for x in pd.bdate_range("2026-11-02", periods=30)]
AT = lambda s: pd.Timestamp(f"{s} 20:55", tz="UTC")  # noqa: E731


def bars(symbol, closes, volume=1_000_000.0, lows=None):
    rows = [(symbol, SESSIONS[i], c, c, (lows or {}).get(i, c), c, volume) for i, c in enumerate(closes)]
    return pd.DataFrame(rows, columns=["symbol", "day", "open", "high", "low", "close", "volume"])


def frame(*frames):
    raw = pd.concat(frames, ignore_index=True)
    return d.daily(g.panel(raw, raw), SESSIONS)


def lst(**rows):
    return pd.DataFrame({"avail": [v[0] for v in rows.values()], "fee": [v[1] for v in rows.values()]}, index=list(rows))


def quote(session, bid, ask, age=1, size=10.0):
    return {"bid": bid, "ask": ask, "bid_size": size, "ask_size": size, "t": (AT(session) - pd.Timedelta(seconds=age)).isoformat()}


def event(i=5, price=14.0, need=179, f=1.0, symbol="AAA"):
    return SimpleNamespace(symbol=symbol, day=SESSIONS[i], i=i, price=price, need=need, f=f)


IWM = {s: 100.0 for s in SESSIONS}
ALL = {s: lst(AAA=(1000.0, 36.0)) for s in SESSIONS}


def test_minute_facts_stop_before_the_decision_and_ignore_bad_rows():
    o, t = pd.Timestamp("2026-11-09 14:30", tz="UTC"), pd.Timestamp("2026-11-09 20:50", tz="UTC")
    rows = [{"t": "2026-11-09T14:29:00Z", "c": 99, "l": 99, "v": 5, "vw": 99},
            {"t": "2026-11-09T14:30:00Z", "c": 10, "l": 9, "v": 100, "vw": 9.5},
            {"t": "2026-11-09T20:49:00Z", "c": 13, "l": 12, "v": 200, "vw": 12.5},
            {"t": "2026-11-09T20:50:00Z", "c": 50, "l": 1, "v": 900, "vw": 50}, {"t": "x"}, 7]
    assert d.minute_facts(rows, o, t) == {"last": 13.0, "low": 9.0, "usd": 950.0 + 2500.0, "n": 2}
    assert d.minute_facts([], o, t) is None and d.minute_facts(None, o, t) is None


def test_event_is_read_at_the_decision_not_at_the_close():
    q = frame(bars("AAA", [10.0] * 5 + [11.0] + [11.0] * 24).assign(high=20.0))     # closed +10%, was +40% at the decision
    facts = {f"AAA|{SESSIONS[5]}": {"last": 14.0, "low": 10.0, "usd": 2e6, "n": 300}}
    ev = d.detect(q, facts, 0.30, set(), SESSIONS, first=SESSIONS[0], last=SESSIONS[-1])
    assert list(ev.day) == [SESSIONS[5]] and ev.gain[0] == pytest.approx(0.40) and not ev.restricted[0]
    for change in ({"last": 12.9}, {"usd": 9e5}, {"last": 60.0}):
        assert d.detect(q, {f"AAA|{SESSIONS[5]}": {**facts[f"AAA|{SESSIONS[5]}"], **change}}, 0.30, set(), SESSIONS,
                        first=SESSIONS[0], last=SESSIONS[-1]).empty
    assert d.detect(q, facts, 0.30, {("AAA", SESSIONS[9])}, SESSIONS, first=SESSIONS[0], last=SESSIONS[-1]).empty
    assert d.detect(q, facts, 0.30, set(), SESSIONS, first=SESSIONS[6], last=SESSIONS[-1]).empty
    assert d.detect(q, {}, 0.30, set(), SESSIONS, first=SESSIONS[0], last=SESSIONS[-1]).empty


def test_price_test_from_the_day_through_the_decision_or_the_day_before():
    key = f"AAA|{SESSIONS[5]}"
    q = frame(bars("AAA", [10.0] * 30).assign(high=20.0))
    low = d.detect(q, {key: {"last": 14.0, "low": 9.0, "usd": 2e6, "n": 1}}, 0.30, set(), SESSIONS, first=SESSIONS[0], last=SESSIONS[-1])
    assert low.restricted[0]
    q2 = frame(bars("AAA", [10.0] * 30, lows={4: 8.9}).assign(high=20.0))
    prev = d.detect(q2, {key: {"last": 14.0, "low": 10.0, "usd": 2e6, "n": 1}}, 0.30, set(), SESSIONS, first=SESSIONS[0], last=SESSIONS[-1])
    assert prev[prev.day == SESSIONS[5]].restricted.iloc[0]


def test_classes_from_the_list_in_hand():
    ev = pd.DataFrame({"symbol": ["AAA", "BBB", "CCC", "DDD"], "day": [SESSIONS[5]] * 3 + [SESSIONS[6]],
                       "price": [14.0] * 4, "restricted": [False, False, True, False]})
    out = d.classify(ev, {SESSIONS[5]: lst(AAA=(179.0, 5.0), BBB=(178.0, 5.0), CCC=(500.0, 5.0)), SESSIONS[6]: None})
    assert list(out.cls) == ["priced", "not lendable", "restricted", "borrow unknown"] and out.need[0] == 179


def test_usable_quote():
    s = SESSIONS[5]
    assert d.usable(quote(s, 10.0, 10.1), AT(s))
    for bad in (None, {}, quote(s, 0.0, 10.1), quote(s, 10.0, 10.0), quote(s, 10.0, 10.1, age=61), quote(s, 10.0, 10.1, age=-5),
                {"bid": 1, "ask": 2, "t": "x"}):
        assert not d.usable(bad, AT(s))


def test_trade_sells_the_bid_covers_the_ask_and_pays_carry_and_commission():
    quotes = {f"AAA|{SESSIONS[5]}": quote(SESSIONS[5], 10.0, 10.2), f"AAA|{SESSIONS[6]}": quote(SESSIONS[6], 8.8, 9.0)}
    t = d.trade(event(), 1, SESSIONS, ALL, quotes, lambda s, x: 1.0, IWM, AT)
    days = (pd.Timestamp(SESSIONS[6]) - pd.Timestamp(SESSIONS[5])).days
    assert t["status"] == "priced" and t["gross"] == pytest.approx(0.10) and t["carry"] == pytest.approx(0.36 / 360 * days)
    assert t["cost"] == pytest.approx((1.25 + 1.25) / 2500) and t["net"] == pytest.approx(0.10 - t["carry"] - t["cost"])
    assert t["hedged"] == pytest.approx(t["net"]) and not t["recall"]
    assert d.trade(event(), 1, SESSIONS, ALL, {}, lambda s, x: 1.0, IWM, AT) == {"status": "no entry quote"}
    only = {f"AAA|{SESSIONS[5]}": quotes[f"AAA|{SESSIONS[5]}"]}
    assert d.trade(event(), 1, SESSIONS, ALL, only, lambda s, x: 1.0, IWM, AT)["status"] == "unresolved"


def test_a_recall_covers_the_five_session_trade_earlier_and_a_split_is_applied():
    quotes = {f"AAA|{SESSIONS[i]}": quote(SESSIONS[i], 10.0 - (i - 5), 10.1 - (i - 5)) for i in range(5, 11)}
    full = d.trade(event(), 5, SESSIONS, ALL, quotes, lambda s, x: 1.0, IWM, AT)
    assert full["cover"] == SESSIONS[10] and full["gross"] == pytest.approx((10.0 - 5.1) / 10.0)
    for gone in (lst(AAA=(100.0, 36.0)), lst(ZZZ=(9e9, 1.0)), None):
        lists = {**ALL, SESSIONS[7]: gone}
        t = d.trade(event(), 5, SESSIONS, lists, quotes, lambda s, x: 1.0, IWM, AT)
        assert t["recall"] and t["cover"] == SESSIONS[7] and t["gross"] == pytest.approx((10.0 - 8.1) / 10.0)
    split = d.trade(event(), 1, SESSIONS, ALL, {**quotes, f"AAA|{SESSIONS[6]}": quote(SESSIONS[6], 89.0, 90.0)},
                    lambda s, x: 0.1 if x == SESSIONS[6] else 1.0, IWM, AT)
    assert split["gross"] == pytest.approx(0.10)
    dear = {**ALL, SESSIONS[6]: lst(AAA=(1000.0, 720.0))}
    assert d.trade(event(), 1, SESSIONS, dear, quotes, lambda s, x: 1.0, IWM, AT)["fee_max"] == 720.0


def test_net_is_clipped_and_a_missing_fee_is_flagged():
    quotes = {f"AAA|{SESSIONS[5]}": quote(SESSIONS[5], 1.0, 1.01), f"AAA|{SESSIONS[6]}": quote(SESSIONS[6], 39.0, 40.0)}
    nofee = {s: lst(AAA=(5000.0, np.nan)) for s in SESSIONS}
    t = d.trade(event(price=1.0, need=2500), 1, SESSIONS, nofee, quotes, lambda s, x: 1.0, IWM, AT)
    assert t["net"] == -0.95 and t["no_fee"] and t["carry"] == 0.0


def test_placebo_is_quiet_lendable_and_unrestricted():
    q = frame(bars("QQQQ", [10.0] * 30), bars("MOVE", [10.0] * 5 + [12.0] * 25), bars("FELL", [10.0] * 30, lows={5: 8.5}),
              bars("THIN", [10.0] * 30, volume=10.0), bars("NONE", [10.0] * 30))
    lists = {SESSIONS[5]: lst(QQQQ=(250.0, 1.0), MOVE=(9e9, 1.0), FELL=(9e9, 1.0), THIN=(9e9, 1.0), NONE=(249.0, 1.0))}
    assert list(d.placebo(q, lists, {SESSIONS[5]}).symbol) == ["QQQQ"]
    assert d.placebo(q, {}, {SESSIONS[5]}).empty


def test_difference_bound_and_the_registered_verdict():
    days = [SESSIONS[i % 20] for i in range(120)]
    ev = pd.DataFrame({"day": days, "x": 0.05 + 0.001 * (np.arange(120) % 5)})
    pl = pd.DataFrame({"day": days * 3, "x": 0.0})
    v = d.diff_bound(ev, pl, "x")
    assert v["diff"] == pytest.approx(ev.x.mean()) and v["lower"] > 0 and v["n_placebo"] == 360
    t = pd.DataFrame({"day": days, "status": "priced", "net": 0.03 + 0.001 * (np.arange(120) % 5), "hedged": 0.03})
    assert d.verdict(t, 120, v)["verdict"] == "PASS"
    assert d.verdict(t, 120, {"lower": -0.01})["verdict"] == "FAIL"
    assert d.verdict(t.assign(net=-0.01), 120, v)["verdict"] == "FAIL"
    assert d.verdict(t.iloc[:99], 99, v)["verdict"].startswith("NO VERDICT")
    few_days = t.assign(day=[SESSIONS[i % 14] for i in range(120)])
    assert d.verdict(few_days, 120, v)["verdict"].startswith("NO VERDICT")
    stuck = pd.concat([t, pd.DataFrame({"day": [SESSIONS[0]] * 3, "status": "unresolved"})], ignore_index=True)
    assert d.verdict(stuck, 123, v)["verdict"].startswith("NOT ESTABLISHED")
    lumpy = t.copy()
    lumpy["net"] = [-0.012] * 115 + [0.5] * 5
    out = d.verdict(lumpy, 120, v)
    assert out["verdict"] == "FAIL" and not out["criteria"]["five best under half of total"]


def test_lists_file_is_parsed_strictly(tmp_path):
    blob = binascii.hexlify(gzip.compress(b"symbol,avail,fee\nAAA,500,12.5\nbad$,1,1\nBBB,x,\n")).decode()
    f = tmp_path / "lists.txt"
    f.write_text(f"Connecting to somewhere\nLIST 2026-11-05 20261105T2027 stamp_rule 21:00 3 {blob}\n"
                 f"LIST 2026-11-06 UNKNOWN 21:00\nLIST 2026-11-09 20261109T2024 stamp_rule 21:00 3 zz\n"
                 f"KEYS 2 AAA,2026-11-05;bad$,2026-11-06\n")
    lists, keys = d.read_lists(f)
    assert list(lists) == ["2026-11-05", "2026-11-06", "2026-11-09"] and lists["2026-11-06"] is None and lists["2026-11-09"] is None
    assert d.shown(lists["2026-11-05"], "AAA") == (500.0, 12.5) and d.shown(lists["2026-11-05"], "BBB") == (0.0, None)
    assert d.shown(lists["2026-11-05"], "ZZZ") == (0.0, None) and d.shown(None, "AAA") == (None, None)
    assert keys == {("AAA", "2026-11-05")}


def test_half_day_clock_comes_from_the_exchange_calendar():
    assert d.close_of("2026-11-27").tz_convert("America/New_York").strftime("%H:%M") == "13:00"
    assert d.close_of("2026-11-25").tz_convert("America/New_York").strftime("%H:%M") == "16:00"
    with pytest.raises(ValueError):
        d.close_of("2026-11-26")


def test_decide_refuses_a_second_read_and_an_unpassed_gate(tmp_path, monkeypatch):
    monkeypatch.setattr(g, "OUT", tmp_path)
    monkeypatch.setattr(d, "RESULT", tmp_path / "result_decide.json")
    monkeypatch.setattr(d, "frames", lambda: pytest.fail("no data read on a refused run"))
    (tmp_path / "result_dev.json").write_text('{"gate_passed_for": []}')
    assert d.decide() == 2
    (tmp_path / "result_decide.json").write_text("{}")
    assert d.decide() == 2 and (tmp_path / "result_decide.json").read_text() == "{}"


def test_whole_run_on_a_synthetic_market():
    frames = [bars("AAA", [10.0] * 5 + [14.0, 12.6] + [12.6] * 23).assign(high=15.0), bars("QQQQ", [10.0] * 30)]
    q = frame(*frames)
    key = f"AAA|{SESSIONS[5]}"
    lists = {s: lst(AAA=(1000.0, 36.0), QQQQ=(1000.0, 1.0)) for s in SESSIONS}
    quotes = {f"AAA|{SESSIONS[i]}": quote(SESSIONS[i], 12.5, 12.6) for i in range(6, 11)}
    quotes[key] = quote(SESSIONS[5], 14.0, 14.1)
    out = d.run(q, SESSIONS, IWM, lists, set(), {key: {"last": 14.0, "low": 10.0, "usd": 2e6, "n": 1}}, quotes, at=AT)
    assert out["events"] == 1 and out["classes"] == {"priced": 1} and out["placebo_rows"] == 1
    s1 = out["horizons"]["S1"]
    assert s1["verdict"].startswith("NO VERDICT") and s1["net"]["n"] == 1 and s1["unresolved"] == 0
    days = (pd.Timestamp(SESSIONS[6]) - pd.Timestamp(SESSIONS[5])).days
    shares = 2500 / 14.0
    cost = (max(0.005 * shares, 1.0) * 2) / 2500
    assert s1["net"]["mean"] == pytest.approx((14.0 - 12.6) / 14.0 - 0.36 / 360 * days - cost)
    assert s1["reported"]["close_to_close_short_by_class"]["priced"]["mean"] == pytest.approx(0.10)
    assert out["horizons"]["S5"]["net"]["n"] == 1
