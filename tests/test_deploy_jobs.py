"""Deploy wiring guard (2026-11-06): every scheduled job has an entrypoint case, a plain-English failure text and an
existing script, so a new nightly job cannot ship half-wired."""
from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import ops_notify  # noqa: E402

# Jobs that never page by design (entrypoint.sh comments): the per-minute SMS poll (poll.log), and the options data
# recorder's three steps, whose failures are listed by the nightly report from reports/options_recorder/run.log.
SILENT = {"sms", "optprepare", "optcapture", "optafter", "feedtrial",
          # 2026-12-18: the simulated options book and the broker-paper rehearsal hold no real money: logged, listed
          # by the nightly report, never texted
          "optionsbook", "optionsbookreport", "optionsdrill", "pilotpaperstate", "longpaper",
          "longpaperstate"}


def cron_jobs() -> set[str]:
    jobs = set()
    for line in (ROOT / "deploy/fly/crontab").read_text().splitlines():
        if line.strip() and not line.lstrip().startswith("#"):
            m = re.search(r"entrypoint\.sh job (\w+)", line)
            if m:
                jobs.add(m.group(1))
    return jobs


def entry_cases() -> dict[str, str]:
    """``job`` case label -> its command text (cases may span lines until ``;;``)."""
    text = (ROOT / "deploy/fly/entrypoint.sh").read_text()
    return {m.group(1): m.group(2) for m in re.finditer(r"^\s{4}(\w+)\)\s+(.*?);;", text, flags=re.M | re.S)}


def test_every_scheduled_job_is_wired():
    jobs, cases = cron_jobs(), entry_cases()
    assert jobs and jobs <= set(cases), f"cron jobs without an entrypoint case: {sorted(jobs - set(cases))}"
    missing_text = sorted(j for j in jobs - SILENT if j not in ops_notify.JOBS)
    assert not missing_text, f"jobs without an ops_notify failure text: {missing_text}"


def test_every_entrypoint_case_runs_an_existing_script():
    for job, cmd in entry_cases().items():
        for script in re.findall(r"/app/scripts/([\w.]+\.py)", cmd):
            assert (ROOT / "scripts" / script).exists(), f"{job}: scripts/{script} does not exist"


def test_a_failed_model_decision_never_skips_the_book_steps_that_close_stale_positions():
    """Audit 2026-11-21 (D-3): under ``set -e`` a failing ``decide`` ended the 15:50 job before the book steps, and
    those steps are what closes a book that has no live decision today (owner 2026-11-16)."""
    cmd = entry_cases()["megacaplive"]
    decides = [ln for ln in cmd.splitlines() if "megacap_forward.py decide" in ln]
    assert len(decides) == 2 and all(ln.rstrip().endswith("|| true") for ln in decides), decides
    # 2026-12-02: the three book steps are one command that retries inside the live slot (cmd_model_books)
    assert cmd.rstrip().splitlines()[-1].strip().endswith("sms_control.py modelbooks"), cmd
    import sms_control
    assert [st[0] for st in sms_control.BOOK_STEPS] == ["megacap", "megacap_ext", "megacap_long"]


def test_the_live_job_closes_the_books_even_when_the_months_model_is_missing():
    """2026-12-01: the 15-name set's December retrain was killed for memory, so its model file did not exist at 15:50.
    The live job guarded the decision AND the two book steps on that file, so neither book was closed and both kept
    the calls of 11-30 with no decision for the day (owner 2026-11-16: a call that is not renewed is not a position).
    The book steps must not depend on the month's model; a missing model is a failed decision, which they handle."""
    cmd = entry_cases()["megacaplive"]
    assert "meta.json" not in cmd and "date +%Y-%m" not in cmd, "the live job must not be gated on the month's model"
    guards = re.findall(r"^\s*if \[(.*?)\]; then", cmd, flags=re.M)
    assert guards == [" -d reports/megacap_ext/models "], guards      # only: is the 15-name set installed at all
    lines = [ln.strip() for ln in cmd.splitlines() if "/app/scripts/" in ln]
    order = [re.search(r"scripts/(\w+\.py) (\w+)", ln).group(2) for ln in lines]
    assert order == ["decide", "modelbooksfirst", "decide", "modelbooks"], order
    assert all(ln.endswith("|| true") for ln in lines[:-1]), "a failed step must not end the job before the book steps"
    assert cmd.rindex("fi\n") < cmd.rindex("sms_control.py modelbooks"), "the book steps run outside the ext guard"


