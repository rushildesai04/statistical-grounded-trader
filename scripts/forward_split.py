"""The forward record by exclusion flag, read ONCE at amendment F1's decision.

    python scripts/forward_split.py            # nightly on the runner: one line until the read is due; then once
    python scripts/forward_split.py --check    # is F1's 300 point reached? Reads the record's published month counts only

Definition: docs/findings/clarification_forward_borrow_split_2026-11-25.md (accepted by the owner 2026-12-16, with
extension E1 and amendment A1). Logic: ``sgt.fast.forward_split``.

WHEN. Until the forward record's first finished month with 300 trades NOTHING is computed. From then on this script
computes F1's OWN status on F1's own record (the same figure F1's nightly job prints; nothing by flag). The split is
read at F1's decision and only there: KEEP or DROP. If F1 reads "continue to 600", nothing is labelled, counted or
averaged by flag until the first finished month with 600 trades.

HOW, once due. Every check that can postpone the read looks at the alerts' keys and at file state only, never at a
result:
  - the volatility shadow must have finished its own run and cover the decision month; an alert it does not hold is
    kept (UNKNOWN volatility group, named in the report); more than a small share of such alerts postpones the read
    with their names on file, for the cause to be found;
  - the price-test state at the cutoff (the alert's posting time) with the ledger's own reader and rule; more than a
    small share of failed requests postpones the read;
  - the stock-loan label from the list this system held at the cutoff (stored receipt time).
A postponed night is logged; a read still pending on the third night is said to the owner, then weekly. The result
file is written last; once it exists this script does nothing more. Read-only on the ops database. External bytes
(bars): parsed strictly by the ledger's reader, throttled, in the diagnostic request class.
"""
from __future__ import annotations

import argparse
import contextlib
import json
import os
import sqlite3
import sys
from datetime import date, datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent) if "__file__" in globals() else "/app/scripts")

from sgt.fast import borrow  # noqa: E402
from sgt.fast import exec_model as em  # noqa: E402
from sgt.fast import fade  # noqa: E402
from sgt.fast import forward_split as fs  # noqa: E402

ET = ZoneInfo("America/New_York")
OUT = Path("reports/forward_split")
SUMMARY = Path("reports/alert_fade/forward_summary.json")
SHADOW_UP, SHADOW_CALM = Path("reports/fade_volup/shadow.csv"), Path("reports/fade_calmskip/shadow.csv")
OPS_DB = "reports/ops/ops.db"
QUIET_NIGHTS, REMIND_EVERY = 2, 7      # a postponed read: logged for two nights, said on the third, then weekly
NO_SHADOW_LINE = "alerts with no line in the volatility shadow (kept; UNKNOWN volatility group)"
NOT_DUE = "forward split: not due (read once, at amendment F1's decision; its 300-trade month is not finished)"


def price_tests(api, ev: pd.DataFrame) -> tuple[list[bool | None], list[bool | None], int]:
    """The price-test state of every alert with the ledger's reader and rule (regular-hours bars; minutes completed
    before the moment asked): at the CUTOFF (the alert's posting time: this is the label) and at the forward
    record's own entry time (kept beside it, to identify a test that began after the cutoff; never the label).
    -> (at the cutoff, at the entry, requests that failed). A failed request is None and is counted: it is never
    read as "not under the price test"."""
    cut, entry, failed = [], [], 0
    for r in ev.itertuples(index=False):
        try:
            day, (pc, pl, ppc) = api.day(r.symbol, str(r.session)), api.prior(r.symbol, str(r.session))
        except em.NoData:
            failed += 1
            cut.append(None)
            entry.append(None)
            continue
        rth = day[day.rth]
        cut.append(em.ssr(rth, pd.Timestamp(r.posted_at), pc, pl, ppc))
        entry.append(em.ssr(rth, pd.Timestamp(r.entry_ts), pc, pl, ppc))
    return cut, entry, failed


def stamps(db: str | None = None) -> pd.DataFrame:
    """The bot's own row for an alert: its stock-loan stamp and, where it took the trade, the recorded size."""
    from exec_ledger import BOOK

    c = sqlite3.connect(f"file:{db or OPS_DB}?mode=ro", uri=True)
    try:
        got = pd.read_sql("SELECT symbol, posted_at, created_at, ib_avail, weight, est_entry FROM fade_trades", c)
    finally:
        c.close()
    got["posted_at"] = pd.to_datetime(got.posted_at, utc=True, format="ISO8601")
    got = got.sort_values("created_at").drop_duplicates(["symbol", "posted_at"])
    entry = pd.to_numeric(got.est_entry, errors="coerce")
    weight = pd.to_numeric(got.weight, errors="coerce").fillna(fade.WEIGHT)
    taken = entry.notna() & (entry > 0)
    return pd.DataFrame({"symbol": got.symbol, "posted_at": got.posted_at,
                         "stamp": pd.to_numeric(got.ib_avail, errors="coerce"), "taken": taken,
                         "size": (weight.where(weight > 0, fade.WEIGHT) * BOOK / entry).where(taken)})


