# The single read of `short-ssr-limit-v1`, and the direction of development it decides (2026-12-25)

Registration: `prereg_short_price_test_limit_2026-11-22.md` with Amendments 1, 2 and 3. Read once, by the owner's
word ("Read it"), with the registered command `python /app/scripts/ssr_limit_read.py --confirm-single-read` on the
runner as the job user, at 23:02 ET on 2026-12-25. The command left its marker (`READ_DONE`, "read on 2026-12-25")
and refuses a second run. The complete output was written to a file on the runner before anything was looked at
(`reports/ssr_limit/read_2026-12-25.json`, 21,016 bytes, SHA-256 `f89327da...4623f`; the sealed file's own hash is
stored beside it) and copied to the workstation with the same hash. Nothing was rerun.

Every figure below carries the registration's label: **locate assumed 0.5%**. That charge is an assumption with no
data behind it.

## 1. Verdict, as registered

| Question | Answer |
|---|---|
| May a follow-up be proposed? | **NOT ESTABLISHED: the figures are incomplete** |
| Fixed research size arm ($5,000 an event) | NOT ESTABLISHED (incomplete) |
| Operational size arm | **INCONCLUSIVE** (not assessable: a missing record, not a result). It cannot pass and is not reported as failed |
| Sample | 30 of 30 events, all 30 measured, 11 sessions (2026-11-23 to 12-08); 0 arrived late; 0 possible selector defects recorded by the walk |

Criteria, each one:

| Criterion | AS WRITTEN | AS SPECIFIED |
|---|---|---|
| At least 15 full fills among the 30 | met (24) | met (19) |
| Per-alert lower bound above 0, unfilled at 0, locate 0.5% | **unknown** | **unknown** |
| The same with the locate at 1% (Amendment 2) | **unknown** | **unknown** |
| The same three under the operational size (Amendment 3) | not assessable | not assessable |

Unknown is never a pass. The fill counts being met changes nothing: the governing figure does not exist, and the
operational arm could not have passed whatever the fixed arm showed (the registration said so before any outcome
existed). The fixed arm's fill counts are not converted into anything. By the registration, "the class stays labelled
... and the question is closed": no follow-up may be proposed from this study.

## 2. Fixed research size, all 30 events (baseline latency 1 s)

| | AS WRITTEN | AS SPECIFIED | Labelled sensitivity: a trade AT or above the limit |
|---|---|---|---|
| Fills | 24 of 30 (80%) | 22 of 30 (73%) | 27 of 30 (90%) |
| Full / partial | 24 / 0 | 19 / 3 | 27 / 0 |
| Filled events whose exit is unresolved | 3 | 1 | 4 |
| Net per FILLED trade (resolved exits only) | **-0.00%** | **-0.01%** | +0.98% |
| Net per EVENT, unfilled at 0 (the governing figure), and its lower bound | unknown | unknown | unknown |
| Net per EVENT, unfilled at its bar-priced would-have, and its lower bound | unknown (4 events without a value) | unknown | unknown |
| Share of fills stopped | 29% | 32% | 30% |
| Worst trade | -27.73% | -27.73% | -27.73% |
| Best three trades' share of the total | not defined (the total is not positive) | not defined | 4.6 times the total |
| Median spread at the order | 0.84% | 0.84% | 0.84% |
| Break-even locate charge (mean; lower bound) | unknown | unknown | unknown |
| Every locate level (0.5%, 1%, 2%, 5%), charged on shares sold and on every order | unknown at every level | unknown at every level | unknown at every level |

Stress latency of 5 s (labelled, never the result): fills 21 (AS WRITTEN), 19 of which 17 full (AS SPECIFIED); net
per filled trade **-1.76%** under both; stopped 29% / 32%; worst -27.24%. Four seconds of delay cost about 1.75
points a filled trade.

### The 13 events on the lendable list at the decision (Amendment 1: every figure repeated)
The only complete set of figures. Thirteen events, far too few to establish anything.

