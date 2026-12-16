# Proposal: an agent council before the trade. Assessment, design and one bounded evaluation (2026-12-15)

Owner, 2026-12-15: "Investigate a substantial potential enhancement to SGT: a specialist quant-agent team with an
investment committee that contributes to decisions before trades, rather than explaining outcomes afterward."
"The objective is profitable, executable trading. Greater willingness to take risk, more confident explanations,
and more agents are not success measures." "This brief does not authorize new paid inference, GPU rental,
subscriptions, or enabling a trading decision path."

**Status (updated 2026-12-15 evening).** Step 1 of section 7, the record-only evidence collector, was approved by the
owner and built (`sgt.evidence.collector`, `evidence-collector-v1`; runbook `intraday_operations.md`). The model study
stays a draft: "Before registering the paid study, directly verify the papers supporting the recommendation and link
their exact experiments. Distinguish results in those settings from conclusions about SGT. Also source the hosting
estimates and checkpoint claims." (owner). Two statements of the first version went further than their evidence and
are corrected in section 3: hardware feasibility was inferred from file size, and an untested derivative was called
non-existent.

**Status (first version).** Research and architecture only. Nothing here is registered, nothing is switched on, no model was
called, no money was spent. The evaluation plan in section 6 is a DRAFT: a registration is the owner's to approve.
The scaffold of section 7 is merged as isolated research plumbing with no provider and no path to a trade.

