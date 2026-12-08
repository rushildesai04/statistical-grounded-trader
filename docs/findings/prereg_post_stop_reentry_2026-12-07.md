# Pre-registration: a separate short after the fade's stop, on a new setup (2026-12-07)

STATUS: amendment 1 below is FROZEN (2026-12-07, before any result). Where it differs from sections 4 to 6 it
replaces them; the original text is kept as written. No result of the candidate had been computed on any sample
when it was frozen. The study script refuses to score until this file carries the approval line.
STATUS: APPROVED BY THE OWNER 2026-12-07 for ONE training-only run of amendment 1 ("Approve option A for one training-only evaluation after completing these narrow specification checks"; "run training once and report the result, including a failure. No threshold changes or follow-up variants after seeing outcomes"). Not approved: any held-out or other evaluation set, any variant, any use in trading.
RESULT 2026-12-07 22:49 ET: training, run once: **FAIL** (section "Result" at the end). Nothing else was opened: no held-out, no variant, no trading. The candidate is closed.
CLOSED 2026-12-08 by the owner: "Close the tested post-stop re-entry candidate as failed. Record the result, failure mechanisms, and corrected parent-accounting defect. Do not open held-out data or search nearby trigger variants." Section "Closure" at the end holds the integrity check he asked for; it also corrects the description of the defect given in "Result".

Owner brief 2026-12-07 (ICCM): "The objective is to identify a genuinely new opportunity after invalidation, not
rescue a losing trade through hindsight." This file is the registration he asked to see before any outcome is read.

## 1. The case that raised it, and what it does not show

ICCM 2026-12-07 (fade 789; the full record is in `docs/PLAYBOOK.md`, section 5). The short at 1.205 had its stop at
1.446. The official tape first traded at the stop at 10:01:45, with 352 prints and 71,052 shares at or above it
inside six seconds, high 1.47. A stop order resting on the full tape would have triggered there, before the
decline; its fill price is unknown (the ask was 1.45 for 2,500 shares at the crossing, prints ran to 1.47). The stock
then fell to 1.08 by 10:17. Our one-exchange feed never showed the stop (its high was 1.435), so the book learned of it at
10:17:10 from the delayed official candle and booked the stop level by rule.

Two things follow, and only two. First, staying short was not available under the risk rule: the 1.08 our feed
showed at 10:17 belongs to a position that the rule had closed sixteen minutes earlier. Second, after the stop the
book had no way to look at the stock again. Whether looking again is worth anything cannot be read from this one
stock. It is one stopped trade that fell afterwards; the question is what happens across all stopped trades, the
ones that keep squeezing included.

## 2. What stops the book from looking again today, and why each rule exists

| Restriction | Where | Its purpose | Touched by this study |
|---|---|---|---|
| One short per stock a day | `fade._insert` (duplicate rule), index `ux_fade_event` | The tested population is the first event of a stock-day. Later alerts were tested on their own and lost (section 3) | No. The study is separate research |
| First-event rule | `sgt.fast.first_event` (2026-12-07) | A headline NEWS event holds the day's slot, as in the tested population | No |
| No short 1 to 7 days after an alert (F8) | `fade.prior_alert` | Multi-day runners keep running: repeats -1.01% a trade in training, -1.33% held-out | No. It applies to later days |
| The watch ends at the exit | `fade.monitor` reads open rows only | The book has one decision per alert: enter at the alert, leave at the stop or after 60 minutes | No |
| A short enters only at "alert + 10 s" | `fade._enter`, the entry-minute rule | A later print is not the tested entry ("substitute", record only) | No |
| No price-setup detector for shorts | none exists (the long book has setups, the short book does not) | Shorts were tested as alert fades only | The research module adds one, outside the books |
| Stops seen late on the free feed | one-exchange feed live; official candles about 16 minutes old | Data entitlement (the open access item) | No. It decides whether this could ever run live (section 8) |
| One account, one side | long book's "no long while our short is open" | Never long and short one stock at once | The live version would need the mirror: no re-entry while a long on the stock is open |

None of these is removed or loosened by this registration.

## 3. Has this been tested before? Not this mechanism

