"""Money score (owner 2026-11-14): expected dollars of a kind of trade, the swing, GO / NO-GO."""
from __future__ import annotations

import json

import pytest

from sgt.learning import live_monitor
from sgt.ops import score
from sgt.ops.store import OpsStore


def test_model_calls_one_number_per_side_and_dollars_scale_with_the_position():
    s = score.for_trade("model_long", 13_400, sigma=0.074)
    assert s["go"] is True and s["usd"] == pytest.approx(13_400 * 0.0025) and s["swing"] == pytest.approx(13_400 * 0.074)
    assert s["n"] == 3448 and s["win"] == 0.532
    t = score.for_trade("model_short", -21_900, sigma=0.038)          # a signed size is still dollars at work
    assert t["go"] is False and t["usd"] == pytest.approx(-21_900 * 0.0008) and t["swing"] == pytest.approx(21_900 * 0.038)
    assert score.for_trade("model_long", 13_400)["swing"] is None    # no swing invented without the stock's risk
    json.dumps([s, t], allow_nan=False)


def test_kinds_of_daily_books():
    assert score.kind_of("megacap_long", "long") == score.kind_of("megacap_ext", "long") == "model_long"
    assert score.kind_of("megacap", "short") == "model_short"
    assert score.kind_of("megacap_overlay", "long") == score.kind_of("etf:B_6040", "long") == "yardstick"
    y = score.for_trade("yardstick", 60_000, sigma=0.01)
    assert y["go"] is None and y["usd"] is None and score.line(y) is None       # a yardstick is not a call


def test_alert_kinds_quote_the_same_expectation_their_monitor_judges():
    long = score.for_trade("alert_long", 4_956)
    book = next(b for b in live_monitor.BOOKS if b.name == "long book (paper)")
    assert long["ev"] == book.expectancy == -0.0209 and long["go"] is False
    assert long["usd"] == pytest.approx(-0.0209 * 4_956) and long["swing"] == pytest.approx(book.std * 4_956)
    assert score.line(long) == "kind average -$104 (swing about $310): NO-GO"
    fade = score.for_trade("fade", 4_823)
    assert fade["ev"] == 0.0170 and fade["go"] is None              # no db: the tested figure, and no verdict on it


def test_the_fade_uses_its_forward_record_while_the_guard_is_in_alarm(tmp_path, monkeypatch):
    db = OpsStore(tmp_path / "ops.db")
    monkeypatch.setattr(live_monitor, "check_forward", lambda d: {"alarms": ["win rate"], "n": 73, "mean": -0.018, "win": 0.45})
    s = score.for_trade("fade", 5_000, db=db)
    assert s["go"] is None and s["ev"] == -0.018 and s["usd"] == pytest.approx(-90) and s["n"] == 73
    assert "drift guard in alarm" in s["basis"] and "tested +1.7%" in s["basis"]
    monkeypatch.setattr(live_monitor, "check_forward", lambda d: {"alarms": [], "n": 73, "mean": -0.018, "win": 0.45})
    assert score.for_trade("fade", 5_000, db=db)["ev"] == 0.0170                 # no alarm: tested
    monkeypatch.setattr(live_monitor, "check_forward", lambda d: (_ for _ in ()).throw(OSError("unreadable")))
    assert score.for_trade("fade", 5_000, db=db)["ev"] == 0.0170                 # unreadable: tested, never better


def test_unknown_kind_or_size_is_never_a_silent_go():
    u = score.for_trade("mystery", 1_000)
    assert u["go"] is None and u["usd"] is None and score.line(u) is None
    n = score.for_trade("model_long", None, sigma=0.02)
    assert n["usd"] is None and n["swing"] is None and n["go"] is True and score.line(n) == "kind average +0.25% per day: GO"


def test_resize_keeps_the_kind_and_rescales_the_dollars():
    one = score.for_trade("fade", None)
    assert one["usd"] is None and one["swing"] is None and one["go"] is None
    s = score.resize(one, 4_823)
    assert s["usd"] == pytest.approx(0.0170 * 4_823) and s["swing"] == pytest.approx(0.1735 * 4_823) and s["size"] == 4_823
    assert score.resize(one, None)["usd"] is None and one["usd"] is None           # the original is not changed


def _ledger(tmp_path, long_net):
    """A long-calls ledger of one session: one long call in each set with ``long_net``, like the forward marks."""
    head = "date,symbol,position,ret,void,net\n"
    for sub in ("megacap_forward", "megacap_ext"):
        (tmp_path / sub).mkdir(exist_ok=True)
        (tmp_path / sub / "marks.csv").write_text(head + f"2026-11-16,AAA,1,{long_net},False,{long_net}\n")
    return OpsStore(tmp_path / "ops" / "ops.db")


def test_a_model_call_is_per_day_and_says_what_its_backtest_cannot_claim():
    # audit 2026-11-15 (red team F-1/F-2): hindsight universe, never live-validated; average and swing are one day's
    s = score.for_trade("model_long", 13_400, sigma=0.074)
    assert s["per"] == "day" and "hindsight" in s["caveat"] and "not yet proven live" in s["caveat"]
    assert score.line(s) == "kind average +$34 a day (swing about $992): GO"
    short = score.for_trade("model_short", 10_000, sigma=0.02)
    assert short["per"] == "day" and "hindsight" in short["caveat"] and score.line(short).endswith("a day (swing about $200): NO-GO")
    alert = score.for_trade("alert_long", 5_000)
    assert alert["per"] == "trade" and alert["caveat"] is None and " a day" not in score.line(alert)