def labelled(ev: pd.DataFrame, flags: list[bool | None], at_entry: list[bool | None] | None = None,
             root: Path | None = None) -> pd.DataFrame:
    """One stock-loan label and one price-test state for each alert, both as of the cutoff (its posting time). What
    arrived after the cutoff is kept in its own columns. No result is involved."""
    root = root or borrow.ROOT          # read when called, never when the module loads
    cache: dict = {}
    lab = [fs.listing(root, r.symbol, pd.Timestamp(r.posted_at).to_pydatetime(), cache) for r in ev.itertuples(index=False)]
    at_entry = at_entry if at_entry is not None else flags
    return ev.assign(pt=[fs.price_test(f) for f in flags], pt_at_entry=[fs.price_test(f) for f in at_entry],
                     pt_after=[f is False and e is True for f, e in zip(flags, at_entry, strict=True)],
                     label=[x["label"] for x in lab], why=[x.get("why") for x in lab],
                     list_read=[x.get("list") for x in lab], list_stamp=[x.get("snap") for x in lab],
                     list_received=[x.get("received") for x in lab],
                     newer_after_cutoff=[bool(x.get("newer_after_cutoff")) for x in lab],
                     stamp_list=[x.get("stamp_list") for x in lab], stamp_label=[x.get("stamp_label") for x in lab],
                     avail=[x.get("avail", np.nan) for x in lab],
                     fee=[x.get("fee") if x.get("fee") is not None else np.nan for x in lab])


def shadow_pending(through: str) -> str | None:
    """Is the volatility shadow ready to be read for a decision month ending ``through``? None = yes; otherwise the
    reason, in words. Looks at file state only: both shadows' files exist, each summary was written after its table
    (the shadow writes the table first, the summary last: a summary older than its table is a run still writing, or
    one that stopped), and each summary's date is at or after the month's last session."""
    for csv in (SHADOW_UP, SHADOW_CALM):
        summ = csv.parent / "shadow_summary.json"
        try:
            if summ.stat().st_mtime < csv.stat().st_mtime:
                return f"the volatility shadow is being written or did not finish ({csv.parent.name})"
            asof = json.loads(summ.read_text())["asof"]
            if not isinstance(asof, str):
                raise ValueError("asof")
            if date.fromisoformat(asof) < date.fromisoformat(through):
                return f"the volatility shadow does not cover the decision month yet ({csv.parent.name}: {asof})"
        except (OSError, ValueError, KeyError, TypeError) as exc:
            return f"the volatility shadow could not be read ({csv.parent.name}: {type(exc).__name__})"
    return None


def with_volatility(ev: pd.DataFrame, up: pd.DataFrame, calm: pd.DataFrame) -> tuple[pd.DataFrame, dict, list[dict]]:
    """E1: the sigma and the two weights the volatility shadow itself stored for the alert. A stored line with no
    sigma, and an alert with no line at all, are both the UNKNOWN group at the live rule's weight (1.0), as E1 and
    the shadow's registration say; the two causes are kept apart (``vol_why``). An alert with no line is never
    dropped: it is named, with whether the shadow holds any other line for its session.
    -> (events, notes for the report, the alerts with no line)."""
    key = ["symbol", "session"]
    up = up.assign(session=up.session.astype(str)).drop_duplicates(key).rename(columns={"w": "w_up", "net": "shadow_net"})
    calm = calm.assign(session=calm.session.astype(str)).drop_duplicates(key).rename(columns={"w": "w_calm"})
    ev = ev.merge(up[[*key, "sigma", "w_up", "shadow_net"]], on=key, how="left").merge(calm[[*key, "w_calm"]], on=key, how="left")
    no_line = ev.w_up.isna()
    sigma = pd.to_numeric(ev.sigma, errors="coerce")
    differs = int((ev.shadow_net.notna() & ((ev.shadow_net - ev.net).abs() > 1e-9)).sum())
    sessions = set(up.session)
    gone = [{"symbol": r.symbol, "session": r.session, "session_in_shadow": r.session in sessions}
            for r in ev[no_line].itertuples(index=False)]
    ev = ev.assign(w_up=ev.w_up.fillna(1.0), w_calm=ev.w_calm.fillna(1.0), sigma=sigma,
                   vol_why=np.where(no_line, fs.V_NO_LINE, np.where(~(sigma > 0), fs.V_NO_SIGMA, None)))
    return ev, {NO_SHADOW_LINE: int(no_line.sum()), "alerts whose net differs from the shadow's stored net": differs}, gone


