"""scripts/ssr_limit.py nightly: the selector and the sealed step, on a FAKE data source (no real event is read)."""
from __future__ import annotations

import json
import sqlite3
import sys
from pathlib import Path

import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
import ssr_limit as job  # noqa: E402
from sgt.decision.intrabar import clean_trades  # noqa: E402
from sgt.fast import exec_model as em  # noqa: E402

DAY = "2026-11-24"
OPEN, CLOSE = pd.Timestamp(f"{DAY}T14:30:00Z"), pd.Timestamp(f"{DAY}T21:00:00Z")


def cand(symbol, at="15:00:00", weight=0.0125, **more):
    posted = pd.Timestamp(f"{DAY}T{at}Z") - pd.Timedelta(seconds=20)
    return {"symbol": symbol, "session": DAY, "alert_type": "volume_spike", "posted_at": posted,
            "received_at": posted + pd.Timedelta(seconds=5), "decided_at": pd.Timestamp(f"{DAY}T{at}Z"),
            "weight": weight, "weight_at": (posted + pd.Timedelta(seconds=5)).isoformat() if weight else None,
            "ib_avail": 1000.0, "bar_priced_net": 0.0123, **more}


class Fake:
    """Per symbol: prior close, the session's bars (minute -> (low, high)), raw trade rows, the standing quote."""

    def __init__(self, book: dict):
        self.book, self.calls, self.fail = book, [], set()

    def _check(self, what, symbol):
        self.calls.append((what, symbol))
        if (what, symbol) in self.fail or ("*", symbol) in self.fail:
            raise em.NoData(f"{what} {symbol}")

    def day(self, symbol, session):
        self._check("day", symbol)
        b = self.book[symbol]["bars"]
        f = pd.DataFrame({"ts": [OPEN + pd.Timedelta(minutes=i) for i in b], "open": [v[0] for v in b.values()],
                          "high": [v[1] for v in b.values()], "low": [v[0] for v in b.values()], "close": [v[1] for v in b.values()]})
        f["rth"] = True
        f.attrs["close"] = CLOSE
        return f

    def prior(self, symbol, session):
        self._check("prior", symbol)
        return self.book[symbol]["prior_close"], None, None

    def tape(self, symbol, session):
        f = self.day(symbol, session)
        return em.Tape(self.quote, lambda s, a, z: clean_trades(self.raw_trades(s, a, z)), f, f.attrs["close"])

    def quote(self, symbol, at):
        self._check("quote", symbol)
        q = self.book[symbol].get("quote")
        return None if q is None else {**q, "t": (at - pd.Timedelta(seconds=1)).isoformat()}

    def raw_trades(self, symbol, start, end):
        self._check("trades", symbol)
        return [r for r in self.book[symbol]["trades"] if start <= pd.Timestamp(r["t"]) < end]


def tr(at, px, size=500, conds=("@",)):
    return {"t": f"{DAY}T{at}Z", "p": px, "s": size, "c": list(conds), "z": "C"}


def flagged(trades, quote={"bid": 2.00, "ask": 2.05, "bid_size": 3, "ask_size": 4}):
    """A stock under the price test since the open (it traded 10% under the prior close in the first minute)."""
    return {"prior_close": 3.0, "bars": {0: (2.0, 2.6), 30: (2.0, 2.1), 31: (2.0, 2.1), 90: (1.9, 2.0), 91: (1.9, 2.0)},
            "trades": trades, "quote": quote}


def ops(tmp_path, settled=()):
    c = sqlite3.connect(tmp_path / "ops.db")
    c.execute("CREATE TABLE IF NOT EXISTS fade_trades (id INTEGER PRIMARY KEY, weight REAL, net REAL, status TEXT, settled_at TEXT)")
    c.executemany("INSERT INTO fade_trades (weight, net, status, settled_at) VALUES (?,?,?,?)", settled)
    return c


