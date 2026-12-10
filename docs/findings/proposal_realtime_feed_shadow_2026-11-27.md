# Proposal: a real-time full-tape live feed, evaluated in shadow first (2026-11-27)

**Status: PROPOSAL for the paid stage. Nothing is bought, subscribed or switched. The no-cost Stage 0 recorder is
built (section 4), on the owner's authorization of the same day.** Owner 2026-11-27: "For paid data, I authorize
investigation and a concrete integration proposal, not spending or switching feeds yet." and "No purchase, new
subscription, live-feed switch, real orders, or sizing changes without separate authorization." The shadow comparison
in section 5 is written before any of its data exists and fixes what will be measured and what counts as passing.
It measures the feed. It contains no return, win-rate or profit measure, and nothing in it can decide a strategy.

Two statements this document does not make. It does not say a better feed improves returns: that is unknown. It
does not say the feed has no effect on live strategy outcomes because the nightly replay uses full-tape data: the
live book decides WHICH alerts become trades, at what reference price, and when a stop is seen, on the live feed,
and the nightly replay only scores the trades that resulted (section 2).

## 1. What was verified, and where

Read on 2026-11-27 from the vendor's own documentation. "Not stated" means the official pages read do not say it;
those items are open and are the owner's to confirm with the vendor in writing before paying (section 8).

