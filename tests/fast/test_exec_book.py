"""The reconciled ledger's reader (execution model v1): the forward sample, the nightly line, the registered review."""
from __future__ import annotations

import json

import pytest

from sgt.fast import exec_book as eb


def write(path, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps(r) + "\n" for r in rows))


def row(book, i, net, orig=None, label="MODELED", stress=None, session="2026-11-23"):
    return {"book": book, "id": i, "session": session, "label": label, "orig": {"net": orig},
            "model": {"status": "ok", "net": net, "stress_extreme_net": stress}}


MIXED = [0.12] * 10 + [-0.04] * 10 + [-0.044] * 10      # three days: one good, two bad; average +1.2%


def many(book, nets, start=0, per_day=3):
    """Trades in order, ``per_day`` a session, from 2026-11-23 on."""
    return [row(book, start + i, x, session=f"2026-12-{1 + i // per_day:02d}") for i, x in enumerate(nets)]


def test_no_file_an_empty_file_or_a_damaged_file_is_no_line(tmp_path):
    p = tmp_path / "ledger.jsonl"
    assert eb.rows(p) == [] and eb.line(p) is None
    p.write_text("not json\n{\"book\": \"short\"}\n[1, 2]\n")
    assert eb.rows(p) == [] and eb.line(p) is None


def test_summary_keeps_modeled_apart_from_flagged_and_the_last_line_per_trade_wins(tmp_path):
    p = tmp_path / "ledger.jsonl"
    write(p, [row("short", 1, 0.10, 0.12), row("short", 2, -0.20, -0.21, stress=-0.30),
              row("short", 3, 0.50, 0.33, label="UNRESOLVED"), row("short", 1, 0.08, 0.12),      # id 1 written again
              row("long", 7, -0.05, -0.04, stress=-0.09), {"book": "other", "id": 9}])
    s = eb.summary(p)
    assert s["short"]["trades"] == 3 and s["short"]["modeled"] == 2 and s["short"]["unresolved"] == 1
    assert s["short"]["model"] == pytest.approx((0.08 - 0.20) / 2)          # the flagged +50% is NOT in the average
    assert s["short"]["original"] == pytest.approx((0.12 - 0.21) / 2)
    assert s["short"]["stress"] == pytest.approx((0.08 - 0.30) / 2)         # a trade with no stop keeps its modeled net
    assert s["long"]["modeled"] == 1 and s["long"]["se"] is None


def test_trades_before_the_forward_sample_never_count_for_the_line_or_the_review(tmp_path):
    p = tmp_path / "ledger.jsonl"
    old = [row("short", i, 0.30, session="2026-11-20") for i in range(60)]            # the re-priced history
    write(p, old)
    assert eb.line(p) is None and eb.review("short", p) == {"state": "collecting", "n": 0, "mean": None, "lower": None,
                                                              "sessions": 0}
    write(p, old + [row("short", 100, -0.10, -0.09), row("short", 101, 0.20, 0.1, "UNRESOLVED")])
    t = eb.line(p)
    # 2026-11-24: the line names the last session it covers (the ledger is written after the summary that shows it)
    # owner 2026-12-09: the label for the unresolved broker approval, order feasibility and costs is on the line
    # owner 2026-12-10: what the model's figure holds and what it leaves out, in his words, on the same line
    assert t.startswith("executable baseline since 11-23, trades through 11-23 (a model, not fills; net of modeled "
                        "spread and delay (shorts also net of an assumed 0.5% locate); excludes listed fees, impact, "
                        "and depth effects; a quote-based price is not proof of a fill; execution feasibility not "
                        "established; a research ledger, not stop protection): ")
    from sgt.fast.est_costs import LOCATE
    assert f"{LOCATE:.1%}" in eb.COSTS                       # the label names the locate the model really takes off
    write(p, old + [row("short", 100, -0.10, -0.09), row("long", 7, 0.01, session="2026-11-25")])
    assert eb.line(p).startswith("executable baseline since 11-23, trades through 11-25 (")
    assert "shorts 1 of 50 with no exclusion flag: -10.0% a trade at real quotes (original record -9.0%)" in t
    assert "1 flagged (no listed shares or price test) and not counted; review: collecting" in t


def test_non_numbers_are_never_averaged(tmp_path):
    p = tmp_path / "ledger.jsonl"
    write(p, [row("short", 1, 0.10, None), row("short", 2, "x", 0.1), row("short", 3, True, 0.1)])
    s = eb.summary(p)["short"]
    assert s["modeled"] == 1 and s["model"] == pytest.approx(0.10) and s["original"] is None
    assert eb.review("short", p)["n"] == 1


