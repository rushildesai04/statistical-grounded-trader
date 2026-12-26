"""Daily SMS digest (2026-11-02): approved book, research records, broker account, pending, job health."""
from __future__ import annotations

import json
import logging
import re
from datetime import date, datetime, timedelta
from pathlib import Path

import pandas as pd

from sgt.fast import fade, realism
from sgt.ops import approvals
from sgt.ops.book import fmt_targets
from sgt.ops.sms_style import bold, italic, parts, units  # noqa: F401 - parts/units are used by callers of this module
from sgt.ops.store import OpsStore

# Audit 2026-11-15: the 15-name set's 15:50 decision crashed on 11-13 and the night's digest did not list it (its log
# was not read here; the job's own alert text was the only notice). Every log a cron job writes is read.
LOGS = {"megacap": Path("reports/megacap_forward/run.log"), "megacap 15": Path("reports/megacap_ext/run.log"),
        "megacap overlay": Path("reports/megacap_overlay/run.log"), "etf": Path("reports/forward/run.log"),
        "rebalance": Path("reports/rebalance/run.log"), "ops": Path("reports/ops/run.log"),
        "sms-poll": Path("reports/ops/poll.log"), "fast": Path("reports/fast/run.log"),
        "charts": Path("reports/charts/run.log")}
_RUN = re.compile(r"^=== (\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2})")
MAX_LOGS = 80


def every_log(root: Path = Path("reports"), named: dict[str, Path] | None = None) -> dict[str, Path]:
    """``LOGS`` plus every other ``<job>/run.log`` under ``root`` (2026-11-24). The list above was written by hand and
    had fallen behind: the execution ledger, the forward records and the nightly studies each write a run.log that
    nothing read, so "Jobs OK (24h)" could stand beside a ledger job that had failed (its own alert text was the only
    notice, the same gap as 11-13). A log found this way is named after its folder."""
    out = dict(LOGS if named is None else named)
    have = {p.resolve() for p in out.values()}
    try:
        found = sorted(root.glob("*/run.log"))[:MAX_LOGS]
    except OSError:
        return out
    for p in found:
        if p.resolve() not in have:
            out.setdefault(p.parent.name.replace("_", " "), p)
    return out
TAIL = 400


def job_failures(now_et: datetime, logs: dict[str, Path] = LOGS, hours: int = 24) -> list[str]:
    """'<job> <time>' for every run started in the last ``hours`` whose block contains '!!! exit'."""
    out = []
    since = now_et.replace(tzinfo=None) - timedelta(hours=hours)
    for name, p in logs.items():
        if not p.exists():
            continue
        with p.open(errors="replace") as fh:
            lines = fh.readlines()[-TAIL:]
        start = None
        failed = []
        for ln in lines:
            if m := _RUN.match(ln):
                start = datetime.strptime(m.group(1), "%Y-%m-%d %H:%M:%S")
            elif ln.startswith("!!! exit") and start and start >= since and start not in failed:
                failed.append(start)
        if len(failed) == 1:
            out.append(f"{name} {failed[0]:%m-%d %H:%M}")
        elif failed:                                  # a job that runs every 10 minutes must not flood NEEDS YOU
            out.append(f"{name} x{len(failed)} (last {failed[-1]:%m-%d %H:%M})")
    return out


ETF_HALT = ("DATA CHECK FAILED", "HALT:")     # what scripts/forward_paper.py prints when its price check refuses a night
ETF_CHECK = "ETF price check failing"


def etf_job_halted(now_et: datetime, log: Path | None, hours: int = 24) -> bool:
    """Did EVERY failed run of the nightly ETF job in the last ``hours`` end on its own price check (one of ETF_HALT
    in the failed block)? Then the failed job and the standing price-check line are one issue (owner 2026-12-09:
    "Combine SHY's data failure and its failed ETF job into one actionable item"). A failed run without that mark
    is a different failure and stays its own line; a log that cannot be read is never read as "the same issue"."""
    if log is None:
        return False
    try:
        with Path(log).open(errors="replace") as fh:
            lines = fh.readlines()[-TAIL:]
    except OSError:
        return False
    since = now_et.replace(tzinfo=None) - timedelta(hours=hours)
    start, block, verdicts = None, [], []
    for ln in lines + ["=== 9999-01-01 00:00:00"]:                 # a closing header ends the last block
        if m := _RUN.match(ln):
            if start is not None and start >= since and any(x.startswith("!!! exit") for x in block):
                verdicts.append(any(mark in x for x in block for mark in ETF_HALT))
            start, block = datetime.strptime(m.group(1), "%Y-%m-%d %H:%M:%S"), []
        else:
            block.append(ln)
    return bool(verdicts) and all(verdicts)


def one_etf_item(etf: list[str], fails: list[str], now_et: datetime, logs: dict[str, Path]) -> tuple[list[str], list[str]]:
    """(the ETF lines, the failed jobs) with the ETF job's failure folded into the standing price-check line when
    both are there and the job failed on that check. Otherwise both lists come back as they were."""
    from sgt.ops import needs as nd

    mine = [f for f in fails if f.split(" ", 1)[0] == "etf"]
    if not mine or not any(ln.startswith(ETF_CHECK) for ln in etf) or not etf_job_halted(now_et, logs.get("etf")):
        return etf, fails
    said = f" {nd.ETF_JOB} ({mine[0]}): one issue, not two."
    return ([ln.rstrip() + said if ln.startswith(ETF_CHECK) else ln for ln in etf],
            [f for f in fails if f not in mine])


def megacap_research(root: Path = Path("reports/megacap_forward")) -> str | None:
    p = root / "marks.csv"
    if not p.exists():
        return None
    m = pd.read_csv(p)
    if m.empty or "net" not in m:
        return None
    port = m.groupby("date").net.mean()
    return f"megacap research {len(port)}d: last {port.iloc[-1]:+.2%}, cum {float((1 + port).prod() - 1):+.2%}"


def challenger_research(root: Path = Path("reports/fade_challengers")) -> str | None:
    """Last night's shadow line (prereg_fade_challengers_2026-11-04, also prereg_fade_exits_2026-11-05 under
    reports/fade_exits); None until the first shadow run."""
    p = root / "shadow_summary.json"
    if not p.exists():
        return None
    try:
        line = json.loads(p.read_text()).get("line")
    except (OSError, ValueError):
        return None
    return line if isinstance(line, str) and len(line) <= 300 else None


def one_read_research(root: Path, today: date, days: int = 5) -> str | None:
    """The line of a report that is read ONCE (reports/forward_split, 2026-12-16). Unlike a nightly shadow its line
    never changes, so it is shown for ``days`` calendar days from the day of the read and then no more (owner,
    2026-12-08: an unchanged line is named once, not every night). None before the read, and None when the file does
    not say on which day it was read."""
    p = root / "shadow_summary.json"
    if not p.exists():
        return None
    try:
        doc = json.loads(p.read_text())
        read_on = date.fromisoformat(doc["read_on"])
    except (OSError, ValueError, KeyError, TypeError):
        return None
    line = doc.get("line")
    if not (0 <= (today - read_on).days <= days):
        return None
    return line if isinstance(line, str) and len(line) <= 300 else None


