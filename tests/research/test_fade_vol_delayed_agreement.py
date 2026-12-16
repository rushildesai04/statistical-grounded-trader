"""Part C of prereg_fade_vol_executable_2026-12-16: the volatility group from official bars as they stand 16 minutes
before the entry. No network, no real data, no result column; the guard test never starts the real run."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
import fade_vol_delayed_agreement as dl  # noqa: E402
import fade_vol_exec_forward as fw  # noqa: E402
import fade_vol_exec_study as st  # noqa: E402
from fade_volsize_study import sigma  # noqa: E402

DAY = "2026-12-01"
AT = pd.Timestamp(f"{DAY} 16:00", tz="UTC")


def save(cache: Path, sym: str, closes, start=f"{DAY} 14:30") -> None:
    t0 = pd.Timestamp(start, tz="UTC")
    rows = [{"ts": (t0 + pd.Timedelta(minutes=i)).isoformat(), "low": c, "close": c} for i, c in enumerate(closes)]
    (cache / f"sip_{sym}_{DAY}.json").write_text(json.dumps(rows))


def walk(seed: int, sd: float, n: int, start: float = 10.0) -> list[float]:
    return (start * np.exp(np.cumsum(np.random.default_rng(seed).normal(0, sd, n)))).tolist()


def events(rows) -> pd.DataFrame:
    return pd.DataFrame({"symbol": [r[0] for r in rows], "session": [DAY] * len(rows), "entry_ts": [str(AT)] * len(rows),
                         "entry": [10.0] * len(rows), "sigma": [r[1] for r in rows]})


def test_the_script_reads_no_result_and_makes_no_request():
    src = Path(dl.__file__).read_text()
    code = src[src.index("from __future__"):]
    for word in ("ib_avail", "price_test", "stamps", "loan", "net", "httpx", "get_secret", "vendor_budget"):
        assert word not in code, word
    assert dl.DELAY == pd.Timedelta(minutes=16) and (dl.KNOWN_MIN, dl.SIDE_MIN) == (0.90, 0.90)


def test_delayed_sigma_uses_only_bars_complete_sixteen_minutes_before_the_entry(tmp_path):
    calm = walk(1, 0.004, 60)                                   # 14:30 .. 15:29: quiet
    late = walk(2, 0.05, 30, start=calm[-1])                    # 15:30 .. 15:59: the run that makes the alert
    save(tmp_path, "AAA", calm + late)
    frame = fw.minute_bars(None, "AAA", DAY, "sip", tmp_path)
    registered = sigma(fw.OneDay(frame), "AAA", DAY, AT)
    t = dl.delayed(events([("AAA", registered)]), tmp_path)
    cut = frame[frame.ts + pd.Timedelta(minutes=1) <= AT - pd.Timedelta(minutes=16)]
    assert cut.ts.max() == pd.Timestamp(f"{DAY} 15:43", tz="UTC")                    # the 15:43 bar is complete at 15:44
    assert t.sigma_delayed.iloc[0] == pytest.approx(sigma(fw.OneDay(cut), "AAA", DAY, AT))
    assert t.sigma_delayed.iloc[0] != pytest.approx(registered)
    assert st.group(np.array([registered]))[0] == st.GROUPS[2]                        # registered: M and above


def test_a_bar_set_not_on_disk_is_unknown_and_never_requested(tmp_path):
    t = dl.delayed(events([("ZZZ", 0.03)]), tmp_path)            # the client is None: a request would raise
    assert not t.bars_read.iloc[0] and t.sigma_delayed.iloc[0] is None
    assert list(tmp_path.iterdir()) == []


def test_too_few_bars_before_the_delayed_time_is_unknown(tmp_path):
    save(tmp_path, "BBB", walk(3, 0.03, 25), start=f"{DAY} 15:35")                    # trading began 25 minutes before the entry
    save(tmp_path, "CCC", walk(3, 0.03, 30), start=f"{DAY} 15:30")
    t = dl.delayed(events([("BBB", 0.03), ("CCC", 0.03)]), tmp_path)
    frame = fw.minute_bars(None, "BBB", DAY, "sip", tmp_path)
    assert int((frame.ts + pd.Timedelta(minutes=1) <= AT - dl.DELAY).sum()) == 9      # 15:35 .. 15:43: under the 11 closes needed
    assert t.bars_read.all()
    b, c = t.sigma_delayed.iloc[0], t.sigma_delayed.iloc[1]
    assert b is None or np.isnan(b)                                                   # read, and not computable: unknown
    assert c is not None and np.isfinite(c)                                           # 14 complete closes at 15:44: computable


def table(reg, dly) -> pd.DataFrame:
    return pd.DataFrame({"symbol": [f"S{i}" for i in range(len(reg))], "session": [DAY] * len(reg), "sigma": reg,
                         "sigma_delayed": dly, "bars_read": [True] * len(reg)})


def test_counts_name_their_denominators_and_add_to_the_population():
    lo, mid, hi = st.CALM / 2, (st.CALM + st.M) / 2, st.M * 1.5
    reg = [hi, hi, hi, mid, lo, np.nan]
    dly = [hi, mid, np.nan, hi, lo, lo]
    r = dl.counts(table(reg, dly))
    assert r["alerts"] == 6 and r["delay_minutes"] == 16
    assert r["of_registered_sigma_known"] == {"n": 5, "delayed_sigma_known": 4, "delayed_sigma_unknown": 1, "share_known": 0.8}
    b = r["of_both_known"]
    assert (b["n"], b["same_group"], b["same_side_of_M"]) == (4, 2, 2)
    assert (b["wrong_side_reads_at_or_above_M"], b["wrong_side_reads_below_M"]) == (1, 1)
    assert r["of_registered_M_and_above"] == {"n": 3, "delayed_at_or_above_M": 1, "delayed_below_M": 1, "delayed_unknown": 1}
    x = r["registered_group_by_delayed_group"]
    assert sum(sum(v.values()) for v in x.values()) == r["alerts"]
    assert x[st.GROUPS[3]][st.GROUPS[0]] == 1                    # registered unknown stays outside every share
    assert r["reading"] == "NOT A STAND-IN"


@pytest.mark.parametrize(("known", "same", "expect"), [
    (9, 9, "A STAND-IN WORTH ONE FORWARD SHADOW"),               # 90% known, 100% of them on the registered side
    (8, 8, "NOT A STAND-IN"),                                    # 80% known
    (10, 9, "A STAND-IN WORTH ONE FORWARD SHADOW"),              # exactly 90% on the registered side
    (10, 8, "NOT A STAND-IN"),
    (0, 0, "NOT A STAND-IN"),                                    # nothing known: no share, never a pass
])
def test_the_reading_is_the_registered_rule(known, same, expect):
    hi, lo = st.M * 1.5, st.CALM / 2
    dly = [hi] * same + [lo] * (known - same) + [np.nan] * (10 - known)
    assert dl.counts(table([hi] * 10, dly))["reading"] == expect


def test_main_runs_once_on_features_only(tmp_path, monkeypatch, capsys):
    cache = tmp_path / "out" / "bars"
    cache.mkdir(parents=True)
    (tmp_path / "in").mkdir()
    save(cache, "AAA", walk(4, 0.03, 90))
    events([("AAA", 0.03)]).to_csv(tmp_path / "in" / "events.csv", index=False)
    monkeypatch.setattr(dl, "IN", tmp_path / "in")
    monkeypatch.setattr(dl, "OUT", tmp_path / "out")
    monkeypatch.setattr(dl, "RESULT", tmp_path / "out" / "delayed_agreement.json")
    assert dl.main() == 0
    res = json.loads((tmp_path / "out" / "delayed_agreement.json").read_text())
    assert res["alerts"] == 1 and res["official_bars_not_on_disk"] == 0
    assert list(pd.read_csv(tmp_path / "out" / "delayed_alerts.csv").columns) == ["symbol", "session", "sigma", "sigma_delayed", "bars_read"]
    capsys.readouterr()
    assert dl.main() == 1 and "not run" in capsys.readouterr().out
