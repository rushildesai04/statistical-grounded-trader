"""Point-in-time companion to the registered high-fee read (2026-12-25, owner's review of that day).

NOT the registered evaluation and never a substitute for it: ``sgt.fast.high_fee_read`` stays exactly as registered
(`docs/findings/prereg_fade_high_fee_2026-12-23.md`). The registered cohort is a symbol-session's first RECORDED
borrow fact; on the discovery sample 3 of 54 such facts sat on a later alert, and 13 high-fee events had no recorded
fact at all. A selection can only use what was in hand at the event, so this module rebuilds the cohort from the
stored stock-loan lists themselves:

- event moment T = the REGISTERED event's decision time (corrected 2026-12-25, owner's second review): the forward
  record's own event (its post time), our stored receipt of exactly that alert (the row with the same symbol and post
  time), and the later of that receipt and the start of the tested minute (``fade.entry_start``), as the registered
  rule decides. No stored receipt for that alert, or a receipt more than five minutes after the post: unknown. The
  first version took the earliest regular-session row of the symbol-session instead; on the discovery sample that was
  an earlier alert of another kind for 17 events, and for 8 high-fee events a row that was not the registered event
  at all (`high_fee_point_in_time_2026-12-25.md`, correction);
- the list in hand at T = the latest list whose receipt time is at or before T. Lists stored before receipt times
  existed (before 2026-11-27) count as in hand only when their stamp is at least 15 minutes before T (a list is
  stamped before it is fetched, and lists are fetched every 15 minutes);
- a list older than the live rule's limit (``borrow.STALE``) is not used; a symbol absent from a usable list has no
  shares; no usable list or no regular-session row = unknown.

Specified before any forward alert existed (the channel is on a break until 2027-01-04). The companion is computed
only at a registered read point, on the registered read's own sample cut, and stored in its own file.
"""
from __future__ import annotations

import bisect
import json
import sqlite3
from collections.abc import Callable
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pandas as pd

from sgt.fast import fade
from sgt.fast import high_fee_read as hf
from sgt.fast.borrow import STALE

LEGACY_LAG = timedelta(minutes=15)       # a list without a receipt time: in hand this long after its stamp
LOOK_BACK = 8                            # lists examined before T (two hours of 15-minute lists)
NAME = "high_fee_read_{point}_point_in_time.json"


NO_RECEIPT, LATE = "no stored receipt for the registered event", "received more than five minutes after the post"


def _moments(ops_db: Path, posted: pd.DataFrame) -> pd.DataFrame:
    """Per registered event (``posted``: symbol, session, posted_at of the forward record's own events): the decision
    time T, or no T with the reason. The receipt is the row of exactly that alert, never another alert of the day."""
    con = sqlite3.connect(f"file:{ops_db}?mode=ro", uri=True, timeout=30)
    try:
        rows = pd.read_sql_query("SELECT symbol, posted_at, created_at FROM fade_trades ORDER BY created_at, id", con)
    finally:
        con.close()
    rows["posted_at"] = pd.to_datetime(rows.posted_at, utc=True, errors="coerce")
    rows["received"] = pd.to_datetime(rows.created_at, utc=True, errors="coerce")
    rows = rows.dropna(subset=["posted_at", "received"]).drop_duplicates(["symbol", "posted_at"])
    ev = posted[[*hf.KEYS, "posted_at"]].assign(posted_at=pd.to_datetime(posted.posted_at, utc=True, errors="coerce"))
    ev = ev.merge(rows[["symbol", "posted_at", "received"]], on=["symbol", "posted_at"], how="left", validate="many_to_one")
    start = pd.Series([pd.Timestamp(fade.entry_start(p.to_pydatetime())) if pd.notna(p) else pd.NaT for p in ev.posted_at],
                      index=ev.index, dtype="datetime64[ns, UTC]")
    ev["T"] = pd.concat([ev.received, start], axis=1).max(axis=1).where(ev.received.notna())
    late = ev["T"].notna() & (ev["T"] - ev.posted_at > pd.Timedelta(fade.MAX_ENTRY_DELAY))
    ev["no_moment"] = pd.Series(NO_RECEIPT, index=ev.index).where(ev["T"].isna()).mask(late, LATE)
    ev.loc[late, "T"] = pd.NaT
    return ev[[*hf.KEYS, "T", "no_moment"]]


# Superseded 2026-12-25 (owner's second review: the moment must be the registered event's decision time):
# def _moments(ops_db):  # earliest ``created_at`` (else ``posted_at``) among the symbol-session's regular-session rows
#     rows = SELECT symbol, session, posted_at, created_at FROM fade_trades ORDER BY posted_at, id
#     rows["T"] = created_at, filled with posted_at; regular = rows posted 09:30-16:00 ET
#     return regular.groupby(KEYS)["T"].min()


