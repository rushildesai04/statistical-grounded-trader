"""The registered high-fee read (prereg_fade_high_fee_2026-12-23): sealed before a read point, computed once, the
frozen rule's membership and arithmetic."""
from __future__ import annotations

import json
import sqlite3

import numpy as np
import pandas as pd
import pytest

from sgt.fast import high_fee_read as hf


def make(tmp_path, events, extra_alerts=()):
    """events: (symbol, session, avail, fee, gross). One alert row each at 10:00 ET; cost_rt 0.01."""
    db = tmp_path / "ops.db"
    db.unlink(missing_ok=True)
    c = sqlite3.connect(db)
    c.execute("CREATE TABLE fade_trades(id INTEGER PRIMARY KEY AUTOINCREMENT, symbol, session, posted_at, ib_avail, "
              "ib_fee, channel, message_id)")
    for sym, ses, avail, fee, _ in events:
        c.execute("INSERT INTO fade_trades(symbol, session, posted_at, ib_avail, ib_fee, channel, message_id) VALUES "
                  "(?,?,?,?,?,'SECRET',1)", (sym, ses, f"{ses}T15:00:00+00:00", avail, fee))
    for sym, ses, at, avail, fee in extra_alerts:
        c.execute("INSERT INTO fade_trades(symbol, session, posted_at, ib_avail, ib_fee, channel, message_id) VALUES "
                  "(?,?,?,?,?,'SECRET',1)", (sym, ses, at, avail, fee))
    c.commit()
    c.close()
    fwd = tmp_path / "forward.csv"
    pd.DataFrame([{"symbol": s, "session": d, "alert_type": "x", "entry": 2.0, "cost_rt": 0.01, "gross": g,
                   "net": g - 0.015} for s, d, _, _, g in events]).to_csv(fwd, index=False)
    return fwd, db


def sessions(n, start="2026-12-21"):
    return [d.strftime("%Y-%m-%d") for d in pd.bdate_range(start, periods=n)]