# ---- the registered review (exec_baseline_2026-11-21.md, section 6) ----
def test_long_retires_at_30_when_the_average_is_at_or_under_zero_and_only_the_first_30_count(tmp_path):
    p = tmp_path / "ledger.jsonl"
    write(p, many("long", [-0.02] * 29))
    assert eb.review("long", p)["state"] == "collecting"
    write(p, many("long", [-0.02] * 30 + [0.50] * 10))                     # later winners cannot rescue the sample
    v = eb.review("long", p)
    assert v["state"] == "RETIRE" and v["n"] == 30 and v["mean"] == pytest.approx(-0.02)
    write(p, many("long", [0.01, -0.01] * 15))                             # exactly zero: retire
    assert eb.review("long", p)["state"] == "RETIRE"


def test_keep_needs_a_positive_average_and_a_lower_bound_above_the_floor(tmp_path):
    p = tmp_path / "ledger.jsonl"
    write(p, many("long", [0.02, 0.03, 0.025] * 10))                       # steady: bound far above -1%
    v = eb.review("long", p)
    assert v["state"].startswith("KEEP") and v["lower"] > 0.02 and v["sessions"] == 10
    write(p, many("long", MIXED, per_day=10))                              # +1.2% average carried by ONE good day of three
    v = eb.review("long", p)
    assert v["mean"] > 0 and v["lower"] < -0.01 and v["state"].startswith("INCONCLUSIVE")   # without that day: negative


def test_the_lower_bound_resamples_days_not_trades(tmp_path):
    # the same 30 results: spread over 30 days the bound is tight; packed into 2 days it is wide
    nets = [0.05, -0.03] * 15
    assert eb._bound([f"d{i}" for i in range(30)], nets) > eb._bound(["a"] * 15 + ["b"] * 15, sorted(nets))
    assert eb._bound(["a"] * 30, nets) is None                             # one session: no bound, so never "keep"
    p = tmp_path / "ledger.jsonl"
    write(p, many("long", [0.02] * 30, per_day=30))
    assert eb.review("long", p)["state"].startswith("INCONCLUSIVE")


def test_an_inconclusive_review_is_extended_once_and_then_final(tmp_path):
    p = tmp_path / "ledger.jsonl"
    mixed = MIXED
    write(p, many("long", mixed + [0.0] * 29, per_day=10))                 # 59 trades: still extended
    assert eb.review("long", p)["state"].startswith("INCONCLUSIVE")
    write(p, many("long", mixed + [0.0] * 30, per_day=10))                 # 60: final
    v = eb.review("long", p)
    assert v["n"] == 60 and v["state"].startswith("NOT ESTABLISHED")
    write(p, many("long", mixed + [-0.05] * 30, per_day=10))
    assert eb.review("long", p)["state"] == "RETIRE"
    write(p, many("long", mixed + [0.0] * 5, per_day=10))                  # the date ends the extension too
    assert eb.review("long", p, today="2027-02-26")["state"].startswith("INCONCLUSIVE")
    assert eb.review("long", p, today="2027-02-27")["state"].startswith("NOT ESTABLISHED")


def test_the_final_date_judges_a_book_that_never_reached_its_count(tmp_path):
    p = tmp_path / "ledger.jsonl"
    write(p, many("short", [-0.03] * 12))
    assert eb.review("short", p, today="2027-02-27")["state"] == "RETIRE"
    write(p, many("short", [-0.03] * 9))
    assert eb.review("short", p, today="2027-02-27")["state"].startswith("NOT ESTABLISHED: too few")
    assert eb.review("short", p, today="2026-12-31")["state"] == "collecting"


def test_short_thresholds_and_the_one_early_look(tmp_path):
    p = tmp_path / "ledger.jsonl"
    write(p, many("short", [-0.02] * 50))
    assert eb.review("short", p)["state"] == "RETIRE"                      # at -2%
    write(p, many("short", [-0.01] * 50))
    assert eb.review("short", p)["state"].startswith("INCONCLUSIVE")       # between -2% and 0: neither
    write(p, many("short", [0.03, 0.04] * 25))
    assert eb.review("short", p)["state"].startswith("KEEP")
    write(p, many("short", [-0.06] * 25))
    assert eb.review("short", p)["state"].startswith("EARLY LOOK MET")
    write(p, many("short", [-0.06] * 24))
    assert eb.review("short", p)["state"] == "collecting"                  # not before the 25th trade
    write(p, many("short", [-0.04] * 25 + [-0.30] * 5))
    assert eb.review("short", p)["state"] == "collecting"                  # the look reads the FIRST 25 only, once
    write(p, many("long", [-0.04] * 15))
    assert eb.review("long", p)["state"].startswith("EARLY LOOK MET")


