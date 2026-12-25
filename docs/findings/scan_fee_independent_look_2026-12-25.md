# Scanner spikes split by borrow fee: one independent look at the high-fee idea (2026-12-25)

Not the registered test (`prereg_fade_high_fee_2026-12-23.md`) and never pooled with it. One look, specified before
any result by group was computed (the specification is reproduced below as written at ~13:15 ET).

## Why
The high-fee split was found on the channel's alerts (54 alerts, +7.78% a trade) among about 25 cuts of one sample.
The scanner has recorded its own spikes since 2026-11-09 and the nightly job books each as the same short (20% stop,
60 minutes, full-tape prices). The stock-loan list is stored every 15 minutes since 2026-11-04. Nobody had joined
the two (findings and scripts searched 2026-12-25).

## Specification (fixed before the look)
- Population: scanner spikes with a booked result, sessions 2026-11-09 to 2026-12-24. PRIMARY = spikes with no
  channel alert for that symbol that session (independent of the discovery sample). SECONDARY = all scored spikes.
- Borrow fact: the stored list in hand at detection (receipt time at or before detection; snapshot at most 3 hours
  old). Cohorts and the threshold 100 exactly as registered.
- Result: the scanner book's own booked net. No re-scoring, no other cut, no other threshold.
- Reading: SUPPORTS = high-fee mean above 0, session-bootstrap 5th percentile above 0, and above the low-fee mean.
  CONTRADICTS = high-fee mean at or below 0, or at or below the low-fee mean. Otherwise WEAK. Under 15 high-fee
  spikes in PRIMARY = too few.

## Result

| Population | Cohort | Spikes | Win | Mean net | t |
|---|---|---|---|---|---|
| PRIMARY (62 spikes, 30 sessions) | fee >= 100 | 15 | 67% | +2.69% | +1.23 |
| | fee < 100 | 28 | 57% | +0.55% | +0.50 |
| | no shares | 19 | 79% | +0.77% | +0.33 |
| SECONDARY (131 spikes, 33 sessions) | fee >= 100 | 31 | 58% | -0.43% | -0.20 |
| | fee < 100 | 53 | 57% | -0.50% | -0.35 |
| | no shares | 47 | 66% | +2.41% | +0.97 |

PRIMARY: bootstrap 5th percentile -0.89%; high fee minus low fee +2.15 points; the five best spikes sum to 135% of
the total (the rest lose on balance). Reading by the fixed rule: **WEAK**. SECONDARY: **CONTRADICTS** (high fee
-0.43%, level with low fee).

## What it means
1. The independent population does not confirm the high-fee edge. The sign agrees in the primary set, at a third of
   the size, on 15 spikes, with an interval that includes zero and a total carried by five trades.
2. The 16 high-fee spikes on symbols the channel ALSO alerted that session average about -3.4% (derived: 31 at
   -0.43% less 15 at +2.69%). Same names, same sessions, a different entry minute, opposite sign. Whatever the
   channel alert carries, it is not the borrow fee alone: the fee does not make an arbitrary spike a good short.
3. So the discovery figure (+7.78%) should be read as "channel alert AND high fee", with entry at the alert. A
   scanner cannot stand in for the channel on this evidence.

## Limits
Small samples; the scanner's universe is the day's top gainers plus the channel's recent names, so "independent"
means a different event, not unrelated stocks. A listed fee and share count is not a locate. One look: this file
is not reopened with another threshold or cut.
