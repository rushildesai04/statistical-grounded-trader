"""The registered read of the high-borrow-fee alert short (docs/findings/prereg_fade_high_fee_2026-12-23.md).

What this module guarantees (owner brief of 2026-12-25):
- SEALED until a read point. Membership and cohorts are decided from the event list (symbol, session) and the borrow
  fact alone. The outcome columns of the forward file are not even loaded before the count of high-fee alerts
  reaches a read point (60, then 120), so nothing about the result can be seen early, by this code or its logs.
- ONCE per read point. A read is written to its own file with exclusive creation; a later run prints the stored
  read and never computes it again.
- The frozen rule, not a new one: events are the rows of the forward file for sessions after 2026-12-18; a cohort is
  the book's FIRST recorded borrow fact for that symbol-session; net = gross - cost_rt (no locate fee), with the
  0.5% locate shown as a sensitivity only; threshold 100; 10,000 session resamples, seed 20261223.

Readings of the registration made here (it does not spell them out; each is the plainer reading, stated so it can be
objected to, and none moves a threshold):
1. "At 60 HF alerts": the sample is every event of the sessions up to and including the session in which the 60th
   high-fee alert fell. Whole sessions, because the bootstrap resamples sessions.
2. The bootstrap resamples the sessions that hold at least one high-fee alert; its statistic is the mean net of the
   high-fee alerts drawn; the one-sided 95% lower bound is the 5th percentile.
3. "The 5 best trades under 50% of the total": the sum of the five largest nets over the sum of all high-fee nets.
   A total that is not positive fails this check.
4. At 120 the same four checks decide: all four = PASS, otherwise FAIL.

``reproduce`` runs the same calculation on the sample the idea was FOUND in (sessions to 2026-12-18). That sample is
not sealed (its figures are in the registration); the run exists to prove the join and the arithmetic against them.
"""
from __future__ import annotations

import json
import sqlite3
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd

PREREG = "docs/findings/prereg_fade_high_fee_2026-12-23.md"
AFTER = "2026-12-18"            # the registered test counts sessions after this one
FEE = 100.0                     # % a year; fixed by the registration
READS = (60, 120)
SEED, RESAMPLES = 20261223, 10_000
LOCATE = 0.005                  # the base test's locate assumption: sensitivity only
KEYS = ["symbol", "session"]
COHORTS = ("hf", "lf", "none", "unknown")


class NotReadable(Exception):
    """The inputs cannot support a read; the message says why. Nothing was computed."""


def cohort(avail, fee) -> str:
    if avail is None or pd.isna(avail):
        return "unknown"
    if avail <= 0:
        return "none"
    return "hf" if fee is not None and not pd.isna(fee) and fee >= FEE else "lf"


def first_facts(ops_db: Path) -> pd.DataFrame:
    """The book's first recorded borrow fact per symbol-session: the earliest alert row of that symbol-session on
    which a fact was recorded (``ib_avail`` not null). Named columns only.

    ``fact_late`` is a diagnostic, never a membership rule: the fact sits on an alert posted more than 10 minutes
    after the symbol-session's first alert of the regular session, so the cohort was not known at the event."""
    con = sqlite3.connect(f"file:{ops_db}?mode=ro", uri=True, timeout=30)
    try:
        rows = pd.read_sql_query("SELECT id, symbol, session, posted_at, ib_avail, ib_fee FROM fade_trades "
                                 "ORDER BY posted_at, id", con)
    finally:
        con.close()
    rows["at"] = pd.to_datetime(rows.posted_at, utc=True, errors="coerce")
    et = rows["at"].dt.tz_convert("America/New_York")
    regular = rows[(et.dt.hour * 60 + et.dt.minute >= 9 * 60 + 30) & (et.dt.hour < 16)]
    opened = regular.groupby(KEYS)["at"].min().rename("first_regular")
    first = rows[rows.ib_avail.notna()].drop_duplicates(KEYS, keep="first").join(opened, on=KEYS)
    first["cohort"] = [cohort(a, f) for a, f in zip(first.ib_avail, first.ib_fee)]
    first["fact_late"] = (first["at"] - first.first_regular) > pd.Timedelta(minutes=10)
    return first[KEYS + ["cohort", "fact_late"]]


def events(forward_csv: Path, ops_db: Path, *, after: str | None = AFTER, until: str | None = None) -> pd.DataFrame:
    """The event list with cohorts. Reads ONLY symbol and session from the forward file."""
    ev = pd.read_csv(forward_csv, usecols=KEYS, dtype=str)
    if ev.duplicated(KEYS).any():
        raise NotReadable("the forward file holds a symbol-session twice")
    if after is not None:
        ev = ev[ev.session > after]
    if until is not None:
        ev = ev[ev.session <= until]
    ev = ev.merge(first_facts(ops_db), on=KEYS, how="left", validate="one_to_one")
    ev["cohort"] = ev.cohort.fillna("unknown")
    ev["fact_late"] = ev.fact_late.fillna(False).astype(bool)
    return ev.sort_values("session", kind="stable").reset_index(drop=True)


def counts(ev: pd.DataFrame) -> dict:
    by = ev.cohort.value_counts()
    return {"events": int(len(ev)), **{c: int(by.get(c, 0)) for c in COHORTS}, "sessions": int(ev.session.nunique()),
            "facts_read_late": int(ev.fact_late.sum()), "first_session": ev.session.min() if len(ev) else None,
            "last_session": ev.session.max() if len(ev) else None}