def test_flagged_trades_never_enter_the_review(tmp_path):
    p = tmp_path / "ledger.jsonl"
    write(p, many("short", [-0.03] * 50) + [row("short", 900 + i, 0.40, label="UNRESOLVED", session="2026-12-01") for i in range(40)])
    v = eb.review("short", p)
    assert v["state"] == "RETIRE" and v["n"] == 50 and v["mean"] == pytest.approx(-0.03)


# ---- 2026-12-08 (owner, fade 480): a counted trade outside the tested population stays counted, and is named ----
def test_a_marked_trade_stays_in_the_registered_sample_and_the_line_says_so(tmp_path):
    """JZ 2026-11-24 (#480) was shorted on an alert posted after the stock's registered news event of the day. The
    registration's sample is session, MODELED label and order made: nothing excludes it. The review is what it was;
    the line names the trade and gives the COUNT without it, with no second average before the review is read."""
    p = tmp_path / "ledger.jsonl"
    write(p, [row("short", 443, -0.034), row("short", 480, 0.218, session="2026-11-24"),
              row("short", 489, -0.205, session="2026-11-24")])
    was, plain = eb.review("short", p), eb.line(p)
    t = eb.line(p, None, {"short": {480}})
    assert eb.review("short", p) == was and was["n"] == 3                       # membership and result untouched
    assert t.startswith(plain.split("; 0 flagged")[0])                          # the registered figures read the same
    assert ("; 1 of the counted (#480) was taken on an alert posted after the stock's registered event of the day (a "
            "news alert, or an alert refused for borrow): outside the tested population, and skipped by the live rule "
            "(since 12-07 after a news event, since 12-09 after a borrow refusal). Counted, as the registration "
            "defines the sample; without it 2 trades (a diagnostic, never the review); 0 flagged") in t
    assert "averaging" not in t                                                 # no number beside the review early
    assert eb.mismatch("short", p, {480}) == {"ids": [480], "n": 2, "mean": None}
    assert eb.line(p, None, {"short": set()}) == plain == eb.line(p, None, {"long": {480}})


def test_only_trades_the_review_reads_are_named_whatever_their_result(tmp_path):
    """The mark is applied by the membership rule, never by outcome: a marked short that is flagged (CHGA #800) or
    older than the sample (AMIX #127, GMM #365) is not counted and so not named; a marked LOSER is named like a
    marked winner."""
    p = tmp_path / "ledger.jsonl"
    write(p, [row("short", 127, -0.221, session="2026-11-10"), row("short", 365, 0.32, label="UNRESOLVED", session="2026-11-18"),
              row("short", 443, -0.034), row("short", 800, -0.209, label="UNRESOLVED", session="2026-12-07"),
              row("short", 801, -0.30, session="2026-12-07")])
    assert eb.mismatch("short", p, {127, 365, 800}) is None
    assert "registered event of the day" not in eb.line(p, None, {"short": {127, 365, 800}})
    assert eb.mismatch("short", p, {127, 365, 800, 801}) == {"ids": [801], "n": 1, "mean": None}


def test_the_diagnostic_average_appears_only_when_the_review_itself_is_read(tmp_path):
    p = tmp_path / "ledger.jsonl"
    nets = [0.20] + [-0.03] * 49 + [0.50] * 5                                   # 55 counted; the review reads the first 50
    write(p, many("short", nets))
    was = eb.review("short", p)
    m = eb.mismatch("short", p, {0, 52})                                        # 52 is beyond the reviewed 50
    assert was["state"] == "RETIRE" and was["n"] == 50
    assert m["ids"] == [0] and m["n"] == 49 and m["mean"] == pytest.approx(-0.03)
    t = eb.line(p, None, {"short": {0, 52}})
    assert "without it 49 trades averaging -3.0% (a diagnostic, never the review)" in t and t.endswith("review: RETIRE")
    assert eb.review("short", p) == was                                         # the verdict is the registered one
    write(p, many("short", [-0.06] * 25))                                       # the early look reads one number only
    assert eb.review("short", p)["state"].startswith("EARLY LOOK MET")
    assert eb.mismatch("short", p, {3}) == {"ids": [3], "n": 24, "mean": None}