| Earlier test | What it tested | Result | Same as this? |
|---|---|---|---|
| `prereg_fade_later_alerts_2026-11-06` | Shorting the channel's LATER alerts of a stock-day, each at least 60 minutes after the previous entry, whatever the first trade did | FAIL. 402 trades, -3.19% a trade in training; held-out not scored | No. Its trigger is another channel alert (the channel re-alerts on new highs, at the top of the squeeze). It did not require the first trade to have been stopped, and it could not enter in the hour after the first entry, which is when a stop and its failure happen |
| Same file, addendum A | Covering the first short when the channel re-alerts during the hold | FAIL. Covering there buys back near the top "before the fade resumes" | No. An exit rule. Its reading is the only earlier hint that the fall often comes after the squeeze's last push |
| `prereg_fade_entry_seconds_2026-11-17`, `prereg_fade_limit_entry_2026-11-17` | Delaying or limiting the ORIGINAL entry | See those files | No. A later first entry has no stop behind it and no new invalidation |
| Chart reads as entry filters (playbook section 3, item 10) | EMA 9/21, RSI, MACD, PSAR, PVT, VWAP and a learned model on the first entry | About zero before costs | Related. It lowers the prior that a price pattern helps; it did not test a pattern after a stop |

Stated plainly: the nearest earlier evidence is negative (shorting strength again loses), and chart reads have not
separated winners from losers at the first entry. The candidate below shorts weakness after the stop, which neither
test covered. The prior that it works is low. That is a reason to test it once, cleanly, and not a reason to expect
a pass.

## 4. The candidate: one setup, one attempt (first named "failed squeeze"; amendment 1 renames it and fixes its timing)

Code: `src/sgt/research/post_stop_reentry.py` (pure functions; no live book imports it; a test pins that).
Everything is decided from completed official one-minute bars in time order.

| Element | Definition | Why this and not something else |
|---|---|---|
| Parent | A fade of the registered population (first event of the stock-day, no news F6, not a repeat F8) whose 20% stop was hit inside its 60 minutes. Its loss is booked and stays booked | A re-entry only exists after the risk rule closed the first trade |
| High bar | The bar with the highest high since the stop bar (stop bar included; a tie goes to the later bar). A bar that reaches the high becomes the high bar and is never a trigger | Exists only after the stop: new information |
| Trigger | The first completed bar after the stop bar that does not reach the high and CLOSES below the high bar's low | The stock stopped making highs and took out the low of its highest minute. A fresh setup, not the first trade's thesis repeated: it needs a completed bar of failure that did not exist at the stop |
| Expiry | The trigger must come within 60 minutes of the stop bar | After that it is no longer this stop's setup |
| Entry | The open of the next bar, within 5 minutes of the trigger bar's end, inside the entry hours (to 15:44 ET, earlier on a half day), $1 to $50 | The fade's own entry convention and band |
| Invalidation (stop) | The post-stop high, but never further than 20% above the entry | Its own level from its own setup; never wider than the registered stop |
| Exit | The stop, or 60 minutes after the entry, or the close | The fade's own exit, so the two are comparable |
| Attempts | One per stock and day, whatever happens to it | No retries |
| Size | The same as the parent. Worst case of the stock-day at the rule's prices: 20% (parent) plus at most 20% (re-entry) of one position, plus costs twice, plus any gap through a stop | Stated, bounded, never netted against the first loss |
| Costs | The parent's estimated round-trip spread plus a 0.5% locate, charged again in full on the re-entry | A second short needs its own shares. Both are ASSUMED costs, as in every fade study; the stock-loan rate is not modeled |

It ABSTAINS, and the record says why, when:

| Reason | Meaning |
|---|---|
| no trigger within 60 min of the stop | The squeeze never failed in that way (this is where "keeps squeezing" mostly lands: no trade, no second loss) |
| bars missing between the stop and the trigger | More than 5 minutes without a bar: a halt or missing data. The state is unknown, so no trade |
| no bar within 5 min of the trigger | Nothing to enter on |
| entry bar outside the entry hours | Too late in the day |
| entry price outside $1-50 | Outside the band |
| opened at or above its invalidation | The setup was gone before the entry |
| invalidation closer than 5% | The stop would sit inside one-minute noise (ASSUMPTION: 5%, a quarter of the registered stop; reported with 3% and 8% as sensitivity, never used to choose) |

## 5. Sample, split and gates (the gates and the held-out step are replaced by amendment 1)

