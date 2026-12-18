# Fade hold and exit challengers: an early exposure to two trades' paths, recorded (2026-12-17)

This note stands beside `prereg_fade_challengers_2026-11-04.md` (D2, D4, H30, H90), `prereg_lock10_shadow_2026-12-10.md`
and the registrations of the other forward challengers on the learning scoreboard. Their text, definitions,
populations, endpoints and criteria are unchanged, and this note amends none of them. It follows the form of
`lock10_shadow_early_inspection_2026-12-11.md`.

## What happened

The registrations say the forward challengers are read once, at 300 forward alerts (234 after 2026-12-16), and that
before then only counts are reported. On 2026-12-17 figures that bear on some of those challengers were computed and
seen for two trades before that point.

- The trades: the day's two alert shorts, OCC (#1046, alert posted 09:50:44 ET) and MLGO (#1054, alert posted
  10:28:01 ET), both closed by the 60-minute timer.
- Who and why: the engineering agent (Claude), unasked, while auditing the two losses, to describe whether each fade
  "developed" before it lost. No owner instruction asked for it. The owner's brief of 12:50 ET the same day then
  stated that a minute's low is not an exit rule and that the exit shadows are not inspected early.
- How: a read-only diagnostic probe of the agent's own (`path64.py`, run at 11:58 ET for OCC and 12:02 ET for MLGO)
  on the vendor's official minute bars. Every figure is measured from the LIVE entry mark (12.45 and 2.16), gross.
  None is measured from the registered entry bar's open, none is net of cost, and no challenger's function was
  called.
- Who has seen the figures: the agent, and the owner, to whom they were reported in the session at about 11:55 ET
  and 12:02 ET. They were also in a local draft of the day's audit, which was never pushed and was rewritten.

What was seen (percentages for the short, from the live entry mark, gross):

| | OCC | MLGO |
|---|---|---|
| Close of the minute about 5 / 15 / 30 / 45 minutes into the hold | +3.6% / +2.0% / **-3.45%** / -3.3% | +0.4% / +2.8% / **0.0%** / -9.95% |
| The live rule's own 60-minute result (live estimate) | -6.51% | -6.48% |
| Lowest minute low in the hold | 11.80 at 09:56: 5.2% below the mark | 1.93 at 10:38: 10.65% below |
| Highest minute high in the hold | 13.38 at 10:49: 7.5% above | 2.45 at 11:15: 13.4% above |
| Minutes of 59 that closed below the mark | 17, between 09:52 and 10:09 | 25, between 10:32 and 11:08 |
| The 15 minutes after the exit | high 13.70, last close 13.346 | high 2.41, last close 2.33 |

## Which definitions the exposure bears on

| Challenger | What was exposed | What was not |
|---|---|---|
| H30 (cover after 30 minutes) | **directly**: the 30-minute closes approximate its cover on both trades, and on both the figure is less negative than the 60-minute result (by about 3 and about 6.5 points). The exposure is favorable to H30 | its registered figures (from the entry bar's open, net of cost) |
| H90 (cover after 90 minutes) | partly: the path to about 75 minutes | the 90-minute point |
| D2, D4 (entry 2 or 4 minutes later) | partly: where each stock stood about 5 minutes in | their entries and results |
| LOCK-10, and the signal exits (trailing, target, VWAP, EMA) | partly: the lows, the highs and the order in which they came | whether any arming or signal condition was met on the registered entry; no such condition was computed |
| The sizing and skip challengers | nothing beyond the two 60-minute results, which the live book publishes every day | |

No challenger or shadow record file was opened, then or since. No other trade's path was computed. The minute lows,
highs and the count of minutes below the mark are kept in the day's audit (`day_audit_2026-12-17.md`, section 3.1)
as observations; the fixed-time closes and the bars after the exit were removed from it.

## What it does and does not change

The definitions were frozen before the two trades and were not touched, so both rows are computed exactly as every
other row will be, and both stay in the population. That preserves comparability. Removing the figures from the
draft does not undo having seen them: two outcomes of a sample of at least 300 are now known, in approximate form,
to the people who will read the result, and for H30 they are favorable ones. **The reading at the 300-alert point
must be reported with this note attached**, beside the LOCK-10 note of 2026-12-11.

Held unchanged: the endpoint (the forward record's 300th alert), the populations, the registered statistic and
levels, the additional recommendation checks of `scoreboard-rec-checks-v1`, and every possible reading.

Commitments from this date:

- No further outcome of any challenger or shadow is inspected before its registered reading, for any reason short
  of a new written instruction from the owner, which would be recorded here in the same way.
- No tuning: no threshold, variant, exclusion or change of population follows from these two trades.
- No selective reporting: the registered reading reports every recorded event, OCC and MLGO included, and states
  that their paths were seen early.
- Until the reading, the nightly line and any report carry counts only.
- Practice, so it does not recur: a day audit's path probe reports the stop level against the bars, gaps that may
  be halts, and the quotes at the entry and exit decisions. It does not print closes at fixed times into a hold or
  bars after the exit, because those are a challenger's outcome under another name.
