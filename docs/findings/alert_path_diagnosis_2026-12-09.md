# Where the alert books lose: decision chain, timing and direction (2026-12-09)

Owner, 2026-12-09: "Determine where the system loses its advantage, if it has one, and pursue concrete improvements.
Do not stop at 'the rule was followed', 'expected variance', or another polished narrative."

Basis: the registered diagnostic `alert-path-diagnostic-v1` (`prereg_alert_path_diagnostic_2026-12-09.md`, committed
and pushed at 12:15 ET before any of its figures existed; harness `scripts/alert_path_diagnostic.py`), run once per
period on 2026-12-09, plus the registered record named where it is used. The harness first reproduced the published
baseline exactly: development 2,345 of 2,345 events (mean +0.97%), forward 184 of 184.

Periods: DEV = 2025-01-03 to 2026-06-30 (2,345 events, 354 sessions; explored for months, so nothing on it confirms
anything). FWD = 2026-10-30 to 2026-12-08 (190 events on 27 sessions, 184 with a scoreable hour). The held-out period
was not read. Nothing was computed by the price-test flag. Square brackets are 95% intervals by session bootstrap.
All figures are per event, as a share of the entry price; none is a broker fill.

## 0. The answer first

| Question | Answer |
|---|---|
| 1. Where is the expected return lost? | **Longs: at the choice of direction.** After these alerts the price falls on average. Buying loses before costs at every horizon, in both periods, with intervals that exclude zero. No entry, size or exit rule downstream can repair a negative gross drift. **Shorts: nowhere in particular, because there is little to lose.** The short has a gross drift of about +2.4% a trade (rule, DEV). The spread (0.89%) and the ASSUMED locate (0.5%) take 1.4 of it. What is left (+0.97%) is smaller than any one of: the cost of the stop (0.83), a four-point change in the stop-out share, or the best 5% of trades |
| 2. What supports that? | Section 2: eleven possibilities, each with its comparison and interval. Four are supported, seven are not shown |
| 3. What is unresolved? | Whether the short's drift still exists (FWD rule gross +1.67% [-0.87%, +4.26%]) and whether it can be executed (a share listed is not a locate). Both are already the subject of registered forward decisions; neither can be answered sooner by analysis |
| 4. Engineering corrections done | The model-written trade review now says it was written after the trade and selected nothing (section 1.2). The corrections of the same day's offer-entry rollout are PR #282 |
| 5. The highest-value experiment | **None new is justified on this alert universe.** The two questions that matter for the short are already registered with fixed endpoints (section 5). A new condition on the same alerts would be a further cut of explored data. Two changes are proposed instead: stop engineering the long book and let its registered review end it or keep it; and screen any future source with this harness before a rule is built on it |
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

The long book runs the same alerts through setups (base break and the others) and buys. Its chain differs at the
direction stage only in the sense that matters: section 2, possibility 3.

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
| 1 | The alert arrives after the useful move | run-up in the 15 minutes before posting; then the long from the entry | run-up +16.0% [+15.3%, +16.8%]; long gross at 5 / 15 / 30 / 60 min: -1.34% / -1.70% / -2.28% / -3.20% | run-up +20.1% [+17.5%, +22.9%]; long gross -3.13% / -3.77% / -2.42% / -3.59% | **SUPPORTED for a buyer.** The up-move is over when the alert posts |
| 2 | The alert marks activity, not a tradable direction | the average best point in each direction inside the hour against the average drift | best point for a short 14.6% below the entry, best point for a long 16.2% above it; drift at the hour 3.2% down; 55% of rule shorts end above zero | 17.6% below, 20.2% above; drift 3.6% down; 50% above zero | **Mostly so.** The price travels about as far each way. There is a direction (down), and it is about a fifth of the travel |
| 3 | The system takes the wrong side, or trades when it should abstain | long net at each horizon | -2.23% [-2.61%, -1.87%] at 5 min to -4.10% [-4.96%, -3.28%] at 60 | -4.07% [-5.54%, -2.46%] at 5 min; -4.52% [-7.50%, -1.27%] at 60 | **SUPPORTED for the long book.** Every interval is below zero in both periods |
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
hidden. No statement here rests on them.

