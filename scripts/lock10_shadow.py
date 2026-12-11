"""LOCK-10 prospective diagnostic shadow (lock10-shadow-v1; prereg_lock10_shadow_2026-12-10, owner decision D9-A).

    python scripts/lock10_shadow.py record     # nightly on the runner, after the forward record and its candles
    python scripts/lock10_shadow.py status     # counts only

``record`` scores the forward record's own events posted after the approval (2026-12-10 20:08:39 ET) with the
existing, unchanged exit code: the 60-minute baseline and LOCK-10, on the consolidated candles (research view) and on
the free feed's candles (what the live data could have shown). One line per event in
``reports/lock10_shadow/events.jsonl``, written once and never rewritten. Before the forward record reaches 300
trades the job prints counts only; on the first night at or past 300 it writes ``evaluation.json`` once and stops
recording. It reads the forward record's files and the candle store, writes only its own folder, and no book, order,
limit, size, cohort or sealed study reads or is read by it.
"""
from __future__ import annotations

import argparse
import json
import os
from datetime import date, datetime, time as dtime, timezone
from pathlib import Path

import pandas as pd

from alert_fade_forward import CHANNEL, DB, ET, forward_events
from megacap_forward import last_complete_session
from sgt.fast import lock_shadow as ls
from sgt.intraday.sources import AlpacaHistoricalBars, DataSourceError
from sgt.intraday.store import ParquetBarStore
from telegram_alert_test import load_alerts

OUT = Path("reports/lock10_shadow")
FORWARD = Path("reports/alert_fade/forward.csv")
GIVE_UP_DAYS = 3                                   # a free-feed read that keeps failing is recorded as unknown after this


def _rows(out: Path) -> list[dict]:
    p = out / "events.jsonl"
    return [json.loads(ln) for ln in p.read_text().splitlines() if ln.strip()] if p.exists() else []


def _append(out: Path, row: dict) -> None:
    out.mkdir(parents=True, exist_ok=True)
    with open(out / "events.jsonl", "a", encoding="utf-8") as f:
        f.write(json.dumps(row, sort_keys=True) + "\n")
        f.flush()
        os.fsync(f.fileno())


def _official(store: ParquetBarStore, symbol: str, session: str) -> pd.DataFrame:
    return ls.frame(store.read(symbol, date.fromisoformat(session), date.fromisoformat(session)))


def free_candles(fetch, symbol: str, session: str) -> tuple[pd.DataFrame | None, str]:
    """The free feed's candles of one session: (frame, "ok") or (None, why). A failed read is never an empty tape."""
    d = date.fromisoformat(session)
    try:
        bars = fetch(symbol, datetime.combine(d, dtime(8, 0), tzinfo=timezone.utc),
                     datetime.combine(d, dtime(23, 59), tzinfo=timezone.utc))
    except DataSourceError as exc:
        return None, f"read failed ({type(exc).__name__})"
    return ls.frame(bars), "ok"


def forward_record(path: Path = FORWARD) -> pd.DataFrame:
    """The forward record as its own job wrote it (symbol, session, net). Missing file: fail closed."""
    t = pd.read_csv(path, dtype={"session": str})
    return t.dropna(subset=["gross"])


def record(ev: pd.DataFrame, fwd: pd.DataFrame, store: ParquetBarStore, fetch, out: Path, now: datetime) -> dict:
    """Append the events not yet recorded; returns the night's counts. No outcome is printed here."""
    ls.check_frozen()
    have = {(r["symbol"], r["session"]) for r in _rows(out)}
    nets = {(r.symbol, str(r.session)): float(r.net) for r in fwd.itertuples(index=False)}
    added = waiting = 0
    for r in ls.eligible(ev).itertuples(index=False):
        key = (r.symbol, str(r.session))
        if key in have:
            continue
        fresh = (now.date() - date.fromisoformat(key[1])).days < GIVE_UP_DAYS
        if key not in nets:                          # not a forward-record trade (yet): identical opportunities only
            waiting += fresh
            continue
        official = _official(store, *key)
        free, status = free_candles(fetch, *key)
        if status != "ok" and fresh:
            waiting += 1                             # tried again on the next night
            continue
        row = ls.row(r, official, free, status, pd.Timestamp(now), nets[key])
        if row is None:
            waiting += fresh
            continue
        _append(out, row)
        have.add(key)
        added += 1
    return {"added": added, "waiting": waiting, "n": len(have), "forward_n": len(fwd)}


def close_out(out: Path, forward_n: int, now: datetime) -> dict | None:
    """At the 300-alert point, once: the evaluation of the recorded events. Returns it when it exists."""
    p = out / "evaluation.json"
    if p.exists():
        return json.loads(p.read_text())
    if forward_n < ls.REVIEW_N:
        return None
    e = {**ls.evaluate(_rows(out)), "written_at": pd.Timestamp(now).isoformat(), "forward_n": forward_n}
    out.mkdir(parents=True, exist_ok=True)
    tmp = out / "evaluation.json.tmp"
    tmp.write_text(json.dumps(e, indent=2, sort_keys=True))
    os.replace(tmp, p)
    return e


def cmd_record() -> int:
    now = datetime.now(ET)
    ls.check_frozen()
    if (OUT / "evaluation.json").exists():           # read once: the record is closed
        done = json.loads((OUT / "evaluation.json").read_text())
        line, n = ls.verdict_line(done), int(done.get("n") or 0)
    else:
        fwd = forward_record()
        store = ParquetBarStore("data/alpaca")
        end = last_complete_session(now)
        ev = forward_events(load_alerts(DB, CHANNEL), store, end, fill_bars=False).reset_index(drop=True)
        src = AlpacaHistoricalBars(feed="iex")
        try:
            c = record(ev, fwd, store, src.fetch, OUT, now)
        finally:
            src.close()
        done = close_out(OUT, c["forward_n"], now)
        line = ls.verdict_line(done) if done else ls.count_line(c["n"], c["waiting"], c["forward_n"])
        n = c["n"]
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "shadow_summary.json").write_text(json.dumps(
        {"asof": f"{now:%Y-%m-%d %H:%M} ET", "n": n, "line": line, "rule": ls.RULE}, indent=2))
    print(line)
    return 0


def cmd_status() -> int:
    rows = _rows(OUT)
    closed = (OUT / "evaluation.json").exists()
    print(f"{ls.RULE}: {len(rows)} events recorded since the approval ({ls.START.tz_convert(ET):%Y-%m-%d %H:%M:%S} ET); "
          f"{'evaluation written, recording closed' if closed else 'recording; outcomes are read once at the 300-alert point'}")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("cmd", choices=["record", "status"])
    a = ap.parse_args()
    return {"record": cmd_record, "status": cmd_status}[a.cmd]()


if __name__ == "__main__":
    raise SystemExit(main())
