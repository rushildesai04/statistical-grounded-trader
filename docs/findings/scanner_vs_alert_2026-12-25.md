# Why scanner spikes do not show what channel alerts show (2026-12-25)

One descriptive look, specified first (~15:25 ET), three explanations examined, no scanner rule changed. Sessions
to 2026-12-18. Inspected data: descriptions, not tests. Scanner events stay apart from the registered study.

Populations: 119 scored scanner spikes (first per symbol-session); 250 forward alert events; 58 symbol-sessions
have both.

## Selection: the scanner's flag marks the alerts where fading loses
| | n | Mean net | Win |
|---|---|---|---|
| Alert fade, scanner ALSO flagged the name that session | 58 | -4.83% | 38% |
| Alert fade, scanner did not flag it | 192 | +2.70% | 56% |
| Scanner short, channel also alerted | 69 | +0.04% | 55% |
| Scanner short, channel did not alert | 50 | +2.12% | 72% |

The scanner's rule (5% in five bars, 5x volume, a new high) fires on moves that keep going. The names both
systems see are the sustained runs, and shorting those loses for both. The alert fade earns on the 192 alerts the
scanner did not flag. So scanner spikes on alerted names were never a second sample of the alert fade: they are
its losing corner.

## Timing: the two fire at different points of the same run
Minutes from the channel's first alert to the scanner's spike (58 pairs): median +10.6; scanner first in 20;
within two minutes in 8; more than ten minutes after in 30.

| Order | n | Scanner short | Alert fade | Spike price / alert entry |
|---|---|---|---|---|
| Scanner fired first | 20 | -4.84% | +1.93% | 0.94 |
| Alert first, spike within 10 min | 8 | -5.07% | -13.52% | 1.05 |
| Alert first, spike more than 10 min later | 30 | +3.07% | -7.02% | 1.16 |

When the scanner fires before the alert it shorts about 6% below where the alert later comes: too early. When it
fires after, the stock is already 5 to 16% above the alert's entry: the alert fade is being run over, and the
scanner is shorting the higher price. A scanner spike after an alert is the same fact as a failing fade.

## Information: the alert's own label
Paired, by the channel's label (n of 5 or more): new_high 14 (alert +6.04%, scanner -2.83%), volume_increasing 17
(alert -5.67%, scanner +2.85%), resumed 9 (alert -16.80%, scanner +1.37%). Too few rows to say more than that the
two do not move together (correlation of paired results 0.30; same sign in 41 of 58).

## Reading
1. The earlier look ("high-fee spikes on alerted names lose about 3.4%") is explained by selection and timing in
   the same names, not by the borrow fee. It neither confirms nor refutes the high-fee idea.
2. The scanner is not a stand-in source of fade events and its failed rule is not retried on this data.
3. One observable worth a registered question, not a rule: whether the scanner had ALREADY flagged a name before
   the channel's alert. It is known at the alert, and it is a different thing from a spike that comes later (which
   is only the fade failing). Nothing is computed on it here.

## Correction (2026-12-25, night)
"The scanner also flagged the name that session" includes flags made after the alert. That is information from later
in the session: the split is a description of this sample, never an actionable filter. Only a flag that existed
before the alert could qualify for a prospective hypothesis; none is registered and none is proposed here.