def lines(path):
    return [json.loads(x) for x in path.read_text().splitlines()]


FILLED = [tr("15:00:01.5", 2.03), tr("15:00:20", 2.06, 4000), tr("15:00:40", 2.03), tr("16:00:22", 1.90), tr("16:00:30", 1.90)]


def test_candidates_are_ordered_by_decision_once_each_and_a_late_receipt_is_no_event():
    ev = pd.DataFrame({"symbol": ["B", "A", "L", "OLD"], "session": [DAY, DAY, DAY, "2026-11-20"], "status": ["ok"] * 4,
                       "alert_type": ["x"] * 4, "tested_net": [0.01, None, 0.0, 0.0],
                       "posted_at": pd.to_datetime([f"{DAY}T15:10:00Z", f"{DAY}T15:00:00Z", f"{DAY}T15:20:00Z", "2026-11-20T15:00:00Z"])})
    got = pd.DataFrame({"symbol": ["B", "A", "L", "OLD"], "ib_avail": [0.0, None, 5.0, 5.0], "weight": [0.0125, None, 0.0125, 0.05],
                        "posted_at": [f"{DAY}T15:10:00+00:00", f"{DAY}T15:00:00+00:00", f"{DAY}T15:20:00+00:00", "2026-11-20T15:00:00+00:00"],
                        "created_at": [f"{DAY}T15:10:04+00:00", f"{DAY}T15:00:07+00:00", f"{DAY}T15:26:30+00:00", "2026-11-20T15:00:03+00:00"]})
    c = job.candidates(ev, got)
    assert [e["symbol"] for e in c] == ["A", "B"]                     # L arrived 6.5 minutes late; OLD is before the cohort
    assert c[0]["decided_at"] == pd.Timestamp(f"{DAY}T15:01:00Z") and c[0]["weight"] is None and c[0]["ib_avail"] is None
    assert c[1]["weight"] == 0.0125 and c[1]["bar_priced_net"] == 0.01
    with pytest.raises(AssertionError):
        job.candidates(pd.concat([ev, ev.iloc[[0]].assign(posted_at=pd.Timestamp(f"{DAY}T15:12:00Z"))]),
                       pd.concat([got, got.iloc[[0]].assign(posted_at=f"{DAY}T15:12:00+00:00", created_at=f"{DAY}T15:12:03+00:00")]))


def test_membership_is_the_price_test_flag_and_a_conforming_event_and_a_failed_request_is_undetermined():
    api = Fake({"IN": flagged(FILLED), "FREE": {**flagged(FILLED), "prior_close": 2.1}, "UNK": {**flagged(FILLED), "prior_close": None},
                "CHEAP": flagged([tr("15:00:01.5", 0.8)], quote={"bid": 0.80, "ask": 0.81})})
    assert job.member(api, cand("IN"))[0] == "yes"
    assert job.member(api, cand("FREE"))[1]["why"] == "no price test"
    fresh, old = pd.Timestamp(f"{DAY}T22:00:00Z"), pd.Timestamp(f"{DAY}T15:00:00Z") + pd.Timedelta(days=3, seconds=1)
    assert job.member(api, cand("UNK"), fresh) == ("undetermined", {"why": "price-test status unknown: no prior close returned yet"})
    late = job.member(api, cand("UNK"), old)
    assert late[0] == "no" and late[1]["why"] == "price-test status unknown after 3 days of retries"
    assert job.member(api, cand("CHEAP"))[1]["why"] == "not an event at the baseline's entry"
    api.fail.add(("prior", "IN"))
    assert job.member(api, cand("IN"))[0] == "undetermined"


