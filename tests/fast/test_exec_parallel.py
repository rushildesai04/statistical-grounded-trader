"""scripts/exec_parallel.py: the diagnostic calculation beside the frozen ledger, on a fake tape (no network).
Adoption boundary A (owner 2026-12-01): prospective, parallel, the frozen figures authoritative."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
import exec_parallel as job  # noqa: E402
from sgt.fast import exec_model as em  # noqa: E402

DAY = "2026-12-03"
T0 = pd.Timestamp(f"{DAY} 15:00:00", tz="UTC")
CLOSE = pd.Timestamp(f"{DAY} 21:00:00", tz="UTC")


class Base:
    """Flat $10 tape (bid 9.95 / ask 10.05), a regular print every 20 s, plus whatever rows a test adds."""

    def __init__(self, extra=(), tape="A", high=None, fail=False):
        reg = " " if tape in ("A", "B") else "@"
        self.rows = [{"t": (T0 + pd.Timedelta(seconds=k)).isoformat(), "p": 10.0, "s": 100, "c": [reg], "z": tape, "i": k, "x": "N"}
                     for k in range(0, 4000, 20)] + list(extra)
        self.high, self.fail, self.calls = high or {}, fail, 0

    def raw_trades(self, symbol, start, end):
        self.calls += 1
        if self.fail:
            raise em.NoData("trades")
        return [r for r in self.rows if start <= pd.Timestamp(r["t"]) < end]

    def quote(self, symbol, at):
        self.calls += 1
        return {"bid": 9.95, "ask": 10.05, "bid_size": 1e9, "ask_size": 1e9, "t": at.isoformat()}

    def day(self, symbol, session):
        ts = pd.date_range(T0 - pd.Timedelta(minutes=30), periods=120, freq="1min")
        f = pd.DataFrame({"ts": ts, "open": 10.0, "high": 10.0, "low": 10.0, "close": 10.0, "rth": True})
        for minute, v in self.high.items():
            f.loc[f.ts == pd.Timestamp(f"{DAY} {minute}", tz="UTC"), "high"] = v
        f.attrs["close"] = CLOSE
        return f

    def prior(self, symbol, session):
        return 10.0, 9.8, 10.1


def short(i=1, session=DAY, **kw):
    r = {"id": i, "symbol": "AAA", "session": session, "alert_type": "volume_spike", "weight": 0.05,
         "posted_at": f"{session}T15:00:20+00:00", "created_at": f"{session}T15:00:40+00:00",
         "est_entry_at": f"{session}T15:01:12+00:00", "est_entry": 10.0, "entry_ts": f"{session} 15:01:00+00:00",
         "entry": 10.0, "cover": 9.9, "reason": "60 min", "net": 0.0, "ib_avail": 100_000, "alp_shortable": 1}
    return {**r, **kw}


def avg(at, px, tape="A"):
    return {"t": f"{DAY}T{at}+00:00", "p": px, "s": 500, "c": ["B"], "z": tape, "i": 9_000_000, "x": "D"}


def reg(at, px, tape="A"):
    return {"t": f"{DAY}T{at}+00:00", "p": px, "s": 500, "c": [" " if tape != "C" else "@"], "z": tape, "i": 9_000_001, "x": "N"}


def lines(path):
    return [json.loads(x) for x in path.read_text().splitlines()]


def run(tmp_path, base, rows=None, tape="A", stored=None, now=None):
    path = tmp_path / "parallel.jsonl"
    c = job.nightly(base, {"short": rows if rows is not None else [short()]}, lambda s, d: tape, stored or {}, path, now=now)
    return c, path


def test_a_tape_a_record_with_no_average_price_print_is_computed_and_identical(tmp_path):
    c, path = run(tmp_path, Base())
    (r,) = lines(path)
    assert r["status"] == "identical" and r["fields_that_differ"] == [] and r["average_price_prints_read"] == 0 and r["retry"] is False
    assert r["cleaning_frozen"].startswith("exec_model v1 + intrabar.clean_trades (frozen")
    assert r["cleaning_parallel"] == "exec_model v1 + average-price-per-tape-v1 2026-12-01 (diagnostic only)"
    assert r["frozen_recomputed"]["model"]["status"] == "ok" and r["parallel"]["model"] == r["frozen_recomputed"]["model"]
    assert r["effective_from"] == "2026-12-03" and r["tape"] == "A"
    assert c == {"records": 1, "tape_ab": 1, "identical": 1, "different": 0, "ab_not_computed": 0, "tape_c_not_eligible": 0,
                 "tape_unknown": 0, "to_retry": 0}


def test_an_average_price_print_that_matters_makes_the_two_results_different_and_both_are_kept(tmp_path):
    """Stop level 11.94 (20% above the 9.95 entry). In the 15:10 minute the official bar reaches it; an average-price
    print at 12.50 comes 30 s before the first real trade at the level. Frozen: the crossing is the average-price
    print. Per tape: it is the real trade. Only the exit's time differs here; both results are stored."""
    base = Base(extra=[avg("15:10:10", 12.50), reg("15:10:40", 11.95)], high={"15:10:00": 11.95})
    c, path = run(tmp_path, base)
    (r,) = lines(path)
    assert r["status"] == "different" and r["fields_that_differ"] == ["exit_at"] and r["average_price_prints_read"] == 1
    f, p = r["frozen_recomputed"]["model"], r["parallel"]["model"]
    assert f["reason"] == p["reason"] == "stop" and f["exit_at"].startswith(f"{DAY}T15:10:11") and p["exit_at"].startswith(f"{DAY}T15:10:41")
    assert c["different"] == 1 and c["identical"] == 0