def test_a_model_long_follows_the_long_calls_ledger_and_its_stop_rule(tmp_path):
    db = _ledger(tmp_path, 0.01)                                     # ledger +1.0%: live record shown, still GO
    s = score.for_trade("model_long", 10_000, sigma=0.02, db=db)
    assert s["go"] is True and s["stopped"] is None
    assert "hindsight" in s["caveat"] and s["caveat"].endswith("Live since 11-16: 2 calls, average +1.00%, ledger +1.0%.")
    db = _ledger(tmp_path, -0.06)                                    # ledger -6.0% < -5%: the prereg stop
    s = score.for_trade("model_long", 10_000, sigma=0.02, db=db)
    assert s["go"] is False and s["stopped"] == "the long-calls ledger is below its -5% stop rule"
    assert s["usd"] == pytest.approx(25.0)                           # the tested figure is still shown, not rewritten
    assert score.line(s) == "kind average +$25 a day (swing about $200): NO-GO (the long-calls ledger is below its -5% stop rule)"
    assert score.for_trade("model_short", 10_000, db=db)["stopped"] is None      # the stop is the long book's own
    (tmp_path / "megacap_ext" / "marks.csv").write_text("garbage")   # unreadable ledger: the tested figure stands
    s = score.for_trade("model_long", 10_000, sigma=0.02, db=db)
    assert s["go"] is True and s["stopped"] is None and "Live since" not in s["caveat"]
    assert score.for_trade("model_long", 10_000, sigma=0.02, db=OpsStore(tmp_path / "x" / "ops" / "ops.db"))["go"] is True


def test_the_model_long_score_says_it_was_not_confirmed_on_unseen_stocks():
    # prereg_fresh_names_2026-11-17 (FAIL): the tested average stays, the caveat names what the test could not show
    from sgt.ops import score

    k = score.KINDS["model_long"]
    assert k.ev == 0.0025 and k.n == 3448
    assert "Not confirmed on unseen stocks" in k.caveat and "+0.15%" in k.caveat
    assert "unseen" not in (score.KINDS["model_short"].caveat or "")


def test_the_short_card_never_says_go_on_an_average_that_includes_flagged_shorts(tmp_path, monkeypatch):
    """Strategy review 2026-11-23. The short cards said GO because the forward record of 105 alerts averaged +1.0%.
    That record prices EVERY alert the way the backtest does, including shorts with no shares to borrow or under the
    price test; without its five best trades it was -1.0%, and the 15 shorts with no exclusion flag had made -8.9% a
    trade on real quotes. The card now shows the average with no verdict, says what it is an average of, and puts
    the result of the earlier shorts with no exclusion flag beside it. The verdict was advice on a page, never a gate:
    no trade changes. Corrected the same day: the card never says "placeable" (nothing was approved or filled by a
    broker), and it quotes only trades of BEFORE the registered sample, so the sample's running average is not on a
    card before its fixed counts."""
    import json

    db = OpsStore(tmp_path / "reports" / "ops" / "ops.db")
    monkeypatch.setattr(live_monitor, "check_forward", lambda d: {"alarms": ["win rate"], "n": 105, "mean": 0.0105, "win": 0.50})
    led = tmp_path / "reports" / "exec_model" / "ledger.jsonl"
    led.parent.mkdir(parents=True)
    led.write_text("".join(json.dumps({"book": "short", "id": i, "session": day, "label": lab,
                                       "model": {"net": net}, "orig": {"net": net}}) + "\n"
                           for i, (day, lab, net) in enumerate([("2026-11-12", "MODELED", -0.10), ("2026-10-30", "MODELED", -0.08),
                                                                ("2026-11-20", "UNRESOLVED", 0.3)]))
                   + json.dumps({"book": "short", "id": 9, "session": "2026-11-23", "label": "MODELED",          # the sample
                                 "model": {"net": 0.50}, "orig": {"net": 0.50}}) + "\n")
    s = score.for_trade("fade", 1_250, db=db)
    assert s["go"] is None and s["ev"] == 0.0105 and s["usd"] == pytest.approx(13.125)
    assert "every alert whether or not it could be shorted" in s["basis"]
    assert s["caveat"].startswith("No GO / NO-GO: this average is of EVERY alert")
    assert (" Earlier shorts on real quotes, sessions 2026-10-30 to 2026-11-20 (all before the registered sample, which "     # the date range
            "starts 2026-11-23): the 2 with no exclusion flag averaged -9.0% a trade; 1 more carry a flag and are not "       # and the count
            "in that average. No flag does not mean a broker would have filled it.") in s["caveat"]
    assert "placeable" not in (s["caveat"] + score.line(s)).lower()
    assert score.line(s) == "average +$13 (swing about $217): no GO / NO-GO (an average of every alert, not of the trades entered)"
    assert score.for_trade("alert_long", 500)["go"] is False                      # other kinds keep their verdict


def test_the_card_names_the_figure_an_average_of_the_kind_never_a_forecast_and_an_open_shorts_veto_is_not_an_exit():
    """Owner 2026-12-14: "the repeated 'expected +$3' appears to be a population average, not an individualized
    forecast. Present it accordingly"; and an open short's card read "exit veto"."""
    from pathlib import Path

    page = (Path(score.__file__).parent / "templates" / "trade_charts.html").read_text()
    assert 'return "kind average " + exp' in page and '"expected " + exp' not in page
    assert 'if (t.reason === "veto" && !t.exit) fact("your NO"' in page and 'else if (t.reason) fact("exit", t.reason);' in page
    src = Path(score.__file__).read_text()
    assert 'f"expected {money}' not in src and 'f"kind average {money}' in src