def cut_session(ev: pd.DataFrame, point: int) -> str | None:
    """The session in which the ``point``-th high-fee alert fell, or None when there are fewer."""
    hf = ev[ev.cohort == "hf"]
    return None if len(hf) < point else str(hf.session.iloc[point - 1])


@dataclass(frozen=True)
class Check:
    name: str
    ok: bool
    value: str


def evaluate(sample: pd.DataFrame, point: int | None) -> dict:
    """The registered statistics on a sample that carries ``net``. ``point`` None = a reproduction, no verdict."""
    hf, lf = sample[sample.cohort == "hf"], sample[sample.cohort == "lf"]
    if hf.empty or hf.net.isna().any() or lf.net.isna().any():
        raise NotReadable("a high-fee or low-fee event has no result")
    net = hf.net.to_numpy(float)
    total, mean = float(net.sum()), float(net.mean())
    by = hf.groupby("session").net.agg(["sum", "count"])
    draws = np.random.default_rng(SEED).integers(0, len(by), size=(RESAMPLES, len(by)))
    boot = by["sum"].to_numpy()[draws].sum(1) / by["count"].to_numpy()[draws].sum(1)
    lower, upper = float(np.quantile(boot, 0.05)), float(np.quantile(boot, 0.95))
    top5 = float(np.sort(net)[-5:].sum() / total) if total > 0 else None
    lf_mean = float(lf.net.mean()) if len(lf) else None
    checks = [Check("mean net above 0", mean > 0, f"{mean:+.4f}"),
              Check("session-bootstrap one-sided 95% lower bound above 0", lower > 0, f"{lower:+.4f}"),
              Check("the 5 best trades under 50% of the total", top5 is not None and top5 < 0.5,
                    "total not positive" if top5 is None else f"{top5:.3f}"),
              Check("high-fee mean above low-fee mean", lf_mean is not None and mean > lf_mean,
                    "no low-fee alert" if lf_mean is None else f"{mean:+.4f} vs {lf_mean:+.4f}")]
    out = {"hf_alerts": int(len(hf)), "lf_alerts": int(len(lf)), "sessions_with_hf": int(len(by)),
           "hf_win_rate": float((net > 0).mean()), "hf_mean_net": mean, "lf_mean_net": lf_mean,
           "hf_mean_net_with_locate": mean - LOCATE, "boot_lower_95_one_sided": lower, "boot_upper_95_one_sided": upper,
           "top5_share": top5, "checks": [c.__dict__ for c in checks]}
    # Not a criterion: the same mean on the alerts whose borrow fact was already recorded at the event itself (the
    # others took their cohort from a later alert of the session, which a live selection could not have used).
    known = hf[~hf.fact_late]
    out["hf_alerts_fact_at_event"] = int(len(known))
    out["hf_mean_net_fact_at_event"] = float(known.net.mean()) if len(known) else None
    if point is not None:
        every = all(c.ok for c in checks)
        out["verdict"] = "PASS" if every else "FAIL" if (mean <= 0 or point == READS[-1]) else "INCONCLUSIVE: continue to 120"
    return out


def with_results(forward_csv: Path, sample: pd.DataFrame) -> pd.DataFrame:
    """Attach the results to an already fixed sample. This is the only place the outcome columns are read."""
    res = pd.read_csv(forward_csv, usecols=KEYS + ["gross", "cost_rt"], dtype={"symbol": str, "session": str})
    out = sample.merge(res, on=KEYS, how="left", validate="one_to_one")
    out["net"] = out.gross - out.cost_rt                       # the registration: no locate fee
    return out


def read(forward_csv: Path, ops_db: Path, out_dir: Path) -> dict:
    """Counts always; a read only at a read point, once. Returns what happened."""
    ev = events(forward_csv, ops_db)
    state = {"prereg": PREREG, "counts": counts(ev), "read_points": list(READS), "stored": {}, "new": None}
    for point in READS:
        path = out_dir / f"high_fee_read_{point}.json"
        if path.exists():
            state["stored"][str(point)] = json.loads(path.read_text(encoding="utf-8"))
            continue
        cut = cut_session(ev, point)
        if cut is None:
            break                                              # sealed: this point has not been reached
        if point != READS[0] and str(READS[0]) not in state["stored"]:
            raise NotReadable("the read at 60 is not on file; the read at 120 does not replace it")
        if point != READS[0] and state["stored"][str(READS[0])]["result"]["verdict"] in ("PASS", "FAIL"):
            break                                              # decided at 60: there is no second read
        sample = ev[ev.session <= cut]
        result = {"prereg": PREREG, "read_point": point, "cut_session": cut, "counts": counts(sample),
                  "result": evaluate(with_results(forward_csv, sample), point)}
        out_dir.mkdir(parents=True, exist_ok=True)
        with open(path, "x", encoding="utf-8") as f:           # exclusive: a read is never overwritten
            json.dump(result, f, indent=2)
        state["stored"][str(point)], state["new"] = result, point
        break
    state["sealed"] = not state["stored"]
    return state


def reproduce(forward_csv: Path, ops_db: Path) -> dict:
    """The same calculation on the discovery sample (sessions to AFTER): a check of the join and the arithmetic."""
    ev = events(forward_csv, ops_db, after=None, until=AFTER)
    return {"sample": f"discovery sample, sessions to {AFTER} (not the registered test)", "counts": counts(ev),
            "result": evaluate(with_results(forward_csv, ev), None)}