def test_an_average_price_print_that_does_not_matter_is_counted_and_the_results_are_identical(tmp_path):
    c, path = run(tmp_path, Base(extra=[avg("15:01:30", 10.40)]))               # in the minute after the entry order: read by both
    (r,) = lines(path)
    assert r["status"] == "identical" and r["average_price_prints_read"] == 1
    _, far = run(tmp_path / "far" if (tmp_path / "far").mkdir() is None else None, Base(extra=[avg("15:10:10", 10.40)]))
    assert lines(far)[0]["average_price_prints_read"] == 0                        # a minute the model never reads: not counted


def test_a_tape_c_record_is_listed_as_not_eligible_and_costs_no_request(tmp_path):
    base = Base(tape="C")
    c, path = run(tmp_path, base, tape="C")
    (r,) = lines(path)
    assert r["status"] == "not computed" and r["retry"] is False and r["why"].startswith("tape C stock") and base.calls == 0
    assert c["tape_c_not_eligible"] == 1 and c["tape_ab"] == 0 and "frozen_recomputed" not in r


def test_an_unread_tape_and_failed_data_are_not_computed_with_the_reason_and_are_tried_again(tmp_path):
    base = Base()
    c, path = run(tmp_path, base, tape=None)
    assert lines(path)[-1]["why"] == "the stock's tape could not be read" and c["to_retry"] == 1 and c["tape_unknown"] == 1
    base.fail = True
    c, _ = run(tmp_path, base, tape="A")
    assert lines(path)[-1]["status"] == "not computed" and "official data could not be read" in lines(path)[-1]["why"] and c["to_retry"] == 1
    base.fail = False
    c, _ = run(tmp_path, base, tape="A")
    assert lines(path)[-1]["status"] == "identical" and c == {"records": 1, "tape_ab": 1, "identical": 1, "different": 0,
                                                              "ab_not_computed": 0, "tape_c_not_eligible": 0, "tape_unknown": 0, "to_retry": 0}
    n = base.calls
    run(tmp_path, base, tape="A")
    assert base.calls == n and len(lines(path)) == 3                      # a final line is never computed again


