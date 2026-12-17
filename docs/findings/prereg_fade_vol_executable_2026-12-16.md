# Pre-registration: does the fade's volatility effect exist outside stocks under the short-sale price test? (2026-12-16)

Status: FROZEN before any outcome is computed for this split, on any data. Identifier `fade-vol-exec-v1 2026-12-16`.
Script `scripts/fade_vol_exec_study.py`, run ONCE (it refuses to run again once its result exists).

Owner, 2026-12-16: "Review existing research before proposing changes. Determine which findings apply to today's
population and which leave a specific unanswered question." "For strategy changes, complete the specification and
evaluation preparation, then run already-authorized evaluations."

**This is a diagnosis. It can adopt nothing: no rule, gate, size or registered criterion changes whatever it shows.**
The volatility challengers stay decided by their own registration (`prereg_fade_calmskip_2026-11-08`: once, at 300
forward alerts, the owner's word and an amendment before any live change).

## Why

Two findings exist side by side and have never been put together.

1. Pre-alert volatility is the one selection measure that points the same way in every sample read so far. Training
   (2,345 fades): by fifth of sigma, calmest to jumpiest, -1.32%, -0.63%, +1.17%, +2.03%, +3.64% a trade; held-out
   (764): -1.08%, -0.10%, +2.63%, -0.51%, +4.99% (`reports/fade_volsize/dev.json`, 2026-11-08). Forward shadow, as
   published on the nightly scoreboard of 2026-12-15 (228 alerts, not decided): equal size +0.27% a trade, vol-up
   sizing +1.54%; the 36 calm alerts averaged -0.9%, the rest +0.49%. It was found after looking, so only the forward
   record can decide it.
2. Every one of those figures is a candle replay of every alert, with no borrow check and no short-sale price test.
   On the live record the trades a real account could not have sold as booked have carried the winners (2026-11-16:
   the 9 of 22 paper shorts that fail the borrow rule made +$2,046 while the other 13 lost $5,031; 2026-11-23: 15
   pre-cohort shorts with no
   exclusion flag lost 8.9% a trade while 14 flagged ones won 64% of the time; 2026-12-14 and 12-15: the day's winner,
   CNEY and EJH, carried the price-test flag and is left out of the registered review). The registered short review
   counts only shorts with no exclusion flag.

A jumpy small cap is also the kind of stock that fell 10% the day before or earlier the same day. If the volatility
effect lives in stocks under the price test, a "pass" at 300 alerts would again be the average of an order a real
account cannot send the way the replay assumes, and adopting it would repeat the borrow mistake of November. If it
exists outside them, the lead is worth carrying to its decision point with an executable-subset reading prepared.

Borrow cannot be tested in history (no stock-loan list is stored before 2026-11-04). The price test can: its flag was
computed for every training no-news fade on 2026-11-21 and stored.

## What was looked at before this plan (disclosed)

- The volatility figures and the price-test result quoted in this file, each already published.
- `prereg_fade_price_test_2026-11-21` (run once): flagged 467 events +1.37%, unflagged 864 events +1.76%, difference
  not shown. That is the split of the AVERAGE by the flag. The split of the VOLATILITY EFFECT by the flag has never
  been computed; sigma and the flag have never been in one table.
- The live record's individual trades as texted (EJH 2026-12-15, CNEY 2026-12-14 and earlier days).
- Not read for this plan: any forward outcome by flag or by sigma beyond the published scoreboard lines; the held-out
  file; the sealed price-test limit study; the LOCK-10 shadow.

## Population and data (no new choices)

`reports/fade_price_test/events.csv`: the 1,335 no-news training fades (sessions before 2026-07-01) with `net` as
stored (the champion fade: 20% stop, 60 minutes, its costs) and the price-test flag computed on 2026-11-21 with only
what was known at the tested entry. The 4 events without a flag are left out and counted. Nothing is re-priced.

sigma, exactly as registered on 2026-11-08 (`fade_volsize_study.sigma`): the standard deviation of 1-minute log
close-to-close returns over the last 30 bars that ended at or before the entry, at least 10 bars, else unknown. The
entry time is the one the 2026-11-08 study used (`reports/telegram/trades_pooled_first.csv`, joined on symbol and
session). Constants as registered, not re-estimated: CALM = 0.015072, M = 0.025540.

## The one comparison (two-sided, 95%)

On the UNFLAGGED events (not under the price test at the entry):

D_U = (sum of w x net) / (sum of w) - mean(net), with w = clip(sigma / M, 0.5, 2.0) and w = 1 when sigma is unknown.

That is the registered vol-up challenger's return per dollar minus the equal-size return on the same events.
Sessions resampled jointly, 10,000 resamples, seed 20261216; the interval is the 2.5th to 97.5th percentile of D_U.

| Outcome | Condition |
|---|---|
| TOO FEW | fewer than 300 unflagged events with a known sigma |
| HOLDS OUTSIDE THE PRICE TEST | the interval of D_U is above 0 |
| NOT SHOWN | the interval of D_U includes 0 |
| REVERSED | the interval of D_U is below 0 |

Reported beside it, deciding nothing: the same statistic on the flagged events (D_F) and the interval of D_U - D_F;
the calm-skip statistic on the unflagged events (mean of the events with sigma at or above CALM, or unknown, minus
the mean of all); and one table of three sigma groups (under CALM; CALM to under M; M and above; unknown apart) by
flag: events, average net, share won, share at -20% or worse.

## What each outcome means

- HOLDS OUTSIDE: in the backtest the volatility effect does not depend on stocks under the price test. It stays a
  backtest statement about candle fills with no borrow check; the forward record at 300 still decides, and the
  executable-subset reading prepared for that decision is then worth the owner's approval.
- NOT SHOWN: the effect is not established for the stocks a short can be sold in at the bid. The forward lead is then
  carried to its decision point with that caution written beside it; no threshold is searched to rescue it.
- REVERSED: sizing up the jumpy names would have cost money outside the price test; the same caution, stronger.
- TOO FEW: reported, nothing concluded.

In every case: no rule changes, nothing is switched, the alert books stay paper-only, and the registered short review
and the 300-alert forward decision keep their rules.

## Part B, the forward alerts: composition only, no outcome

For the forward alerts the volatility shadow already holds (`reports/fade_volup/shadow.csv` on the runner), counts of
alerts by sigma group and by what a real account could have done at the alert: under the price test at the entry
(same flag, official bars), and the stock-loan list stamped on the alert (enough shares, none or too few, no stamp).
The result column of that file is never loaded by the script. Counts only: they say how much of the jumpy group a
real account could have reached, not what it earned. They are read after the close of a session, outside alert
hours, with the vendor requests of the diagnostic class.

### Amendment A1 to Part B (2026-12-16 09:37 ET, before any Part B input was read and before any Part B number existed)

Part B as written above is withdrawn in part. It would have counted the forward alerts by the price test and by a
stock-loan class of "enough shares, none or too few, no stamp" at two order sizes. Read against earlier decisions
(which this registration should have cited and did not), that count is not mine to make:

- Owner, 2026-11-26, on `clarification_forward_borrow_split_2026-11-25.md` (then a draft): "Do not invent position sizes for
  untaken alerts. 'Too few shares' requires a predefined quantity; otherwise mark it not assessable. Keep confirmed
  zero, absent listing, and missing data separate." The withdrawn class constructed two order sizes for every alert,
  and the bot's stamp stores 0 for a listed zero and for an absent listing alike.
- The same draft (C4) keeps the forward record's flagged / unflagged split from 2026-11-23 uncomputed until its one
  read at the forward decision: "no count, no average". The draft is not accepted; drafts stay unrun.
- The price-test count of forward alerts is one of that split's rows, and the price-test events are also the
  sample of the sealed limit-order study (`prereg_short_price_test_limit_2026-11-22`).

What remains of Part B, and is all that `scripts/fade_vol_exec_forward.py` now does: for each forward alert of the
volatility shadow, sigma recomputed with the registered function from the official minute bars (a check of the
script against the shadow's own figure) and from the one-exchange minute bars the live book reads during the day.
Counts only, each with its denominator: alerts with sigma known on each feed, in the same group, on the same side
of M. No result, no price-test flag, no stock-loan stamp. Read after the close, outside alert hours.

What a real account could have reached in each volatility group stays an open question. It belongs in the forward
split that already has a draft, read once at the forward decision, and is put to the owner as an extension of that
draft (one more column: the registered sigma group), not computed here.

## Not done

No other threshold, lookback, or grouping of sigma. No split by alert type, price, time of day or year. No held-out
run. No forward outcome by flag. No re-run. No borrow proxy for the training years (none exists).

## Result (run once, 2026-12-16 09:26 ET, registration commit `cffa91c`; `reports/fade_vol_exec/result.json`): HOLDS OUTSIDE THE PRICE TEST

1,331 no-news training fades on 334 sessions (4 without a flag left out); sigma known for 1,312.

| | events | equal size, net a trade | vol-up sizing, net per dollar | difference D | 95% interval of D |
|---|---|---|---|---|---|
| not under the price test | 864 | +1.76% | +2.92% | +1.16 points | +0.58 to +1.75 |
| under the price test | 467 | +1.37% | +2.81% | +1.44 points | +0.72 to +2.15 |
| D unflagged minus D flagged | | | | -0.28 points | -1.23 to +0.67 |

By sigma group (registered constants; "stopped" = a result at -20% or worse):

| | sigma group | events | net a trade | won | stopped |
|---|---|---|---|---|---|
| not under the price test | under CALM | 203 | -0.71% | 52% | 6% |
| | CALM to under M | 281 | -0.56% | 56% | 21% |
| | M and above | 363 | +4.85% | 61% | 28% |
| | unknown | 17 | +3.56% | 53% | 29% |
| under the price test | under CALM | 74 | -2.46% | 43% | 12% |
| | CALM to under M | 135 | -0.52% | 59% | 21% |
| | M and above | 256 | +3.50% | 62% | 32% |
| | unknown | 2 | -0.01% | 50% | 50% |

Calm-skip statistic (kept minus all): +0.76 points unflagged, +0.72 points flagged.

What it means, as registered: in the backtest the volatility effect does not depend on stocks under the price test.
Outside them the fades with sigma under M (484 of 864, 56%) lost after costs and the fades at or above M carried the
whole average. The two groups' effects are not told apart.

What it does not show. (1) It is the same training period in which the effect was first seen, so it is not a second
confirmation of the effect; it answers only where in that sample the effect sits. (2) Borrow is not in it: nothing
here says the jumpy fades had shares to borrow. (3) Candle fills and modeled costs, as in every backtest figure of
the fade. (4) Nothing is adopted; the forward record at 300 alerts decides the challengers.

### Beside the result, not part of the registration (exploratory description of risk, same events, same weight)

Computed after the run to describe what the registered weight does to losses; it validates nothing.

| Unflagged events, same average dollars | equal size | vol-up sizing |
|---|---|---|
| net a trade | +1.76% | +2.92% |
| worst session (sum of that day's trade returns) | -73.7% | -87.0% |
| deepest drawdown (running sum of trade returns) | -195.6% | -275.0% |
| sessions that lost | 44% | 43% |
| dollars lost at the 180 stopped trades | 1.00 | 1.21 |
| net a trade without each book's best 5% of trades | -0.16% | -0.30% |
| first part of the period (2025-01 to 2025-09, 352 events) | +1.89% | +2.68% |
| second part (2025-10 to 2026-06, 512 events) | +1.67% | +3.11% |

Reading: the weight raises the average in both parts of the period and deepens the drawdown by about 40%; the jumpy
group is stopped more often (28% against 6% for the calm group), and with or without the weight the average is
carried by the best 5% of trades.

## Part B result (run once, 2026-12-16 16:14 to 16:22 ET, after the close; `reports/fade_vol_exec/forward/feed_agreement.json`)

Features only, as narrowed by amendment A1: the 228 forward alerts of the volatility shadow through 2026-12-15 (32
sessions). No result of any alert was read; the input holds none. Every bar set was read (456 of 456). The script's
own check: sigma recomputed from the official bars is within 5% of the shadow's figure for 225 of the 225 alerts
that have one.

| Official sigma group (228 alerts) | alerts | free feed: same group | free feed: another group | free feed: sigma unknown |
|---|---|---|---|---|
| under CALM | 36 | 17 | 15 (12 middle, 3 at or above M) | 4 |
| CALM to under M | 66 | 22 | 24 (all at or above M) | 20 |
| M and above | 123 | 64 | 2 (middle) | 57 |
| unknown | 3 | 3 | 0 | 0 |

| Of the 225 alerts whose official sigma is known | count |
|---|---|
| sigma known from the free feed as well | 144 (64%) |
| not known from the free feed (fewer than 10 one-exchange bars in the 30 minutes before the entry) | 81 (36%) |
| known on both and in the same group | 103 of 144 |
| known on both and on the same side of M | 115 of 144 (51% of the 225) |
| known on both and on the wrong side of M | 29 of 144 (27 read as jumpy that are not; 2 the other way) |

Reading. The vol-up weight needs sigma at the decision. The feed the live book reads during the day gives the
official side of M for about half of the forward alerts (115 of 225). For the group that carries the training effect
(M and above, 123 alerts) it knows 64 and is silent on 57. Where it errs it errs upward: 27 of the 102 alerts that
are officially below M read as jumpy on one exchange, which under vol-up sizing would enlarge the positions the
training sample shows losing. So the registered weight, as defined on official bars, cannot be applied at the
decision from the current feed for roughly half the alerts. This is a fact about the input, not about the effect:
the shadow keeps scoring the registered weight on official bars, and the forward decision at 300 alerts is unchanged.

What it does not show: any result by group (none was read); whether a sigma from official bars that are 16 minutes
old (free) would carry the effect (a different definition, not tested); anything about borrow.

## Part C (registered 2026-12-16 16:28 ET, before any Part C number existed): would official bars that are 16 minutes old give the same group?

**Why.** Part B shows that the feed the live book reads cannot give the registered sigma at the decision for about
half the forward alerts. The vendor's plan terms make the official (all-exchange) bars free once they are 15 minutes
old. So one no-cost question remains before the input problem is called a data-access problem only: is the group an
alert gets from official bars as they stand 16 minutes before the entry the group it gets from the registered sigma?
This is a question about an input. It is not a test of the vol-up weight and reads no result.

**Definition (one change, no other).** Delayed sigma = the registered function (`fade_volsize_study.sigma`,
unchanged: the last 31 completed official minute closes before the knowledge time, at least 11 of them) with the
knowledge time set to the entry minus 16 minutes (15 minutes of delay plus one minute for the bar to be complete and
served). The entry itself, CALM and M are unchanged.

**Population and data.** The same 228 forward alerts as Part B, from the same input file (features only: it holds no
result) and the official bar sets Part B saved. No vendor request. A bar set that cannot be read leaves the field
unknown.

**Counted, each with its denominator.** Of the alerts whose registered official sigma is known (225 in Part B):
delayed sigma known / unknown; same group; same side of M; the table of registered group by delayed group; and of the
official M-and-above alerts how many the delayed sigma reads at or above M, below it, or cannot read.

**Reading rule, fixed now.** "A stand-in worth one forward shadow" only if the delayed sigma is known for at least
90% of the alerts whose registered sigma is known AND falls on the registered side of M for at least 90% of those it
knows. Otherwise "not a stand-in". The two 90% figures are working thresholds of mine with no measurement behind
them; the counts are reported whatever they are, and a result near a threshold is said to be near it.

**What each reading would lead to.** A stand-in changes no size and adopts nothing: it would justify registering one
record-only forward shadow of the delayed definition, read with the existing one at the 300-alert decision. Not a
stand-in closes the no-cost route: the registered weight then needs the real-time official tape at the decision, an
entitlement that is the owner's spending decision.

**Not done.** No result of any alert is read. The training sample is not scored under the delayed definition (that
would be a performance test of a new variant, and is not run here). Nothing by the price test or by stock loan.

**The 15-minute term, checked once.** One probe on the runner (two bar requests, diagnostic budget class): official
bars ending 16 minutes before the request, and official bars ending 5 minutes before it. Its outcome is recorded
with the result. If the first is refused, Part C is moot and is reported as such.

Run once: `python scripts/fade_vol_delayed_agreement.py` (it refuses a second run while its output exists).

## Part C result (run once, 2026-12-16 16:30 ET; `reports/fade_vol_exec/forward/delayed_agreement.json`): NOT A STAND-IN

Registration commit `4338dad`, script `fa4c081`. Features only: the same 228 forward alerts (32 sessions), the 228
official bar sets Part B saved (none missing), no vendor request, no result read.

The 15-minute term, checked once on the runner at 16:30:21 ET with its own keys (two requests, diagnostic budget
class): official bars asked through 16 minutes before the request were served (the last bar was the one that began
16 minutes 21 seconds earlier); official bars asked through 5 minutes before it were refused ("subscription does not
permit querying recent SIP data"). One observation after the close, not a measured delivery bound.

| Registered sigma group (228 alerts) | alerts | delayed: same group | delayed: another group | delayed: unknown |
|---|---|---|---|---|
| under CALM | 36 | 33 | 3 (middle) | 0 |
| CALM to under M | 66 | 30 | 35 (32 under CALM, 3 at or above M) | 1 |
| M and above | 123 | 70 | 40 (29 middle, 11 under CALM) | 13 |
| unknown | 3 | 3 | 0 | 0 |

| Of the 225 alerts whose registered sigma is known | count | rule |
|---|---|---|
| delayed sigma known | 211 (93.8%) | at least 90%: met |
| delayed sigma unknown | 14 | |
| known on both and on the registered side of M | 168 of 211 (79.6%) | at least 90%: not met |
| known on both, wrong side: registered M and above, delayed below M | 40 of 211 | |
| known on both, wrong side: registered below M, delayed at or above M | 3 of 211 | |
| known on both and in the same group | 133 of 211 | |

Reading, by the rule fixed before the run: **not a stand-in**. The result is not near the threshold (79.6% against
90%). Official bars 16 minutes old are there for most alerts, but they place the alert on the registered side of M
in four cases of five, and the misses are almost all one way: of the 123 alerts the registered sigma puts at M and
above, the delayed sigma finds 70, puts 40 below M and cannot read 13. The movement that makes an alert jumpy is
often inside the last 16 minutes, which the delayed bars do not hold.

What follows. The no-cost route is closed. Neither input the runner can have at the decision today gives the
registered group: the free one-exchange feed is silent or wrong for about half the alerts (Part B) and errs upward;
the delayed official bars miss 53 of the 123 jumpy alerts (Part C) and err downward. Applying the registered vol-up
weight at the decision needs the official tape in real time, an entitlement that is the owner's spending decision.
Nothing changes in the shadow or in the forward decision at 300 alerts: it keeps scoring the registered weight on
official bars.

What it does not show: any result by group (none was read); whether a weight built on the delayed sigma would carry
any effect (a different rule; not tested, and not proposed); anything about borrow. The direction of the misses is
a description of this sample, not a reason to build a rule on it.
