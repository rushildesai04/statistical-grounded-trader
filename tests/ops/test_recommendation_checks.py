"""Amendment scoreboard-rec-checks-v1 (2026-12-17): the additional checks before a scoreboard "beats" is recommended.

Definition: docs/findings/amendment_scoreboard_recommendation_checks_2026-12-17.md, section 8 (the cases the owner
asked for: a random exposure reduction against a losing baseline, a genuinely informative selector, a challenger
that beats the baseline and stays unprofitable, zero exposure and unstable denominators). Synthetic data only.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
import learning_report as lr  # noqa: E402
import recommendation_checks as rc  # noqa: E402

from sgt.ops import charts  # noqa: E402

SESSIONS, PER = 44, 7                    # 308 events: above the decision count


def events(seed: int, mean: float, sd: float = 0.06, sessions: int = SESSIONS, per: int = PER) -> pd.DataFrame:
    """Forward events of the live rule: a result per event with a shock shared by the session."""
    g = np.random.default_rng(seed)
    shock = np.repeat(g.normal(0, sd / 3, sessions), per)
    return pd.DataFrame({"session": np.repeat([f"2026-11-{1 + i:02d}" if i < 30 else f"2026-12-{i - 29:02d}"
                                               for i in range(sessions)], per),
                         "net": mean + shock + g.normal(0, sd, sessions * per)})


def random_skip(t: pd.DataFrame, seed: int, share: float = 0.3) -> pd.DataFrame:
    """Sizes that know nothing about the outcome: a random share of the events is skipped."""
    return t.assign(w=(np.random.default_rng(seed).random(len(t)) >= share).astype(float))


def informed_skip(t: pd.DataFrame, seed: int, share: float = 0.3, noise: float = 0.03) -> pd.DataFrame:
    """Sizes that carry information: the events with the worst (noisy) signal of the outcome are skipped."""
    signal = t.net + np.random.default_rng(seed).normal(0, noise, len(t))
    return t.assign(w=(signal > signal.quantile(share)).astype(float))


def leg(name: str, t: pd.DataFrame, source: str = "fade_calmskip", alpha: float = 0.05) -> rc.Leg:
    return rc.Leg(name, source, alpha, pd.DataFrame({"session": t.session, "c": t.net, "x": t.net * t.w, "w": t.w}))


def registered(t: pd.DataFrame, alpha: float = 0.05) -> str:
    """The registered verdict, from the scoreboard's own functions (an unranged sizing source)."""
    f = pd.DataFrame({"session": t.session, "c": t.net, "x": t.net * t.w, "w": t.w})
    return lr.status({**lr.score(f, alpha), "mean_w": lr.mean_size(f)}, None)


def home(tmp_path: Path, monkeypatch, shadows: dict[str, pd.DataFrame], f1: dict | None = None) -> Path:
    """A reports folder with these shadows; the scoreboard script pointed at it."""
    for d, t in shadows.items():
        (tmp_path / d).mkdir(parents=True, exist_ok=True)
        t.to_csv(tmp_path / d / "shadow.csv", index=False)
    if f1 is not None:
        (tmp_path / "alert_fade").mkdir(exist_ok=True)
        (tmp_path / "alert_fade" / "forward_summary.json").write_text(
            json.dumps({"asof": "x", "months": f1, "decisions": SAID}))
    monkeypatch.setattr(lr, "ROOT", tmp_path)
    monkeypatch.setattr(lr, "OUT", tmp_path / "learning")
    return tmp_path / "learning"


KEEP = {"2026-11": {"n": 310, "mean": 0.012, "win": 0.6, "through": "2026-11-30"}}
SAID = {"2026-11": "KEEP (lower95 +0.30%)"}


# --- the owner's four cases ---------------------------------------------------------------------------------------

