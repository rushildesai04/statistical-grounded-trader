"""Text the owner once when a scheduled job fails, in plain English (no stack traces).

The message says which job, whether money/positions are affected, and a likely cause class (provider did
not respond vs internal error). Technical detail stays in the job log on the volume. At most one text
per job per ET day (marker files in reports/ops/alerts/), so a repeating failure cannot flood the phone.

Uses Twilio SMS when its secrets exist (twilio_account_sid / twilio_auth_token / twilio_from_number /
owner_phone, keychain or SGT_SECRET_*). Without them it says so on stderr and exits 0: the failure is
still recorded in the job log ("!!! exit N"), so nothing is hidden; alerting is simply not configured.

Usage:
    python scripts/ops_notify.py digest --log reports/ops/run.log
"""
from __future__ import annotations

import argparse
import asyncio
import re
import sys
from collections import deque
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from sgt.core.secrets import MissingSecretError
from sgt.signals_live.notify import TwilioSms

ET = ZoneInfo("America/New_York")
TAIL_LINES = 30
ALERTS = Path("reports/ops/alerts")
# job -> (what it is, what the failure means for money/positions). 2026-11-03: owner asked for no raw errors.
JOBS = {
    "megacap": ("megacap model update", "No new megacap trade is proposed until it runs again; open positions are unchanged."),
    "megacapext": ("extended megacap model update", "No new extended-set trade is proposed until it runs again; open positions are unchanged."),
    # 2026-12-03: a data check that fails the same way night after night is texted on its first night, every fifth
    # night, and nightly when a rebalance waits on it or next month's weights are near; the report shows it nightly.
    "etf": ("ETF research record update", "Nothing was traded. If this is the price check, tonight's report says "
                                          "which fund, since when and why; no new signal is written until it passes."),
    "etfbook": ("ETF book proposal", "No ETF change is proposed until it runs again; holdings are unchanged."),
    "rebalance": ("60/40 rebalance", "Reply STATUS before approving anything else."),
    "tom": ("turn-of-month check", "No turn-of-month trade is proposed until it runs again."),
    "digest": ("nightly digest", "Trades and positions are unaffected; only tonight's summary is missing."),
    "fadesettle": ("fade official results", "They are retried on the next run; positions are unaffected."),
    "borrow": ("borrow-fee snapshot", "Trades are unaffected; borrow details may be missing from trade texts."),
    "fadeforward": ("fade forward research record", "Nothing was traded; it catches up on the next run."),
    "borrowscan": ("stock-loan list scan", "Research record only; nothing was traded; it catches up on the next run."),
    "feedshadow": ("feed shadow comparison", "A measurement of the data feed only; nothing was traded and no book reads "
                                             "it. It can be run again for the same session."),
    "noiseforward": ("SPY / QQQ trend rule record", "Record only; nothing was traded; missed sessions are scored on the next run."),
    "fadechallengers": ("fade challenger shadow scoring", "Nothing was traded; it catches up on the next run."),
    "fadeexits": ("fade exit shadow scoring", "Nothing was traded; it catches up on the next run."),
    "fadehold": ("fade longer-hold shadow scoring", "Nothing was traded; it catches up on the next run."),
    "fadebrain": ("fade sizing-model shadow scoring", "Nothing was traded; it catches up on the next run."),
    "fadetod": ("fade time-of-day sizing shadow", "Nothing was traded; it catches up on the next run."),
    "fadeconfsize": ("fade confidence-sizing shadow", "Nothing was traded; it catches up on the next run."),
    "fadepricesize": ("fade price-sizing shadow", "Nothing was traded; it catches up on the next run."),
    "lock10shadow": ("LOCK-10 exit shadow record", "Record only; nothing was traded and no book reads it. It catches up "
                                                   "on the next run."),
    # 2026-12-02: said "may have no models; it retries tomorrow". What follows is the part that matters to the
    # owner: no model -> no 15:50 decision -> each model book closes what it holds; and the evening job retries too.
    "megacapretrain": ("monthly model training",
                       "With no model for the month the 15:50 run makes no decision, and a model book with no decision "
                       "closes what it holds at today's close. Training is tried again by the evening model job and "
                       "at 08:15 tomorrow."),
    # 2026-12-02: the old second sentence said "positions stay as they were". They do not: a book with no live
    # decision today closes what it holds at today's close (owner 2026-11-16), and texts that separately.
    # 2026-12-02 (second change that day): a book step that raises is now retried until the close, so "did not go
    # in" was too strong for a step of this job failing. What is left failing gets its own text with the names.
    "megacaplive": ("live model calls (15:50)", "A step of today's model run failed. A model book with no decision "
                                                "today closes what it holds at today's close; a valid decision whose "
                                                "book step fails is retried until the close, and a separate text "
                                                "names anything left undone."),
    "megacaphalf": ("half-day close of the model books (12:50)",
                    "On a half day the model books may still hold yesterday's calls; on a full day nothing is affected."),
    "lifecycle": ("post-close check of the model books",
                  "The check that every model book's holdings are backed by today's decision did not finish, or its "
                  "text did not go out. Tonight's report repeats the check."),
    "modelrecover": ("next-open recovery of the model books (09:20)",
                     "A model book held calls nobody renewed and the step that closes them at today's open did not "
                     "finish, or its text did not go out. If nothing was closed the book holds them until the 15:50 "
                     "run; tonight's report says which."),
    "execledger": ("execution model ledger",
                   "Today's trades were not re-priced at real quotes tonight; it tries again tomorrow. No trade is affected."),
    "execparallel": ("parallel average-price cleaning (a diagnostic beside the execution ledger)",
                     "The ledger and every registered figure are untouched. A comparison that could not be computed "
                     "tonight is tried again tomorrow."),
    "ssrlimit": ("sealed limit-order variant (a research measurement)",
                 "Nothing was traded and no book reads it. An event that could not be measured tonight is tried again "
                 "tomorrow; its figures stay sealed."),
    "analyst": ("AI trade analyst", "No lessons tonight; trading is unaffected. It retries tomorrow."),
    "fadevol": ("fade calm-skip / vol-sizing shadow", "Nothing was traded; it catches up on the next run."),
    # 2026-12-16: the forward record by exclusion flag (one read, at the forward record's decision point).
    "forwardsplit": ("forward record by exclusion flag (a research report, read once)",
                     "Nothing was traded and no book reads it. The read has been due for at least three nights and "
                     "could not be completed, or the job itself stopped; its log says which. It is tried again every "
                     "night. Nothing was read early and nothing was guessed."),
    "megacapoverlay": ("megacap timing-overlay shadow", "Nothing was traded; it catches up on the next run."),
    "preflight": ("pre-market health check", "The check itself failed; reply STATUS to confirm the books are running."),
    "weekly": ("Friday weekly review", "Trades and positions are unaffected; only the weekly text is missing."),
    "learning": ("learning scoreboard", "Nothing was traded; the scoreboard shows the previous night."),
    "charts": ("chart page refresh", "Trades are unaffected; the chart page shows the previous version."),
    "lab": ("replay lab page refresh", "Trades are unaffected; the lab page shows the previous version."),
    "books": ("books page refresh", "Trades are unaffected; the books page shows the previous version."),
    "desk": ("desk page refresh", "Trades are unaffected; the desk page shows the previous version."),
    "brokerlink": ("read-only broker link check", "Trades are unaffected: no book reads a broker. The links were not "
                   "verified or renewed in this run; the next run retries."),
    "schwabdata": ("Schwab market-data measurement", "Trades are unaffected: no book reads Schwab. This run's "
                   "measurement is missing; the next scheduled run tries again."),
    "summary": ("midnight day summary", "Trades and positions are unaffected; only tonight's summary is missing."),
    "pilotbook": ("real-money 60/40 / turn-of-month at Schwab",
                  "No real order went out in this run; the next run (5 min) retries. Exits held at Schwab are unaffected."),
}
_NETWORK = re.compile(r"HTTPError|HTTPStatusError|ConnectError|ConnectTimeout|ReadTimeout|TimeoutException|"
                      r"RemoteProtocolError|HTTP[ /]?(429|5\d\d)\b|Too Many Requests|Server Error|Service Unavailable|"
                      r"Temporary failure|Name or service not known", re.I)