def test_an_event_is_written_once_and_every_part_of_the_record_is_there(tmp_path):
    api, path = Fake({"IN": flagged(FILLED)}), tmp_path / "sealed.jsonl"
    db = ops(tmp_path, [(0.05, -0.2, "settled", f"{DAY}T01:40:00+00:00"), (0.05, 0.9, "settled", f"{DAY}T23:40:00+00:00")])
    c = job.nightly(api, [cand("IN")], db, path)
    assert c == {"written": 1, "not_measured": 0, "arrived_late": 0, "selector_review": 0, "undetermined": None, "in_sample_so_far": 1}
    (r,) = lines(path)
    assert r["status"] == "measured" and r["sample_index"] == 1 and r["on_list"] is True and r["bar_priced_net"] == 0.0123
    op = r["operational"]
    assert r["fixed_usd"] == 5000.0 and op["assessable"] is False and op["status"] == "not assessable (operational size)"
    assert op["weight_is"] == "recorded at the time (decision record)" and op["book_value_is"].startswith("RECONSTRUCTION")
    assert op["diagnostic_usd"] == pytest.approx(0.0125 * 99_000.0)          # only the earlier settle counts
    base = r["by_latency"]["baseline 1 s"]
    assert base[job.FIXED]["as_specified"]["fill"] == "full"
    assert base[job.OPERATIONAL]["status"] == "not assessable (operational size)" and base[job.OPERATIONAL]["diagnostic"].startswith("DIAGNOSTIC ONLY")
    assert base[job.OPERATIONAL]["mechanics"]["as_specified"]["fill"] == "full"
    o = base[job.FIXED]["as_specified"]["outcome"]
    assert o["status"] == "ok" and o["reason"] == "60 min" and o["gross"] == pytest.approx((2.05 - 2.05) / 2.05)
    assert "locate assumed 0.5%" in r["locate"] and "net" not in json.dumps(o)
    n = len(api.calls)
    again = job.nightly(api, [cand("IN")], db, path)
    assert again["written"] == 0 and again["in_sample_so_far"] == 1 and len(lines(path)) == 1 and len(api.calls) == n


def test_an_unfilled_event_and_one_with_no_quote_stay_in_the_sample(tmp_path):
    api = Fake({"TOUCH": flagged([tr("15:00:01.5", 2.03), tr("15:00:20", 2.05, 9000)]),
                "DARK": flagged([tr("15:00:01.5", 2.03)], quote=None)})
    path = tmp_path / "sealed.jsonl"
    c = job.nightly(api, [cand("TOUCH"), cand("DARK", at="15:30:00")], ops(tmp_path), path)
    assert c["written"] == 2 and c["in_sample_so_far"] == 2
    touch, dark = lines(path)
    assert touch["by_latency"]["baseline 1 s"][job.FIXED]["as_specified"]["fill"] == "none"
    assert "outcome" not in touch["by_latency"]["baseline 1 s"][job.FIXED]["as_written"]
    assert dark["status"] == "measured" and dark["by_latency"]["baseline 1 s"][job.FIXED]["why"] == "no quote"


def test_an_alert_the_book_never_sized_is_not_assessable_and_keeps_its_place_and_its_fixed_size_figures(tmp_path):
    path = tmp_path / "sealed.jsonl"
    job.nightly(Fake({"IN": flagged(FILLED)}), [cand("IN", weight=None)], ops(tmp_path), path)
    (r,) = lines(path)
    assert r["by_latency"]["baseline 1 s"][job.OPERATIONAL] == {
        "status": "not assessable (operational size)", "why": "no weight was recorded for this alert (the book never sized it)"}
    assert r["by_latency"]["baseline 1 s"][job.FIXED]["as_specified"]["fill"] == "full" and r["sample_index"] == 1
    assert r["status"] == "measured"                                    # not assessable is not "not measured", and not unfilled


