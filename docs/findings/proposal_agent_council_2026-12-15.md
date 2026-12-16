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

**Status (final draft, 2026-12-15 night).** The papers behind the recommendation were read directly from their
arXiv PDFs (14 papers; section 2 gives the exact experiment for each) and the hosting and checkpoint pages were
fetched again. That reading corrected three statements of the first version: "no agent beat buy-and-hold where one
was shown" was wrong for one live benchmark, whose authors report the opposite; "debate has not beaten a single
call at equal budget in any study found" claimed more than the papers state; and one arithmetic result was
attributed to sixteen models when three were benchmarked. Two questions the owner raised are answered in sections
6.6 (incomplete evidence: no exclusion, a label, a dependence check) and 6.7 (what the model may receive). The
vendor agreement read for 6.7 changes the study itself: as permitted today the agent may read SEC filings and our
own context, not the vendor's headlines or quotes. Section 6 and the cost estimate are revised for that payload.
The study is still a DRAFT; nothing is registered and nothing was spent.

**Status (first version).** Research and architecture only. Nothing here is registered, nothing is switched on, no model was
called, no money was spent. The evaluation plan in section 6 is a DRAFT: a registration is the owner's to approve.
The scaffold of section 7 is merged as isolated research plumbing with no provider and no path to a trade.

