"""The synthetic lifecycle scenarios (sgt.options.scenarios) run against the real step / book / report code. Every
case must pass, the suite must name every case, and - the guard that matters - the suite must FAIL when a registered
rule is broken (here the width limit is loosened), so a green suite is evidence and not a tautology."""
from __future__ import annotations

from dataclasses import replace

from sgt.options import scenarios as sc
from sgt.options import tom_call as tc


def test_every_case_passes_on_the_real_code(tmp_path):
    res = sc.results(tmp_path / "ok")
    failed = [f"{r.name}: {r.detail}" for r in res if not r.ok]
    assert not failed, "scenario cases failed:\n" + "\n".join(failed)


def test_the_suite_names_every_case():
    res = sc.results()
    assert [r.name for r in res] == [name for name, _ in sc.CASES]
    assert len(res) >= 20          # the brief's lifecycle coverage (contract .. missing data)


def test_run_returns_zero_and_prints_one_line_per_case(capsys):
    code = sc.run()
    out = capsys.readouterr().out.strip().splitlines()
    assert code == 0
    assert all(ln.startswith(("PASS", "FAIL", "options scenarios:")) for ln in out)
    assert sum(ln.startswith("PASS") for ln in out) == len(sc.CASES)


def test_the_suite_fails_when_the_width_rule_is_broken(monkeypatch, tmp_path):
    """Loosen the option width limit to 100%: the "width limit" case (which expects a 9.5%-wide option to be refused)
    must now detect an opened position and FAIL, and run() must return non-zero. This proves the suite can fail."""
    monkeypatch.setattr(tc, "SPEC", replace(tc.SPEC, option_max_width=1.0))
    res = sc.results(tmp_path / "broken")
    by = {r.name: r for r in res}
    assert by["width limit"].ok is False, "loosening the width rule did not fail the width case"
    assert sc.run(say=lambda _s: None) != 0
