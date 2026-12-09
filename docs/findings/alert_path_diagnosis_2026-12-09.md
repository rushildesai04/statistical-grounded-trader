# Where the alert books lose: decision chain, timing and direction (2026-12-09)

Owner, 2026-12-09: "Determine where the system loses its advantage, if it has one, and pursue concrete improvements.
Do not stop at 'the rule was followed', 'expected variance', or another polished narrative."

Basis: the registered diagnostic `alert-path-diagnostic-v1` (`prereg_alert_path_diagnostic_2026-12-09.md`, committed
and pushed at 12:15 ET before any of its figures existed; harness `scripts/alert_path_diagnostic.py`), run once per
period on 2026-12-09, plus the registered record named where it is used. The harness first reproduced the published
baseline exactly: development 2,345 of 2,345 events (mean +0.97%), forward 184 of 184.

| Period | Sessions | Events | Scored by the registered rule | Note |
|---|---|---|---|---|
| DEV | 2025-01-03 to 2026-06-30 (354) | 2,345 | 2,345 | explored for months: nothing on it confirms anything |
| FWD | 2026-10-30 to 2026-12-08 (27) | 190 | 184 | the 6 others are alerts of the half day 2026-11-27 whose entry bar falls after that day's 13:00 ET close: no regular-hours price follows the entry, the published forward record leaves them unscored, and so does this. Run-up, delay and mix use all 190 (the alerts were posted). Every outcome figure (horizons, rule, path, trimmed means) uses the 184. **Corrected the same day:** the first version of the horizon rows used 190, see "Correction" in section 2 |

The held-out period was not read. Nothing was computed by the price-test flag. Square brackets are 95% intervals by
session bootstrap. All figures are per event, as a share of the entry price; none is a broker fill.

**What this document can and cannot say.** It describes where the present results come from on the population it
measured. It proves no cause. Each "SUPPORTED" below means a named comparison whose interval excludes the
alternative, on that population, under that entry and those costs; nothing more.

**Decisions taken on it (owner, 2026-12-09, after reading it).** Recorded in section 8. Sections 5 and 6 are kept as
they were proposed, with each superseded line marked.

## 0. The answer first

| Question | Answer |
|---|---|
| 1. Where is the expected return lost? | **Longs: at the choice of direction, on the population tested.** That population is every first alert of a tested kind, bought at the registered entry bar and held to a fixed horizon. Direction (gross, before any cost): the average move after the entry is down at every horizon in both periods; the interval excludes zero at every horizon on DEV and at 5, 15 and 60 minutes on FWD (not at 30 minutes or the close). Return (net of the modeled spread): negative with an interval below zero at every horizon on DEV and at 5, 15 and 60 minutes on FWD (not at 30 minutes or the close). What this does not prove: a negative unconditional drift does not show that no selective long rule could work. It shows that a selective rule must overcome it, and the selective rules evaluated so far (the long setups of section 4) did not. **Shorts: nowhere in particular, because there is little to lose.** The short has a gross drift of about +2.4% a trade (rule, DEV). The spread (0.89%) and the ASSUMED locate (0.5%) take 1.4 of it. What is left (+0.97%) is smaller than any one of: the cost of the stop (0.83), a four-point change in the stop-out share, or the best 5% of trades |
| 2. What supports that? | Section 2: eleven possibilities, each with its comparison and interval. Four are supported, seven are not shown |
| 3. What is unresolved? | Whether the short's drift still exists (FWD rule gross +1.67% [-0.87%, +4.26%]) and whether it can be executed (a share listed is not a locate). Both are already the subject of registered forward decisions; neither can be answered sooner by analysis |
| 4. Engineering corrections done | The model-written trade review now says it was written after the trade and selected nothing (section 1.2). The corrections of the same day's offer-entry rollout are PR #282 |
| 5. The highest-value experiment | **None new is proposed on this alert universe.** The two questions that matter for the short are already registered with fixed endpoints (section 5). A new condition on the same alerts would be a further cut of explored data. Two changes are proposed instead: stop engineering the long book and let its registered review end it or keep it; and screen any future source with this harness before a rule is built on it |
| 6. What would make us adopt, reject, replace or retire | Section 6: the fixed numbers, already registered, with the count today and the expected date |

