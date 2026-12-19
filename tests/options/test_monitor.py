"""The options book's nightly self-check (sgt.options.monitor): a session problem or a report that was not rewritten
after the close reaches the nightly "needs you" block; a book in order, a day that is not a session, and a finished or
never-started drill are silent."""
from __future__ import annotations

import json
from datetime import date, datetime
from zoneinfo import ZoneInfo

from sgt.options import monitor

ET = ZoneInfo("America/New_York")
DAY = date(2026, 12, 30)                                   # a Wednesday session (the first registered entry)
NIGHT = datetime(2026, 12, 30, 20, 50, tzinfo=ET)


def _write(path, generated_at: str, checks: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"kind": "book", "generated_at": generated_at, "checks": checks}))


def test_a_report_in_order_is_silent(tmp_path):
    _write(tmp_path / "book.json", "2026-12-30T21:12:05+00:00",
           [{"session": "2026-12-30", "role": "entry", "state": "verified", "detail": "entry recorded (priced)"}])
    assert monitor.needs_lines(DAY, NIGHT, tmp_path) == []


def test_a_session_problem_is_named(tmp_path):
    _write(tmp_path / "book.json", "2026-12-30T21:12:05+00:00",
           [{"session": "2026-12-30", "role": "entry", "state": "problem",
             "detail": "no entry record was written for this session"}])
    assert monitor.needs_lines(DAY, NIGHT, tmp_path) == [
        "options book: entry session 2026-12-30: no entry record was written for this session"]


def test_a_report_not_rewritten_after_the_close_is_named(tmp_path):
    _write(tmp_path / "book.json", "2026-12-29T21:12:05+00:00", [])
    lines = monitor.needs_lines(DAY, NIGHT, tmp_path)
    assert lines == ["options book: the report was not rewritten after today's close, so today's session is not checked"]
    # before the report job has had its time, nothing is said yet
    assert monitor.needs_lines(DAY, datetime(2026, 12, 30, 16, 5, tzinfo=ET), tmp_path) == []


def test_no_file_ever_and_a_day_that_is_not_a_session_are_silent(tmp_path):
    assert monitor.needs_lines(DAY, NIGHT, tmp_path) == []                       # the book never wrote a report
    _write(tmp_path / "book.json", "2026-12-24T21:12:05+00:00", [])
    assert monitor.needs_lines(date(2026, 12, 26), datetime(2026, 12, 26, 20, 50, tzinfo=ET), tmp_path) == []   # Saturday


def test_an_unreadable_report_is_named_never_silent(tmp_path):
    (tmp_path / "book.json").write_text("{not json")
    assert monitor.needs_lines(DAY, NIGHT, tmp_path) == ["options book: the report file could not be read"]
    (tmp_path / "book.json").write_text("[]")
    assert monitor.needs_lines(DAY, NIGHT, tmp_path) == ["options book: the report file has an unexpected shape"]


def test_the_drill_is_checked_only_while_it_runs_and_is_labelled(tmp_path):
    _write(tmp_path / "book.json", "2026-12-30T21:12:05+00:00", [])
    d = tmp_path / "drill"
    d.mkdir()
    (d / "plan.json").write_text("{}")
    lines = monitor.needs_lines(DAY, NIGHT, tmp_path)                             # running, no report at all
    assert lines == ["options drill (machinery check, not performance): no report file was written"]
    _write(d / "book.json", "2026-12-30T21:13:04+00:00",
           [{"session": "2026-12-30", "role": "exit", "state": "problem", "detail": "the position is still held"}])
    lines = monitor.needs_lines(DAY, NIGHT, tmp_path)
    assert lines == ["options drill (machinery check, not performance): exit session 2026-12-30: the position is still held"]
    (d / "done").write_text("x")                                                  # finished: an old report date is fine
    _write(d / "book.json", "2026-12-23T21:13:04+00:00", [])
    assert monitor.needs_lines(DAY, NIGHT, tmp_path) == []


def test_the_nightly_report_calls_it(tmp_path, monkeypatch):
    from sgt.ops import digest

    monkeypatch.setattr(monitor, "needs_lines", lambda day, now: ["options book: a line"])
    assert "options book: a line" in digest.options_needs(DAY, NIGHT)
    def boom(day, now):
        raise RuntimeError("x")
    monkeypatch.setattr(monitor, "needs_lines", boom)
    assert "options book: tonight's session check could not run" in digest.options_needs(DAY, NIGHT)