def test_an_unexpected_error_is_recorded_by_its_type_only_and_the_event_is_tried_again(tmp_path, monkeypatch):
    api, path = Fake({"IN": flagged(FILLED)}), tmp_path / "sealed.jsonl"

    def boom(*a, **k):
        raise KeyError("secret 2.0612 inside the message")
    monkeypatch.setattr(job.sl, "mechanics", boom)
    c = job.nightly(api, [cand("IN")], ops(tmp_path), path)
    (r,) = lines(path)
    assert c["not_measured"] == 1 and r["status"] == "not measured (data)" and r["why"] == "error (KeyError)"
    assert "2.0612" not in path.read_text()
    monkeypatch.undo()
    assert job.nightly(api, [cand("IN")], ops(tmp_path), path)["written"] == 1 and lines(path)[-1]["status"] == "measured"


def test_the_sealed_file_is_readable_by_its_own_user_only(tmp_path):
    path = tmp_path / "sealed.jsonl"
    job.nightly(Fake({"IN": flagged(FILLED)}), [cand("IN")], ops(tmp_path), path)
    assert path.stat().st_mode & 0o777 == 0o600


def test_a_failure_of_the_whole_step_prints_the_error_type_and_nothing_else(monkeypatch, capsys):
    def boom():
        raise RuntimeError("fill at 2.0612 for XYZ")
    monkeypatch.setattr(job, "run_nightly", boom)
    assert job.main(["nightly"]) == 1
    out = capsys.readouterr()
    assert "RuntimeError" in out.out and "2.0612" not in out.out + out.err and "XYZ" not in out.out + out.err


def test_a_failed_request_is_not_measured_and_is_tried_again_and_a_non_member_is_decided_once(tmp_path):
    torn = {"t": f"{DAY}T15:30:09Z", "p": "x", "s": 100}          # an unreadable row inside TWO's order window
    api = Fake({"IN": flagged(FILLED), "FREE": {**flagged(FILLED), "prior_close": 2.1},
                "TWO": flagged([tr("15:30:01.5", 2.03), torn, tr("15:30:20", 2.06, 4000), tr("16:30:22", 1.9), tr("16:30:30", 1.9)])})
    path, cands = tmp_path / "sealed.jsonl", [cand("FREE", at="14:50:00"), cand("IN"), cand("TWO", at="15:30:00")]
    c1 = job.nightly(api, cands, ops(tmp_path), path)
    assert c1 == {"written": 1, "not_measured": 1, "arrived_late": 0, "selector_review": 0, "undetermined": None, "in_sample_so_far": 2}
    assert [(r["symbol"], r["status"]) for r in lines(path)] == [("FREE", "not in the sample"), ("IN", "measured"),
                                                                 ("TWO", "not measured (data)")]
    api.book["TWO"]["trades"].remove(torn)
    api.calls.clear()
    c2 = job.nightly(api, cands, ops(tmp_path), path)
    assert c2 == {"written": 1, "not_measured": 0, "arrived_late": 0, "selector_review": 0, "undetermined": None, "in_sample_so_far": 2}
    assert {s for _, s in api.calls} == {"TWO"}                       # nothing asked again about FREE or IN
    last = lines(path)[-1]
    assert (last["symbol"], last["status"], last["sample_index"]) == ("TWO", "measured", 2)


def test_the_walk_stops_where_membership_cannot_be_decided_so_the_order_is_never_guessed(tmp_path):
    api = Fake({"ONE": flagged(FILLED), "TWO": flagged(FILLED)})
    api.fail.add(("day", "ONE"))
    path = tmp_path / "sealed.jsonl"
    c = job.nightly(api, [cand("ONE"), cand("TWO", at="15:30:00")], ops(tmp_path), path)
    assert c["undetermined"] == f"ONE {DAY}" and c["written"] == 0 and c["in_sample_so_far"] == 0
    assert not path.exists() or lines(path) == []
    assert "TWO" not in {s for _, s in api.calls}


def test_the_sample_is_the_first_thirty_and_no_more(tmp_path, monkeypatch):
    monkeypatch.setattr(job, "SAMPLE_N", 1)
    api, path = Fake({"ONE": flagged(FILLED), "TWO": flagged(FILLED)}), tmp_path / "sealed.jsonl"
    c = job.nightly(api, [cand("ONE"), cand("TWO", at="15:30:00")], ops(tmp_path), path)
    assert c["in_sample_so_far"] == 1 and [r["symbol"] for r in lines(path)] == ["ONE"]