## 1. The decisions, not the explanations

### 1.1 The chain, stage by stage (short book; DEV figures unless marked)

| Stage | Specification | Evidence it rests on | Contribution to the outcome |
|---|---|---|---|
| Alert | a parsed message of a tested kind from one channel; first of its stock that day | `prereg_telegram_alerts_2026-10-29` | arrives after a run-up of +16.0% [+15.3%, +16.8%] in the 15 minutes before it (FWD +20.1%) |
| Information available | alert kind and time, company news lookup, beta, prior alerts, IBKR's listing, a free-feed print | stored on the row at the decision (`reason`, `entry_evidence`, `news_*`, `beta`, `ib_*`) | decides abstention only. The news gate is the one input with a visible split on DEV (no news +1.84% [+0.93%, +2.78%], news 0.00% [-0.89%, +0.90%]); that split was found on seen data and is a forward shadow, not evidence |
| Trade or abstain | gates, in order: hours, first event, no company news, beta under 3, no repeat in 7 days, a print within 5 minutes, price $1 to $50, shares listed, book on | news and repeat gates from train plus held-out splits (seen data); beta and borrow from the registration | FWD: 48 of 190 events taken. Taken shorts: rule net -0.29% [-4.92%, +4.36%]; all events +0.24% [-2.48%, +2.97%]. A difference is not shown |
| Direction | short, fixed | `prereg_alert_fade_2026-11-01` | the only side with a positive gross drift: short +3.20% at 60 minutes without a stop, long -3.20% |
| Entry | the first print inside the first minute at or after the alert + 10 s (`live-entry-v2`) | the registration's entry bar | price rises a further +2.28% [+1.91%, +2.71%] between posting and that bar. Live entries were 0.58% below the registered price on average, median 0.00% (48 shorts, [-1.19%, +0.03%]): a cost is not shown |
| Sizing | 5% of the book, held at a quarter by the drift guard since 2026-11 | owner decisions | scales the result; changes no expectation |
| Management | none inside the hour except the stop | exits that react to a bounce were tested and lost (playbook 3.4, 4) | the rule keeps 16% of the average best point (FWD 9.5%). A best point is a description, not an exit |
| Exit | stop 20% above the entry, else the 60th minute | exploration on training, then the registration | the stop costs 0.83 of gross (3.20% without, 2.37% with) and removes the worst cases (-78% on training, playbook section 3 point 8). 24.7% of events are stopped; 25% of those would have ended in profit at the hour |
| Costs | modeled spread 0.89% a round trip; locate 0.5% ASSUMED | spread checked against real quotes on 2,925 fades (playbook 3.16); the locate has no evidence | 1.39 of the 2.37 gross: 59% |

The long book runs the same alerts through setups (base break and the others) and buys a selected subset. This
diagnostic measured buying EVERY event at the entry bar, not the setups; the setups' own evidence is the earlier
registered tests and the live record (section 4).

### 1.2 Which explanations existed before the trade

| Explanation | When it is made | Made by | Used in the decision? |
|---|---|---|---|
| the row's `reason`, `entry_evidence`, `entry_rule`, the decision record | at the decision | a deterministic rule | yes: it IS the decision |
| the entry and exit texts | at the decision | built from those stored fields ("recorded reason only", owner 2026-12-08) | no: a report of it |
| `conf`, the scenario fields (`scen_*`), what-if fields (`wh_*`) | at the alert | deterministic functions | **no.** Shown beside the trade; they gate and size nothing (`fade.py`: written, never read by `_enter`) |
| the "Luna review" on the trade page (what went right, best visible exit, the warning visible at the time) | after the trade closed | a language model, with the outcome in front of it | **no, and it never was.** It was not labelled as hindsight on the page. Fixed in this change: the box and its copied text now say "Written after the trade closed, knowing the outcome. It selected nothing" |
| the loss reviews in the playbook, section 5 | after the session | me | no. They classify; where one named a "cause", that was a reading after the fact, and the playbook already forbids a rule from a single trade |

So: every alert trade was selected by a fixed rule, and no persuasive text chose a trade. The risk the owner names
is real in the other direction: the reviews read as if they explained the result, and "best visible exit" in
particular describes a point that 79% of all fades show (section 2, possibility 5), winners and losers alike.