def book_lines(db: OpsStore, today: date) -> list[str]:
    out = []
    with db.tx() as c:
        strategies = [r[0] for r in c.execute("SELECT DISTINCT strategy FROM book_nav ORDER BY strategy")]
        for s in strategies:
            rows = c.execute("SELECT session, nav, ret, holdings FROM book_nav WHERE strategy=? ORDER BY session",
                             (s,)).fetchall()
            last = rows[-1]
            month0 = next((r["nav"] / (1 + r["ret"]) for r in rows if r["session"][:7] == last["session"][:7]),
                          last["nav"])
            h = json.loads(last["holdings"])
            out.append(f"{s}: ${last['nav']:,.0f} ({last['ret']:+.2%} {last['session'][5:]}, "
                       f"MTD {last['nav'] / month0 - 1:+.2%}) {fmt_targets(h) if h else 'flat'}")
    return out


# Owner 2026-11-09: "format the digest better", then "add emojis, bolds, italics". Layout: the day's dollars first,
# then what needs the owner, then one line per book, then the record. Styled text makes the SMS UCS-2 (67 characters
# per segment, and each bold/italic letter is 2 UTF-16 units), so bold is kept to headers and book names. Reply codes
# are never styled: a copied styled digit is not an ASCII digit and would not parse. Long digests go as numbered parts.
NAMES = {"etf:B_6040": "60/40", "etf:F1_dual_momentum": "dual momentum", "etf:F2_6040_trend": "60/40 trend",
         "megacap": "megacap", "megacap_overlay": "megacap overlay", "megacap_ext": "megacap 15", "megacap_long": "megacap long stock picks",
         "tom": "turn-of-month SPY"}       # 2026-12-05: the report called this book "tom"
_CTRL = {i: None for i in range(32) if i != 10} | {127: None}


def clean(text: str) -> str:
    """Drop control characters (other than newlines) from text that reaches the phone."""
    return text.translate(_CTRL)


# units() and parts() moved to sgt.ops.sms_style 2026-12-01 (every sender splits the same way); imported above.


def dot(x: float) -> str:
    return "🟢" if x > 0.5 else "🔴" if x < -0.5 else "⚪"


def usd(x: float) -> str:
    return f"{'-' if x < -0.5 else '+'}${abs(x):,.0f}"


def name(strategy: str) -> str:
    return NAMES.get(strategy, strategy.removeprefix("etf:"))


def holdings(h: dict[str, float]) -> str:
    """{'META': -.25, 'MSFT': -.25, 'NVDA': -.2} -> 'short META+MSFT 25%, NVDA 20%'."""
    out = []
    for side, sign in (("long", 1), ("short", -1)):
        legs = sorted(((s, abs(w)) for s, w in h.items() if w * sign > 1e-6), key=lambda x: (-x[1], x[0]))
        if not legs:
            continue
        groups: list[tuple[list[str], float]] = []
        for s, w in legs:
            if groups and round(groups[-1][1] * 100) == round(w * 100):
                groups[-1][0].append(s)
            else:
                groups.append(([s], w))
        out.append(f"{side} " + ", ".join(f"{'+'.join(g)} {w:.0%}" for g, w in groups))
    return "; ".join(out) or "flat"


# Owner 2026-11-14 (interview): the headline counts TRADING books only. The two long-and-short model tests and the
# overlay are measurement (model short calls have no expected money: prereg_record_score_2026-11-14; the tests keep
# running untouched for their evidence); the ETF books are yardsticks. Both are shown, on their own line, not added.
TRADING, MEASURE, YARD = "long stock picks", "model tests", "yardsticks"
NOT_COUNTED = {MEASURE: "measurement only", YARD: "yardsticks"}
# 2026-12-05 (owner: "verify the turn-of-month book's classification against its specification and show its headline
# contribution explicitly; do not reclassify it"). By its specification it is a trading book: the rule passed its
# pre-registered test (prereg_anomalies_2026-10-31, A3), the pilot design lists it as a strategy that trades
# (docs/research/live_pilot_schwab_2026-11-05.md) and the owner's word of 2026-11-09 is that tested books trade
# automatically. So it stays IN the headline, as it always was. What changes is the label: its dollars were shown
# under "books" in the headline's split line; they now carry the book's own name. Its paper size is 100% of a
# $100,000 book (the pilot's real size is $2,000), which is why its days are large beside the other books'.
TOM = "turn-of-month SPY"


def group(strategy: str) -> str:
    """The headline group of a daily book. An unknown book counts as trading: never silently left out."""
    if strategy.startswith("etf:"):
        return YARD
    if strategy == "megacap_long":
        return TRADING
    if strategy == "tom":
        return TOM
    return MEASURE if strategy.startswith("megacap") else "books"


def _carried(db: OpsStore, strategy: str, day: date) -> str | None:
    """Reason when the book's return on ``day`` came from calls with no live decision behind them (model_books
    lifecycle check, 2026-12-02). The label is information: a failure to compute it never hides the book's line."""
    try:
        from sgt.ops import model_books as lifecycle

        return lifecycle.carried(db, strategy, day)
    except Exception:  # noqa: BLE001 - logged; the book line is still shown, without the label
        logging.getLogger(__name__).exception("model-book lifecycle label unavailable for %s", strategy)
        return None


# Owner 2026-12-09: "A production-data render before today's session must not claim positions are unbacked 'after
# today's close.' Select the applicable completed session or explicitly label the preview. Apply channel-quiet
# warnings only after their valid observation window." A read-only render of the report at 02:17 ET on a session day
# said both (three model books "after the 12-09 close", "0 alerts today vs usual 38") seven hours before that
# session opened. The scheduled report runs at 20:50 ET, after the close; any other moment is a preview.
BEFORE_OPEN, DURING, AFTER_CLOSE, CLOSED_DAY, PHASE_UNKNOWN = (
    "before the open", "during the session", "after the close", "no session", "unknown")


def session_phase(now_et: datetime) -> tuple[str, date | None]:
    """(where ``now_et`` stands against the exchange's session of its own date, the last COMPLETED session).

    BEFORE_OPEN / DURING: the date is a session whose regular close has not passed (an early close is the calendar's
    own). AFTER_CLOSE: its close has passed; the completed session is today. CLOSED_DAY: no session on this date.
    PHASE_UNKNOWN, None: the calendar could not be read; the caller then reports as after the close, so every
    warning of a session day is kept (a calendar failure never hides a problem)."""
    try:
        from sgt.intraday.calendar import default_calendar

        cal, day = default_calendar(), now_et.date()
        last = day - timedelta(days=1)               # the session before this date, by the calendar's own days
        for _ in range(10):                          # the longest closure on the calendar is far shorter
            if cal.is_session(last):
                break
            last -= timedelta(days=1)
        else:
            last = None
        if cal.is_session(day):
            b = cal.bounds(day)
            if now_et >= b.rth_close:
                return AFTER_CLOSE, day
            return (BEFORE_OPEN if now_et < b.rth_open else DURING), last
        return CLOSED_DAY, last
    except Exception:  # noqa: BLE001 - said by the caller's own calendar line; never a reason to drop a warning
        logging.getLogger(__name__).exception("exchange calendar unavailable for the report's session phase")
        return PHASE_UNKNOWN, None


