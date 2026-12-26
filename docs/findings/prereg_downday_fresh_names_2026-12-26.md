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

## Result (2026-12-26 ~04:00 ET, the one run; `reports/downday_fresh/result.json`, SHA-256 3c848586...6bb16e4)
**FAIL: T1 is not met; T2 is met.** 80 names, 126,118 name-days, 2020-01-02 to 2026-06-30; 5,445 down-day calls on
79 names (size requirement met).

| Test | Sessions | Mean | Lower bound | Met |
|---|---|---|---|---|
| T1: down-day calls, session mean, net of 4 bp | 1,155 | +0.115% | -0.017% | no (halves +0.158% / +0.071%, both above 0; the bound is not) |
| T2: down-day calls minus the plain dips of the same session | 1,147 | +0.100% | +0.006% | yes |

Per name-day, pooled (reported): down-day calls +0.364% (54% winners of 5,445); plain dips +0.056% (25,591); long
calls on other days +0.076% (8,097); an ordinary day +0.057%. By year, calls against plain dips: 2020 +0.92% / +0.22%;
2021 +0.38% / +0.19%; 2022 -0.05% / -0.21%; 2023 +0.07% / +0.02%; 2024 +0.26% / +0.05%; 2025 +0.67% / +0.06%; 2026
(to June) +0.50% / +0.05%. Down-day calls beat that name's own plain dips on 57 of 77 names with 20 of each. The five
best sessions are 51% of the session total. T1 at twice the cost: +0.075% (lower bound -0.057%); at 30 basis points:
-0.145%. Worst calls: -27.0%, -26.0%, -17.4%, -14.8%, -14.2%, all in March 2020.

### Reading it
- The model's information is real on stocks it never saw: on the same day, among stocks that are down, the ones it
  calls do better than the ones it does not (T2), in every year of seven.
- That it PAYS per session after costs is not shown at the registered confidence (T1). The per-call average
  (+0.36%) is three times the per-session average (+0.12%) because calls bunch on a few heavy days: half of the
  session total comes from five sessions. A book that needs those days carries their risk (-27% in a day on the
  worst call).
- The result lives or dies on execution cost: +0.115% a session at 4 basis points, about zero near 15, negative at
  30. Tonight's quote measurement of the megacap book's own orders put one side at +7.4 basis points (-2.3 to +18.4)
  against the close it books. That is the open quantity, and it is measurable.
- One sentence of the registration's FAIL consequence is wrong for this outcome and is corrected here rather than
  applied: with T2 met, the megacap long book is NOT described as having "no demonstrated selection edge". Accurate:
  selection among down stocks shown on unseen names; profitability per session after costs not established.
The rest of the FAIL consequence stands: the lead is "not confirmed on unseen stocks" as a paying rule, no variant
is tried on this sample (no per-call weighting, no other threshold), and the forward ledger keeps its date.