def test_the_live_job_failure_text_does_not_say_positions_are_kept():
    what, effect = ops_notify.JOBS["megacaplive"]
    assert "stay as they were" not in effect and "closes what it holds" in effect


def _run_live_job(tmp_path: Path, *, models_dir: bool) -> list[str]:
    """Run the real ``job megacaplive`` case with ``python`` replaced by a recorder. The 15-name decision exits 1
    (what ``load_models`` does when the month's model is missing); every other step exits 0."""
    import os
    import subprocess

    home, shim = tmp_path / "home", tmp_path / "bin"
    home.mkdir(), shim.mkdir()
    if models_dir:
        (home / "reports/megacap_ext/models/2026-11").mkdir(parents=True)     # last month's model only
    calls = tmp_path / "calls.txt"
    py = shim / "python"
    py.write_text('#!/bin/sh\necho "$*" >> "$CALLS"\ncase "$*" in *"decide --set ext"*) exit 1 ;; esac\nexit 0\n')
    py.chmod(0o755)
    env = {"PATH": f"{shim}:{os.environ['PATH']}", "SGT_HOME": str(home), "CALLS": str(calls)}
    r = subprocess.run(["sh", str(ROOT / "deploy/fly/entrypoint.sh"), "job", "megacaplive"], env=env,
                       capture_output=True, text=True, timeout=30)
    assert r.returncode == 0, r.stderr
    return [" ".join(c.split()[:3]).replace("/app/scripts/", "") for c in calls.read_text().splitlines()]


def test_live_job_run_for_real_with_no_model_for_the_month_still_runs_both_book_steps(tmp_path):
    calls = _run_live_job(tmp_path, models_dir=True)
    assert calls == ["megacap_forward.py decide", "sms_control.py modelbooksfirst", "megacap_forward.py decide --set",
                     "ops_notify.py megacaplive --log", "sms_control.py modelbooks"], calls


def test_live_job_run_for_real_without_the_15_name_set_still_runs_the_book_steps(tmp_path):
    """No 15-name decision is attempted; the book steps run all the same (the 15-name step prints one line)."""
    assert _run_live_job(tmp_path, models_dir=False) == ["megacap_forward.py decide", "sms_control.py modelbooksfirst",
                                                         "sms_control.py modelbooks"]


# --- 2026-12-02: restart inside the live slot, and what the training failure text says --------------------------------

def test_boot_runs_the_three_book_steps_after_the_catch_up():
    text = (ROOT / "deploy/fly/entrypoint.sh").read_text()
    boot = text[text.index("# Boot:"):]
    a, b = boot.index('"$0" job megacap || true'), boot.index('"$0" job megacaphalf || true')
    assert a < b < boot.index("SGT_SECRET_TG_FADE_SESSION")                 # before the listener and cron start
    half = entry_cases()["megacaphalf"]
    assert "sms_control.py modelbooks " in half and "megacap_forward.py" not in half   # book steps only: never decides