def preview_words(now_et: datetime, phase: str, complete: date | None) -> str:
    """The label of a report built before today's close: what it is, and which checks it does not make."""
    last = f" The last completed session is {complete:%a %m-%d}." if complete else ""
    return (f"PREVIEW at {now_et:%H:%M} ET, {phase} of {now_et:%a %m-%d}: today's figures are not final. Two checks "
            "need the close and are not made in a preview: what the model books hold after today's close, and the "
            f"channel's alert count for the day.{last}")


def lifecycle_needs(db: OpsStore, day: date, open_day: bool | None) -> list[str]:
    """Lines for the "needs you" block: a model book that still holds expired calls after today's close."""
    if open_day is False:
        return []
    try:
        from sgt.ops import model_books as lifecycle

        return lifecycle.open_problems(db, day)
    except Exception:  # noqa: BLE001 - said in the report; never a silent pass
        logging.getLogger(__name__).exception("model-book lifecycle check failed")
        return ["model books: the check that each book's holdings are backed by today's decision could not run"]


def recovery_notes(db: OpsStore, day: date) -> list[str]:
    """Next-open recovery of a model book on ``day`` (owner 2026-12-02): what was closed at the open, at which prints,
    the dollars carried overnight and what they made, and the fill assumption. Its own lines under the books: the
    overnight result is exposure nobody chose, and is never folded into a model result."""
    try:
        from sgt.ops import model_books as lifecycle

        return lifecycle.recovery_lines(db, day)
    except Exception:  # noqa: BLE001 - said in the report; never a silent pass
        logging.getLogger(__name__).exception("model-book recovery lines failed")
        return ["model books: the recovery record of today could not be read"]


def etf_needs(day: date, root: Path = Path("reports")) -> list[str]:
    """A monthly ETF rebalance that is due and has no snapshot because the night's prices did not pass the data check
    (scripts/forward_paper.py, 2026-12-02). The gate skips the signal and writes no weight; this line is what keeps a
    held-over sleeve from being silent: it counts the sessions since the first refused night, every night."""
    out = _etf_check(day, root)
    try:
        raw = (Path(root) / "forward" / "pending.json").read_text()
    except OSError:
        return out
    try:
        rec = json.loads(raw)
        since = date.fromisoformat(rec["since"])
        month, reason = str(rec["month"]), str(rec["reason"])
    except (ValueError, KeyError, TypeError):
        return out + ["ETF sleeves: the pending-rebalance record cannot be read"]
    from sgt.intraday.calendar import default_calendar

    cal = default_calendar()
    late = sum(1 for k in range((day - since).days + 1) if cal.is_session(since + timedelta(days=k)))
    return out + [f"ETF rebalance for {month} NOT done, {max(late, 1)} session(s) late: {reason}. The sleeves still "
                  f"hold last month's weights; nothing was flattened; the job tries again every night"]


def long_paper_needs(db, day: date, root: Path = Path("reports")) -> list[str]:
    """The megacap long paper rehearsal (owner brief 2026-12-19 #70): a reconciliation difference, an order with an
    unknown outcome, or no close pass on a session the simulated book's step recorded. Before the rehearsal has ever
    written a state file there is nothing to check (it is not running yet), so nothing is said."""
    path = root / "long_paper" / "state.json"
    try:
        from sgt.ops import model_books
        from sgt.pilot import long_paper_report

        if not path.exists() or (root / "long_paper" / "OFF").exists():      # not running, or switched off
            return []
        st = json.loads(path.read_text(encoding="utf-8")) if path.stat().st_size < 2_000_000 else None
        expect = day.isoformat() if model_books.state(db, "megacap_long", day) is not None else None
        return long_paper_report.needs_lines(st if isinstance(st, dict) else None, expect)
    except Exception:  # noqa: BLE001 - said in the report; never a silent pass
        logging.getLogger(__name__).exception("long paper rehearsal check failed")
        return ["megacap long paper rehearsal: tonight's check could not run"]


def options_needs(day: date, now_et: datetime) -> list[str]:
    """The options data recorder's mechanics, when a scheduled step left no file or the files are unusable
    (2026-12-03). The recorder never texts and never fails a job, so this line is how a broken capture reaches the
    owner the same night instead of at the read after 20 sessions. Counts and presence only; no price."""
    try:
        from sgt.options import recorder

        line = recorder.problem_line(day, now_et)
        out = [line] if line else []
    except Exception:  # noqa: BLE001 - said in the report; never a silent pass
        logging.getLogger(__name__).exception("options recorder mechanics check failed")
        out = ["options recorder: tonight's mechanics check could not run"]
    # 2026-12-19 (owner brief #69): the simulated options book and its machinery drill. A session whose entry or exit
    # left no record, or a report that was not rewritten after the close, is named here the same night.
    try:
        from sgt.options import monitor

        out += monitor.needs_lines(day, now_et)
    except Exception:  # noqa: BLE001 - said in the report; never a silent pass
        logging.getLogger(__name__).exception("options book check failed")
        out.append("options book: tonight's session check could not run")
    return out


def trial_needs(day: date) -> list[str]:
    """The full-tape trial capture, when it is active and something is wrong with it (2026-12-04): off, not entitled,
    no record for a session, failed passes, or a stop other than the close. Nothing when the trial is inactive."""
    try:
        from sgt.fast import feed_trial

        line = feed_trial.needs_line(day)
        return [line] if line else []
    except Exception:  # noqa: BLE001 - said in the report; never a silent pass
        logging.getLogger(__name__).exception("feed trial health check failed")
        return ["feed trial capture: tonight's health check could not run"]


def _etf_check(day: date, root: Path) -> list[str]:
    """The ETF price check while it fails (2026-12-03): one line EVERY night, with the night it began, the cause as
    far as it is known, and the night next month's weights are due. This line is what lets the job stop texting the
    same failure every night (scripts/forward_paper.py ``should_text``): the issue stays in front of the owner here."""
    try:
        st = json.loads((Path(root) / "forward" / "data_status.json").read_text())
    except OSError:
        return []
    except ValueError:
        return ["ETF price check: its status record cannot be read"]
    if not isinstance(st, dict):
        return ["ETF price check: its status record cannot be read"]
    if st.get("interim"):                         # tonight's run died before its check finished
        return ["ETF price check: tonight's check did not finish; no new signal is written from unchecked prices"]
    if st.get("ok") is not False:
        return []
    try:
        from sgt.intraday.calendar import default_calendar

        cal = default_calendar()
        due = date(day.year + (day.month == 12), day.month % 12 + 1, 1)
        while not cal.is_session(due):
            due += timedelta(days=1)
        left = sum(1 for k in range(1, (due - day).days + 1) if cal.is_session(day + timedelta(days=k)))
        when = f" Next month's weights are due the night of {due:%m-%d} ({left} sessions)."
    except Exception:  # noqa: BLE001 - the date is a convenience; the failure line is shown without it
        when = ""
    since = str(st.get("since") or "")[5:] or "an earlier night"
    cause = str(st.get("diagnosis") or "")[:420]
    return [f"ETF price check failing since {'at least ' if st.get('since_at_least') else ''}{since} "
            f"({int(st.get('nights') or 1)}{'+' if st.get('since_at_least') else ''} night(s)): "
            f"{str(st.get('reason'))[:120]}."
            + (f" {cause}." if cause else "")
            + f" No new signal is written, the evaluation is not reported, the sleeves keep their weights.{when}"]


