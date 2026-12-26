# The high-fee cohort rebuilt point-in-time, and what can be measured about execution without a broker (2026-12-25)

Separate from the registered evaluation (`prereg_fade_high_fee_2026-12-23.md`), which is unchanged and still has 0
alerts. Sample: the DISCOVERY sample (250 forward events, sessions to 2026-12-18), inspected many times before, so
nothing here is evidence FOR an edge. Specifications were written before each look
(membership ~14:45 ET, execution measures ~15:05 ET; kept with the run outputs).

## 1. Membership from what was in hand at the event
The registered-style cohort takes a symbol-session's first RECORDED borrow fact, which for 3 of 54 alerts sat on a
later alert. Rebuilt strictly: event moment = when our row for the first regular-session alert was written; fact =
the stock-loan list in hand at that moment (receipt time at or before it; for lists stored before receipt times
existed, stamp at least 15 minutes before it; unusable past the live rule's 3-hour limit).

| | Alerts | Sessions | Mean net | Win | Bootstrap 5th pct | Five best / total |
|---|---|---|---|---|---|---|
| Registered-style high fee | 54 | 27 | +7.78% | 65% | +4.34% | 49% |
| **Point-in-time high fee** | **69** | 29 | **+6.71%** | 62% | +3.38% | 45% |
| Point-in-time low fee | 97 | 32 | -2.60% | 41% | -5.82% | |
| Point-in-time no shares | 61 | 27 | +0.30% | 56% | -3.45% | |
| Point-in-time unknown | 23 | 5 | +0.37% | 52% | | |

- All 54 registered-style alerts are high fee point-in-time too: the 3 late facts did not change a cohort.
- 15 alerts ENTER the cohort: 13 had no fact on any row (the list in hand shows a high fee), 1 was recorded low
  fee (fee crossed 100 between lists), 1 was recorded "no shares". Those 15 average +2.9%. The record's cohort was
  therefore a subset selected by which rows happened to be stamped, and it flattered the figure by about one point.
- 23 events have no regular-session row and stay unknown.

What the system could have selected at the time is the 69, at +6.71%, not the 54 at +7.78%.

## 2. Execution: what a listed inventory is not, and what was measured
A listed share count is an indicative inventory shown to every client. It is not a secured borrow, not liquidity in
the market, and not a price. Measured without any broker, on the 69:

| Measure (source) | Result | Meaning |
|---|---|---|
| Listed shares after the alert (stored lists) | at +15 min median 1.00 of the listing at the alert, but under half in 17%; at +30 min under half in 33%; fell to ZERO within 30 min in 14 of 69 | others borrow the same shares within minutes; the list we read is itself up to 15+ minutes old at the alert |
| Entry-minute dollar volume (official tape) | median $612,000; lowest tenth $83,000; 4 events had no entry-minute bar | $5,000 is over 5% of the minute in 8 of 65; $10,000 in 19 of 65, over 20% in 3 |
| Price range inside the entry minute (official tape) | median 7.0% of the open; top quarter over 9.3% | the recorded entry (the bar's open) is one point in a range as large as the whole edge; the recorded 0.9% cost cannot be assumed to cover it |
| Short-sale restriction at the event (derived from daily and minute bars) | **in force in 27 of 67** (carried from the day before 23, triggered earlier that day 4; 2 unknown) | while in force a short may not be sold at the bid: the modelled marketable sale is not allowed as modelled |

**Where the paper profit sits:**

| Point-in-time high fee | Alerts | Mean net | Sum (points) |
|---|---|---|---|
| Restriction in force | 27 | +14.98% | +404 |
| Restriction not in force | 40 | +0.64% | +26 |
| Listing at +15 min still at least half | 57 | +7.83% | +446 |
| Listing at +15 min under half | 12 | +1.40% | +17 |

Nearly nine tenths of the cohort's paper profit (404 of 463 points) comes from alerts where the short-sale
restriction was in force. Where the modelled sale was allowed, the high-fee cohort made +0.64% a trade on 40
alerts, which is not distinguishable from nothing.

This split must be read against the one registered test of the same flag (`prereg_fade_price_test_2026-11-21`,
training data, 1,335 no-news fades): flagged +1.37%, unflagged +1.76%, difference NOT SHOWN. The fade as a whole
did not depend on the restriction there. So the split above is one retrospective observation on 67 events of a
much-cut sample and may be noise. What does not depend on that: the 27 restricted events cannot be priced as the
result assumes, so the part of this cohort's evidence that is executable as modelled is 40 alerts at +0.64%. (The borrow split conditions on later lists: it is a description, not a rule, and it
says the profit is not concentrated in the names whose listing vanished.)

## 3. What this means
1. The high-fee result is, to a large degree, a result about stocks under the short-sale restriction. Whether a
   short there can be executed at all, with a limit at the offer, is exactly the question of the registered sealed
   test `short-ssr-limit-v1` (`prereg_short_price_test_limit_2026-11-22.md`). Its sample reached 30 of 30 (run log,
   2026-12-23 and 12-24): by its own registration it is read once at the 30th event. The sealed file was not opened.
2. Before any broker order, the following can still be measured independently: the restriction state at every
   future event (now stamped on scanner spikes; not yet on alert rows); the borrow list's draw-down after each
   alert; entry-minute liquidity and range. What cannot: whether a locate is granted, and the fill price.
3. Limits of the derivation: the restriction state is derived from the consolidated tape, not the listing
   market's notice ("triggered earlier that day" = a regular-hours minute completed before the event with a low
   10% or more under the previous close, the definition of `sgt.fast.exec_model.ssr`); a split between two days
   would distort it. A first pass that also counted pre-market prints gave 32 of 67 (+11.47% against +1.80%); the
   regular-hours figures above replace it.

