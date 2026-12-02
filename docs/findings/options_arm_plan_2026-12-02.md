# Options arm: feasibility in our environment and one staged plan

Written 2026-12-02, after the review of the owner's guide (`options_source_review_2026-12-02.md`). Nothing in this
document is built. No options trading logic, order code or purchase exists or is authorized by it.

**Names, kept apart.** "megacap long calls" in this repository means the LONG CALLS OF THE DAILY MODEL: stock
positions (a +1 decision held close to close) in the paper book `megacap_long` and its registered ledger. It has
nothing to do with call options. In this document an exchange-traded contract is always written "call option" or
"option contract".

## Summary

1. **No options strategy deserves trading code today.** The guide supplies no rule; an option adds spread, time decay
   and volatility exposure on top of a signal, and none of our signals has yet shown a positive result after costs on
   a record that could have been traded (`docs/READINESS.md` blocker 1).
2. **One candidate is worth specifying and measuring at no cost**: a call option in place of the stock for the
   registered megacap long-call signal ("call substitute"). It is the only place where we have a registered signal on
   liquid, optionable names, a registered stock ledger to compare against, and one-leg execution with a capped loss.
   The honest prior is that the stock version is the better expression for a one-day signal; the plan is built so the
   first two stages cost nothing and can end it.
3. **The fade cannot be moved into options**: 30 of the 38 stocks shorted since 2026-11-01 have no listed options.
4. The same vendor subscription the owner is already weighing for the real-time stock tape is what the options quote
   feed needs. One decision covers both.

## 1. What we have and what is missing

Read from the runner with the existing paper keys on 2026-12-02 (GET requests only), and from the repository.

| Capability | Have | Missing / unknown |
|---|---|---|
| Options approval | Alpaca **paper** account: approved level 3, trading level 3 (single and multi-leg), paper options buying power about $50,000 | a live account's approval is a separate application and agreement at any broker (owner only). Schwab: no developer app registered yet |
| Contract discovery and symbols | `GET /v2/options/contracts` answers: over 1,000 contracts per megacap through January; fields include root, underlying, type, style (american), strike, expiration, size (100), tradable, open interest. MSFT lists expirations three times a week | no parser, no adjusted-contract guard, no code at all: `grep` finds no options support in `src/` or `scripts/`; `docs/IMPLEMENTATION_PLAN.md` lists options as a non-goal |
| Real-time underlying quotes | one exchange in real time (free plan); full tape only when 15 minutes old | full real-time tape (the open decision of READINESS blocker 2) |
| Real-time option quotes | **indicative feed only**: answers, but its quotes are derived, not exchange quotes, and its trades are 15 minutes late | the exchange feed (OPRA): refused with "OPRA agreement is not signed". It needs the vendor's paid plan and a signed agreement. An equity-tape subscription alone would not establish it; it has to be probed after any purchase |
| Historical chains, expired contracts | daily option BARS answer for a live contract (tested back to 2026-11-02); vendor history starts February 2024 | bars are trades, not quotes: not an executable record. Whether expired contracts stay queryable is not documented. No historical quote data; vendors that sell it were not priced |
| Point-in-time Greeks and implied volatility | none stored | would be our own model output, labelled as such; the plan below avoids depending on it |
| Corporate-action adjustments | the contract's `size` and root are returned | a rule to refuse any contract that is not a standard 100-share one |
| Broker-paper options orders | supported by the paper venue (single-leg; multi-leg cancelled or replaced only as a whole) | no adapter: `sgt.brokers.alpaca` and `sgt.core.types.OrderIntent` carry stock orders only. Submitting paper orders needs the owner's word |
| Partial fills, cancel/replace, reconnects, reconciliation | the stock adapter's patterns (deterministic order ids, activity cursor) | options equivalents; paper assignment and exercise events appear only by polling, a day late |
| Exercise and assignment | none | a long-only arm never has assignment; it must still never hold a contract into its expiration day (the broker closes at-risk positions from about 15:30 ET, best efforts) |
| Portfolio exposure and buying power | per-book paper values | a premium-at-risk limit per name, per day and for the arm; a switch to stop it |

## 2. Why the call substitute, and why not the others