def model_books(db: OpsStore, day: date) -> tuple[list[str], dict[str, float]]:
    """One line per daily book (trading first, then measurement, then yardsticks, each of the last two under a label)
    and today's dollars per headline group."""
    out, total = [], {TRADING: 0.0, MEASURE: 0.0, YARD: 0.0}
    order = {MEASURE: 1, YARD: 2}
    seen: set[str] = set()
    with db.tx() as c:
        known = [r[0] for r in c.execute("SELECT DISTINCT strategy FROM book_nav")]
    # 2026-12-02: asked BEFORE the transaction below. The check opens its own; inside this one it waited on the
    # lock this function holds (BEGIN IMMEDIATE is not re-entrant) until the timeout.
    why_by = {s: _carried(db, s, day) for s in known}
    with db.tx() as c:
        strategies = [r[0] for r in c.execute("SELECT DISTINCT strategy FROM book_nav ORDER BY strategy")]
        for s in sorted(strategies, key=lambda x: (order.get(group(x), 0), x)):
            g = group(s)
            if g in NOT_COUNTED and g not in seen:
                seen.add(g)
                out.append(italic(f"{NOT_COUNTED[g]}, not in the total:"))
            rows = c.execute("SELECT session, nav, ret, holdings FROM book_nav WHERE strategy=? ORDER BY session",
                             (s,)).fetchall()
            last = rows[-1]
            month0 = next((r["nav"] / (1 + r["ret"]) for r in rows if r["session"][:7] == last["session"][:7]),
                          last["nav"])
            mtd = last["nav"] / month0 - 1
            h = json.loads(last["holdings"] or "{}")
            if last["session"] == day.isoformat():
                today = last["nav"] - last["nav"] / (1 + last["ret"])
                total[g] = total.get(g, 0.0) + today
                head = f"{dot(today)} {bold(name(s))} {usd(today)} ({last['ret']:+.2%})"
                why = why_by.get(s)                 # 2026-12-02: made on calls no live decision backed: say so
                if why:
                    head += f" {italic(f'carried ({why}): not a model call')}"
            elif not {k: w for k, w in h.items() if abs(w) > 1e-6} and not c.execute(
                    "SELECT 1 FROM book_orders WHERE strategy=? AND status='scheduled' AND fill_session<=?",
                    (s, day.isoformat())).fetchone():
                # 2026-11-13: a book holding nothing with no order due is never marked (book.settle skips it); it made
                # $0 today. "no close yet" read as a missed job on 11-12 and 11-13 while megacap was flat on purpose.
                head = f"\u26AA {bold(name(s))} $0 today, {italic('flat')} since the {last['session'][5:]} close"
            else:
                head = f"\u23F8\uFE0F {bold(name(s))} {italic('no close yet')} (last {last['session'][5:]})"
            out.append(f"{head}, month {mtd:+.1%}, ${last['nav']:,.0f}: {holdings(h)}")
    return out, total


HOLD_SETS = (("megacap", "megacap_forward/marks.csv"), ("megacap 15", "megacap_ext/marks.csv"))
MAX_MARKS_BYTES = 5_000_000


def hold_lines(db: OpsStore) -> list[str]:
    """RECORD lines: each daily model's forward ledger next to simply holding the same names (review 2026-11-13: a
    +4% model fortnight means little without what holding did; the model beat holding on none of 20 names in its
    2018-2026 record). Equal weight, compounded per session, from the forward marks (ret = hold, net = model after
    costs). A missing file gives no line; an unreadable one says so."""
    import csv

    out = []
    root = Path(db.path).resolve().parent.parent
    for label, rel in HOLD_SETS:
        p = root / rel
        if not p.exists():
            continue
        try:
            if p.stat().st_size > MAX_MARKS_BYTES:
                raise ValueError("too large")
            days: dict[str, list[tuple[float, float]]] = {}
            with p.open(newline="") as fh:
                for r in csv.DictReader(fh):
                    if r["void"] == "True":
                        continue
                    days.setdefault(r["date"], []).append((float(r["net"]), float(r["ret"])))
            model = hold = 1.0
            for d in sorted(days):
                model *= 1 + sum(x[0] for x in days[d]) / len(days[d])
                hold *= 1 + sum(x[1] for x in days[d]) / len(days[d])
            if days:
                out.append(f"{bold(label)} vs holding the same names, {len(days)} sessions since {min(days)[5:]}: "
                           f"model {model - 1:+.1%}, holding {hold - 1:+.1%}")
        except (OSError, KeyError, ValueError, csv.Error):
            out.append(f"{label} vs holding: unavailable")
    from sgt.megacap import longonly

    lo = longonly.ledger(root)                          # prereg_megacap_long_forward_2026-11-13 (the deciding ledger)
    if lo["sessions"]:
        avg = f"{lo['avg_call']:+.2%}" if lo["avg_call"] is not None else "none yet"
        out.append(f"{bold('megacap long stock picks')} ledger, {lo['sessions']} sessions since {lo['since'][5:]}: "
                   f"{lo['total']:+.1%} ({lo['calls']} calls, {lo['wins']} winners, avg {avg}; tested "
                   f"{longonly.TESTED_AVG:+.2%}, {longonly.TESTED_WIN:.0%}); long and short {lo['long_short']:+.1%}, "
                   f"holding {lo['holding']:+.1%}" + _rarity(lo) + (" -> BELOW THE -5% STOP RULE" if lo["stop"] else "")
                   + _batch_note(lo.get("batch") or []) + _long_book_note(db, lo["total"]))
    from sgt.megacap import downday

    dl = downday.line(root)                             # owner 2026-11-19: a second ledger, recorded beside the registered one
    if dl:
        out.append(dl)
    return out


def _batch_note(days: list[str]) -> str:
    """Ledger sessions decided after the close: counted as registered, labelled every night (owner 2026-11-24)."""
    if not days:
        return ""
    shown = ", ".join(d[5:] for d in days[:5]) + (f" and {len(days) - 5} more" if len(days) > 5 else "")
    return (f"; {len(days)} of its sessions decided after the close ({shown}): counted as registered, never traded by "
            "the paper book")


def _long_book_note(db: OpsStore, ledger_total: float) -> str:
    """Why the paper book's value is not the ledger's (2026-11-24: the TODAY line read "month -1.2%" and this line
    "-0.1%" for the same calls, with nothing between them). "" when the book has no value yet or the two agree."""
    from sgt.megacap import longonly

    try:
        with db.tx() as c:
            r = c.execute("SELECT nav FROM book_nav WHERE strategy='megacap_long' ORDER BY session DESC LIMIT 1").fetchone()
    except Exception:  # noqa: BLE001 - informational clause
        return ""
    if r is None or abs(r["nav"] / 100_000.0 - 1 - ledger_total) < 0.0005:
        return ""
    return (f"; the paper book reads {r['nav'] / 100_000.0 - 1:+.1%} over the same sessions: it sized a call by risk (up "
            f"to 25% a stock) before the {longonly.BOOK_AS_LEDGER_FROM[5:]} close and at the ledger's 1/N since. The "
            "ledger decides")