# ---- the registered early look, exactly (owner 2026-12-12) ----
def test_the_early_look_reads_the_first_25_shorts_made_once_and_nothing_else(tmp_path):
    p = tmp_path / "ledger.jsonl"
    first = [-0.051] * 25                                                  # average just under the -5% line
    for n_more, later in ((0, []), (1, [0.90]), (20, [0.90] * 20), (24, [-0.90] * 24)):
        write(p, many("short", first + later))
        v = eb.review("short", p)
        assert v["state"] == "EARLY LOOK MET: pause for a decision (owner)" and v["n"] == 25 + n_more
    for later in ([], [-0.90] * 24):                                       # exactly -5% is not under it, whatever follows
        write(p, many("short", [-0.05] * 25 + later))
        assert eb.review("short", p)["state"] == "collecting"
    write(p, many("short", [-0.90] * 24))                                  # never before the 25th trade, however bad
    assert eb.review("short", p)["state"] == "collecting"
    write(p, many("short", [-0.90] * 21))                                  # where the short review stands today: 21
    assert eb.review("short", p) == {"state": "collecting", "n": 21, "mean": pytest.approx(-0.90), "lower": None, "sessions": 7}
    write(p, many("short", [0.30] * 49))                                   # the early look can never keep a book
    assert eb.review("short", p)["state"] == "collecting"


def test_trades_are_read_in_the_order_they_were_made_when_row_numbers_reach_1000(tmp_path):
    p = tmp_path / "ledger.jsonl"
    day = "2026-12-15"
    # 24 earlier shorts at -5.2%, then one session with rows 998, 999, 1000, 1001: by their text, 1000 and 1001 come
    # before 998, and the 25th trade would be row 1000 (+90%) in place of row 998 (-5.2%)
    rows = many("short", [-0.052] * 24, start=900) + [row("short", 998, -0.052, session=day),
                                                       row("short", 999, -0.052, session=day),
                                                       row("short", 1000, 0.90, session=day),
                                                       row("short", 1001, 0.90, session=day)]
    write(p, rows)
    assert [i for _, i, _ in eb._sample("short", p)][-4:] == [998, 999, 1000, 1001]
    assert eb.review("short", p)["state"].startswith("EARLY LOOK MET")     # the first 25 made: all at -5.2%
    write(p, list(reversed(rows)))                                         # the file's own order does not matter
    assert [i for _, i, _ in eb._sample("short", p)][-4:] == [998, 999, 1000, 1001]
    # every id of one width orders exactly as before (no recorded order changes)
    ids = [480, 502, 617, 898, 907, 909, 911, 936]
    assert sorted(ids, key=eb._made) == sorted(ids, key=str)
    assert sorted(["b7", 12, "9", "a1"], key=eb._made) == ["9", 12, "a1", "b7"]


def test_the_review_reads_a_file_and_touches_no_size_flag_or_book(tmp_path):
    """No automatic sizing restoration: the review is a pure reading of the ledger. It imports nothing that sizes a
    trade and nothing in the sizing path reads it; full size returns only on the owner's word (``live_monitor``)."""
    import ast
    from pathlib import Path

    root = Path(eb.__file__).resolve().parents[3]
    tree = ast.parse(Path(eb.__file__).read_text())
    mods = {n.module for n in ast.walk(tree) if isinstance(n, ast.ImportFrom) and n.module} | \
           {a.name for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names}
    assert not {m for m in mods if "live_monitor" in m or "ops.store" in m or m.endswith("fade") or "brokers" in m}
    src = Path(eb.__file__).read_text()
    assert "set_flag" not in src and "SCALE_FLAG" not in src
    for rel in ("src/sgt/learning/live_monitor.py", "src/sgt/fast/fade.py", "scripts/fade_live.py"):
        assert "exec_book" not in (root / rel).read_text()                 # nothing that sizes a trade reads the review
    from sgt.learning import live_monitor as lm
    assert "full size returns only on the owner's explicit word" in lm.RESTORE


