# Pre-registration: what is a short under the price test worth at the only price it may be sold? (variant `short-ssr-limit-v1`, 2026-11-22)

Status: REGISTERED before any outcome of this variant is computed, on any data; no code for it exists yet. The
independent review at the end was done BEFORE the freeze and changed the plan: this is now a one-time labelled
MEASUREMENT, not a test that can add anything to the baseline.

It is an execution variant of the frozen fade, not a trading rule: same alerts, same gates, same stop, same hold. It
changes only how one class of short is assumed to be sold. It has its own identifier, its own ledger file
(`reports/exec_model/variants/short-ssr-limit-v1.jsonl`) and its own lines in the decision record.

## Problem, and its exact reach
Under the short-sale price test (the stock fell 10% or more from its prior close that day or the day before) a short
may not be sold at the bid, so the baseline's assumed market sale is not a legal order and the trade is left
UNRESOLVED: 7 of 29 taken shorts, 23 of 73 forward events; 35% of the training fades carry the flag. This variant
prices THAT class only. The shorts that are unresolved for lack of listed shares (about 13 forward events with that
flag alone) need a real locate and stay unpriceable whatever this shows.

## What argues against it, stated first
- Adverse selection. An offer is lifted when buyers push the stock up, which is when a fade is wrong; the alerts that
  simply fall never fill. A sell limit 2 to 10% above the first print, for all alerts, was tested and rejected
  (`prereg_fade_limit_entry_2026-11-17`). This is a different order (at the offer, only where a market sale is not
  allowed) but the same mechanism.
- Registered after a look. The class was chosen after 23 flagged forward events were seen at +10.7% (bar-priced, as
  if sold at a trade price). The registered check on the training file found no difference by this flag (NOT SHOWN).
  So there is no evidence these shorts are better than others, and the fill rule below cannot reproduce that +10.7%:
  it came from stocks that fell, which is exactly when a limit at the offer does not fill.
- About 30 events on about 15 sessions, with single trades of +30% and -22%: far too little to establish anything.
  This is why the plan below measures and labels, and accepts nothing.

## Population (no new choices)
The forward events of the frozen fade (`alert_fade_forward.forward_events`: a tested kind of alert, first of its stock
that day), sessions from 2026-11-23, that carry the baseline's `ssr` flag at the decision and are a rule-conforming
event at that timing (price $1 to 50, 09:30 to 15:44, within 5 minutes). The first 30 such events in order. The
`no_borrow` flag is recorded and reported; it does not remove an event.

## The order, exactly
- Decision: the later of the alert's receipt and the start of the tested minute (the baseline's forward timing).
- At decision + 1 s: read the standing best bid and ask. No usable quote (none, zero, ask at or under bid): no order;
  the event is "no quote" and counts as not filled.
- A sell-short LIMIT at that ask (above the bid, so allowed under the price test), good for 60 seconds.
- FILLED at the limit price at the time of the first official trade STRICTLY ABOVE it inside those 60 seconds (a trade
  through our price; the convention of the two earlier limit studies, conservative for queue position). A trade AT the
  limit is not a fill.
- Not filled: cancelled, no trade.
- From a fill: the frozen fade. Buy stop 20% above the fill, triggered by the first trade at or above it, filled at the
  ask one second later and never better than the level; otherwise a market buy 60 minutes after the fill (or 60 s
  before the close) at the ask. A cover is a purchase: the price test does not restrict it. Locate 0.5%.

## What is reported, once
Read ONE time, at the 30th event or on 2027-02-26, whichever is first. Until then the variant's numbers are sealed:
not in the nightly summary, not on the site, not looked at (as the 300-alert forward test is sealed).
- Fill rate, and the number of fills.
- Net per FILLED trade.
- Net per EVENT with an unfilled event at 0.
- Net per EVENT with an unfilled event at its bar-priced would-have, so the winners the order never caught are visible
  next to the squeezes it did catch.
- Each with a 95% one-sided lower bound: the 5th percentile of the means of 10,000 resamples of whole sessions (seed
  20261123). Share stopped, worst trade, the share of the total made by the best three trades, spread at the order.
- One labelled sensitivity, never the result: a fill at a trade AT or above the limit.