Parents come from the registered files with the registered functions (`reports/fade_news/*_events.csv`,
`fade_repeat_days_study.mark_repeats`, `reports/telegram/trades_pooled_first.csv`). ICCM and every live trade since
2026-11-10 are outside the sample: the case that raised the idea is not evidence for it.

| Step | Sample | Rule |
|---|---|---|
| Counts (done, no result) | Training | 944 parents, 210 stopped (22%). Of the 210: 170 setups that would be entered, 40 abstentions (21 bars missing, 13 invalidation closer than 5%, 2 price outside the band, 2 no entry bar, 1 outside the hours, 1 no trigger). No entry was scored |
| Training, run once | Sessions before 2026-07-01 | PASS needs all of: at least 100 re-entries; mean net above 0; day-cluster bootstrap one-sided 95% lower bound above 0 (10,000 resamples, seed 20261207); both halves positive; no month above 50% of the total; worst 1% of re-entries no worse than -27% (20% stop + 5 points of gap + costs). Fewer than 100: INSUFFICIENT DATA, not a fail and not a pass |
| Held-out, run once, only after a training PASS | 2026-07-01 to 2026-10-29 (these stops' later paths have never been read) | Same criteria, at least 40 re-entries |
| Forward record, only after a held-out PASS and the owner's word | Live alerts, record only, no order | Section 8 |

A FAIL or INSUFFICIENT DATA at training ends it: the held-out period stays closed and no variant is tried.


**One property the counts show, for the review.** Of the 189 stops whose bars are unbroken (21 of the 210 have a gap and are abstentions), the trigger
fired on 188. It is therefore not a
filter that separates the squeezes that fail from those that continue: almost every stopped stock prints a minute
that closes under the low of its highest minute within the hour, the continuing ones included. What the candidate
tests is whether shorting that first failure bar, with the post-stop high as its own stop, pays after costs across
all of them. If the owner wants a setup that must be rarer than that, it is a different candidate and should be
written before this one is run; nothing here was tuned after the counts.
## 6. What the output must show (both kinds of stop, and the second loss)

Named before any result is read (`post_stop_reentry.path_class`): in the 60 minutes after the stop a parent
"kept squeezing" (traded 20% above the stop level), "reversed" (traded back to the parent's entry), did both, or
neither. The report gives, for every class: stops, re-entries taken, abstentions by reason, mean net of the
re-entries. Beside the primary figure it gives: how many re-entries were stopped again and their mean; the worst
and the worst 1%; the stock-day result with and without the re-entry (parent loss included in both); the same for
all stopped parents, so the re-entries are never shown without the stops that produced no setup.

## 7. What a pass would not prove

- Fills. The entry is a bar's open, the stop a level touched inside a bar: bar rules, not quotes and not sizes.
- Borrow. No historical record says shares could be located a second time minutes after a 20% squeeze; hard-to-borrow
  is most likely exactly then. The forward record must stamp it at the re-entry.
- The short-sale price test. A stock down 10% from the prior close can only be shorted on an uptick; not modeled.
- That it helps the book. The parent's loss is unchanged; a pass says the second trade pays for itself after
  assumed costs, nothing about the first.

## 8. Live preconditions (why this cannot be switched on from a pass alone)

| Requirement | State today |
|---|---|
| The stop is seen when it happens | No. Free feed, one exchange; the official candle is 16 minutes old. ICCM's own re-entry would have been an abstention live: the book knew at 10:17, after the fall. Depends on the data entitlement |
| Executable quote and size at the entry | Not available on the free plan |
| Shares to borrow, stamped at the re-entry | The IBKR list is read at alerts only; a second read would be needed |
| Price-test status | Read from bars only, not from the exchange list |
| Capacity | The caps count open positions; a closed parent frees its slot. The cumulative stock-day worst case in section 4 would need its own check |
| No long open on the stock | Mirror of the long book's lock; not built |

So the order is: approval of this registration, training once, held-out once on a pass, then a forward record that
only starts counting when real-time data exists. No rule of the live book changes at any step without the owner.

## 9. Files

`src/sgt/research/post_stop_reentry.py`, `scripts/post_stop_reentry_study.py` (`counts`, `dev`, `holdout`),
`tests/test_post_stop_reentry.py`. Trial ledger run ids `post-stop-reentry-2026-12-07-dev` and `-holdout`.

## Amendment 1 (2026-12-07, frozen before any result; owner's specification checks)

Owner, 2026-12-07 evening: option A approved "for one training-only evaluation after completing these narrow
specification checks. Do not invent a rarer trigger or optimize variants." The trigger, the entry, the stop, the
exit, the abstentions and every number in section 4 are unchanged. What follows makes them exact, fixes how the one
run is read, and removes the automatic held-out step.

### A1. Name and honest description

The candidate is "first lower close after the stop". It is a mechanical entry rule under test. It is not a reversal
detector and nothing here validates it as one: on the training sample it fires on 188 of the 189 stops whose bars
are unbroken, the squeezes that continue included.

### A2. Exact definitions (every input is known before the simulated order)

Bars are official one-minute bars labelled by their start. Bar k covers [ts_k, ts_k + 60 s) and is complete at
ts_k + 60 s. The stop bar s is the first bar from the parent's entry bar on, inside the parent's 60 minutes, whose
high is at or above 1.2 x the parent's entry.

| Term | Exact definition |
|---|---|
| Post-stop high before bar j (j > s) | H_j = the largest high among bars s to j-1 |
| High bar | The latest bar among s to j-1 whose high equals H_j (a tie goes to the later bar) |
| When bar j is examined | Only when it is complete (ts_j + 60 s), never during it |
| A bar that reaches the high | high_j >= H_j: it becomes the high bar and is not a trigger (an equal high counts as reaching it) |
| Trigger | Otherwise, close_j < the high bar's low. The first such j with ts_j - ts_s <= 60 minutes; no other is used |
| Decision time | ts_j + 60 s. It is after the stop bar is complete (j > s), so no re-entry is decided before the stop could be known |
| Entry | The open of the first bar starting at or after the decision time, never the trigger bar; it must start within 5 minutes of the decision time, at or before the last entry minute (15:44 ET, or one minute before an early close), at $1 to $50 |
| Stop level | min(H at the trigger, 1.2 x entry); abstain when the entry is at or above H or when level / entry - 1 < 5% |
| Exit | First bar from the entry bar on whose high is at or above the level: covered at max(level, that bar's open). Else the close of the last bar inside 60 minutes of the entry (or the session's last bar) |

Sequence of one re-entry: parent stopped (bar s) -> bars s+1.. examined one by one as they complete -> trigger bar j
complete -> order -> next bar's open. The high, the high bar's low and the trigger bar's close all come from bars
complete before that open.

### A3. Research assumption, and what it does not permit

Historical scoring ASSUMES the parent's stop is known when it happens (full tape, real time). That is not the
system's state today: on the free one-exchange feed a stop can be seen 16 minutes late (ICCM), and the re-entry
would already be over. Running this on the current thin feed is unsupported, whatever the result. ICCM and every
other reviewed forward example (all live trades from 2026-11-10) are outside the sample: the code reads only
sessions before 2026-07-01 and stops if anything later reaches it.

### A4. Attrition, reconciled (training, no result read)

| Step | Count | Left out at this step |
|---|---|---|
| Parents (first event of the stock-day, no news F6, not a repeat F8, sessions before 2026-07-01) | 944 | |
| Parent stopped inside its 60 minutes | 210 | 734 not stopped |
| Bars unbroken from the stop to the trigger | 189 | 21: more than 5 minutes without a bar (a halt or missing data) |
| Trigger within 60 minutes | 188 | 1: no trigger |
| Entered | 170 | 18: invalidation closer than 5% (13), entry price outside $1-50 (2), no bar within 5 minutes (2), entry bar outside the hours (1) |

The 170 entries: 87 before 2025-10-01 and 83 from it; 148 different symbols; 125 different sessions.

### A5. How the one run is read (the question is economic)

The primary comparison is the existing strategy against the existing strategy plus one re-entry, on the same 944
parent stock-days, one position each, the re-entry at the parent's size. All results are fractions of one
position's notional after assumed costs (the parent's estimated round-trip spread plus a 0.5% locate, charged in
full again on the re-entry).

| Output | Definition |
|---|---|
| Existing / with re-entry, per parent | Mean of the parent's registered net over the 944; the same plus the re-entry's net where one was entered |
| Added per parent, per stopped parent, per re-entry | Sum of re-entry nets divided by 944, by 210 (abstentions count as zero), by 170 |
| Stopped parents | Their mean with and without the re-entry: the first loss is in both |
| Combined stock-day tail | For the 944 stock-day results with and without the re-entry: the 1% quantile, the mean of the worst 5% (48 stock-days), the single worst, and the count below -30% |
| Re-entry tail | The same three measures on the 170 re-entries; how many were stopped again and their mean |
| By path (named before any result) | Kept squeezing / reversed / both / neither: stops, re-entries, mean, stopped again |
| Capital | Position-minutes of the 944 parents; position-minutes the re-entries add; the most re-entries in one session |
| Costs | The mean again with the spread cost x 1.5 (spreads after a 20% squeeze are likely wider than at the parent's entry; reported, not a gate). The stock-loan rate is not modeled |
| Sensitivity | The mean and n with the 5% minimum distance at 3% and at 8% (reported, never used to choose) |

Definitions the gates use:

- **Fixed halves.** Sessions before 2025-10-01, and sessions from 2025-10-01 (the day `prereg_fade_later_alerts`
  used). Fixed days, never the median of the results. An empty half is not a positive half.
- **Tail quantile ("worst 1%").** The 1% quantile with linear interpolation between order statistics (numpy's
  default). With 170 re-entries it lies between the second-worst and the third-worst trade (position 1.69,
  counting the worst as 0), and it is reported beside the worst and the mean of the worst 5% (9 trades) for that
  reason.
  With 944 stock-days it lies near the 10th worst.
- **Gaps.** A stop is covered at max(level, the open of the bar that reached it): an opening gap through the level
  is in the result. A move through the level inside a bar is covered at the level; a halt that reopens inside a
  later bar is covered at that bar's open. Fills, quotes and sizes are not modeled.
- **Uncertainty.** Two bootstraps of the re-entry mean, 10,000 resamples each, seed 20261207: whole sessions
  resampled (several stocks squeeze on the same day), and whole symbols resampled (the same stock returns). The
  lower bound is the smaller of the two one-sided 95% bounds. Both are reported.

PASS needs all seven; anything else is FAIL, or INSUFFICIENT DATA when the first is not met:

| # | Gate |
|---|---|
| 1 | At least 100 re-entries |
| 2 | Mean net of the re-entries above 0 (equal to: the strategy with the re-entry above the strategy without) |
| 3 | The lower bound (smaller of the session and the symbol bound) above 0 |
| 4 | Both fixed halves positive |
| 5 | No calendar month above 50% of the total |
| 6 | Re-entry 1% quantile not below -27% (20% stop + 5 points of opening gap + about 2% of costs) |
| 7 | Stock-day 1% quantile with the re-entry not more than 5 points below the same quantile without it (the allowance the exit studies used: "no worse than champion - 5 pts") |

Gate 7 is there so that a positive average cannot carry a clearly worse cumulative tail. The count of stock-days
below -30% and the mean of the worst 5% are reported beside it either way.

### A6. Limits of a sample this small (stated before the result)

170 re-entries on 125 sessions and 148 symbols, 87 and 83 in the halves. If one re-entry's result varies by about 12
points (an assumption; the real figure is in the result), a true average below roughly 1.5 points cannot be told
from zero. A half of 85 is weaker still. The 1% quantile of 170 rests on two trades. A pass would be a reason to
look at an untouched sample, and nothing more; a fail would not prove that no post-stop setup exists, only that this
one did not pay.

### A7. One run, no variants, no automatic held-out

Training is run once. No threshold, definition or variant is changed after the result is seen, pass or fail. The
`holdout` command is removed: after a pass, an evaluation set is chosen with the owner and the result goes back to
him first. Candidates, none opened:

| Candidate set | What has already been read from it |
|---|---|
| 2026-07-01 to 2026-10-29 (the fade's held-out period) | Each parent's own 60-minute result, by many studies. The bars after a stop, never for this question. Not untouched as a period |
| Stops of live paper trades from 2026-11-10 | Reviewed one by one in the playbook (ICCM, JLHL, CHGA, BFRG and others): outside validation |
| Stops from the next session on, recorded only | Nothing. Untouched, and slow: about one stop in five trades |

Unrelated sealed studies are not touched by any of this.

### A8. Independent check before the run

An independent reviewer (not the author of the code or of this file) read the module, the study script, the tests
and this amendment on 2026-12-07 with the instruction to falsify, and without scoring any real data. Grade: sound; no
defect that blocks the run. Confirmed by reading and by synthetic probes: no decision reads an unfinished bar and no
re-entry is decided before the stop bar is complete; the parent's stop is the registered rule on the same bars; every
gated element of A2 and A5 matches the code (expiry, entry limit, gaps, last entry including half days, stop level,
abstentions, cover at max(level, open), costs, stressed spread); the population is training only, F6 and F8 applied,
and asserted; the script refuses without the approval line and refuses a second run; there is no held-out command.

Three low findings, each corrected before the run, none of which changes a definition above:

| Finding | Before | After |
|---|---|---|
| An empty SECOND half passed the halves gate (the empty first half already failed) | `min` of a mean and a missing value returned the mean | each half must be above zero; an empty half fails either way (test added). It could not occur on this sample: A4 fixes 87 and 83 entries |
| A5 said the 1% quantile of 170 lies between the worst and the second-worst | wording wrong; the operative definition (numpy linear) was always exact | corrected in A5 to "between the second-worst and the third-worst (position 1.69)"; the code is unchanged |
| A parent whose bars were missing from the store was dropped from the per-parent means | denominator could silently be under 944 | such a parent stays a parent with its registered result and no re-entry (test added). On this sample no parent lacks bars (0 of 944), so no figure moves |

The attrition counts of A4 were run again after these corrections and are unchanged (no outcome read).

A fourth correction came from the test gate, not from the reviewer: the test of the refusal started the real `dev`
command, which is safe only while the approval line is absent. With the line written it failed in a checkout that
holds no data, before reading anything, so nothing was scored. It now exercises both refusals (not approved; already
run once) on temporary copies and can never start a scoring run.

## Result (training, run once, 2026-12-07 22:49 ET, main `57653b6`): FAIL

Files: `reports/post_stop_reentry/dev.json` and `dev_events.csv` (written once), trial ledger
`post-stop-reentry-2026-12-07-dev`. The script refuses a second run. No threshold was changed and no variant was run.

**The re-entry's own results (170 entries; fractions of one position, after assumed costs and the locate charge).**

| Measure | Result |
|---|---|
| Mean net | -0.004% (before costs +1.42%) |
| Share above zero | 44.1% |
| Lower 95% bound of the mean | -2.20% by symbol, -1.98% by session |
| Fixed halves | +1.55% before 2025-10-01 (87); -1.63% from it (83) |
| Stopped a second time | 86 of 170 (50.6%), mean -14.21% |
| 1% quantile / mean of the worst 5% (9) / worst | -21.75% / -21.56% / -21.75% |
| Mean with the spread cost x1.5 | -0.47% |
| Capital | 6,086 position-minutes added to 47,057 (+12.9%); at most 4 added in one session |
| Minimum distance 3% / 8% (for the record, not a choice) | n 183, +0.14% / n 146, +0.18% |

| Path after the parent's stop (hindsight classes, described before the run) | Stops | Re-entries | Mean net | Stopped again |
|---|---|---|---|---|
| Reversed | 104 | 90 | +5.66% | 28 |
| Kept squeezing | 47 | 37 | -9.90% | 32 |
| Neither | 35 | 26 | -5.09% | 14 |
| Both | 24 | 17 | -0.71% | 12 |

The trigger does not tell these apart: it fired on 188 of 189, and what it gained on the stocks that reversed it
gave back on the ones that did not.

**Gates.**

| Gate | As the run wrote it | With the corrected baseline (below) |
|---|---|---|
| At least 100 entries | pass (170) | same |
| Mean above zero | FAIL | same |
| Lower bound above zero, session and symbol | FAIL | same |
| Both fixed halves positive | FAIL | same |
| No month above half of the total | FAIL (the total is not positive) | same |
| Re-entry 1% quantile not below -27% | pass (-21.75%) | same |
| Stock-day 1% quantile within 5 points of the existing strategy | pass, on a wrong baseline | FAIL (-42.47% against -21.75%) |

Four gates fail on the re-entry's own results. The verdict does not depend on the correction.

**A defect in the run's baseline, found after the run; corrected beside the file, not over it.** The script read the
parent's result from `gross_60` of the trade file, which is the 60-minute result WITHOUT the 20% stop. The fade's
registered result with its stop is `net` of `reports/fade_news/dev_events.csv`. So every "existing strategy" figure
in `dev.json` (mean per parent, stock-day tails, stopped parents' mean, days worse than -30%) describes a strategy
with no stop and is wrong; the seventh gate was read against it. The stop detection itself is right: the 210 stops
the script found are exactly the 210 stop results of the registered record. The re-entry's results and gates one to
six never used that column. The independent check (A8) did not catch it, and neither did the tests, which used
made-up parent results. `reports/post_stop_reentry/dev_correction.json` holds the corrected read, computed from the
run's saved events and the registered results; the candidate was not scored again. The script now reads the
registered result (test added); `dev.json` is left as written.

> Correction of 2026-12-08, beside the paragraph above and not over it: "the 60-minute result WITHOUT the 20% stop" and
> "describes a strategy with no stop" are wrong about the column. `gross_60` is the return of BUYING the alert. The
> baseline of `dev.json` was the opposite side of the fade, with no stop. Section "Closure" has the evidence. The
> corrected table below does not change.

| Per parent stock-day (944) | Existing strategy | Existing plus one re-entry |
|---|---|---|
| Mean net | +2.772% | +2.772% (added: -0.001%) |
| 1% quantile | -21.75% | -42.47% |
| Mean of the worst 5% (48) | -22.49% | -39.19% |
| Worst | -31.17% | -48.13% |
| Stock-days worse than -30% | 1 | 78 |
| Stock-days worse than -40% | 0 | 20 |
| Stopped parents (210), mean | -21.59% | -21.59% |

On the 170 stock-days that re-entered, the first loss averaged -21.50% and the two together -21.51%; the 86 stopped
twice averaged -35.74% together.

**Reading.** On training the re-entry added nothing to the average and doubled the worst stock-days: one in two
re-entries was stopped again. This is the failure the owner's brief named beforehand ("Do not let a positive re-entry
average conceal substantially worse cumulative tail risk"); here the average was not even positive.

**What this does not prove.** It is one definition on one sample, read once. It does not show that no post-stop
setup exists; it shows that this one, defined before the result, does not pass. It does not show the first stop was
wrong or right. The 3% and 8% rows are within noise of zero and are not candidates. The scoring assumed timely
full-tape stop detection, which the current feed does not have.

**Next decision (the owner's).** Recommended: close it. A failed training run gives no reason to open any evaluation
set, and none was opened. The held-out period, the sealed studies and the live record are untouched. A different
post-stop idea would need its own distinct hypothesis and registration, not a variant of this trigger.

## Closure (2026-12-08, owner): failed, closed, and one bounded integrity check

Owner, 2026-12-08: "Close the tested post-stop re-entry candidate as failed. Record the result, failure mechanisms,
and corrected parent-accounting defect. Do not open held-out data or search nearby trigger variants." The candidate
is closed. No held-out data was opened, no nearby trigger was tried, and `dev` cannot run again.

**Why it failed (training, one run; the figures are in "Result").**

| Mechanism | Evidence |
|---|---|
| The trigger does not select | It fired on 188 of 189 stops with unbroken bars. It is a timing rule; it carries no information about which stops reverse |
| It cannot tell a reversal from a squeeze beforehand | Where the stock went on to reverse the re-entry made +5.66% (90 trades); where it kept squeezing it lost -9.90% (37). The two are only known afterwards |
| One in two re-entries is a second stop | 86 of 170, averaging -14.21% each |
| No average to pay for the tail | Mean net -0.004% a re-entry; lower bound -1.98% (sessions) and -2.20% (symbols); second fixed half -1.63% |
| The stock-day tail roughly doubles | 1% quantile -21.75% to -42.47%; stock-days worse than -30% from 1 to 78 of 944 (corrected table) |

**The defect, described correctly.** The run read each parent's result from `gross_60` of
`reports/telegram/trades_pooled_first.csv`. That file belongs to the long alert test, and the column is
`px / p0 - 1` (`scripts/telegram_alert_test.py`, `attach_trades`): the 60-minute return of BUYING the alert. Less
the short's costs, that is what `dev.json` shows as the "existing strategy": the opposite side of the fade, with no
stop. On 2026-12-07 this was written up as "the 60-minute result WITHOUT the 20% stop", which named the missing stop
and missed the direction. The evidence, from the run's own saved events: `dev.json` gives the existing strategy
-7.61% a parent and the stopped parents +9.93%, where the fade's registered record gives +2.77% and -21.59%; on
the 734 parents that never stopped, the saved figure has the opposite sign to the registered short result on 723
and the same sign on 8 (correlation -0.97). The mistake in the description is mine. It changes no number of the
corrected table, which never used that column.

**The check (`scripts/post_stop_reentry_check.py`, run 2026-12-08; output
`reports/post_stop_reentry/dev_correction_check.json`).**

| Question | Finding |
|---|---|
| Does the corrected table use stopped parent results? | Yes. Its parent figure is `net` of `reports/fade_news/dev_events.csv`, the fade's registered result. Of the 210 parents the run found stopped, 201 sit at exactly -20% before costs and 9 are worse (the bar opened through the level; worst -29.93%); none is better. Of the 734 not stopped, none is at or below -20% (worst -14.77%) |
| Consistent sizing? | Yes. Every figure is a fraction of one position's notional; the re-entry is at the parent's size (section 4, A5); a stock-day is the parent plus its re-entry, an abstention adding zero |
| Costs? | Parent: the registered net already has the estimated round-trip spread and the 0.5% locate taken (the 201 exact stops confirm both, with the same spread the run used). Re-entry: gross less the same spread less 0.5% again, on 170 of 170. Both are ASSUMED costs; the stock-loan rate is not modeled |
| Does a second, independent computation reproduce it? | Yes. All figures of `dev_correction.json` (means, both tails, the counts below -30% and -40%, stopped parents, the 170 re-entered stock-days, the 86 stopped twice) are reproduced to 1e-12 |

**Provenance.** Nothing the run wrote was changed. A revision is a new file beside the old one.

| File (`reports/post_stop_reentry/`) | Written | SHA-256 (first 16) | What it is |
|---|---|---|---|
| `dev.json` | 2026-12-07 22:49 ET, by the single run | `938eeca746cd9a26` | The run as written. Its "existing strategy" block is the buy side, wrong |
| `dev_events.csv` | 2026-12-07 22:49 ET, by the single run | `5bd605ab888b1140` | One row a parent. Its `parent_net` column is the defective figure and is left as written; the re-entry columns are the run's scoring |
| `dev_correction.json` | 2026-12-07 22:50 ET | `54a73af0ff46b5f0` | The corrected per-parent table. Its `defect` sentence carries the 2026-12-07 description (no stop; the direction is not said) and is left as written |
| `dev_correction_check.json` | 2026-12-08 | `5a468e9c0d2f92b3` | This check, with the full hashes of the three files above and of the registered results |
| Trial ledger row `post-stop-reentry-2026-12-07-dev` (database) | 2026-12-08 03:49 UTC, by the single run | - | The run's figures as written, the wrong baseline block included; left as written |

**A correction of a reporting calculation, not another evaluation.** The correction joins two files that already
existed (the run's saved events and the registered results) one to one and adds. It reads no price bar, evaluates
no trigger, entry or exit, has no parameter that could be chosen, and leaves every re-entry row as the run scored
it. The check script imports nothing of the study (a test holds it to that). The candidate was scored once.

**Did the same defect reach anything else?** No other reported research and no authoritative record.

| Looked at | Finding |
|---|---|
| Every script that reads `trades_pooled_first.csv` (20) | 19 take only identity, entry time, entry price, cost or split columns, then score the short from bars with its stop (`alert_fade_test.score`, or their own scorer) or read the registered `net`. The twentieth is this study |
| Any use of the long test's result columns (`gross_5/15/60`, `net_5/15/60`) outside the long test | One other place: `scripts/fade_later_study.py` renames `gross_60` to `gross` only if its table has no `gross`. Its table always has one (its own short score), and its saved events carry both columns. The branch was never taken; no reported figure came from it. Left as written (a closed study's script) and recorded here |
| `src/` (everything that trades, settles, reports or serves the site) | No reader of the file |
| The live record, the settled replay, the execution ledger, the registered reviews | None reads the file; none changed |

**Still true.** The scoring assumed timely full-tape stop detection, which the current feed does not have. ICCM and
the other reviewed live stops were never in the sample. A different post-stop idea would need its own hypothesis
and registration.