def test_prospective_only_a_session_before_the_named_one_is_never_touched(tmp_path):
    base = Base()
    c, path = run(tmp_path, base, rows=[short(1, session="2026-12-02"), short(2, session="2026-11-30")])
    assert not path.exists() or lines(path) == []
    assert base.calls == 0 and c["records"] == 0
    assert job.EFFECTIVE_FROM == "2026-12-03"


def test_the_stored_ledger_line_is_compared_with_tonights_frozen_recomputation(tmp_path):
    _, path = run(tmp_path, Base())
    model = lines(path)[0]["frozen_recomputed"]["model"]
    same = tmp_path / "a"; same.mkdir()
    diff = tmp_path / "b"; diff.mkdir()
    _, p1 = run(same, Base(), stored={("short", 1): {"model": model}})
    _, p2 = run(diff, Base(), stored={("short", 1): {"model": {**model, "exit": 1.0}}})
    assert lines(p1)[0]["ledger_line_equals_frozen_recomputation"] is True
    assert lines(p2)[0]["ledger_line_equals_frozen_recomputation"] is False
    assert lines(path)[0]["ledger_line_equals_frozen_recomputation"] is None       # no ledger line yet for that trade


def test_both_calculations_read_the_same_fetched_rows(tmp_path):
    base = Base()
    run(tmp_path, base)
    one = base.calls
    src = job.Source(base)
    a, b = src.view(job.clean_trades), src.view(job.pr.clean_trades_average_price_per_tape)
    before = base.calls
    a.trades("AAA", T0, T0 + pd.Timedelta(seconds=60)); b.trades("AAA", T0, T0 + pd.Timedelta(seconds=60))
    a.quote("AAA", T0); b.quote("AAA", T0)
    assert base.calls == before + 2 and one > 0                           # one fetch of the rows, one of the quote, for both


def test_the_counts_line_adds_up_and_the_file_is_private(tmp_path):
    path = tmp_path / "parallel.jsonl"
    tapes = {1: "A", 2: "C", 3: None, 4: "B"}
    c = job.nightly(Base(), {"short": [short(i) for i in tapes]}, lambda s, d: tapes[len(lines(path)) + 1] if path.exists() else tapes[1], {}, path)
    assert c["records"] == 4 == c["tape_ab"] + c["tape_c_not_eligible"] + c["tape_unknown"]
    assert c["tape_ab"] == c["identical"] + c["different"] + c["ab_not_computed"]
    text = job.line(c)
    assert "4 settled trades; 2 in tape A/B stocks: 2 identical, 0 different, 0 not computed; 1 in tape C stocks" in text
    assert "the frozen figures stay authoritative" in text and path.stat().st_mode & 0o777 == 0o600


def test_isolation_the_step_writes_only_its_own_file_and_nothing_authoritative_knows_it(tmp_path, monkeypatch):
    root = Path(__file__).resolve().parents[2]
    for f in ("scripts/exec_ledger.py", "src/sgt/fast/exec_model.py", "src/sgt/fast/exec_book.py", "src/sgt/decision/intrabar.py",
              "scripts/fade_live.py", "src/sgt/fast/fade.py", "src/sgt/fast/long_book.py", "src/sgt/ops/summary.py"):
        text = (root / f).read_text()
        assert "exec_parallel" not in text and "clean_trades_average_price_per_tape" not in text and "parallel_average_price" not in text, f
    assert job.OUT.name == "parallel_average_price.jsonl" and job.OUT != job.LEDGER
    src = (root / "scripts/exec_parallel.py").read_text()
    assert "mode=ro" in src and src.count("os.open(") == 1 and ".write_text(" not in src         # one writer, its own file; the db read-only

    def boom():
        raise RuntimeError("net -0.0931 for XYZ")
    monkeypatch.setattr(job, "run", boom)
    assert job.main(["nightly"]) == 1


def test_an_error_inside_one_record_is_a_reason_by_type_and_the_night_goes_on(tmp_path, monkeypatch):
    def boom(api, r):
        raise KeyError("net -0.0931")
    monkeypatch.setattr(job.el, "short_row", boom)
    c, path = run(tmp_path, Base(), rows=[short(1), short(2)])
    assert [r["why"] for r in lines(path)] == ["error (KeyError)", "error (KeyError)"] and c["to_retry"] == 2
    assert "0.0931" not in path.read_text()