def test_a_random_exposure_reduction_against_a_losing_baseline_is_registered_as_beats_and_is_withheld():
    t = random_skip(events(1, mean=-0.06), seed=2)
    assert registered(t).startswith("READY: beats")          # the registered test answers its own question: fewer
    r = rc.compute([leg("calmskip sizing", t)])["calmskip sizing"]  # dollars on a losing rule lose less per session
    assert r["evaluable"] and abs(r["d"]) < 0.01 and r["d_lower"] < 0 < r["exposure"] < len(t)
    assert r["rx"] < 0 and r["rc"] < 0
    o = rc.outcome(registered(t), r, "KEEP")
    assert o["recommended"] is False and o["short"] == "withheld: selection value not shown"
    assert "not separated from a change of exposure" in o["text"] and "loses per dollar" in o["text"]


def test_a_genuinely_informative_selector_on_a_profitable_baseline_is_recommended():
    t = events(3, mean=0.02)
    legs = [leg("brain sizing", informed_skip(t, seed=4), "fade_brain"),
            leg("calmskip sizing", random_skip(t, seed=5)), leg("volup sizing", random_skip(t, seed=6), "fade_volup")]
    res = rc.compute(legs)
    r = res["brain sizing"]
    assert registered(informed_skip(t, seed=4)).startswith("READY: beats")
    assert r["d_lower"] > 0 and r["rx"] > r["rc"] > 0 and r["rx_lower"] > 0 and r["p_adj"] < 0.05 and r["family_size"] == 3
    o = rc.outcome("READY: beats the live rule (owner decision)", r, "KEEP")
    assert o["recommended"] is True and o["short"].startswith("recommended after the checks")
    assert "selection value" in o["text"] and "lower bound above zero" in o["text"]
    for other in ("calmskip sizing", "volup sizing"):       # the same baseline, no information: never recommended
        assert rc.outcome("READY: beats the live rule (owner decision)", res[other], "KEEP")["recommended"] is False


def test_a_challenger_with_selection_value_that_still_loses_per_dollar_is_withheld():
    t = informed_skip(events(7, mean=-0.08, sd=0.04), seed=8, share=0.2, noise=0.04)
    r = rc.compute([leg("brain sizing", t, "fade_brain")])["brain sizing"]
    assert registered(t).startswith("READY: beats") and r["d_lower"] > 0 and r["rc"] < r["rx"] < 0
    o = rc.outcome(registered(t), r, "KEEP")
    assert o["recommended"] is False and o["short"] == "withheld: beats the live rule and still loses per dollar"
    assert rc.absolute(r).startswith("loses per dollar")


def test_a_positive_point_estimate_with_a_bound_under_zero_is_said_to_be_not_established():
    r = {"evaluable": True, "rx": 0.004, "rx_lower": -0.003}
    assert "not established" in rc.absolute(r) and "point estimate" in rc.absolute(r)
    assert rc.absolute({"evaluable": False}) == "per-dollar result not evaluable"


@pytest.mark.parametrize("w, why", [
    (lambda t: np.zeros(len(t)), "zero exposure"),
    (lambda t: np.where(np.arange(len(t)) == 5, -0.5, 1.0), "a negative size"),
    (lambda t: np.where(np.arange(len(t)) == 5, np.nan, 1.0), "not a finite number"),
    (lambda t: np.where(np.arange(len(t)) == 5, np.inf, 1.0), "not a finite number"),
    (lambda t: (t.session == t.session.iloc[0]).astype(float).to_numpy(), "missing from at least one resample"),
])
def test_zero_exposure_and_unstable_denominators_are_not_evaluable_and_withheld(w, why):
    t = events(9, mean=0.02)
    t = t.assign(w=w(t))
    r = rc.compute([leg("ev sizing", t, "fade_evsize")])["ev sizing"]
    assert r["evaluable"] is False and why in r["reason"] and r["rx"] is None and r["p_adj"] is None
    o = rc.outcome("READY: beats the live rule (owner decision)", r, "KEEP")
    assert o["recommended"] is False and o["short"] == "withheld: per-dollar result not evaluable" and why in o["text"]


