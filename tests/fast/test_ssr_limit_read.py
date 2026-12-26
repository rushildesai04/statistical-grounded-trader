"""Variant short-ssr-limit-v1: the single read, on SYNTHETIC sealed records only (no real event is evaluated here)."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
import ssr_limit_read as cmd  # noqa: E402
from sgt.fast import ssr_limit_read as rd  # noqa: E402


def side(written="full", spec="full", frac=1.0, gross=0.06, reason="60 min", status="ok", order=True, touch=None):
    def f(kind, fr=None):
        out = {"fill": kind}
        if fr is not None:
            out["fraction"] = fr if kind != "none" else 0.0
        if kind != "none":
            out["outcome"] = {"status": status, "gross": gross, "reason": reason} if status == "ok" else {"status": status}
        return out
    return {"order": order, "bid": 2.00, "ask": 2.04, "as_written": f(written), "as_specified": f(spec, frac),
            "sensitivity_at_or_above": f(touch or written)}


def rec(i, session=None, status="measured", on_list=True, would=0.01, assessable=False, **kw):
    r = {"variant": "short-ssr-limit-v1", "symbol": f"S{i:02d}", "session": session or f"2026-12-{1 + (i % 20):02d}",
         "sample_index": i, "status": status, "on_list": on_list, "bar_priced_net": would,
         "operational": {"assessable": assessable, "why": "the book's value at the decision was not recorded at the time"}}
    if status == "measured":
        r["by_latency"] = {"baseline 1 s": {"fixed research size": side(**kw)}, "stress 5 s": {"fixed research size": side(**kw)}}
    else:
        r["why"] = "quotes: status 500"
    return r


def sample(n=30, **kw):
    return [rec(i, **kw) for i in range(1, n + 1)]


def test_the_lower_bound_is_seeded_resampling_of_whole_sessions():
    vals, ses = [0.02, 0.02, 0.02, 0.02], ["a", "a", "b", "c"]
    assert rd.lower_bound(vals, ses) == pytest.approx(0.02)
    assert rd.lower_bound([0.1, -0.1], ["a", "a"]) is None                      # one session: no bound
    mixed = rd.lower_bound([0.10, -0.05, 0.02, 0.01], ["a", "b", "c", "d"])
    assert mixed == rd.lower_bound([0.10, -0.05, 0.02, 0.01], ["a", "b", "c", "d"]) and -0.05 <= mixed < 0.02
    spread = rd.lower_bound([0.3, 0.3, -0.2], ["a", "a", "b"])                  # a day's trades move together
    assert spread == pytest.approx(-0.2)


def test_the_governing_figure_keeps_unfilled_events_at_zero_and_a_partial_fill_at_its_fraction():
    ev = [rd._event(r, r["by_latency"]["baseline 1 s"]["fixed research size"], "as_specified") for r in (
        rec(1, gross=0.10), rec(2, spec="partial", frac=0.5, gross=0.10), rec(3, written="none", spec="none"), rec(4, gross=-0.20, reason="stop"))]
    f = rd.figures(ev)
    assert f["events"] == 4 and f["fills"] == 3 and f["full_fills"] == 2 and f["partial_fills"] == 1 and f["fill_rate"] == 0.75
    assert f["net_per_filled_trade"] == pytest.approx((0.095 + 0.095 - 0.205) / 3)
    assert f["per_alert_unfilled_at_0"]["mean"] == pytest.approx((0.095 + 0.5 * 0.095 + 0.0 - 0.205) / 4)
    assert f["per_alert_unfilled_at_would_have"]["mean"] == pytest.approx((0.095 + 0.5 * 0.095 + 0.01 - 0.205) / 4)
    assert f["share_stopped"] == pytest.approx(1 / 3) and f["worst_trade"] == pytest.approx(-0.205)
    assert f["median_spread_at_the_order"] == pytest.approx(0.04 / 2.02)


def test_the_locate_charge_on_shares_sold_and_on_every_order_and_the_break_even():
    ev = [rd._event(r, r["by_latency"]["baseline 1 s"]["fixed research size"], "as_written") for r in (
        rec(1, gross=0.10, session="a"), rec(2, written="none", spec="none", session="b"), rec(3, gross=0.02, session="c"))]
    sold = rd.figures(ev, 0.02)["per_alert_unfilled_at_0"]["mean"]
    every = rd.figures(ev, 0.02, per_order=True)["per_alert_unfilled_at_0"]["mean"]
    assert sold == pytest.approx((0.08 + 0.0 + 0.0) / 3) and every == pytest.approx((0.08 - 0.02 + 0.0) / 3)
    be = rd.break_even(ev)
    assert be["mean_zero_at"] == pytest.approx(0.06)                            # (0.10 + 0.02) / 2 fills
    assert rd.figures(ev, be["mean_zero_at"])["per_alert_unfilled_at_0"]["mean"] == pytest.approx(0.0, abs=1e-12)
    assert be["lower_bound_zero_at"] is not None and 0.0 < be["lower_bound_zero_at"] < 0.06
    lb = rd.figures(ev, be["lower_bound_zero_at"])["per_alert_unfilled_at_0"]["lower_bound"]
    assert abs(lb) < 1e-6


def test_a_fixed_arm_that_meets_everything_still_leaves_the_follow_up_not_established_while_the_operational_arm_is_inconclusive():
    r = rd.report(sample(gross=0.08), "2027-01-15")
    fx = r["fixed_research_size"]
    assert r["due"] is True and r["sample"] == {"events": 30, "of": 30, "measured": 30, "not_measured": [], "sessions": 20,
                                                "complete": True, "arrived_late_not_in_the_sample": [], "possible_selector_defects": []}
    assert fx["state"] == "MET" and all(fx["threshold"]["conditions"].values())
    assert r["operational_size"]["state"].startswith("INCONCLUSIVE") and len(r["operational_size"]["not_assessable"]) == 30
    assert r["may_a_follow_up_be_proposed"].startswith("NOT ESTABLISHED: the operational size arm is inconclusive")
    assert "failed" not in json.dumps(r["operational_size"]).replace("not reported as failed", "")
    assert r["label"] == "locate assumed 0.5%" and "Not evidence of an edge" in r["what_passing_would_mean"]
    assert set(fx["all_events"]["as_written"]["by_locate_charge"]) == {"0.5%", "1.0%", "2.0%", "5.0%"}
    assert fx["events_on_the_lendable_list"]["n"] == 30 and "figures" in fx["stress_5s_latency_labelled"]["as_specified"]


def test_too_few_full_fills_or_a_bound_at_or_under_zero_is_not_met():
    few = sample(gross=0.08)
    for r in few[:20]:
        r["by_latency"]["baseline 1 s"]["fixed research size"] = side(written="none", spec="none")
    out = rd.report(few, "2027-01-15")
    assert out["fixed_research_size"]["state"] == "NOT MET"
    assert out["fixed_research_size"]["threshold"]["conditions"]["as_specified: at least 15 full fills"] is False
    assert out["may_a_follow_up_be_proposed"].startswith("NOT MET: the fixed research size arm")
    partial = rd.report(sample(spec="partial", frac=0.9, gross=0.08), "2027-01-15")       # 30 partial fills: not full fills
    assert partial["fixed_research_size"]["threshold"]["conditions"]["as_specified: at least 15 full fills"] is False
    losing = rd.report(sample(gross=-0.03), "2027-01-15")
    assert losing["fixed_research_size"]["state"] == "NOT MET"
    thin = rd.report(sample(gross=0.008), "2027-01-15")                                    # above 0 at 0.5%, not at 1%
    c = thin["fixed_research_size"]["threshold"]["conditions"]
    assert c["as_written: lower bound above 0 at the assumed 0.5%"] is True and c["as_written: lower bound above 0 at 1% (Amendment 2)"] is False


def test_unknown_is_never_a_pass_a_not_measured_event_or_an_unresolved_exit_makes_it_not_established():
    s = sample(gross=0.08)
    s[4] = rec(5, status="not measured (data)")
    r = rd.report(s, "2027-01-15")
    assert r["sample"]["complete"] is False and r["sample"]["not_measured"] == ["S05 2026-12-06: quotes: status 500"]
    assert r["fixed_research_size"]["state"] == "NOT ESTABLISHED (incomplete)" and r["may_a_follow_up_be_proposed"].startswith("NOT ESTABLISHED")
    s = sample(gross=0.08)
    s[7] = rec(8, status="measured", **{"gross": 0.0})
    s[7]["by_latency"]["baseline 1 s"]["fixed research size"] = side(status="unresolved")
    r = rd.report(s, "2027-01-15")
    assert r["fixed_research_size"]["all_events"]["as_written"]["figures"]["per_alert_unfilled_at_0"] == {"mean": None, "lower_bound": None, "unknown": 1}
    assert r["fixed_research_size"]["state"] == "NOT ESTABLISHED (incomplete)"


def test_the_last_line_of_an_event_wins_and_lines_outside_the_sample_are_ignored():
    s = sample(gross=0.08)
    early = rec(3, status="not measured (data)")
    out = {"variant": "short-ssr-limit-v1", "symbol": "ZZZ", "session": "2026-12-01", "status": "not in the sample"}
    r = rd.report([early, out, {"junk": 1}, "text", *s], "2027-01-15")
    assert r["sample"]["measured"] == 30 and r["sample"]["not_measured"] == []
    more = rd.report(s + [rec(31, gross=-5.0)], "2027-01-15")
    assert more["sample"]["events"] == 30                                        # the first 30, never a later one


def test_the_labelled_sensitivity_is_reported_and_never_enters_the_threshold():
    s = sample(written="none", spec="none", touch="full", gross=0.08)
    r = rd.report(s, "2027-01-15")
    assert r["fixed_research_size"]["all_events"]["sensitivity_at_or_above"]["figures"]["fills"] == 30
    assert r["fixed_research_size"]["state"] == "NOT MET" and not any("sensitivity" in k for k in r["fixed_research_size"]["threshold"]["conditions"])


def test_the_command_reads_once_at_the_read_point_and_only_with_the_flag(tmp_path, capsys):
    path = tmp_path / "sealed.jsonl"
    path.write_text("\n".join(json.dumps(r) for r in sample(29, gross=0.08)) + "\nnot json\n")
    assert cmd.main(["--sealed", str(path)], today="2026-12-20") == 2                       # no flag
    assert cmd.main(["--sealed", str(path), "--confirm-single-read"], today="2026-12-20") == 2   # 29 events, before the date
    assert not (tmp_path / "READ_DONE").exists() and capsys.readouterr().out == ""
    assert cmd.main(["--sealed", str(path), "--confirm-single-read"], today="2027-02-26") == 0   # the date arrived
    assert json.loads(capsys.readouterr().out)["sample"]["events"] == 29
    assert cmd.main(["--sealed", str(path), "--confirm-single-read"], today="2027-03-01") == 2   # once means once
    assert capsys.readouterr().out == ""


def test_before_the_read_point_nothing_is_met_whatever_the_figures(tmp_path):
    r = rd.report(sample(29, gross=0.08), "2026-12-20")                      # 29 events, before 2027-02-26
    assert r["due"] is False and r["fixed_research_size"]["state"] == "NOT ESTABLISHED (not the read point)"
    assert r["may_a_follow_up_be_proposed"] == "NOT ESTABLISHED: not the read point"
    assert rd.report(sample(29, gross=0.08), "2027-02-26")["due"] is True     # the date is the other read point


def test_an_assessable_operational_arm_cannot_pass_in_this_version_and_says_why():
    r = rd.report(sample(gross=0.08, assessable=True), "2027-01-15")
    assert r["fixed_research_size"]["state"] == "MET" and r["operational_size"]["state"] == "assessable"
    assert r["may_a_follow_up_be_proposed"].startswith("NOT ESTABLISHED: the operational size arm is assessable but this version")


def test_events_that_arrived_late_are_named_at_the_read_and_are_not_in_the_sample():
    late = {"variant": "short-ssr-limit-v1", "symbol": "LATE", "session": "2026-12-03", "status": "arrived late (not in the sample)"}
    r = rd.report(sample(gross=0.08) + [late], "2027-01-15")
    assert r["sample"]["arrived_late_not_in_the_sample"] == ["LATE 2026-12-03"] and r["sample"]["events"] == 30


def test_a_possible_selector_defect_is_named_at_the_read_apart_from_late_delivery():
    base = {"variant": "short-ssr-limit-v1", "session": "2026-12-03", "status": "arrived late (not in the sample)"}
    late = {**base, "symbol": "LATE", "cause": "late source delivery", "why": "not usable: no_bars (recorded 2026-12-03)"}
    miss = {**base, "symbol": "MISS", "cause": "possible selector defect", "why": "no record shows its data was missing when the walk passed"}
    r = rd.report(sample(gross=0.08) + [late, miss], "2027-01-15")
    assert r["sample"]["possible_selector_defects"] == ["MISS 2026-12-03: no record shows its data was missing when the walk passed"]
    assert len(r["sample"]["arrived_late_not_in_the_sample"]) == 2 and r["sample"]["events"] == 30


def test_the_registered_label_states_only_what_the_read_established():
    """2026-12-26 (the registration's "permanent label on this class in every report")."""
    lines = sample(30, written="full", spec="full", gross=0.03)
    done = rd.report(lines, "2026-12-25")
    lab = rd.label(done)
    assert lab.startswith("not sellable as the baseline assumes; at a limit at the offer (locate assumed 0.5%): filled 30 of 30")
    assert "per filled trade with a known exit" in lab and "single read 2026-12-25" in lab
    assert "the registered follow-up condition was not established" in lab
    # a figure the read could not establish is said so, never filled in
    broken = json.loads(json.dumps(done))
    for m in ("as_written", "as_specified"):
        broken["fixed_research_size"]["all_events"][m]["figures"]["per_alert_unfilled_at_0"]["mean"] = None
        broken["fixed_research_size"]["all_events"][m]["figures"]["net_per_filled_trade"] = None
    assert "per alert not established" in rd.label(broken) and "not established / not established per filled trade" in rd.label(broken)
    assert rd.label({"variant": "other"}) is None and rd.label({}) is None and rd.label({"variant": rd.VARIANT}) is None
