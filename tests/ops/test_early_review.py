"""The registered first-25 short review, read by the runner and texted once (owner 2026-12-15: "Evaluate the first 25
using the registered definition." "Do not read extra outcomes to generate the recommendation." "If evaluation fails,
record the failure and send one actionable notice rather than a guessed result.")."""
from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone

import pytest

from sgt.fast import exec_book as eb
from sgt.ops import early_review as er
from sgt.ops import report_page
from sgt.ops import tracked_text as tt
from sgt.ops.store import OpsStore

NOW = datetime(2026, 12, 17, 2, 31, 0, tzinfo=timezone.utc)          # 21:31 ET, after the ledger run


def row(i, net, session, label="MODELED", status="ok"):
    return {"book": "short", "id": i, "session": session, "label": label, "orig": {"net": net},
            "model": {"status": status, "net": net}}


def shorts(nets, start=900):
    """Trades in the order made, two a session from 2026-12-01."""
    return [row(start + i, x, f"2026-12-{1 + i // 2:02d}") for i, x in enumerate(nets)]


def write(path, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps(r) + "\n" for r in rows))


@pytest.fixture()
def world(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(report_page, "PAGE", tmp_path / "reports/charts/report.html")
    monkeypatch.setattr(report_page, "STATE", tmp_path / "reports/charts/report.json")
    return OpsStore(tmp_path / "ops.db"), tmp_path / "ledger.jsonl", tmp_path / "reports/followups/first25_short.json"


def queued(db):
    return {k: tt.load(db, k)["text"] for k in tt.open_keys(db)}


def test_the_early_look_is_the_mean_of_the_first_25_only_and_gives_no_number_before_them(tmp_path):
    p = tmp_path / "ledger.jsonl"
    write(p, shorts([-0.08] * 24))
    e = eb.early("short", p)
    assert e == {"book": "short", "due": False, "n": 24, "need": 25, "under": -0.05, "of": 50}      # no mean at all
    write(p, shorts([-0.08] * 25 + [0.90, 0.90]))                    # two later winners lift the all-trades mean
    e = eb.early("short", p)
    assert e["due"] and e["n"] == 27 and e["mean"] == pytest.approx(-0.08) and e["crossed"] is True
    assert [t[1] for t in e["trades"]] == list(range(900, 925)) and e["awaiting"] == []
    v = eb.review("short", p)
    assert v["state"].startswith("EARLY LOOK MET") and v["mean"] == pytest.approx((-0.08 * 25 + 1.8) / 27)   # NOT the look
    assert v["mean"] > -0.05 > e["mean"]             # the number that must not stand in for the registered one


def test_the_first_25_are_the_first_made_not_the_first_written_and_flagged_trades_never_count(tmp_path):
    p = tmp_path / "ledger.jsonl"
    rows = shorts([0.01] * 25) + [row(899, -0.90, "2026-12-01"), row(50, -0.90, "2026-11-20"),
                                  row(898, -0.90, "2026-12-01", label="UNRESOLVED")]
    write(p, rows)
    e = eb.early("short", p)
    assert [t[1] for t in e["trades"]][:2] == [899, 900] and 924 not in [t[1] for t in e["trades"]]
    assert e["mean"] == pytest.approx((0.01 * 24 - 0.90) / 25) and e["n"] == 26


def test_before_25_nothing_is_read_saved_or_texted(world):
    db, led, out = world
    write(led, shorts([-0.30] * 24))
    assert er.run(db, NOW, led, out) == "not due: 24 of 25 qualifying trades"
    assert queued(db) == {} and not out.exists() and json.loads(db.flag(er.FLAG))["n"] == 24
    said, done = er.line(db)
    assert said.startswith("first-25 short review: waiting, 24 of 25 qualifying trades") and done is False
    assert "%" not in said                           # no average of the 24 anywhere


def test_a_crossed_line_asks_the_pause_question_once_in_the_owners_format(world):
    db, led, out = world
    write(led, shorts([-0.063] * 25 + [0.50]))
    assert er.run(db, NOW, led, out).startswith("READ: first 25 average -6.3%, crossed=True")
    assert queued(db) == {er.KEY: (
        "SGT short review: the first 25 qualifying trades averaged -6.3% after the model's costs. That is under the "
        "registered -5% pause line. Recommended next step: pause new alert shorts (paper) while you decide. Decision "
        "needed: pause them, or keep collecting to the 50-trade review? To pause only new alert shorts, text PAUSE "
        "SHORTS (open shorts keep their exits; nothing pauses by itself). Details: {report}")}
    saved = json.loads(out.read_text())
    assert saved["mean"] == pytest.approx(-0.063) and saved["crossed"] is True and saved["counted_now"] == 26
    assert len(saved["trades"]) == 25 and saved["trades"][-1][1] == 924 and saved["threshold"] == -0.05
    assert saved["recommended_next_step"] == "pause new alert shorts (paper) while you decide"
    assert "0.5" not in json.dumps(saved["trades"])                  # the 26th trade is in no part of the result
    for later in (1, 2, 30):                                         # later nights, restarts: nothing is sent again
        assert er.run(db, NOW + timedelta(days=later), led, out).startswith("already read")
    assert list(queued(db)) == [er.KEY] and json.loads(out.read_text())["evaluated_at"] == saved["evaluated_at"]
    page = (led.parent / "reports/charts/report.html").read_text()
    assert "Registered early look of the alert short book" in page and "#900 (2026-12-01) to #924 (2026-12-13)" in page
    assert "the early look can never keep a book" in page and "PAUSE alone stops every book" in page
    assert "To pause only NEW alert shorts, text PAUSE SHORTS" in page and "never pauses anything by itself" in page
    assert "net of modeled spread and delay" in page and "execution feasibility not established" in page
    with db.read() as c:                             # nothing was paused, sized or changed by the read
        assert c.execute("SELECT COUNT(*) FROM flags WHERE key IN ('paused','fade_off','disarmed')").fetchone()[0] == 0


def test_a_line_not_crossed_says_so_recommends_collecting_and_never_calls_the_book_good(world):
    db, led, out = world
    write(led, shorts([0.021] * 25 + [-0.90]))
    er.run(db, NOW, led, out)
    body = queued(db)[er.KEY]
    assert body == ("SGT short review: the first 25 qualifying trades averaged +2.1% after the model's costs. That is "
                    "not under the registered -5% pause line. Recommended next step: keep collecting on paper to the "
                    "50-trade review (26 of 50 so far). No decision needed from you. Details: {report}")
    assert not any(w in body.lower() for w in ("keep the book", "works", "profitable", "edge"))
    said, done = er.line(db)
    assert "average +2.1%, not under the registered -5% pause line" in said and "text queued" in said and done is False


def test_an_average_beside_the_line_is_printed_with_enough_decimals_to_agree_with_its_conclusion():
    assert er.pct(-0.0496, -0.05) == "-4.96%" and er.pct(-0.0504, -0.05) == "-5.04%"
    assert er.pct(-0.05, -0.05) == "-5.0%" and er.pct(-0.063, -0.05) == "-6.3%" and er.pct(0.0, -0.05) == "+0.0%"


def test_a_check_that_cannot_be_completed_gives_no_number_and_one_notice_however_many_nights_it_fails(world, monkeypatch):
    db, led, out = world
    write(led, shorts([-0.063] * 25))
    real = eb.review
    monkeypatch.setattr(eb, "review", lambda *a, **k: {**real(*a, **k), "state": "collecting"})     # the two disagree
    for night in range(3):
        said = er.run(db, NOW + timedelta(days=night), led, out)
        assert said.startswith("FAILED: the review's state and the first-trades average disagree")
    q = queued(db)
    assert list(q) == [er.FAIL_KEY] and not out.exists() and "%" not in q[er.FAIL_KEY]
    assert q[er.FAIL_KEY].startswith("SGT short review: the first-25 check could not be completed, so no result is given.")
    assert "Needs you: ask Claude to look at the fault" in q[er.FAIL_KEY]
    said, done = er.line(db)
    assert said.startswith("⚠️ first-25 short review: the check could not be completed") and "no result is given" in said
    monkeypatch.setattr(eb, "review", real)                          # repaired: the result goes out, once
    assert er.run(db, NOW + timedelta(days=4), led, out).startswith("READ")
    assert sorted(queued(db)) == sorted([er.FAIL_KEY, er.KEY]) and "failure" not in json.loads(db.flag(er.FLAG))


def test_a_damaged_result_or_a_fault_in_the_check_itself_is_a_failure_not_a_result(world, monkeypatch):
    db, led, out = world
    write(led, shorts([-0.063] * 24 + [-6.3]))                       # a percentage where a fraction belongs
    assert er.run(db, NOW, led, out).startswith("FAILED: a result among the first trades is not a plausible fraction")
    monkeypatch.setattr(eb, "early", lambda *a, **k: 1 / 0)
    assert er.run(db, NOW, led, out).startswith("FAILED: the check raised ZeroDivisionError")
    assert list(queued(db)) == [er.FAIL_KEY] and not out.exists()


def test_a_ledger_that_lost_its_trades_is_a_failure_not_a_quiet_wait(world):
    db, led, out = world
    write(led, shorts([-0.01] * 24))
    er.run(db, NOW, led, out)
    led.write_text("")                                               # the file is emptied or cannot be read
    assert er.run(db, NOW + timedelta(days=1), led, out).startswith(
        "FAILED: the ledger holds no qualifying trade now, 24 on an earlier night")
    assert list(queued(db)) == [er.FAIL_KEY]


def test_a_trade_priced_later_that_enters_the_first_25_is_read_again_and_texted_only_if_the_conclusion_changes(world):
    db, led, out = world
    late = row(899, None, "2026-12-01", label="UNRESOLVED", status="no_data")     # made first, not priced yet
    write(led, [late] + shorts([-0.052] * 25))
    er.run(db, NOW, led, out)
    assert "1 earlier trade still awaits pricing and could change this." in queued(db)[er.KEY]
    assert json.loads(out.read_text())["awaiting_pricing"] == [899] and "Still to be priced: #899" in er.page(
        eb.early("short", led), NOW.isoformat())
    write(led, shorts([-0.052] * 25) + [row(899, -0.06, "2026-12-01")])            # priced: a loss, same conclusion
    assert er.run(db, NOW + timedelta(days=1), led, out) == \
        "CHANGED: the first 25 trades or their results are not the ones read before; conclusion changed=False"
    assert list(queued(db)) == [er.KEY] and json.loads(out.read_text())["corrected"] is True
    assert "same conclusion, no second text" in er.line(db)[0]
    assert er.run(db, NOW + timedelta(days=2), led, out).startswith("already read")      # that change is handled once
    write(led, shorts([-0.052] * 25) + [row(899, 0.90, "2026-12-01")])             # re-priced as a large gain: flips
    assert er.run(db, NOW + timedelta(days=3), led, out).endswith("conclusion changed=True")
    q = queued(db)
    assert sorted(q) == [er.KEY, er.CHANGE_KEY + "_1"]
    assert q[er.CHANGE_KEY + "_1"].startswith("SGT short review, corrected (an earlier trade was priced later): the first 25 "
                                             "qualifying trades averaged -1.4%") and "not under the registered" in q[er.CHANGE_KEY + "_1"]
    er.run(db, NOW + timedelta(days=4), led, out)
    assert sorted(queued(db)) == [er.KEY, er.CHANGE_KEY + "_1"]


def test_a_stop_between_the_saved_result_and_its_queue_still_sends_it_once(world, monkeypatch):
    db, led, out = world
    write(led, shorts([-0.063] * 25))
    calls = []
    monkeypatch.setattr(tt, "queue", lambda *a, **k: calls.append(a[1]) or (_ for _ in ()).throw(KeyboardInterrupt()))
    with pytest.raises(KeyboardInterrupt):                           # the job is killed after the save
        er.run(db, NOW, led, out)
    monkeypatch.undo()
    monkeypatch.chdir(led.parent)
    assert out.exists() and queued(db) == {}
    assert er.run(db, NOW + timedelta(minutes=30), led, out).startswith("already read")
    assert list(queued(db)) == [er.KEY] and "-6.3%" in queued(db)[er.KEY]


def test_past_the_review_point_the_early_look_defers_to_the_review(world):
    db, led, out = world
    write(led, shorts([-0.063] * 50))
    er.run(db, NOW, led, out)
    assert "Recommended next step: read the 50-trade review in the nightly report: it is due and it decides. No " \
           "decision needed on this early look." in queued(db)[er.KEY]


def test_the_review_section_is_on_the_page_only_once_written_and_survives_the_nightly_rebuild(world):
    db, led, out = world
    report_page.update(db, "night", "tonight's report", NOW)
    assert "Registered early look" not in report_page.PAGE.read_text()
    write(led, shorts([-0.063] * 25))
    er.run(db, NOW, led, out)
    report_page.update(db, "night", "the next night's report", NOW + timedelta(days=1))
    page = report_page.PAGE.read_text()
    assert page.index("Registered early look of the alert short book") < page.index("Nightly report, in full")
    assert "the next night&#x27;s report" in page and "average -6.3% a trade" in page
    with pytest.raises(AssertionError):
        assert report_page.update(db, "nonsense", "x", NOW)          # an unknown kind is still refused (False, logged)