def test_the_public_line_states_counts_only():
    text = job.line({"written": 2, "not_measured": 1, "undetermined": "AAA 2026-11-24", "in_sample_so_far": 7})
    assert text.startswith("sealed variant short-ssr-limit-v1: 7 of 30 events in the sample so far; 2 measured tonight, 1 not measured (data)")
    assert "stopped at AAA 2026-11-24" in text and not any(w in text for w in ("fill", "$", "%", "gross", "net "))


def test_a_missing_prior_close_is_retried_and_never_locked_as_a_non_member_on_the_first_night(tmp_path):
    """Review 2026-11-30: a short or malformed answer for the prior closes looks exactly like a first day of trading."""
    two = flagged([tr("15:30:01.5", 2.03), tr("15:30:20", 2.06, 4000), tr("16:30:22", 1.9), tr("16:30:30", 1.9)])
    api, path = Fake({"UNK": {**flagged(FILLED), "prior_close": None}, "TWO": two}), tmp_path / "sealed.jsonl"
    cands = [cand("UNK"), cand("TWO", at="15:30:00")]
    c = job.nightly(api, cands, ops(tmp_path), path, now=f"{DAY}T22:00:00+00:00")
    assert c["undetermined"] == f"UNK {DAY}" and c["written"] == 0 and (not path.exists() or lines(path) == [])
    api.book["UNK"]["prior_close"] = 3.0                                 # the next night the answer is whole
    c = job.nightly(api, cands, ops(tmp_path), path, now="2026-11-25T22:00:00+00:00")
    assert c["written"] == 2 and [(r["symbol"], r["sample_index"]) for r in lines(path)] == [("UNK", 1), ("TWO", 2)]


# --- merge-readiness points (owner 2026-11-30) -----------------------------------------------------------------------

def test_an_event_that_turns_up_after_the_walk_passed_its_place_is_recorded_and_never_slipped_into_the_sample(tmp_path):
    """Its bars (or its receipt) were stored late, so it was not a candidate on the night the walk went by. Admitting
    it now would reorder the sample on information that arrived afterwards."""
    early = flagged([tr("14:50:01.5", 2.03), tr("14:50:20", 2.06, 4000), tr("15:50:22", 1.9), tr("15:50:30", 1.9)])
    two = flagged([tr("15:30:01.5", 2.03), tr("15:30:20", 2.06, 4000), tr("16:30:22", 1.9), tr("16:30:30", 1.9)])
    api, path = Fake({"IN": flagged(FILLED), "TWO": two, "EARLY": early}), tmp_path / "sealed.jsonl"
    job.nightly(api, [cand("IN"), cand("TWO", at="15:30:00")], ops(tmp_path), path)
    api.calls.clear()
    late = cand("EARLY", at="14:50:00")
    new = cand("NEXT", at="15:45:00")
    api.book["NEXT"] = flagged([tr("15:45:01.5", 2.03), tr("15:45:20", 2.06, 4000), tr("16:45:22", 1.9), tr("16:45:30", 1.9)])
    c = job.nightly(api, [late, cand("IN"), cand("TWO", at="15:30:00"), new], ops(tmp_path), path)
    assert c["arrived_late"] == 1 and c["written"] == 1 and c["in_sample_so_far"] == 3
    assert c["selector_review"] == 1                                      # no record shows why it was absent: surfaced
    rows = lines(path)
    assert [(r["symbol"], r.get("sample_index"), r["status"]) for r in rows] == [
        ("IN", 1, "measured"), ("TWO", 2, "measured"), ("EARLY", None, "arrived late (not in the sample)"), ("NEXT", 3, "measured")]
    assert "EARLY" not in {s for _, s in api.calls}                       # nothing was even asked about it
    again = job.nightly(api, [late, cand("IN"), cand("TWO", at="15:30:00"), new], ops(tmp_path), path)
    assert again["arrived_late"] == 0 and again["written"] == 0 and len(lines(path)) == 4      # recorded once
    assert "1 arrived after the walk had passed their place" in job.line(c)


