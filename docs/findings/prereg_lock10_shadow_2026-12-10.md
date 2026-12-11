# Registration: LOCK-10 as a prospective diagnostic shadow (2026-12-10)

Status: FROZEN on 2026-12-10, before any event was scored. Identifier `lock10-shadow-v1 2026-12-10`. Owner approval
2026-12-10 20:08:39 ET (decision D9-A, after the audit of that day's four shorts,
`docs/findings/trade_audit_2026-12-10.md`): "Approve D9-A as a prospective diagnostic shadow. Reuse the existing
LOCK-10 implementation; no new thresholds or variants." It is one bounded shadow. It is not a search through exits,
it changes no trading rule, and a result here does not by itself change the live exit.

## 1. What is already known, stated before the first outcome

LOCK-10 was registered and run once on 2026-11-17 (`prereg_fade_profit_lock_2026-11-17.md`). It did not pass its
gate, and the gate was about net result, not about winners alone:

| period (events) | 60-minute rule, net a trade | LOCK-10, net a trade | paired difference a session [bounds] | 1st-percentile trade, rule / LOCK-10 | trades ended by the 20% stop, rule / LOCK-10 |
|---|---|---|---|---|---|
| training 2025-01..2026-06 (2,345 paired) | +0.97% | +0.40% | -3.82% [-6.57%, -1.07%] | -23.7% / -21.8% | 25% / 17% |
| held-out 2026-07..10 (764), secondary | +1.12% | -0.24% | -12.26% [-19.57%, -5.23%] | -27.8% / -27.8% | not stored / 19% |

Bounds are the registered one-sided 98.3% session-bootstrap bounds on each side. Read together: LOCK-10 earned less
in both periods with intervals that exclude zero; it ended fewer trades on the stop and its worst percentile was a
little better in training and equal in the held-out period. So the earlier evidence is "lower net expectancy with a
somewhat lighter tail on those two periods", not "disproven everywhere". The forward mix differs from the
development mix (`alert_path_diagnosis_2026-12-09.md`), which is the only reason a prospective record can add
information. The four trades of 2026-12-10 are why the question was asked; they are not evidence and are excluded
(section 3).

## 2. The definition (unchanged code)

The exit is `sgt.fast.exits.lock(0.10)` scored by `sgt.fast.exits.simulate`, exactly as registered on 2026-11-17:

- Line 1: the 20% stop above the entry, checked first inside every 1-minute candle; a candle whose high reaches the
  stop covers at the larger of the stop level and that candle's open.
- Line 2: armed once a candle's low is at or below entry / 1.10. Once armed, the first 1-minute CLOSE at or above
  (lowest low since the entry, up to and including that candle) x 1.10 is the signal. The cover is the NEXT candle's
  open; with no later candle inside the hour, that candle's close.
- Otherwise the last close inside 60 minutes of the entry, like the baseline.
- Baseline: `sgt.fast.exits.CHAMPION` (20% stop, 60 minutes), the forward record's own rule.

Code version: the source of `simulate`, `lock`, `Exit` and the stop constant is pinned by SHA-256
`02a2cfd4721393f2d128a9ed30ab5e70220fa0fb28684907360459efc85d7027` (`sgt.fast.lock_shadow.IMPL`). The recorder
checks the pin and the parameter values before every run and records nothing if either differs; following a changed
exit needs a dated amendment here first. Every row carries the identifier and the pin.

### Trigger check (asked for by the owner: the bounce is measured off the running low)

Verified three ways, all in `tests/fast/test_lock_shadow.py`, none of which changes the exit code:

1. An independent reference that is handed one finished candle at a time (it holds only the running low, the armed
   flag and a pending-cover flag, so it cannot read ahead) gives the same exit, minute and price as `simulate` on
   400 random paths, thin tapes with missing minutes included, for LOCK-10 and for the baseline.
2. Replacing every candle after the exit with arbitrary values, including a session low far below anything earlier,
   leaves the result unchanged on 200 paths.
3. Two hand-built paths: a 5.6% bounce off a running low that later proves not to be the session low does not fire,
   and a 10% bounce off the running low fires although the session later trades far lower.
4. Mutation check, run once by hand on 2026-12-10: making the code read the hour's eventual low makes 1 to 3 fail.

Independent review (adv-code-reviewer, 2026-12-10, commit `2559a1f`): graded Sound; look-ahead verdict "confirmed
causal" after tracing `simulate` line by line; two low findings, both taken (the tripwire in section 6; a test on the
timestamp type the forward record hands over).

In addition every recorded row carries `causal`: the same call on the candles cut off at the exit candle returns
the same result. A row where that is false is counted and named in the evaluation.

One thing the rule is told beyond the current candle: whether a later candle exists inside the hour, which only
decides whether a signal on the hour's last candle is priced at that close or at the next open. On a tape with a
candle every minute this is the clock; on a thin tape it is known a few minutes late. It is recorded per row
(`gap_min`, `covered_at_last_close`).

## 3. Population and boundary

- Events: the forward record's own events (`scripts/alert_fade_forward.py`: first qualifying alert per stock and
  session, entry inside 09:30 to 15:44 ET priced $1 to $50, entry at the open of the first official 1-minute candle
  at or after the alert plus 10 seconds). An event is scored here only when the forward record holds a trade for it,
  so both exits are compared on identical opportunities: same event, same entry, same cost.
- Boundary: only events whose alert was POSTED after 2026-12-10 20:08:39.590 ET (the approval,
  `lock_shadow.START`). The first eligible session is Friday 2026-12-11. Nothing earlier is scored by this
  recorder, and the evaluation refuses earlier rows.
