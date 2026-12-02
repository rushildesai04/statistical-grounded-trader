# Options arm: feasibility in our environment and one staged plan

Written 2026-12-02, after the review of the owner's guide (`options_source_review_2026-12-02.md`); revised the
same day after the owner approved the specification and an isolated no-cost recorder ("No options orders are
authorized"). No options trading logic or order code exists or is authorized by this document. The recorder of
section 3 (Stage 2) is the only thing to be built, after an independent review of this specification.

**Names, kept apart.** "megacap long calls" in this repository means the LONG CALLS OF THE DAILY MODEL: stock
positions (a +1 decision held close to close) in the paper book `megacap_long` and its registered ledger. It has
nothing to do with call options. In this document an exchange-traded contract is always written "call option" or
"option contract".

## Summary

1. **No options strategy deserves trading code today.** The guide supplies no rule; an option adds spread, time decay
   and volatility exposure on top of a signal, and none of our signals has yet shown a positive result after costs on
   a record that could have been traded (`docs/READINESS.md` blocker 1).
2. **One candidate is specified**: a call option in place of the stock for the registered megacap long-call signal
   ("call substitute"). It is the only place where we have a registered signal on liquid, optionable names, a
   registered stock ledger to compare against, and one-leg execution with a capped loss. Whether the option or the
   stock is the better expression of a one-day signal is **not known**: "the stock version wins" is our prior
   hypothesis (section 2 gives the reasons), no comparable options study of ours or of a cited source supports or
   refutes it, and nothing here treats it as a result.
3. **The fade cannot be moved into options**: 30 of the 38 stocks shorted since 2026-11-01 have no listed options.
4. **Stock tape and option quotes are two entitlements, checked separately** (section 1a). Each is refused to our
   keys today, for its own stated reason. The vendor's plans page shows both feeds under one paid plan, and its
   reference says the option exchange feed additionally needs a signed agreement; whether one purchase covers both
   for this account, and with which agreements and fees, is not confirmed and is asked in the support message.
   Neither is bought or signed by this plan.
5. **What the free feed can and cannot do** (measured today, section 1a): its option quotes are "modified" by the
   vendor's own description, and in our probe one contract's quoted width went from 7% to 12% of its mid in twelve
   seconds. They cannot support an executable comparison. The recorder is therefore restricted to feasibility and data quality, and
   computes no option profit, cost or "edge".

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

## 1a. What the existing keys can actually read (probe of 2026-12-02, 14:26 to 14:28 ET, market open)

GET requests only, from the runner, with the existing paper keys; three names (MSFT, NVDA, WMT), two strikes each,
two reads 12 seconds apart. Vendor statements are from its documentation (sources at the end).

| Field the specification needs | Readable today | What was observed |
|---|---|---|
| Contract identity | yes | 21-character symbol, name, id; root and underlying symbol; type; style `american`; `size` and `multiplier` 100; status; tradable. 0 non-standard among the 1,047 call contracts listed for the three names at 7 to 21 days |
| Expiration, strike | yes | MSFT and NVDA list Mon/Wed/Fri expirations; WMT weekly Fridays. 61 to 101 strikes per expiration |
| Open interest | partly | present with its date on some contracts (the one printed was dated 2026-11-30, two days before the probe), `null` on others |
| Option bid, ask, sizes, exchange codes, quote time | yes, **indicative feed only** | fields `bp ap bs as bx ax c t`. Quote times were 0.1 to 4.5 s before the request on five of six contracts; the sixth (WMT 123 call) was 59 s old and unchanged 12 s later |
| Is the option quote an exchange quote | **no** | vendor: the free feed's "quotes are modified" and "not actual OPRA quotes". Observed: MSFT 9-Dec 460 call 18.05 / 19.31, twelve seconds later 17.41 / 19.58, about a second after that 17.73 / 19.25: a quoted width of 7% to 12% of the mid on three consecutive reads (the stock was not read over the same seconds, so this is an observation about the feed, not a measured error) |
| Option exchange feed | **refused** | HTTP 403 "OPRA agreement is not signed" |
| Option trades | yes, about 15 minutes late | prints with price, size, exchange, condition; the newest print served on any of the six contracts was 15.4 minutes before the request |
| Historical option quotes | **no endpoint** | `GET /v1beta1/options/quotes` answers 404; the vendor's overview lists historical trades and bars, and latest quotes only. Whether the paid plan adds quote history is not established |
| Greeks, implied volatility | yes (vendor's model on the modified quotes) | shown, never used in a rule |
| Underlying quote | one exchange, real time | IEX only: `bp ap bs as t`, 0.1 to 0.9 s old; widths seen 5 cents (MSFT), 7 cents (WMT), 74 cents (NVDA, 0.5%). The full-tape quote is refused for recent data ("subscription does not permit querying recent SIP data") |

A second read at 15:05:38 ET, one batched request for all 21 names (the request the recorder makes): 14 of the 21
one-exchange stock quotes met the usable-quote rule of Stage 1 and 7 did not (three were 6 to 10 s old: AAOI, AMD,
LLY; three were 1.8% to 5.8% wide: MA, META, RDDT; COST was both). One moment, mid-afternoon; the recorder counts
this every session at the capture second. It is the measured form of "the stock side is the weak side on one
exchange". The same probe confirmed the other request shapes the recorder uses: a contract record by symbol (200,
and 404 for a symbol that does not exist), and a batched trades request.

Products, entitlements and fees, each on its own line because they are separate things:

| Item | Status | Source |
|---|---|---|
| Stock full tape, real time | not entitled (refused: "subscription does not permit querying recent SIP data"). The vendor's plans page shows it under its paid plan at $99 a month; not confirmed for this account | vendor market-data page; our 403 |
| Option exchange feed (OPRA) | not entitled (refused: "OPRA agreement is not signed"). The plans page shows it under the paid plan too; whether that is one purchase with the stock tape is not confirmed. Served only when the account "has a real-time subscription and has signed the OPRA agreement": a second, separate step | vendor option-chain reference; our 403 names the agreement |
| Exchange or professional-status fees on top of the plan | not established from the documentation we could open | to ask (section 5 message) |
| History | option trades and bars since February 2024; quote history not offered on any page we could open | vendor historical-option-data page |
| Option trading fees at the paper broker | no commission on the trading API; regulatory and clearing fees passed through, amounts not readable from the page (the schedule is a PDF we could not open); index options $0.50 a contract | vendor support and blog pages |
| A second vendor for option quote history | not examined; no account, no terms accepted | - |

## 2. Why the call substitute, and why not the others

| Candidate | Data we can get | Execution | Risk | Research cost | Testable | Verdict |
|---|---|---|---|---|---|---|
| **Call option instead of stock on megacap long calls** | 21 of 21 names optionable and liquid; prospective quotes at no cost (indicative), exchange quotes with the paid plan | one leg, buy to open, sell to close | premium only | low: reuses the registered signal and ledger | yes, prospectively, paired with the stock ledger | **specify and measure** |
| Put option instead of short stock on the fade | 8 of 38 names have any contracts | one leg, thin markets | premium only | low to count, high to trade | only a coverage count | count only |
| Debit spreads | as above | two legs | debit | medium | later | not now |
| Hedge overlay | index products liquid | one leg | steady cost | medium | no need shown | no |
| Credit spreads, condors, straddles | needs volatility history | two to four legs, assignment | short-option tails | high | no signal of ours | no |

What the option adds to the stock version, per call: the signal is a one-day close-to-close call. Its ledger so far
reads +1.37% over 10 sessions (75 calls, 38 winners; holding the 21 names made -0.62% over the same sessions): **10
sessions decide nothing**, and the registered decision point is 2027-04-30. A call option keeps only its delta's
share of the move, pays the option's spread twice and one night of time decay, and carries implied-volatility risk
over earnings nights; it caps the loss at the premium and uses less capital. **Prior hypothesis, not a finding:** for
a one-day hold the costs outweigh the cap. We hold no option quotes from which to test it, and the guide offers no
measured result. It can be answered only on executable quotes, without placing an order.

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
| Expiration | the nearest listed expiration date E with 7 <= E - D <= 21 calendar days, D being the capture day. Only listed dates can be chosen (a holiday is never listed). None in that window: not selected, reason "no expiration" (counted). At the exit, one session later, at least 2 calendar days remain |
| Strike | the highest listed strike at or below 97% of the underlying's quote mid at the measurement time (about 3% in the money), whatever strike spacing the exchange lists. The rule runs on the WHOLE contract list for that expiration (every page read; a list that could not be read whole is "not selected: contract list incomplete"). A moneyness rule, so no pricing model is needed to choose it. The underlying quote must be usable: bid above zero, ask at or above the bid, width at most 1% of the mid, and at most 5 s old (the 1% is ours, fixed now, so a one-sided or very wide single-exchange quote cannot move the 97% line). On the free plan the mid is one exchange's; on the full tape it would be the national best bid and offer: the feed is stored with every row, and selections made on the two are not assumed equal, else the event is "not opened: underlying quote" (counted). No listed strike at or below 97%: "not opened: no strike" (counted); no fallback strike |
| Measurement time | five minutes before the session's regular close: 15:55:00 ET, or 12:55:00 ET on an exchange early-close session (entry side); the same moment of the next session (exit side) |
| Entry price (executable test only, exchange feed) | the ask; "not opened" (counted) when: quote older than 5 s, no bid, displayed ask size below the contracts, or spread above 5% of the mid. On the free feed no entry price exists: its quotes are stored as data-quality observations |
| Exit price (executable test only, exchange feed) | the bid at the next session's measurement time. A name called +1 again is still measured day by day (closed and reopened on paper), so each event stands alone and matches a ledger row; the saving from holding through is reported separately as a secondary figure |
| Stops | none. Stop orders on options are simulated by brokers and can fill far from the stop on a wide quote |
| Size | one contract per event for measurement. Results are stated in dollars per contract, per dollar of premium paid, and per dollar of underlying notional (100 shares at the underlying mid). No delta or other model value enters a result or a criterion; a delta may be shown beside a row as a labelled model figure only. A real size is a decision for Stage 5 |
| Fees | per contract, as the broker lists them on the day (regulatory, clearing, activity fee on sells); no commission assumed only while the broker's schedule says so |
| Earnings | no exclusion (the stock ledger has none); events whose holding night contains the company's earnings are flagged and reported with and without |
| Expiration, exercise | by construction never held to expiration (rule above); long only, so no assignment; never exercised: the position is sold at the exit moment |
| Missing data | a missing or refused quote is a recorded status, never an inferred price |

Comparison, per event, three rows, and which one decides:

| Row | Prices | Role |
|---|---|---|
| **Stock at the same moments** | 100 shares bought at the measurement-time ask and sold at the next session's measurement-time bid, from the same quote snapshots | **the deciding baseline** for every criterion below: same window, same clock, same feed as the option |
| Option | the Stage 1 contract, ask in, bid out, fees | the candidate |
| No trade | zero | reference |
| Registered ledger row (close to close) | as the ledger marks it | context only: it differs from the first row by the last five minutes of two sessions and by its cost model, so nothing is decided against it |

Reported: net dollars per event, dollars at risk, worst day and drawdown, capital used, share of events that could be
opened, and the uncertainty. The unit of uncertainty is the SESSION (about seven megacap calls a day move together):
whole sessions are resampled; "150 events" is about 20 sessions of information, not 150.

### Stage 2: the recorder (approved 2026-12-02; no orders; no spending)

**The decision it answers.** One question, for the owner's later choice about paying for and signing the option
exchange feed: *is the Stage 1 selection rule operable on every name every session, and is our capture reliable
enough that the first paid month would produce a valid executable comparison from its first day?* It answers with
counts. It does **not** answer whether the option beats the stock, what an option round trip costs, or anything
about profit: the free feed's quotes are modified and the stock quote is one exchange, so neither side of the
comparison is executable on this data. No option price is turned into a return, a cost in dollars against the
stock, or an "edge", in the recorder, in any report line, or in any later reading of its files.

| Item | Rule |
|---|---|
| When | three short runs a session, each checking the exchange calendar and doing nothing outside its minute: **prepare** 20 minutes before the close (15:40 ET; reads the contract lists, which do not change during the day), **capture** five minutes before the close (15:55:00 ET; 12:55:00 on an early close), **after** 20 minutes after the close |
| Names | all 21, every session, whatever the model called (the +1 calls are joined afterwards from the decision files, read-only). This doubles as the "no trade" rows and removes any dependence on the live job's timing |
| Per name, entry leg | underlying quote: bid, ask, sizes, feed, source time, our receipt time (the stock mid is what the selection rule consumed, so it is kept to make every selection checkable). The selected contract (symbol, expiration, strike, open interest and its date) or the reason none was selected. For the selected contract's option quote, **data-quality measures only**: present or not, two-sided, bid above zero, width as a share of its own mid, bid and ask sizes, exchange codes, age (our receipt time less the source time) |
| Per name, exit leg | the contract selected at the previous session's capture, read again at this capture: still listed, same size, root, strike and symbol (else flagged adjusted), and the same data-quality measures of its quote |
| After the close | for each selected contract: the number of trade prints the vendor serves for the last ten minutes of the session and the age of the newest one. Counts and ages, no print prices |
| **Never stored** | an option's bid, ask, mid, last, close or print PRICE, on either leg or in the cached contract records. The decision needs none of them, and two stored prices of one contract a session apart are one subtraction away from a figure that would read as an option return. The restriction is in the file format, not only in this sentence: the writer takes a fixed list of fields and a test fails if a price field is added |
| Storage | one file per run and session under `reports/options_recorder/`, written whole or not at all and never rewritten (a second run of the same step finds the file and stops); receipt time is ours, the source time is the vendor's, both kept |
| Requests | GET only, existing keys, which share one rate limit with the trading loop. So: **2 requests inside the last ten minutes of the session** (one batched stock-quote request for the 21 names, then one batched option-quote request covering the day's selections and the previous session's), both at the capture second; the 21 contract-list requests go out at 15:40, before the 15:50 job, 0.5 s apart; the 21 exit-leg contract records and the print counts after the close. At most 60 requests a run. A refusal for rate (HTTP 429) ends that run at once and is recorded; nothing is retried |
| Switch | a file `reports/options_recorder/OFF` stops it at the next run with no restart |
| Isolation | own package (`src/sgt/options/`), own script, own folder; reads decision files only to label rows; imports no book, ledger or order module; the client it uses has no method that sends an order |
| Reporting | one line in the nightly report: names captured of 21, contracts selected, exit legs found, failures by reason. No dollars |

What is counted, and the acceptance fixed now (20 sessions, about 420 name-sessions):

| Count | Acceptance for "ready for an executable test" |
|---|---|
| Sessions captured within 10 s of the scheduled second | at least 19 of 20 |
| Of the name-sessions whose underlying quote was usable: exactly one contract selected | at least 95%. "Not selected" for no expiration, no strike or an incomplete list counts against it; an unusable underlying quote is outside this row (next row), because it is the stock side's weakness on one exchange and not a fault of the rule |
| Selected contracts found unchanged at the exit leg | at least 98% of those not flagged as adjusted |
| Name-sessions with a usable underlying quote at capture | reported, no threshold: expected to be the binding weakness on one exchange, and the number that says what the full tape would change |
| Option quote source time within 5 s of capture | reported per name: tells which names would need a wider freshness rule on any feed |
| Liquidity flags (two-sided, bid above zero, open interest at least 100) | reported as shares of name-sessions. The quote's relative width is stored as a data-quality measure of this feed and is never thresholded or converted to dollars: it is not an exchange width |

Read once, after the 20th captured session. Outcome A (acceptances met): the rule and the capture are ready; the
owner's decision 2 is then about money and an agreement only. Outcome B (not met): the failing rule is named and
fixed in a dated revision before any purchase. Either way no claim about option returns is made.

Also in Stage 2, once: the coverage count for the fade (of the alerts that qualified for a short, how many had a
listed put with a bid at the alert). A number; no further step is planned on it.

Stage 2 on exchange quotes (the executable comparison of Stage 3) starts only after the owner's decision 2.

### Stage 3: research and replay (2 days of work; elapsed time set by the sample)

- **Dataset:** prospective only, from the recorder running on the exchange feed and the full stock tape (both
  entitlements of decision 2). Rows recorded on the free feed are never part of it. No historical backtest: we have no historical option quotes, and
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

| Priority | Task | Depends on | Effort | Status |
|---|---|---|---|---|
| 1 | Stage 1 specification and the recorder | owner's approval | 1 day (the scope shrank: no cost arithmetic) | approved 2026-12-02; this text independently reviewed (two must-fix items applied: no option price stored; three requests inside the last ten minutes); recorder built in #249 and code-reviewed before merge |
| 2 | 20 captured sessions; one read of the counts | 1 | elapsed (about four weeks) | - |
| 3 | owner: the paid plan, the option-feed agreement, any exchange fees (decision 2) | the vendor's answers; 2 | a decision | open |
| 4 | Stage 3 on exchange quotes; pre-registration before the first outcome | 3 | 2 days + 20 to 25 sessions | - |
| 5 | Stage 4 | 4 passed; the stock ledger's keep; the owner's word for paper orders | 4 days + 10 sessions | - |

## 4. Decisions that are the owner's

Decisions 1 to 3 are about the options arm. Decisions 4 to 8 came from the same day's audit
(`day_audit_2026-12-01.md`); the owner answered them on 2026-12-02 and the last column says what was done.

| # | Decision | Owner's answer (2026-12-02) | State |
|---|---|---|---|
| 1 | Options arm: Stage 1 specification and the no-cost recorder | approved; no options orders; recorder only after independent review; no "edge" from non-executable quotes | specification above; recorder built after review |
| 2 | Paid data plan, the option-feed agreement, exchange fees | open; stock tape and option feed to be verified as separate entitlements | not bought, not signed; questions in the support message (decision 8) |
| 3 | Paper option orders at the paper venue (Stage 4) | not authorized | nothing built |
| 4 | A valid decision exists but the book step fails after it | not "close everything": retry idempotently, escalate, never mark the day complete; close what the rule requires (the calls the decision does not renew); do not erase the valid signal | implemented (`sms_control.cmd_model_books`) |
| 5 | A stale model book found after the close | report only until a recovery policy is approved; name the exposure at once; prepare a next-open proposal | 16:05 ET text and nightly line implemented; proposal in `model_book_recovery_proposal_2026-12-02.md`, awaiting the owner |
| 6 | Borrow: none of the 16 cohort shorts through 12-02 (13 through 12-01) was shortable at the paper broker | prepare the locate-capable broker path now; open nothing | path in `day_audit_2026-12-01.md` section "Locate-capable broker path" |
| 7 | ETF forward job after a data-check halt | skip the signal evaluation; never skip position management | implemented (`scripts/forward_paper.py` data gate; pending rebalance reported nightly) |
| 8 | The support message to the data vendor | prepare recipient and final text for approval; no assumptions about account status | draft in `day_audit_2026-12-01.md` section "Vendor message"; not sent |

## Sources (vendor documentation, opened 2026-12-02)

- Market data plans and feeds: https://docs.alpaca.markets/docs/about-market-data-api
- Option chain reference (indicative feed definition; exchange feed needs the signed agreement): https://docs.alpaca.markets/us/reference/optionchain
- Historical option data: https://docs.alpaca.markets/us/docs/historical-option-data
- Options trading overview (endpoints): https://docs.alpaca.markets/us/docs/options-trading-overview
- Market data questions (15-minute rule for the full tape without a subscription): https://docs.alpaca.markets/us/docs/market-data-faq
- Paper trading (how paper fills are simulated): https://docs.alpaca.markets/docs/paper-trading
- Options trading (levels, exercise, expiration): https://docs.alpaca.markets/docs/options-trading
- Option commissions: https://alpaca.markets/support/what-are-the-commission-fees-per-option-contract
- Regulatory fees: https://docs.alpaca.markets/us/docs/regulatory-fees