| Candidate | Data we can get | Execution | Risk | Research cost | Testable | Verdict |
|---|---|---|---|---|---|---|
| **Call option instead of stock on megacap long calls** | 21 of 21 names optionable and liquid; prospective quotes at no cost (indicative), exchange quotes with the paid plan | one leg, buy to open, sell to close | premium only | low: reuses the registered signal and ledger | yes, prospectively, paired with the stock ledger | **specify and measure** |
| Put option instead of short stock on the fade | 8 of 38 names have any contracts | one leg, thin markets | premium only | low to count, high to trade | only a coverage count | count only |
| Debit spreads | as above | two legs | debit | medium | later | not now |
| Hedge overlay | index products liquid | one leg | steady cost | medium | no need shown | no |
| Credit spreads, condors, straddles | needs volatility history | two to four legs, assignment | short-option tails | high | no signal of ours | no |

What the option adds to the stock version, per call, and why the prior is unfavourable: the signal is a one-day
close-to-close call. Its ledger so far reads +1.37% over 10 sessions (75 calls, 38 winners; holding the 21 names made
-0.62% over the same sessions): **10 sessions decide nothing**, and the registered decision point is 2027-04-30. A
call option keeps only its delta's share of the move, pays the option's spread twice and one night of time decay,
and carries implied-volatility risk over earnings nights. Its advantages are a capped loss and less capital. Whether
those outweigh the costs is an empirical question that can be answered without placing an order.

## 3. Staged plan

Effort is working days of engineering. Each stage ends in a stop-or-continue decision.

### Stage 1: specification (0.5 day; nothing runs)

The guide gives no selection rule (page 10: "a 150 call with a given expiration date"; page 33, for hedges only:
near the money, 5 to 30 trading days). **Every number below is ours**, fixed before any outcome exists, and not
attributed to the guide.

| Item | Rule |
|---|---|
| Universe | the 21 registered megacap names |
| Event | a name called +1 by a valid live 15:50 decision on a day when both sets decided live: the events the paper book `megacap_long` trades. The registered ledger also counts batch-decided days; those have no live moment at which a quote could be taken and are excluded here, and said so in every table. No live decision, no event |
| Contract | a standard call: style american, size 100, root equal to the underlying; anything else is refused and counted. A contract whose symbol, strike or size is not the same at the exit as at the entry was adjusted during the hold (a special dividend usually moves the strike and leaves the size at 100): the event is recorded as "adjusted during hold" and left out of the result, counted |
| Expiration | the nearest listed expiration at least 7 calendar days after the decision day (never the expiration week) |
| Strike | the highest listed strike at or below 97% of the underlying's quote mid at the measurement time (about 3% in the money). A moneyness rule, so no pricing model is needed to choose it. The underlying quote must be two-sided and at most 5 s old, else the event is "not opened: underlying quote" (counted). No listed strike at or below 97%: "not opened: no strike" (counted); no fallback strike |
| Measurement time | 15:55:00 ET on the decision day (entry side) and 15:55:00 ET on the next session (exit side) |
| Entry price | the ask; "not opened" (counted) when: quote older than 5 s, no bid, displayed ask size below the contracts, or spread above 5% of the mid |
| Exit price | the bid at the next session's measurement time. A name called +1 again is still measured day by day (closed and reopened on paper), so each event stands alone and matches a ledger row; the saving from holding through is reported separately as a secondary figure |
| Stops | none. Stop orders on options are simulated by brokers and can fill far from the stop on a wide quote |
| Size | one contract per event for measurement. Results are stated in dollars per contract, per dollar of premium paid, and per dollar of underlying notional (100 shares at the underlying mid). No delta or other model value enters a result or a criterion; a delta may be shown beside a row as a labelled model figure only. A real size is a decision for Stage 5 |
| Fees | per contract, as the broker lists them on the day (regulatory, clearing, activity fee on sells); no commission assumed only while the broker's schedule says so |
| Earnings | no exclusion (the stock ledger has none); events whose holding night contains the company's earnings are flagged and reported with and without |
| Expiration, exercise | never held within 2 sessions of expiration; long only, so no assignment |
| Missing data | a missing or refused quote is a recorded status, never an inferred price |

Comparison, per event, three rows, and which one decides:

| Row | Prices | Role |
|---|---|---|
| **Stock at the same moments** | 100 shares bought at the 15:55:00 ask and sold at the next session's 15:55:00 bid, from the same quote snapshots | **the deciding baseline** for every criterion below: same window, same clock, same feed as the option |
| Option | the Stage 1 contract, ask in, bid out, fees | the candidate |
| No trade | zero | reference |
| Registered ledger row (close to close) | as the ledger marks it | context only: it differs from the first row by the last five minutes of two sessions and by its cost model, so nothing is decided against it |

Reported: net dollars per event, dollars at risk, worst day and drawdown, capital used, share of events that could be
opened, and the uncertainty. The unit of uncertainty is the SESSION (about seven megacap calls a day move together):
whole sessions are resampled; "150 events" is about 20 sessions of information, not 150.

### Stage 2: data and feasibility (1.5 days; no orders; no spending for step A)

| Step | What | Cost | Acceptance |
|---|---|---|---|
| A. Recorder on the indicative feed | after the 15:50 job, for each +1 name: the chosen contract's quote and the underlying's quote at 15:55, and the same contract again at 15:55 next session. About 42 requests a day (one snapshot request per name, spaced; the alert loop's request budget has priority and a refused request is a recorded status). Append-only file with receipt times, each line labelled "indicative, not an exchange quote" | none | 20 sessions with at least 95% of events recorded on both sides; request budget shared with the alert loop never exceeded. **This step measures the size of the cost only.** The quote-size and spread rules of Stage 1 and the "could be opened" share are not judged on this feed: whether its sizes and spreads are those of the exchanges is not established |
| B. Coverage count for the fade | once: of the alerts that qualified for a short, how many had a listed put with a bid at the alert | none | a number; no further step is planned on it |
| C. Exchange quotes | only if A does not already end the question: the vendor's paid plan with the options agreement, then the same recorder on the exchange feed | **owner decision: a subscription and an agreement.** Our READINESS file records $99 a month for the plan from earlier vendor reading; to be confirmed with the vendor before any purchase, together with the pending support questions | a probe from the runner returns exchange quotes for 21 of 21 names on 5 consecutive sessions |

Decision value of step A before any purchase: the indicative record shows the size of the spread and of one night of
decay against what the stock row earns. **Early stop, after 5 full sessions and again at 10 and 20:** if the option's
median round-trip quoted cost in dollars per contract (ask less bid at entry, plus fees) is more than TWICE the stock
row's mean gross dollars per 100 shares over the same events, the candidate ends there and nothing is bought. The
factor of two is the margin for a bias we cannot measure without exchange quotes: an indicative spread may be
narrower or wider than the real one, and the direction is not established. Anything short of that margin is
"inconclusive on this feed", which sends the question to decision 2, not to a go. Indicative quotes can support this
one stop; they can never support a go.

### Stage 3: research and replay (2 days of work; elapsed time set by the sample)

- **Dataset:** prospective only, from the recorder. No historical backtest: we have no historical option quotes, and
  option prices will not be inferred from stock returns. Theoretical values may be shown as scenarios, labelled as a
  model.
- **Fill model:** buy at the ask, sell at the bid, at the recorded size; fees per contract; an event that fails a
  quote rule is "not opened" and stays in the denominator.
- **Registration before the first outcome is read:** the Stage 1 table, the sample (events from the recorder's first
  full session), the read date, and the criteria below, in a dated pre-registration like the others.
- **Read once, at the earlier of 150 recorded events or the ledger's own decision point (2027-04-30).** At the
  ledger's rate of about 7 calls a session, 150 events is roughly 20 to 25 sessions.
- **End the candidate when any of** (exchange quotes; the deciding baseline is the stock row at the same moments):
  (a) the option's median round-trip quoted cost in dollars per contract exceeds half of the stock row's mean gross
  dollars per 100 shares over the same events (when that mean is zero or negative the signal earned nothing in the
  window and the candidate ends under (d)-like reasoning: nothing to wrap); (b) the option's mean net dollars per
  contract is not above zero, or is under half of the stock row's mean net dollars per 100 shares (a call 3% in the
  money that keeps less than half of the stock's dollar result is paying more for its cap than it returns);
  (c) fewer than 80% of events could be opened under the quote rules; (d) the stock ledger reaches its own stop or a
  RETIRE. Intervals, where shown, resample sessions; no criterion depends on an interval.
- **Continue to Stage 4 only when** none of those holds on exchange quotes AND the stock ledger's registered read
  says keep. A favourable option record on an unproven signal is not a reason to trade.

Failure cases the replay must show rather than hide: quotes older than the limit, crossed or one-sided quotes, the
underlying and the option quoted at different moments (both receipt times stored; events with more than 2 s between
them flagged), contracts adjusted between entry and exit, earnings nights, half days.

### Stage 4: isolated integration (4 days, then 10 sessions of paper; needs the owner's word for paper orders)

Architecture, separate from every existing book:

| Piece | Content |
|---|---|
| `src/sgt/options/contracts.py` | discovery, the 21-character symbol, the standard-contract guard, the selection rule as a pure function |
| `src/sgt/options/quotes.py` | quote snapshots with feed label and receipt time; freshness rules |
| `src/sgt/options/shadow.py`, `scripts/options_shadow.py` | the Stage 2 recorder and the Stage 3 ledger (own file, own identifier; never an input to `megacap_long` or any registered ledger) |
| `src/sgt/brokers/alpaca_options.py` | single-leg limit orders only; deterministic order ids; no market orders; no multi-leg |
| Controls | a flag that stops the arm; premium-at-risk limits per name, per day, total; refusal inside 2 sessions of expiration; nightly reconciliation of broker-paper positions and activities against the arm's own ledger; any stock position appearing in the arm's account is an alert |

Broker-paper test cases: accepted and rejected orders (insufficient buying power, untradable contract), cancel,
replace, a restart between order and fill (no duplicate), a contract that expires worthless on paper,
reconciliation after a missed day. **What the paper venue cannot establish:** fill size and partial fills (a paper
venue fills against simulated liquidity). Those are answered by the exchange-quote replay of Stage 3 and, later, by
a separately authorized real order; a clean paper test is evidence about our order handling, not about fills.

### Stage 5: live readiness (not scheduled; a separate authorization)

Evidence required: the stock signal's registered keep; Stage 3 passed on exchange quotes; at least 30 sessions of
broker-paper operation with zero unexplained reconciliation breaks; a live account approved for options by the
owner at the chosen broker, with the disclosure document delivered; exchange-quote data in production. Decisions to
approve, not assumed here: the capital for the arm, the premium at risk per event and per day, the loss at which the
pilot stops, and who can switch it on.

### Order of work

| Priority | Task | Depends on | Effort |
|---|---|---|---|
| 1 | owner: yes or no to Stage 1 as written and to the Stage 2 recorder (A) and count (B) | nothing | a reply |
| 2 | recorder, count, pre-registration | 1 | 2 days |
| 3 | 20 to 25 sessions of recording; one read | 2 | elapsed |
| 4 | owner: subscription and options agreement (C) | support answers; 3 not ended | a decision |
| 5 | Stage 4 | 3 passed on exchange quotes; stock ledger keep; owner's word for paper orders | 4 days + 10 sessions |

## 4. Decisions that are the owner's

Decisions 1 to 3 are about the options arm. Decisions 4 to 8 are about the current books; they come from the same
day's audit (`day_audit_2026-12-01.md`) and are listed here so there is one list. None of 4 to 8 is implemented:
#245 reports those cases and leaves the choice open.

| # | Decision | Options | Recommendation |
|---|---|---|---|
| 1 | Options arm: approve the Stage 1 specification and the no-cost Stage 2 recorder | yes / no / change a rule before it is frozen | yes: two days of work, no orders, no spending, and it can end the question |
| 2 | Vendor plan and options data agreement (also the real-time stock tape of READINESS blocker 2) | buy one month / wait / use Schwab's data instead | wait for the support answers already drafted; decide once for both uses |
| 3 | Paper option orders at the paper venue (Stage 4) | yes / no, later | not needed before Stage 3 is read |
| 4 | A live decision exists but the book step fails after it (model books) | keep yesterday's calls and text the failure (today) / close the book | close: it is the same principle as the 2026-11-16 rule; needs the owner's word because it writes orders the rule does not name |
| 5 | A stale model book found after the close | report and let the next 15:50 run resolve it (today) / close at the next open | keep today's behaviour |
| 6 | Borrow: none of the 15 cohort shorts was shortable at the paper broker | open a locate-capable account sooner / keep the order | move it ahead of the paper order-lifecycle test, which would only exercise rejects |
| 7 | ETF forward job: skip the evaluation after a data-check halt | yes / no | yes |
| 8 | The support message to the data vendor | send | send |
