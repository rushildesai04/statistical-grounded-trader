"""Point-in-time companion to the registered high-fee read (2026-12-25). The registered module is not touched."""
from __future__ import annotations

import json
import sqlite3
from pathlib import Path

import pandas as pd
import pytest

from sgt.fast import high_fee_pit as pit
from sgt.fast import high_fee_read as hf


def _list(root: Path, stamp: str, received: str | None, rows: dict[str, tuple[int, float | None]]) -> None:
    """One stored list: folder YYYYMMDD, file HHMM (UTC stamp)."""
    d = root / stamp[:8]
    d.mkdir(parents=True, exist_ok=True)
    df = pd.DataFrame([{"symbol": s, "avail": a, "fee": f} for s, (a, f) in rows.items()])
    df["snap"] = f"{stamp[:4]}-{stamp[4:6]}-{stamp[6:8]}T{stamp[8:10]}:{stamp[10:12]}:00+00:00"
    if received is not None:
        df["received"] = received
    df.to_parquet(d / f"{stamp[8:12]}.parquet")


def _world(tmp_path: Path, alerts: list[tuple], results: list[tuple]) -> tuple[Path, Path, Path]:
    ops, fwd, root = tmp_path / "ops.db", tmp_path / "forward.csv", tmp_path / "borrow"
    con = sqlite3.connect(ops)
    con.execute("CREATE TABLE fade_trades(id INTEGER PRIMARY KEY, symbol, session, posted_at, created_at, ib_avail, ib_fee)")
    con.executemany("INSERT INTO fade_trades(symbol, session, posted_at, created_at, ib_avail, ib_fee) VALUES (?,?,?,?,?,?)",
                    alerts)
    con.commit()
    con.close()
    pd.DataFrame(results, columns=["symbol", "session", "gross", "cost_rt"]).to_csv(fwd, index=False)
    root.mkdir()
    return ops, fwd, root


def _posted(*rows: tuple[str, str, str]) -> pd.DataFrame:
    """The forward record's own events: symbol, session, post time of the REGISTERED alert."""
    return pd.DataFrame(rows, columns=["symbol", "session", "posted_at"])


def test_the_cohort_is_what_the_list_in_hand_said_never_what_a_later_row_recorded(tmp_path):
    D = "2026-12-21"
    ops, fwd, root = _world(tmp_path, [
        # AAA: our row was written 15:00:09; the record stamped no fact on it; a LATER alert of the session did (low fee)
        ("AAA", D, f"{D}T15:00:00+00:00", f"{D}T15:00:09+00:00", None, None),
        ("AAA", D, f"{D}T16:30:00+00:00", f"{D}T16:30:05+00:00", 9000, 20.0),
        # BBB: recorded high fee at the event, and the list agrees
        ("BBB", D, f"{D}T15:10:00+00:00", f"{D}T15:10:04+00:00", 500, 300.0),
        # CCC: not on the list in hand = no shares
        ("CCC", D, f"{D}T15:20:00+00:00", f"{D}T15:20:04+00:00", None, None),
        # DDD: the registered alert (15:30) has no stored receipt; an EARLIER alert of another kind has a row. That
        # row is not the registered event and must never lend it a moment
        ("DDD", D, f"{D}T14:50:00+00:00", f"{D}T14:50:03+00:00", 100, 500.0),
        # FFF: the registered alert was received six minutes after its post: not an event at that timing
        ("FFF", D, f"{D}T15:40:00+00:00", f"{D}T15:46:30+00:00", 100, 500.0),
    ], [("AAA", D, 0.10, 0.01), ("BBB", D, 0.05, 0.01), ("CCC", D, -0.02, 0.01), ("DDD", D, 0.2, 0.01), ("EEE", D, 0.0, 0.0),
        ("FFF", D, 0.3, 0.01)])
    posted = _posted(("AAA", D, f"{D}T15:00:00+00:00"), ("BBB", D, f"{D}T15:10:00+00:00"), ("CCC", D, f"{D}T15:20:00+00:00"),
                     ("DDD", D, f"{D}T15:30:00+00:00"), ("FFF", D, f"{D}T15:40:00+00:00"))
    _list(root, "202612211445", f"{D}T14:47:00+00:00", {"AAA": (4000, 450.0), "BBB": (500, 300.0), "DDD": (100, 500.0),
                                                        "FFF": (100, 500.0)})
    # stamped 14:59 but RECEIVED 15:02: not in hand at the 15:01:00 decision, whatever its stamp says
    _list(root, "202612211459", f"{D}T15:02:00+00:00", {"AAA": (9000, 20.0), "BBB": (500, 300.0), "DDD": (100, 500.0),
                                                        "FFF": (100, 500.0)})
    ev = hf.events(fwd, ops, after=None, until=D)
    got = pit.cohorts(ev, ops, root, posted).set_index("symbol")
    # the decision is the later of the receipt (15:00:09) and the tested minute's start (15:01:00)
    assert got["T"]["AAA"] == pd.Timestamp(f"{D}T15:01:00+00:00")
    assert got.cohort["AAA"] == "lf" and got.pit["AAA"] == "hf"          # the record says low fee; at the event it was high
    assert got.pit_stamp["AAA"].startswith("2026-12-21T14:45") and got.pit_basis["AAA"] == "receipt time"
    assert (got.pit["BBB"], got.pit["CCC"]) == ("hf", "none")
    assert got.pit["DDD"] == "unknown" and got.pit_basis["DDD"] == pit.NO_RECEIPT
    assert got.pit["FFF"] == "unknown" and got.pit_basis["FFF"] == pit.LATE
    assert got.pit["EEE"] == "unknown" and got.pit_basis["EEE"] == "not an event of the forward record"
    s = pit.summary(fwd, ops, root, ev, posted)
    assert s["counts"] == {"hf": 2, "lf": 0, "none": 1, "unknown": 3}
    assert s["registered_by_point_in_time"]["lf"] == {"hf": 1, "none": 0, "unknown": 0}
    assert s["result"]["hf_alerts"] == 2 and s["result"]["hf_mean_net"] == pytest.approx((0.09 + 0.04) / 2)
    assert "verdict" not in s["result"] and "NOT the registered evaluation" in s["note"]


