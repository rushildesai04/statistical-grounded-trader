# DRAFT, not registered and not running: an operational-size measurement of the price-test limit order (2026-12-01)

Status: **DRAFT for the owner's review.** Approved to be drafted on 2026-11-30 ("Approve drafting a separate
prospective operational-size registration—not running it yet"). Nothing in this document is built, switched on or
scheduled. No criterion of any existing registration changes because of it.

## 1. Why this draft exists

The sealed variant `short-ssr-limit-v1` (H1, `prereg_short_price_test_limit_2026-11-22.md`) asks what a short under the
price test is worth at the only price it may be sold. Its Amendment 3 requires the threshold for proposing a follow-up
to hold under two order sizes: a fixed $5,000, and the size the book itself would have used. The second cannot be
assessed for H1's 30 events: the alert's weight is recorded at the decision only for alerts the book created as
candidates, and the short book's value at the decision was never recorded at all. So H1's operational arm will be
inconclusive, and H1 by itself cannot permit a follow-up proposal whatever its fixed-size arm shows.

That gap cannot be closed for past events. It can be closed going forward, by recording the sizing inputs at the
decision. This draft says what would be recorded, what would be measured on those records, and when the measurement
would be worth running at all.

## 2. Does it have a decision of its own? (the overlap question, answered first)

The owner's condition: "Avoid another overlapping test without a distinct decision purpose."

| Question | Answer |
|---|---|
| What decision would it resolve? | Exactly one: whether a follow-up to H1 may be PROPOSED. That needs the registered threshold under both sizes on one sample; H1 can deliver the fixed arm only |
| Is it a second test of H1's hypothesis? | It uses the same order, fill models and print rules on NEW events, so yes in substance: it must never be read as a second confirmation of H1, and H1's events never enter it |
| When does it have no decision left to serve? | When H1's fixed-size arm is NOT MET at H1's single read. Then no follow-up can be proposed under any size, and this measurement should NOT be run |
| When is it worth running? | Only if H1's fixed-size arm is MET at its read. Then it is the one remaining requirement before a proposal, and it has to be met on fresh events with both sizes recorded |

**Recommendation.** Split the two parts, because they have different costs and different value:

1. **Record the sizing inputs now** (section 3). Recording only; it changes no order, size, gate or text. It is the
   prerequisite for any assessable operational size, it costs nothing to keep, and every month without it is a month of
   events that can never be assessed. It needs the owner's word because it adds fields to the live decision record.
2. **Do not register or run the measurement now.** Decide at H1's read: if the fixed arm is NOT MET, close this draft
   unused; if it is MET, register section 4 as written here, starting on events after that date.

Running it now, in parallel with H1, would be the overlapping test the owner warned against: two samples of the same
hypothesis collected at once, with the temptation to read one against the other.

## 3. The sizing inputs, recorded for every eligible event before any outcome

**Eligible event:** every alert of a tested kind that is the first of its stock that day, whatever the book then did
with it: entered, skipped, or filtered at any step (repeat of the prior week, outside the hours, news, price). The
filter that refused it is already recorded; it does not excuse the alert from having its sizing inputs written.

At the alert's decision (the moment its first decision line is written), the decision record's line would also carry,
as they stand at that instant:

| Input | What is stored | Source in the code today |
|---|---|---|
| Dollar setting | the raw flag text and the parsed dollars (or "unset": the 5% default applies) | `fade.trade_usd` |
| Drift scale | the raw flag text and the parsed multiplier | `live_monitor.scale` |
| Short book value | the value the book computes at that instant, the number of settled trades it was compounded over, and the latest settlement time among them | `fade.nav` |
| Weight | `trade_weight x drift scale`, the figure the book would fix at entry | `fade._insert` |
| Reference price | the price the share count would be computed against, with its source and time, or "none" when the book has no print | the entry reference of `fade.py` |
| Shares | the count the book's own rule gives from the above | `fade.py` (shares needed) |
| When | the write time of the line; the line is append-only | `decisions` |

Rules for the record: written before any price after the decision is known; never rewritten (a correction goes beside
it); a value that cannot be read is stored as "not read" with the reason, never as a default; the computation runs in
the same place for an alert the book refuses as for one it takes, so the record cannot depend on the outcome of the
refusal.

Cost to the live path: one extra read of two flags and of the book value per alert, at the alert's decision. It would
be measured against the loop's existing timing record before and after, with the tolerance fixed beforehand, as the
feed recorder was.

## 4. The measurement, if it is ever registered (fixed now so that nothing is chosen later)

| Element | Definition |
|---|---|
| Identifier | `short-ssr-limit-opsize-v1`; its own sealed file and its own nightly step; nothing shared with H1's file |
| Population | events selected by H1's own selector code (price-test flag at the decision, a rule-conforming event), from the first session after BOTH the recording is live and H1's read has been made; the first 30 in decision order; H1's events and any event without a recorded decision line are not candidates |
| Order, fill models, prints | identical to H1 as amended: limit at the standing offer, 60 s, AS WRITTEN and AS SPECIFIED, `print-eligibility-v1` |
| Sizes | fixed research size $5,000; operational size = the recorded shares of section 3. Two readings of one sample, never pooled |
| Figures | H1's registered figures, each under both sizes, locate assumed 0.5% with Amendment 2's sensitivities |
| Threshold | H1's, unchanged: at least 15 full fills and the per-event lower bound above 0 (unfilled at 0), under both fill models, also with the locate at 1%, **under both sizes on this sample** |
| Read | once, at the 30th event or 12 months after its first event, whichever is first; sealed until then |
| What a pass permits | proposing one independent follow-up, by the owner's decision. Not evidence of an edge; no trade, no size, no change to any book |
| What a fail or an inconclusive result means | the class keeps H1's label; the question is closed; no third measurement |

## 5. Missing data

| Missing | Status | In the figures |
|---|---|---|
| The sizing inputs of an event (the recorder failed, or a value was "not read") | NOT ASSESSABLE under the operational size: a missing record, never an unfilled order, never 0 | the event keeps its place among the 30; if any such event had eligible volume through its limit the operational arm is INCONCLUSIVE: it cannot pass and is not reported as failed |
| Quote, prints, membership | H1's statuses, unchanged ("no quote", "not measured (data)", "undetermined", "arrived late") | as in H1 |
| More than 3 of the first 30 not assessable | the measurement is stopped and reported as a failure of the RECORDING, to be fixed before any restart with a new first session | no figure is read |

## 6. Relationship to what exists

| Existing | Effect |
|---|---|
| H1 (`short-ssr-limit-v1`) | none: population, read, seal, criteria and file unchanged. This draft neither extends nor reinterprets its 30 events |
| Registered reviews of the alert books, the frozen execution ledger | none: not read, not written |
| The 300-alert forward test, the X-catalyst test, the borrow studies | none |
| The live short book | section 3 adds recorded fields to its decision lines if approved; no order, size, gate or text changes |
| Real money | none; everything stays paper |

## 7. What the owner is asked

1. **Record the sizing inputs now (section 3)?** Yes / no. My recommendation: yes; it is the only part with value
   today, and it is recording only.
2. **Hold the measurement (section 4) as a draft until H1's read**, to be registered only if H1's fixed arm is MET?
   My recommendation: yes. If you would rather close the follow-up path now and keep H1 as a label only, this draft
   is simply withdrawn.