def test_catch_up_over_several_sessions_keeps_decision_order_and_stops_at_the_thirtieth(tmp_path, monkeypatch):
    monkeypatch.setattr(job, "SAMPLE_N", 3)
    book, cands = {}, []
    for i, at in enumerate(["15:00:00", "15:10:00", "15:20:00", "15:30:00", "15:40:00"]):
        hh, mm = at[:2], at[3:5]
        book[f"S{i}"] = flagged([tr(f"{hh}:{mm}:01.5", 2.03), tr(f"{hh}:{mm}:20", 2.06, 4000), tr(f"{int(hh) + 1}:{mm}:22", 1.9), tr(f"{int(hh) + 1}:{mm}:30", 1.9)])
        cands.append(cand(f"S{i}", at=at))
    api, path = Fake(book), tmp_path / "sealed.jsonl"
    c = job.nightly(api, list(reversed(cands)) if False else cands, ops(tmp_path), path)
    assert c["in_sample_so_far"] == 3 and [(r["symbol"], r["sample_index"]) for r in lines(path)] == [("S0", 1), ("S1", 2), ("S2", 3)]
    assert not ({"S3", "S4"} & {s for _, s in api.calls})                 # beyond the boundary nothing is even fetched
    api.calls.clear()
    c = job.nightly(api, cands, ops(tmp_path), path)                      # a later night: the sample is closed
    assert c["written"] == 0 and c["in_sample_so_far"] == 3 and api.calls == [] and len(lines(path)) == 3


def test_the_public_line_is_the_same_whether_the_orders_filled_or_not(tmp_path):
    """Processing counts must not carry the sealed fill count: same events, opposite fills, identical public line."""
    filled, touched = flagged(FILLED), flagged([tr("15:00:01.5", 2.03), tr("15:00:20", 2.05, 9000)])
    out = []
    for name, book in (("a", filled), ("b", touched)):
        path = tmp_path / f"{name}.jsonl"
        c = job.nightly(Fake({"ONE": book, "TWO": {**book, "trades": [dict(r, t=r["t"].replace("T15:0", "T15:3").replace("T16:0", "T16:3")) for r in book["trades"]]}}),
                        [cand("ONE"), cand("TWO", at="15:30:00")], ops(tmp_path), path)
        out.append(job.line(c))
    assert out[0] == out[1] and "2 of 30 events in the sample so far; 2 measured tonight, 0 not measured (data)" in out[0]


def test_rows_without_a_correction_marker_are_labelled_status_unavailable_not_clean(tmp_path):
    path = tmp_path / "sealed.jsonl"
    job.nightly(Fake({"IN": flagged(FILLED)}), [cand("IN")], ops(tmp_path), path)
    m = lines(path)[0]["by_latency"]["baseline 1 s"][job.FIXED]
    assert m["corrections"].startswith("correction status unavailable") and "not verified clean" in m["corrections"]


# --- late source delivery against a selector defect (owner 2026-11-30) -----------------------------------------------

def _three(tmp_path):
    early = flagged([tr("14:50:01.5", 2.03), tr("14:50:20", 2.06, 4000), tr("15:50:22", 1.9), tr("15:50:30", 1.9)])
    api, path = Fake({"IN": flagged(FILLED), "EARLY": early}), tmp_path / "sealed.jsonl"
    job.nightly(api, [cand("IN")], ops(tmp_path), path, now=f"{DAY}T22:00:00+00:00")
    return api, path, cand("EARLY", at="14:50:00")