def build(ev: pd.DataFrame, month: str, through: str, f1_status: str, beside: dict, calm: float, m: float) -> dict:
    d, dev = ev[ev.session >= fs.START], ev[ev.session < fs.START]
    doc = {"rule": fs.RULE, "month": month, "through": through, "f1_status": f1_status,
           "generated_at": datetime.now(timezone.utc).isoformat(), "constants": {"CALM": calm, "M": m},
           "d": fs.table(d, calm, m), "development": fs.table(dev, calm, m), "beside": beside}
    doc["informs"] = fs.informs(f1_status, doc["d"])
    return doc


def write(doc: dict, ev: pd.DataFrame, out: Path | None = None) -> None:
    """The report, the per-alert lines and the nightly line; the result file last and whole (its existence is what
    makes the read final)."""
    out = out or OUT
    out.mkdir(parents=True, exist_ok=True)
    (out / "report.md").write_text(fs.render(doc))
    keep = ["symbol", "session", "posted_at", "entry_ts", "alert_type", "pt", "pt_at_entry", "pt_after", "label", "why",
            "list_read", "list_stamp", "list_received", "newer_after_cutoff", "stamp_list", "stamp_label", "avail", "fee",
            "stamp", "taken", "size", "sigma", "vol_why", "w_up", "w_calm", "net"]
    ev[[c for c in keep if c in ev]].to_csv(out / "alerts.csv", index=False)
    (out / "shadow_summary.json").write_text(json.dumps(
        {"asof": doc["through"], "read_on": today().isoformat(), "n": doc["d"]["alerts"],
         "line": fs.summary_line(doc)}, indent=2))
    tmp = out / "result.json.tmp"
    tmp.write_text(json.dumps(doc, indent=2))
    os.replace(tmp, out / "result.json")


def today() -> date:
    return datetime.now(ET).date()


def postponed(reason: str, out: Path | None = None, missing: list[dict] | None = None) -> int:
    """The read is due and could not be completed tonight; the next night tries again. One night's delay is not a
    failure (a busy vendor, a shadow still being written), so it is logged and the job ends normally. A read still
    not done on the third night is said to the owner once, then once a week while it lasts (review, 2026-12-16: an
    exit code that texts every night would repeat an unchanged line). The count is kept beside the report with the
    reason and, where records are missing, their names (for the cause to be found); it holds no result and no label."""
    out = out or OUT
    out.mkdir(parents=True, exist_ok=True)
    f, day = out / "postponed.json", today().isoformat()
    try:
        was = json.loads(f.read_text())
        nights, last = was["nights"], was["last"]
        if isinstance(nights, bool) or not isinstance(nights, int) or nights < 0 or not isinstance(last, str):
            raise ValueError("postponed.json")
    except (OSError, ValueError, KeyError, TypeError):
        nights, last = 0, None
    if last != day:                                     # a second run on the same day is the same night
        nights += 1
    tmp = out / "postponed.json.tmp"
    tmp.write_text(json.dumps({"nights": nights, "last": day, "reason": reason, "missing": (missing or [])[:200]}, indent=2))
    os.replace(tmp, f)
    print(f"forward split: PENDING, not read tonight ({reason}); tried again tomorrow (night {nights} without the read)")
    said = nights > QUIET_NIGHTS and (nights - QUIET_NIGHTS - 1) % REMIND_EVERY == 0 and last != day
    return 3 if said else 0


def f1_record(through: str) -> tuple[pd.DataFrame, str]:
    """Amendment F1's own record through a month-end and its own status there: its events, its registered scorer,
    its decision rule and seed, all unchanged. Nothing here is by flag. -> (events with ``net``, status)."""
    from alert_fade_forward import CHANNEL, DB, SEED, decision, forward_events
    from alert_fade_test import score
    from sgt.intraday.store import ParquetBarStore
    from telegram_alert_test import load_alerts

    store = ParquetBarStore("data/alpaca")
    with contextlib.redirect_stdout(sys.stderr):                    # the research loaders print their own counts
        ev = forward_events(load_alerts(DB, CHANNEL), store, date.fromisoformat(through), fill_bars=False)
    ev = ev[ev.status == "ok"].reset_index(drop=True)                # F1's own event filter already keeps only these
    if ev.empty:
        return ev.assign(net=pd.Series(dtype=float)), "no event"
    sc = score(ev, store)
    ev = ev.assign(net=sc.net.to_numpy(), gross=sc.gross.to_numpy(), session=ev.session.astype(str))
    # F1 decides on the rows that have a gross result (`alert_fade_forward.main`: dropna(subset=["gross"])): the same
    # rows here, so this status is F1's own and cannot differ from it by a row filter (review, 2026-12-16).
    return ev, decision(ev[ev.gross.notna()], np.random.default_rng(SEED))