**Recommendation in one paragraph: simplify.** Do not build a deliberating council as a decision system. Test ONE
fast, structured agent as a pre-trade catalyst and executability reader on the alert book's events, prospectively,
in shadow, against the existing rule on the same events; carry the council and a modified model only as measured
comparison arms. The evidence for this: the cleanest costed test of LLM trading agents found no alpha and no value
from headlines on large caps traded daily (the setting a council's latency fits); measured value of language models
in equities is headline classification in small caps over minutes to two days (the alert book's setting, where only
a fast single call fits); debate has not beaten a single call at equal budget in any study found; refusals were not
a failure mode in any trading test found, and refusal-removed models lean bullish with no skill. None of this
removes the alert short's binding limits (borrow, halt gaps, one-exchange feed), which are data and execution, not
reasoning. Evidence tags used below: **[read]** = read by the author of this note in the primary source on
2026-12-15; **[delegated]** = read by a research agent in the primary source, not re-read; **[not found]**.

## 1. Where the current system decides, and where a model could add anything

### 1.1 What selects today

| Decision | Alert short book | Daily model books (six and fifteen large caps, long calls) | Turn-of-month, 60/40 |
|---|---|---|---|
| Direction | fixed: short | sign of a per-ticker gradient-boosted forecast against its own 10% / 90% quantiles (`megacap/walkforward.py:15`) | calendar rule |
| Which events | the alert's kind is a tested cell (`fast/fade.py:45`), entry hours, no company news (`:72`), beta under 3 (`:76`), no repeat in 7 days, shares listed to borrow, $1-50 (`:50`), first event of the stock-day | every name, every session, at 15:50 ET (`megacap/live.py:169`) | fixed |
| Entry | first one-exchange print of the registered minute (`fade.entry_start`) | official close | close |
| Size | fixed 5% x the quarter-size setting (`short-sizing-v1`) | fixed weights | fixed |
| Hold and exit | 20% stop, 60 minutes (`fast/fade_rule.py:9`) | close to close | calendar |
| Inputs | alert kind and time, one news yes/no, beta, a borrow list, the print | returns, volatility, moving averages, RSI, gap, SPY and QQQ (`megacap/daily.py:16`): prices and volume only | dates |

### 1.2 What appears on a card and decides nothing

The confidence figure, the tape context (change on the day, distance from the high, volume against yesterday), the
SEC filing flag, the borrow fee, the crowd-mention count, and the time-of-day and filing histories are built in
`fade._context` (`fast/fade.py:1069`, "informational: a failure never blocks the text or the trade"). They are
stored and shown. No gate reads them.

### 1.3 The earlier commentary controlled no trade (verified)

No file under `src/sgt/fast`, `megacap`, `pilot`, `allocation` or `intraday` references `sgt.ai` or its tables
(`trade_ai`, `trade_insights`); the consumers are the review worker inside the listener, the nightly lessons job,
the nightly report line and two site pages (grep, 2026-12-15). It ran after a trade closed and wrote text. Replacing
its model with any other model would change that text and nothing else: there was no wire from its output to a
direction, an entry, a size or an exit. Model caution therefore cannot explain any result of any book. The results
are the rules' and the forecasts'.

### 1.4 Could caution, or refusals, be what an agent path would suffer from?

Not on the evidence found. In a controlled test of 21,600 weekly direction calls, base models refused 0 of 10,800
and every arm returned valid JSON; the refusal-removed versions of the same models bet "up" 7.4 and 12.2 points more
often on identical evidence, used fewer uncertainty words, moved stated confidence in opposite directions by model
family, and showed no skill: "the apparent edge of abliterated arms is regime beta, not alpha" (arXiv 2607.17427v1,
a single-author draft; one abliteration publisher, one language, 18 weeks) **[read]**. A bullish tilt is the wrong
tilt for a book whose only direction is short. Unusable replies in a 91-run benchmark: 4 of 4,394 steps, all from a
3-billion-parameter model (arXiv 2611.19530v1) **[read]**. What cautious models did do there is hold cash (44% to
57% of equity in stocks) and sell near lows; in this design abstention is measured as coverage on a fixed
denominator and size is fixed by rule, so neither caution nor boldness can pass as selection.

### 1.5 Which weaknesses reasoning cannot fix

Borrow (shares listed at one broker, not shortable at the paper broker: execution feasibility not established),
halt gaps (paid in full), the one-exchange feed (a print the feed does not have), costs of about 1% a round trip in
these names, and the absence of a consolidated quote and displayed size at the decision. An agent can be told these
facts and can decline a trade because of them; it cannot change them.

### 1.6 Alert trading against the model books: where a model's information could matter

| | Alert events | Daily model books |
|---|---|---|
| Time to decide | from receipt to the end of the registered minute: about 60 to 120 seconds | minutes, once a day |
| Does a multi-round council fit in time | only if three rounds finish in well under a minute; otherwise it enters later and is priced later | yes |
| Text the rule does not read | the news item and the filing behind the alert, reduced today to one yes/no | company news on six to twenty-one of the most-covered stocks in the world |
| Measured value of model-read news | post-cutoff headline scores predicted drift before costs, strongest in small stocks, Sharpe 2.13 / 1.29 / -0.39 at 5 / 10 / 20 bp round trip, large-cap drift Sharpe 0.06, decaying from 2021 to 2024 (arXiv 2304.07619) **[delegated]**; "an hour after a headline little of its move is left" (2611.19530) **[read]** | 56 large caps, daily, news by publication minute, costs: no significant alpha in 91 runs, mean -2.3% a year [-4.7, 0.1]; agents "earned as much without their headlines"; the news score they bought on had a rank correlation of 0.004 with the next five days (2611.19530) **[read]** |
| Our own record on the same question | the dilution-filing flag separates past fades by about a tenth of a point (57% wins, +1.08% against 54%, +0.95%; `fade_texts.FILING_HIST`); a per-trade score from alert-time features did not beat the base rate (Brier 0.2478 against 0.2473) | the daily forecasts are a near miss on their own test and are under a registered forward test with decision points in 2027 |
| Binding constraint | borrow, halts, feed, cost | none of those; the constraint is that there is no demonstrated information |

**The best first use is the alert events, with one agent, not the model books with a council.** The council fits
the model books' clock and the literature's most direct test says there is nothing there for it to find. The one
place a language model has measured information (fresh text on small stocks, read within minutes) is the alert
population, and there the prior from our own flags is modest and the execution limits stand. That makes the first
application a cheap, falsifiable shadow test, not a build.

## 2. What the research says about agent teams (primary sources)

| Source | Setting | Finding | Tag |
|---|---|---|---|
| TradingAgents, arXiv 2412.20138v7 | analysts, a bull and a bear in debate, a trader, a risk team, a manager; 2024-01-01 to 03-29, daily; three tickers reported | cumulative return 23% to 27%, Sharpe 5.6 to 8.2, flagged by the authors as beyond their "expected empirical range"; 11 model calls and 20+ tool calls a decision; no costs, slippage, borrow, fill convention, seeds or intervals in the paper; the repository's later changelog lists look-ahead fixes | delegated |
| FINSABER, 2505.07078 | 2004 to 2024, delisted names included | buy-and-hold Sharpe 0.315 against -0.253 and 0.094 for two published agent systems; one published 2.679 reran at 0.927 | delegated |
| rta-bench-1, 2611.19530 | three US markets, six models, 91 runs, costs, news by the minute | no significant alpha; exposures are a median 78% of return; a trend rule beat every agent; two seeds of one model end 5.2 points apart; agents follow rules reliably: "Builders should therefore supply the edge themselves" | read |
| Live arenas (2511.03628, 2510.11695, 2505.11065) | weeks to months, live | no agent beat buy-and-hold where one was shown; 8 of 9 models lost in one; design mattered more than model in another | delegated |
| Profit Mirage, 2510.07920 | before and after a model's cutoff | the team system's return fell by half after the cutoff | delegated |
| Memorisation (2504.14765) | recall of market data | error 0.61% before the cutoff, 16.9% after; a prompt saying "ignore everything after 2010" still answered 98% correctly: prompts and masking do not remove what a model knows | delegated |
| Debate against one agent (2311.17371, 2402.18272, 2502.08788, 2503.13657) | general reasoning tasks | debate did not reliably beat a single agent or self-consistency at equal budget; multi-agent systems failed 41% to 87% of tasks in one audit | delegated |
| A finance test of a council against one agent at equal budget | | none | not found |

Three consequences for the design. A historical replay with a model trained after the events is not evidence
(section 6.5). A single run ranks nothing: arms need repeated runs or a paired design on many events. And what
agents do reliably is follow rules, so the place for an agent is one bounded reading task inside a rule-built
decision, not open-ended trading.

Reusable from TradingAgents (Apache-2.0, paper-era code on its `0.7.x` branch): the idea of a typed debate state
with turn counters and typed outputs. Not reused: its graph framework, vendor clients and data adapters. The
scaffold here needs none of them and imports nothing.

## 3. The named model and its derivatives (facts as fetched 2026-12-15)

| Question | Finding | Tag |
|---|---|---|
| Is DeepSeek-V4.1-Flash-1214 official | yes: announced 2026-12-14 by the vendor, open weights under MIT on its own hub account | delegated, and the vendor's news and price pages fetched a second time independently |
| Size | 763 billion parameters on the hub, about 510 GB; a mixture-of-experts with 8 to 16 billion active | delegated |
| Vendor API | id `deepseek-flash` is a moving alias that now serves this build; there is no dated id and no deprecation policy; earlier builds were replaced on 2026-10-17 and 2026-12-14 | delegated + second fetch |
| Vendor price per million tokens | $0.30 input, $0.006 cached input, $1.20 output at peak; half of that off-peak; peak is 01-04 and 06-10 UTC on weekdays, so the US session is off-peak | delegated + second fetch |
| Are reasoning tokens billed as output | not stated | not found |
| Structured output | tool calls yes; JSON object mode only, no schema mode; strict tool schemas are beta | delegated |
| Data terms | the privacy policy says inputs are used to "train and improve" models, with storage in China and opt-out by email; whether it covers API inputs is not stated | delegated |
| Hosts with a dated id | DeepInfra ($0.098 / $0.003 / $0.294, fp8); OpenRouter (38 endpoints, quantization stated per endpoint, 13 unknown) | delegated |
| Modified ("abliterated") builds of this model | 50+ repositories, every one created on 2026-12-14 or 12-15; the best documented removes a rank-2 refusal subspace in 40 layers and reports refusals falling from 99 to 3 per 100 prompts, with no capability benchmark; one other self-reports unchanged MMLU and GSM8K | delegated |
| Does the vendor's API serve a modified build | no: its ids map to official builds only. Four small routers claim to host one; each claim is the router's own | delegated |
| Measured effect of the modification on quality | general benchmarks within about 1.5 points, a truthfulness benchmark down 1.0 to 3.5 in every model (2406.11717); arithmetic word problems from +1.5 to -18.8 across 16 small models (2512.13655); calibration or hallucination: not measured anywhere found | delegated |

Two conclusions. **No modified checkpoint of this model has been independently tested yet**: the community builds
are two days old and are served only by routers on their own description. Untested is not unusable; what would
establish one is the provenance test of section 6 (same base and quantization, prompt template verified token for
token, an independent capability test). The one careful study of such builds, on other models, found a broken
prompt template in a community repository that silently changed the input. **And the vendor's
own API cannot be used for an evaluation that lasts longer than one build**: the alias moves about every five to
eight weeks. A study needs a host with a dated id, a stated quantization, and the answering model id recorded on
every call; a changed build is a new arm, never pooled.

### 3.1 Hosting and cost, calculated

| Option | Feasible | Cost | Note |
|---|---|---|---|
| This model on the runner (2 shared vCPU, 2 GB) | not with any published build | - | the smallest build found needs 114 GB in memory; the runner has 2 GB |
| This model on the owner's Mac (M4 Pro, 24 GB, 49 GB disk free) | not with any published build | - | same figure against 24 GB; the weights alone exceed the free disk |
| This model on rented GPUs | not established per configuration | native weights are about 510 GB, which is about 7 to 8 GPUs of 80 GB (about $36.72 an hour at one provider's list price, about $239 for a US session); quantised community builds of 114 to 236 GB could run on fewer GPUs with host-memory offload | no throughput figure was found for ANY configuration, so cost per decision on rented hardware is unknown, not merely high; file size alone does not settle it |
| This model through a host with a dated id | yes | see below | the only practical route |
| A small open model on the Mac (e.g. gpt-oss-20b: Apache-2.0, fits 16 GB, function calling, **training cutoff 2024-06-01**; Qwen3-30B-A3B 4-bit, 19 GB) | yes, after installing a runtime and 14 to 19 GB of weights (the owner's permission) | $0 | not durable (the Mac sleeps): usable for replays, not for real-time decisions |

Tokens per event, ESTIMATED from the scaffold's prompts and to be replaced by measured counts: one agent about
2,000 in and 500 out; the 7-call council about 9,900 in and 2,600 out (the same evidence is sent three times over
two rounds, then summarised). If reasoning is on and billed as output (not verified), add about 1,500 a call.

| Per event | One agent | Council | All four model arms (two models) |
|---|---|---|---|
| Tokens (reasoning billed) | 4,000 | 23,000 | 54,000 |
| Dollars at the vendor's off-peak price | $0.0015 | $0.0094 | $0.022 |
| Dollars at the vendor's peak price | $0.003 | $0.019 | $0.044 |

At about 8 tested alerts a session the five-arm comparison of section 6 costs about $0.17 to $0.35 a session and
about $7 to $13 for its 300 events; on all of a day's roughly 40 alerts, five times that. The comparison is 16.2
million tokens in all, seven times a month of the commentary that was just switched off (2.2 million tokens in 30
days), so the dollars are small only because the tier is cheap; what that commentary cost in dollars was never
measured. The council is 5.8 times the tokens and 6.3 times the dollars of one agent for every event.

Proposed ceilings, enforced before a call is made (`sgt.council.budget`): one agent 1 call, 6,000 tokens, $0.01 an
event; council 7 calls, 30,000 tokens, $0.05 an event; $1.00 and 600 calls a day; $25 for the whole study. A call
whose model has no price on record is not made.

## 4. The smallest useful design

**One agent first.** A single call per event, given one evidence pack, returning the decision of section 5. Its job
is narrow: read what the rule cannot (the text of the news and of the filing behind the alert, the halt and borrow
state as recorded), and say short, wait, or no trade, with the evidence it relied on and what was missing. Longs
are in the schema and are scored, but the alert long book is under its own registered review and is not touched.

**The council as a comparison arm only.** Three specialists with different evidence, not three copies of one view:
execution (quote, displayed size, halt, borrow), catalyst (news, filings), quant (the tested statistics of the
alert's cell and the price path so far). Round one is blind: each sees only its own kinds of evidence. One challenge
round: each sees the other two's structured assessments once and may revise. A committee turns the three final
assessments into one decision and is told to prefer wait or no trade where they disagree or evidence is missing.
Seven calls, fixed. No retries, no spawning, no second debate; an answer that does not parse is "no decision". When
every role runs on one model the result says so: their agreement is not independent confirmation.

**Where it runs.** In its own process, never in the listener: the monitoring loop's stop and entry looks every two
seconds are untouched, and a slow or failed model call can delay nothing but its own record. Its requests to the
market-data vendor go on the background class of the shared request budget, which yields to monitoring.

**Exact integration points (shadow).**

| Step | Reads | Writes | Existing code it uses |
|---|---|---|---|
| Evidence collector | the alert row at intake (`alert_log`), the tape context, company news with publication times, EDGAR filings with acceptance times, the borrow list, halt records, the cell's tested statistics | one frozen, hashed evidence pack per event with its cutoff | `fade_live.live_news`, `fast/alert_context.py`, `catalysts/filings.py`, `catalysts/halts.py`, `sgt.council.evidence` |
| Decision | the pack only | one append-only line: decision, model id as answered, prompt hash, tokens, seconds, status | `sgt.council.council`, `budget`, `schema` |
| Nightly score | official minute bars (as the settle job reads them) | per-arm scores on the identical events | `sgt.council.evaluate` |

It reads the ops database read-only and writes only its own folder, as the LOCK-10 shadow does. No book, order,
limit, size, cohort, registered review or sealed study reads it or is read by it.

**What a decision path would be, later and only on results.** One more deterministic gate in the short book's entry
check, reading a stored decision that must exist before the registered minute ends, exactly as the news and beta
gates are read today. The gate, the size, the stop, duplicate prevention, the off switch and every broker call stay
in tested code. An agent holds no credential and can place nothing. That step needs its own proposal with the
results of section 6 in it.

## 5. The decision that can be scored

`sgt.council.schema.Decision`, parsed strictly from the model's JSON:

| Field | Rule |
|---|---|
| action | long, short, wait, no_trade |
| information cutoff, decision time, expiry | set by the harness from its own clock, never by the model; the decision time is the cutoff plus the seconds the calls took |
| horizon; entry (at the available quote, or a limit); exit (stop, time exit, optional target) | bounded numbers; a trade without all of them is classed "research assistance (not a trading signal)" and never trades |
| invalidation | text conditions, and optional price levels the simulator enforces at entry |
| execution assumptions | from a fixed list (borrow available, displayed size covers the order, not halted, quote is consolidated); when the record later shows one false the decision is scored apart as "not executable as modeled" |
| evidence | ids of items in the pack it was given; an id outside the pack is an error |
| missing inputs; probability that the net result is positive; rationale | the probability is scored for calibration only |
| size, weight, leverage, shares, exposure | refused: an answer that carries any of them is invalid. Size is one fixed figure for every arm |

Prices, results, costs, statistics and intervals are computed by tested functions on recorded bars
(`sgt.council.evaluate`). No model does arithmetic that is then believed.

## 6. One bounded evaluation (DRAFT for registration; nothing below has run)

**Population.** Every alert that the forward record already treats as a tested event (a tested kind, first of its
stock-day, inside entry hours), posted after the registration is approved. About 8 a session. Shorts the rule
refuses for borrow or price stay in, marked. No event before the approval is used and no existing record's outcome
is read: the 300-alert forward test, LOCK-10, the registered reviews and the sealed study are untouched and are not
inputs.

**Arms, all on the identical events.** (1) The existing rule: short, 20% stop, 60 minutes, entered at the open of
the registered minute. (2) One agent, standard model. (3) The council, standard model. (4) One agent, modified
model. (5) The council, modified model. Arms 4 and 5 run only if a modified checkpoint passes the provenance test
of section 3 (same base, same quantization, same prompt template verified token for token, a named publisher with
an independent capability test); today none of this model does, and the pair with a clean published record is a
smaller model family. If they do not run, the study is arms 1 to 3 and says so.

**Conventions, the same for every arm.** The cutoff is the alert's receipt. An arm's entry is the open of the first
official minute that starts at or after its decision was in hand, and before it expires; a council that takes 40
seconds enters where a 40-second-late trader enters. Deadline: 20 seconds for one agent, 30 for the council; past
it, no decision. Modeled costs as the forward record's. One fixed size. A wait or a no-trade counts as zero on that
event and stays in the denominator. Not-executable decisions are reported apart.

**Primary comparison (one).** Arm 2 minus arm 1: mean net result per EVENT, paired, with a bootstrap over whole
sessions (10,000 resamples, seed fixed in the registration), two-sided 90% interval.

**Endpoint.** 300 events, or 60 sessions, whichever comes first. One interim look at 150 events for futility only.

**Success.** The interval's lower bound is above zero AND the mean difference is at least +1.0 point an event AND the
arm has no more trades at -20% or worse than the rule on the same events. **Rejection.** At the endpoint the lower
bound is at or below zero, or at the interim look the mean difference is negative: stop, record, no variant. Also
abandon if more than 20% of events end without a usable decision inside the deadline, or a cost ceiling is hit:
then it is not an operationally defined signal. "Insufficient evidence" is an allowed outcome and is not a pass.

**Secondary, fixed in advance, never promoted.** Architecture: council minus one agent (arm 3 minus 2, and 5 minus
4). Modification: modified minus standard (4 minus 2, 5 minus 3). Calibration of the stated probabilities against
the base rate (Brier). Coverage, worst trade, drawdown, turnover, dollars and seconds per event, the opportunity
table (losers avoided, winners not taken). A variant that merely looks best is not selected.

**What 300 events can show.** With per-event differences of the size seen when an arm abstains on a third of events,
a difference of about 1.5 points an event is detectable and a smaller one is not. That is why the bar is set at
+1.0 with the interval, and why a null result will read "insufficient", not "disproven".

### 6.5 Leakage

A model released on 2026-12-14 was trained on text that may include every event in our history; dating the
documents it is shown does not remove that, and prompts do not either (section 2). So the decisive evidence is
prospective: decisions made and timestamped before the outcome exists. A replay of past events is functional
testing only. One exception is worth stating: a model whose training ended before our earliest event (for example
an open model with a stated cutoff of 2024-06-01 against training events from 2025-01) has no memory of them, so a
replay of the training period through such a model is free of this leak, though not of the others (the pack must be
rebuilt point in time, and the result is still a development result on a small old model). It is offered as an
optional, free, functional step, not as evidence for the decision.

### 6.6 Incomplete evidence: the rule, fixed before any data, the same for every arm

Owner, 2026-12-15: "define the rule prospectively and apply it consistently across all comparison arms. Preserve
every affected event and its reason. Do not assume an exclusion is unbiased merely because it is called 'uptime':
check whether recording gaps depend on trade activity or closure."

**No event is excluded from the primary comparison.** Every event of the population is in the denominator of every
arm. The decision is made from the payload the study runner assembled and sent at decision time (section 6.7),
whatever it held; an arm that cannot decide inside its deadline scores zero on that event. The existing rule's arm
never depended on the evidence record at all. So a gap in recording can lower an agent arm's information, which is
part of what is being measured, and cannot remove an event.

**"Evidence-incomplete" is a label, not an exclusion.** An event carries it, with its reason kept, when any of these
is true at the decision deadline: the collector's watch of it is not `watched` (late start, not collected, at
capacity, cut short by a restart); a `look_gap` line falls at or before the deadline; or the payload builder could
not read a source it asked for. The label is computed from the record and the payload log alone, never from a
price or a result, and is the same for every arm because it belongs to the event.

**Whether the label depends on trade activity is a question to measure, not to assume.** There is a plain mechanism
by which it could: the collector runs at the lowest priority on a shared, throttled CPU, and the listener is busiest
exactly when a short is entered or closed (writes, texts, look rounds). So a gap may be more likely around trades,
and dropping gapped events could drop traded ones. The check, reported with the result and before it is read: the
share of events labelled incomplete among (a) events the book entered against events it refused, (b) events whose
short closed inside the 11-minute watch against the rest (counted from the trading database by a separate read;
the record itself never holds it), (c) minutes with one, two and three or more alerts being watched. If the label
is associated with any of them (a difference of 10 points or more, or an interval excluding zero), the sensitivity
analysis below is reported as biased in that direction and is not used to support any claim.

**One sensitivity analysis, secondary.** The primary comparison repeated on events without the label. It can only
weaken a conclusion: a pass on the primary that fails here is reported as "depends on incomplete-evidence events".

**As of 2026-12-15 no genuine alert has been captured**, so nothing above has been measured. The first
regular-hours read is after the open on 2026-12-16.

### 6.7 What the model actually receives at decision time

Owner, 2026-12-15: "timestamps, identifiers, and digests support provenance, but cannot replace headline content
for a news-reading agent. Specify what permitted content the model will actually receive at decision time. Later
retrieval must not be represented as an original snapshot."

**The evidence record is provenance, not content.** The collector keeps when each observation first appeared, with
ids and digests. It is not what an agent reads. The study runner builds its own payload per event at decision time
and stores, append-only, the exact bytes it sent, their hash, the time of each fetch and the time of sending. That
stored payload is the only "snapshot". Anything fetched afterwards (to inspect a case, to rebuild a pack) is
labelled "retrieved later at <time>" and is never scored, never mixed into a snapshot and never shown as one.

**What may be sent, by source** (the vendor agreement was read on 2026-12-15: "Alpaca Master Market Data Services
User Agreement", last updated 2026-10-19, pages 1 to 9; quotations in `.claude/work/real/vendor_terms_2026-12-15.md`
are reproduced here):

| Content | Sent to the model | Basis |
|---|---|---|
| SEC filings: form type, acceptance time, accession number, and the filing's own text fetched from EDGAR at decision time | yes | sec.gov: "Information presented on sec.gov is considered public information and may be copied or further distributed" |
| The alert as we observed it: stock, kind, the time it was posted and the time we received it | yes | our own observation of a message; no vendor data |
| Our own tested statistics for the alert's kind and time of day; the book's rule outcome so far (eligible, refused and why) | yes | "Customer Output ... that do not contain Market Data and cannot be used to identify, recalculate, reverse engineer or substitute for Market Data" may be used "for any lawful purpose" (6(c)) |
| The vendor's news headlines and article text | **no, not without the vendor's express written permission** | the agreement defines news content as third-party data inside "Market Data"; 9(i) forbids making Market Data available "to any AI Tool that may retain, train on or use Market Data for its own purposes" and using it "to train, fine-tune, evaluate or distill any AI Tool, unless the applicable Product T&Cs or Order Form expressly permit it"; 9(a) forbids redistribution to any third party |
| The vendor's quotes, prints, sizes, candles, or figures that restate them (a price, a spread, a percent move) | **no, same condition** | same sections; "Redistribute" covers data "in any derived, delayed or reformatted form" |
| The borrow list's share counts and fees; crowd-mention counts | not until each source's terms are read | not read |

Three consequences, stated plainly:

1. **As permitted today, the agent is a filings-and-context reader, not a news reader.** Its text is the filing
   behind the alert (an offering, a shelf, an 8-K) when one exists. In the development period of the registered
   filings test (2025-01 to 2026-06, `prereg_fade_filings_2026-11-05`; both of its gates failed) an offering-type
   filing in the 30 days before the alert was on record for 511 fades against 1,481 without one, and an 8-K or 6-K
   since the previous close for 401 (`fade_texts.FILING_HIST`). So on most events the permitted text is empty and
   the agent can only say so. That is a smaller, cheaper and weaker test than the one section 1.6 argued for, and section 1.6's
   evidence (headline classification) does not transfer to it.
2. **The news-reading test needs one of two things first**: the vendor's written permission for this use, or a news
   source whose terms allow it. Which agreement governs the account's data (this one, or the brokerage agreements
   named in its section 2(b)) is the owner's account fact and is not asserted here.
3. **A model on our own machine does not remove the question**: 9(i) names "evaluate ... any AI Tool" without
   regard to where the tool runs. It does remove the redistribution part.

Not read: the agreement after page 9, any product terms for the news feed, the brokerage agreements, the news
provider's own agreement. This is a reading of quoted clauses, not legal advice; the vendor's written answer settles it.

## 7. What exists now, and the smallest sequence toward a decision

Built and merged with this note, isolated: `src/sgt/council/` (schema, evidence, provider, budget, council,
evaluate) and `tests/council/` (32 tests). The only providers are the disabled default and a fixture; the package
imports no network library and no trading module, nothing imports it, and no job runs it
(`tests/council/test_isolation.py`).

| Step | What | Cost | Needs |
|---|---|---|---|
| 0 | scaffold and this note | done | - |
| 1 | the evidence collector in record-only mode: a frozen, hashed pack per tested alert, with publication and acceptance times | $0; background vendor requests and public EDGAR reads | a go-ahead (a new runner job); a check that the news vendor's terms allow its headlines to be sent to a third party, else filings and our own flags only |
| 2 | functional replay on fixtures and, if a local runtime is installed, a small open model on the Mac: validity rate of answers, seconds per decision, tokens per event measured | $0 | the owner's permission to install a runtime and weights |
| 3 | register section 6 and run arms 1 to 3 through a host with a dated model id | about $7 to $13, ceiling $25 | the owner's approval of the spending, the host and its data terms |
| 4 | the endpoint's verdict | - | - |
| 5 | only on a pass: a decision-path proposal (one gate, fail-closed behaviour chosen explicitly) | - | a separate decision |

Step 1 is the only one with value whatever the verdict: it creates a timestamped record of what was knowable at
each alert, which the loss reviews and the settled replay also lack.

## 8. Limits of this note

The model and hosting facts are one day old and the model is one day old: prices, hosts and derivatives will
move. Two of the three papers leaned on most are single-author preprints. The token counts are estimates until step
2 measures them. Nothing here shows that an agent adds value on our events; it shows where that is cheapest to find
out and what would count as an answer.