def test_a_late_arrival_whose_bars_were_missing_that_night_is_late_source_delivery_with_the_evidence(tmp_path):
    api, path, late = _three(tmp_path)
    hist = job.walk.history([job.walk.snapshot(f"{DAY}T22:00:01+00:00", DAY, [cand("IN")], {f"EARLY {DAY}": "no_bars"}, {})])
    c = job.nightly(api, [late, cand("IN")], ops(tmp_path), path, now="2026-11-25T22:00:00+00:00", hist=hist)
    r = lines(path)[-1]
    assert c["arrived_late"] == 1 and c["selector_review"] == 0
    assert (r["status"], r["cause"], r["why"]) == ("arrived late (not in the sample)", "late source delivery", f"not usable: no_bars (recorded {DAY})")
    ev = r["evidence"]
    assert ev["walk_passed_at"] == f"{DAY}T22:00:00+00:00" and ev["alert_row_existed_when_the_walk_passed"] is True
    assert ev["earlier_nights"] == [[f"{DAY}T22:00:01+00:00", "not usable: no_bars"]]
    assert "MISSED BY THE SELECTOR" not in job.line(c) and "1 arrived after the walk had passed" in job.line(c)


def test_a_late_arrival_that_was_a_candidate_before_or_that_nothing_explains_is_a_possible_selector_defect(tmp_path):
    api, path, late = _three(tmp_path)
    was = job.walk.history([job.walk.snapshot(f"{DAY}T22:00:01+00:00", DAY, [cand("IN"), late], {}, {})])
    c = job.nightly(api, [late, cand("IN")], ops(tmp_path), path, now="2026-11-25T22:00:00+00:00", hist=was)
    r = lines(path)[-1]
    assert c["selector_review"] == 1 and r["cause"] == "possible selector defect"
    assert r["why"] == f"it was among the candidates on {DAY} and the walk did not write it"
    assert "sample_index" not in r and [x["symbol"] for x in lines(path) if x.get("sample_index")] == ["IN"]   # sample not changed
    text = job.line(c)
    assert "⚠️ 1 of them may have been MISSED BY THE SELECTOR" in text and "the sample was not changed" in text
    api2, path2, late2 = _three(tmp_path / "b") if (tmp_path / "b").mkdir() is None else None
    c2 = job.nightly(api2, [late2, cand("IN")], ops(tmp_path / "b"), path2, now="2026-11-25T22:00:00+00:00", hist={})
    assert c2["selector_review"] == 1 and lines(path2)[-1]["why"] == "no record shows its data was missing when the walk passed"


def test_an_alert_row_recorded_after_the_walk_passed_is_late_source_delivery():
    e = cand("EARLY", at="14:50:00")
    e["received_at"] = pd.Timestamp("2026-11-25T03:00:00Z")                 # a recovered alert, written the next morning
    out = job.walk.classify(e, f"{DAY}T22:00:00+00:00", {})
    assert out["cause"] == "late source delivery" and out["why"] == "its alert row was recorded after the walk had passed"
    assert job.walk.classify(e, None, {})["cause"] == "possible selector defect"     # unknown is not an excuse


def test_the_nightly_record_of_what_was_visible_holds_no_outcome(tmp_path):
    snap = job.walk.snapshot("2026-11-25T02:32:00+00:00", DAY, [cand("IN")], {f"X {DAY}": "no_bars"}, {f"Y {DAY}": job.walk.NO_RECEIPT})
    assert set(snap) == {"at", "through_session", "candidates", "not_ok", "excluded"} and snap["candidates"] == [f"IN {DAY}"]
    path = tmp_path / "candidates.jsonl"
    job.remember(snap, path)
    job.remember(snap, path)
    assert path.stat().st_mode & 0o777 == 0o600 and len(job.seen_lines(path)) == 2
    hist = job.walk.history(job.seen_lines(path) + [{"junk": 1}, "text"])
    assert hist[f"X {DAY}"][0][1] == "not usable: no_bars" and hist[f"Y {DAY}"][0][1] == "not usable: no receipt recorded"
    assert not any(k in path.read_text() for k in ("bar_priced_net", "weight", "fill", "gross"))


