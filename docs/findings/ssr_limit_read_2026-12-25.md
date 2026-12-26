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

## 9. Corrections (2026-12-26, owner's review). The registered result above is unchanged and stays as disclosed

### 9.1 What the read does and does not say
Section 4 described the three after-close events as the reason exits were unresolved. That understates it. **Three
events entered a population they were not eligible for: a sample-integrity failure of the variant's selector**, not
merely an unresolved exit. The sample is not reconstructed and no more favourable sample is computed. Four separate
statements, none standing in for another:

| Statement | Status |
|---|---|
| The registered condition for proposing a follow-up | not established |
| The operational size arm | inconclusive (a missing record, not a result) |
| The fixed-size economic measurement | **incomplete**: its governing per-alert figure does not exist, and the per-filled-trade figures (-0.00% / -0.01%) rest on the filled trades with a known exit of a sample that holds three ineligible events |
| Whether every possible restriction-compliant short execution is unprofitable | **not established by this study.** It measured one order (a limit at the offer for 60 seconds) on 30 events |

Section 4's sentence "This does not change the answer" is true of the formal follow-up condition only, because the
operational arm could not pass. It is **not** a statement about the economic estimates: with a clean sample of 30
eligible events those could have been different, in either direction, and this document does not know which.
Sections 6 and 7 said the question was "closed" and gave "No. Closed" for this direction. What is closed is this
registration, by its own terms. A different restriction-compliant execution would need its own registration, on new
events, with the selector defect below repaired first; nothing in hand argues for or against one.

### 9.2 The half-day defect: repaired where the logic is reusable, and the same mistake looked for elsewhere
One helper, `fade.in_entry_window`, now answers "is this an entry minute of its own session" from the exchange
calendar (09:30 ET to 15:44, or to the minute before an early close).

| Path | Fixed 15:44 before? | Demonstrated effect | Action |
|---|---|---|---|
| Sealed variant's membership (`scripts/ssr_limit.py`) | yes | **3 ineligible events of 30** (2026-11-27) | repaired for any reuse; this registration's walk had ended, no member re-decided |
| Nightly modelled ledger's event check (`scripts/exec_ledger.py`) | yes | none: 0 of its half-day rows have an entry after 13:00 ET | repaired |
| Scanner detection (`scanner.detect`) | yes | none: 0 spikes stored after 13:00 ET on either half day | repaired |
| Live alert short book (`fade.last_entry`) | no: calendar-aware since November | its 15 post-close alerts of the two half days were refused ("outside 09:30-12:59") | none needed |
| Forward record (`telegram_alert_test`) | fixed minutes, but regular-session bars only | none: the three events are not in it | none needed |
| Megacap live decision | a separate 12:50 ET job exists for half days | orders booked on both half days | none needed |
| Registered high-fee read (`high_fee_read.first_facts`) | counts rows before 16:00 ET as regular | can only change which row's borrow fact is "first recorded" on a half day; no forward event exists yet | **left as registered**; disclosed here, to be stated at its read |

Half days checked: 2026-11-27 and 2026-12-24 (runner, `cal79`).

### 9.3 The registered label is now in the nightly report
The nightly summary's ledger line ends with the class label, built from the stored single read and nothing else
(`ssr_limit_read.label`): "price-test shorts (never counted above): not sellable as the baseline assumes; at a limit
at the offer (locate assumed 0.5%): filled 24 of 30 as written and 22 as specified (19 in full), -0.0% / -0.0% per
filled trade with a known exit, per alert not established; the registered follow-up condition was not established
(single read 2026-12-25)". No figure, sample or verdict of the read changes.

### 9.4 Liquid-stock execution: the section 7 measure understated the uncertainty
Section 7 reported 250 orders at a bar price and called the average cost "not different from zero". Two faults.

**The missing 229 were not random.** Every order through 2026-11-30 was measured and every order from 2026-12-01 was
not: the minute store on the runner holds no December files for these names. The figure was a November figure.

**A bar's opening print is not a quote.** Redone on every order with a change of target, both months, against the
national best quote standing at 15:52:00 ET (12:52 on the two half days): buys at the ask, sells at the bid, against
the close print the book booked. 500 orders, 37 sessions, 0 without a usable quote; quote age a median 0.16 s.

| | Orders | Sessions | Cost at the quote, mean | Session-bootstrap 5% to 95% | By-session sd |
|---|---|---|---|---|---|
| All four megacap books | 500 | 37 | +2.0 bp | -3.7 to +8.2 bp | 23 bp |
| November | 266 | 19 | +7.1 bp | -0.7 to +17.6 bp | 28 bp |
| December | 234 | 18 | -3.8 bp | -10.4 to +3.6 bp | 16 bp |
| Buys | 240 | 31 | **+9.5 bp** | **+0.8 to +17.5 bp** | 28 bp |
| Sells | 260 | 34 | -5.0 bp | -15.4 to +7.0 bp | 37 bp |
| Long-only book (`megacap_long`) | 152 | 25 | +7.4 bp | -2.3 to +18.4 bp | 33 bp |

Read plainly:
- The half-spread is under one basis point; the cost is not the spread. It is the move between 15:52 and the close,
  which is common to a session (9 sessions averaged worse than +10 bp, 9 better than -10 bp) and typically 19 bp an
  order either way, 71 bp at the 90th percentile.
- The two months disagree in sign. The average over both is not established to be zero or to be anything else.
- Buys cost about 9.5 bp against the close, and that interval excludes zero: on this record the names bought were
  on average lower at the close than at 15:52. The long-only book's estimate is +7.4 bp an order, above the 5 bp the
  book charges, with an interval that includes zero. Its whole result over the period is +0.18%; taking these quotes
  in place of the close would have cost it about 0.45% of the book. **Its paper result is smaller than its
  execution uncertainty.**
- The shown size at the touch covered the order's dollars in 89% of cases at the simulated book's $100,000.

What this is not: a fill. A quote at 15:52:00 is a price a marketable order could be sent at; queue position, the
order's own delay after a 15:50 decision, the closing auction's cut-off times and a real account's fees are not in
it. No order of these books has ever been sent to a broker. **Liquid megacaps are a more plausible execution
environment. They are not execution-verified, and nothing here says the strategy is profitable.** Section 7's
"direction" stands corrected accordingly: it identifies where execution is less hostile, not where an edge is.