Two harness fixes were made after the registration and before any new figure was read, both found by the baseline
reconciliation (commit c18077b): a JSON type error, and six forward events with no regular-hours window that the
published record leaves unscored and the harness now leaves unscored too.

## 3. What the path looks like (the same events, both directions)

| Net of its own costs | 5 min | 15 min | 30 min | 60 min | close |
|---|---|---|---|---|---|
| DEV short (spread and 0.5% locate) | -0.05% [-0.41%, +0.30%] | +0.30% [-0.23%, +0.82%] | +0.89% [+0.16%, +1.59%] | +1.81% [+1.00%, +2.64%] | +1.46% [-0.96%, +3.54%] |
| DEV long (spread) | -2.23% [-2.61%, -1.87%] | -2.59% [-3.13%, -2.06%] | -3.18% [-3.91%, -2.47%] | -4.10% [-4.96%, -3.28%] | -3.74% [-5.74%, -1.44%] |
| FWD short | +1.70% [-0.01%, +3.09%] | +2.34% [-0.13%, +4.46%] | +0.98% [-1.90%, +3.86%] | +2.15% [-0.92%, +5.13%] | +1.76% [-4.15%, +6.70%] |
| FWD long | -4.07% [-5.54%, -2.46%] | -4.71% [-6.97%, -2.33%] | -3.36% [-6.23%, -0.43%] | -4.52% [-7.50%, -1.27%] | -4.13% [-9.21%, +1.63%] |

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

| | |
|---|---|
| Decision changed | not a trading rule: where the engineering goes, and what ends the book |
| Why | section 2, possibilities 1 and 3. The direction is the loss. Entry price, quote age and cost accounting (the last four rounds of work) cannot change the sign of the drift |
| Evidence against | the live long book trades setups, not every alert; a setup could select the exceptions. Every setup tested did not (`prereg_long_setups_2026-11-10`), and the live record is -2.3% a trade |
| Rule | none added, none removed. The book keeps opening paper longs at the test size under its registered rules, and every setup keeps being replayed nightly |
| Baseline and validation | the registered long review (`exec_baseline_2026-11-21` section 6): the first 30 modeled longs from 2026-11-23, 10 today. RETIRE at an average at or under 0. KEEP needs an average above 0 and a lower bound above -1%. One early look at 15: pause under -3% |
| Frequency and tail | unchanged until the review. At the test size (about $500) a long that loses 3% is about $15 |
| What changes today | on the owner's word only: no further long-book rule, entry or pricing work unless it fixes a defect in a record. The open long decisions of the same day (D1 to D5, `long_offer_entry_corrections_2026-12-09`) stay the owner's; none of them can change the sign of the drift |

The evidence alone supports ending the long book now. The owner's standing instruction (2026-11-18) is that longs
stay on, and a registered review exists; so the proposal is to finish that review without spending more on the
book, not to switch it off. That choice is the owner's (section 6, L).

### 5.2 A screen before any rule is built on a source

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

- A shorter hold for the short. FWD's first five minutes look good (+1.70% net); DEV's are -0.05%. Choosing a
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
| The source itself | if S1 drops the short, this alert channel has no supported use on either side and further cuts of it stop (`economic_assessment_2026-11-27` section 6 said the same) | | replaced by nothing until a source passes the screen of 5.2 |

## 7. What this does not show

- That the short has an edge, or that it has none. FWD is 184 events with intervals of five points.
- Anything about execution beyond one broker's listing: no locate, no fee, no fill.
- Any exit. Best points, horizons without a stop and "stopped then right" are descriptions of paths.
- Anything about the held-out period or the price-test class: neither was read.
- Why the mix of alerts changed, or that the change caused the forward result.