def forward_sample(n_hf, gross=0.05, lf_gross=-0.02, per_session=4):
    out, k = [], 0
    for d in sessions(n_hf // per_session + 2):
        for _ in range(per_session):
            if k < n_hf:
                out.append((f"H{k}", d, 5000, 250.0, gross))
                k += 1
        out.append((f"L{d[-5:].replace('-', '')}", d, 9000, 12.0, lf_gross))
        out.append((f"N{d[-5:].replace('-', '')}", d, 0, None, 0.3))
    return out


def test_cohorts_follow_the_registration():
    assert [hf.cohort(*x) for x in ((None, None), (0, 500.0), (10, 100.0), (10, 99.99), (10, None), (float("nan"), 1))] \
        == ["unknown", "none", "hf", "lf", "lf", "unknown"]


def test_before_sixty_high_fee_alerts_nothing_is_loaded_or_computed(tmp_path, monkeypatch):
    fwd, db = make(tmp_path, forward_sample(59) + [("OLD", "2026-12-18", 5000, 300.0, 0.9)])
    monkeypatch.setattr(hf, "with_results", lambda *a, **k: pytest.fail("the result columns were read while sealed"))
    monkeypatch.setattr(hf, "evaluate", lambda *a, **k: pytest.fail("a result was computed while sealed"))
    st = hf.read(fwd, db, tmp_path / "out")
    assert st["sealed"] and st["new"] is None and st["counts"]["hf"] == 59 and not (tmp_path / "out").exists()
    assert st["counts"]["first_session"] == "2026-12-21"            # the discovery sample is never a member
    assert "SECRET" not in json.dumps(st)


def test_the_read_at_sixty_is_computed_once_on_whole_sessions_and_never_again(tmp_path, monkeypatch):
    fwd, db = make(tmp_path, forward_sample(62))
    st = hf.read(fwd, db, tmp_path / "out")
    r = st["stored"]["60"]
    assert st["new"] == 60 and r["cut_session"] == sessions(15)[14] and r["result"]["hf_alerts"] == 60
    assert r["result"]["verdict"] == "PASS" and abs(r["result"]["hf_mean_net"] - 0.04) < 1e-12      # gross - cost_rt
    assert abs(r["result"]["hf_mean_net_with_locate"] - 0.035) < 1e-12 and r["result"]["lf_alerts"] == 15
    stored = (tmp_path / "out" / "high_fee_read_60.json").read_text()
    monkeypatch.setattr(hf, "evaluate", lambda *a, **k: pytest.fail("a stored read was computed again"))
    again = hf.read(fwd, db, tmp_path / "out")
    assert again["new"] is None and again["stored"]["60"] == r
    assert (tmp_path / "out" / "high_fee_read_60.json").read_text() == stored
    assert not (tmp_path / "out" / "high_fee_read_120.json").exists()     # decided at 60: no second read


def test_fail_inconclusive_and_the_second_read(tmp_path):
    fwd, db = make(tmp_path, forward_sample(60, gross=-0.02))
    assert hf.read(fwd, db, tmp_path / "a")["stored"]["60"]["result"]["verdict"] == "FAIL"
    ev = forward_sample(125, gross=0.03, lf_gross=0.2)               # positive, but below the low-fee mean
    fwd, db = make(tmp_path, ev)
    first = hf.read(fwd, db, tmp_path / "b")
    assert first["stored"]["60"]["result"]["verdict"].startswith("INCONCLUSIVE") and first["new"] == 60
    second = hf.read(fwd, db, tmp_path / "b")
    assert second["new"] == 120 and second["stored"]["120"]["result"]["verdict"] == "FAIL"
    assert second["stored"]["120"]["result"]["hf_alerts"] == 120


def test_concentration_and_the_session_bootstrap(tmp_path):
    ev = forward_sample(60, gross=0.01)
    ev[0] = (ev[0][0], ev[0][1], 5000, 250.0, 5.0)                   # one trade carries the total
    fwd, db = make(tmp_path, ev)
    r = hf.read(fwd, db, tmp_path / "o")["stored"]["60"]["result"]
    checks = {c["name"]: c["ok"] for c in r["checks"]}
    assert r["top5_share"] > 0.5 and not checks["the 5 best trades under 50% of the total"]
    assert r["verdict"].startswith("INCONCLUSIVE")
    sample = hf.with_results(fwd, hf.events(fwd, db))
    by = sample[sample.cohort == "hf"].groupby("session").net.agg(["sum", "count"])
    draws = np.random.default_rng(20261223).integers(0, len(by), size=(10_000, len(by)))
    expect = np.quantile(by["sum"].to_numpy()[draws].sum(1) / by["count"].to_numpy()[draws].sum(1), 0.05)
    assert abs(r["boot_lower_95_one_sided"] - expect) < 1e-12


def test_the_first_recorded_fact_decides_and_a_fact_from_a_later_alert_is_flagged(tmp_path):
    ev = [("AAA", "2026-12-21", None, None, 0.1), ("BBB", "2026-12-21", 5000, 300.0, 0.1)]
    later = [("AAA", "2026-12-21", "2026-12-21T17:30:00+00:00", 5000, 300.0),     # the fact arrived 2.5 h after
             ("AAA", "2026-12-21", "2026-12-21T18:30:00+00:00", 5000, 5.0),       # a later, different fact: ignored
             ("BBB", "2026-12-21", "2026-12-21T12:00:00+00:00", 0, None)]          # before the open: its fact is first
    fwd, db = make(tmp_path, ev, later)
    got = hf.events(fwd, db).set_index("symbol")
    assert got.loc["AAA", "cohort"] == "hf" and bool(got.loc["AAA", "fact_late"]) is True
    assert got.loc["BBB", "cohort"] == "none" and bool(got.loc["BBB", "fact_late"]) is False


def test_bad_inputs_refuse_instead_of_guessing(tmp_path):
    ev = forward_sample(60)
    fwd, db = make(tmp_path, ev)
    df = pd.read_csv(fwd)
    pd.concat([df, df.iloc[:1]]).to_csv(fwd, index=False)
    with pytest.raises(hf.NotReadable):
        hf.read(fwd, db, tmp_path / "o")
    df.loc[0, "gross"] = np.nan
    df.to_csv(fwd, index=False)
    with pytest.raises(hf.NotReadable):
        hf.read(fwd, db, tmp_path / "o")
    assert not (tmp_path / "o").exists()