## 2. The eleven possibilities, each with its comparison

| # | Possibility | Comparison | DEV | FWD | Reading |
|---|---|---|---|---|---|
| 1 | The alert arrives after the useful move | GROSS direction: run-up in the 15 minutes before posting; then the long from the entry, before costs | run-up +16.0% [+15.3%, +16.8%]; long gross at 5 / 15 / 30 / 60 min: -1.34% [-1.68%, -0.99%] / -1.70% [-2.25%, -1.15%] / -2.28% [-2.95%, -1.57%] / -3.20% [-4.04%, -2.34%] | run-up +20.1% [+17.5%, +22.9%]; long gross -2.33% [-3.90%, -0.73%] / -3.00% [-4.97%, -0.91%] / -1.60% [-4.19%, +1.05%] / -2.80% [-5.59%, -0.10%] | **SUPPORTED for a buyer at the entry bar, as a statement about direction:** on average the up-move is over when the alert posts (FWD at 30 minutes: not shown) |
| 2 | The alert marks activity, not a tradable direction | the average best point in each direction inside the hour against the average drift | best point for a short 14.6% below the entry, best point for a long 16.2% above it; drift at the hour 3.2% down; 55% of rule shorts end above zero | 17.6% below, 20.2% above; drift 2.8% down; 50% above zero | **Mostly so.** The price travels about as far each way. There is a direction (down), and it is about a fifth of the travel |
| 3 | The system takes the wrong side, or trades when it should abstain | NET return: the long at each horizon after the modeled spread (a separate statement from row 1: this one includes costs) | -2.23% [-2.61%, -1.87%] at 5 min to -4.10% [-4.96%, -3.28%] at 60; close -3.74% [-5.74%, -1.44%] | -3.26% [-4.69%, -1.60%] at 5 min; -3.92% [-5.91%, -1.84%] at 15; -2.53% [-5.06%, +0.27%] at 30; -3.73% [-6.35%, -0.89%] at 60; close -3.33% [-8.25%, +2.22%] | **SUPPORTED for buying every event at the entry bar:** the interval is below zero at every horizon on DEV and at 5, 15 and 60 minutes on FWD (FWD at 30 minutes and the close: not shown). The live long book buys a selected subset by setup rules; its own record is the registered review (section 6, L), not this row |
| 4 | The entry price consumes it | posting to the registered entry; live entry against the registered one | +2.28% further up before the entry (this helps a short and hurts a long) | +3.10% [+1.79%, +4.48%]; live shorts 0.58% under the registered price, median 0.00% [-1.19%, +0.03%] | Not shown for the short. For a long it is part of 1 |
| 5 | The price moves in favour only briefly | minute of the hour's low; share of events 5% or more in favour at some point | low at minute 22 (median); 79% show 5% or more; of those, 30% end at zero or worse | low at minute 16; 84% show 5% or more; of those, 40% end at zero or worse | Not shown as a fault of the rule: the short's gross grows with time (1.34 / 1.70 / 2.28 / 3.20). Almost every fade shows a "best exit"; that is the path, not a missed profit |
| 6 | The stop is badly matched to the movement | average worst point of a short; stopped trades that would have ended in profit | worst point +16.2% [+15.2%, +17.2%], larger than the average best point (14.6%); 24.7% stopped, 25% of those right in the end | worst point +20.2%; 29.9% stopped, 29% of those right | A known trade-off, not a defect: without the stop the mean is higher (+0.83) and the worst cases reach -78% (training, playbook section 3 point 8) |
| 7 | Costs consume a gross opportunity | gross against net | rule gross +2.37% [+1.70%, +3.05%], net +0.97% [+0.33%, +1.57%] | gross +1.67% [-0.87%, +4.26%], net +0.24% [-2.48%, +2.97%] | **SUPPORTED in part.** Modeled costs take 59% of the gross in DEV. Real borrow cost is unknown and not in any figure |
| 8 | A few trades make the average | mean net without the best 1% and 5% of events | +0.97% becomes +0.47% without the best 23 trades and **-1.00%** without the best 117; without the worst 117 it is +2.23% | +0.24% becomes -0.31% without the best 2 and -1.92% without the best 9 | **SUPPORTED.** The middle 90% of DEV trades sum to +4.6 points over 2,111 trades (+0.2% each). The mean is the difference of two fat tails |
| 9 | Live eligibility selects another population | taken shorts against all events | not applicable | taken: run-up +14.6% against +20.1% for all; rule net -0.29% against +0.24%, intervals of nine points | Not shown. The taken ones are the calmer alerts; a worse result is not established |
| 10 | The source or the market differs from development | the mix of events before any outcome | $1 to $2: 27.8% [25.9%, 29.7%]; run-up of 30% or more: 12.8%; NEWS kind: 14.2%; "resumed": 12.5%; "gaining momentum": 3.7% | $1 to $2: 43.2% [34.8%, 51.8%]; 21.1% [15.3%, 26.7%]; 7.4% [3.9%, 11.6%]; 18.9% [14.3%, 23.7%]; 11.6% [7.3%, 16.1%] | **SUPPORTED that the mix changed** (hypothesis U3, never measured before): cheaper stocks, bigger runs, more halt-resume and momentum alerts. Whether that changed the outcome is not shown |
| 11 | No stable edge has been established | everything above | net +0.97%, lower bound +0.33%, on data the rule was shaped on | net +0.24%, interval from -2.5% to +3.0% | **This is the state of the short book.** Not disproved, not established |