def test_one_session_or_a_missing_result_is_not_evaluable():
    t = random_skip(events(10, mean=0.02, sessions=1, per=320), seed=11)
    assert rc.compute([leg("a", t)])["a"]["reason"] == "fewer than two sessions"
    t = random_skip(events(10, mean=0.02), seed=11)
    t.loc[3, "net"] = np.nan
    assert "not a finite number" in rc.compute([leg("a", t)])["a"]["reason"]
    assert rc.not_evaluable(pd.DataFrame({"session": ["a", "b"], "c": [0.1, 0.2]})) == "a result column is missing"


# --- definitions --------------------------------------------------------------------------------------------------

def test_per_dollar_ignores_the_level_of_exposure_and_leaves_skips_out_of_both_sums():
    t = informed_skip(events(12, mean=0.01), seed=13)
    a = rc.compute([leg("a", t)])["a"]
    b = rc.compute([leg("a", t.assign(w=t.w * 2.5))])["a"]           # every size times a constant
    for k in ("rx", "rc", "d", "d_lower", "rx_lower"):
        assert a[k] == pytest.approx(b[k], abs=1e-12)
    held = t[t.w > 0]
    assert a["rx"] == pytest.approx(float(held.net.mean())) and a["rc"] == pytest.approx(float(t.net.mean()))
    assert a["exposure"] == float(len(held)) and b["exposure"] == 2.5 * len(held)


def test_a_same_size_challenger_is_read_per_trade_on_the_shared_events():
    t = events(14, mean=0.0)
    f = pd.DataFrame({"session": t.session, "c": t.net, "x": t.net + 0.03})
    r = rc.compute([rc.Leg("H30", "fade_challengers", 0.05 / 4, f)])["H30"]
    assert r["sizing"] is False and r["d"] == pytest.approx(0.03) and r["alpha"] == 0.05 / 4 and r["family"] == "fade"


def test_one_family_is_not_moved_by_another_family_in_the_read():
    t = events(15, mean=0.01)
    alone = rc.compute([leg("a", informed_skip(t, seed=16))])["a"]
    other = events(17, mean=0.0, sessions=30)
    f = pd.DataFrame({"session": other.session, "c": other.net, "x": other.net + 0.01})
    both = rc.compute([leg("a", informed_skip(t, seed=16)), rc.Leg("overlay", "megacap_overlay", 0.05, f)])
    assert both["a"] == alone and both["overlay"]["family"] == "megacap_overlay" and both["overlay"]["family_size"] == 1


def test_choosing_among_many_challengers_without_value_is_held_near_the_family_level():
    """17 challengers, none with selection value, read together 60 times: without the family rule a pass of C1 by
    at least one of them is common; with it (C4) it is rare. Fixed seeds; the counts are deterministic."""
    c1 = c4 = 0
    for rep in range(60):
        t = events(1000 + rep, mean=0.0, sd=0.18)
        res = rc.compute([leg(f"c{k}", random_skip(t, seed=5000 + 100 * rep + k, share=0.3)) for k in range(17)],
                         n_boot=2000)
        c1 += any(r["d_lower"] > 0 for r in res.values())
        c4 += any(r["d_lower"] > 0 and r["p_adj"] < rc.FAMILY_ALPHA for r in res.values())
        assert all(r["family_size"] == 17 for r in res.values())
    assert c1 >= 12 and c4 <= 6 and c4 < c1 / 2, (c1, c4)


# --- C3: the forward test of the rule itself -----------------------------------------------------------------------

