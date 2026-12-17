# Amendment `scoreboard-rec-checks-v1` (2026-12-17): additional checks before a scoreboard result is recommended

Written 2026-12-17, 10:46 ET, **before any implementation** and before the forward count reaches 300 (234 in 33
sessions after 2026-12-16; counts only were read). Owner, 2026-12-17: "Proceed with B. Build, review, merge,
guarded-deploy, and verify the additional recommendation checks before the 300-event read." and "Preserve the
original registered calculations and verdicts. Store the additional checks separately, with their definition and
amendment date. They may withhold promotion; they must not rewrite an original result."

This document is the definition. It supersedes sections 4 and 5 of `proposal_selection_value_2026-12-17.md` where
they differ. No forward result of any challenger was read to write it.

## 1. What stays exactly as registered

Every registered statistic, alpha, seed, resample count, sample and verdict of every scoreboard source. The
scoreboard keeps computing and printing them unchanged ("collecting", "READY: beats the live rule", "READY: worse",
"READY: no difference", and "READY: not a recommendation" where a registered size range is not met). Nothing in
this amendment changes a row of that table.

The registered question is: did the challenger's sum of results per session beat the live rule's? That question is
answered correctly by the registered test. A challenger that holds less of a losing rule does improve session
returns, and the test says so. What the registered test does not separate is **why** the sum improved:

- **exposure reduction (or increase)**: fewer or more dollars at work, with no information about which trades are
  better;
- **selection value**: the dollars sit on better trades than the live rule's average dollar.

Both are real effects on the sum. Only the second is a reason to size or skip by the challenger's rule; the first
is a decision about how much of the book to run, which the owner can make directly and which reverses when the
rule's mean changes sign. The additional checks exist to tell the two apart, and to keep absolute profitability in
view, before a "beats" is put forward as a recommendation.

## 2. Definitions

For one challenger, on the events of its saved read (section 6). `net` is the forward record's result of an event:
gross result minus the round-trip cost minus the locate, each a fraction of the position's dollars
(`alert_fade_test.score`: `net = gross - cost_rt - LOCATE`).

**Sizing challenger** (a size weight `w` for every event; `w = 0` is a skip):

| Quantity | Definition |
|---|---|
| Exposure | `W = sum of w` over the events |
| Challenger, per dollar | `Rx = sum(w x net) / W`: the result of the average dollar the challenger puts to work |
| Live rule, per dollar | `Rc = sum(net) / n` over the same events: every event at size 1, so per dollar is per trade |
| Selection value | `D = Rx - Rc` |

- **Skipped events** (`w = 0`) are in `Rc` (the live rule trades them) and are in neither the numerator nor the
  denominator of `Rx`: no dollar was at work and no cost was paid.
- **Variable sizing**: `Rx` is the dollar-weighted mean. Multiplying every size by the same constant leaves `Rx`,
  and therefore `D`, unchanged, so the level of exposure cannot move it. A random skip, or sizes unrelated to the
  outcome, give `D = 0` on average whatever the live rule's mean is.
- **Costs**: exactly the registered record's, nothing added. All of them are proportional to the dollars traded,
  so a size of 2 pays twice the cost of a size of 1 and the per-dollar cost is the same. Not in the record, and so
  not in `Rx`: a fixed cost per order (there is none in the cost model), and any worsening of the price with size
  (a 2x order is priced like a 1x order). The second is a stated limit: the ledger's `thin` flag shows quoted size
  is often below even the 1x order.
- **Zero exposure and unstable denominators**: the checks are NOT EVALUABLE, and the recommendation is withheld,
  when `W` is zero, when any weight is negative or not a finite number, when the events span fewer than two
  sessions, or when `W` is zero in any one of the resamples of section 4 (a challenger whose dollars sit in so few
  sessions that a resample can miss all of them has no stable per-dollar result). No tuning number is involved.

**Same-size challenger** (a delayed entry, another hold, another exit; its own `net_x` beside the live rule's
`net_champion` on the events both legs traded): `Rx = sum(net_x) / n`, `Rc = sum(net_champion) / n`, `D = Rx - Rc`.
Exposure is 1 throughout; it is not evaluable with fewer than two sessions.

## 3. The conditions, and whether each is a point estimate or a bound

A challenger is **recommended** only if all of C0 to C4 hold. Otherwise the recommendation is **withheld**, with
the first failing condition named.