def test_the_next_open_recovery_runs_twice_before_the_cutoff_and_at_boot():
    """2026-12-02 (owner): 09:20 and a retry at 09:24 ET, both before the 09:28 cutoff the command enforces; a restart
    runs it too (after the book steps, before the listener); a failure has its own text."""
    cron = (ROOT / "deploy/fly/crontab").read_text()
    assert "20 9 * * 1-5   /app/deploy/entrypoint.sh job modelrecover" in cron
    assert "24 9 * * 1-5   /app/deploy/entrypoint.sh job modelrecover" in cron
    assert "sms_control.py modelrecover" in entry_cases()["modelrecover"] and "modelrecover" in ops_notify.JOBS
    text = (ROOT / "deploy/fly/entrypoint.sh").read_text()
    boot = text[text.index("# Boot:"):]
    assert boot.index('"$0" job megacaphalf || true') < boot.index('"$0" job modelrecover || true') \
        < boot.index("SGT_SECRET_TG_FADE_SESSION")


def test_the_post_close_check_is_scheduled_after_both_closes_and_has_a_failure_text():
    cron = (ROOT / "deploy/fly/crontab").read_text()
    assert "5 13 * * 1-5   /app/deploy/entrypoint.sh job lifecycle" in cron
    assert "5 16 * * 1-5   /app/deploy/entrypoint.sh job lifecycle" in cron
    assert "sms_control.py lifecycle" in entry_cases()["lifecycle"] and "lifecycle" in ops_notify.JOBS


def test_the_training_failure_text_says_what_happens_to_the_books():
    import ops_notify

    what, effect = ops_notify.JOBS["megacapretrain"]
    assert "closes what it holds" in effect and "tried again" in effect and "may have no models" not in effect


# --- 2026-12-02: the options data recorder ------------------------------------------------------------------------------

def test_the_options_recorder_is_scheduled_around_the_1550_job_and_never_texts(tmp_path):
    import os
    import subprocess

    cron = (ROOT / "deploy/fly/crontab").read_text()
    for when, job in (("40 15", "optprepare"), ("55 15", "optcapture"), ("20 16", "optafter"),
                      ("40 12", "optprepare"), ("55 12", "optcapture"), ("20 13", "optafter")):
        assert f"{when} * * 1-5  /app/deploy/entrypoint.sh job {job}" in cron
    home, shim = tmp_path / "home", tmp_path / "bin"
    home.mkdir(), shim.mkdir()
    calls = tmp_path / "calls.txt"
    py = shim / "python"
    py.write_text('#!/bin/sh\necho "$*" >> "$CALLS"\ncase "$*" in *capture*) exit 3 ;; esac\nexit 0\n')
    py.chmod(0o755)
    env = {"PATH": f"{shim}:{os.environ['PATH']}", "SGT_HOME": str(home), "CALLS": str(calls)}
    for job in ("optprepare", "optcapture", "optafter"):
        r = subprocess.run(["sh", str(ROOT / "deploy/fly/entrypoint.sh"), "job", job], env=env, capture_output=True,
                           text=True, timeout=30)
        assert r.returncode == 0, r.stderr                                  # a failed step never fails or pages
    assert calls.read_text().splitlines() == ["/app/scripts/options_recorder.py prepare",
                                              "/app/scripts/options_recorder.py capture",
                                              "/app/scripts/options_recorder.py after"]      # no ops_notify call
    log = (home / "reports/options_recorder/run.log").read_text()
    assert log.count("=== ") == 3 and log.count("!!! exit 3") == 1
    from datetime import datetime

    from sgt.ops import digest
    fails = digest.job_failures(datetime.now(), digest.every_log(home / "reports", named={}))
    assert len(fails) == 1 and fails[0].startswith("options recorder ")     # the nightly report names it


