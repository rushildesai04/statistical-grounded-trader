# Pre-registration: the daily model's DOWN-DAY long calls on large caps it never saw (`downday-fresh-v1`, 2026-12-26)

Status: FROZEN before any number below is computed. Script `scripts/downday_fresh_study.py`, run ONCE. Owner brief of
2026-12-26: find the strongest remaining opportunity in the registry, test it against simple and demanding
benchmarks on unseen data, reject weak candidates quickly, do not wait for April.

## Why this one
After tonight's reads the registry holds one lead that is both statistically alive and sits where execution is
plausible (liquid large caps, long only, one order at the close):
- On the model's 2018 to 2026 out-of-sample record of the 21 modelled names, a long call made on a day the stock was
  down 1% or more at the decision earned +0.70% the next day on the 8 names the cut was first seen on and +0.58% on
  the 13 names it was then checked on; "any down day, no model" earned +0.25% / +0.33%; a long call on any other day
  earned an ordinary day (`book_cases_2026-11-19.md`). Read off data already seen: a lead.
- Its forward ledger (`prereg_megacap_downday_forward_2026-11-19.md`) decides on 2027-04-30 and is not touched here.
- The 80 fresh large caps of `prereg_fresh_names_2026-11-17.md` were chosen without hindsight and scored once, two
  days BEFORE the down-day cut was found. Their long calls as a whole did not beat the other stocks of the same day
  (+0.036%, p 0.069: that test FAILED and stays failed). Nothing about them was ever read by the stock's move on the
  decision day. They are an unseen sample for this cut, and it exists today.

Against it, stated before the run: the model "adds when, not which"; calls bunch after falls, when everything
bounces; large-cap reversal is small after costs in the literature; the 21-name record decayed by year. If the model's
down-day calls do not beat a plain dip on the same day, the lead is a market-timing artefact and the megacap long
book has no selection edge to wait for. A FAIL is at least as likely as a PASS.

## Sample (nothing chosen now)
The 80 names of `reports/fresh_names/universe.json`, the frozen model, parameters and quarter-hour features of the
fresh-names study, its training window 2020-01-02 to 2026-06-30 only. The held-out months (2026-07-01 to 2026-10-28)
stay sealed: not predicted, not read.
- Stock's move at the decision: `exp(t_gap + t_r_intraday) - 1` from the stored feature row (the quantity the
  forward ledger uses). DOWN = below -1%.
- DOWN-DAY CALL = long call AND DOWN. PLAIN DIP = DOWN and no long call.
- Return = next close-to-close return of the feature row (`label`); cost 4 basis points a round trip (the registered
  megacap cost).

## Tests (two, alpha 0.025 each; one-sided session bootstrap, 10,000 resamples, seed 20261226)
- **T1, it pays.** Mean net of the down-day calls, per session with at least one (session mean of the calls): above
  0 with the lower bound above 0, and above 0 in each half of the window (split 2023-04-01).
- **T2, the model adds to the dip.** Per session with at least one down-day call AND at least one plain dip: mean
  return of the down-day calls minus mean return of the plain dips of that same session. Mean above 0 with the lower
  bound above 0. Same day, same kind of day for the stock: the market's bounce is in both legs.
- Size: at least 2,000 down-day calls on at least 60 names; fewer = NO VERDICT, counted as not established.
**PASS = T1 and T2.** Anything else = FAIL.

## Reported, never criteria
Calls, mean, winners, worst five; the plain dip's mean; long calls on other days; an ordinary day; by year; at twice
the cost and at 30 basis points (tonight's quote measurement put one megacap session's cost spread at 23 basis points
standard deviation); share of names where down-day calls beat that name's plain dips; the five best sessions' share.

## What follows
- PASS: the down-day call is supported on unseen stocks. Then, and only then: a record-only prospective ledger of
  down-day calls on these 80 names (decisions at 15:50 ET, registered count and read date before its first row), and
  the down-day subset of the megacap rehearsal is what gets measured at the paper venue first. No book changes, no
  money, nothing about the 2027-04-30 decision changes.
- FAIL: the lead is labelled "not confirmed on unseen stocks"; no engineering goes to it before its own forward
  decision; the megacap long book is described as a market-timed long exposure with no demonstrated selection edge.
- No variant (another threshold, another horizon, a different model) is tried on this sample after the result.