## What the result is used for
A permanent label on this class in every report: "not sellable as the baseline assumes; at a limit at the offer:
filled N of 30, X% per filled trade, Y% per alert". Nothing else.
- Price-test shorts are NOT relabelled MODELED, do NOT enter the baseline's average, and are NEVER counted in the
  registered review of the short book (the first 50 unflagged shorts) or in the registered 300-alert forward test.
- No gate, size or order of the live paper book changes on any outcome.
- A follow-up experiment may be PROPOSED (its own registration, the owner's decision) only if at least 15 of the 30
  filled AND the per-event figure with unfilled at 0 has its lower bound above 0. Otherwise the class stays labelled
  as above and the question is closed.

Abandon without a result if the price-test flag itself is shown wrong (for example against an exchange's own list of
restricted stocks, if one becomes available): the population would not be what it claims.

## Operation
The variant is computed after the baseline's nightly append, in its own step: a failure of the variant can never stop
or change the baseline ledger. It writes only its own file.

## Exploratory, not the measurement
Once the code exists and is reviewed, it is run ONCE on the 23 flagged forward events of 2026-11-04 to 11-20, to check
the plumbing. Those events were already seen bar-priced; that run is labelled exploratory, changes no parameter above
and decides nothing.

## Not done
No other limit price (bid plus a tick, mid), no other timeout, no market-if-unfilled fallback, no change to which
alerts are taken, no use on unflagged shorts, no re-run. A second variant would need its own registration.

---
## Independent review (before the freeze), and what was done with each point
Graded "minor gaps", nothing blocking. Found nothing in: look-ahead (the flag reads completed minutes and prior days;
fill, stop and cover are all after the decision), legality (a short limit at the ask is above the bid), the fill
convention (conservative), consistency of the outcome rules, computability from the existing model.

| Reviewer's point | Agreed? | Done |
|---|---|---|
| The accept bar was weak for about 15 session clusters with heavy tails: one +31% fill could accept a class the backtest calls noise | Yes | The accept / reject test is removed. The variant is a one-time labelled measurement; bounds are 95% one-sided; a follow-up may only be proposed at 15 fills AND a per-event lower bound above 0 |
| "Enters the baseline as its own class" would contaminate the registered 50-short review | Yes | Stated: never relabelled MODELED, never in the baseline average, never in either registered sample |
| Variant numbers on the nightly line would be a result read early; a variant crash could stop the baseline append | Yes | Sealed until the read point; computed after the baseline in its own isolated step |
| Registered after a look at 23 events at +10.7% | Yes, disclosed | Stated above, with the fact that the fill rule cannot reproduce that figure |
| The plan overstated its reach: it covers the price-test class, not the whole unresolved third | Yes | Corrected here and in `funnel_audit_2026-11-22.md` |
| Fill must be a trade strictly above the limit (the existing helper uses at-or-above); unfilled = 0 hides the winners that never filled | Yes | Strict "above" written into the order; the per-event figure is reported both ways |
| Simpler alternative: label these events "not sellable as assumed" forever and price them once at the offer | Yes: adopted | This is now the plan |

No disagreement remained. Agreement from a reviewer is not evidence that anything makes money.

---
## Amendment 1 (2026-11-22, same day; before any code for the variant exists and before any outcome is computed)
Owner's brief of 2026-11-22: "Validate H1's fill model before interpreting returns. A legal limit order is not
necessarily fillable ... A touch at the limit must not automatically count as a fill ... Do not silently alter H1's
registered criteria."

**What does not change.** The population (the first 30 price-test events from 2026-11-23), the single read (the 30th
event or 2027-02-26), the seal, the four reported figures, the 95% one-sided session bound, the use of the result (a
label), and the only threshold in the plan (a follow-up may be PROPOSED at 15 fills AND a per-event lower bound above
0, unfilled at 0). The fill rule as written above ("first official trade strictly above the limit, filled in full")
is kept and reported under the name AS WRITTEN.

**What is added.** A stricter fill model, named AS SPECIFIED, defined below. The threshold must now be met under
BOTH. An amendment that can only make the threshold harder to meet is the one kind made after registration; it is
recorded here, not folded into the text above.

### The fill model, item by item

| Item | AS SPECIFIED | Why, and what stays unknown |
|---|---|---|
| Submission latency | The order is live at the exchange at decision + 1 s (the baseline's figure). A 5 s case is reported, labelled stress | The bot's real latency to a broker is unmeasured: no order has ever been sent |
| Quote freshness | The limit is the national best ask standing at decision + 1 s: the last quote update at or before it. Its age is recorded. No order when there is no quote, a zero side, or ask at or under bid. In a halt the order is entered and simply does not fill | A standing quote is valid however old; what its age cannot show is that the size is still there |
| Price-test legality | Checked per order, not assumed: the limit must be at least one tick above the best bid at submission ($0.01 from $1, $0.0001 under it). An order that fails is "no order" | Rule 201 lets a displayed short priced above the best bid at its first display execute even if the bid later rises to it ([SEC FAQ](https://www.sec.gov/divisions/marketreg/rule201faq.htm), rule 201(b)(1)(iii)(A)). Our flag is computed from prints, not taken from an exchange's list: the abandon rule above stands |
| Queue | We are LAST at our price on every venue. A trade AT the limit is never ours | Price-time priority; nothing in public data shows the queue |
| Eligible trades | Only regular-way prints of a round lot or more can fill us: odd lots, average-price, derivatively priced, out-of-sequence, extended-hours and corrected prints are ignored | A print above a resting quote does not always mean that quote traded (sweeps, odd lots, off-exchange prints): "strictly above" is necessary, not sufficient |
| Available size, partial fills | Order size = the short book's paper size for that alert, in shares. Filled shares = eligible volume traded strictly above the limit inside the window, capped at the order. A full fill needs that volume to reach the order; less is a PARTIAL fill of that fraction, the rest cancelled. Displayed ask size at submission is recorded (it is ahead of us) | Volume above our price is a stand-in for "the market took out our level"; the true fill is unknowable without an order |
| Cancellation timing | Cancel sent 60 s after submission, effective 1 s later: a qualifying print up to 61 s still fills | The fills that arrive while a cancel is in flight are the adverse ones; they must count |
| Fees | Locate 0.5% of the sale (as registered). Commission 0. Regulatory sell fees are not modelled (hundredths of a percent at these prices) | **The locate price is the largest unknown: the nightly borrow scan records availability, not price, and hard-to-borrow locates in such stocks can cost a multiple of 0.5%** |
| Borrow requirement | A real short needs a locate before the order. Events without listed shares stay in the registered figures (as registered) and every figure is repeated for events ON the lendable list at the decision | A follow-up, if one is ever proposed, can only concern events with listed shares |
| Unfilled alerts | Stay in every per-alert figure: at 0, and at their would-have (as registered). A partial fill enters per alert as fraction x the trade's result | |
| Fill count for the threshold | Full fills only, under AS SPECIFIED; and at least 15 under AS WRITTEN too | |

### Validation of the fill model, before any return is looked at
The exploratory run on the 23 already-seen events (above) is narrowed: it reports MECHANICS ONLY (order or no order,
tick check, quote age, displayed size, eligible volume through the limit, full / partial / none, time of fill). No
entry-to-exit result is computed in it. The model passes when:
1. every order satisfies the tick check, by construction and by assertion;
2. a second pass over the same stored quotes and trades gives identical fills (deterministic);
3. five events, chosen by a fixed rule (the first five by date), are checked by hand against the raw quotes and
   prints, and the check is shown in the pull request;
4. the share of events with no usable quote, and of prints dropped as ineligible, is reported and explained.
If it cannot be made to pass, the variant is abandoned without a result.

**The limit of any such model.** It cannot validate fillability; only a real order can, and real money is locked. So
the result stays an estimate at a limit, however carefully specified. What the model does is refuse every fill that
depends on a favourable assumption.

### How the lower bound treats clustered days, selection and the small sample
- Clustered days. The bound resamples whole SESSIONS, so trades of one day move together, as they do. With about 15
  sessions a percentile bootstrap is known to be too narrow: the bound is optimistic, not conservative. This is one
  reason the threshold only permits a proposal.
- Selection, three kinds. (a) The class was chosen after 23 of its events were seen at +10.7%: the 30 forward events
  are new, so the measurement is clean, but the hypothesis is a selected one and its true value should be expected
  well below what prompted it; the registered check on the training file found no difference by this flag. (b) Fills
  are adversely selected: the governing figure is per alert with an unfilled alert at 0, never per filled trade.
  (c) Four figures are reported; ONE governs (per alert, unfilled at 0), so there is no choosing afterwards.
- Small sample. 30 alerts with single results of +30% and -22%: one trade moves the average by a full point. The
  share of the total made by the best three trades is reported for this reason. No significance is claimed.

**Passing the threshold permits proposing one independent follow-up, with its own registration, on new events, by
the owner's decision. It does not establish an edge. It does not authorize a trade, a change to the paper book, or
real money.**

---
## Amendment 2 (2026-11-22; before any code for the variant exists and before any outcome is computed)
Owner, 2026-11-22: "Keep H1's assumed locate charge labeled as an assumption, with sensitivity analysis defined
before outcomes are read."

**The locate charge of 0.5% is an ASSUMPTION. There is no data behind it for these stocks.** It is the figure the
backtest and the baseline use. The nightly borrow scan records whether shares are listed, never what a locate costs,
and no broker has quoted one. Every figure of this variant is to be printed with the words "locate assumed 0.5%".

Defined now, reported at the single read, nothing chosen afterwards:

| Sensitivity | Definition |
|---|---|
| Charge level | every reported figure recomputed with the locate at 1%, 2% and 5% of the sale |
| Break-even charge | the locate charge at which the governing figure (per alert, unfilled at 0) averages exactly 0, and the charge at which its lower bound is exactly 0 |
| Who pays | (a) charged on shares SOLD (as registered); (b) charged on every ORDER PLACED, filled or not: a locate bought before the order and not refunded. Under (b) an unfilled alert costs the charge instead of counting 0. Which of the two a real broker applies is not known |

One change to the threshold, in the stricter direction only: a follow-up may be proposed only if the registered
threshold (Amendment 1: under both fill models) also holds with the charge at 1% under (a). Reason: an assumption
with no data behind it must survive being wrong by a factor of two. Results at 2%, 5% and under (b) are reported
next to it and must be stated in any proposal; they are not thresholds, because no number for them could be
justified today. Everything else in the registration and in Amendment 1 is unchanged.

---
## Amendment 3 (2026-11-30; written after the mechanics code exists, before that code has processed any real quote or print, and before any outcome is computed)
Owner, 2026-11-30: "Choose C: evaluate both sizes, with the existing threshold required under both. Record this as a
dated amendment before processing real-event outcomes." And: "Keep the original 30-event population unchanged. Do not
count the two sizes as independent observations or replace unfilled events." "Missing operational size, quotes, or
prints must produce the registered explicit status—not an invented estimate or silent exclusion." "One letter must
not have a universal interpretation across tapes."

**What does not change.** The population (the first 30 price-test events from 2026-11-23, in order), the single read
(the 30th event or 2027-02-26), the seal, the reported figures, the one governing figure (per alert, an unfilled alert
at 0), the session lower bound, the use of the result (a label), and everything in Amendments 1 and 2.

**Approved by the owner, 2026-11-30 (evening), on this basis, in his words:** "Missing operational size remains NOT
ASSESSABLE. The existing population stays unchanged. Fixed-size results may answer their own research question, but
cannot satisfy the two-arm follow-up criterion alone. No trading, sizing increase, or live-readiness conclusion
follows from this study." The same message approved DRAFTING a separate prospective operational-size registration
(section 8), not running it.

### 1. Why an amendment about the order's size is needed
Amendment 1 says "Order size = the short book's paper size for that alert, in shares". Building the variant showed
that this quantity does not exist for most events. The book sizes a trade at one place only: when it creates the
alert's row as a candidate (`fade._insert`: `trade_weight x drift_scale`, "fixed at entry"). An alert that is refused
before that point (a repeat of the prior week, outside the hours) is never sized, and the settings the size is
computed from (the dollar setting, the drift scale) are kept as current values with no history. Size matters to this
variant in one way: it decides whether the volume traded through the limit makes a FULL fill or a PARTIAL one, and
only full fills count toward the 15 of the threshold; a partial fill enters per alert as its fraction. A quantity
that changes the count must be fixed before any outcome exists, not chosen afterwards. That is the whole reason.

Not claimed: that the larger order gives the more conservative return (it changes which events are full fills and
how much weight a partial fill carries; the direction of the effect on the average is not known), or that a threshold
which is harder to meet is for that reason a valid one.

### 2. The two sizes
| Name | Definition | Standing |
|---|---|---|
| **Fixed research size** | $5,000 per event: shares = 5,000 / the limit price | defined for every event. This arm proceeds as registered |
| **Operational size** | the size the book itself fixed for that alert at its decision: the weight it wrote for the alert (a share of the book) x the short book's value at that decision, divided by the limit price | ASSESSABLE only when both inputs were RECORDED AT THE TIME, before the simulated order. Otherwise NOT ASSESSABLE (below) |

Both are computed for the same 30 events. They are two readings of one sample: never 60 observations, never pooled,
never averaged together. The population is not narrowed to the events that happen to have a stored weight: those
rows were selected by the book's own candidate creation, which is a selection, not a random draw.

**What was recorded at the time, and what was not** (checked 2026-11-30, read-only, on the runner):

| Input | Recorded at the time? | Evidence |
|---|---|---|
| The alert's weight | Yes, for alerts the book created as candidates, from 2026-11-22: the decision record's "pending" line carries it, stamped when written. Every weighted row since 2026-11-23 has such a line, none written after its row (0 of the rows checked). Before the simulated order is confirmed per event: the line's time must be at or before the decision | `decisions` (append-only), `fade._insert` (the only place a weight is written) |
| The alert's weight, when the book refused the alert before sizing it | No. It was never computed, and the settings it would be computed from (the dollar setting, the drift scale) are kept as current values with no history | 108 of the 178 alert rows since 2026-11-23 |
| The short book's value at the decision | **No.** It is computed when needed from the settled trades and stored nowhere with a time | a value computed today from settled rows is a present-day RECONSTRUCTION: settled results can be restated after the fact (as on 2026-11-19), so it is not necessarily the figure the book had |

So for the events of this registration the operational size in dollars rests on a reconstruction even where the
weight is a recorded fact. A reconstruction is labelled as one wherever it appears and is never presented as the
size the book used.

### 3. The threshold, and the standing of the operational arm
A follow-up may be PROPOSED only if the threshold of the registration as amended (at least 15 FULL fills and the
per-event lower bound above 0 with an unfilled event at 0; under AS WRITTEN and AS SPECIFIED; and with the locate at
1% under (a)) holds **under the fixed research size AND under the operational size**.

- **Fixed research size arm:** evaluated as registered, on all 30 events.
- **Operational size arm, for the events of this registration:** an event whose operational size is not assessable
  is **NOT ASSESSABLE** under that arm. That is a statement about a missing record. It is not an observed failure to
  fill, not a result of 0, and not evidence for or against the strategy. The event keeps its place among the 30, is
  listed by name with the reason, is not replaced and is not given the other size.
- If events that are not assessable prevent the registered threshold from being evaluated under the operational
  size, **the operational arm is INCONCLUSIVE.** It cannot pass. It is not reported as failed, and no economic
  conclusion is drawn from it.
- Where the weight was recorded and only the book's value is reconstructed, the fills are still computed under the
  reconstructed size and shown as a labelled DIAGNOSTIC. A diagnostic never counts toward the threshold.
- Consequence, stated before any outcome exists: because the book's value at the decision was not recorded for any
  event, the operational arm of this registration is expected to be inconclusive, and the condition for proposing a
  follow-up will then be "not established" whatever the fixed arm shows. That would describe the records, not the
  strategy. Passing, were it possible, would permit proposing one independent follow-up by the owner's decision; it
  would not be evidence and would authorize no trade.

### 4. Missing data: the explicit statuses
| What is missing | Status of the event | In the figures |
|---|---|---|
| No usable standing quote at the submission (none that session, a zero side, offer at or under the bid) | "no quote" (as registered): no order | not filled; stays in every per-alert figure |
| The offer is less than one tick above the bid | "no order: tick check" (Amendment 1) | not filled; stays |
| A quote or print request failed, was cut at its page bound, or returned unreadable rows | "not measured (data)": tried again on later nights | never read as "no quote" or "no print". An event still not measured at the read is listed by name, and the read says the figures are incomplete |
| The weight, or the book's value at the decision, was not recorded at the time | "not assessable (operational size)", with which input is missing | fixed-size figures unaffected; the operational arm as in section 3 |
| The prior closes that decide the price-test flag did not come back | membership "undetermined": retried for three days, the walk waiting so the sample's order is never guessed. After that the baseline's own reading applies (status unknown = not flagged) and the event is recorded as decided after retries | not in the sample only by that recorded decision |
| An event turns up among the candidates after the nightly walk has passed its place (its bars or its receipt were stored late) | "arrived late (not in the sample)", recorded once and named at the read | never slipped into the sample: the sample is the events the walk met in order, so a later night can neither reorder it nor admit an event on information that became available afterwards |
| A halt: the order is entered and nothing prints | not filled (as registered) | stays |

The walk stops at the registered boundary: once 30 events are in the sample nothing further is fetched or written,
on that night or any later one.

**Late delivery is not allowed to hide a missed event** (owner, 2026-11-30, after the merge: "the new 'arrived late,
not in sample' rule must not conceal an event that was available before selection but missed by the code"). Every
night the step appends to `reports/ssr_limit/candidates.jsonl` what it could see: which events were candidates, and
which events of the cohort it could not use yet and why (the forward record's own status: no bars, no entry bar; or
no stored receipt), and which usable events it left out and by which rule (received more than five minutes after
posting; or, should it ever happen, no rule at all). Symbols, sessions, times and states only: no price, fill or
result. Only a DATA state can explain a late arrival; an event that was usable and left out is never excused by it. A late arrival is then
classed from that record, written at the time:

| Class | When | What happens |
|---|---|---|
| late source delivery | an earlier night's record shows the event was not usable then, or its alert row was written after the walk had passed | recorded with that evidence; not in the sample |
| possible selector defect | an earlier night's record shows it WAS a candidate and the walk did not write it; or shows it was usable and left out; or nothing shows its data was missing although its alert row existed before the walk passed; or when the walk passed is not known | recorded with the evidence, counted in the step's public line as needing review, the step exits as failed (the existing failure text), and it is named separately at the read |

In neither case is a sample member replaced or the order changed: a defect is reported and reviewed, not repaired
by rewriting the sample.

### 5. Which prints count, per tape (`print-eligibility-v1 2026-11-30`, `sgt.fast.print_rules`)
The two plans that publish the tape define their own sale-condition tables. "B" is an Average Price Trade on tapes A
and B (CTA) and an ordinary Bunched Trade on tape C (UTP), whose average-price code is "W". Sources read 2026-11-30:
CTS Pillar Multicast Output Binary Specification 2.11b (2026-01-29); UTP Data Feed Services Specification 4.1
(September 2026), sections 3.14.1 and 3.14.2; the data vendor's own tables per tape, which agree.

| Reading | Rule |
|---|---|
| AS SPECIFIED, "eligible trades" | a WHITELIST per tape of ordinary continuous-market executions of a round lot or more: regular sale, intermarket sweep, automatic execution (CTA), Rule 127 / 155, bunched (UTP), yellow flag regular (UTP). Everything else is refused with its reason: Amendment 1's list (odd lot, average price, derivatively priced, out of sequence, extended hours, corrected), and also prints it did not name: not regular-way settlement, contingent, prior reference price, price variation, official open / close, auction prints (opening, reopening, closing), crosses, late reports, the special trades of tape C (acquisition, distribution, split, stopped stock), reserved codes, a code the tape's table does not have, and a tape-dependent code on a print whose tape is unknown |
| AS WRITTEN, "official trade", and the buy stop's "first trade at or above it" | a price-setting trade as the official record already reads one (`intrabar.EXCLUDED_CONDITIONS`), with the one correction the plans require: an average-price print is not one on any tape |

Two limits of these rules, stated so they are not read as more than they are:
- **Round lots.** Refusing every print under a round lot is the registered MODELING RESTRICTION of Amendment 1. It is
  not a statement that odd lots cannot execute against a resting order; in these stocks most prints are odd lots (in
  the validation: 37,754 of the 65,269 prints in the orders' lives).
- **Corrections.** The vendor's historical trade rows carry no correction marker. For such rows the correction status
  is UNAVAILABLE: they are not verified clean, and each event's record says so.

Why the wider refusal list: Amendment 1's sentence is "Only regular-way prints of a round lot or more can fill us";
a whitelist is that sentence as code, and an unknown code is then refused instead of counted. It removes fills that
would rest on an assumption about a print we cannot verify. No claim is made about what it does to the result.

The frozen execution model (`exec_model v1`, the nightly ledger and its registered review) keeps its own single list
and is NOT changed by this amendment or this code. Recorded for the owner (tests in `tests/fast/test_print_rules.py`):
that list does not refuse "B" on tapes A and B, so there an average-price print survives its cleaning; in that model
such a print cannot create a stop crossing by itself (a crossing is only looked for in a minute whose official bar
reached the level) but can be taken as the first crossing inside such a minute. Whether any stored trade was touched
has not been measured. A correction to that model would be its own versioned change, by the owner's decision.

### 6. Three points on which the registration is silent, fixed now
1. A print stamped at the exact instant of submission is not ours: only prints strictly after it count, in both models.
2. The time of an AS SPECIFIED fill is the print that completes the filled quantity (full: the print that brings the
   eligible volume through the limit up to the order; partial: the last qualifying print of the window). The exit
   clock of the frozen fade starts there.
3. "Strictly above" is compared at 1/10,000 of a dollar. The volume that was through the limit by less than one tick
   is reported beside every fill; it is not a criterion.

### 7. The seal, and what the validation may reveal
- **Mechanics validation** (Amendment 1) runs on the 23 flagged events of 2026-11-04 to 11-20. They are not among
  the 30 and their bar-priced results were already seen (disclosed above). The validation computes, per event: order
  or no order and why, the limit, the quote's age, the displayed size, the prints of the order's life with the
  reason each was dropped, the eligible volume through the limit, full / partial / none and the time. It computes no
  exit, no return, and no total of fills across events.
- **The five hand checks** (the first five by date: CHSN and PMAX 2026-11-04, SERV and SNT 2026-11-06, NCI
  2026-11-10) show raw quotes from 2 s before to 6 s after the decision and every print at or above the limit in the
  67 s after it. A reader learns the price path of that minute for those five stocks. A reader does not learn an
  exit or a result from them. They appear in the pull request, which the owner and the assistant session that wrote
  it can read; the raw file stays under `reports/` (not in the repository, not on the site).
- **The forward cohort.** The nightly step writes one line per event to its own file on the runner
  (`reports/ssr_limit/sealed.jsonl`, readable by its own user only; beside it `candidates.jsonl`, the nightly record
  of what was visible, same access, holding no outcome). Its log line states processing and data-quality
  counts only: how many events are in the sample so far, how many were measured tonight, how many are "not measured
  (data)". No price, fill, count of fills, share of events with an order, result, or any other figure that depends on
  what the market did is printed, texted, summarized or shown on the site. An error is logged by its type only, never
  with the data it was holding. Tested: the same events with opposite fills produce the identical public line.
  One residual, stated: an event whose exit could not be fetched is "not measured (data)", and an exit is only fetched
  for an event that filled, so a NON-zero not-measured count is weakly more likely on a night with a fill. It reveals
  no count and no result.
- **Access.** The seal is a rule, not a lock: anyone with a shell on the runner (the owner; the assistant session)
  could open the file. Opening it before the read point is forbidden and would be reported as a breach of this
  registration. The read report is written and tested on synthetic data before any real event is evaluated, and is
  run once, at the read point.

### 8. Proposed, NOT active: a prospective operational-size measurement
The gap in section 2 cannot be closed for past events. It can be closed going forward, at no cost to any book: at
the decision of EVERY alert of a tested kind (taken, refused or filtered), the decision record would also store the
inputs of the book's sizing rule as they stand at that instant: the dollar setting, the drift scale, the resulting
weight, the short book's value, and the shares the rule gives at the reference price. Recording only: no order, size,
gate or text changes. A measurement built on those records would have its own dated registration, its own start
date after the recording is live, and its own sample; it would not extend, replace or reinterpret the 30 events
above, and no criterion of this registration changes because of it. It is put to the owner as a proposal. Nothing of
it is built or switched on by this amendment.