def test_the_options_book_and_the_paper_rehearsal_are_scheduled_before_the_close_and_never_text(tmp_path):
    """Owner brief 2026-12-18. The options book steps once a minute in the last five minutes of a session (and of a
    half day); both it and the rehearsal write their file for the Books page after the close. A failed step is logged
    and named by the nightly report; nothing is texted."""
    import os
    import subprocess

    cron = (ROOT / "deploy/fly/crontab").read_text()
    for line in ("55-59 15 * * 1-5 /app/deploy/entrypoint.sh job optionsbook",
                 "55-59 12 * * 1-5 /app/deploy/entrypoint.sh job optionsbook",
                 "12 16 * * 1-5  /app/deploy/entrypoint.sh job optionsbookreport",
                 "8 16 * * 1-5   /app/deploy/entrypoint.sh job pilotpaperstate"):
        assert line in cron, line
    assert "pilotpapercheck" not in cron_jobs()              # the lifecycle check sends paper orders: by hand only
    # the pass that HOLDS a position is not scheduled on the paper account the 60/40 paper record shares (2026-12-18)
    assert "pilotpaper" not in cron_jobs()
    home, shim = tmp_path / "home", tmp_path / "bin"
    home.mkdir(), shim.mkdir()
    calls = tmp_path / "calls.txt"
    py = shim / "python"
    py.write_text('#!/bin/sh\necho "$*" >> "$CALLS"\ncase "$*" in *"options_book.py step"*) exit 4 ;; esac\nexit 0\n')
    py.chmod(0o755)
    env = {"PATH": f"{shim}:{os.environ['PATH']}", "SGT_HOME": str(home), "CALLS": str(calls)}
    for job in ("optionsbook", "optionsbookreport", "pilotpaper", "pilotpaperstate", "pilotpapercheck"):
        r = subprocess.run(["sh", str(ROOT / "deploy/fly/entrypoint.sh"), "job", job], env=env, capture_output=True,
                           text=True, timeout=30)
        assert r.returncode == 0, r.stderr                                  # a failed step never fails or pages
    assert calls.read_text().splitlines() == ["/app/scripts/options_book.py step", "/app/scripts/options_book.py report",
                                              "/app/scripts/pilot_paper.py run", "/app/scripts/pilot_paper.py state",
                                              "/app/scripts/pilot_paper.py check"]                # no ops_notify call
    book_log = (home / "reports/options_book/run.log").read_text()
    assert book_log.count("=== ") == 2 and book_log.count("!!! exit 4") == 1
    assert (home / "reports/pilot_paper/run.log").read_text().count("=== ") == 3
    from datetime import datetime

    from sgt.ops import digest
    fails = digest.job_failures(datetime.now(), digest.every_log(home / "reports", named={}))
    assert len(fails) == 1 and fails[0].startswith("options book ")         # the nightly report names it


def test_the_options_step_does_not_start_the_interpreter_on_a_session_it_cannot_act(tmp_path):
    """2026-12-18: ten interpreter starts a day in the last minutes before the close, on a throttled processor, for a
    book that acts about twice a month. The book leaves a note naming its next acting session; the job skips the step
    only when that is a date after today. Anything else (no note, "daily", today, a past date, garbage) runs it."""
    import os
    import subprocess
    from datetime import date, timedelta

    home, shim = tmp_path / "home", tmp_path / "bin"
    (home / "reports/options_book").mkdir(parents=True), shim.mkdir()
    calls = tmp_path / "calls.txt"
    calls.write_text("")
    py = shim / "python"
    py.write_text('#!/bin/sh\necho "$*" >> "$CALLS"\nexit 0\n')
    py.chmod(0o755)
    env = {"PATH": f"{shim}:{os.environ['PATH']}", "SGT_HOME": str(home), "CALLS": str(calls)}
    note = home / "reports/options_book/step_on"
    today = date.today()
    cases = [(None, 1), ("daily\n", 1), (today.isoformat() + "\n", 1), ((today - timedelta(days=40)).isoformat(), 1),
             ("not a date\n", 1), ("", 1), ((today + timedelta(days=2)).isoformat() + "\n", 0),
             ((today + timedelta(days=400)).isoformat(), 0)]
    for text, want in cases:
        note.unlink(missing_ok=True)
        if text is not None:
            note.write_text(text)
        calls.write_text("")
        r = subprocess.run(["sh", str(ROOT / "deploy/fly/entrypoint.sh"), "job", "optionsbook"], env=env,
                           capture_output=True, text=True, timeout=30)
        assert r.returncode == 0, r.stderr
        assert len(calls.read_text().splitlines()) == want, (text, calls.read_text())