def test_the_forward_tests_verdict_is_looked_up_from_what_the_forward_record_wrote(tmp_path):
    p = tmp_path / "forward_summary.json"

    def state(months, said="absent") -> str:
        p.write_text(json.dumps({"asof": "x", "months": months, **({} if said == "absent" else {"decisions": said})}))
        return rc.f1_state(p)

    early = {"2026-11": {"n": 120, "mean": -0.01}, "2026-12": {"n": 299, "mean": -0.01}}
    at300 = {"2026-11": {"n": 120, "mean": 0.01}, "2026-12": {"n": 305, "mean": 0.004}}
    at600 = {**at300, "2027-01": {"n": 450, "mean": -0.008}, "2027-02": {"n": 610, "mean": 0.002}}
    assert rc.f1_state(tmp_path / "none.json") == "unknown"
    assert state({}) == state({}, {}) == state(early) == state(early, {}) == "not decided"
    assert state(at300, {"2026-12": "KEEP (lower95 +0.10%)"}) == "KEEP"
    assert state(at300, {"2026-12": "DROP (mean net <= 0)"}) == "DROP"
    assert state(at300, {"2026-12": "continue to 600 (lower95 -1.20%)"}) == "continue to 600"
    # a month-end between the two decision points is not one: the record's own verdict stands, whatever its mean
    assert state({**at300, "2027-01": {"n": 450, "mean": -0.008}}, {"2026-12": "KEEP (lower95 +0.10%)"}) == "KEEP"
    assert state(at600, {"2026-12": "continue to 600 (lower95 -1.20%)", "2027-02": "KEEP (mean net > 0 at n >= 600)"}) == "KEEP"
    assert state(at600, {"2026-12": "continue to 600 (lower95 -1.20%)", "2027-02": "DROP (mean net <= 0)"}) == "DROP"
    # fail closed: a month-end has 300 and no verdict is written (an older file), or what is written cannot be used
    assert state(at300) == state(at300, {}) == "unknown"
    assert state(at300, {"2026-12": "collecting (305/300 trades)"}) == "unknown"
    assert state(at300, {"2026-12": 1}) == state(at300, ["KEEP"]) == state(at300, "KEEP") == "unknown"
    assert state(early, {"2026-12": "KEEP (lower95 +0.10%)"}) == "unknown"          # a verdict before any decision point
    assert state({"2026-12": {"n": "many"}}) == "unknown"
    for junk in ("{not json", "[1, 2]", "{}", '{"months": 3}'):
        p.write_text(junk)
        assert rc.f1_state(p) == "unknown"


@pytest.mark.parametrize("f1, short", [
    ("DROP", "withheld: the forward test dropped the rule (F1)"),
    ("not decided", "withheld, pending: the forward test (F1) is not decided"),
    ("continue to 600", "withheld, pending: the forward test (F1) continues to 600 trades"),
    ("something else", "withheld: the forward test's verdict (F1) could not be read"),
    ("unknown", "withheld: the forward test's verdict (F1) could not be read"),
])
def test_a_challenger_that_passes_everything_else_is_withheld_unless_the_forward_test_stands(f1, short):
    t = events(3, mean=0.02)
    r = rc.compute([leg("brain sizing", informed_skip(t, seed=4), "fade_brain")])["brain sizing"]
    assert rc.outcome("READY: beats the live rule (owner decision)", r, "KEEP")["recommended"] is True
    o = rc.outcome("READY: beats the live rule (owner decision)", r, f1)
    assert o["recommended"] is False and o["short"] == short and len(o["short"]) <= 80


def test_a_registered_verdict_that_is_not_beats_is_never_turned_into_a_recommendation():
    t = events(3, mean=0.02)
    r = rc.compute([leg("brain sizing", informed_skip(t, seed=4), "fade_brain")])["brain sizing"]
    for status in ("READY: no difference (keep the live rule)", "READY: worse than the live rule (retire)",
                   "READY: not a recommendation (mean size 1.104x, registered 0.90-1.10)", "collecting 299/300", ""):
        o = rc.outcome(status, r, "KEEP")
        assert o["recommended"] is False and o["short"] == rc.NOTHING
    assert rc.outcome("READY: beats the live rule (owner decision)", None, "KEEP")["recommended"] is False


# --- the read: once, saved apart, the registered rows untouched ------------------------------------------------------

def shadows(mean: float = 0.02, n_sessions: int = SESSIONS) -> dict[str, pd.DataFrame]:
    t = events(3, mean=mean, sessions=n_sessions)
    return {"fade_brain": informed_skip(t, seed=4), "fade_calmskip": random_skip(t, seed=5),
            "fade_challengers": pd.DataFrame({"session": t.session, "net_champion": t.net, "net_H30": t.net - 0.001})}