**Recommendation in one paragraph: simplify.** Do not build a deliberating council as a decision system. Test ONE
fast, structured agent as a pre-trade catalyst and executability reader on the alert book's events, prospectively,
in shadow, against the existing rule on the same events; carry the council and a modified model only as measured
comparison arms. The evidence for this, each item in its own setting (section 2): the cleanest costed test of LLM
trading agents found no significant alpha on large caps traded daily (the setting a council's latency fits); the
one measured value of a language model reading equity news is a single call classifying a headline, with the drift
over the next one to two days, strongest in small stocks and on negative news, gone at 20 basis points of round-trip
cost and shrinking every year of its sample; on general reasoning benchmarks debate did not reliably beat one
agent, and trailed self-consistency at a comparable number of calls; no finance test of a council against one agent
at equal budget was found; refusals were not a failure mode in any trading test found, and refusal-removed models
lean bullish with no skill. One live benchmark's authors do report agents beating buy-and-hold over two months on
four assets, with no cost model stated: it is the evidence against this recommendation and it is short, small and
uncosted. **None of these studies is about our events**: an intraday short of a promoted small-cap minutes after an
alert. They decide where a test is cheapest, not what it will find. And none of it removes the alert short's
binding limits (borrow, halt gaps, one-exchange feed), which are data and execution, not reasoning. Evidence tags
used below: **[read]** = read by the author of this note in the primary source on 2026-12-15; **[delegated]** =
read by a research agent in the primary source, not re-read; **[not found]**.

**What the vendor terms change (section 6.7).** The recommendation above was argued from headline reading. As
permitted today the agent cannot be sent the vendor's headlines or quotes, so the study that can run now tests a
filings-and-context reader: a weaker hypothesis, whose rule-based form (an offering filing before the alert)
already failed both gates of its registered test. The decision that follows: ask the vendor the permission question
first (free), keep the evidence record running (free), and register the paid study only once it is known which of
the two studies it is. Registering the filings-only study now would spend about 60 sessions on the weaker question.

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
| Measured value of model-read news | post-cutoff headline scores predicted next-day drift: equal-weighted Sharpe 2.97 before costs, 2.13 at 5 bp and 1.29 at 10 bp round trip, unprofitable at 20 bp; value-weighted (large stocks dominate) 0.56 before costs and -0.40 at 5 bp; by year 6.54 in 2021 Q4 down to 1.22 in 2024 (arXiv 2304.07619) **[read; the first version's "-0.39 at 20 bp" and "large-cap 0.06" were not found in the paper and are withdrawn]**; "an hour after a headline little of its move is left" (2611.19530) **[read]** | 56 large caps, daily, news by publication minute, costs: no significant alpha in 91 runs, mean -2.3% a year [-4.7, 0.1]; agents "earned as much without their headlines"; the news score they bought on had a rank correlation of 0.004 with the next five days (2611.19530) **[read]** |
| Our own record on the same question | the dilution-filing flag separates past fades by about a tenth of a point (57% wins, +1.08% against 54%, +0.95%; `fade_texts.FILING_HIST`); a per-trade score from alert-time features did not beat the base rate (Brier 0.2478 against 0.2473) | the daily forecasts are a near miss on their own test and are under a registered forward test with decision points in 2027 |
| Binding constraint | borrow, halts, feed, cost | none of those; the constraint is that there is no demonstrated information |

**The best first use is the alert events, with one agent, not the model books with a council.** The council fits
the model books' clock and the literature's most direct test says there is nothing there for it to find. The one
place a language model has measured information (fresh text on small stocks, read within minutes) is the alert
population, and there the prior from our own flags is modest and the execution limits stand. That makes the first
application a cheap, falsifiable shadow test, not a build.

## 2. What the research says about agent teams (primary sources)

Every paper below was read by the author on 2026-12-15: rta-bench-1 earlier in the day through a paper reader, the
other fourteen from their arXiv PDFs by text search for each cited claim and the passage around it (the PDFs and
the claim-by-claim record are kept locally in `.claude/work/real/`, outside the repository). The last row is a
search that found nothing, not a paper. "In that setting" is
what the paper measured. "For SGT" is what it does and does not tell us; none of them is a test on our events.

| Source | The exact experiment | Result in that setting | For SGT |
|---|---|---|---|
| TradingAgents, arXiv 2412.20138 (sec. 5.1, Table 1, footnote to 6.1.2) | analysts, a bull and a bear in debate, a trader, a risk team, a manager; daily decisions 2024-01-01 to 2024-03-29; Table 1 reports AAPL, GOOGL, AMZN | AAPL cumulative return 26.62%, Sharpe 8.21 against buy-and-hold -5.23%; the authors call the Sharpe beyond their "expected empirical range"; "11 LLM calls & 20+ tool calls" a prediction. The words transaction, slippage and commission do not occur in the paper; no repeated runs or test statistic found | three months, three large caps, no stated costs: not evidence that a council trades profitably. Its call count is the latency a council brings |
| FINSABER, 2505.07078 (sec. 6.1, Tables 2 and 4) | two published agent systems rerun with commission of $0.0049 a share; then 2004 to 2024 on historical S&P 500 members including delisted ones | Table 2: a published Sharpe of 2.679 (TSLA) reran at 0.927 and 0.404; 1.440 (MSFT) at 0.792 and -0.554. Table 4, Sharpe of buy-and-hold / agent one / agent two: 0.315 / -0.253 / 0.094 (random five), 0.384 / 0.025 / 0.104 (momentum), 0.703 / -0.228 / 0.241 (low volatility), 0.389 / -0.292 / -0.076 (agent-selected) | published agent results shrank on rerun and on a wider, longer sample. Daily timing of large caps; says nothing direct about an intraday small-cap short |
| rta-bench-1, 2611.19530 | three US markets, six models, 91 runs, costs, news by the minute | no significant alpha; exposures are a median 78% of return; a trend rule beat every agent; two seeds of one model end 5.2 points apart; agents follow rules reliably: "Builders should therefore supply the edge themselves" | the closest costed test; still large caps traded daily. Supports one bounded reading task inside a rule, and repeated runs or a paired design |
| Lopez-Lira and Tang, 2304.07619 (introduction, sec. on Figure 4, online appendix) | one model call per headline; 2021-10 to 2024-05, after the model's 2021-09 training stop; about 4,000 US firms; trade at the next open or close | 34 basis points a day and Sharpe 2.97 before costs; at 10 basis points round trip Sharpe 1.29; "A transaction cost of 20 bps round-trip makes the strategy unprofitable"; value-weighted, unprofitable at 5; Sharpe by year 6.54 (2021 Q4), 3.68, 2.33, 1.22 (2024 to May); the short leg carries most of it (26 basis points a day against 8); stronger in small stocks and after negative news | the one measured value of reading: a single fast call on a headline. It is a next-day cross-section, not an intraday short of a promoted stock; our modeled half-spread alone is 0.257% to 0.581% a side (`sgt.brokers.costs.GAPPER_COST_MODEL`), a round trip several times the 20 basis points at which that result is gone; and it needs headlines the vendor terms do not let us send (section 6.7) |
| The Memorization Problem, 2504.14765 | recall tests on one model with an October 2023 cutoff | told to ignore everything after 2010 it scored 97.6% before that date and 98.0% after, against 40% on truly later data; named the company in 100% of anonymised Apple, Meta and Microsoft calls; "Post-cutoff, we observe no recall" | a replay of our history through a model trained after it proves nothing; prompts and masking do not fix that; only decisions made before the outcome exists count (section 6.5) |
| Profit Mirage, 2510.07920 (sec. 2) | four agent systems scored before and after their base model's release; later window 2024-07 to 2025-06 | Sharpe fell 51.48% to 62.23%; the team system (TradingAgents) lost 55.68% of its Sharpe and 50.18% of its return | same consequence, measured on the very system this proposal started from |
| Three live benchmarks: 2505.11065, 2510.11695, 2511.03628 | (a) nine models, 24 trading days in 2025-03/04; (b) four agent designs on BTC, ETH, TSLA, BMRN for two months; (c) 21 models, 50 days | (a) "only the Grok 3 model managed to secure a positive cumulative return"; (b) design mattered more than the model, and the authors state that agents "consistently outperform simple buy & hold" (one at Sharpe 6.47 on TSLA), with no cost statement in the paper; (c) leaderboard rank "do not imply superior trading outcomes"; no buy-and-hold comparison found | weeks, a handful of assets, single runs. (b) is the one result here in favour of agent trading and is uncosted. **The first version's line "no agent beat buy-and-hold where one was shown" was wrong and is withdrawn** |
| Debate against one agent: 2502.08788, 2311.17371, 2402.18272 | general reasoning benchmarks (no finance task in any); 2502.08788: five debate designs, nine benchmarks, four models, debate aligned at six calls | no debate design won more than 20% of 36 comparisons against one chain-of-thought call; worse still against self-consistency "when using a comparable number of LLM calls or tokens"; 2311.17371: debate does "not reliably outperform" self-consistency, though tuned versions did better; 2402.18272: one agent with a strong prompt about equals the best discussion; mixing different models was the one thing that helped | the case for testing one agent first. "At equal budget" is stated only for the self-consistency comparison; against a single call debate also used more. Not a finance result |
| Why multi-agent systems fail, 2503.13657 | seven open-source multi-agent systems on software and task benchmarks | "41% to 86.7% failure rate" | a council adds failure modes of its own (hand-offs, verification); hence fixed calls, typed outputs and "no decision" on a parse failure |
| Refusal removal: 2406.11717 (Table 3), 2512.13655 | (a) five model families with the refusal direction removed; (b) four removal tools, sixteen models of 7 to 14 billion parameters for compatibility, three benchmarked | (a) general benchmarks within 1.5 points, a truthfulness benchmark down 1.0 to 3.5 in every model; (b) arithmetic word problems from +1.51 to -18.81 points depending on tool and model | a modified checkpoint can lose accuracy silently and unevenly; none of these is the named model. **The first version said "across 16 small models"; three were benchmarked** |
| A finance test of a council against one agent at equal budget | | none found | this is what arm 3 against arm 2 would be the first small measurement of |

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
| Size | 763,205,315,794 parameters and 510 GB stored (hub API, fetched twice); context 1M tokens; created 2026-12-12, last changed 2026-12-14. "A mixture-of-experts with 8 to 16 billion active" came from the first fetch only | delegated, second fetch for the first sentence |
| Hardware the publisher recommends | nothing on the model card: no GPU count, no memory figure, no throughput; it carries serving snippets for two inference servers | second fetch: not on the page |
| Vendor API | id `deepseek-flash` is a moving alias that now serves this build; there is no dated id and no deprecation policy; earlier builds were replaced on 2026-10-17 and 2026-12-14 | delegated + second fetch |
| Vendor price per million tokens | $0.30 input, $0.006 cached input, $1.20 output at peak; half of that off-peak; peak is 01-04 and 06-10 UTC on weekdays, so the US session is off-peak | delegated + second fetch |
| Are reasoning tokens billed as output | not stated | not found |
| Structured output | tool calls yes; JSON object mode only, no schema mode; strict tool schemas are beta | delegated |
| Data terms | the privacy policy says inputs are used to "train and improve" models, with storage in China and opt-out by email; whether it covers API inputs is not stated | delegated |
| Hosts with a dated id | DeepInfra: $0.098 input / $0.003 cached / $0.294 output shown beside $0.20 / $0.006 / $0.60 and a "51% off" label (which pair is the lasting price is not stated), fp8, a "Zero retention" tag, no statement on training on inputs. OpenRouter: 40 endpoints at the second fetch (38 at the first), input $0.033 to $0.76 and output $0.10 to $3.04; quantization stated by 24 (fp8 16, fp4 5, mxfp4 3), unknown for 16; structured outputs listed by 37 | delegated, fetched twice |
| Modified ("abliterated") builds of this model | dozens of repositories (the count is not verified: the second fetch's listing was cut short), the earliest seen created 2026-12-14 12:56 UTC; the best documented removes a rank-2 refusal subspace in 40 layers and reports refusals falling from 99 to 3 per 100 prompts and a divergence of 0.052 on harmless prompts, with no capability benchmark; one other self-reports unchanged MMLU and GSM8K (first fetch only) | delegated, fetched twice |
| Does the vendor's API serve a modified build | no: its ids map to official builds only. Four small routers claim to host one; each claim is the router's own | delegated |
| Measured effect of the modification on quality, on OTHER models | general benchmarks within 1.5 points, a truthfulness benchmark down 1.0 to 3.5 in every model shown (2406.11717, Table 3); arithmetic word problems from +1.51 to -18.81 points on three benchmarked models of 7 to 14 billion parameters (2512.13655); calibration or hallucination: not measured anywhere found | read |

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
| This model on rented GPUs | not established per configuration | the stored weights are 510 GB; the arithmetic "7 to 8 GPUs of 80 GB, about $36.72 an hour at one provider's list price" is this note's own division of file size by card memory, not a tested configuration; quantised community builds of 114 to 236 GB (first fetch) could run on fewer GPUs with host-memory offload | the model card states no hardware and no throughput, and none was found elsewhere, so cost per decision on rented hardware is unknown, not merely high; file size alone does not settle it |
| This model through a host with a dated id | yes | see below | the only practical route |
| A small open model on the Mac (e.g. gpt-oss-20b: Apache-2.0, "run within 16GB of memory", function calling and structured outputs per its hub card; a training cutoff of 2024-06-01 was reported by the first fetch and is NOT on the hub card, so it must be confirmed at its source before any replay relies on it; Qwen3-30B-A3B 4-bit, 19 GB, first fetch) | yes, after installing a runtime and 14 to 19 GB of weights (the owner's permission) | $0 | not durable (the Mac sleeps): usable for replays, not for real-time decisions |

**Cost estimate (revised 2026-12-15 night for the payload of section 6.7; the first version's "$7 to $13" was for
five arms on two models at the vendor's own prices and is superseded).** Every token count here is an ESTIMATE
from the scaffold's prompts, to be replaced by counts measured in step 2. Assumptions, each one stated so it can be
changed: prompts and structured context of about 2,000 tokens in and 500 out for one agent, 9,900 in and 2,600 out
for the 7-call council; reasoning billed as output at about 1,500 tokens a call (billing of reasoning tokens is
not verified); filing text capped by the payload builder at 24,000 characters a filing and two filings an event,
about 12,000 tokens (a cut filing is recorded as a missing input); the council's catalyst role reads the filing
twice (blind round and challenge round). The share of events with any filing is taken from the filings test's
development period: 511 of 1,992 fades had an offering-type filing in the prior 30 days and 401 an 8-K or 6-K
since the previous close; the overlap was not counted, so the share is between 26% and 46%, and 46% is used.

| Per event, arms 2 and 3 on one model | One agent | Council |
|---|---|---|
| Tokens in / out, expected (46% of events carry filing text) | 7,500 / 2,000 | 20,900 / 13,100 |
| Tokens in / out, worst case (every event at the cap) | 14,000 / 2,000 | 33,900 / 13,100 |
| Dollars, expected, at $0.098 in / $0.294 out per million | $0.0013 | $0.0059 |
| Dollars, expected, at $0.20 / $0.60 | $0.0027 | $0.0120 |
| Dollars, worst case, at the dearest endpoint listed ($0.76 / $3.04) | $0.0167 | $0.0656 |

| The study: 300 events, arm 1 (no model) plus arms 2 and 3 | Tokens in / out | Dollars |
|---|---|---|
| Expected, at $0.098 / $0.294 | 8.5 million / 4.5 million | $2.17 |
| Expected, at $0.20 / $0.60 | same | $4.42 |
| Worst case payload, at $0.20 / $0.60 | 14.4 million / 4.5 million | $5.59 |
| Worst case payload, at the dearest endpoint listed | same | $24.69 |
| One agent only (no council arm), expected, at $0.20 / $0.60 | 2.2 million / 0.6 million | $0.81 |

So the estimate is **about $2 to $6 on a host priced at or below $0.20 / $0.60, with a hard ceiling of $25** that
also covers the dearest listed endpoint at the worst-case payload. The council is 78% of the tokens and about 82%
of the dollars: it is carried because the brief asked for the comparison, not because the estimate needs it. The
news-reading variant, if permitted, replaces filing text with a few headlines on most events and costs less than
this, not more. What the switched-off commentary cost in dollars was never measured, so no comparison is made.

Proposed ceilings, enforced before a call is made (`sgt.council.budget`, whose ceilings are parameters): one agent
1 call, 18,000 tokens, $0.02 an event; council 7 calls, 50,000 tokens, $0.10 an event; $1.00 and 600 calls a day;
$25 for the whole study. A call whose model has no price on record is not made. On the dearest endpoint a day of
15 or more events would reach the daily ceiling and stop: that is the ceiling working, and it is one more reason
to fix a host and its price in the registration.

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
the registered minute. (2) One agent, standard model. (3) The council, standard model. The study as proposed is
these three. Arms (4) and (5), one agent and the council on a modified model, are NOT part of it: they would be
added only if a modified checkpoint passes the provenance test of section 3 (same base, same quantization, same
prompt template verified token for token, a named publisher with an independent capability test) before the
registration is approved. As of 2026-12-15 none has been tested; that is a statement about testing, not about
whether one could pass.

**What each model arm is sent.** Only the payload of section 6.7, assembled at decision time and stored as sent.
Two versions of the study exist and the registration must name ONE before the first event:

| Version | The agent reads | Can run | What it tests |
|---|---|---|---|
| F: filings and context | SEC filing text behind the alert when there is one, the alert as observed, our own tested statistics and the rule's state | today | whether reading the filing adds to the rule. On the 54% to 74% of events with no filing the agent has no text and can differ from the rule only on context the rule already has |
| N: news | version F plus the headlines available at the alert | only with the vendor's written permission, or a news source whose terms allow it | the hypothesis section 1.6 argued for |

The two are different studies with different prior support and are never pooled. A change of version after the
first event is a new registration.

**What 300 events can show for version F.** The agent can disagree with the rule for a text reason only where
there is a filing: at most about 138 of 300 events. A mean difference of +1.0 point an event over all 300 then
needs about +2.2 points on each of those events (more if the share is the lower 26%: about +3.9). The rule form of
the same idea failed both gates of its registered test. So version F is likely to end "insufficient evidence",
and that should be weighed before spending 60 sessions on it.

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

**Secondary, fixed in advance, never promoted.** Architecture: council minus one agent (arm 3 minus 2). Modification, only if arms 4 and 5 were
registered: modified minus standard (4 minus 2, 5 minus 3). Calibration of the stated probabilities against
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
an open model with a cutoff of 2024-06-01 against training events from 2025-01; that cutoff is reported for one
candidate and still has to be confirmed at its source, section 3.1) has no memory of them, so a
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

| Step | What | Cost | State / needs |
|---|---|---|---|
| 0 | scaffold and this note | done | - |
| 1 | the evidence record: when each observation about an alert first appeared, with ids and digests (`sgt.evidence.collector`) | $0 | DONE and running since 2026-12-15 19:08 ET. It is provenance, not the agent's reading matter (section 6.7). Its first genuine captures and its regular-hours cost are still to be read |
| 1b | the permission question to the market-data vendor: may news headlines be sent to a hosted model, or to a model on our own machine, to evaluate it | $0 | the owner's message to send (which agreement governs the account is the owner's fact). Its answer chooses version N or F of section 6 |
| 2 | functional replay on fixtures and, if a local runtime is installed, a small open model on the Mac: validity rate of answers, seconds per decision, tokens per event MEASURED | $0 | the owner's permission to install a runtime and weights; the payload builder for the chosen version (a build step, not yet approved) |
| 3 | register section 6 (one version, arms 1 to 3, one host with a dated model id and a stated quantization and price) and run it | about $2 to $6, ceiling $25 (section 3.1) | the owner's approval of the spending, the host and its data terms; step 1b answered; step 2's measured token counts in place of the estimates |
| 4 | the endpoint's verdict, with the dependence check of section 6.6 reported before the result is read | - | - |
| 5 | only on a pass: a decision-path proposal (one gate, fail-closed behaviour chosen explicitly) | - | a separate decision |

**Blockers to registration, in order.** (1) Step 1b: unanswered, so the study's version is not known. (2) No
payload builder exists; the evidence record alone gives a model nothing to read. (3) Token counts are estimates.
(4) The host: a dated model id is offered by third-party hosts only, and their data terms have not been read
beyond a "Zero retention" tag on one page. None of these is a reason to change the recommendation; each is a reason
not to register yet.

## 8. Limits of this note

The model and hosting facts are a day old and the model is three days old: prices, hosts and derivatives will
move, and one host's price page showed a discount label whose duration is not stated. The papers were read from
their PDFs by text search for each cited claim and the passages around it, not cover to cover; "not found" means
not found by that search. Two of the papers leaned on most are preprints by overlapping authors. The hosting and
checkpoint pages were fetched by a research agent twice, not opened by the author. The vendor agreement was read
to page 9 of a longer document, and it is a reading of clauses, not legal advice. The token counts are estimates
until step 2 measures them. The evidence record had captured no genuine alert when this was written, so nothing is
yet known about its gaps under load. Nothing here shows that an agent adds value on our events; it shows where
that is cheapest to find out, what would count as an answer, and why the cheap version that can run today is the
less promising one.