def test_lists_without_a_receipt_time_and_stale_lists(tmp_path):
    D = "2026-11-10"
    ops, fwd, root = _world(tmp_path, [
        ("AAA", D, f"{D}T15:00:00+00:00", f"{D}T15:00:05+00:00", None, None),
        ("BBB", D, f"{D}T19:30:00+00:00", f"{D}T19:30:02+00:00", None, None),
        ("NNN", D, f"{D}T15:00:00+00:00", None, None, None),             # a row without its receipt time: no moment
    ], [("AAA", D, 0.1, 0.0), ("BBB", D, 0.1, 0.0), ("NNN", D, 0.1, 0.0)])
    posted = _posted(("AAA", D, f"{D}T15:00:00+00:00"), ("BBB", D, f"{D}T19:30:00+00:00"), ("NNN", D, f"{D}T15:00:00+00:00"))
    _list(root, "202611101430", None, {"AAA": (100, 150.0), "BBB": (100, 150.0)})
    _list(root, "202611101450", None, {"AAA": (100, 20.0)})              # stamped 11 minutes before: not yet in hand
    ev = hf.events(fwd, ops, after=None, until=D)
    got = pit.cohorts(ev, ops, root, posted).set_index("symbol")
    assert got.pit["AAA"] == "hf" and got.pit_basis["AAA"] == "stamp + 15 minutes"
    assert got.pit["BBB"] == "unknown"                                    # the newest list is over three hours old
    assert got.pit["NNN"] == "unknown" and got.pit_basis["NNN"] == pit.NO_RECEIPT
    (root / "20261110" / "1455.parquet").write_bytes(b"not a parquet file")
    assert pit.cohorts(ev, ops, root, posted).set_index("symbol").pit["AAA"] == "hf"   # an unreadable list is skipped


def test_the_companion_is_written_once_beside_the_registered_read_and_never_touches_it(tmp_path):
    D = "2026-12-21"
    ops, fwd, root = _world(tmp_path, [("AAA", D, f"{D}T15:00:00+00:00", f"{D}T15:00:09+00:00", 4000, 450.0),
                                       ("LLL", D, f"{D}T15:05:00+00:00", f"{D}T15:05:09+00:00", 4000, 5.0)],
                            [("AAA", D, 0.10, 0.01), ("LLL", D, 0.0, 0.01)])
    _list(root, "202612211445", f"{D}T14:47:00+00:00", {"AAA": (4000, 450.0), "LLL": (4000, 5.0)})
    out = tmp_path / "out"
    out.mkdir()
    registered = out / "high_fee_read_60.json"
    registered.write_text(json.dumps({"cut_session": D, "result": {"verdict": "x"}}))
    before = registered.read_bytes()
    stored = {"60": json.loads(before)}
    asked = []

    def posted():
        asked.append(1)
        return _posted(("AAA", D, f"{D}T15:00:00+00:00"), ("LLL", D, f"{D}T15:05:00+00:00"))
    path = pit.write_companion(fwd, ops, root, out, stored, posted)
    doc = json.loads(path.read_text())
    assert path.name == "high_fee_read_60_point_in_time.json" and doc["read_point"] == 60 and doc["cut_session"] == D
    assert doc["result"]["hf_alerts"] == 1 and "verdict" not in doc["result"]
    assert pit.write_companion(fwd, ops, root, out, stored, posted) is None and registered.read_bytes() == before
    assert pit.write_companion(fwd, ops, root, out, {}, posted) is None   # sealed: nothing on file, nothing computed
    assert asked == [1]                                                   # the event loader runs only when a file is written