def test_nothing_of_the_checks_is_computed_before_the_decision_count(tmp_path, monkeypatch):
    out = home(tmp_path, monkeypatch, shadows(n_sessions=40), KEEP)          # 280 events
    monkeypatch.setattr(rc, "compute", lambda *a, **k: pytest.fail("the checks were computed before 300"))
    assert lr.main() == 0
    doc = json.loads((out / "scoreboard.json").read_text())
    assert not (out / rc.SAVED).exists() and doc["checks"]["read_on"] is None and doc["checks"]["page"] == {}
    assert doc["line"] == doc["line_registered"] == lr.summary_line(lr.build(tmp_path))
    assert json.loads((out / "shadow_summary.json").read_text())["line"] == doc["line"]
    md = (out / "scoreboard.md").read_text()
    assert "Not read yet" in md and rc.AMENDMENT in md and rc.AMENDED in md


def test_the_read_is_saved_once_beside_unchanged_registered_rows_and_never_replaced(tmp_path, monkeypatch):
    out = home(tmp_path, monkeypatch, shadows(), KEEP)
    plain = json.loads(json.dumps(lr.build(tmp_path)))       # the registered rows, the amendment not involved
    assert lr.main() == 0
    doc = json.loads((out / "scoreboard.json").read_text())
    saved = json.loads((out / rc.SAVED).read_text())
    assert doc["rows"] == plain == saved["rows"]
    assert saved["amendment"] == rc.AMENDMENT and saved["amended"] == "2026-12-17" and saved["definition"] == rc.DEFINITION
    assert saved["constants"] == {"seed": 20261106, "resamples": 10_000, "family_alpha": 0.05, "absolute_alpha": 0.05,
                                  "decide_n": 300}
    assert set(saved["checks"]) == {"brain sizing", "calmskip sizing", "H30"} and saved["not_in_read"] == []
    by = {r["challenger"]: r["status"] for r in doc["rows"]}
    assert by["brain sizing"].startswith("READY: beats")
    assert doc["checks"]["page"]["brain sizing"].startswith("recommended after the checks")
    assert doc["checks"]["outcomes"]["H30"]["short"] == rc.NOTHING and "H30" not in doc["checks"]["page"]
    assert doc["line_registered"] == lr.summary_line(plain) and doc["line"].startswith(doc["line_registered"] + "; after the")
    assert "recommended (paper; owner decision): brain sizing" in doc["line"] and len(doc["line"]) <= 300
    md = (out / "scoreboard.md").read_text()
    assert md.index("# Learning scoreboard") < md.index("## Additional recommendation checks") and "Read once on" in md
    assert md.startswith(lr.markdown(plain, pd.Timestamp(doc["asof"]).to_pydatetime()))

    before = (out / rc.SAVED).read_bytes()
    more = shadows(mean=-0.05, n_sessions=SESSIONS + 8)      # later nights: more events, a different picture
    for d, t in more.items():
        t.to_csv(tmp_path / d / "shadow.csv", index=False)
    monkeypatch.setattr(rc, "compute", lambda *a, **k: pytest.fail("the checks were computed a second time"))
    assert lr.main() == 0
    assert (out / rc.SAVED).read_bytes() == before
    later = json.loads((out / "scoreboard.json").read_text())
    assert later["checks"]["read_on"] == saved["read_on"] and later["checks"]["numbers"] == saved["checks"]
    assert later["rows"] == json.loads(json.dumps(lr.build(tmp_path))) != plain
    assert rc.save_once(out / rc.SAVED, {"amendment": "other"}) is False and (out / rc.SAVED).read_bytes() == before
    assert not (out / (rc.SAVED + ".tmp")).exists()


def test_a_random_skip_on_a_losing_rule_is_shown_as_registered_beats_with_the_withheld_outcome_beside_it(tmp_path, monkeypatch):
    t = events(1, mean=-0.06)
    out = home(tmp_path, monkeypatch, {"fade_calmskip": random_skip(t, seed=2)}, KEEP)
    assert lr.main() == 0
    doc = json.loads((out / "scoreboard.json").read_text())
    assert doc["rows"][0]["status"] == "READY: beats the live rule (owner decision)"
    assert doc["checks"]["page"] == {"calmskip sizing": "withheld: selection value not shown"}
    assert doc["line"] == ("learning: 308/300 forward trades; READY to promote: calmskip sizing; after the 2026-12-17 "
                           f"checks (read {doc['checks']['read_on']}): none recommended; withheld: calmskip sizing "
                           "(selection value not shown)")
    rows = charts.learning_rows(charts.scoreboard_rows(doc))
    assert rows[0]["status"].startswith("READY: beats") and rows[0]["rec"] == "withheld: selection value not shown"