By borrow listing (FWD, the events with a stamp): listed at IBKR 86 events, rule net -0.23% [-4.51%, +4.22%]; none
listed 33 events, -1.20% [-5.84%, +3.43%]; no stamp 71 events, +1.58% [-2.36%, +5.98%]. The earlier hypothesis
that the short's profit sits in stocks with no shares to borrow rested on three small, overlapping observations
(`economic_assessment_2026-11-27` section 5); on every forward event with a stamp it is not shown, in either
direction. Median listed fee 45% a year: a listing and a rate, not a locate and not a charge.

Three figures outside the registered table were computed while reading the output, by mistake: DEV rule net by
half-year (+1.1%, +1.8%, +0.5%), the average absolute 60-minute move (DEV 14.7%), and the correlation of the
15-minute run-up with the short's 60-minute result (DEV 0.06). They are reported so that nothing looked at is
hidden. No statement here rests on them. They are exploratory: seen once, outside any registration, on explored
data. None of them can be cited as validation for a later choice (a period split, a volatility bound, a run-up
condition); a rule built on one of them would need its own registration and data it has not seen.

**Correction (2026-12-09, afternoon; a defect in the first version of this document).** The owner asked for the
190 forward events against the 184 scored to be explained. The explanation exposed an error: the six unscored
events are alerts of the half day 2026-11-27 whose entry bar came after the 13:00 ET close. The harness had no
regular-hours price after those entries and, for the fixed horizons only, fell through to "the last close", a
price from BEFORE the entry. It reported six "long results" of -11% to -45% at every horizon. The forward horizon
rows therefore overstated the long's loss and the short's gain by about 0.8 points:

| FWD figure | First version (190, six invalid) | Corrected (184) |
|---|---|---|
| long net, 5 min | -4.07% [-5.54%, -2.46%] | -3.26% [-4.69%, -1.60%] |
| long net, 30 min | -3.36% [-6.23%, -0.43%] | -2.53% [-5.06%, +0.27%] |
| long net, 60 min | -4.52% [-7.50%, -1.27%] | -3.73% [-6.35%, -0.89%] |
| short net, 5 min | +1.70% [-0.01%, +3.09%] | +0.90% [-0.71%, +2.32%] |
| short net, 60 min | +2.15% [-0.92%, +5.13%] | +1.37% [-1.48%, +4.01%] |

What changes in the reading: on FWD the long's net interval at 30 minutes now includes zero (it did not before).
What does not change: every DEV figure (no DEV event has an entry after its close); the registered rule's figures
in both periods (+0.97%, +0.24%); the path, trimmed-mean, strata, mix and timing figures. The harness now gives
such an event no horizon figure, with a test; the test that had encoded the error on flat bars is corrected. The
forward period was re-run with the corrected harness; the first run's outputs are kept beside it
(`reports/alert_path/fwd_run1_original.json`). A deterministic correction of a reporting defect, not a second
evaluation: no definition, horizon or stratum was changed.