# ---- reconciliation of an import (audit 2026-11-22) ----
def test_reconcile_names_what_is_missing_extra_unpriced_and_superseded(tmp_path):
    p = tmp_path / "ledger.jsonl"
    assert eb.reconcile({"short": {1, 2}, "long": set()}, p) == {
        "short": {"expected": 2, "held": 0, "missing": [1, 2], "extra": [], "no_data": []},
        "long": {"expected": 0, "held": 0, "missing": [], "extra": [], "no_data": []}, "superseded_lines": 0, "ok": False}
    bad = {**row("short", 2, None), "model": {"status": "no_data"}}
    write(p, [row("short", 1, 0.1), bad, row("short", 2, -0.1), row("short", 9, 0.0), row("long", 5, 0.0)])
    r = eb.reconcile({"short": {1, 2, 3}, "long": {5}}, p)
    assert r["short"] == {"expected": 3, "held": 3, "missing": [3], "extra": [9], "no_data": []}       # 2 was retried: priced
    assert r["long"]["held"] == 1 and r["superseded_lines"] == 1 and r["ok"] is False
    write(p, [row("short", 1, 0.1), row("short", 1, 0.1), row("short", 2, 0.2), bad, row("long", 5, 0.0)])
    r = eb.reconcile({"short": {1, 2}, "long": {5}}, p)
    assert r["ok"] is True and r["superseded_lines"] == 2 and r["short"]["no_data"] == [2]             # last line wins: unpriced


def test_importing_twice_changes_nothing_the_reader_sees(tmp_path):
    p = tmp_path / "ledger.jsonl"
    once = [row("short", 1, 0.1), row("short", 2, -0.2), row("long", 5, 0.03)]
    write(p, once)
    before = (eb.summary(p), eb.reconcile({"short": {1, 2}, "long": {5}}, p)["ok"])
    write(p, once + once)                                                   # the same import appended again
    assert (eb.summary(p), eb.reconcile({"short": {1, 2}, "long": {5}}, p)["ok"]) == before


def test_the_line_labels_thin_quotes_and_delay_sensitive_trades_without_touching_the_average(tmp_path):
    """2026-11-24: JZ's cover met a quote smaller than the order ("thin"), and GLXG read -20.5% with the 1 s delay
    and +6.0% with the 5 s one. Both are labels on the counted trades; the average, the review and the sample are
    what they were, and neither delay is picked."""
    p = tmp_path / "ledger.jsonl"
    plain = [row("short", 1, -0.034, -0.065), row("short", 2, 0.218, 0.246), row("short", 3, -0.205, -0.212)]
    write(p, plain)
    before, was = eb.line(p), eb.review("short", p)
    assert "smaller than the order" not in before and "change" not in before
    write(p, [plain[0], {**plain[1], "flags": ["thin", "borrow_conflict"], "stress_latency_net": 0.234},
              {**plain[2], "stress_latency_net": 0.0596}, row("short", 4, 0.3, 0.3, "UNRESOLVED") | {"flags": ["thin", "ssr"],
                                                                                                  "stress_latency_net": -0.1}])
    assert eb.sensitivity(p, eb.REVIEW_FROM) == {"short": {"thin": 1, "flips": 1}, "long": {"thin": 0, "flips": 0}}
    t = eb.line(p)
    assert ("shorts 3 of 50 with no exclusion flag: -0.7% a trade at real quotes (original record -1.0%), -0.7% with "
            "stops at the worst price of their minute; 1 filled against a quote smaller than the order (assumed filled "
            "in full at that quote); 1 changes sign with a 5 s delay in place of 1 s (both kept as sensitivity, neither "
            "chosen); 1 flagged") in t
    assert eb.review("short", p) == was and "+6.0%" not in t and "5.96" not in t      # no favourable figure is shown


def test_an_incomplete_ledger_says_so(tmp_path):
    p = tmp_path / "ledger.jsonl"
    write(p, [row("short", 1, 0.1)])
    assert eb.behind({"short": {1}, "long": set()}, p) == ""
    write(p, [row("short", 1, 0.1), {**row("long", 7, None), "model": {"status": "no_data"}, "label": "UNRESOLVED"}])
    assert eb.behind({"short": {1, 2, 3}, "long": {7}}, p) == ("; ⚠️ ledger incomplete: 2 settled trades of earlier "
                                                              "sessions not in the ledger yet, 1 written without market "
                                                              "data, to be priced again")
    assert eb.behind({"short": {5}, "long": set()}, tmp_path / "none.jsonl").startswith("; ⚠️ ledger incomplete: 1 settled trade of")