| | AS WRITTEN | AS SPECIFIED | Sensitivity (at or above) |
|---|---|---|---|
| Fills (all full) | 9 of 13 | 9 of 13 | 10 of 13 |
| Net per filled trade | +5.42% | +5.42% | +2.86% |
| Per event, unfilled at 0: mean; lower bound | +3.75%; **-1.96%** | +3.75%; **-1.97%** | +2.20%; -3.83% |
| Per event, unfilled at would-have: mean; lower bound | +1.53%; -4.97% | +1.53%; -4.98% | +1.61%; -4.88% |
| Stopped; worst trade | 11%; -21.16% | 11%; -21.16% | 20%; -21.16% |
| Best three trades' share of the total | 108% | 108% | 185% |
| Break-even locate: mean; lower bound | 5.92%; none (the bound is negative at 0) | 5.92%; none | 3.36%; none |

Locate sensitivity on these 13 (per event, unfilled at 0; mean, then lower bound):

| Locate | On shares sold, AS WRITTEN | On every order placed, AS WRITTEN | On shares sold, AS SPECIFIED | On every order, AS SPECIFIED |
|---|---|---|---|---|
| 0.5% | +3.75%; -1.96% | +3.60%; -2.15% | +3.75%; -1.97% | +3.60%; -2.15% |
| 1% | +3.41%; -2.28% | +3.10%; -2.65% | +3.40%; -2.29% | +3.10%; -2.65% |
| 2% | +2.72%; -2.99% | +2.10%; -3.65% | +2.71%; -3.00% | +2.10%; -3.65% |
| 5% | +0.64%; -5.12% | -0.90%; -6.65% | +0.63%; -5.12% | -0.90%; -6.65% |

The lower bound is below zero at every charge, including 0.5%. The whole positive total is three trades. On this
subset the unfilled events' would-have results were negative on average (the per-event mean is lower with them than
without), so no adverse selection of fills is visible in it; with four unfilled events that says very little.

## 3. Operational size
All 30 events are NOT ASSESSABLE: for 16 the book's value at the decision was not recorded at the time (only a
present-day reconstruction exists), for 14 no weight was recorded (the book never sized the alert). INCONCLUSIVE, as
the registration predicted on 2026-11-30. No economic conclusion is drawn from this arm, in either direction.

## 4. Why the figures are incomplete: an error in the variant's selector (mine)
Looked at after the read, statuses only, nothing re-measured:

| Event | Decided (ET) | Recorded reason |
|---|---|---|
| MNDR 2026-11-27 | 14:15 | filled at or after the last exit time |
| VESI 2026-11-27 | 14:50 | the same (AS WRITTEN: no fill) |
| EVRL 2026-11-27 | 15:21 | the same |
| FCUV 2026-11-30 | 14:50 | nothing traded after the cover order |

2026-11-27 was a half day: the market closed at 13:00 ET. The variant's membership check used the fixed hours 09:30
to 15:44 and admitted three alerts that arrived after the close. The frozen fade itself refused them (its rows read
"outside 09:30-12:59") and the forward record does not hold them, so by the registration's own population they were
never events of the frozen fade. That is a defect in the code I wrote for the variant; the walk's defect record did
not catch it because it checks late data, not the calendar. The registration forbids repairing a sample after the
fact, and nothing was repaired: the three stay among the 30 and make the governing figure unknown. FCUV is a
different case (no print after the cover order, consistent with a halt) and would have left the figure unknown alone.

This does not change the answer. With all four resolved the operational arm would still be inconclusive and the
follow-up condition still not established.

## 5. The label this class now carries (the registered use of the result)
"Not sellable as the baseline assumes. At a limit at the offer (locate assumed 0.5%): filled 24 of 30 as written, 22
as specified (19 in full); -0.00% / -0.01% per filled trade with a resolved exit; per alert not established."
Price-test shorts stay out of the baseline's average and out of both registered samples. No gate, size or order of
any book changes.

## 6. What the read means economically
- The class was chosen after 23 flagged events were seen at +10.7% bar-priced. Sold the only way it may be sold, the
  filled trades made nothing (-0.00%), three in ten were stopped, and four more seconds of delay turned that into
  -1.76%. The registration expected this: a limit at the offer fills when buyers are lifting it.
- The high-fee cohort's paper profit sits in the same class (`high_fee_point_in_time_2026-12-25.md`: 404 of 463
  points on alerts with the restriction in force). The populations differ (all restricted alerts here; high-fee
  alerts there) and the two results are not pooled. Together they say one thing: the part of the fade that looks
  best on bars is the part that cannot be sold as the bars assume, and the one registered measurement of selling it
  legally did not find the profit.