Two harness fixes were made after the registration and before any new figure was read, both found by the baseline
reconciliation (commit c18077b): a JSON type error, and six forward events with no regular-hours window that the
published record leaves unscored and the harness now leaves unscored too.

## 3. What the path looks like (the same events, both directions)

| Net of its own costs | 5 min | 15 min | 30 min | 60 min | close |
|---|---|---|---|---|---|
| DEV short (spread and 0.5% locate) | -0.05% [-0.41%, +0.30%] | +0.30% [-0.23%, +0.82%] | +0.89% [+0.16%, +1.59%] | +1.81% [+1.00%, +2.64%] | +1.46% [-0.96%, +3.54%] |
| DEV long (spread) | -2.23% [-2.61%, -1.87%] | -2.59% [-3.13%, -2.06%] | -3.18% [-3.91%, -2.47%] | -4.10% [-4.96%, -3.28%] | -3.74% [-5.74%, -1.44%] |
| FWD short (184 scored) | +0.90% [-0.71%, +2.32%] | +1.57% [-0.59%, +3.51%] | +0.17% [-2.42%, +2.73%] | +1.37% [-1.48%, +4.01%] | +0.97% [-4.79%, +5.95%] |
| FWD long (184 scored) | -3.26% [-4.69%, -1.60%] | -3.92% [-5.91%, -1.84%] | -2.53% [-5.06%, +0.27%] | -3.73% [-6.35%, -0.89%] | -3.33% [-8.25%, +2.22%] |

These horizons have no stop. They describe the path; none is a candidate exit and none is chosen. The registered
rule (20% stop, 60 minutes) is the +0.97% and +0.24% of section 2.

