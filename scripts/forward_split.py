"""The forward record by exclusion flag, read ONCE at amendment F1's decision point.

    python scripts/forward_split.py            # nightly on the runner: one line until the read is due; then once
    python scripts/forward_split.py --check    # is it due? Reads the forward record's published month counts only

Definition: docs/findings/clarification_forward_borrow_split_2026-11-25.md (accepted by the owner 2026-12-16, with
extension E1). Logic: ``sgt.fast.forward_split``. Until the read is due NOTHING is computed: no label, no count, no
average (point C4). When it is due the read has two stages, and the first knows no result:
  1. every alert's stock-loan label (the stored IBKR lists on this disk) and its price-test state at the forward
     record's own entry time (official bars, the ledger's own reader and rule). If more than a small share of those
     requests failed, nothing is read that night and the next night tries again (a postponed night is logged; a
     read still not done on the third night is said to the owner, then weekly);
  2. the forward record's own net for each alert (its registered scorer, unchanged), the volatility shadow's stored
     sigma and weights, and the tables. If the shadow cannot be read or does not yet hold every scored alert, nothing
     is written that night either (decided on the alerts' keys, not on a result).
The result file is written last; once it exists this script does nothing more. Read-only on the ops database.
External bytes (bars): parsed strictly by the ledger's reader, throttled, in the diagnostic request class.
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
NO_SHADOW_LINE = "alerts with no line in the volatility shadow"
NOT_DUE = "forward split: not due (read once, at the first finished month with 300 forward trades)"


def price_tests(api, ev: pd.DataFrame) -> tuple[list[bool | None], int]:
    """The price-test state of every alert at the forward record's own entry time, with the ledger's reader and rule
    (regular-hours bars; minutes completed before the entry). -> (flags, requests that failed). A failed request is
    None here and is counted: it is never read as "not under the price test"."""
    out, failed = [], 0
    for r in ev.itertuples(index=False):
        try:
            day, (pc, pl, ppc) = api.day(r.symbol, str(r.session)), api.prior(r.symbol, str(r.session))
        except em.NoData:
            failed += 1
            out.append(None)
            continue
        out.append(em.ssr(day[day.rth], pd.Timestamp(r.entry_ts), pc, pl, ppc))
    return out, failed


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


def labelled(ev: pd.DataFrame, flags: list[bool | None], root: Path | None = None) -> pd.DataFrame:
    """Stage 1 on the events: one stock-loan label and one price-test state for each. No result is involved."""
    root = root or borrow.ROOT          # read when called, never when the module loads
    cache: dict = {}
    lab = [fs.listing(root, r.symbol, pd.Timestamp(r.posted_at).to_pydatetime(), cache) for r in ev.itertuples(index=False)]
    return ev.assign(pt=[fs.price_test(f) for f in flags], label=[x["label"] for x in lab], why=[x.get("why") for x in lab],
                     list_read=[x.get("list") for x in lab], avail=[x.get("avail", np.nan) for x in lab],
                     fee=[x.get("fee") if x.get("fee") is not None else np.nan for x in lab],
                     received_after_posting=[bool(x.get("received_after_posting")) for x in lab])


def with_volatility(ev: pd.DataFrame, up: pd.DataFrame, calm: pd.DataFrame) -> tuple[pd.DataFrame, dict]:
    """E1: the sigma and the two weights the volatility shadow itself stored for the alert. A stored line with no
    sigma is the UNKNOWN group at the live rule's weight (1.0), as the shadow's registration says. An alert with no
    line at all is counted here, and ``read`` refuses to finish while there is one."""
    key = ["symbol", "session"]
    up = up.assign(session=up.session.astype(str)).drop_duplicates(key).rename(columns={"w": "w_up", "net": "shadow_net"})
    calm = calm.assign(session=calm.session.astype(str)).drop_duplicates(key).rename(columns={"w": "w_calm"})
    ev = ev.merge(up[[*key, "sigma", "w_up", "shadow_net"]], on=key, how="left").merge(calm[[*key, "w_calm"]], on=key, how="left")
    missing = int(ev.w_up.isna().sum())
    differs = int((ev.shadow_net.notna() & ((ev.shadow_net - ev.net).abs() > 1e-9)).sum())
    ev = ev.assign(w_up=ev.w_up.fillna(1.0), w_calm=ev.w_calm.fillna(1.0))
    return ev, {NO_SHADOW_LINE: missing, "alerts whose net differs from the shadow's stored net": differs}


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
    keep = ["symbol", "session", "posted_at", "entry_ts", "alert_type", "pt", "label", "why", "list_read", "avail", "fee",
            "stamp", "taken", "size", "sigma", "w_up", "w_calm", "received_after_posting", "net"]
    ev[[c for c in keep if c in ev]].to_csv(out / "alerts.csv", index=False)
    (out / "shadow_summary.json").write_text(json.dumps(
        {"asof": doc["through"], "read_on": today().isoformat(), "n": doc["d"]["alerts"],
         "line": fs.summary_line(doc)}, indent=2))
    tmp = out / "result.json.tmp"
    tmp.write_text(json.dumps(doc, indent=2))
    os.replace(tmp, out / "result.json")


def today() -> date:
    return datetime.now(ET).date()


def postponed(reason: str, out: Path | None = None) -> int:
    """The read is due and could not be completed tonight; the next night tries again. One night's delay is not a
    failure (a busy vendor, a shadow still being written), so it is logged and the job ends normally. A read still
    not done on the third night is said to the owner once, then once a week while it lasts (review, 2026-12-16: an
    exit code that texts every night would repeat an unchanged line). The count is kept beside the report; it holds
    no result and no label."""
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
    tmp.write_text(json.dumps({"nights": nights, "last": day, "reason": reason}, indent=2))
    os.replace(tmp, f)
    print(f"forward split: not read tonight ({reason}); tried again tomorrow (night {nights} without the read)")
    said = nights > QUIET_NIGHTS and (nights - QUIET_NIGHTS - 1) % REMIND_EVERY == 0 and last != day
    return 3 if said else 0


def read(month: str, through: str) -> int:
    from alert_fade_forward import CHANNEL, DB, SEED, decision, forward_events
    from alert_fade_test import score
    from exec_ledger import BASE, TIMEOUT, Api
    from fade_volsize_study import CALM, M
    from sgt.core.secrets import get_secret
    from sgt.intraday.store import ParquetBarStore
    from sgt.ops import vendor_budget
    from telegram_alert_test import load_alerts

    store = ParquetBarStore("data/alpaca")
    with contextlib.redirect_stdout(sys.stderr):                    # the research loaders print their own counts
        ev = forward_events(load_alerts(DB, CHANNEL), store, date.fromisoformat(through), fill_bars=False)
    ev = ev[ev.status == "ok"].reset_index(drop=True)
    if ev.empty:
        return postponed("the forward record returned no event")
    # stage 1: labels and price-test states. No result has been computed yet.
    h = {"APCA-API-KEY-ID": get_secret("alpaca_key_id"), "APCA-API-SECRET-KEY": get_secret("alpaca_secret_key")}
    with vendor_budget.client(vendor_budget.DIAGNOSTIC, base_url=BASE, headers=h, timeout=TIMEOUT) as client:
        flags, failed = price_tests(Api(client), ev)
    if failed > fs.MAX_RETRY_SHARE * len(ev):
        return postponed(f"{failed} of {len(ev)} price-test requests failed")
    ev = labelled(ev, flags)
    ev = ev.merge(stamps(), on=["symbol", "posted_at"], how="left")
    ev = ev.assign(taken=ev.taken.fillna(False).astype(bool))
    # stage 2: the forward record's own result, its own scorer, unchanged.
    ev = ev.assign(net=score(ev, store).net.to_numpy(), session=ev.session.astype(str))
    unscored = int(ev.net.isna().sum())
    ev = ev[ev.net.notna()].reset_index(drop=True)
    try:
        up = pd.read_csv(SHADOW_UP, usecols=["symbol", "session", "sigma", "w", "net"])
        calm = pd.read_csv(SHADOW_CALM, usecols=["symbol", "session", "w"])
    except (OSError, ValueError) as exc:                            # absent, or caught while it was being rewritten
        return postponed(f"the volatility shadow could not be read: {type(exc).__name__}")
    ev, vol_notes = with_volatility(ev, up, calm)
    absent = vol_notes[NO_SHADOW_LINE]
    if absent:      # the shadow holds every scored forward alert once it has run for these sessions: a gap is a
        #             plumbing fault, never an "unknown volatility". Decided on the keys alone, not on any result.
        return postponed(f"{absent} of {len(ev)} alerts have no line in the volatility shadow yet")
    f1_status = decision(ev, np.random.default_rng(SEED))
    try:
        counted = json.loads(SUMMARY.read_text())["months"][month]["n"]
    except (OSError, ValueError, KeyError, TypeError):
        counted = None
    beside = {"events of the record with no result (no bar after the entry), in no row": unscored,
              "price-test requests that failed (their alerts are in the unknown row)": failed,
              "the record's own count at that month-end": counted, "alerts scored for this report": int(len(ev)),
              **vol_notes}
    doc = build(ev, month, through, f1_status, beside, CALM, M)
    write(doc, ev)
    print(fs.render(doc))
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--check", action="store_true", help="say whether the read is due; never read")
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
        print(f"forward split: due (month {when[0]}, sessions to {when[1]}); not read by --check")
        return 0
    return read(*when)


if __name__ == "__main__":
    raise SystemExit(main())
