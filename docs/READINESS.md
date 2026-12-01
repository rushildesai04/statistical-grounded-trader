# Path to a live launch: the blockers, in the order they bind (2026-12-01)

One working list. Each blocker: what is verified, the smallest next action, what it costs or needs, how we know it is
cleared, and what can proceed now. Updated when a line changes, not on a schedule.

**Where things stand.** A live launch is not economically justified today: no book shows a positive result after
costs on a record that could have been traded (`docs/findings/economic_assessment_2026-11-27.md`). The plumbing
blockers below are real and several can be cleared cheaply, but clearing all of them would still leave blocker 1.
The plan therefore has two tracks: reach the decision on blocker 1 as fast and as cheaply as the registered reviews
allow, including the decision to stop; and in parallel remove the obstacles that cost nothing, so that a positive
answer is not followed by months of integration.

Three kinds of record are kept apart throughout:

| Kind | What it is | Where it exists today |
|---|---|---|
| Internal simulator | prices estimated from quotes and prints; no order exists anywhere | both alert books (shorts, longs), the megacap books |
| Broker paper orders | real order objects at a broker's paper venue; fills are the broker's simulation | only the monthly 60/40 rebalance (`scripts/rebalance_passive.py --execute`, Alpaca paper) |
| Real orders | a broker's live venue | none; the Schwab pilot code has never been enabled |

## 1. Evidence of economic viability (the binding blocker)

| | |
|---|---|
| Verified | Shorts: the one rule that passed a test (+1.12% a trade) reads +0.11% forward on 120 alerts and negative as traded; shorts with no exclusion flag priced at real quotes lost in the pre-cohort record (an observation, not a confirmation). Longs: negative in every record, tests included. Registered cohort since 2026-11-23: 6 of 50 shorts and 7 of 30 longs priced so far (counts only) |
| Smallest next action | none that speeds a registered sample without changing it. The reviews read themselves: early looks at 25 shorts / 15 longs, reviews at 50 / 30; the forward record of every alert at 300 (about early January); the sealed limit-order test at its 30th event; owner review Fri 2026-12-18 |
| Cost / access | none |
| Cleared when | the owner's own gate: 300 live paper trades with a result above zero after costs; before that, a registered review that says KEEP on the executable record |
| Proceeds now | the registered measurements, nightly. No new strategy search (option A, to 2026-12-18) |
| Decision points | 2026-12-18 review; each early look. A RETIRE at a review ends the corresponding book's path to launch |

What would shorten the wait without touching a rule: more of the alerts that qualify actually reaching the record.
Two were lost on 2026-11-30 alone because the one-exchange feed showed no print (blocker 2).

## 2. Market data: real-time full tape

| | |
|---|---|
| Verified | The runner's keys are on the vendor's free plan: real-time for one exchange only; the full tape refused when younger than 15 minutes. Observed cost of that on 2026-11-30: a stop seen 81 s and 3 min 39 s after the tape; two qualifying shorts not entered because that exchange had no print while the tape traded heavily; a long bought on a base that did not exist on the tape. The no-cost recorder (Stage 0) ran one full session and was switched off by its own check (one timing figure outside its limit) |
| Smallest next action | **owner:** send the prepared support message (eligibility of a paper-only login, whether paper keys get the full tape, classification and declarations, permitted use, billing) |
| Cost / access | $99 a month if bought; nothing before the answers. Alternative with no data fee: the Schwab developer app (blocker 3), which also gives market data, at the price of a weekly login |
| Cleared when | written answers received; then a probe from the runner returns full-tape latest trade, quote and bars on every pre-open check for a week; then the registered trial criteria of `proposal_realtime_feed_shadow_2026-11-27.md` |
| Proceeds now | nothing on our side until the answers arrive |
| Decision point | buy one month, use Schwab's data, or stay on the free feed and accept its record as a lower bound on what a full-tape book would have traded |

## 3. Broker and order integration

| | |
|---|---|
| Verified | Code exists and is tested without a broker: a Schwab adapter with token store, ledger and order mapping; a pilot for the alert short (approval before entry, a broker-held stop 20% above the fill, a cover ladder, a daily loss stop, deterministic order ids so a restart resumes). It has never run against a broker. No Schwab credentials exist on the machines; Schwab has no sandbox, so its first run would be real orders. There is no real-order path for longs. Alpaca paper keys exist and already place paper orders for the monthly 60/40 |
| Smallest next action | a **broker-paper integration test of the short's order lifecycle at Alpaca paper** (scope below). It needs the owner's word because it submits orders, even though they are paper |
| Cost / access | none for Alpaca paper. Schwab: the owner registers a developer app (Accounts and Trading + Market Data) and logs in weekly; no fee |
| Cleared when | on 10 sessions: every simulated entry produced one accepted or one explained-rejected paper order; every filled short had a resting stop within 5 s; every exit cancelled the stop before covering; a restart mid-trade resumed without a duplicate order; nightly reconciliation of broker paper positions and fills against our ledger showed no unexplained difference |
| Proceeds now | the test's code can be written and reviewed against the broker's documentation without submitting anything |
| Decision point | approve order submission at the paper venue: yes / no |