_SAFETY = re.compile(r"refusing to trade|stale prices|fail(?:s|ed)? closed|differ from the approved plan", re.I)


def cause(log: Path | None) -> str:
    if not (log and log.exists()):
        return "the cause is in the job log"
    with log.open(errors="replace") as fh:
        tail = "\n".join(deque(fh, maxlen=TAIL_LINES))
    if _NETWORK.search(tail):
        return "a data or SMS provider did not respond (usually clears on the next run)"
    if _SAFETY.search(tail):
        return "a safety check stopped it (prices too old or a plan mismatch), so nothing was traded; it retries next run"
    return "an internal error (logged for a fix)"


_SWITCH = re.compile(r'^shutoff: \{.*"result": "(failed|unconfirmed)"', re.M)


def switch_note(log: Path | None) -> str | None:
    """'failed' or 'unconfirmed' when the feed recorder's nightly job ended because its switch-off after a breach
    was not made or not acknowledged (the ``shutoff:`` line of THIS run, after the last run header in the log)."""
    if not (log and log.exists()):
        return None
    with log.open(errors="replace") as fh:
        tail = "".join(deque(fh, maxlen=TAIL_LINES))
    m = _SWITCH.search(tail[max(tail.rfind("\n=== "), 0):])
    return m.group(1) if m else None