| | Condition | Applies to | Why that form |
|---|---|---|---|
| C0 | the original registered verdict is "READY: beats the live rule" | the registered result, unchanged | the amendment adds conditions; it removes none |
| C1 | selection value: the lower bound of `D` is above 0 | **a confidence bound**: one-sided, at the challenger's own registered alpha (0.05; 0.05 / 4 or 0.05 / 2 inside the three studies that registered a division) | a claim that the rule selects needs the same standard of evidence as the registered claim that it beats |
| C2 | absolute result: `Rx` is above 0 | **a point estimate**, as a necessary condition; its one-sided 95% lower bound `Lx` is computed and printed beside it | see below |
| C3 | the registered forward test of the rule itself (amendment F1) has been decided and is not DROP | the registered verdict, looked up; not recomputed | a size or variant of a dropped rule has nothing to apply to; before F1 is decided the recommendation is withheld as pending |
| C4 | the choice among the challengers read together: adjusted p-value below 0.05 (section 5) | **a bound across the family** | section 5 |

On C2. Beating a losing baseline does not support promotion: a challenger with `Rx` at or under zero is reported as
"beats the live rule and still loses per dollar" and is withheld, whatever C1 says. A positive point estimate does
not establish an edge either, so the bound `Lx` is always shown and the wording is fixed:

- `Rx > 0` and `Lx > 0`: "per-dollar result above zero, lower bound above zero";
- `Rx > 0` and `Lx <= 0`: "per-dollar result above zero on the point estimate; **not established** (lower bound at
  or under zero)".

C2 is not made a bound condition because whether the fade has an edge at all is the question of the registered
forward test (F1: mean above 0 and lower bound above 0) and of the registered short review, on their own samples
and criteria; C3 ties the recommendation to F1's verdict instead of duplicating it with a second threshold. The
live rule's own `Rc` and its bound are printed in the same block. A recommendation under this amendment is a
candidate for the PAPER book's size or variant. It is never a statement that an edge exists, and never by itself a
reason for real money (the same words the registered KEEP carries).

## 4. Uncertainty: how the pairing and the dependence inside a session are kept