- The 40 high-fee alerts without the restriction (+0.64%) are **not** established executable trades either. They lack
  this one obstacle. A granted locate, liquidity at the size, the price obtained and the fill are all still
  assumptions there, and +0.64% before any of them is not distinguishable from nothing.

## 7. Direction of development: decision

| Direction | Evidence | Verdict |
|---|---|---|
| A feasible restriction-compliant short execution | This read: 0% per filled trade at the offer, -1.76% at 5 s, lower bound negative on the 13 listed events, registered question closed. The registration rules out other limit prices without a new registration, and no data suggests one | **No.** Closed |
| Better selection among unrestricted names | +0.64% on 40 alerts before borrow, liquidity and price frictions; the fade as traded -1.06% a trade (77 settled, profit factor 0.86); low-fee alerts -2.6% to -3.2%; entry-minute range a median 7% of price; listing under half within 30 minutes for a third of high-fee alerts; the channel is dark until 2027-01-04, so a prospective sample grows by about one unrestricted high-fee alert a day | **No new work.** The registered high-fee read keeps running untouched; nothing is added |
| **A different family with realistic execution economics** | Liquid large-cap books fill where they are modelled: below | **Yes** |

Measured for this decision (one pass, `cap78`, runner, 2026-12-25): for every stored order of the four megacap books
that has a 15:52 ET minute bar in the store (250 of 479 orders on full sessions; 18 sessions; the other 229 have no
such bar stored and are not estimated), the price at 15:52 against the close print the book booked.

| | Megacap books (liquid names) | Alert fade (small caps) |
|---|---|---|
| Decision price against the booked price | +1.6 bp average cost (standard error 2.7 bp by order, 5.7 bp by session): not different from zero. Typical difference 21 bp either way, 67 bp at the 90th percentile | entry-minute range: median 7.01% of price, 16.8% at the 90th percentile |
| Borrow | none needed for the long-only book | listing halves within 30 minutes for 33% of high-fee alerts; zero for 14 of 69 |
| Order legality | none in question | 27 of 67 high-fee alerts under the short-sale restriction |
| Size against the market | a few thousand dollars in the most liquid stocks | $10,000 is over 5% of the entry minute's volume in 19 of 65 |

So in the liquid books the simulated result is, to within about two basis points on average, the result an order
sent at the decision would have had; in the fade the simulated result is not obtainable for most of its profit.
The limits of this measure: a bar's opening print is not a quote at size; the side of each order is inferred from
the change in the stored target; 229 orders have no stored bar; three plan-mode orders of the rehearsal (-1.6 bp
weighted) are the only ones marked at a live quote.

What this does NOT say: that the liquid books make money. Their evidence is unchanged from
`strategy_recommendation_2026-12-19.md`: the turn-of-month SPY rule is the only one that passed a registered test on
unseen data (+0.258% a window); the megacap model books are "best observed, not supported" (no registered verdict
before 2027-04-30; the long-only book +0.18% over 28 sessions). The decision is about where the remaining unknown
is. In the fade two things are unknown, the edge and whether it can be captured, and the second has now been
measured unfavourably twice. In the liquid books one thing is unknown, the edge, and it is being measured by
registered forward tests that need no further building.

**Consequences, in order:**
1. No further fade machinery. The fade, the scanner capture and the registered high-fee read run on as they are, as
   records. Fixes only for demonstrated defects.
2. Execution work goes to the liquid long-only path: the Webull test-environment order lifecycle on Monday
   2026-12-28 (armed), then the megacap long rehearsal at that venue, recording intended, acknowledged and filled
   prices against the book's close.
3. The turn-of-month window of 2026-12-30 (share book and the simulated call) is observed as registered.
4. No order with real money. Nothing here changes a size, a gate or a registered criterion.

## 8. Alert long book retired (owner, 2026-12-25 night: "Retire it.")
Evidence put to the owner: 35 settled paper longs, -2.20% a trade, t -2.91, profit factor 0.27; no tested setup made
money. The switch `long_off` was set to `retired` on the runner at 23:57 ET (no long was open). Retired means: no new
long; no "seen, not traded" text, no armed text, no daily reminder; the setup the book would have opened is still
recorded and scored nightly, and the long shadow and its registered read are untouched. Back on only by the owner's
word.