def _rarity(lo: dict) -> str:
    """How unusual the live long-calls ledger is against its tested record; empty when it cannot be said."""
    from sgt.megacap import longonly

    r = longonly.rarity(lo["total"], lo["sessions"], longonly.history())
    if r is None:
        return ""
    share = "under 0.5%" if r < 0.005 else f"{r:.0%}" if r >= 0.10 else f"{r:.1%}"
    return f"; {share} of {lo['sessions']}-session stretches of its tested record were this weak or weaker"


def fade_today(db: OpsStore, day: date) -> tuple[list[str], float]:
    s = day.isoformat()
    with db.tx() as c:
        rows = c.execute("SELECT symbol, status, net FROM fade_trades WHERE session=? AND status IN "
                         "('settled','void','open','pending','est_closed') ORDER BY id", (s,)).fetchall()
        off = c.execute("SELECT COUNT(*) FROM fade_trades WHERE session=? AND status='filtered' AND reason=?",
                        (s, fade.OFF_REASON)).fetchone()[0]
        why = dict(c.execute("SELECT reason, COUNT(*) FROM fade_trades WHERE session=? AND status='filtered' AND "
                             f"reason IN ({','.join('?' * len(fade.BORROW_REASONS))}) GROUP BY reason",
                             (s, *fade.BORROW_REASONS)).fetchall())
    dry = sum(why.values())
    with db.read() as c:                                # owner 2026-11-25: substitute entries are record-only
        late = c.execute("SELECT entry_elig, entry_official FROM fade_trades WHERE session=? AND status='skipped' AND "
                         "reason=?", (s, fade.SUBSTITUTE_REASON)).fetchall()
    # 2026-11-16: the fade went back on at 12:13 and the night's digest still read "fade OFF" for the nine alerts of
    # the morning. The line says what is true now: off, or on again with what was skipped while it was off.
    if fade.is_off(db):
        head = [f"⏸️ {bold('fade')} {italic('OFF')} (owner's switch): {off} alerts not shorted today; the forward "
                "record still scores every alert"]
    elif off:
        head = [f"▶️ {bold('fade')} {italic('ON')} again: {off} alert{'s' if off != 1 else ''} not shorted today while "
                "it was off"]
    else:
        head = []
    if dry:                                           # owner 2026-11-16: no listed shares, no short
        # Owner 2026-11-24: the list is one broker's at one time. The line used to read "no shares to borrow at IBKR
        # (a real account could not)" for all three reasons; it says what the IBKR list showed, by reason.
        parts = [f"{label} {why[k]}" for k, label in ((fade.BORROW_NONE, "no shares listed"),
                                                      (fade.BORROW_FEW, "too few for the size"),
                                                      (fade.BORROW_UNKNOWN, "no fresh list")) if why.get(k)]
        head.append(f"\U0001F6AB {bold('fade')}: {dry} alert{'s' if dry != 1 else ''} not shorted on IBKR's lendable "
                    f"list at the alert ({', '.join(parts)}; "
                    f"{italic('that broker at that time, not every broker')})")
    if late:
        n = len(late)
        known = sum(str(r["entry_elig"] or "").startswith("substitute") for r in late)
        delayed = sum(str(r["entry_official"] or "").startswith("official tape first traded") for r in late)
        head.append(f"\U0001F4DD {bold('fade')}: {n} alert{'s' if n != 1 else ''} recorded, not shorted: the "
                    f"registered entry minute passed before our free feed showed a price (earlier trading confirmed "
                    f"{known}, not knowable in time {n - known}"
                    + (f"; official bars since: {delayed} had a genuinely later first trade" if delayed else "")
                    + f"; {italic('no replacement entry')})")
    if not rows:
        return head, 0.0
    today = fade.nav(db, day) - fade.nav(db, day - timedelta(days=1))
    st = [r for r in rows if r["status"] == "settled"]
    bits = [f"{r['symbol']} {r['net']:+.1%}" for r in st]
    bits += [f"{r['symbol']} void" for r in rows if r["status"] == "void"]
    wait = sum(r["status"] != "settled" and r["status"] != "void" for r in rows)
    line = (f"{dot(today)} {bold('fade')} {usd(today)}, {len(st)} trades: " + ", ".join(bits)
            + (f" ({italic(f'{wait} not settled yet')})" if wait else ""))
    return head + [line], today


def revision_lines(db: OpsStore, day: date, marks: dict | None = None) -> list[str]:
    """Owner 2026-11-24: one block for trades whose settled result is far from the texted live estimate
    (``sgt.ops.revisions``). ``marks``: the caller's dict; it receives the watermark to store once the report is sent."""
    from sgt.ops import revisions

    rep = revisions.report(db, day)
    if marks is not None:
        marks[revisions.WATERMARK] = rep.through
    return rep.lines


def long_today(db: OpsStore, day: date) -> tuple[list[str], float]:
    """Long book TODAY line with its official dollars (2026-11-12 night check: the line was always green and its
    dollars were left out of the header total, so a losing long day read as a win)."""
    from sgt.fast import long_book

    lt = long_book.today_line(db, day.isoformat())
    off = ([f"\U0001F440 {bold('longs')} {italic('measure-only')} (your choice): each setup is texted as seen, none is "
            "traded or counted"] if long_book.is_off(db) and not long_book.is_retired(db) else [])   # retired 2026-12-25: silent
    seen = long_book.seen_line(db, day.isoformat())
    off += [f"\U0001F440 {seen}"] if seen else []
    dear = long_book.costly_line(db, day.isoformat())           # owner 2026-11-20: listed, never bought or counted
    off += [f"\U0001F440 {dear}"] if dear else []
    both = long_book.short_open_line(db, day.isoformat())       # owner 2026-11-20: one account, one side
    off += [f"\U0001F440 {both}"] if both else []
    gone = long_book.over_line(db, day.isoformat())             # owner 2026-11-25: never booked retrospectively
    off += [f"\U0001F440 {gone}"] if gone else []
    from sgt.fast import text_px                                    # 2026-11-18: booked price vs the price at the text

    late = text_px.line(db, day.isoformat())
    off += [f"\u23F1 {late}"] if late else []
    from sgt.fast import scenario                                   # 2026-11-18: the alert's place in the move (label)

    place = scenario.line(db, day.isoformat())
    off += [f"\U0001F9ED {place}"] if place else []
    from sgt.fast import trader_rule                                # 2026-11-18: the trader's rule beside the book's exit

    his = trader_rule.line(db, day.isoformat())
    off += [f"\U0001F4D0 {his}"] if his else []
    if not lt:
        return off, 0.0
    today = long_book.nav(db, day) - long_book.nav(db, day - timedelta(days=1))
    with db.tx() as c:
        settled = c.execute("SELECT COUNT(*) FROM long_trades WHERE session=? AND status='settled'",
                            (day.isoformat(),)).fetchone()[0]
    money = f"{usd(today)}, " if settled else ""                    # estimates only: no dollars invented
    return off + [f"{dot(today)} {bold('longs')} {money}" + lt.removeprefix("longs ")], today