- **Whole sessions are resampled**, with replacement, 10,000 times, seed 20261106 (the scoreboard's own constants).
  Trades of one day move together; resampling days, never single trades, keeps that dependence in every bound.
- **The comparison stays paired.** Within a resample, the challenger's sums and the live rule's sums are taken from
  the same resampled sessions and therefore the same events. `Rx`, `Rc` and `D` are recomputed inside each
  resample from those sums (numerators and denominators both), so the variability of the exposure `W` is part of
  the bound.
- **One set of draws for every challenger of the family.** The same resampled sessions are used for all
  challengers read together, which keeps the dependence between challengers (they are scored on the same events)
  for section 5.
- Lower bounds are quantiles of the resampled values: `D` at the challenger's registered alpha, `Rx` and `Rc` at
  0.05.

## 5. Choosing among the challengers read together

**The existing registered corrections stay**: 0.05 / 4 inside `prereg_fade_challengers`, 0.05 / 4 inside
`prereg_fade_exits`, 0.05 / 2 inside `prereg_fade_hold`, 0.05 for each of the seven sizing registrations. They
govern C0 and C1.

**What they do not cover.** Seventeen fade challengers from ten registrations are read on the same night, and the
sizing registrations say the owner chooses at most one. Choosing the best of many raises the chance that the one
chosen has no value, and nothing registered limits that chance across the ten registrations. The error that
matters for a promotion is therefore family-wise: the probability that any challenger without selection value is
recommended.

**The added rule (fixed here, before any result).** Family: every fade challenger of the saved read that is
evaluable. For challenger k, `t_k = D_k / se_k`, where `se_k` is the standard deviation of its resampled `D`. The
reference distribution is the maximum over the family of `(D*_k - D_k) / se_k`, resample by resample, on the shared
draws of section 4 (a single-step maximum-statistic adjustment; it uses the dependence between challengers instead
of assuming the worst case). The adjusted p-value of k is the share of resamples whose maximum is at or above
`t_k`. C4 holds when it is below 0.05. A challenger that is not evaluable, or whose `se_k` is zero, is outside the
family and cannot be recommended. The megacap overlay is another book and is a family of its own.

**If several are recommended**: they are listed in ascending order of adjusted p-value (ties by name). The
scoreboard names all of them; the owner chooses at most one sizing challenger, as registered.

**Statistical justification and expected sensitivity** (synthetic data only; code in the appendix; 300 events, 43
sessions, 17 challengers of which at most one carries real selection value, 1,000 repetitions; the family-wise
column is the share of repetitions in which at least one of the 16 challengers without value passes C1 / C4):

| True selection value of the one informative challenger (points per dollar) | It passes: registered alphas only | It passes: Bonferroni over 17 | It passes: this rule | Any of the 16 without value passes: registered alphas only | Bonferroni over 17 | this rule |
|---|---|---|---|---|---|---|
| 0 | 5.5% | 0.8% | 0.5% | 37.2% | 7.5% | 6.9% |
| about +0.8 | 54.1% | 19.6% | 18.3% | 37.1% | 8.2% | 7.2% |
| about +1.6 | 95.5% | 76.9% | 77.3% | 38.2% | 8.0% | 7.2% |
| about +2.9 | 100% | 99.9% | 99.9% | 37.7% | 7.1% | 6.3% |

(Live rule's true mean 0; at a true mean of -2% the figures are within two points of these.)

Reading. Without a family rule, about three readings in eight would put forward at least one challenger that has
no selection value: that is the justification. With the rule that share is about 7% in this simulation, a little
above its nominal 5% (43 sessions is a small number of clusters for a resampled bound; said, not hidden). The
price is sensitivity to small effects: a true selection value of about 0.8 points per dollar is recommended about
one time in five instead of one in two, about 1.6 points three times in four instead of nineteen in twenty, and
about 2.9 points in every case. An effect that is withheld at 300 is not rejected: its registered row stays on the
board and its evidence keeps accumulating in the record. In the simulation the challengers are nearly independent,
so this rule and Bonferroni behave alike; on real challengers that share inputs the maximum-statistic rule is the
less conservative of the two at the same family-wise level, which is why it is the one adopted.

The simulated population is invented (30% stopped at -22%, the rest normal, a common session shock, about 18
points of dispersion a trade). The percentages illustrate the trade-off; they are not forecasts for the real read.

## 6. One saved read

The registrations say "at forward n >= 300" and the scoreboard recomputes every night. The additional checks are
computed **once**: on the first night on which a fade challenger has 300 or more events, for every fade challenger
that has 300 or more that night, on the events present that night. The result is saved with the registered rows of
that night, the amendment's name and date, and this definition's file name. It is never overwritten. Later nights
keep printing the registered table as before, and print the saved checks under the date of the read.

- Nothing of the additional checks is computed before that night: no early look at a per-dollar figure.
- A fade challenger below 300 on the night of the read is recorded as "not in the saved read" and gets no
  recommendation from this amendment; it is flagged for the owner.
- C3 is looked up each night until amendment F1 is decided, then stays. It is a registered verdict, not a result of
  this amendment.
- If the saved file cannot be read, nothing is recommended and the report says so; the file is not replaced.

## 7. Where it is stored and shown

| | Original (unchanged) | Additional (separate) |
|---|---|---|
| Rows and verdicts | `reports/learning/scoreboard.json` key `rows`; the table in `scoreboard.md` | `reports/learning/recommendation_checks.json` (the saved read, written once); `scoreboard.json` key `checks`; a second section in `scoreboard.md` headed with the amendment's name and date |
| Nightly line | "learning: N/300 forward trades; ..." with the registered "READY: beats" names | appended after the read: "after the 2026-12-17 checks: recommended ... / none; withheld ..." |
| The site's learning table | the registered status chip, unchanged | a second chip beside it with the check's outcome |

## 8. Verification before the read (synthetic cases, in the test file)

1. A random exposure reduction against a losing baseline: the registered verdict reads "beats"; C1 fails; withheld
   as exposure reduction without selection value shown.
2. A genuinely informative selector on a profitable baseline: recommended.
3. A challenger that beats the baseline with selection value and still loses per dollar: withheld by C2.
4. Zero exposure, a negative or non-finite weight, one session, and exposure concentrated in so few sessions that
   a resample misses it: not evaluable, withheld.
5. The registered rows with and without the amendment are identical; the saved read is written once and not
   replaced; F1 undecided, dropped or unreadable withholds; many challengers without value are held near the
   family-wise level.

## 9. What this amendment does not do

It recommends no size change, promotes no trading rule, changes no trade, reads no result early, and involves no
spending. It does not address whether the fade has an edge (F1 and the registered short review decide that). It
can only withhold a recommendation that the registered verdict alone would have made.

## 10. Clarifications fixed during the build (2026-12-17, before any result)

Written while the code was built, with the forward count still below 300 and no per-dollar figure computed on any
real event. Each settles something sections 1 to 9 left open; none changes a condition.

1. **C3, how it is looked up.** The forward record now writes F1's verdict at F1's own decision points beside its
   month-end figures (`reports/alert_fade/forward_summary.json`, key `decisions`, from `alert_fade_forward.decisions`:
   the first finished month-end with 300 or more trades and, only after a "continue", the first with 600 or more).
   C3 looks that verdict up and re-derives nothing. C3 holds only on KEEP. "continue to 600" is F1 not decided: the
   recommendation is withheld as pending, with every number of the checks shown, exactly as section 3 says. DROP
   withholds. Before the first decision point the state is "not decided" (pending). A file that cannot be read, or
   a month-end with 300 trades and no verdict written, is "unknown" and withholds. A month-end between the two
   points is not a decision point and changes nothing. (The first build re-derived the verdict from the month-end
   means and read "continue" as passing; the independent review of 2026-12-17 found that it could differ from the
   registration, and it was replaced before merge and before any result.)
2. **The count that starts the read** is the registered row's own `n` (300 or more for at least one fade
   challenger). The checks read the registered frames as they are: a result or a size that is missing makes that
   challenger not evaluable; nothing is dropped or filled.
3. **Each family is resampled over its own sessions**, so the fade family's numbers do not depend on whether the
   megacap overlay is in the read.
4. **A registered "beats" is never shown alone.** The page and the nightly line show tonight's registered rows.
   Beside every row that reads "beats" tonight, or read "beats" in the saved read, stands one of: the saved
   outcome; "withheld, pending: the additional checks are not read yet"; "withheld: not in the saved read (decided
   separately, owner)"; "withheld: the saved read (date) did not read "beats"" (the registered verdict turned to
   "beats" on a later night: a later look, not the read); or "withheld: recommended at the read; the registered
   verdict has changed since" (the saved outcome stays readable in the second section; it is not put forward on a
   night when the registered row no longer reads "beats").