class Lists:
    """The stored lists by their stamp (folder YYYYMMDD, file HHMM, UTC). Hostile files: a list that cannot be read
    is skipped, never guessed."""

    def __init__(self, root: Path) -> None:
        self.files: dict[datetime, Path] = {}
        for p in Path(root).glob("20*/*.parquet"):
            try:
                self.files[datetime.strptime(p.parent.name + p.stem, "%Y%m%d%H%M").replace(tzinfo=timezone.utc)] = p
            except ValueError:
                continue
        self.stamps = sorted(self.files)
        self._cache: dict[datetime, tuple[pd.DataFrame, datetime | None] | None] = {}

    def _load(self, stamp: datetime) -> tuple[pd.DataFrame, datetime | None] | None:
        if stamp not in self._cache:
            if len(self._cache) > 6:
                self._cache.clear()
            try:
                df = pd.read_parquet(self.files[stamp])
                got = df.received.iloc[0] if "received" in df.columns and len(df) else None
                received = pd.Timestamp(got).to_pydatetime() if isinstance(got, str) and got else None
                if received is not None and received.tzinfo is None:
                    received = None
                self._cache[stamp] = (df.drop_duplicates("symbol").set_index("symbol")[["avail", "fee"]], received)
            except Exception:  # noqa: BLE001 - an unreadable list is not knowledge
                self._cache[stamp] = None
        return self._cache[stamp]

    def in_hand(self, t: datetime, symbol: str) -> dict:
        i = bisect.bisect_right(self.stamps, t) - 1
        for j in range(i, max(i - LOOK_BACK, -1), -1):
            stamp, got = self.stamps[j], self._load(self.stamps[j])
            if got is None:
                continue
            df, received = got
            if (received <= t) if received is not None else (stamp <= t - LEGACY_LAG):
                if t - stamp > STALE:
                    break
                avail, fee = (int(df.avail[symbol]), df.fee[symbol]) if symbol in df.index else (0, None)
                return {"pit": hf.cohort(avail, fee), "pit_basis": "receipt time" if received is not None
                        else "stamp + 15 minutes", "pit_stamp": stamp.isoformat()}
        return {"pit": "unknown", "pit_basis": "no usable list in hand", "pit_stamp": None}


def cohorts(events: pd.DataFrame, ops_db: Path, borrow_root: Path, posted: pd.DataFrame) -> pd.DataFrame:
    """``events`` (symbol, session, ...) with the point-in-time cohort added. ``posted``: the forward record's own
    events with their post times (symbol, session, posted_at). Reads no outcome."""
    lists = Lists(borrow_root)
    ev = events.merge(_moments(ops_db, posted), on=hf.KEYS, how="left", validate="one_to_one")
    facts = [lists.in_hand(t.to_pydatetime(), s) if pd.notna(t) else
             {"pit": "unknown", "pit_basis": why if isinstance(why, str) else "not an event of the forward record",
              "pit_stamp": None}
             for s, t, why in zip(ev.symbol, ev["T"], ev.no_moment)]
    return pd.concat([ev.drop(columns=["no_moment"]).reset_index(drop=True), pd.DataFrame(facts)], axis=1)


def summary(forward_csv: Path, ops_db: Path, borrow_root: Path, events: pd.DataFrame, posted: pd.DataFrame) -> dict:
    """The registered arithmetic (``hf.evaluate``, no verdict) on the point-in-time cohorts of a fixed sample."""
    ev = cohorts(events, ops_db, borrow_root, posted)
    cross = pd.crosstab(ev.cohort, ev.pit)
    out = {"note": "point-in-time companion; NOT the registered evaluation", "prereg": hf.PREREG,
           "events": int(len(ev)), "basis": {str(k): int(v) for k, v in ev.pit_basis.value_counts().items()},
           "registered_by_point_in_time": {str(r): {str(c): int(cross.loc[r, c]) for c in cross.columns}
                                           for r in cross.index},
           "counts": {c: int((ev.pit == c).sum()) for c in hf.COHORTS}}
    sample = ev.drop(columns=["cohort"]).rename(columns={"pit": "cohort"}).assign(fact_late=False)
    try:
        res = hf.evaluate(hf.with_results(forward_csv, sample), None)
        res.pop("hf_alerts_fact_at_event", None)
        res.pop("hf_mean_net_fact_at_event", None)
        out["result"] = res
    except hf.NotReadable as exc:
        out["result"] = None
        out["not_readable"] = str(exc)
    return out


def write_companion(forward_csv: Path, ops_db: Path, borrow_root: Path, out_dir: Path, stored: dict,
                    posted: Callable[[], pd.DataFrame]) -> Path | None:
    """For each registered read on file, write its companion once (exclusive create), on the read's own sample cut.
    Returns the path written, or None. Never touches the registered files."""
    for point, read in sorted(stored.items(), key=lambda kv: int(kv[0])):
        path = out_dir / NAME.format(point=point)
        if path.exists():
            continue
        ev = hf.events(forward_csv, ops_db)
        doc = {"read_point": int(point), "cut_session": read["cut_session"],
               **summary(forward_csv, ops_db, borrow_root, ev[ev.session <= read["cut_session"]], posted())}
        with open(path, "x", encoding="utf-8") as f:
            json.dump(doc, f, indent=2)
        return path
    return None