The shape, in words: the alert posts after a 16 to 20% run. The stock usually goes on up for a few minutes (half
of the hour's highs come inside ten minutes; the average worst point for a short is 16% above the entry), then
falls. A short has to sit through the squeeze to get the fall. A long buys into the last minutes of the run.

Timing on the live path (FWD rows): an alert is received 12 s after posting at the median (90th percentile 46 s);
a live short is entered 58 s after posting at the median; the registered entry bar starts 44 s after posting. The
delay is not where the result is lost.

## 4. Was the earlier research comparable? An evidence map

| Earlier result | Same alerts and information? | Same direction and entry? | Same costs and risk control? | Stands? |
|---|---|---|---|---|
| Buying the alert loses in every cell (`prereg_telegram_alerts_2026-10-29`) | yes | long at the entry bar | spread; no stop | yes, and this diagnostic reproduces it on the forward period |
| Long setups all lose (`prereg_long_family`, `prereg_long_setups`, trader rules, bot replay, live, real quotes) | yes, plus the free feed for the live ones | the book's own entries | yes | yes. Seven records, one sign |
| A later or a limit short entry does worse (`prereg_fade_entry_seconds`, `prereg_fade_limit_entry`) | yes | short, later or higher | yes | yes. The squeeze in section 3 does not contradict it: a limit above fills on the squeezes that continue |
| Exits that react to a bounce lose (`prereg_fade_exits`, hold, time cut, profit lock, passive exit) | yes | short at the registered entry | yes | yes. The 16% capture is the cost of waiting for a second leg that is, on average, there |
| Fading spikes we detect ourselves loses (`prereg_self_fade`) | **no**: our own detector, not the channel | short | yes | stands for our detector only. It says the channel's selection carries the drift; it does not say the channel still does |
| News kills the fade; price, time of day, jumpiness sort it | yes | yes | yes | found after looking at train and held-out. Running as forward shadows to 300 trades. Not evidence yet |
| The profit is in stocks that cannot be borrowed | three small, overlapping samples | yes | listings from one broker's file | a hypothesis. On all forward events with a stamp it is not shown (section 2) |

Established: the long side has a negative gross drift on this source. The short side had a small positive one on
the data it was built on.

Uncertain: whether the short's drift persists, and whether a real account could have sold these shares at the
alert, at what cost.

The question with the greatest potential to change the economics: **can the short be executed, in the stocks where
its drift is, at a total cost under about 2 points a trade?** If not, no rule on these alerts matters. If so, the
drift's persistence is the second question, and it needs several hundred more trades whatever is done.

## 5. Two changes proposed

### 5.1 The long book: stop building on it; its registered review decides it

*Decided by the owner on 2026-12-09: choice A (section 8).*

| | |
|---|---|
| Decision changed | not a trading rule: where the engineering goes, and what ends the book |
| Why | section 2, possibilities 1 and 3. The direction is the loss. Entry price, quote age and cost accounting (the last four rounds of work) cannot change the sign of the drift |
| Evidence against | the live long book trades setups, not every alert; a setup could select the exceptions. Every setup tested did not (`prereg_long_setups_2026-11-10`), and the live record is -2.3% a trade |
| Rule | none added, none removed. The book keeps opening paper longs at the test size under its registered rules, and every setup keeps being replayed nightly |
| Baseline and validation | the registered long review (`exec_baseline_2026-11-21` section 6): the first 30 modeled longs from 2026-11-23, 10 today. RETIRE at an average at or under 0. KEEP needs an average above 0 and a lower bound above -1%. One early look at 15: pause under -3% |
| Frequency and tail | unchanged until the review. At the test size (about $500) a long that loses 3% is about $15 |
| What changes today | on the owner's word only: no further long-book rule, entry or pricing work unless it fixes a defect in a record. The open long decisions of the same day (D1 to D5, `long_offer_entry_corrections_2026-12-09`) stay the owner's; none of them can change the sign of the drift |

The owner's instruction of 2026-11-18 was that longs stay on, and a registered review exists; so the proposal is
to finish that review without further strategy work on the book, not to switch it off. That choice is the owner's
(section 6, L).

### 5.2 A screen before any rule is built on a source

*Owner, 2026-12-09: NOT adopted as a rule. It stays a research proposal (section 8). The "three times cost" line
and the "first use" line below are withdrawn; they are kept so the record shows what was proposed.*

| | |
|---|---|
| Decision changed | whether a source or an event type gets a rule, a book or engineering at all |
| Why | 109 registrations were written, most of them on this one alert universe. A one-day look at both directions with costs would have shown at the start that longs had no gross drift and that the short's was about the size of its costs |
| Rule | a source is screened with `scripts/alert_path_diagnostic.py` (or its measure functions) on its development events before any rule is registered: both directions at 5, 15, 30, 60 minutes and the close, each with its costs; the path; the mean without the best 5% of events. A direction goes forward only if its gross drift at some registered horizon is at least **three times** its full modeled cost with an interval above that cost, and its mean without the best 5% is above zero |
| Why three times | on these alerts the short's gross was 1.7 times its modeled cost (2.37 against 1.39), and the forward record has not shown that margin since. The number is a judgment proposed before any new source is looked at, not a fit; it is a rule only once the owner approves it |
| Evidence against | a screen cannot see a conditional edge (one that exists only inside a subset). That is accepted: a subset found afterwards is exactly what has not held up here |
| On this universe | the short fails the screen (1.7 times; -1.00% without the best 5%). The long fails it outright. So no new rule is proposed on these alerts |
| First use | the stock-loan event source (`prereg_borrow_scan_forward_2026-11-18`): 237 events recorded, decided once at 300 of one kind. Nothing of it is read before then; the screen is applied at that decision, not earlier |

### 5.3 Considered and not proposed

- A shorter hold for the short. FWD's first five minutes are +0.90% net [-0.71%, +2.32%]; DEV's are -0.05%. Choosing a
  horizon from this table is what the registration forbids, and the earlier hold tests are comparable and negative.
- A later or a limit entry to sell into the squeeze. Tested, comparable, negative (section 4).
- Trading only where shares are listed. Not shown to differ; it is already a registered forward decision.
- Skipping the calm alerts the live gates now select. A difference is not shown (possibility 9).
- Inverting anything. The long side is not a mirror of the short: it pays no locate and still loses 4% at the hour.

## 6. What decides adopt, keep, replace or retire (all fixed before today, except L and S3)

| | Rule | Today | Expected |
|---|---|---|---|
| S1. Short, every alert, forward replay (`alert_fade_forward.decision`) | at the first month-end with 300 or more: DROP at a mean at or under 0; KEEP at a lower 95% bound above 0; otherwise continue to 600 | 184, mean +0.24% | about 7 events a session: 300 near 2027-01-04, so the decision is at the 2027-01-29 month-end unless 2026-12-31 reaches 300 |
| S2. Short, executable cohort on real quotes (`exec_book`) | at 50: RETIRE at an average at or under -2%; KEEP needs above 0 and a lower bound above -2%; otherwise extended once to 100 or 2027-02-26. Early look at 25: pause under -5% | 16 of 50, 10 sessions | count only until due |
| S3. Short, the access question | proposed here, the owner's to accept: if by the S1 decision no broker has confirmed a locate at the alert for these stocks at a known cost, the short book is called "not executable as tested" in every report, whatever S1 and S2 say | no locate has ever been confirmed; listings only | needs the broker steps already prepared (`locate_feasibility_2026-12-02.md`) |
| L. Long, registered review | at 30: RETIRE at an average at or under 0; KEEP needs above 0 and a lower bound above -1%. Early look at 15: pause under -3% | 10 of 30, 7 sessions | choices: **A** finish the review, no further engineering (recommended, consistent with the registration); **B** end the book now on the evidence of section 2 |
| The source itself | if S1 drops the short, this alert channel has no supported use on either side and further cuts of it stop (`economic_assessment_2026-11-27` section 6 said the same) | | the stock-loan source is decided by its own registration, unchanged (section 8) |

## 7. What this does not show

- A cause. The comparisons say where the present results come from on the measured population; none of them
  establishes why the alerts behave this way, or that they will go on doing so.
- That no selective long rule on these alerts could work. The unconditional drift is negative; the evaluated
  selections lost; other selections are untested, and none is proposed.

- That the short has an edge, or that it has none. FWD is 184 events with intervals of five points.
- Anything about execution beyond one broker's listing: no locate, no fee, no fill.
- Any exit. Best points, horizons without a stop and "stopped then right" are descriptions of paths.
- Anything about the held-out period or the price-test class: neither was read.
- Why the mix of alerts changed, or that the change caused the forward result.

## 8. The owner's decisions on this document (2026-12-09, afternoon)

| # | Decision | What it means here |
|---|---|---|
| L | **A.** "Complete the registered review, including its early-pause condition. Stop further strategy refinements on this alert-based long approach. Continue necessary correctness, recording, and operational fixes." | the long book keeps trading on paper under its registered rules. At 15 modeled longs: pause if the average is under -3%. At 30: retire at an average at or under 0; keep needs above 0 and a lower bound above -1%. Today 10 of 30 |
| | "The registered retirement criteria remain authoritative. An earlier instruction against recommending shutdown must not override a subsequently approved retirement rule." "If it fails, retire it under the defined process. Do not preserve it indefinitely because the implementation is correct." | the instruction of 2026-11-18 no longer stands against the review: when the review says pause or retire, that is what is reported and done |
| S | The screen of 5.2 is "a research proposal, not a proven standard". "Three times modeled cost is an arbitrary margin unless justified." Removing the best 5% is a stress test, not a rejection rule: it "could exclude approaches intentionally dependent on rare large winners" | no screen is in force. Nothing is accepted or rejected by it |
| | For a future source, defined beforehand: point-in-time event construction and realistic eligibility; gross and net opportunity under explicit cost scenarios; liquidity, borrow and capacity constraints; dependence on exceptional events and tail losses; multiple-testing treatment across directions and horizons; independent validation and a bounded research budget | each future source gets its own registration with these six items, approved before any evaluation |
| | "Keep the stock-loan source's existing 300-event registration unchanged. Do not bolt new pass/fail criteria onto it or inspect sealed results early." | `prereg_borrow_scan_forward_2026-11-18` decides that source by its own text, once, at 300 events. Counts only until then |
| X | "Use 'execution feasibility not established' while broker approval, order feasibility, or costs are unresolved." | the label of the short book today, in place of the proposed S3 wording |
| | "A missing confirmed locate does not by itself prove every short was impossible; broker arrangements differ. Conversely, listed shares and a positive replay never establish an executable edge." "When evidence shows the specific assumed order was invalid or unavailable, say 'not executable as modeled' for that case." | "not executable as modeled" is said per trade, on evidence about that order (for example a price-test restriction in force); never of the book as a whole |

Next economic milestone, in the owner's words: "evidence at the registered reviews plus usable broker/data access".
No further filter, no restart of a failed research line.