def scanner_today(db: OpsStore, day: date) -> tuple[list[str], float]:
    from sgt.fast import scanner

    with db.tx() as c:
        rows = c.execute("SELECT symbol, weight, net FROM scan_trades WHERE session=? AND status='settled' "
                         "ORDER BY id", (day.isoformat(),)).fetchall()
    if not rows:
        return [], 0.0
    g = sum(r["weight"] * r["net"] for r in rows)
    v = scanner.nav(db)
    today = v - v / (1 + g)                      # close enough for display: one compounding step
    return [f"{dot(today)} {bold('scanner')} {usd(today)} ({italic('experiment, 0.5%/trade')}): "
            + ", ".join(f"{r['symbol']} {r['net']:+.1%}" for r in rows)], today


def _span(xs: list[float]) -> str:
    xs = sorted(xs)
    return f"{xs[0]:.1f} s" if xs[0] == xs[-1] else f"{xs[0]:.1f} to {xs[-1]:.1f} s"


def look_lines(db: OpsStore, day: date) -> list[str]:
    """How the day's REAL short entries and exits were timed, from the records they carry (``entry_look``,
    ``stop_look``; owner 2026-12-15: "Confirm their actual production behavior when genuine entries and exits occur").
    One line, only on a day with such a record. Seconds only: no price and no result. What it shows is the book's own
    cadence on the one-exchange feed; it says nothing about the full tape and nothing about returns."""
    with db.read() as c:
        rows = c.execute("SELECT status, est_entry_at, entry_look, stop_look FROM fade_trades WHERE session=? AND "
                         "(entry_look IS NOT NULL OR stop_look IS NOT NULL) ORDER BY id", (day.isoformat(),)).fetchall()
    ins = [json.loads(r["entry_look"]) for r in rows if r["entry_look"] and r["est_entry_at"]]
    noprint = sum(1 for r in rows if r["entry_look"] and not r["est_entry_at"])
    outs = [json.loads(r["stop_look"]) for r in rows if r["stop_look"]]
    said = []
    if ins:
        first = [e["first_look_after_start_s"] for e in ins if e.get("first_look_after_start_s") is not None]
        lag = [e["decided_after_print_s"] for e in ins if e.get("decided_after_print_s") is not None]
        waited = sum(1 for e in ins if e.get("looks_without_print"))
        said.append(f"{len(ins)} entr{'y' if len(ins) == 1 else 'ies'}"
                     + (f", first check {_span(first)} into the minute" if first else "")
                     + (f", decided {_span(lag)} after the print used" if lag else "")
                     + (f" ({waited} waited for a print)" if waited else ""))
    if noprint:
        said.append(f"{noprint} alert{'s' if noprint != 1 else ''} checked to the limit with no print (no trade)")
    if outs:
        gaps = [x["longest_gap_s"] for x in outs if x.get("longest_gap_s") is not None]
        said.append(f"{len(outs)} exit{'s' if len(outs) != 1 else ''}"
                     + (f", longest gap between two looks {_span(gaps)}" if gaps else ""))
    return [f"{bold('looks')} (2 s target, one-exchange feed): " + "; ".join(said)] if said else []


def _safe(fn, fallback: str, *a):
    try:
        return fn(*a)
    except Exception:  # noqa: BLE001 - one digest section must never block the digest
        return [fallback], 0.0


def market_day(day: date) -> tuple[bool | None, str]:
    """(is ``day`` a session of the exchange, the words for the report's first line when it is not).

    Owner 2026-11-27: the report of a closed day says so. The nightly job runs Monday to Friday by the clock, so on a
    holiday it reported "+$0 today" under the day's date, which reads like a session with no trades, or like a job
    that produced nothing. The answer comes from the exchange calendar only: never from "there were no trades".
    None when the calendar cannot be read: the caller says that and reports the day as a session (every warning of a
    session day is kept), so a calendar failure can never hide a problem behind "market closed"."""
    try:
        from sgt.intraday.calendar import default_calendar

        cal = default_calendar()
        if cal.is_session(day):
            return True, ""
        last = day - timedelta(days=1)
        for _ in range(10):                          # the longest closure on the calendar is far shorter
            if cal.is_session(last):
                break
            last -= timedelta(days=1)
        else:
            return False, "market closed (exchange calendar: no session today)"
        return False, f"market closed (exchange calendar: no session today; last session {last:%a %m-%d})"
    except Exception:  # noqa: BLE001 - said in the report by the caller; never a reason to send no report
        logging.getLogger(__name__).exception("exchange calendar unavailable for the report's first line")
        return None, ""