**Scope of the broker-paper test, prepared, not run.** For each short the internal simulator enters: a sell-short
limit at the paper venue for the same shares; on fill a buy stop 20% above the fill; on the simulator's exit, cancel
the stop and cover. Recorded per order: accepted or rejected with the broker's reason (not shortable, price test,
size), the times, the paper fill. What it can show: that our orders are well-formed, that rejects are handled, that
a stop rests at a broker instead of in our loop, that the ledger reconciles, that restarts are safe. What it cannot
show: real borrow, real queue position, real fills. A paper fill is the broker's simulation and is never reported as
a result of the strategy.

## 4. Borrow and order feasibility for shorts

| | |
|---|---|
| Verified | A broker's public stock-loan list is stored every 15 minutes since 2026-11-04 and stamped on every alert; presence on that list is not a locate, and a once-a-day list is not a valid stand-in (24% of listed names were off the list by the alert). No source of point-in-time locate prices exists without an account. The sealed limit-order test (whether a short under the price test can be sold at the offer) runs nightly from 2026-12-01; the sizing inputs it lacked are recorded from 2026-12-01 |
| Smallest next action | none on our side beyond the running records. The missing fact is a real locate quote at the alert; it needs a broker account with a locate desk |
| Cost / access | **owner:** a funded margin account at a broker that quotes locates; locate fees only if a locate is actually bought |
| Cleared when | on 30 alerts, the broker's locate answer (available, fee) at the alert is recorded beside the list's state, and the fee is inside the cost the registered test assumed, or the test is re-read with the real fee |
| Proceeds now | the registered borrow split of the forward record (about 300 alerts, early January) |
| Decision point | open such an account before or after the short book's early look (25 trades) |

## 5. Protective exits

| | |
|---|---|
| Verified | Every stop today is a software check on a one-exchange feed. It fires (WFF 2026-11-30: 11 s after its source print) but its source can be late or absent (81 s and 3 min 39 s after the tape that day). That is monitoring, not protection. The short pilot's code places a stop at the broker after the fill; never exercised |
| Smallest next action | the broker-paper test of blocker 3, which exercises exactly this |
| Cost / access | none (paper); needs the same approval |
| Cleared when | the criteria of blocker 3 for stops; and for a live launch, no position without a resting broker stop for longer than 5 s |
| Proceeds now | with blocker 3 |

## 6. Reconciliation

| | |
|---|---|
| Verified | Three records per trade every night (live estimate, settled replay on official candles, execution model on official quotes), reconciled so that every settled trade is held once; the decision record complete on five sessions in a row; a parallel calculation beside the ledger for the average-price condition code from 2026-12-03. Not verified: any reconciliation against a broker's own statement, because no broker order exists for the alert books |
| Smallest next action | part of the broker-paper test: nightly comparison of the paper venue's positions and fills with our ledger |
| Cleared when | 10 sessions with no unexplained difference |

## The daily models' live bars: not equivalent to the test, and why it does not move a decision today

The daily (megacap) books decide live on one exchange's minute bars and were tested on the full tape. Declaring that
in the registration made it visible; it did not make the two the same. The forward record answers "what does the
model earn as actually run on the data it actually has", which is the deployable question only if a deployment used
the same feed; it is not the backtest's question, and a forward shortfall cannot be split between model and feed.
How often the two feeds disagree on a decision has not been measured. Measuring it would not change a readiness
decision now: those books are measurement only, and none is a launch candidate before the alert books are decided.
It becomes worth measuring the day one of them is considered for real money, or disappears as a question if the full
tape is bought (blocker 2).

## Owner actions, exactly

| # | Action | Cost | Unblocks |
|---|---|---|---|
| 1 | Send the prepared support message to the data vendor | none | blocker 2 |
| 2 | Say yes or no to submitting PAPER orders at Alpaca for the broker-paper test | none | blockers 3, 5, 6 |
| 3 | Register a Schwab developer app (Accounts and Trading + Market Data) and enter its key in your own terminal | none; a weekly login | blocker 3 for real orders later; a no-fee data path for blocker 2 |
| 4 | Decide whether to open a margin account with a locate desk now or after the short book's early look | account funding; locate fees only when used | blocker 4 |
| 5 | Feed recorder: stays off. Re-enabling is only worth deciding once action 1 has an answer |  | blocker 2's trial |