def test_a_saved_read_that_cannot_be_used_recommends_nothing_and_is_left_as_it_is(tmp_path, monkeypatch):
    out = home(tmp_path, monkeypatch, shadows(), KEEP)
    out.mkdir()
    for bad in ("{not json", json.dumps({"amendment": "something else", "checks": {}, "rows": []}),
                json.dumps({"amendment": rc.AMENDMENT, "read_on": "2026-12-30", "rows": [{"challenger": "brain sizing"}],
                            "checks": {"brain sizing": {"evaluable": True}}})):
        (out / rc.SAVED).write_text(bad)
        monkeypatch.setattr(rc, "compute", lambda *a, **k: pytest.fail("a second read replaced a file that was there"))
        assert lr.main() == 0
        doc = json.loads((out / "scoreboard.json").read_text())
        assert (out / rc.SAVED).read_text() == bad and "cannot be used" in doc["checks"]["problem"]
        assert doc["checks"]["page"]["brain sizing"].startswith("withheld: the saved read") and doc["checks"]["outcomes"] == {}
        assert "nothing is recommended" in doc["line"] and doc["line"].startswith(doc["line_registered"])
        assert doc["rows"] == json.loads(json.dumps(lr.build(tmp_path)))
        assert "nothing is recommended" in (out / "scoreboard.md").read_text()


def test_a_failure_inside_the_checks_never_stops_the_registered_scoreboard(tmp_path, monkeypatch, capsys):
    out = home(tmp_path, monkeypatch, shadows(), KEEP)

    def boom(*a, **k):
        raise RuntimeError("synthetic")

    monkeypatch.setattr(rc, "compute", boom)
    assert lr.main() == 0
    doc = json.loads((out / "scoreboard.json").read_text())
    assert doc["rows"] == json.loads(json.dumps(lr.build(tmp_path))) and not (out / rc.SAVED).exists()
    assert "RuntimeError" in doc["checks"]["problem"] and "nothing is recommended" in doc["line"]
    assert "additional checks failed: RuntimeError" in capsys.readouterr().err


def test_a_saved_read_that_loads_and_cannot_be_shown_recommends_nothing_and_the_registered_rows_are_written(
        tmp_path, monkeypatch, capsys):
    out = home(tmp_path, monkeypatch, shadows(), KEEP)
    assert lr.main() == 0
    saved = json.loads((out / rc.SAVED).read_text())
    saved["checks"]["brain sizing"]["d_lower"] = "not a number"          # the keys are there; a value is damaged
    (out / rc.SAVED).write_text(json.dumps(saved))
    before = (out / rc.SAVED).read_bytes()
    assert lr.main() == 0
    doc = json.loads((out / "scoreboard.json").read_text())
    assert doc["rows"] == json.loads(json.dumps(lr.build(tmp_path))) and (out / rc.SAVED).read_bytes() == before
    assert "could not be shown" in doc["checks"]["problem"] and doc["checks"]["outcomes"] == {}
    assert doc["checks"]["page"]["brain sizing"].startswith("withheld: the saved read")
    assert doc["line"].startswith(doc["line_registered"]) and "nothing is recommended" in doc["line"]
    assert "additional checks could not be shown: TypeError" in capsys.readouterr().err