def test_the_new_job_commands_are_ones_their_scripts_accept():
    """2026-12-03 rule (a job's command must be one its script accepts), for the two scripts of 2026-12-18."""
    import importlib.util

    for script, steps in (("options_book.py", ("step", "report")), ("pilot_paper.py", ("run", "state", "check")),
                          ("long_paper.py", ("run", "state"))):
        text = (ROOT / "scripts" / script).read_text()
        for step in steps:
            assert f'"{step}"' in text, f"{script} does not name the command {step!r}"
        assert importlib.util.spec_from_file_location("x", ROOT / "scripts" / script) is not None


# --- 2026-12-03: a job's command must be one its script accepts ---------------------------------------------------------

def test_every_sms_control_command_the_job_runner_uses_is_accepted_by_the_script(tmp_path, monkeypatch):
    """The deployed "modelrecover" job exited 2 at boot on 2026-12-03 00:00 ET: the command was in the dispatch and
    not in the list argparse accepted, and no test went through the command line. Now the accepted names are the
    dispatch table, every "sms_control.py <command>" in the job runner must be in it, and the new command is run
    through ``main`` itself."""
    import re
    import sys

    import pytest

    sys.path.insert(0, str(ROOT / "scripts"))
    import sms_control as sc

    used = set(re.findall(r"sms_control\.py\s+([a-z]+)", (ROOT / "deploy/fly/entrypoint.sh").read_text()))
    assert used and used <= set(sc.COMMANDS), sorted(used - set(sc.COMMANDS))
    assert {"modelrecover", "modelbooks", "modelbooksfirst", "lifecycle"} <= used
    monkeypatch.chdir(tmp_path)
    from sgt.ops.store import OpsStore

    monkeypatch.setattr(sc, "OpsStore", lambda: OpsStore(tmp_path / "ops.db"))
    assert sc.main(["modelrecover"]) == 0                 # no book, or not a session: one line, nothing written
    assert sc.main(["lifecycle"]) == 0
    with pytest.raises(SystemExit):
        sc.main(["no-such-command"])


# --- 2026-12-04: the full-tape trial capture is wired, quiet, low priority, and inactive by default --------------------

def test_the_trial_capture_runs_as_a_quiet_low_priority_job_and_its_command_parses(tmp_path, monkeypatch, capsys):
    cron = (ROOT / "deploy/fly/crontab").read_text()
    assert "25 9 * * 1-5   /app/deploy/entrypoint.sh job feedtrial" in cron
    text = (ROOT / "deploy/fly/entrypoint.sh").read_text()
    assert "nice -n 19 python /app/scripts/feed_trial.py" in text and "trialstep run" in entry_cases()["feedtrial"]
    assert '( ( "$0" job feedtrial || true ) & )' in text[text.index("# Boot:"):]        # after a restart, detached
    assert "if [ ! -f reports/feed_trial/ON ] || [ -f reports/feed_trial/OFF ]; then return 0; fi" in text
    sys.path.insert(0, str(ROOT / "scripts"))
    import feed_trial as script

    from sgt.fast import feed_trial as ft

    assert script.FOLDER == ft.ROOT
    monkeypatch.chdir(tmp_path)                                                         # no ON file here: inactive

    def never():
        raise AssertionError("a client was built while the trial is inactive")
    monkeypatch.setattr(ft, "reader", never)
    assert script.main(["run"]) == 0 and "no ON file" in capsys.readouterr().out
    (tmp_path / "reports/feed_trial").mkdir(parents=True)
    (tmp_path / "reports/feed_trial/ON").write_text("")
    (tmp_path / "reports/feed_trial/OFF").write_text("")
    assert script.main(["run"]) == 0 and "OFF file is present" in capsys.readouterr().out     # OFF wins, no client
    (tmp_path / "reports/feed_trial/OFF").unlink()
    (tmp_path / "reports/feed_trial/ON").unlink()
    assert script.main(["status"]) == 0 and "inactive" in capsys.readouterr().out


