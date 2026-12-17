# Pre-registration: the timed exit's mark when nothing trades in the exit minute (diagnostic `fade-exit-mark-v1`)

Status: FROZEN 2026-12-16 15:22 ET, before any outcome is computed. Script: `scripts/fade_exit_mark_diag.py`, run ONCE.
A diagnosis of how the tested result is scored. It adopts nothing and changes no rule, statistic or stored record.

## Source

2026-12-16, NWGL short: the 60-minute exit decision (13:54:33 ET) fell inside an exchange volatility halt
(13:46:18 to 13:56:18, the exchange's public halt list). The live estimate booked the exit at a print 503 seconds old.
No exit could be executed at the decision; the first possible cover was the reopening. The same day XHLD's exit mark
was a 359-second-old print on our one-exchange feed (no halt).

The tested replay has the same property by construction. Its timed exit is "the last bar's close" among the official
one-minute bars inside the 60 minutes (`scripts/alert_fade_test.py::cover`; the settled replay uses the same rule,
`sgt.fast.would_have.cover`). When no bar trades in the exit minute, the mark is an earlier print. Nobody has measured
how often that happens in the tested population or what the next traded price was (search of `docs/findings` and
`scripts` for the timed exit, the exit minute and stale exit marks, 2026-12-16: reviews of single trades only).

## Question

Among the tested fades that reach the timed exit, how many have no official bar in the exit minute, and how far is
the first official open at or after the exit time from the registered mark?

## Population and data (no new choices)

Training events only: `reports/fade_news/dev_events.csv` (sessions before 2026-07-01; `net` = the registered result:
20% stop, 60 minutes, real costs, 0.5% locate), joined on symbol and session to the entry time, entry price and cost
of `reports/telegram/trades_pooled_first.csv` (rows of sessions before 2026-07-01 only; later rows are dropped at
load, before anything is computed). `reports/fade_news/holdout_events.csv` is never opened. No forward or live outcome
is read. Bars: the local official one-minute bars (`data/alpaca`), regular hours. No network.

Primary population: the no-news fades (`news_own == 0`), the live book's population. Secondary: all training fades.

## Baseline check (before any new figure is read)

For every joined event the script recomputes the registered net from the bars (the stop, else the last close, less
cost and locate). If any recomputed net differs from the stored `net` by more than 1e-9, or an event has no entry row,
the script writes `status: "baseline mismatch"` with the count and stops: no statistic below is computed.

## Definitions

- T = entry time + 60 minutes. The exit minute is the minute starting at T - 1 minute.
- A trade is TIMED when the stop was not reached inside the window and the session has an official bar starting at
  or after T. Stopped trades and trades whose window runs into the close are counted and left out.
- Gap g = whole minutes between the start of the last bar inside the window and the exit minute. g = 0: a bar traded
  in the exit minute.
- Registered mark = the close of that last bar. Alternative mark = the open of the first official bar starting at or
  after T (the first print a market order sent at the timed exit could have met). Wait = minutes from T to that bar.
- Difference d = return at the alternative mark minus return at the registered mark, in return points on the entry
  price: (registered mark - alternative mark) / entry. Negative = the registered mark flatters the short.
- Buckets by g: 0; 1 to 4; 5 or more (the length of an exchange volatility pause or longer; a bucket of gaps, not of
  halts: no halt record exists for the training period in this repository).

## Statistics

1. Counts: all events, stopped, into the close, timed; timed by bucket; the wait's median and 90th percentile by bucket.
2. Per bucket with g >= 1: mean return at the registered mark, at the alternative mark, mean d with a 95% interval
   (sessions resampled, 10,000 resamples, seed 2026121602), the share of trades with d < 0, the worst d.
3. Population effect E = mean of d over ALL events of the population (d = 0 for g = 0, stopped and into-the-close
   trades), with the same interval. This is how far the tested average moves if every timed exit with no bar in its
   minute is marked at the next open.

## Reading, fixed now

| Result on the primary population | Reading |
|---|---|
| E's interval inside -0.10 to +0.10 points | The tested average does not rest on exit marks without a trade. A halted or silent exit is a per-trade labelling matter |
| E's interval wholly below 0 and E <= -0.25 points | The tested average is overstated by such marks by about E. Next step (owner's): a secondary column on the forward record with the alternative mark; amendment F1's registered statistic stays as it is |
| E's interval wholly above 0 and E >= +0.25 points | Understated by about E; same next step |
| anything else | Small or not resolved at this sample; reported with its interval, no next step |

Fewer than 30 trades in the bucket g >= 5: its row is reported as counts only (an insufficient sample, not a result).

## Not done

No held-out or forward outcome. No cut by alert type, price, time of day or volatility. No other exit rule, stop or
hold length. No quotes (there is no quote archive for the training period): the alternative mark is a print, like the
registered one, and neither is an executable price. Depth and borrow are not in this data.

## Result (run once, 2026-12-16 15:25 ET; `reports/fade_exit_mark/result.json`): DOES NOT REST ON MARKS WITHOUT A TRADE

Baseline: the registered net was recomputed from the bars for all 2,345 training events and equals the stored one for
every event.

| Training fades | all | stopped | into the close | timed | timed, bar in the exit minute | gap 1 to 4 min | gap 5 min or more |
|---|---|---|---|---|---|---|---|
| no-news (primary) | 1,335 | 302 | 43 | 990 | 936 | 46 | 8 |
| all (secondary) | 2,345 | 580 | 67 | 1,698 | 1,618 | 68 | 12 |

| Gap 1 to 4 min | n | return at the registered mark | at the next open | difference d (95% interval) | d < 0 | worst d |
|---|---|---|---|---|---|---|
| no-news | 46 | +13.35% | +13.56% | +0.22 points (-0.51 to +1.29) | 52% of 46 | -7.2 points |
| all | 68 | +13.47% | +13.46% | -0.01 points (-0.65 to +0.80) | 51% of 68 | -7.6 points |

Gap 5 minutes or more: 8 no-news trades (12 of all), median wait to the next bar 4 minutes. An insufficient sample:
counts only, not a result for or against these exits.

Population effect E (every timed exit with no bar in its minute marked at the next open instead): no-news +0.009
points per trade (95% interval -0.028 to +0.050); all +0.005 points (-0.020 to +0.031). Both intervals lie inside
-0.10 to +0.10 points.

Reading, by the table fixed above: the tested average does not rest on exit marks without a trade. 94.5% of the timed
no-news exits (936 of 990) have a bar in the exit minute; an exit across a halt-length gap is 8 of 1,335 fades (0.6%).
A halted or silent exit such as NWGL's is a per-trade labelling matter: it says nothing about the population, and the
population says nothing about that trade's own exit, which has to be read from the official trades and quotes of its
day. No next step follows from this diagnostic.

What this does not show: that a bar in the exit minute means the offer was there for the size (bars, not quotes);
anything about the held-out or forward period; anything about stops.
