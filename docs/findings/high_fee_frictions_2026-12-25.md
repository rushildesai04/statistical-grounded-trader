# How much of the high-fee result survives the frictions we can measure (2026-12-25)

One descriptive look, specified before it was run. Sample = the DISCOVERY sample of
`prereg_fade_high_fee_2026-12-23.md` (sessions to 2026-12-18), the same membership the registered read's
`reproduce` gives: 54 high-fee alerts, 51 whose borrow fact was known at the alert. This sample was already
inspected about 25 ways before the split was found, so every figure here is a ceiling on what could be real. It is
not evidence for the edge and it changes nothing in the registered test, which has 0 alerts so far.

## Specification (fixed first)
Per alert: P = recorded entry price, A = shares listed in the first stock-loan fact, F = listed fee (% a year),
net = gross - recorded round-trip cost. For a position of N dollars, shares wanted S = floor(N / P); fillable
fraction = min(1, A / S). Size-weighted mean net = sum(net x fraction) / all alerts. Fee sensitivity: one day of
the listed fee (F / 360) charged on every trade.

## Result

| Position size | Alerts where the LISTED share count is at least the size (of 54) | Mean net weighted by listed coverage | Share of the unconstrained +7.78% |
|---|---|---|---|
| $1,000 | 54 | +7.78% | 100% |
| $2,500 | 50 | +7.78% | 100% |
| $5,000 | 47 | +7.39% | 95% |
| $10,000 | 46 | +7.01% | 90% |
| $25,000 | 42 | +6.65% | 85% |

On the 51 alerts whose fact was known at the alert: +7.12% unconstrained; $10,000 -> +6.30% (89%); $25,000 ->
+5.98% (84%). One day of the listed fee charged on every trade: +7.78% -> +6.87% (54 alerts; mean listed fee 330%
a year, median 311%). Recorded round-trip cost: 0.91% (high fee) against 0.96% (low fee). Median entry price $2.55;
median shares listed 35,000 (lowest quarter under 9,250; minimum 300). Delay from the alert's posting to the entry
the record used: median 53 seconds, 90th percentile 64 seconds, on the 18 alerts where the record holds an entry
time (the other 36 were not traded and carry none).

## Correction (2026-12-25, later the same day; owner's review)
The first version of this note called these alerts "fully fillable" and the weighted figure "capturable". That was
wrong wording. A listed share count is an indicative inventory published to every client: it is not a secured
borrow, not market liquidity, and not an obtainable price. The table only says that the listed count would not be
the first thing to bind. What was then measured on the official tape and the stored lists (borrow draw-down after
the alert, entry-minute liquidity and price range, the short-sale restriction) is in
`high_fee_point_in_time_2026-12-25.md`, and it changes the reading: most of the paper profit sits in events where
the modelled sale was not allowed as modelled.

## Reading
1. The listed share count is not the first limit. At $10,000 a trade the listed count covers the size in 46 of 54.
2. A day of borrow fee costs under one point. It does not decide the result either.
3. So if the edge is not real at the account, the cause will be something this record cannot show:
   - a listed share is not a locate (IBKR can hold the order: their code 404);
   - the price actually obtainable about a minute after a post on a $2.55 stock, beyond the recorded spread cost;
   - halts and the short-sale restriction between the alert and the entry;
   - the selection itself (25 cuts of one sample; scanner spikes did not confirm it, see
     `scan_fee_independent_look_2026-12-25.md`).
4. These can only be measured by sending orders at a venue that enforces borrow, i.e. the IBKR account. The paper
   record cannot settle them, and IBKR's own paper environment may not simulate borrow at all.

Not measured (no data in the record): locate success, halts, restriction state, slippage beyond the recorded cost.