| Item | Verified | Source |
|---|---|---|
| Plans | two: Basic and Algo Trader Plus | [About Market Data API](https://docs.alpaca.markets/docs/about-market-data-api) |
| Monthly cost | Basic free; **Algo Trader Plus $99 / month** | same page, pricing row |
| Real-time coverage | Basic: the IEX exchange only. Algo Trader Plus: all US stock exchanges | same page |
| Historical limit on Basic | the full tape is refused for the latest 15 minutes: "the `end` parameter must be at least 15 minutes old to query SIP data without a subscription" | [Market Data FAQ](https://docs.alpaca.markets/docs/market-data-faq) |
| "Latest" endpoints on the full tape | need the subscription: "All the latest endpoints (including the snapshot endpoint), require a subscription to be used with the SIP feed" | same page |
| Request limit | Basic 200 / min; Algo Trader Plus 10,000 / min | About Market Data API |
| Streaming symbols | Basic 30; Algo Trader Plus unlimited | same page |
| Streaming channels (stocks) | trades, quotes, minute bars, updated bars, daily bars, trading statuses (with halt reason), limit-up / limit-down bands, trade corrections and cancels | [Real-time Stock Data](https://docs.alpaca.markets/docs/real-time-stock-pricing-data) |
| Minute bars | "emitted right after each minute mark"; an "updated bar" follows after the half-minute mark when a late trade arrived | same page |
| A minute with no trade | has NO bar on any feed: a bar is emitted only when none of open, high, low, close, volume is 0 | Market Data FAQ |
| Streaming connections | "in many subscriptions (or without one) this limit is 1"; exceeding it returns code 406 "connection limit exceeded" | [Streaming Market Data](https://docs.alpaca.markets/docs/streaming-market-data) |
| Paper-only accounts | "As an Alpaca Paper Only Account holder, you are only entitled to receive and make use of IEX market data" (as returned by a search of the vendor's documentation; the page was not read in full) | [Paper Trading](https://docs.alpaca.markets/us/docs/paper-trading) |
| Paper keys under a subscribed owner | a staff reply on the vendor's forum says all of an owner's keys, paper or live, get the same data. A forum reply, about a year old, not documentation: treated as unconfirmed | [forum thread](https://forum.alpaca.markets/t/key-limitations-on-paper-trading-keys/17789) |
| Cancelling | terms: charges are made in advance, monthly or yearly, until cancelled; no refund is owed for the unused part of a paid term. As returned by a search; the document uses older plan names: treated as indicative | [Terms and Conditions](https://files.alpaca.markets/disclosures/library/TermsAndConditions.pdf) |

**Not stated on the pages read (open):** whether a paper-only login can buy the plan at all, and whether the paper
keys the runner uses carry the entitlement; any professional / non-professional declaration or exchange subscriber
agreement, and any price difference by status; any restriction on running from a cloud server or on showing the
data to anyone but the subscriber; the exact number of streaming connections on this plan; proration; whether the
quote channel is the national best bid and offer (the pages describe bid and ask fields and do not use that term);
which trade conditions are left out of bars; depth beyond the best bid and offer (none is described).

Two consequences that matter for the design:

1. **A missing candle does not disappear on the full tape.** A minute with no trade has no bar on the paid feed
   either. What changes is what a missing bar can mean, and only if completeness is verified: section 5, measure M2.
2. **The paper-key entitlement is the gating unknown.** The runner holds paper keys only. If the plan cannot be
   bought on a paper-only login, or does not reach paper keys, the cheapest path is closed and the comparison in
   section 3 changes.

## 2. What the live book reads today, and why the feed can change live outcomes

Every live decision reads the free single-exchange feed; the official record is built at night from the full tape.
At commit `e4dd9dc`:

| Live read (`scripts/fade_live.py`) | Line | Used for |
|---|---|---|
| `iex_quote` latest trade, and trades in a window | 157, 193 | the short's live price reads and its stale-print / halt guard |
| `iex_last` latest trade | 92 | the long's between-candle stop look |
| `iex_book` latest quote | 121 | what one exchange was offering when a long was booked (recorded, decides nothing) |
| `iex_context` snapshot | 265 | context on the alert |
| `live_bars` one-minute bars | 330 | every long setup, fill and exit, and the coverage rule |
| `scan_bars` | 497 | the scanner (paused) |
| `official_prints`, `official_bars` (full tape, 16 minutes late) | 359, 386 | the official-tape stop check of an open trade, late by construction (`SIP_LAG`) |

The nightly settle, the execution model and every registered calculation read the full tape after the fact and are
not touched by anything here.

Why the live feed can change outcomes, from findings already on file (not from this proposal):

- The long book replayed as the bot: the free feed "shows bases that are not there" (November: 12 of 31;
  `long_bot_replay_2026-11-19.md`, PLAYBOOK section 7). Those are trades the book took that a full-tape
  book would not have seen as setups.
- A stale single-exchange print set a live entry and its stop (FISN 2026-11-09), and a stock traded 981k shares on
  the tape in a minute the live feed showed nothing usable (POAS 2026-11-12) (PLAYBOOK section 5).
- A live stop is seen only when the feed prints through it; the official-tape check runs 16 minutes late.
- Since `long-live-entry-v2`, a long is not opened across a minute with no candle, and on a thin feed a late
  discovery usually has one (`long_over_record_only_2026-11-25.md` section 2b).

So the feed affects which alerts become trades, the reference they are booked at, and when exits are seen. The
direction and size of the effect on results are not known. The tested record of the long side is negative on the
full tape as well (same finding), so a correct feed is not evidence of an edge.

## 3. Options compared

| | Alpaca Algo Trader Plus | Massive Advanced (formerly Polygon.io) | Schwab Trader API streaming | TradingView |
|---|---|---|---|---|
| Real-time full tape | yes (official docs) | reported yes on the Advanced tier only; cheaper tiers 15 minutes late (third-party pages; not verified on the vendor's page) | reported yes for account holders (third-party pages) | not a data feed: alerts by webhook, no way to pull prices or create alerts by program |
| Monthly cost | $99 (verified) | reported $199 (not verified) | reported $0 (not verified) | a paid plan |
| Change to our code | same host, same endpoints, same keys; the `feed` value changes at the call sites in section 2. **Assumption checked against the code: holds for the request layer.** Not yet checked: response differences that matter (trade conditions, quote fields), see M1 | a new client, and a second vendor whose bars must be reconciled against the nightly record's vendor | auth and token code exist in the repo; the login must be renewed in a browser every 7 days (reported), so an unattended runner goes blind when it lapses | does not fit: symbols come from the alert channel during the day |
| Open before choosing | paper-key entitlement | | the weekly login | |

Alpaca is evaluated first, as the owner asked, because the nightly official record already comes from this vendor:
a shadow comparison against it has one fewer variable. If the paper-key entitlement fails, the fallback order is
Schwab streaming (the intended broker) and then Massive; each would need this proposal redone for it.

Massive serves indicator values (moving averages, MACD, RSI), not buy or sell signals; the book computes its own.

## 4. Stage 0: built, validated on delayed data, no spending

Owner 2026-11-27 (later the same day): "You are authorized to build the proposed no-cost Stage 0 recorder and
validate it on available delayed data, provided it is isolated from the baseline, uses existing access, and does not
interfere with production." Built in the same PR as this revision: `sgt.fast.feed_shadow` and
`scripts/feed_shadow.py`.

| | |
|---|---|
| What it records | at each look of the live long book: which one-minute candles its reader returned, when each was first held closed, and the look before that (so the delivery delay is an interval, not a guess) |
| How it stays out of the way | it looks only at frames the book already fetched (no request in session hours); the frame is handed back unchanged; a look is put on a bounded queue without waiting and dropped when full; its own thread and its own database file; off unless `SGT_FEED_SHADOW=1`; switches itself off after five failed writes in a row |
| Nightly job (21:40 ET) | asks the vendor for the FINISHED candles of the looked-at symbols on the free feed and on the full tape (free once 15 minutes old), classifies every watched minute, appends one line to `reports/feed_shadow/daily.jsonl` |
| Not covered, and not planned | the short book's price reader is not tapped. Owner 2026-11-27: "Do not add short-reader instrumentation unless it resolves a specific remaining question." None is named today, so none is added. Also: a candle delivered more than 12 minutes late is not seen; delay resolution is the book's 15 s pass |

**A missing live candle is one of three different things**, and the record now says which:

| Class | Meaning | Could a full-tape live feed have shown it? |
|---|---|---|
| no trade on the tape | neither finished record has a candle: a genuine no-trade minute, as far as those records show | no: nothing happened |
| tape only | the tape traded, the free feed's one exchange did not | **yes** |
| never held | the free feed's finished record has a candle the live reader was never given | not a coverage question: missing data on the free feed itself |

**Validation run (delayed data, 2026-11-25, one liquid and one thin symbol; an illustration of the method, not a
study).** The session's finished free-feed candles were replayed through a real recorder as if the book had looked
every 15 s, then compared with the finished full tape:

| Symbol | Regular-session minutes | Free feed had a candle | No free-feed candle | of which no trade on the tape | of which traded on the tape only |
|---|---|---|---|---|---|
| SPY | 390 | 390 | 0 | 0 | 0 |
| FCUV | 390 | 111 | 279 | 146 | **133** |

On that one thin stock-day, 133 of the 279 minutes with no free-feed candle traded on the tape. That is the size of
what a single-exchange feed cannot see there; it is one symbol on one day and says nothing about how typical it is.
The recorder on the runner will say that for every symbol the book looks at, with real delivery times.

### 4a. The check after the recorder is deployed, fixed before it has run on the runner (2026-11-27)

Owner 2026-11-27: "verify recorder isolation, output integrity, and measured overhead. Avoid promising literally
unchanged timing; report the observed difference against the predefined tolerance."

The long book already writes down its own cadence (`loop_gaps.jsonl`, loop "long book": every 10 minutes the number
of passes, how many started within 1.1 x the intended 15 s, and the longest single pass, to 0.1 s; a late pass gets
its own line). No instrumentation is added for this check. Baseline read on 2026-11-27 before the deploy, regular
hours, all the days the record holds:

| Day | Passes | Started within 1.1 x 15 s | Late passes | Longest pass per 10 minutes: 90th percentile / maximum |
|---|---|---|---|---|
| 2026-11-24 (full session) | 1,521 | 100.0% | 0 | 0.1 s / 0.3 s |
| 2026-11-25 (full session) | 1,482 | 100.0% | 0 | 0.1 s / 0.4 s |
| 2026-11-26 (market closed) | 1,560 | 100.0% | 0 | 0.0 s / 0.2 s |
| 2026-11-27 (early close) | 1,360 | 100.0% | 0 | 0.0 s / 0.1 s |

Compared: the first full session with the recorder on, regular hours, against the two full sessions above.

| Check | Measured from | Tolerance |
|---|---|---|
| Isolation | the recorder's file is `reports/feed_shadow/shadow.db` and nothing else; the operations database gains no table and no row from it; with the switch off the book's reader is the same function object as before (tested) | exact |
| Output integrity | the recorder's health rows: looks offered, written, dropped, write failures; every written candle readable back; the nightly `feedshadow` line present with its class counts adding to the minutes watched | dropped 0, write failures 0, the recorder not switched off by itself, counts add up |
| Cadence | share of passes started within 1.1 x 15 s; late passes | at least 99.5%; 0 late |
| Pass duration | longest pass per 10 minutes, 90th percentile and maximum over the session | not more than 0.1 s (the record's resolution) above the worse baseline session: 0.2 s and 0.5 s |

**Who makes the comparison, and how the result reaches the owner.** The nightly `feedshadow` job itself (21:40 ET,
`scripts/feed_shadow.py`): the session's line in `reports/feed_shadow/daily.jsonl` carries `pace` (the figures of
the cadence and pass-duration rows, read from `loop_gaps.jsonl` for the same window as the baseline: rows stamped
from 09:40 ET to the close), `integrity` (the output-integrity row), the tolerance it was held against, and
`report`: one line with the timing verdict, the integrity verdict, each figure beside its limit, and a failed
figure by name. The midnight summary text (00:05 ET, `sgt.ops.summary`) carries that line for the session, so the
result is delivered without anybody reading a file; where the job wrote no line the text says "not measured",
never nothing. The four numbers are constants in the script, pinned by a test.

Three answers, never two: **inside**, **outside** (by name), **not measured**. Not measured, each said in words:
no cadence row in the window; a record that cannot be read; a stretch of the window of 20 minutes or more without
a row (the book writes one every 10 minutes: a row is missing, after a restart or when the record is full); a line
that cannot be read and may belong to the window; no look recorded, so the class counts cannot be added up. On a
record that is not whole a figure outside its limit stays outside (what was seen was seen) and a figure inside is
not measured. The 20 minutes is twice the record's own row interval: a rule for a whole record, fixed with the four
numbers before the first session was read, and not a tolerance. A session that is not a full session is labelled
and is not the comparison session.

**A confirmed breach switches the recorder off, by the job itself** (owner 2026-11-27, evening: "On a confirmed
tolerance breach, atomically create the recorder's OFF file"; this replaces "at the next guarded deploy window" in
the table below, which needed a person). Confirmed means a check that is outside; "not measured" alone never
switches, and an outside figure counts even when another figure is not measured. It applies to every session's
check, a full one or an early close. What the job does, in this order: keeps the evidence (the session's line and
the long book's raw cadence rows of the window, `reports/feed_shadow/evidence/<session>.json`, never written
over); creates `reports/feed_shadow/OFF` whole or not at all and never over an existing file (a temporary file
linked into place), with the session, each failed figure, what was observed and its limit; waits up to 10 seconds
for the running recorder to acknowledge (its own database says it is off). The recorder's watchdog sees the file
within 2 seconds and ends the recorder's two threads. Nothing else is touched: no restart, no process stopped or
signalled, no book, size, flag or registered figure; every database is opened read-only by this job.

**No acknowledgment is not success** (owner 2026-11-27, night). A file that is in place while the recorder has not
said it is off within 10 seconds is reported as **SHUTOFF UNCONFIRMED**: the recorder cannot start again while the
file exists, and whether it still records in the running process is not known. Like a file that could not be made
(**SHUTOFF FAILED, THE RECORDER IS STILL ON**), it ends the job with a failure, which the runner texts at once
through its existing job-failure text (worded for this case) and the next digest lists; the summary text carries
it too. No trading process is stopped for either.

**Retries are bounded, and a made file is never made twice.** The file is tried 3 times in one run, 2 seconds
apart. A switch still failed or unconfirmed is taken up again by the following scheduled runs, 5 runs in all, each
said in that night's line ("Switch still open from session ..."); the fifth says that no further automatic retry
follows. A failed switch is retried by making the file. An unconfirmed one is only looked at again: if the file is
still there the recorder is asked once more; if a person has removed it, that is the owner's decision to put the
recorder back on, it stands, and nothing is done.

What it never does: it never removes the file and nothing puts the recorder back on but a person (remove the file,
then the next guarded deploy; `docs/runbooks/intraday_operations.md`). A switch that succeeded is made once per
session: a second run of the same session's check (a closed weekday, a run by hand) does not make it again, and a
run for a named session reports and never switches. A recorder that already says it is off is left as it is and
no file is made.

The summary text says what happened, before the other figures: the failed figure, the observed value, the limit,
and one of: switched off and confirmed after N seconds; file was already there and the recorder confirms it is
off; already off; SHUTOFF UNCONFIRMED; SHUTOFF FAILED with the error and the number of tries.
Whenever the OFF file exists the summary line says so, whatever else it says. The isolation row is checked once
after the deploy, by hand.

**The cadence record this check reads** (`sgt.ops.own_thread`, changed 2026-11-27). It was one file that stopped
taking rows for good at 1 MB: 194 KB after four days, about 48 KB a day, so full around 2026-12-14, after which
this check would have said "not measured" every night. It is now one file per UTC day,
`reports/ops/loop_gaps.<day>.jsonl`; a session's regular hours lie inside one UTC day all year, so no evaluation
window is split and no day's file is cut while its session runs. The old file is read (the day of the change has
rows in both) and never written or removed. Bounds: late-pass rows stop at 1 MB for the day and the 10-minute
interval rows, which this check needs, at 2 MB; both stops are said in the nightly health line, and at the first
stop this check says "late passes: not measured" instead of "0", and at the second every figure that would have
been inside is "not measured": a size stop never produces a pass. Day files older than 60 days are removed by the
nightly health line's own process (never by a thread of a book), and the line says how many. A day that is an
exchange session and has no line of this check is never removed, whatever its age, and the line says how many are
kept for that reason (so the bound below holds only while the check runs; where it has never written a line it is
not in use and no day waits for it). Only files named exactly like a day file in that one folder are ever listed:
the recorder's lines and database, the `OFF` file, the evidence kept for a breach and the research data are in
other folders and cannot be reached by it. At most 61 day files: about 3 MB as measured, 122 MB if every day
reached both stops. The evidence of a breach is kept outside this retention. A write is one `stat` and one append of one line, with no lock, no sync and no read of the file.

**What this comparison can and cannot carry.** The baseline is two full sessions. The record resolves 0.1 s and
keeps one figure per 10 minutes (the longest pass), not a distribution: a cost under 0.1 s a pass cannot be seen in
it, and one session inside the tolerance is not evidence of no effect on a busier day. A pass does more work on a
day with more longs watched, so that count is reported beside the figures. The cadence and duration tolerances are
**provisional** for those reasons. They are also **frozen**: written here before the recorder had run on the
runner, and not tightened or loosened after its results are seen. A figure outside them is reported as outside,
with the figure; a figure inside them is reported with the limits above, not as proof.

**Two different failures, two different responses** (owner 2026-11-27: "Distinguish an ordinary
performance-tolerance breach from active interference with trading tasks").

| | Ordinary breach of the tolerance above | Active interference with the books |
|---|---|---|
| What it is | a session's cadence or pass-duration figure outside the table, judged after the session from the book's own record | the recorder demonstrably in the book's way or exhausting a resource while the books run |
| How it is seen | the nightly read of the long book's cadence record | by the recorder itself, at once: 3 offers within 10 minutes that each took over 250 ms in the book's thread; 500 looks dropped within 10 minutes (its writer cannot keep up); 5 failed writes in a row; its database over 400 MB; under 500 MB free on its volume (the runner's volume is 5.2 GB with 2.7 GB free on 2026-11-27); its watchdog unable to look. Or by a person: late-pass lines of the long book, a full volume |
| Response | the nightly job creates the `OFF` file itself when its check finds a figure outside (owner 2026-11-27, evening; it was: switched off at the next guarded deploy window); the cause is looked at before a person puts it back on | **off at once, with no restart and nothing done to the books**: the recorder switches itself off (two assignments in memory; from then on a look costs one attribute read), or a person creates the file `reports/feed_shadow/OFF` on the runner and its watchdog switches it off within 2 seconds |
| What stays running | everything | everything: the listener, both books, their threads and their open positions are not restarted, paused or touched. Only the recorder's two threads end |
| Coming back | a person removes the `OFF` file; then the next guarded deploy | the `OFF` file (written by the recorder with its reason when it switched itself off) keeps it off across restarts until a person removes it; then the next guarded deploy |

The trips in the second column are safety limits, not the performance tolerance: they exist to end interference
within seconds and are deliberately far outside normal operation (the busiest baseline pass took 0.4 s in total).
They are covered by tests: the switch on a running recorder, a restart with the file present, slow offers, a writer
that cannot keep up, each resource budget, and the nightly line saying that the recorder is off and why. What is
NOT covered by any automatic trip: a cost below those limits that still matters. That is what the after-the-session
comparison above is for, with its stated resolution.

The switch has been exercised in tests only. A drill on the runner (create the file outside session hours, time
the switch-off, confirm the listener's process did not restart) would leave the recorder off until the next guarded
deploy; it is run only on the owner's word.

## 5. The shadow comparison (`feed-shadow-sip-v1`), fixed before any data

**What runs in the paid stage.** The Stage 0 recorder, plus a second reader: at each look, off the book's thread
and with its own timeout, the same request on the full tape, and at each decision the full tape's latest trade and
quote. Written to the recorder's own file. No book, text, total or registered figure reads it.

**Isolation rules.** As Stage 0 (bounded queue, own thread, own database, own switch, no wait in the book's
thread), plus: setups, fills and exits are recomputed on the shadow frames with the book's own pure functions
(`live_setups`, `fills`, `already_over`, `coverage`), so "would the book have decided differently" is answered by
the same code and not a copy.

**Length.** 10 full sessions from the first full session after it is switched on (exchange calendar; an early-close
session counts and is labelled). If fewer than 40 traded alerts (both books together) were compared it is extended
one session at a time to at most 20. No measure is read before the last session ends, except the health counters
(M9, M10), which exist to stop a faulty run.

**What the criteria rest on, and which of them are provisional.** Owner 2026-11-27: "Keep the paid-feed criteria
provisional where unsupported. Do not assume a linear cost from the one-minute-delay result to a 20-second delay."
and "Distinguish feed quality from market capacity." Each criterion below carries one of three labels:

- **structural**: follows from how the books work, not from an estimate (a polling book cannot see anything faster
  than its pass: 15 s long, about 10 s short; an entitlement either answers or does not);
- **measured**: rests on a figure already on file, used only for what it measured;
- **provisional**: a working threshold with no measurement behind the number. It is fixed before the paid stage
  from Stage 0's own figures, or stays report-only if Stage 0 cannot support one.

What is on file, and what it does and does not say:

- The same long buy made ONE MINUTE later did 0.46 points worse per trade on the 403 training base-break trades
  (-0.67% against -0.24%; `long_entry_timing_2026-11-20.md`). That is a measurement at one minute. **It says
  nothing about 5, 20 or 30 seconds: no cost is interpolated from it here**, and the first version of this section,
  which spread it evenly over the minute, is withdrawn. What it does support: delay in the entry is not free, so
  candle latency is measured rather than assumed harmless. The 20 s figure of the first draft is withdrawn for the
  same reason it was unsupported, not because 5 s is known to be right.
- The base break is bought at its candle's close only when the break is seen less than 60 s after that close, and
  the short is taken only inside its registered entry minute. A candle or quote that arrives after those windows
  loses the entry outright. That is structural.
- On the tape, stop fills slipped 0.82% and 1.44% on average in the two samples (median about 0.35%;
  `prereg_fade_stop_slippage_2026-11-09`), and the one stop timed end to end (FCUV 2026-11-25) was seen 7.2 s
  after the tape's first print through it. Neither figure gives a cost per second of late detection.

| | Measure | How it is computed | Criterion (proposed; fixed once accepted) |
|---|---|---|---|
| M1 | Entitlement and shape | a full-tape latest-trade, latest-quote and bars request from the runner with the paper keys at every pre-open check; fields present and typed as the parser expects | every probe answers 200 with the expected fields. One refusal for entitlement fails the trial |
| M2 | Candle delivery | seconds from a minute's end to the first look that holds its closed candle, as an interval (the look before proves a lower bound) | **structural:** at least 99.5% held within one pass (15 s) of the minute's end, so a closed candle is acted on at the first pass after it or the one after. **provisional:** a tighter bound (a working figure of 5 s at 95%) is NOT a pass/fail line until Stage 0 shows what the free feed delivers and how the entry windows above are actually being missed; until then it is reported |
| M3 | Completeness: missing data against no-trade minutes | each watched minute with no live full-tape candle, classified from the next day's finished candles AND the tape's own trade prints for that minute: (a) no print, no finished candle: verified no-trade; (b) prints that form no candle under the vendor's rules: listed with their trade conditions; (c) a finished candle or eligible prints exist: missing data | class (c) at most 0.5% of watched traded minutes, every case listed. Only if this passes can a missing full-tape candle be treated as resolved by the coverage rule, and that remains the owner's decision |
| M4 | Discrepancies between records | every minute where the live full-tape candle, the next-day finished candle, and the tape's prints disagree (existence or range). Each is adjudicated from the prints with their conditions, and counted as: live wrong, finished record wrong, or rule difference (late print, correction, condition excluded from candles) | report with the adjudication. The nightly replay is NOT assumed correct: a "finished record wrong" count above zero is reported against the registered replay's inputs, separately, and corrects nothing by itself |
| M5 | Setup agreement | for each alert: the setup, fill minute and exit the book's functions give on each feed's frame at the same look, and each against the nightly replay; disagreements traced to their minute and adjudicated as in M4 | the full-tape frame agrees with the adjudicated record on setup kind, fill minute and exit reason in at least 95% of compared alerts, AND in more of them than the free-feed frame does (paired, same alerts). If not, a switch is not supported by this trial |
| M6 | Stop-detection delay | for each open paper trade whose stop the tape traded through: seconds from the tape's FIRST PRINT at or through the stop (trade prints, not candles) to the first look whose data showed it, per feed | **structural:** on the full tape, at least 95% within one pass plus 2 s (17 s long book, 12 s short book): a book that polls cannot do better, so anything worse is a feed or transport fault. **provisional:** "none later than 60 s". The free feed's figures are reported beside it. No cost per second of late detection is claimed |
| M7 | Quote freshness and stale data | at each entry decision: age of the latest full-tape trade and quote, and whether both sides are present. A decision is "stale" when the quote is older than 2 s although the tape printed in the last 10 s, or when no trade printed in the last 90 s without a halt status | **provisional:** the 2 s, 10 s and 99% figures are working definitions of "stale" with no measurement behind them; they are fixed from the trial's own first sessions before the rest is read, or the measure stays a report. **structural:** every decision is labelled fresh or stale by a stated rule, every stale case is listed with what the trading-status channel said, and a switch would refuse an entry on stale data instead of guessing |
| M8 | Market capacity at the decision (NOT a feed criterion) | at each entry decision: the displayed size on the side the order would take, against the order's shares at today's paper size and at full size; the spread | **no pass/fail for the feed.** Too little displayed size is a fact about the market at that moment: it can invalidate an ORDER (that size could not have been taken at that quote) and it never makes the feed defective. Reported per decision as: quote present and fresh (a feed property, judged under M7) and, separately, size against the order (a capacity property, an input to the size plan and to the execution model). Depth beyond the best bid and offer is not offered on the pages read and is reported as absent |
| M9 | Failures and recovery | requests by outcome (ok, timeout, 429, 5xx, 403) per feed; longest run of failed looks; looks dropped by the queue. One forced test before the trial: an invalid feed value must raise the alarm of section 7 within two passes and must not fall back | no run of failed looks longer than two passes without the alarm having fired; the forced test passes |
| M10 | Resource use | requests per minute at the busiest minute against the plan's limit; the book's pass duration with the second reader on against the sessions before; operations-database lock waits | peak requests under 25% of the plan's limit; the book's pass duration at the 95th percentile not more than 10% above the sessions before; no new lock wait attributed to the recorder |

**What a passed trial establishes, and what it leaves unproven.**

| Established | Not established |
|---|---|
| the paper keys reach the full tape from the runner, every session | that any book has positive expectancy on it |
| how fast and how completely the full tape's candles arrive, and by which transport | how results change after a switch (that needs the switch, its own versioned record, and time) |
| how often the free feed showed the book a setup, a fill or a stop that the adjudicated record does not have, and the reverse | that the differences help rather than hurt |
| whether a missing full-tape candle can be told from a no-trade minute | what a real order would have filled at (no feed shows a fill) |
| whether displayed size covers the orders the books send | borrow, locate cost, or any constraint outside market data |

**The purchase decision, stated before any spending.** Total cost of the trial as designed: one month, $99. The
cancel-or-continue point is the trial report: any failed STRUCTURAL criterion among M1, M2, M3, M5, M6 means cancel before the
second charge unless a specific, cheap remedy is named in the report. Provisional thresholds decide nothing until
they have been fixed as described above; M8 never decides the purchase. A pass is a reason to consider a switch, not
to make one. Today the economic case for paying is weak, and section 4 of `economic_assessment_2026-11-27.md` says
why: neither alert book has a demonstrated executable edge, and a feed cannot supply one. The recommendation there
is to run Stage 0 (free), resolve the short book's borrow question first, and buy the month only if a book is still
a candidate afterwards.

## 6. What a later switch would change, and what it must not

A switch is a separate authorization after the trial. It would be a versioned change to the LIVE PAPER path only.

| | Under a switch |
|---|---|
| Registered replay, nightly settle, execution model, their ledgers | unchanged: they already read the full tape after the fact |
| Registered cohort (trades from 2026-11-23), its criteria and its primary calculation | unchanged; one cohort across engineering versions, not restarted, nothing excluded |
| Provenance | every alert-book row made after the switch carries the live feed and its version (`live_feed = sip-v1`; rows before it are read as `iex-v0` and are not rewritten). Reports that split by feed version are diagnostic only |
| Historical records | untouched. No row is recomputed on the new feed |
| Live paper eligibility | changes, and each change is named in the switch's own document before it is made: which setups form (the frames differ), the short's stale-print and halt guard (its 90 s rule was set on single-exchange prints), the long's coverage rule (only if M3 passed may a missing full-tape minute be treated as resolved, and that is the owner's decision, not automatic), the between-candle stop look, the booking-time quote |
| Rules whose constants were tuned on the free feed | listed and re-decided one by one in that document; none is carried over silently and none is changed silently |
| Monitoring | the pre-open check proves the entitlement each session (M1's probe); the nightly report states the live feed in one line; the watchdog treats "feed unavailable" as its own alarm, separate from "listener down" |
| Official-tape stop check (16 minutes late today) | would no longer need to wait; that is a behaviour change to exits and is named in the switch document, not assumed |

## 7. Rollback, and no silent fallback to the free feed

- **One setting.** The live feed is one value read at start (`iex` or `sip`), printed in the start-up log, written
  on every row, and stated in the nightly report. The scattered literals of section 2 are replaced by that value in
  the switch PR (not before).
- **Entries fail closed.** If the configured feed is `sip` and a request is refused or fails, the book does not ask
  the free feed instead. The look is recorded as feed unavailable, no new paper trade is opened on it, and the
  owner gets one alarm text (rate-limited). An entry on a silently substituted feed is the failure this rule exists
  to prevent.
- **Open paper positions when the feed fails (owner 2026-11-27: "explicitly mark the position unmonitored and its
  outcome uncertain. No silent fallback or claim of protection.").** From the first failed pass the row is marked
  UNMONITORED with the time it began; no exit check runs and none is simulated; the owner is texted once. No other
  feed is read in its place. When the feed answers again the checks resume and the row records how long it was
  blind. For any trade that was unmonitored at any point, the live estimate is labelled OUTCOME UNCERTAIN: it is
  not a stop, not a result, and is shown as such in the texts and the nightly report. The registered replay scores
  the trade at night from the official record, as it does every trade; that is a measurement after the fact and
  protects nothing.

  Two alternatives are recorded so the choice is visible, not recommended: reading the free feed for a blind
  position (mixes feeds inside one trade and is a fallback, which the owner has ruled out as an automatic
  behaviour), and closing the position when blind (books a price nobody could have traded at).

  Nothing here is protection. A stop in these books is a trigger evaluated by the runner; when the runner is blind
  the trigger does not exist. A resting stop order at a broker is also a trigger, filled at whatever the market
  gives, and is a real-money design question outside this proposal.
- **Rollback.** Set the value back to `iex` and restart inside a deploy window with no alert trade open. Rows made
  after the rollback carry `iex-v0` again. Nothing is deleted. The subscription can be cancelled independently;
  the terms read say no refund is owed for the rest of a paid month.
- **A test in the gate** fails if any live read names a feed literal instead of the setting.

## 8. Owner setup steps, in order (nothing here is done by the bot)

| # | Step | Costs money |
|---|---|---|
| 1 | In the Alpaca dashboard, see whether the login is paper-only or has a live brokerage account | no |
| 2 | Ask Alpaca support in writing (answers are kept with this document): (a) can this login buy Algo Trader Plus; (b) do the PAPER API keys already on the runner get the full-tape entitlement; (c) is a professional / non-professional declaration or an exchange agreement required, and does it change the price; (d) may the data be used by a program on a cloud server, and shown on a private page only the subscriber opens; (e) how many streaming connections; (f) billing date, proration, how to cancel | no |
| 3 | Accept or change the criteria of section 5 | no |
| 4 | Nothing to do: Stage 0 is built and runs on free data from its deploy. Its nightly line is read for at least 5 sessions before step 5 is considered | no |
| 5 | Only then, and only on your word: Plans and Features, Market Data, upgrade to Algo Trader Plus | **$99 / month** from that day |
| 6 | Tell me the date. The next pre-open check runs the M1 probe from the runner. No key is changed or pasted anywhere | no |
| 7 | Stage 1 runs for 10 to 20 sessions; then one report, measures against criteria | within the paid month if started promptly (about 21 sessions a month) |
| 8 | Decide: switch (its own document and PR), extend, or cancel | cancel stops later charges |

Minimum spend to complete the trial as designed: one month, $99. Standing rule unchanged: no new spending without
the owner's word.

## 9. What this proposal does not authorize

No purchase, subscription, feed switch, real order, size change, new entry or exit rule, or change to any
registered calculation, cohort, frozen review or the H1 seal. Fade size stays 25%. Both alert books stay paper.

## 10. Amendment of 2026-12-04, written before any paid data exists

Owner 2026-12-04: "Reconcile the trial definition before activation ... Preserve already-fixed criteria, and explain
any necessary amendment before examining trial results." No full-tape record of the trial exists; the entitlement
has not been bought. Sections 5 to 8 stand. Four things change or are added, each with its reason.

1. **The capture is a separate process, not a second reader inside the listener** (`feed-trial-capture-v1`,
   `sgt.fast.feed_trial`). Reason: section 5 builds on the Stage 0 recorder, which taps the long book's reader and
   has been switched off by the owner; it stays off. A separate process makes its own requests, opens the
   operations database read-only and cannot run in a book's thread. Consequences for the measures, stated now:
   M2 (candle delivery) is measured at the capture's own passes, every 15 s, which is the long book's cadence but
   not its instants: it is reported as "a reader at the book's cadence", never as "the book's reader". M5 is
   unchanged in method (the book's own pure functions on the captured frames). M10's "the book's pass duration
   with the second reader on" becomes: the book's own cadence record on trial sessions against the sessions before,
   plus the capture's requests per minute. The isolation rules of section 5 that concern a queue and a thread no
   longer apply; the capture's own are in its module.
2. **One measure is added: M11, the short book's entry step.** Reason: section 5 measures the long book's candles
   and both books' stops and quotes, and has no line for the finding of 2026-12-04 (seven of 23 stock-days that
   reached the short's entry step were not decided because the one-exchange feed had no print while the registered
   replay entered). M11: for each alert that reaches the entry step, (a) whether a full-tape trade whose own time
   stamp is inside the registered entry minute was RECEIVED by the capture before that minute ended, and (b) where
   the tape did not trade in that minute, whether its first trade within five minutes was received within one pass
   of its own time stamp. Criterion: reported with counts; **structural** only in this sense: a print stamped
   more than one pass before the minute's end and not received before it is a feed or transport fault and is
   listed. M11 counts eligibility that becomes decidable. It says nothing about what such entries make.
3. **Three stages are named and kept apart**: entitlement and integration (the first session: M1, the forced
   invalid-feed test of M9, well-formed records); operational reliability (the ten to twenty sessions of section
   5, unchanged); the switch decision (section 6, unchanged). The first stage can only stop the trial early; it
   passes nothing.
4. **What the sample can support is stated before it is read.** Measures taken per look rest on thousands of looks
   and support the percentiles their criteria name. Measures taken per alert do not: about 40 entry steps and about
   10 stop crossings in ten sessions. With no failure in n events the failure rate is bounded at about 3/n at 95%
   confidence (40 events: 7.5%; 10 events: 26%). M6's "at least 95% within one pass plus 2 s" and M11 are therefore
   reported with their counts and that bound, and are called "not demonstrated" where the sample cannot carry the
   criterion. The criterion's number is not changed to fit the sample, and a small clean sample is not a pass.

Withdrawn the same day: the "20 consecutive alerts" and "within 5 seconds" lines proposed on 2026-12-02 in
`locate_feasibility_2026-12-02.md`, which duplicated this proposal without reconciling with it.

## 11. Amendment of 2026-12-10: the live readers follow one setting; what activation still needs

Owner 2026-12-10: "Make the paid-data activation path ready end to end. Confirm which consumers must change: long
quotes, short trade detection, candles, and stop monitoring. Buying an entitlement alone does not fix readers still
requesting IEX." And: keep the offer-based long eligibility for now, "prioritize the real-time consolidated-data
trial", no purchase authorized.

Section 7 said the scattered feed literals would be replaced by one setting "in the switch PR (not before)". That
part is now done ahead of the switch, on the owner's word. Everything else in sections 5 to 8 and 10 stands: the
trial is still a capture beside the live path, and the switch is still a separate authorization with its own
document.

### 11.1 Where things stand (measured on the runner, 2026-12-10 00:17 ET, read-only)

`scripts/entitlement_check.py`: stock full tape NOT served to the keys in use (latest quote, latest trade, bars
under 15 minutes old: HTTP 403). `scripts/feed_trial.py check`: "full tape NOT served"; state inactive; no ON file.
Nothing has been bought.

### 11.2 The consumers, one by one

All in `scripts/fade_live.py`. Since this amendment each requests `sgt.fast.live_feed.feed()` (environment variable
`SGT_LIVE_FEED`, default `iex`), and a test in the gate fails if one names a feed literal again
(`tests/fast/test_live_feed.py`). With the default the requests and the recorded wording are unchanged.

| Consumer (owner's list) | Reader | Request | Decides | Follows the setting |
|---|---|---|---|---|
| Short trade detection and price | `iex_quote` | latest trade | the short's entry print inside its registered minute, the stale-print / halt guard, the cover price | yes |
| Short: earlier trading | `iex_quote.traded_between` | trades in a window | "substitute" against "unknown" for a late entry | yes |
| Short and long: stop monitoring | `iex_quote` (short), `iex_last` (long, between candles), `live_bars` (long, closed candles) | latest trade, one-minute bars | when a live paper stop is seen | yes |
| Candles | `live_bars` | one-minute bars | every long setup, fill and exit; the halt guard's range | yes |
| Long quotes | `iex_book` | latest quote | the long's offer price, size and the offer check | yes |
| Text context | `iex_context` | snapshot | wording of a text only | yes |
| Scanner (paused) | `scan_bars` | one-minute bars, many symbols | nothing while paused | yes |
| Pre-open check | `preflight.spy_trade_time` | latest trade | "market data is not responding" | yes |

Not changed, on purpose: the after-the-fact readers (`official_prints`, `official_bars`, the settle, the replays,
the execution model, `offer_official`) name the official tape themselves; `ai_bars` (charts for the written
review) reads the official tape first and the free feed for the last minutes, and decides nothing.

Outside the alert books, also on the free feed and NOT part of this setting: the daily models' 15:50 decision
(`megacap_forward.py`, one-minute bars to 15:49), the turn-of-month and rebalance price reads, the options
recorder's stock quote. Each would need its own decision; none is touched.

### 11.3 What the setting does and refuses

- One value per process, read at the listener's start and written to its log ("live feed for the alert books").
- `sip` is refused while `live_feed.SWITCH_AUTHORIZED` is False: the listener does not start and the pre-open check
  texts "market data is not responding (LiveFeedError)". No reader asks another feed instead. The constant is
  flipped only in the switch's own change.
- A reader requests the configured feed or nothing: there is no code path from one feed to the other.

### 11.4 What a switch still needs after the entitlement (engineering, none of it waits on the owner)

| Item | Why it is not done by the setting alone | State |
|---|---|---|
| Trial evaluator: one report computing M1 to M11 from the capture's records | the capture (`feed_trial`) records; nothing read its files into the measures of section 5 | **built** 2026-12-10 (section 12.1) |
| Row provenance (`live_feed` on every alert-book row) | section 6 | **built** 2026-12-10 (section 12.2) |
| Entries fail closed with one alarm; open positions marked UNMONITORED when the feed fails | section 7 (owner 2026-11-27) | **built** 2026-12-10 (section 12.3), on the feed read today as well |
| The nightly report states the live feed in one line; the pre-open check proves the entitlement each session | section 6 | **built** 2026-12-10: the nightly line (`feed_health.report_line`), and the pre-open check requests the configured feed |
| Rules whose constants were set on the one-exchange feed, re-decided one by one in the switch document | section 6 | reviewed 2026-12-10 (section 12.5); none changed |

Rules to re-decide in the switch document (each is the owner's decision, none is carried over or changed silently):

1. The short's stale-print rule (90 s) and halt guard: set on single-exchange prints (RAYA, SNT 2026-11-06).
2. The registered-minute rule's evidence (`live-entry-v2`): on the full tape "no trade in the minute" becomes
   knowable, which the rule was written not to assume.
3. The long's base-width cap (4% "on the free feed") and every setup formed from candles: the frames differ.
4. The long's offer check: quote age (60 s interim), displayed size (national best against one exchange).
5. The between-candle stop look and the missing-candle rule (M3).
6. The official-tape stop check 16 minutes late: redundant on a live full tape; removing it changes exits.
7. Whether the vendor's latest trade on the consolidated feed moves on odd lots (`[VERIFY]` on the first trial
   session; `entry_eligibility_2026-11-25.md`, section 7).
8. The request budget: 12 symbols a pass in the capture; the plan's rate limit is read from the vendor's answer.

### 11.5 The path in order

| # | Step | Who | State |
|---|---|---|---|
| 1 | Written answers to the four questions (`vendor_message_a_stock_data.txt`) | owner sends | **the one open action** |
| 2 | Decide to subscribe ($99 a month on the plans page; other fees per the answer) | owner | needs step 1; no purchase is authorized |
| 3 | `feed_trial.py check` and `entitlement_check.py` say "served" | bot, read-only | ready |
| 4 | Create `reports/feed_trial/ON` | on the owner's word | ready; the capture then runs each session from 09:25 ET |
| 5 | Ten to twenty sessions, one report against the fixed criteria | bot | capture ready; evaluator not built (11.4) |
| 6 | Switch: its own document, the owner's authorization, `SWITCH_AUTHORIZED`, `SGT_LIVE_FEED=sip` | owner decides | readers ready; items of 11.4 first |

## 12. Second amendment of 2026-12-10: the engineering that does not need the account, finished

Owner 2026-12-10: "Finish the remaining consolidated-data engineering now. Do not leave it behind an account-access
blocker." The trial capture stays inactive (no ON file); nothing is bought; no reader is switched.

### 12.1 The trial evaluator (`sgt.fast.feed_trial_eval`, `feed-trial-eval-v1`)

`python scripts/feed_trial_eval.py report` reads the capture's files and prints each measure with a status. The
criteria of section 5 and of the amendment's M11 are constants in the module, pinned by a test; no parameter moves
one, and none is derived from the records being read.

| The owner's point | How it is handled |
|---|---|
| Missing observations | counted per measure and named: a minute nobody watched, a look whose request failed, an official record that could not be read. A measure whose input was not supplied is "not computable", with the input named. Never a pass, never a zero |
| Insufficient samples | a per-alert measure with no failure in n events bounds the failure rate at about 3 / n; it is "not demonstrated" while that bound is above what its criterion allows (M5, M6 need 60 clean events to demonstrate 95%). The criterion's number is never moved to fit the sample |
| Partial sessions | started after the open, not run to the close, restarted, not entitled, unreadable lines: each listed with its reason and not counted toward the ten full sessions. Before ten full sessions only M9 and M10 are read; under 40 alerts the trial extends one session at a time to 20 |
| Revisions | the vendor recalculates a minute's candle after first sending it. M2 times the first look that held the candle; M4 compares its last version and counts every candle whose values changed between looks |

What is honest about its limits, stated before any data:

- M2's bound is 15 s and the capture looks every 15 s plus the time its requests take. A candle held at the first
  look after its minute, when that look came 16 s after, is neither proved inside the bound nor outside it. Such
  candles are "interval straddles" and the measure is "not decidable" unless enough are proved either way. The
  number is not changed; if this is the outcome, the capture's cadence is the thing to discuss, in the report.
- M5's free-feed side is the live book's own row (what the free feed gave it live): the capture stores full-tape
  candles only. The full-tape side and the official side run the long book's own functions (`first_fill`).
- M7 has no halt status: the capture records none. Its "no trade for 90 s" cases are counted as "halt status not
  captured", not as stale data proved.
- M9's forced invalid-feed test on the runner is a separate step, not yet run; the live path's alarm is tested in
  the gate (12.3). M10 needs three inputs the capture does not hold (the plan's request limit, the book's pass
  durations before and during, lock waits): without them it is "not computable" and says which.

Tested: 23 tests on synthetic captures (`tests/fast/test_feed_trial_eval.py`). On delayed official data (runner,
read-only, 2026-12-09, NUS, GMM, XHG, CODX, HUBC, 09:30 to 10:30 ET): of 205 finished candles, each with at least one
print that is not price-setting, the open / high / low / close equal the first / highest / lowest / last
price-setting print in 204 / 205 / 205 / 205, against 87 / 145 / 155 / 106 if every print counted. That is the rule
M3 and M4 adjudicate with. (28 reads of that run were refused: an unpaced burst passed the free plan's 200 requests a
minute. The evaluator's reader now sends one request a second, because it shares the listener's keys.)

### 12.2 Feed provenance (`feed-provenance-v1`)

| Where | What is written |
|---|---|
| every new alert row and every new long row (`feed`) | requested feed, its identifier (`iex-v0`), the version, the time |
| a short's entry and exit (`entry_feed`, `exit_feed`) | the same, plus the exchange code and the time of the print that priced it |
| a long's pricing record (`priced.feed`) and a stop seen on a print (`stop_seen.feed`) | the same, plus the exchange code of each side of the quote, or of the print |
| every decision of the two alert books (`decisions.facts.live_feed`) | the identifier of the feed that could be read |

The vendor's answer does not name its feed, so "actual source" is what the answer does say: the exchange code on the
print or on each side of the quote. The requested feed is never restated as the actual one. Rows and decisions
written before this version carry nothing: unknown, and not backfilled.

### 12.3 Feed failure (`sgt.fast.feed_health`, `feed-failure-v1`)

| | Behaviour |
|---|---|
| When the feed is "unavailable" | two passes of the book in a row whose live requests all failed (a refusal for entitlement or rate, a server error, no answer). A pass with one answered request is not a failed pass |
| Entries | none is opened. An alert whose registered entry minute ends meanwhile is recorded "live feed unavailable at its entry: not entered (no other feed was read)"; one still inside its minute waits |
| Open paper positions | each gets an UNMONITORED span (from, why). No exit check runs and none is simulated; nothing is closed or priced |
| Notification | one text when it stops and one when it is back, through the failure texts' sender; at most four a day (the cap is logged, the nightly report says everything); an audit line; a flag the nightly report reads |
| Recovery | explicit: one small request of the configured feed per pass, and two answered in a row. Then the spans are closed with how long the book was blind, the exit text of such a trade says "Unmonitored for N min ... this estimate is uncertain", and the nightly line lists them |
| No fallback | no code path reads another feed. The probe asks the configured feed only |

Unchanged and named: the official-tape stop check (16 minutes late, booked as a reconstructed result) still runs
for a position that is unmonitored. It existed before, reads the official tape after the fact, and is not a
fallback added for failures; whether it should run during blindness is decision F1 below.

The two thresholds (two failed passes; two answered probes) are choices of this version, set from M9's wording
("no run of failed looks longer than two passes without the alarm having fired"), not from any result. They are the
owner's to approve or change (F4).

### 12.4 Start-up isolation

A refused setting (`SGT_LIVE_FEED=sip` before the switch is authorized, or a value that is not a feed) no longer
stops the listener. It starts; the alert record, the channel recovery, the nightly jobs and the heartbeat run;
entry readiness is failed (state "refused": no entry, no feed read, no probe, no other feed); open positions are
marked unmonitored and the owner is texted once that the setting is refused and needs changing and a restart. With
a refused setting every live reader returns its failure answer without sending a request (a test asserts that no
request is sent).

### 12.5 The eight feed-dependent rules, reviewed narrowly

No rule was retuned and no experiment was run. "Definition holds" = only the data source changes.

| # | Rule | What depends on the feed | Disposition |
|---|---|---|---|
| 1 | Short's stale print (90 s) and halt guard (10% in 5 min) | which prints exist | definition holds: "a last trade older than 90 s after a violent move is not a price" reads the same on the full tape, with fewer false "stale" cases. No decision needed |
| 2 | Registered-minute rule (`live-entry-v2`) | whether "the tape did not trade in the minute" can be known | **decision F2.** The registration enters at the first official bar within five minutes; the live rule refuses a later print only because silence on one exchange proves nothing. On the full tape silence is knowable. Taking the registration's delayed first print would follow the specification more closely; it is still a change to live entries |
| 3 | Long setups from candles; base-width cap 4% | the candles themselves | **decision F3.** The long book's tested record (base break) was replayed on FREE-feed candles, and the 4% cap was set for them. Full-tape candles are a different input to a tested rule. Under the standing decision (finish the long review, no long refinements) the recommendation is: the long book keeps its tested input until its review ends |
| 4 | Long's offer check: quote age 60 s, displayed size | whose quote | definition holds (age and size mean the same). The 30-decision review of the age limit counts by feed version from the switch on; no decision needed |
| 5 | Between-candle stop look; missing-candle rule | which prints and candles arrive | stop look: definition holds. Missing-candle rule: already the owner's decision after M3 (section 6); unchanged |
| 6 | Official-tape stop check, 16 minutes late | nothing: it reads the official tape | definition holds and it keeps running as a cross-check. Removing it would change exits: not proposed |
| 7 | Whether "latest trade" moves on odd lots | verified from the vendor's reference (2026-12-01 version): "a trade with condition I (odd lot) will never appear on this endpoint", on any feed | closed: definition holds |
| 8 | Request budget | the plan's limit | closed: the vendor documents 200 requests a minute on the free plan and 10,000 on the paid one; the capture is bounded at 24 |

### 12.6 Decisions that are the owner's (none blocks the trial)

| # | Question | Choices | Recommended |
|---|---|---|---|
| F1 | While a position is unmonitored, may the late official-tape stop check still book its stop? | A: yes, as today, worded as a reconstructed result. B: no exit of any kind until the feed is back | A |
| F2 | After a switch, may the short enter on the registration's delayed first print (no trade on the full tape in its minute, first trade within five minutes)? | A: no change until the trial's M11 is read. B: yes, from the switch | A |
| F3 | After a switch, which candles does the long book read? | A: its tested input (free feed) until its registered review ends; the short and the quotes switch. B: full tape for everything | A |
| F4 | The failure thresholds: two failed passes to stop, two answered probes to resume | A: approve as written. B: name other numbers | A |


## 13. Third amendment of 2026-12-10: the owner's decisions F1 to F4, and four measurement gaps closed

Owner, 2026-12-10 14:41 ET: "Resolve the feed decisions and finish the remaining measurement gaps ... The next
milestone is a trial capable of answering its criteria and a credible execution-capacity assessment, not simply more
instrumentation." Written before any paid data exists; no threshold of section 5 is changed; the capture stays
inactive (no `ON` file) until the owner's word.

### 13.1 The four decisions, as given, and what each changed in code

| # | Decision (owner's words) | What is in the code now |
|---|---|---|
| F1 | "yes, retain delayed official-stop reconstruction as a labeled accounting assumption. Preserve the original live observations, detection time, and state-transition evidence. Never describe it as protective execution." | The official-tape stop check keeps running while the live feed is unavailable (it reads the tape's delayed candles, never the live feed). Its decision line now carries `assumption` ("accounting assumption: a stop booked from the official tape about a quarter of an hour after the fact is a reconstructed result at a rule price; no order was working at that price and nothing was protected") and `unmonitored` (whether the position was unmonitored when it was booked). Already kept and unchanged: the live observation it replaced (`exit_rev`, `was_last`, `was_last_print_at`, `was_exit`), when the check decided (`decided_at`, `official_tape_read_at`), what the booking did to the state the gates read (`effects`). The late text of a position that was unmonitored says so. `sgt.fast.tape_check`, `long_tape_check` |
| F2 | "defer until the trial establishes timely data availability. Then present a concrete implementation consistent with the registered delayed-first-print definition. No silent expansion of entry eligibility." | Nothing changes. The short's reads have their own role (`short`), so a later switch of that role is its own authorization and its own change; the trial's M11 stays the evidence it waits for |
| F3 | "retain the existing long setup input through its registered review. Keep setup detection, entry quotes, and stop monitoring separately identified. A future change to one must not silently change all three." | `sgt.fast.live_feed` has ROLES: `short`, `long_setup`, `long_entry_quote`, `long_stop`, `context`. Each reader names its role; each role has its own setting (`SGT_LIVE_FEED_<ROLE>`; `SGT_LIVE_FEED` is the default for the others), its own authorization (`SWITCH_AUTHORIZED` is a set of roles, empty today) and its own identifier on every record (`feed-provenance-v2`: a long row carries `roles: {setup, entry_quote, stop}`). `long_setup` is PINNED to the free feed: the general setting does not move it, and asking for another feed for it by name is refused at start. The start-up log prints every role's feed |
| F4 | "approve two failed passes/two successful probes as the initial failure-state mechanism, provided success means fresh, valid data from the required feed, not merely HTTP success or a heartbeat. Distinguish valid quiet markets from missing or stale responses. Test recovery without duplicate actions or retrospective entries." | `feed-failure-v2`. A probe is one snapshot of a reference stock (SPY) on the feed, judged on its content: **fresh** (well-formed trade and quote, the newer of their own stamps at most 60 s old), **quiet** (well-formed, regular session not open: an old stamp is a quiet market and is not judged), **stale** (regular session open, nothing newer than 60 s), **missing** (no answer, a failed or refused request, or not a usable trade and quote, or a stamp ahead of our clock). Only fresh and quiet are success. Recovery needs two in a row. While the feed is ok and the regular session is open the same probe runs as a canary every 30 s, and again on the very next pass after a bad one: a pass whose canary is stale or missing is a failed pass whatever its other requests answered, so HTTP 200 over frozen data is caught by the same two-pass rule. A single quiet stock is never judged. Tests: stale-200 detection, one stale look is not an outage, no canary outside the regular session, recovery refused on stale data, nothing repeated over six passes after recovery, an alert whose entry minute ended in the outage stays not entered |

Two numbers in F4 are new implementation choices, set before any observation and named as that: the 60 s freshness
window and the 30 s canary interval. The reference stock's trade and quote on one exchange move many times a minute
in the regular session; the first live session shows the ages actually seen (the canary logs a bad verdict with its
age). They are not tuned on trading results. Known limit (independent review, 2026-12-10): the probe reads the
vendor's snapshot endpoint while the books read its latest-trade and latest-quote endpoints, so a fault of the
snapshot endpoint alone lasting two passes (about 10 s) would be called an outage while the books' own reads still
answer. That errs toward stopping entries, not toward trading blind; whether it happens is seen in the canary's log
lines from the first session on. Checked before deploy against six real snapshots of the free feed (15:24 ET):
fresh six times, the newest stamp under 3 s old.

### 13.2 The candle-delivery criterion (M2) can now be decided

The gap: M2 asks whether a closed candle is held within 15 s of its minute's end, at 99.5%. Capture v1 looked every
15 s, so most candles could only be placed "somewhere inside a 15 s interval": the trial would have returned
"not decidable" by construction.

Capture v2 (`feed-trial-capture-v2`) adds MINUTE-END LOOKS between two passes: from 0.3 s after each minute's end,
one candle request every second for the long-watched stocks that do not hold that minute's candle yet, until all
hold it or 20 s have passed. Then:

| Case | What the record proves |
|---|---|
| The candle is in a look received at or before 15 s | held within the bound |
| It is first in a look after 15 s, and the look before it was SENT after 15 s | proved later than the bound |
| It is first in the one look whose interval contains 15.0 s (about 1 s plus the request's travel) | not decided, and counted as that |
| It is in no look by 20 s and appears at a later pass | proved later (the last look was sent after 15 s) |
| It never appears | a quiet minute; not a candle, not counted (M3 handles missing candles) |

The evaluator (`feed-trial-eval-v2`) takes the lower bound from the time the previous look was SENT (the latest
moment that look can vouch the candle was not there) and the upper bound from the time the holding look was
RECEIVED, and reports the interval widths. The threshold is untouched: 15 s, 99.5%; "not decidable" now needs more
than 0.5% of candles to arrive inside that one-second window, which would itself be a finding about the vendor.

Trustworthy receipt times: each read records the vendor's own HTTP `Date` header. The evaluator compares it with
our receipt time on the same answer (`received - Date` lies in 0 to 1 s plus travel when the clocks agree) and will
not decide M2 on a session whose clock disagrees by more than 2 s (`CLOCK_TOL_S`, a validity check, not a measure).

Cost, inside existing limits: at most 20 extra requests a minute (usually 1 to 3: the looks stop when the candle
is held), on top of a pass's five; the capture's own bound is raised from 24 to 60 a minute; on the paid plan's
10,000 a minute that is under 1%, so M10's 25% line is not touched. The capture is the lowest class of the shared
budget (13.3): it can never be sent ahead of a book's read.

Blocker: none beyond the entitlement itself. Stated uncertainty: the vendor documents that minute bars "are emitted
right after each minute mark" for its stream; how soon the REST candle endpoint serves a just-closed minute is not
documented, and is exactly what M2 measures. If the REST endpoint proves slower than the stream, the trial will say
so with numbers; switching the capture to the stream would be a new capture version and a separate decision (the
books read REST).

### 13.3 The request allowance is one budget for the whole host

The gap: the evaluator's reader was paced at one request a second, but the vendor counts requests per minute for
the account's keys (200 on the plan on record; its headers `X-RateLimit-Limit`, `-Remaining`, `-Reset`, observed on
the runner 2026-12-10: limit 200), and the listener, the scheduled jobs and every diagnostic share them. A burst
anywhere is refused everywhere, and a refused live read is a failed look of an open position.

`sgt.ops.vendor_budget` (`vendor-budget-v1`): one ledger file for every process on the host
(`reports/ops/vendor_budget.json`, guarded by a file lock), three classes by the client a request is sent on:

| Class | Who | Rule |
|---|---|---|
| `monitor` | the listener's two books (stop and exit checks, entry reads, the feed probe) and its official-tape stop check | never held, never refused by us; counted. If the ledger cannot be locked or read, the request still goes |
| `background` | the listener's research loops; settle, the execution model, charts, the pre-open check, the model books | sent while the host's last 60 s are under 60% of the limit and the vendor's remaining count is above 25% |
| `diagnostic` | the evaluator, the trial capture, the depth reading, the source check, anything run by hand | sent while the last 60 s are under 30% of the limit and the vendor's remaining count is above 50%. Fails closed: no ledger, no request |

So 40% of the allowance can never be used by a job and 70% never by a diagnostic. The limit is the vendor's own
header once seen, so a plan change moves every ceiling with it. The vendor's remaining count also covers what the
ledger cannot see: another machine using the same keys lowers it, and the lower classes yield.

Retry and backoff, all of it: a book's read is never retried here (its next pass is the retry; `feed_health` counts
the failed look). A job's request over its ceiling waits in steps of at most 2 s, at most 20 s, then fails as a
request that could not be made (`BudgetRefused`, an ordinary transport error to the job's own handling); a
diagnostic the same with 45 s. After ANY class sees a vendor refusal (429) the lower classes are held: jobs until
the vendor's reset time (at least 10 s), diagnostics for 60 s. Nothing refused is re-sent by the module. The nightly
report gets one line only on a day something was held back or refused; `python scripts/vendor_budget.py` prints the
ledger (the peak minute by class is also M10's missing input).

Limits, stated: the shares (60% / 30%), floors and waits are implementation choices set before the ledger has
measured anything; the listener's own peak rate was not measured before this change and is from the first session
after deploy. A process that builds its own client without the module is not held by it (a gate test fails if a
file on the runner's paths does; named in that test as not yet moved are twenty hand-run studies and backfills, and
a few once-a-day jobs that make a handful of single requests: the forward paper book, the passive rebalance, the SMS
control, the first intraday engine's scanner and broker, and the options recorder (isolated by the owner's approval
of 2026-12-02: its own test allows it four imports and no more; it keeps its own spacing and request bound). Their
use still shows in the vendor's remaining count, which the lower classes yield to). The vendor's limit is the vendor's: the module prevents our own processes from starving the books,
not a refusal caused by anything else.

First observation on the runner (2026-12-10, after the deploy of 16:13 ET, read-only): the vendor's header gave the
limit (200); the candle re-check ran as a diagnostic beside the listener: 306 requests in 331 s, 169 of them waited
and then went, none refused, peak minute on the host 73 requests (diagnostic 56, background 15, monitor 2), no
vendor refusal. One gap found and fixed the same day: the ledger was looked for under the working directory, so a
check started from another directory would have counted alone; it is now found through the data folder
(`SGT_HOME`) first.

### 13.4 The one candle-open mismatch

Classified in `docs/findings/entry_eligibility_2026-11-25.md`, section 7: GMM, 2026-12-09 09:30 ET, the opening
cross (conditions `@`, `O`, `X`, 2,294 shares, Nasdaq), no correction on any print. The candle was right and the
comparison's rule was wrong: our one list excludes opening prints; the vendor's documented table and both tape
plans (the UTP matrix now read) include them. The evaluator compares candles by the vendor's table per tape from
now on. General bar-construction correctness is not claimed.

### 13.5 Execution depth

`docs/findings/execution_depth_2026-12-10.md`: the 16 counted shorts and 11 counted longs against the displayed
size at the frozen model's own instants, and a separately versioned reading for review (`exec-depth-v1`). It is a
readiness blocker for the short book and is stated as one there.
