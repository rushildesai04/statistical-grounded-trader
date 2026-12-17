# Proposal: a sizing or selection challenger must pay per dollar before it is recommended (for the scoreboard's read at 300 forward alerts)

**Decided 2026-12-17 (~10:40 ET): the owner accepted option B** ("Proceed with B"). The definition that was built
is `amendment_scoreboard_recommendation_checks_2026-12-17.md`; where it differs from sections 4 and 5 below, it
governs. Two passages below were corrected the same day after the owner's review and are marked where they stand:
a pass of the registered sum test by a random skip is a correct answer to the registered question, not an error of
that test (the missing distinction is exposure reduction versus selection value), and how hard a correction is to
pass is not an argument against it.

Written 2026-12-17, 10:03 ET. **Status at writing: a proposal for the owner's decision. Section 2 is a correction already
made (a departure from three registrations). Sections 3 to 6 change nothing until the owner says so: no registered
statistic, threshold, sample or seed is altered, nothing is built, and no forward result was computed or opened for
this document.** Only event counts were read from the runner (owner's brief of 2026-12-17: "progress one bounded,
evidence-backed strategy proposal using permitted research and existing information"; "Better trade selection must
demonstrate economic value independently").

## 0. The answer first

| Question | Answer |
|---|---|
| Where does the next evidence on trade selection come from? | From records already registered. Every selection idea that survived training (time of day, price, confidence, the learned size, calm skip, vol up, expected-value size) is a forward shadow decided at 300 forward alerts. No new rule is proposed here, and none is needed to get that evidence |
| When? | The scoreboard held 234 of 300 in 33 sessions after 12-16 (about 7.1 a session): about ten sessions, so around 2026-12-31 or the first sessions of January. All 17 fade challengers are marked the same night |
| What was wrong, and is fixed (section 2)? | Three registrations recommend only when the bound passes AND the forward mean size is within 0.9 to 1.1. The scoreboard tested the bound alone and would have printed "READY to promote" without the second condition. Corrected to the registrations, with tests |
| What needs a decision (sections 3 to 5)? | Also: the scoreboard recomputes nightly after 300, which is more than one look (P7). Mainly: the registered statistic is a difference of SUMS per session. For the four sizing shadows with no registered size range it cannot tell selection from a change of total exposure. On synthetic data a challenger with no skill that skips a random fifth of the trades passes that test 40% of the time when the live rule's true mean is -3%, 22% at -2%, 6% at 0. A per-dollar test holds its 5% in every case |
| The proposal | Read every registered test as registered. Put a "beats" forward as a recommendation only if the challenger also beats the live rule per dollar, and its own per-dollar result is above zero. It can only remove a recommendation, never create one |
| Needed by | before the night the count reaches 300. A decision by 2026-12-24 leaves margin; about two hours of work follow an approval |

## 1. What is decided at 300, and what each challenger needs at the decision

`scripts/learning_report.py` (nightly) scores each shadow against the live rule on the forward record and marks it
READY at n >= 300. Counts read from the runner's scoreboard file of 12-16 (counts only): 234 events, 33 sessions,
for every fade challenger.

| Challenger | Registration | Alpha | Size rule | Registered range of the forward mean size | Input at the decision |
|---|---|---|---|---|---|
| D2, D4, H30, H90 (entry delay, holds) | `prereg_fade_challengers_2026-11-04` | 0.05 / 4 | same size | n/a | clock |
| X-TRAIL, X-VWAP, X-EMA, X-TGT (exits) | `prereg_fade_exits_2026-11-05` | 0.05 / 4 | same size | n/a | live prices during the hold |
| H120, H-CLOSE (holds) | `prereg_fade_hold_2026-11-05` | 0.05 / 2 | same size | n/a | clock |
| time-of-day size | `prereg_fade_tod_2026-11-06` | 0.05 | 0.75x before 11:00, 1.5x after | **0.9 to 1.1** | clock: available today |
| confidence size | `prereg_fade_confsize_2026-11-06` | 0.05 | 1.5x when the confidence score is 90 or more, else 0.5x | **0.9 to 1.1** | news and clock: available today (the score is already on every alert) |
| price size | `prereg_fade_pricesize_2026-11-06` | 0.05 | 1.5x for $1 to $2, 0.5x for $2 to $5, else 1.0x | **0.9 to 1.1** | the entry price: available today from the feed's print; the registered input is the official entry price, so a price near a band edge can fall on the other side |
| learned size ("brain") | `prereg_fade_brain_2026-11-05` | 0.05 | 0.5x / 1.0x / 1.5x by model tercile | none for the forward read (0.9 to 1.1 was a condition of its walk-forward test) | official one-minute bars, news, filings: **the bars are not available at the decision** |
| calm skip | `prereg_fade_calmskip_2026-11-08` | 0.05 | 0 when the pre-alert volatility is under the training 20th percentile, else 1 | none; under 1 by construction | official one-minute bars: **not available at the decision** |
| vol up | the same | 0.05 | clip(sigma / M, 0.5, 2.0) | none | the same: **not available at the decision** |
| expected-value size | `prereg_fade_evsize_2026-11-09` | 0.05 | clip(EV / mean EV, 0.25, 2.0), mean 1 on training | none for the forward read | clock, price and the same volatility: **partly not available** |

"Not available at the decision" is the result of `prereg_fade_vol_executable_2026-12-16.md`, Parts B and C: against
the registered volatility on official bars, the one-exchange feed puts 115 of 225 forward alerts on the registered
side of the median and official bars 16 minutes old 168 of 211. No no-cost input reproduces it.

So the two problems separate cleanly at this read:

1. **Selection.** Each row above demonstrates, or fails to demonstrate, its value on the official record, whatever
   data the live book has. That is the evidence on selection, and it does not depend on any purchase.
2. **Data.** Three challengers (time of day, confidence, price) could be applied the day after a decision with
   what the book already has. Four (learned size, calm skip, vol up, expected-value size) could only be applied
   with real-time official bars. A pass on one of those four is an input to the separate data decision
   (`day_audit_2026-12-16.md`, section 9); by itself it authorises nothing.

## 2. Corrected today: the scoreboard now applies the registered size range (not a proposal)

The three registrations of 2026-11-06 say, in nearly the same words (quoted from the price one): "RECOMMEND only if weighted net per session beats
equal weights with a session-bootstrap one-sided 95% lower bound > 0 ... and the forward mean weight is within
0.9-1.1". The scoreboard's `status()` tested the bound alone. A challenger whose forward mean size sits outside
the range (the first local time-of-day shadow run of 11-06 showed 1.09x on 29 events, at its edge) would have been
marked "READY: beats the live rule (owner decision)" and the nightly line would have read "READY to promote".

This is a departure of the code from an adopted definition, so it is fixed rather than proposed (owner, 2026-12-16:
a departure from an adopted definition is corrected; a change of definition is one proposal).

| | Before | After |
|---|---|---|
| The three sources with a registered range | bound alone | bound AND the mean size inside 0.90 to 1.10; outside, or unknown: "READY: not a recommendation (mean size 1.240x, registered 0.90-1.10)", never "beats", never in "READY to promote" |
| Every other source | bound alone | unchanged: their registrations name no range |
| The table | no size shown | a column "mean size [registered range]" for every sizing row |
| Statistic, alpha, seed, resamples, n | | unchanged |

Tests: `tests/ops/test_learning_report.py` (the range pinned to exactly those three sources; outside, inside, the
edges, an unknown size, an unranged source read as before). No status changes before n reaches 300: every row reads
"collecting" until then. Live on the runner once deployed and verified by hash; until then it is merged code only.

## 3. The gap that needs a decision: a difference of sums mixes selection with exposure

The registered statistic for a sizing challenger is, per session, the sum of (net x size) minus the sum of net,
and its lower bound from resampled sessions. Two different things move it:

- **selection**: the larger sizes sit on the better trades;
- **exposure**: the challenger simply holds less (or more) in total. Holding less of a losing rule "beats" it;
  holding more of a winning rule "beats" it. Neither is skill, and neither survives a change of regime.

The three registrations of section 2 guard against this with their size range. Calm skip, vol up, the learned size
and the expected-value size have no such guard for the forward read. Calm skip cannot have one: skipping is its
definition.

How large the effect is, on synthetic data only (no trade data is read; code in the appendix; 300 trades, 7 a
session, 30% stopped at -22%, the rest normal, a common session shock, about 18 points of dispersion a trade, 2,000
repetitions, one-sided 5%):

| Live rule's true mean | A random skip of a fifth (no skill): passes the SUM test | passes a PER-DOLLAR test | Random sizes 0.5x to 2.0x (no skill): passes the SUM test | passes a PER-DOLLAR test |
|---|---|---|---|---|
| -3% | 39.9% | 6.0% | 0.2% | 5.5% |
| -2% | 22.2% | 6.2% | 0.5% | 5.0% |
| -1% | 13.0% | 6.0% | 1.8% | 5.8% |
| 0% | 6.2% | 6.9% | 5.3% | 5.5% |
| +1% | 2.5% | 5.8% | 12.7% | 5.6% |
| +2% | 0.6% | 4.5% | 22.7% | 4.9% |

Where the live rule's forward mean sits is not known to this document beyond figures already published: the
registered diagnostic of 2026-12-09 read +0.24% net with a 95% interval of -2.48% to +2.97% on 184 forward events.
Across that interval a skip that carries no information about the outcome passes the sum test in under 1% to about
30% of readings, and larger sizes that carry none the other way round. Each such pass is a correct answer to the
registered question: fewer dollars on a losing rule do lose less per session, and that is a real improvement of
session returns. What the pass does not show is selection value. The missing distinction is exposure reduction
versus selection value: the first is a decision about how much of the book to run, the second is the claim that
the rule picks better trades. (Corrected 2026-12-17: this paragraph first called those passes a "false-pass rate",
which described a correct answer of the registered test as an error.)

The second consequence is economic. "Beats the live rule" is relative. If the live rule's forward mean is negative,
a challenger can pass while still losing money on every dollar it puts to work. That is not a result anyone should
size a book by.

## 4. The proposal

**P1. Registered tests are read as registered.** Every statistic, alpha, seed, resample count and sample of every
registration stays as it is, and the scoreboard keeps printing them. Nothing below replaces a registered result.

**P2. A "beats" becomes a recommendation only if the challenger also beats the live rule per dollar.** For a sizing
challenger: D = (sum of net x size) / (sum of size) - (sum of net) / (number of trades), that is, its result per
dollar put to work minus the live rule's result per trade. Lower bound from the same resampled sessions, the same
seed, the same 10,000 resamples and the challenger's registered alpha, with both ratios recomputed inside each
resample; required: above zero. For a random skip or random sizes D is zero on average; for calm skip it equals the
share skipped times (mean of the kept trades minus mean of the skipped trades), which is the selection claim itself.
For the ten same-size challengers (delays, holds, exits) size is 1 throughout and D is the registered statistic per
trade: nothing changes for them.

**P3. The challenger's own per-dollar result must be above zero at the read.** (Sum of net x size) / (sum of size)
greater than 0. A challenger that loses less than a losing rule is reported in those words and is not recommended.
No margin above zero is asked for: a margin would be an arbitrary number (owner, 2026-12-09, on the source screen).

**P4. If amendment F1 reads DROP, no size is recommended from this read.** A size for a dropped rule has nothing to
size. A challenger that passed P2 and P3 on such a record would be a different rule and would need its own
registration on data it was not chosen on.

**P5. Each row carries its input class** (section 1): "decidable with today's inputs" or "needs real-time official
bars". For the second class a recommendation reads: stays a shadow; reported once as an input to the data decision.

**P6. What a pass is worth is said beside it.** Seventeen fade challengers are read the same night, with
corrections inside each study and none across studies; at 5% each, at least one pass among the seven sizing rows
would come from chance alone about three times in ten if they were independent (they are not; the true figure is unknown). The
registrations already say the owner chooses at most one. A pass is therefore a candidate size for the PAPER book
and, like the registered KEEP, never by itself a reason for real money. No registered alpha is changed. (Corrected 2026-12-17: the sentence that stood here argued against a correction
across the seventeen from how little would pass it. Ease of passing is not a criterion, and the "little power"
claim was not supported: in the amendment's simulation the registered-alpha check passes a true selection value of
about 1.6 points per dollar about nineteen times in twenty. The amendment weighs the statistical justification and
the expected sensitivity in its section 5 and adopts a rule for the choice among the challengers.)

**P7. One read.** The registrations say "at forward n >= 300" and the scoreboard recomputes every night, so after
the count passes 300 a row's status could change from night to night: more than one look at each test. The read is
the first night on which the count is 300 or more, on the events present that night; that night's rows are saved as
the decision, and later nights are printed under "after the decision" and decide nothing. (The registration of the
early-alert study already says this of its own read: "the nightly step decides on the first night the count
reaches 300".)

What the proposal cannot do: add a challenger, add a look, move a decision point, or turn a registered "no
difference" into a recommendation. It can only withhold a recommendation the registered test alone would have made.

## 5. Options

| | A. Read as registered only | **B. Registered, plus P2 to P7 (recommended)** | C. B, plus a correction across all sizing rows (Holm at 5%) |
|---|---|---|---|
| A skill-less change of exposure can be recommended | yes, for four challengers (section 3) | no | no |
| A challenger that still loses per dollar can be recommended | yes | no | no |
| Registered statistics changed | none | none (an added condition on the recommendation) | the alpha of seven registrations |
| Power to find a real selection effect at 300 | as registered | lower than A for a skip when the live rule is negative, because A's extra passes there are the exposure effect; otherwise about the same | lower for small effects (corrected 2026-12-17; the amendment's section 5 gives the simulated figures: a true selection value of about 0.8 points per dollar passes about one time in five instead of one in two, about 1.6 points about three times in four) |
| Risk | sizing the paper book by an artefact; the first regime change undoes it | a real but small effect is withheld at 300 and has to wait for more data | a small real effect is withheld at 300; in exchange the share of readings that put forward at least one challenger without selection value falls from about three in eight to about 7% in the same simulation (corrected 2026-12-17; this cell first read "nothing passes, whatever is true", which was neither shown nor a criterion) |
| Work | none | about two hours: the per-dollar column and the gate in `learning_report.py`, tests, one deploy outside market hours | the same |

**Recommended: B.** It asks of a selection rule exactly what the brief asks: economic value of its own, shown
independently of exposure and of the data question. It is conservative in the only direction available (it can only
withhold), and it leaves every registered number readable beside it, so the owner can still see what A would have
said.

## 6. What this is not, and the evidence against it

- **Not a new strategy rule and not a result.** No forward outcome was read. The nightly digest prints the
  scoreboard's "best so far" line and the owner sees it every night; this document did not open the scoreboard's
  results and is not written towards or against any challenger's current standing. Because the shadows have been
  running for six weeks, an added condition is open to the objection that it was chosen knowing the standings. The
  answer available is structural, not a promise: the condition can only remove a recommendation, and it is fixed
  here before the count reaches 300.
- **The table in section 3 is a simulation.** Its population is invented (the stop share, the dispersion and the
  session shock are round numbers near published figures). The direction of the effect is arithmetic; the
  percentages are illustrations and would move with the inputs.
- **P3 can withhold a real improvement of a losing rule.** That is intended. Losing less is a reason to hold less,
  which the owner can decide directly; it is not evidence that the challenger selects.
- **It does not address the registered short review** (first 25 at -3.5%, decided at 50) or amendment F1. Those
  decide whether the fade stands at all, on their own criteria. This proposal only governs what may be recommended
  on top of a rule that stands.
- **It does not make the four data-dependent challengers usable.** If one of them is the only one to pass, the
  book's size does not change until the data question is settled.

## Appendix: the simulation (synthetic; run 2026-12-17 10:01 ET, seed 20261217)

```python
import numpy as np

REPS, BOOT, N, PER, ALPHA = 2000, 2000, 300, 7, 0.05
rng = np.random.default_rng(20261217)


def draw(mu):
    stop = rng.random(N) < 0.30
    m = (mu + 0.30 * 22.0) / 0.70                       # mean of the not-stopped trades so the overall mean is mu
    net = np.where(stop, -22.0, rng.normal(m, 13.0, N))
    sess = np.arange(N) // PER
    return net + rng.normal(0, 3.0, sess.max() + 1)[sess], sess


def passes(net, w, sess):
    k = sess.max() + 1
    sx, sc = np.bincount(sess, net * w, k), np.bincount(sess, net, k)
    sw, sn = np.bincount(sess, w, k), np.bincount(sess, minlength=k).astype(float)
    pick = rng.integers(0, k, size=(BOOT, k))
    a = (sx - sc)[pick].mean(1)                                             # the scoreboard's statistic
    b = sx[pick].sum(1) / sw[pick].sum(1) - sc[pick].sum(1) / sn[pick].sum(1)   # per dollar minus per trade
    return np.quantile(a, ALPHA) > 0, np.quantile(b, ALPHA) > 0


schemes = {"random skip of 20% (mean size 0.8)": lambda: (rng.random(N) >= 0.20).astype(float),
           "random sizes 0.5x to 2.0x (mean size 1.25)": lambda: rng.uniform(0.5, 2.0, N)}
for name, mk in schemes.items():
    for mu in (-3.0, -2.0, -1.0, 0.0, 1.0, 2.0):
        r = np.array([passes(*(lambda d: (d[0], mk(), d[1]))(draw(mu))) for _ in range(REPS)])
        print(name, mu, r[:, 0].mean(), r[:, 1].mean())
```