def build(db: OpsStore, now_et: datetime, *, fills: list[dict], problems: list[str],
          broker: str | None, research: list[str], marks: dict | None = None, facts: dict | None = None) -> str:
    """``marks``: a dict of the caller's; it receives what the job stores AFTER the report was sent (the revision
    block's watermark, so a late settle is listed by exactly one report).
    ``facts`` (2026-12-08): a dict of the caller's; it receives the figures of the head of this report (total, dollars
    by group, the "needs you" lines, the setup line, the revision block, the broker line), so the short text sent
    (``sgt.ops.day_brief.night``) says the same numbers and never adds them up a second time."""
    day = now_et.date()
    books, by_group = _safe(model_books, "books: unavailable", db, day)
    fl, fade_usd = _safe(fade_today, "fade: today unavailable", db, day)
    sc, scan_usd = _safe(scanner_today, "scanner: today unavailable", db, day)
    longs, long_usd = _safe(long_today, "longs: unavailable", db, day)      # owner 2026-11-10 option A: longs first
    by_group = by_group if isinstance(by_group, dict) else {}
    aside = {k: by_group.get(k, 0.0) for k in NOT_COUNTED}                 # shown, never added (owner 2026-11-14)
    groups = {**{k: v for k, v in by_group.items() if k not in NOT_COUNTED}, "fade": fade_usd, "scanner": scan_usd,
              "longs": long_usd}
    total = sum(groups.values())

    needs = (["PAUSED: no new trades until RESUME"] if db.paused() else [])
    open_day, closed_words = market_day(day)
    if open_day is None:
        needs.append("exchange calendar unavailable: this report cannot say whether today was a session")
    # owner 2026-12-09: the two checks that describe the COMPLETED session are made only once it is complete. Before
    # the close the report is a preview, labelled as one (first lines, and ``facts`` for the short text); the
    # listener line, failed jobs and every other line are said at any hour.
    phase, complete = session_phase(now_et) if open_day else (CLOSED_DAY, None)
    preview = preview_words(now_et, phase, complete) if phase in (BEFORE_OPEN, DURING) else None
    needs += [w.removeprefix("! ") for w in fade.digest_warnings(db, day, now_et, open_day is not False and not preview)]
    needs += [] if preview else lifecycle_needs(db, day, open_day)
    recovered = recovery_notes(db, day)
    needs += [r for r in recovered if "NOT closed" in r or ": blocked" in r or "could not be read" in r
              or "NO opening print" in r]
    logs = every_log()
    # owner 2026-12-09: the price check that refuses the night and the ETF job that fails on it are ONE item
    etf, fails = one_etf_item(etf_needs(day), job_failures(now_et, logs), now_et, logs)
    needs += etf
    needs += options_needs(day, now_et)
    needs += long_paper_needs(db, day)
    needs += trial_needs(day)
    for p in approvals.pending(db):
        needs.append(f"pending {p['strategy']}: OK {p['code']} by {approvals.fmt_et(datetime.fromisoformat(p['expires_at']))}")
    stuck = approvals.attention(db, now_et - timedelta(hours=24))
    needs += [f"approval #{r['id']} {r['strategy']} {r['status']}" for r in stuck]
    if fails:
        needs.append("jobs FAILED: " + ", ".join(fails))
    needs += list(problems)
    from sgt.ops import text_guard                                 # 2026-11-18: a text that did not go out is said

    try:
        lost = text_guard.missed_line(db, day)
    except Exception:  # noqa: BLE001 - one digest line must never block the digest
        lost = "texts not delivered today: the count could not be read"
    needs += [lost] if lost else []
    try:                                              # 2026-12-08: a short text that fell back to a stand-in is said
        fell = text_guard.fallback_line(db, now_et)
    except Exception:  # noqa: BLE001 - one line; said, never silent
        fell = "short texts that fell back to a stand-in (24h): the count could not be read"
    needs += [fell] if fell else []
    record: list[str] = []
    try:                                              # learning-loop audit F1: live vs tested, per book
        from sgt.learning import live_monitor

        res = live_monitor.check_all(db)
        for r in res:
            ln = live_monitor.line(r)
            if ln is None:
                continue
            if r["alarms"] or r.get("error"):
                needs.append(ln.removeprefix("! "))
            elif "expected" in r and not r["book"].startswith("scanner"):     # scanner: its RECORD line says it
                record.append(ln)
        needs += live_monitor.guard_lines(db, res, day)      # size cuts and standing guard state (never silent)
    except Exception:  # noqa: BLE001
        needs.append("live monitor unavailable")
    # 2026-12-05 (owner: "revocation, reconnect, expiry, and failure reporting"; "separate operational alerts from
    # owner setup actions"): a read-only broker link on this machine that lapsed, was refused, keeps failing or is due
    # for its weekly sign-in is operational and is said here. A broker never linked adds nothing (it is a setup step).
    try:
        from sgt.brokers import link_state

        needs += link_state.needs(link_state.read(), now_et)
    except Exception:  # noqa: BLE001 - said, never silent; the report still goes out
        logging.getLogger(__name__).exception("broker link state unreadable")
        needs.append("broker link state unreadable")

    split = ", ".join(f"{k} {usd(v)}" for k, v in sorted(groups.items(), key=lambda kv: -abs(kv[1])) if abs(v) >= 0.5)
    not_counted = ", ".join(f"{k} {usd(v)}" for k, v in aside.items() if abs(v) >= 0.5)
    # a closed day is said first, from the calendar. Whatever the books still show for the date follows it unchanged
    # (normally $0), and so does every NEEDS YOU line, job failures included: closed is never a reason to hide one
    said = f"{bold(closed_words)}; " if open_day is False else ""
    # 2026-12-05 (owner: "make clear that the combined headline sums separate simulated books; it is not the return
    # of one shared, capital-constrained account"): each trading book is its own simulated $100,000; the total is
    # their dollars added, and no combined account or combined percentage exists (site, Books page: capital table)
    lines = [f"[SGT] \U0001F4CA {bold(f'{now_et:%a %m-%d}')}: {said}{bold(usd(total))} today {italic('(paper; separate trading books, summed)')}"
             + (f"\n{split}" if split else "") + (f"\n{italic('not in the total:')} {not_counted}" if not_counted else "")]
    if preview:
        lines.append(f"\u23F3 {preview}")
    # owner 2026-12-09: "Distinguish 'action required' from 'restriction active' and 'historical notice'." The same
    # lines, in full, under what each asks of the owner (sgt.ops.needs; a line of no known shape is an action).
    if needs:
        from sgt.ops import needs as nd

        lines += ["", f"\U0001F6A8 {bold('NEEDS YOU')}"]
        for kind, got in nd.by_class(needs).items():
            if got:
                lines += [f"{nd.MARK[kind]} {kind} ({len(got)})"] + [f"\u2022 {n}" for n in got]
    else:
        lines.append("\u2705 Nothing needs you. Jobs OK (24h).")
    # Owner 2026-12-05: "separate operational alerts from owner setup actions". The block above is for what is
    # failing or due. What only the owner can do to open a new capability (a broker sign-in, a vendor message) is
    # counted on its own line, so "nothing needs you" is never read as "nothing is waiting on you".
    try:
        from sgt.ops import books_page

        setup = books_page.setup_line()
    except Exception:  # noqa: BLE001 - an information line: its failure is logged and never stops the report
        logging.getLogger(__name__).exception("owner setup line unavailable")
        setup = None
    if setup:
        lines.append(f"\U0001F527 {setup}")
    try:                                        # owner 2026-11-24: texted estimate against settled result, named
        revised = revision_lines(db, day, marks)
    except Exception:  # noqa: BLE001 - a reporting block: its failure is said, never silent, and stops nothing else
        logging.getLogger(__name__).exception("revision block failed")
        revised = ["revisions (live estimate against settled): unavailable"]
    if facts is not None:
        facts.update(total=total, groups=dict(groups), aside=dict(aside), needs=list(needs), setup=setup,
                     revised=list(revised), open_day=open_day, closed_words=closed_words, broker=broker,
                     preview=preview)
    lines += ["", f"\U0001F4B5 {bold('TODAY')}"] + longs + fl + revised + sc + books + recovered
    lines += ["", f"\U0001F4C8 {bold('RECORD')}"]
    try:
        from sgt.fast import long_book

        lr = long_book.record_line(db)
        if lr:
            lines.append(f"{bold('long book')} " + lr.removeprefix("long book "))
        from sgt.fast import alert_context

        lc = alert_context.long_cases_line(db)      # owner 2026-11-19: longs scored by the news case of their alert
        if lc:
            lines.append(lc)
    except Exception:  # noqa: BLE001 - informational line
        lines.append("long book: record unavailable")
    lines += hold_lines(db)
    fr = fade.record_line(db)
    if fr:
        lines.append(f"{bold('fade')} " + fr.removeprefix("fade "))
    try:
        from sgt.fast import scanner

        sl = scanner.record_line(db)
        if sl:
            lines.append(f"{bold('scanner')} " + sl.removeprefix("scanner "))
    except Exception:  # noqa: BLE001
        lines.append("scanner: record unavailable")
    try:                                              # owner 2026-11-10: paper-run the longs
        from sgt.fast import long_shadow

        ls = long_shadow.record_line(db)
        if ls:
            lines.append(f"{bold('long shadow')} " + ls.removeprefix("long shadow "))
    except Exception:  # noqa: BLE001 - informational line
        lines.append("long shadow: record unavailable")
    from sgt.ops import forward_record

    nl = forward_record.noise_area_line()        # owner 2026-11-19: recorded, never traded, in no total
    if nl:
        lines.append(nl)
    try:                                         # red-day review 2026-11-20: each gate against its own test, nightly
        from sgt.fast import would_have

        gl = would_have.gates_line(db)
        if gl:
            lines.append(gl)
        from sgt.fast import long_book

        cl = long_book.cost_check_line(db)       # owner 2026-11-20: the long cost cap against its test
        if cl:
            lines.append(cl)
        sl = long_book.short_check_line(db)      # owner 2026-11-20: no long while our short is open, against its test
        if sl:
            lines.append(sl)
        ss = long_book.stop_seen_line(db)        # owner 2026-11-25: how the paper book saw its long stops
        if ss:
            lines.append(ss)
        ol = long_book.over_check_line(db)       # owner 2026-11-25: opened against recorded-only, never silent
        if ol:
            lines.append(ol)
        from sgt.fast import feed_health, live_feed  # 2026-12-10: the live feed in one line, and what was unmonitored
        feed_line = feed_health.report_line(db, day.isoformat())
        lines.append(feed_line or f"feed: the alert books read {live_feed.requested()} "
                                  f"({live_feed.stamp().get('id')}); no outage is on record today and no position "
                                  "was unmonitored")
        from sgt.ops import vendor_budget        # 2026-12-10: only on a day something was held back or refused for rate
        budget_line = vendor_budget.report_line()
        if budget_line:
            lines.append(budget_line)
        from sgt.brokers import data_check       # 2026-12-13: only on a day the Schwab data measurement ran
        data_line = data_check.report_line(day.isoformat())
        if data_line:
            lines.append(data_line)
    except Exception:  # noqa: BLE001 - informational line
        lines.append("gates check: unavailable")
    try:                                         # audit 2026-11-21: the official record against the bot's own timing
        from sgt.fast import exec_check

        from pathlib import Path

        from sgt.fast import exec_book

        # phase 2: the trade-by-trade re-pricing at real quotes, once its ledger exists; until then the bar-based check
        ledger = Path(db.path).resolve().parent.parent / "exec_model" / "ledger.jsonl"
        # 2026-12-08 (owner, fade 480): shorts marked outside the tested population stay counted; the line says so
        with db.read() as c:
            outside = {"short": {r[0] for r in c.execute("SELECT id FROM fade_trades WHERE event_note IS NOT NULL")}}
        el = exec_book.line(ledger, now_et.date().isoformat(), outside)
        if el:      # 2026-11-24: an incomplete ledger says so, instead of showing older averages as current
            with db.read() as c:
                want = {b: {r[0] for r in c.execute(
                    f"SELECT id FROM {t} WHERE status='settled' AND session>=? AND session<?",  # noqa: S608 - fixed names
                    (exec_book.REVIEW_FROM, day.isoformat()))} for b, t in (("short", "fade_trades"), ("long", "long_trades"))}
            el += exec_book.behind(want, ledger)
        el = el or exec_check.line(db)
        if el:
            lines.append(el)
        gap = exec_book.reference_gap_line(ledger)      # 2026-11-25: a long's booked reference against a real offer
        if gap:
            lines.append(gap)
    except Exception:  # noqa: BLE001 - informational line; its own label, so a failure is not read as the gates'
        lines.append("execution check: unavailable")
    try:                                         # owner 2026-11-25 (option A): the two arithmetic versions, side by side
        from sgt.fast import calc_v1

        av = calc_v1.line(db)
        if av:
            lines.append(av)
    except Exception:  # noqa: BLE001 - informational line; said, never silent
        lines.append("arithmetic check: unavailable")
    try:                                         # audit 2026-11-22: the decision record says every night whether it is whole
        from sgt.ops import decision_health

        lines.append(decision_health.line(db, now_et.date().isoformat()))
    except Exception:  # noqa: BLE001 - its own label: a failed health check must be seen, not read as "complete"
        lines.append("⚠️ decision record: health check failed")
    lines += [f"{bold('live vs tested')}: {r}" for r in record]
    try:
        lines += [f"{bold('fade exec')}: " + x.removeprefix("fade exec: ") for x in realism.lines(db)]
    except Exception:  # noqa: BLE001 - one digest line must never block the digest
        lines.append("fade exec: unavailable")
    try:
        lines += look_lines(db, day)
    except Exception:  # noqa: BLE001 - one digest line must never block the digest
        lines.append("looks: unavailable")
    try:        # 2026-12-15 (evidence-collector-v1): the record-only collector's own counts, or that it is not running
        from sgt.evidence import collector as evidence

        lines += evidence.report_line(Path(db.path).resolve().parent.parent / "evidence")
    except Exception:  # noqa: BLE001 - one digest line must never block the digest
        lines.append("evidence record: unavailable")
    from sgt.ai import switch as ai_switch

    ai_watch: tuple[str | None, str] = (None, "")       # the off-watch's answer tonight, for the automatic checks
    if ai_switch.on():
        ai = [x for x in (db.flag("analyst_status") and f"report {db.flag('analyst_status')}",
                          db.flag("ai_review_status") and f"reviews {db.flag('ai_review_status')}") if x]
    else:                                    # owner 2026-12-14: off by default; one fixed phrase, never a stale "ok"
        # owner 2026-12-15: an unexpected request or counter increase while off is said here (``switch.off_watch``)
        try:
            kind, said, state = ai_switch.off_check(db)   # a read: the watch moves when the report has been sent (marks)
            if marks is not None and state is not None:
                marks[ai_switch.WATCH_FLAG] = state
            ai, ai_watch = [said], (kind, said)
        except Exception:  # noqa: BLE001 - said, never dropped: a watch that cannot be read is not "no requests"
            ai = ["⚠️ analysis off; request check could not be made (not a confirmation of no requests)"]
    try:
        from sgt.ops import journal

        pt = journal.pending_tests(db)
        if pt:
            ai.append(f"{pt} proposed tests to review")
    except Exception:  # noqa: BLE001 - informational line
        pass
    if ai:
        lines.append(f"\U0001F916 {bold('AI')}: " + "; ".join(ai))
    try:        # 2026-12-15 (sgt.ops.followups): the checks the runner completes by itself; a read, stored after the send
        from sgt.ops import followups

        lines += followups.lines(db, now_et, marks, ai_watch)
    except Exception:  # noqa: BLE001 - one digest block must never block the digest
        lines.append("automatic checks: unavailable")
    rs = [r for r in research if r]
    if rs:
        lines += ["", f"\U0001F52C {bold('RESEARCH')}"] + rs
    final: dict[tuple[str, str], dict] = {}
    at_open: dict[str, list[str]] = {}
    for f in fills:                                   # several fills per symbol: the last one is the position held
        if f.get("at") == "open":                     # 2026-12-02: a recovery exit; its own line, never "at close"
            at_open.setdefault(name(f["strategy"]), []).append(f"{f['symbol']} flat @{f['price']:.2f}")
            continue
        final[(f["strategy"], f["symbol"])] = f
    if at_open:
        lines += ["", f"\U0001F9FE {bold('Closed at the open (recovery; assumed opening print)')}: "
                  + "; ".join(f"{k}: {', '.join(v)}" for k, v in at_open.items())]
    if final:
        by: dict[str, list[str]] = {}
        for (strat, sym), f in final.items():
            w = f["target"]
            by.setdefault(name(strat), []).append(
                f"{sym} {'flat' if abs(w) < 1e-6 else ('long' if w > 0 else 'short') + f' {abs(w):.0%}'} @{f['price']:.2f}")
        lines += ["", f"\U0001F9FE {bold('Booked at close (paper)')}: " + "; ".join(f"{k}: {', '.join(v)}" for k, v in by.items())]

    if broker:
        lines += ["", f"\U0001F3E6 {broker}"]
    return clean("\n".join(lines))