def test_the_job_is_scheduled_once_after_the_ledger_in_its_own_folder_and_its_failure_is_visible():
    root = Path(__file__).resolve().parents[2]
    cron = [ln.split() for ln in (root / "deploy/fly/crontab").read_text().splitlines() if ln.strip() and not ln.startswith("#")]
    mine = [c for c in cron if c[-1] == "execparallel"]
    ledger = [c for c in cron if c[-1] == "execledger"]
    assert len(mine) == 1 and mine[0][:5] == ["29", "21", "*", "*", "1-5"] and (int(ledger[0][1]), int(ledger[0][0])) < (21, 29)
    ent = (root / "deploy/fly/entrypoint.sh").read_text()
    assert ent.count("execparallel)") == 1 and "run reports/exec_parallel/run.log python /app/scripts/exec_parallel.py nightly" in ent
    assert job.OUT.parent.name == "exec_parallel" and job.LEDGER.parent.name == "exec_model"       # never beside the ledger
    sys.path.insert(0, str(root / "scripts"))
    import ops_notify
    assert "untouched" in ops_notify.JOBS["execparallel"][1]


def test_a_window_cut_at_its_page_bound_is_never_called_identical(tmp_path):
    """Owner 2026-12-01: an incomplete tape must not produce a false "identical". The fetch raises at the page bound;
    the record is "not computed" and is tried again."""
    class Cut(Base):
        def raw_trades(self, symbol, start, end):
            raise em.NoData("trades: more than the page bound in one span")
    c, path = run(tmp_path, Cut())
    (r,) = lines(path)
    assert r["status"] == "not computed" and r["retry"] is True and "page bound" in r["why"] and "frozen_recomputed" not in r
    assert c["identical"] == 0 and c["ab_not_computed"] == 1 and c["to_retry"] == 1


def test_a_tape_the_cleaning_empties_is_a_difference_not_a_missing_comparison(tmp_path):
    """Review 2026-12-01: if every print the model needs is an average-price print, the parallel side has no data while
    the frozen side has a result. That is the cleaning at work: recorded as different, with both outputs."""
    class OnlyAverage(Base):
        def __init__(self):
            super().__init__()
            self.rows = [{**r, "c": ["B"]} for r in self.rows]
    c, path = run(tmp_path, OnlyAverage())
    (r,) = lines(path)
    assert r["status"] == "different" and "status" in r["fields_that_differ"] and r["retry"] is False
    assert r["frozen_recomputed"]["model"]["status"] == "ok" and r["parallel"]["model"]["status"] != "ok"


def test_the_two_calculations_differ_in_the_cleaning_and_in_nothing_else():
    """Same record, same sizing, same quotes, same bars, same prior closes, same model code: only ``trades`` differs."""
    base = Base()
    src = job.Source(base)
    a, b = src.view(job.clean_trades), src.view(job.pr.clean_trades_average_price_per_tape)
    for name in ("quote", "day", "prior"):
        assert getattr(a, name) == getattr(b, name), name                      # the very same callables
    ta, tb = a.tape("AAA", DAY), b.tape("AAA", DAY)
    assert ta.close == tb.close and ta.bars.equals(tb.bars) and ta.quote == tb.quote
    row = short()
    seen = []
    orig = job.el.short_row
    try:
        job.el.short_row = lambda api, r: (seen.append((dict(r), r is row)), orig(api, r))[1]
        job.record(base, "short", row, "A", None)
    finally:
        job.el.short_row = orig
    assert len(seen) == 2 and seen[0][0] == seen[1][0] == row and not seen[0][1] and not seen[1][1]   # equal inputs, each a copy
    clean = [r for r in base.rows]
    assert job.clean_trades(clean).tolist() == job.pr.clean_trades_average_price_per_tape(clean).tolist()   # no B print: same tape