## Correction (2026-12-25, night; owner's second review)

**1. The event moment was not the registered event's decision time.** Section 1 took "when our row for the first
regular-session alert was written". Checked against the forward record's own events (their post times, from the
forward test's loader) and the stored receipt of exactly that alert:

| Check on the 250 discovery events | Result |
|---|---|
| A row was written AFTER the registered event's receipt and lent it a later list | 0 events: where a receipt is stored, the row's time equals it |
| The moment came from an EARLIER alert of another kind in the same session | 17 events |
| The registered alert has no stored receipt (the row used was not the registered event) | 39 events, 8 of them in the high-fee cohort |

So no borrow list from after the decision entered the cohort, but 8 high-fee members were placed by a row that was
not their event. Rebuilt at the registered decision time (the later of the receipt of that alert and the start of the
tested minute; no stored receipt = unknown):

| | Alerts | Sessions | Mean net | Win | Bootstrap 5th pct | Five best / total |
|---|---|---|---|---|---|---|
| Section 1 (first row of the session) | 69 | 29 | +6.71% | 62% | +3.38% | 45% |
| **At the registered decision time** | **61** | 29 | **+5.20%** | 59% | **+1.56%** | **65%** |

Low fee 93 (-3.23%), no shares 57, unknown 39. The figure fell by a point and a half, its lower bound by more than
half, and five alerts now make two thirds of the total. This replaces the 69 as "what the system could have
selected". `sgt.fast.high_fee_pit` now computes it this way (the first version is kept in the file as a dated
comment). The execution measures of section 2 were made on the 69 and are not recomputed.

**2. The 40 unrestricted alerts are not established executable trades.** Section 2 called them "the part of this
cohort's evidence that is executable as modelled". Withdrawn. They lack one obstacle, the short-sale restriction. A
granted locate, liquidity at the size, the price obtained and the fill remain assumptions for them as for the rest.

**3. The scanner relation is retrospective.** `scanner_vs_alert_2026-12-25.md` conditions on whether the scanner
flagged the name at any time that session, which includes after the alert. It is a description of the sample and is
not a filter. Only a scanner flag that existed before the alert could enter a prospective hypothesis, and none is
registered.

The sealed test named in section 3 was read once that night: `ssr_limit_read_2026-12-25.md`.