def test_only_a_data_state_excuses_a_late_arrival_an_exclusion_by_rule_or_by_nothing_is_a_possible_defect():
    """Review 2026-11-30: every usable event that was not a candidate used to be recorded as "no receipt"; a later
    arrival would then have been explained away. The reasons are kept apart."""
    e = cand("EARLY", at="14:50:00")
    def night(excluded):
        return job.walk.history([job.walk.snapshot(f"{DAY}T22:00:01+00:00", DAY, [cand("IN")], {}, excluded)])
    data = job.walk.classify(e, f"{DAY}T22:00:00+00:00", night({f"EARLY {DAY}": job.walk.NO_RECEIPT}))
    assert data["cause"] == "late source delivery" and data["why"] == f"not usable: no receipt recorded (recorded {DAY})"
    for why in (job.walk.UNEXPLAINED, job.walk.RECEIVED_LATE):
        out = job.walk.classify(e, f"{DAY}T22:00:00+00:00", night({f"EARLY {DAY}": why}))
        assert out["cause"] == "possible selector defect" and out["why"].startswith(f"usable on {DAY} and left out then"), why


def test_candidates_records_the_rule_that_left_each_usable_event_out():
    ev = pd.DataFrame({"symbol": ["A", "L", "N"], "session": [DAY] * 3, "status": ["ok"] * 3, "alert_type": ["x"] * 3, "tested_net": [0.0] * 3,
                       "posted_at": pd.to_datetime([f"{DAY}T15:00:00Z", f"{DAY}T15:20:00Z", f"{DAY}T15:40:00Z"])})
    got = pd.DataFrame({"symbol": ["A", "L"], "ib_avail": [1.0, 1.0], "weight": [0.0125, 0.0125],
                        "posted_at": [f"{DAY}T15:00:00+00:00", f"{DAY}T15:20:00+00:00"],
                        "created_at": [f"{DAY}T15:00:07+00:00", f"{DAY}T15:26:30+00:00"]})
    why: dict = {}
    assert [e["symbol"] for e in job.candidates(ev, got, why)] == ["A"]
    assert why == {f"L {DAY}": job.walk.RECEIVED_LATE, f"N {DAY}": job.walk.NO_RECEIPT}


def test_two_sealed_lines_with_and_without_a_write_time_never_break_the_walk(tmp_path):
    """Review 2026-11-30: lines written before this change carry no write time; the walk must not compare None to text."""
    api, path = Fake({"IN": flagged(FILLED)}), tmp_path / "sealed.jsonl"
    old = {"variant": "short-ssr-limit-v1", "symbol": "IN", "session": "2026-11-23", "decided_at": f"{DAY}T15:00:00+00:00", "status": "not in the sample"}
    new = {**old, "session": DAY, "status": "not in the sample", "written_at": f"{DAY}T22:00:00+00:00"}
    path.write_text(json.dumps(old) + "\n" + json.dumps(new) + "\n")
    c = job.nightly(api, [cand("IN")], ops(tmp_path), path)
    assert c["undetermined"] is None and c["arrived_late"] == 0


def test_membership_asks_the_sessions_own_hours(monkeypatch):
    """2026-12-26: the membership check used a fixed 09:30-15:44 and admitted three alerts after a half day's close."""
    from sgt.fast import fade

    api = Fake({"IN": flagged(FILLED)})
    assert job.member(api, cand("IN"))[0] == "yes"
    seen = []
    monkeypatch.setattr(fade, "in_entry_window", lambda at: seen.append(at) or False)
    assert job.member(api, cand("IN")) [1]["why"] == "not an event at the baseline's entry"
    assert len(seen) == 1 and seen[0].tzinfo is not None