def test_a_challenger_below_the_count_on_the_night_of_the_read_is_not_in_it(tmp_path, monkeypatch):
    s = shadows()
    s["fade_volup"] = random_skip(events(1, mean=-0.06, sessions=40), seed=2)        # 280 events that night
    out = home(tmp_path, monkeypatch, s, KEEP)
    assert lr.main() == 0
    saved = json.loads((out / rc.SAVED).read_text())
    assert saved["not_in_read"] == ["volup sizing"] and "volup sizing" not in saved["checks"]
    random_skip(events(1, mean=-0.06), seed=2).to_csv(tmp_path / "fade_volup" / "shadow.csv", index=False)
    assert lr.main() == 0                                                            # it reads "beats" later
    doc = json.loads((out / "scoreboard.json").read_text())
    assert {r["challenger"]: r["status"] for r in doc["rows"]}["volup sizing"].startswith("READY: beats")
    assert doc["checks"]["page"]["volup sizing"] == "withheld: not in the saved read (decided separately, owner)"
    assert "volup sizing" in (out / "scoreboard.md").read_text().split("## Additional recommendation checks")[1]


# --- what is shown beside tonight's registered rows ----------------------------------------------------------------

def saved_doc(status: str, check: dict | None, not_in: tuple[str, ...] = ()) -> dict:
    return {"amendment": rc.AMENDMENT, "amended": rc.AMENDED, "read_on": "2026-12-30", "not_in_read": list(not_in),
            "rows": [{"challenger": "brain sizing", "status": status}],
            "checks": {"brain sizing": check} if check else {}}


GOOD = {"evaluable": True, "reason": None, "sizing": True, "rx": 0.03, "rc": 0.01, "d": 0.02, "d_lower": 0.008,
        "rx_lower": 0.011, "rc_lower": -0.002, "p_adj": 0.004, "family_size": 17}
BEATS = "READY: beats the live rule (owner decision)"
SAME = "READY: no difference (keep the live rule)"


def test_a_registered_beats_is_never_shown_alone():
    row = [{"challenger": "brain sizing", "status": BEATS, "n": 320}]
    assert rc.tonight(row, None, None, "KEEP")["brain sizing"]["short"] == \
        "withheld, pending: the additional checks are not read yet"
    assert rc.tonight(row, None, "the saved read cannot be used (ValueError)", "KEEP")["brain sizing"][
        "recommended"] is False
    assert rc.tonight(row, saved_doc(SAME, GOOD), None, "KEEP")["brain sizing"]["short"] == \
        'withheld: the saved read (2026-12-30) did not read "beats"'
    late = [{"challenger": "volup sizing", "status": BEATS, "n": 300}]
    assert rc.tonight(late, saved_doc(BEATS, GOOD), None, "KEEP")["volup sizing"]["short"] == \
        "withheld: not in the saved read (decided separately, owner)"
    ok = rc.tonight(row, saved_doc(BEATS, GOOD), None, "KEEP")["brain sizing"]
    assert ok["recommended"] is True and ok["short"] == "recommended after the checks (paper; owner decision)"
    moved = rc.tonight([{"challenger": "brain sizing", "status": SAME, "n": 330}], saved_doc(BEATS, GOOD), None,
                       "KEEP")["brain sizing"]
    assert moved["recommended"] is False and moved["short"] == rc.CHANGED and SAME in moved["text"]
    assert "at the read: recommended (paper; owner decision)" in moved["text"]
    line = rc.summary([{"challenger": "brain sizing", "status": SAME, "n": 330}], saved_doc(BEATS, GOOD), None, "KEEP")
    assert line.endswith("none recommended; withheld: brain sizing (recommended at the read; the registered verdict "
                         "has changed since)")
    assert rc.tonight([{"challenger": "brain sizing", "status": SAME, "n": 330}], saved_doc(SAME, GOOD), None,
                      "KEEP") == {}
    for v in (rc.NOTHING, rc.CHANGED):
        assert len(v) <= 80