def build_message(job: str, log: Path | None, now: datetime | None = None) -> str:
    now = (now or datetime.now(ET)).astimezone(ET)
    how = switch_note(log) if job == "feedshadow" else None
    if how:                                     # owner 2026-11-27: an unconfirmed switch is never reported as a success
        return (f"[SGT] ⚠️ Feed recorder ({now:%a %H:%M} ET): its nightly check found a figure outside the tolerance and the "
                + ("switch-off could NOT be made: the recorder is still on." if how == "failed" else
                   "switch-off is UNCONFIRMED: the OFF file is in place but the running recorder did not acknowledge within 10 s.")
                + " Nothing was traded and no trading process was stopped. Details are in the midnight summary; the file is "
                  "reports/feed_shadow/OFF on the runner.")
    what, impact = JOBS.get(job, (f"scheduled job \"{job[:40]}\"", "Reply STATUS to check the books."))
    return (f"[SGT] Heads-up: the {what} did not finish ({now:%a %H:%M} ET): {cause(log)}. {impact} "
            "No action needed; text PAUSE if you want to stop all trading.")


def first_today(job: str, now: datetime | None = None, root: Path = ALERTS) -> bool:
    """True once per job per ET day (creates the marker); later failures that day are log-only."""
    now = (now or datetime.now(ET)).astimezone(ET)
    root.mkdir(parents=True, exist_ok=True)
    marker = root / f"{re.sub(r'[^a-z0-9_-]', '', job.lower())[:32] or 'job'}-{now:%Y%m%d}"
    try:
        marker.touch(exist_ok=False)
    except FileExistsError:
        return False
    return True


async def _send(text: str) -> None:
    sms = TwilioSms()
    try:
        await sms.send(text)
    finally:
        await sms._c.aclose()


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("job")
    ap.add_argument("--log", type=Path, default=None)
    args = ap.parse_args(argv)
    text = build_message(args.job, args.log)
    if not first_today(args.job):
        print(f"ops_notify: {args.job} already alerted today; not texting again")
        return 0
    try:
        asyncio.run(_send(text))
    except MissingSecretError:
        print("ops_notify: Twilio not configured; alert not sent: " + text, file=sys.stderr)
        return 0
    print("ops_notify: sent")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