5. **The nightly line** is the scoreboard's own line word for word, with the outcome appended after it. The digest
   drops a line longer than 300 characters whole, so the appended part shortens in fixed steps (names and reasons;
   counts; and, last, a line that names no challenger and points to the scoreboard) rather than letting the
   registered names be sent without the outcome beside them.
6. **A failure never stops the registered scoreboard.** If the checks cannot be made or saved, or the saved file
   cannot be used, the registered table, rows and line are written as before, the reason is printed, and nothing is
   recommended. A read that could not be saved showed no number and is made on the next night; a saved file is
   never replaced, readable or not.
7. **Every outcome carries the absolute result** in the fixed wording of section 3, including the withheld ones.

## Appendix: the sensitivity simulation (synthetic; run 2026-12-17 10:44 ET, seed 20261217)

```python
import numpy as np

REPS, BOOT, N, PER, K_SIZE, K_COL, RHO = 1000, 2000, 300, 7, 7, 10, 0.3
rng = np.random.default_rng(20261217)
SESS = np.arange(N) // PER
S = SESS.max() + 1


def world(mu, lam):
    stop = rng.random(N) < 0.30
    m = (mu + 0.30 * 22.0) / 0.70
    net = np.where(stop, -22.0, rng.normal(m, 13.0, N)) + rng.normal(0, 3.0, S)[SESS]
    g = rng.normal(size=N)
    z = np.sqrt(RHO) * g + np.sqrt(1 - RHO) * rng.normal(size=(K_SIZE, N))
    z[0] = lam * (net - net.mean()) / net.std() + np.sqrt(max(1 - lam ** 2, 0)) * z[0]      # the informative one
    w = np.clip(1 + 0.5 * z, 0.25, 2.0)
    w[1] = (z[1] > -0.84).astype(float)                                                    # a skip of about a fifth
    cols = net + rng.normal(0, 6.0, size=(K_COL, N))
    return net, w, cols


def stats(net, w, cols, pick):
    def per(arr): return np.stack([np.bincount(SESS, a, S) for a in arr])
    num = np.vstack([per(w * net), per(cols)]); den = np.vstack([per(w), np.ones((K_COL, S)) * PER])
    c, n = np.bincount(SESS, net, S), np.full(S, float(PER))
    d = num.sum(1) / den.sum(1) - c.sum() / n.sum()
    db = num[:, pick].sum(2) / den[:, pick].sum(2) - (c[pick].sum(1) / n[pick].sum(1))      # K x BOOT
    se = db.std(1)
    t = d / se
    tmax = ((db - d[:, None]) / se[:, None]).max(0)
    reg = np.array([0.05] * K_SIZE + [0.05 / 4] * 4 + [0.05 / 4] * 4 + [0.05 / 2] * 2)        # the registered alphas
    lo_reg = np.array([np.quantile(db[k], reg[k]) for k in range(len(reg))])
    return d, lo_reg, np.quantile(db, 0.05 / 17, axis=1), (tmax[None, :] >= t[:, None]).mean(1)

# for mu in (0, -2) and lam in (0, 0.10, 0.20, 0.35): 1,000 worlds each; passes = lo_reg > 0, Bonferroni bound > 0,
# adjusted p < 0.05; reported for challenger 0 (the informative one) and for any of challengers 1 to 16.
```