def test_the_nightly_line_stays_within_the_digests_length_and_never_drops_the_checks():
    names = [f"challenger number {k:02d} sizing" for k in range(17)]
    rows = [{"challenger": k, "status": BEATS, "n": 320, "diff": 0.01} for k in names]
    doc = {"amendment": rc.AMENDMENT, "read_on": "2026-12-30", "not_in_read": [],
           "rows": [{"challenger": k, "status": BEATS} for k in names],
           "checks": {k: {**GOOD, "d_lower": -0.01} for k in names}}
    line = lr.night_line(rows, doc, None, "KEEP")
    assert len(line) <= rc.LINE_MAX and "READY to promote" not in line
    assert line.endswith("checks (0 recommended, 17 withheld): see the scoreboard")
    six = lr.night_line(rows[:6], {**doc, "rows": doc["rows"][:6]}, None, "KEEP")
    assert len(six) <= rc.LINE_MAX and six.startswith(lr.summary_line(rows[:6]))
    assert six.endswith("; 2026-12-17 checks: 0 recommended, 6 withheld (see the scoreboard)")
    few = lr.night_line(rows[:4], {**doc, "rows": doc["rows"][:4]}, None, "KEEP")
    assert len(few) <= rc.LINE_MAX and few.startswith(lr.summary_line(rows[:4]))
    assert few.endswith("(read 2026-12-30): none recommended; withheld: 4 (see the scoreboard)")
    one = lr.night_line(rows[:1], {**doc, "rows": doc["rows"][:1]}, None, "KEEP")
    assert one.endswith("none recommended; withheld: challenger number 00 sizing (selection value not shown)")
    quiet = [{"challenger": "a", "status": SAME, "n": 320, "diff": 0.001}]
    assert lr.night_line(quiet, {**doc, "rows": [{"challenger": "a", "status": SAME}]}, None, "KEEP") == \
        lr.summary_line(quiet)
    assert lr.night_line([], None, None, "unknown") is None


def test_recommended_challengers_are_listed_by_adjusted_p_then_name():
    rows = [{"challenger": k, "status": BEATS, "n": 320, "diff": 0.01} for k in ("b", "a", "c")]
    doc = {"amendment": rc.AMENDMENT, "read_on": "2026-12-30", "not_in_read": [],
           "rows": [{"challenger": k, "status": BEATS} for k in ("b", "a", "c")],
           "checks": {"a": {**GOOD, "p_adj": 0.02}, "b": {**GOOD, "p_adj": 0.02}, "c": {**GOOD, "p_adj": 0.001}}}
    assert "recommended (paper; owner decision): c, a, b" in rc.summary(rows, doc, None, "KEEP")
    assert rc.summary(rows, doc, None, "DROP").endswith(
        "none recommended; withheld: a (the forward test dropped the rule (F1)), b (the forward test dropped the rule "
        "(F1)), c (the forward test dropped the rule (F1))")


def test_the_page_gets_the_outcome_as_a_second_field_and_the_registered_row_as_it_is():
    doc = {"rows": [{"challenger": "brain sizing", "status": BEATS, "n": 320, "prereg": "p", "champ": 0.01,
                     "chal": 0.02, "diff": 0.01, "lower": 0.001},
                    {"challenger": "H30", "status": SAME, "n": 320}],
           "checks": {"page": {"brain sizing": "withheld: selection value not shown", "H30": 7, "x" * 200: "y"}}}
    rows = charts.scoreboard_rows(doc)
    assert rows[0] == {**doc["rows"][0], "rec": "withheld: selection value not shown"} and rows[1] == doc["rows"][1]
    page = charts.learning_rows(rows)
    assert page[0]["status"] == BEATS and page[0]["rec"] == "withheld: selection value not shown" and "rec" not in page[1]
    assert charts.learning_rows([{"challenger": "a", "rec": "z" * 200}])[0]["rec"] == "z" * 80
    assert charts.scoreboard_rows({"rows": doc["rows"]}) == doc["rows"]              # a file from before the amendment
    assert charts.scoreboard_rows({"rows": doc["rows"], "checks": "junk"}) == doc["rows"]
    for junk in (None, [], "x", {"rows": {"a": 1}}, {}):
        assert charts.scoreboard_rows(junk) is None
    html = (Path(charts.__file__).parent / "templates" / "trade_charts.html").read_text()
    assert 'st.startsWith("READY: beats") ? " ready-beats"' in html                  # the registered chip, as before
    assert 'rec.startsWith("recommended after the checks") ? " ready-beats" : " rec-held"' in html
    assert ".chip.rec-held {" in html