- Earlier reconstruction: the audit of 2026-12-10 applied the 2026-11-17 exits to that day's four trades. That is
  exploratory, stays labelled so, and is not part of this record. No other pre-approval forward event has been or
  will be scored with LOCK-10.
- The forward record holds 202 trades after the 2026-12-10 session, all before the boundary. Its decision point of
  300 is unchanged. About 98 events will fall after the boundary by then; the reading must not be presented as 300
  untouched events.

## 4. Costs and execution assumptions (identical on both exits)

- Cost: the forward record's per-event round-trip cost (`cost_rt`, the gapper cost model as the record computes it)
  plus the flat 0.5% locate charge, on both exits. Borrow cost by holding time is not modeled, so a shorter hold
  gets no credit for it. Stock-loan availability, displayed size and partial fills are not modeled.
- Prices: the entry is the forward record's (the official candle's open). Exits are candle prices as in section 2.
  No quote is read. These are reconstructed exits by rule, not observed fills, and not executable prices.
- Two readings on every row, kept apart:
  - `official`: consolidated 1-minute candles read after the close. This is the research view. Under the current
    data plan the consolidated tape reaches the system 15 minutes late, so a signal found here could not have been
    acted on live. It is the reading the verdict uses, because it is the one the 2026-11-17 registration defined.
  - `free`: the same rule from the same entry on the free feed's 1-minute candles (one exchange), fetched that
    night through the shared vendor budget. It says whether the data the live book has in time could have shown the
    signal: same minute, later, earlier, not seen, free feed only, no signal on either, or no free-feed candles. A
    failed read is recorded as a failed read after three days of retries, never as an empty tape. This too is a
    candle replay; the live reader's own looks are not replayed, and no order is implied.

## 5. What is measured (fixed now)

Per-trade fractions of the entry price, net of the same cost, on the post-boundary events:

- Net expectancy of each exit, and totals.
- Paired improvement: LOCK-10 minus baseline per event (mean, median, counts better / worse / same) and per session,
  with a session bootstrap (10,000 resamples, seed 20261210), two-sided 90% interval.
- Tail and drawdown of each exit: worst trade, 1st and 5th percentile, mean of the worst 5%, largest fall of the
  running total.
- Profit given back: best point reached up to the decision, minus what was kept, for each exit.
- Winners cut: trades the baseline won that LOCK-10 ended by its signal for less, with the points lost.
- Stops avoided: trades the baseline ended on the stop that LOCK-10 did not, with the points saved; stops on each.
- Flips: loss to gain and gain to loss.
- Fills: for LOCK-10 signals, the cover price against the close that gave the signal (count adverse, mean, worst),
  and covers priced at the hour's last close.
- Costs: the mean modeled cost a trade (equal on both by construction).
- Live data: the count in each `free` class, and LOCK-10's gross result from free-feed candles beside the official
  one on the same rows.
- Clustering: sessions, the largest session's share of the paired difference, events per stock.
- Checks: rows that fail `causal`; rows where this recorder's baseline differs from the forward record's own figure.

Win rate is written under `not_a_criterion` and decides nothing.

## 6. The reading (fixed now, applied once)

On the first night the forward record holds 300 or more trades, the recorder writes
`reports/lock10_shadow/evaluation.json` once and stops recording. One of three results:

- "LOCK-10 ahead": the lower end of the paired per-session 90% interval is above zero AND LOCK-10's 1st-percentile
  trade is no more than 5 points worse than the baseline's (the 2026-11-17 gate, one variant so no correction).
- "LOCK-10 behind": the upper end of that interval is below zero.
- "insufficient evidence": anything else; always when fewer than 10 sessions are recorded (a session bootstrap on
  fewer is not meaningful; the floor is a technical one); and always when any recorded result failed the `causal`
  check or any row's baseline differs from the forward record's own figure, because the comparison is then not the
  registered one (added on the independent review of 2026-12-10, before any event was recorded).

What to expect, from the development table only: the paired difference per trade had a standard deviation of 10.1
points (2,345 events). With about 100 events the 90% interval is roughly plus or minus 1.7 points a trade before
clustering, and an effect has to be near 2.5 points a trade to be told from zero with 80% power; the development
difference was 0.6. So "insufficient evidence" is the likely reading at 300 unless the forward difference is large,
and that reading is a valid outcome, not a failure of the record. Whatever the result: no change to the live exit
follows without the owner's decision; continuing the record past the reading also needs his word. The four trades
of 2026-12-10 and the win rate are never the basis.

## 7. Isolation

`sgt.fast.lock_shadow` (pure functions) and `scripts/lock10_shadow.py record` (nightly 21:45 ET on the runner, job
`lock10shadow`, after the forward record at 21:05). It reads the forward record's file, the alert table through the
forward record's own event builder, and candles; it writes only `reports/lock10_shadow/` (`events.jsonl`, one line
per event written once and never rewritten; `shadow_summary.json`; `evaluation.json` at the reading). Nothing
imports it. It reads and writes no order, position, exposure limit, size, review cohort or sealed file; a test
holds the import list. Before the reading the nightly report line carries counts only. A failure reaches the owner
through the existing failed-job line.

## 8. Known limits

- A candle replay cannot show that a cover was available at the candle price; these stocks often trade through thin
  displayed size (`execution_depth_2026-12-10.md`).
- The consolidated candles are read after the close and may include late or corrected prints the live tape did not
  show at that minute.
- The free feed printed 28 of 61 minute candles in one of the 2026-12-10 trades; a signal there can be missed or
  late for that reason alone, which is what the `free` classes measure.
- About 100 events from one alert source over about three weeks is one short period.