def test_an_inactive_trial_starts_nothing_at_all_and_an_active_one_starts_one_process(tmp_path):
    """Review 2026-12-04: while inactive not even the interpreter is started (the runner's CPU is throttled)."""
    import os
    import subprocess

    home, shim = tmp_path / "home", tmp_path / "bin"
    home.mkdir(), shim.mkdir()
    calls = tmp_path / "calls.txt"
    calls.write_text("")
    py = shim / "python"
    py.write_text('#!/bin/sh\necho "$*" >> "$CALLS"\nexit 0\n')
    py.chmod(0o755)
    env = {"PATH": f"{shim}:{os.environ['PATH']}", "SGT_HOME": str(home), "CALLS": str(calls)}

    def job():
        r = subprocess.run(["sh", str(ROOT / "deploy/fly/entrypoint.sh"), "job", "feedtrial"], env=env,
                           capture_output=True, text=True, timeout=30)
        assert r.returncode == 0, r.stderr
        return calls.read_text().splitlines()
    assert job() == []                                                       # no ON file
    folder = next(home.rglob("feed_trial"))
    (folder / "ON").write_text("")
    (folder / "OFF").write_text("")
    assert job() == []                                                       # OFF wins
    (folder / "OFF").unlink()
    assert job() == ["/app/scripts/feed_trial.py run"]
    assert "=== " in (folder / "run.log").read_text()


def test_the_options_drill_job_starts_nothing_unless_a_drill_is_unfinished(tmp_path):
    """Owner brief #69 (2026-12-19). The drill job shares the book's minutes plus one run after the close. With no
    plan, or with a finished drill, the interpreter is never started; a failed step is logged, never paged."""
    import os
    import subprocess

    cron = (ROOT / "deploy/fly/crontab").read_text()
    for line in ("55-59 15 * * 1-5 /app/deploy/entrypoint.sh job optionsdrill",
                 "55-59 12 * * 1-5 /app/deploy/entrypoint.sh job optionsdrill",
                 "13 16 * * 1-5  /app/deploy/entrypoint.sh job optionsdrill",
                 "13 13 * * 1-5  /app/deploy/entrypoint.sh job optionsdrill"):
        assert line in cron, line
    home, shim = tmp_path / "home", tmp_path / "bin"
    drill = home / "reports/options_book/drill"
    drill.mkdir(parents=True), shim.mkdir()
    calls = tmp_path / "calls.txt"
    py = shim / "python"
    py.write_text('#!/bin/sh\necho "$*" >> "$CALLS"\nexit 3\n')
    py.chmod(0o755)
    env = {"PATH": f"{shim}:{os.environ['PATH']}", "SGT_HOME": str(home), "CALLS": str(calls)}

    def job() -> None:
        r = subprocess.run(["sh", str(ROOT / "deploy/fly/entrypoint.sh"), "job", "optionsdrill"], env=env,
                           capture_output=True, text=True, timeout=30)
        assert r.returncode == 0, r.stderr

    job()                                                       # no plan: nothing started
    assert not calls.exists()
    (drill / "plan.json").write_text("{}")
    job()                                                       # a plan and no done marker: one step
    assert calls.read_text().splitlines() == ["/app/scripts/options_book.py drill-step"]
    assert "!!! exit 3" in (home / "reports/options_book/run.log").read_text()
    (drill / "done").write_text("x")
    job()                                                       # finished: nothing more
    assert len(calls.read_text().splitlines()) == 1