def test_the_booked_reference_of_a_long_is_set_beside_the_official_offer_and_enters_no_average(tmp_path):
    p = tmp_path / "ledger.jsonl"
    q = lambda gap, age, covers: {"feed": "official", "ask_vs_booked": gap, "age_s": age, "covers_order": covers}  # noqa: E731
    rows = [{**row("long", 1, -0.02, session="2026-11-25"), "entry_quote": q(0.016, 0.4, True)},
            {**row("long", 2, 0.03, session="2026-11-25"), "entry_quote": q(-0.002, 2.0, False)},
            {**row("long", 3, 0.01, session="2026-11-27"), "entry_quote": q(0.010, 1.0, True)},
            {**row("long", 4, 0.01, session="2026-11-27"), "entry_quote": {"note": "no official offer at the booking"}},
            {**row("long", 5, 0.01, session="2026-11-27")},                                    # written before the field
            {**row("long", 6, 0.01, session="2026-11-24"), "entry_quote": q(0.5, 1.0, True)},  # before GAP_FROM
            {**row("short", 7, 0.01, session="2026-11-25"), "entry_quote": q(0.5, 1.0, True)}, # not a long
            {**row("long", 8, 0.01, session="2026-11-25"), "entry_quote": q("0.4", 1.0, True)}]  # a string is no number
    write(p, rows)
    g = eb.reference_gap(p)
    assert (g["n"], g["thin"], g["unread"]) == (3, 1, 3) and g["median"] == 0.010 and g["age"] == 1.0
    assert g["mean"] == pytest.approx((0.016 - 0.002 + 0.010) / 3)
    assert eb.reference_gap_line(p) == (
        "long entries since 11-25, booked reference against the official offer at the booking (a quote, not a fill): "
        "3 longs, the offer averaged +0.8% from the booked price (median +1.0%), quote age median 1.0 s; 1 of 3 offered "
        "fewer shares than the order; 3 with no quote read")
    before = (eb.summary(p, since=eb.REVIEW_FROM), eb.review("long", p, "2026-11-27"), eb.line(p, "2026-11-27"))
    write(p, [{k: v for k, v in r.items() if k != "entry_quote"} for r in rows])
    assert (eb.summary(p, since=eb.REVIEW_FROM), eb.review("long", p, "2026-11-27"), eb.line(p, "2026-11-27")) == before
    assert eb.reference_gap_line(p) is None and eb.reference_gap_line(tmp_path / "none.jsonl") is None
    write(p, rows[:1])
    assert eb.reference_gap_line(p) == (
        "long entries since 11-25, booked reference against the official offer at the booking (a quote, not a fill): "
        "1 long, the offer was +1.6% from the booked price, quote age 0.4 s; 0 of 1 offered fewer shares than the order")


def test_the_nightly_line_carries_the_registered_label_of_the_price_test_class(tmp_path):
    """2026-12-26: only from the stored single read; absent, oversized or unreadable = no label, never a guess."""
    import json

    p, reads = tmp_path / "ledger.jsonl", tmp_path / "ssr"
    reads.mkdir()
    write(p, [row("short", 100, -0.10, -0.09)])
    assert "price-test shorts" not in eb.line(p, ssr_reads=reads) and eb.ssr_label(reads) is None
    fig = {"fills": 24, "full_fills": 24, "net_per_filled_trade": -0.00004, "per_alert_unfilled_at_0": {"mean": None}}
    rep = {"variant": "short-ssr-limit-v1", "read_on": "2026-12-25", "label": "locate assumed 0.5%", "sample": {"events": 30},
           "fixed_research_size": {"all_events": {"as_written": {"figures": fig},
                                                  "as_specified": {"figures": {**fig, "fills": 22, "full_fills": 19}}}}}
    (reads / "read_2026-12-25.json").write_text(json.dumps(rep))
    t = eb.line(p, ssr_reads=reads)
    assert t.endswith("price-test shorts (never counted above): not sellable as the baseline assumes; at a limit at the offer "
                      "(locate assumed 0.5%): filled 24 of 30 as written and 22 as specified (19 in full), -0.0% / -0.0% per "
                      "filled trade with a known exit, per alert not established; the registered follow-up condition was not "
                      "established (single read 2026-12-25)")
    (reads / "read_2026-12-25.json").write_text("{not json")
    assert eb.ssr_label(reads) is None and "price-test shorts" not in eb.line(p, ssr_reads=reads)
    assert eb.ssr_label(tmp_path / "absent") is None