def read(month: str, through: str, ev: pd.DataFrame, f1_status: str) -> int:
    """The one read. ``ev``: F1's record through its decision month, with its own net. Every check that can postpone
    the read uses keys and file state only."""
    from exec_ledger import BASE, TIMEOUT, Api
    from fade_volsize_study import CALM, M
    from sgt.core.secrets import get_secret
    from sgt.ops import vendor_budget

    if ev.empty:
        return postponed("the forward record returned no event")
    unscored = int(ev.net.isna().sum())                 # F1 itself drops these (no bar after the entry): beside D
    ev = ev[ev.net.notna()].reset_index(drop=True)
    why = shadow_pending(through)
    if why:
        return postponed(why)
    try:
        up = pd.read_csv(SHADOW_UP, usecols=["symbol", "session", "sigma", "w", "net"])
        calm = pd.read_csv(SHADOW_CALM, usecols=["symbol", "session", "w"])
    except (OSError, ValueError) as exc:
        return postponed(f"the volatility shadow could not be read: {type(exc).__name__}")
    ev, vol_notes, gone = with_volatility(ev, up, calm)
    if len(gone) > fs.MAX_RETRY_SHARE * len(ev):        # too many to read past: named on file, for the cause to be found
        return postponed(f"{len(gone)} of {len(ev)} alerts have no line in the volatility shadow; cause not established",
                         missing=gone)
    h = {"APCA-API-KEY-ID": get_secret("alpaca_key_id"), "APCA-API-SECRET-KEY": get_secret("alpaca_secret_key")}
    with vendor_budget.client(vendor_budget.DIAGNOSTIC, base_url=BASE, headers=h, timeout=TIMEOUT) as client:
        flags, at_entry, failed = price_tests(Api(client), ev)
    if failed > fs.MAX_RETRY_SHARE * len(ev):
        return postponed(f"{failed} of {len(ev)} price-test requests failed")
    ev = labelled(ev, flags, at_entry)
    ev = ev.merge(stamps(), on=["symbol", "posted_at"], how="left")
    ev = ev.assign(taken=ev.taken.fillna(False).astype(bool))
    try:
        counted = json.loads(SUMMARY.read_text())["months"][month]["n"]
    except (OSError, ValueError, KeyError, TypeError):
        counted = None
    beside = {"events of the record with no result (no bar after the entry), in no row": unscored,
              "price-test requests that failed (their alerts are in the unknown row)": failed,
              "the record's own count at that month-end": counted, "alerts scored for this report": int(len(ev)),
              **vol_notes}
    doc = build(ev, month, through, f1_status, beside, CALM, M)
    doc["no_volatility_line"] = gone
    write(doc, ev)
    print(fs.render(doc))
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--check", action="store_true", help="say whether F1's 300 point is reached; never read")
    args = ap.parse_args()
    if (OUT / "result.json").exists():
        print("forward split: already read (reports/forward_split/report.md); nothing is computed again")
        return 0
    try:
        summary = json.loads(SUMMARY.read_text())
    except (OSError, ValueError):
        summary = None
    when = fs.due(summary)
    if when is None:
        print(NOT_DUE)
        return 0
    if args.check:
        print(f"forward split: F1's 300 point is reached (month {when[0]}, sessions to {when[1]}); whether F1 decided "
              "there is computed by the nightly run, not by --check; nothing read")
        return 0
    ev, status = f1_record(when[1])
    if not fs.decided(status) and not status.startswith("continue"):
        # the published month count says 300 and the record, recomputed, does not: never read on a mismatch
        return postponed(f"F1's published count reaches 300 at month {when[0]} but its own rule reads \"{status}\"")
    if not fs.decided(status):                           # "continue to 600": F1 has not decided
        later = fs.due(summary, fs.EXTEND_N)
        if later is None:
            print(f"forward split: not due (at month {when[0]} amendment F1 reads \"{status}\": no decision yet; the "
                  "split is read once, at F1's decision, and nothing is labelled or counted by flag before it)")
            return 0
        when = later
        ev, status = f1_record(when[1])
        if not fs.decided(status):
            return postponed(f"F1's published count reaches 600 at month {when[0]} but its own rule reads \"{status}\"")
    return read(when[0], when[1], ev, status)


if __name__ == "__main__":
    raise SystemExit(main())
