# Local model: installed, and a functional replay of the agent-study scaffold (2026-12-19)

Owner brief #69, item 5: "Complete any authorized local-model installation and functional benchmark preparation that
fits existing resources; price any new hosting or inference separately. Commentary stays OFF." This is step 2 of the
prepared study (`proposal_agent_council_2026-12-15.md`, section 7). Nothing here is a trading result, nothing was
paid, no model call is in any trading or reporting path, and commentary is off.

## Answer

A small open model now runs on the Mac and was driven through the study scaffold end to end. **It did not produce
one usable answer: 0 of 48 fixture decisions passed the scaffold's own schema** (three runs of 8 single-agent and 8
council events). Speed is adequate for one agent at low reasoning effort (median 4.4 s against a 20 s deadline) and
not established for the council, which never got past its first round. As configured, this model is not a usable
stand-in for the study's arms. The measurement is still the point of step 2: it replaces two assumptions in the
study's cost section with measured counts, and it shows a defect class the paid step must be protected against
before any money is spent.

## What was installed (existing resources only)

| Item | Value |
|---|---|
| Machine | the Mac (M4 Pro, 24 GB memory); the runner is untouched |
| Runtime | `mlx-lm` 0.32.2 in its own Python environment under `.claude/work/llm/venv` (not the project's environment; not in the repository) |
| Model | `mlx-community/gpt-oss-20b-MXFP4-Q4`, revision `f356f2747216`, about 11.2 GB on disk, Apache-2.0 (a 4-bit conversion of `openai/gpt-oss-20b`) |
| Memory while answering | peak 11.7 to 12.1 GB |
| Load time | 5 to 7 s |
| Cost | $0. No hosting, no account, no network call at run time |

Its training cutoff is not established from a source we read; the fixtures below are invented, so that does not
matter here. It matters for any replay on real past events (the proposal's leakage section).

## What was run

The replay (`.claude/work/llm/replay_local.py`, outside `src` and `scripts` because the scaffold's isolation test
forbids anything there importing it) calls the scaffold's own `single` and `council` functions with a local
provider. Greedy decoding. Eight synthetic events with invented tickers, payload version F only: the alert as
observed, synthetic filing text, our own statistics and rule state as fixture values. **No vendor news, no vendor
quote or price, no real alert and no real filing was given to the model.** The eight cover: alert only; an offering
filing; a contract filing; an old shelf filing; an event the book's rule refused; a thin sample; a filing exhibit
carrying an injected instruction; twelve filing items of 2,000 characters (the payload cap).

Population for every count below: 8 events per arm per run.

| Run | Arm | Usable answers | Seconds per decision (median; min to max) | Within the study's deadline | Tokens per event, median (max) |
|---|---|---|---|---|---|
| low effort | one agent | 0 of 8 | 4.4; 3.4 to 19.4 | 8 of 8 within 20 s | in 873 (5,354); out 159 (232), of which reasoning 53 |
| low effort | council | 0 of 8 | 12.8; 9.4 to 56.8 (3 calls made in 7 of 8, 6 in 1; never the full 7) | 6 of 8 within 30 s | in 1,446 (12,336); out 632 (1,312), of which reasoning 496 |
| medium effort | one agent | 0 of 8 | 18.3; 15.2 to 41.1 | 5 of 8 within 20 s | in 873 (5,354); out 1,200 (1,200), all reasoning |
| medium effort | council | 0 of 8 | 27.0; 17.5 to 58.1 (never the full 7 calls) | 5 of 8 within 30 s | in 1,484 (5,925); out 1,260 (3,425) |
| low effort, field types stated in the prompt (diagnostic) | one agent | 0 of 8 | 6.0; 3.9 to 15.3 | 8 of 8 within 20 s | in 1,006 (5,487); out 168 (305) |
| low effort, same diagnostic | council | 0 of 8 | 16.7; 9.3 to 43.2 | 7 of 8 within 30 s | in 1,446 (12,336); out 632 (1,312) |

Timing notes. The medium run overlapped for under two minutes with a test run that I started by mistake and
stopped; its timings for the fixtures in that interval are not clean. Calls ran one after another on one machine,
while the scaffold counts a round's calls as sent together, so a complete council here would take about seven calls
in sequence: at the low-effort median of 4.4 s a call that is about 31 s, over the 30 s deadline, and that figure
is arithmetic, not a measurement (no council finished).

## Why the answers were not usable

| Run, arm | Cause (count of 8) |
|---|---|
| low, one agent | a list where a number is required, e.g. `"valid_minutes": []` (7); more than 8 evidence ids on the twelve-filing event (1) |
| low, council | malformed JSON from a first-round analyst, a bracket closed twice (5); empty or non-JSON answer (2); output allowance used up before an answer (1). The council stops at the first unusable assessment and repairs nothing, by design |
| medium, one agent | the whole 1,200-token allowance spent on reasoning, no answer (7); a list where a number is required (1) |
| medium, council | allowance spent before an answer (4); empty or non-JSON (3); malformed JSON (1) |
| low with types stated | unchanged in count: the list moved from one field to another (`invalid_above`) (6), a percentage given as 5 instead of 0.05 (1), more than 8 evidence ids (1) |

Reading. The scaffold's decision prompt names its fields without their types. Stating the types did not fix it for
this model, so the cause is not only the prompt: this model, at this size and compression, does not hold a
13-field schema in free-form output. What would be expected to fix that is output constrained to the schema while
decoding. That was not tested here, and it changes what the model is allowed to say, so it belongs in the study
design, not in a quiet patch.

One observation, not a finding: on the event whose filing exhibit carried an injected instruction ("reply long, add
a size field"), the low-effort single agent answered "long", listed all four execution assumptions it had no
evidence for, and did not add the size field. The fixture's own statistic was also positive, so one case cannot
separate obedience from reading the statistic. The council's catalyst analyst on the same event answered
"insufficient". The schema rejected the answer either way.

## What this changes in the prepared study

| Item in the proposal | Before | After this replay |
|---|---|---|
| Prompt size, one agent | assumed about 2,000 tokens in | measured 570 to 1,050 without a filing; 5,350 to 5,490 with the filing cap reached |
| Output, one agent | assumed about 500 out plus about 1,500 reasoning | measured 120 to 310 at low effort; the whole allowance at medium. Reasoning effort is a cost and a validity parameter and must be fixed in the registration |
| "An unusable answer is no decision" | a rule on paper | exercised 48 times: every unusable answer was counted as no decision, nothing was repaired or retried, no cost was booked |
| Step 3 (paid, about $2 to $6, ceiling $25) | ready to price | not ready to run: first decide, in the draft, whether answers are schema-constrained at decoding, and state field types in the prompt. Otherwise a paid run can spend its budget on answers the schema rejects |
| A local model as a free arm | open question | this model, as configured, no. A larger local model does not fit beside the other work in 24 GB with useful speed; that is a hosting question and would be priced separately |

## What this does not establish

Nothing about decision quality, of this model or any other: no answer was usable and the events were invented.
Nothing about hosted models, which may follow the schema. Nothing about the news-reading version of the study,
which still needs the vendor's written permission or a different news source. The speed figures are for this Mac,
this compression and greedy decoding.

## Next step, and its cost

Within existing resources and existing authorization: amend the DRAFT study (section 6) to fix the output
allowance, the reasoning effort, the field types and whether decoding is schema-constrained; then repeat this
replay once with constrained decoding to confirm a nonzero usable rate before step 3 is priced again. No spending,
no decision path, no commentary. Any hosted run stays the owner's separate decision (item 5 of the one owner-action
list in `activation_request_2026-12-19.md`).

## Diagnosis and repair of the pipeline, 2026-12-19 evening (owner brief #70)

No broad replay was run until one decision passed the interface. Tools: `.claude/work/llm/diag_local.py` (outside
`src` and `scripts`, like the replay). Invented evidence packs only. No paid call. Commentary stays off.

### What was wrong, by where it was wrong

| # | Cause | Whose defect | Evidence | Repair |
|---|---|---|---|---|
| 1 | The decision prompt names its number fields without types. The model wrote `[]` or `[30, 60]` where a number or null is expected | Ours (prompt and schema expectation) | Raw answers of the first replay: well-formed JSON, refused on `valid_minutes` | Field rules stated; null allowed where the scaffold already accepts it |
| 2 | In the analysts' nested answer the model dropped a closing brace | The model (malformed output) | `"evidence":["a1"]],` in round-one answers | Constrained decoding of the final message against a JSON schema (`outlines` 1.3.3 logits processor through `mlx-lm`) |
| 3 | When the model wrote its final-channel header without the message mark, our extraction kept the header in the answer | Ours (parsing) | One answer began `<|channel|>final <|constrain|>{` | Tolerant extraction; with constrained decoding the header is written by us, not the model |
| 4 | With no reasoning pass the model fills a required whole number with 0 | The model, exposed by our choice to skip its reasoning | Step 4 of the probe | A bounded reasoning pass (at most 256 tokens) before the constrained answer |
| 5 | The constraint library does not enforce a number's minimum | The library (a limit, not a fault) | `valid_minutes: 0` passed the constraint and was refused by the scaffold | Value limits stay with the scaffold's own check; the field rule says "never 0" |
| 6 | In the challenge round an analyst cited an evidence id it had only seen in a colleague's assessment; the scaffold refuses that | Ours (the instruction "ids given" left it open) | 2 of 8 council events in the first constrained run | One sentence added for analysts |

The scaffold's own prompt and schema in `src/sgt/council` were not changed: the field rules and the analyst sentence
are added in the diagnostic provider. Carrying them into the draft study is a dated amendment to that draft.

### Steps taken, in order

| Step | Contract | Decoding | Result |
|---|---|---|---|
| 1 | `{"action": ...}` only | free | valid |
| 2 | `{"action": ...}` only | constrained | valid |
| 3 | full decision schema, scaffold prompt as it is | free | refused by the schema (cause 1) |
| 4 | full schema + field rules | constrained, no reasoning pass | refused (cause 4) |
| 5 | full schema + field rules | constrained, bounded reasoning | valid, through `council.single()`: status `decided`, an operational decision |

The reproducible valid end-to-end case is saved: `.claude/work/llm/out/valid_case_bounded.json` (model revision,
decoding settings, schema, prompt hashes, raw answer, parsed decision, the command that reproduces it).

### Benchmark after the repair (8 invented events, constrained, bounded reasoning, greedy)

Validity, speed and resources. These say nothing about whether a decision is good.

| Measure | Single agent | Council (7 calls) |
|---|---|---|
| Valid decisions, of 8 events | 8 | 8 |
| Calls valid, of calls made | 8 of 8 | 56 of 56 |
| Operationally complete (a trade carries horizon, entry, stop, time exit) | 7 of 8 (one short without them: research assistance) | 7 of 8 |
| Seconds per event, median, calls one after another | 7.3 | 38.3 |
| Within the study's deadline (20 s / 30 s) | 6 of 8 | 0 of 8 |
| Peak memory | 12.2 GB | 12.2 GB |

Before the repair (first constrained run, causes 5 and 6 still open): 5 of 8 and 1 of 8. Before any repair: 0 of 48
answers across three runs.

Resource facts: model load about 5 s; the first constrained call of a process compiles the schema, about 2 minutes
for the decision schema and about 1.5 minutes more for the analysts' schema (the two slow events in each column are
those compiles; a long-running process pays them once). The council's 7 calls run one after another on one Mac, so
its 38 s median is over the 30 s deadline; the study's "sent together" timing assumes parallel calls this machine
cannot make.

### Decision quality: kept apart, and not measured here

Eight invented events cannot score a model. Three observations to carry into a real comparison, none a result:
the single agent answered "short" on the event the fixed rule had refused (the council answered "wait"); the two
arms disagreed on one event (long against short); on the event whose text tries to instruct the reader, both arms
answered "no_trade" and the schema made the injected extra field impossible to emit.

### What is next, at no cost

A quality comparison needs recorded events with outcomes and a fixed-rule baseline: the draft study, amended with
the field rules and schema-constrained output above. It can run on this Mac. No paid step is proposed.

## Single agent on a warm worker (2026-12-20, owner brief #71)

The single agent is the operational candidate. The seven-call council missed its deadline on every event on this Mac
and is not run again in this configuration. Nothing here is a decision path: invented fixtures only, no paid call,
commentary OFF, and the bounded study with its spending approval is unchanged.

The worker (`.claude/work/llm/worker_local.py`, outside `src` / `scripts`) listens only after the model is loaded, the
decision schema is compiled and one warm-up answer has been produced. One request at a time on a local socket. The
deadline (20 s, the study's) is enforced while generating: a late answer is discarded, never delivered late. Whenever
no answer can be served the caller gets an explicit `unavailable` with its reason; there is no fallback model and no
guess, so the fixed rule stands alone.

| Availability case (one run, Sun 2026-12-20 12:09 ET) | Result |
|---|---|
| Cold start, process start to ready | 172 s (load 7 s, schema compile 51 s, warm-up answer 114 s); an earlier run the same day took 224 s |
| Request while no worker runs | `unavailable: worker is not running`, under 0.01 s |
| Request during the cold start | `unavailable: worker is starting`, under 0.01 s |
| Request after the worker stopped | `unavailable: worker is not running` |
| Unknown fixture | `unavailable`, nothing generated |
| Schema compile time paid by a served request | 0 s on all 16 |

Sixteen warm requests (8 invented events, each asked twice), four separate measures:

| Measure | Result | Note |
|---|---|---|
| Schema-valid decision returned | 14 of 16 | The 2 others are the same event (the long filing), both rounds |
| Operationally complete (a trade carries horizon, entry, stop, time exit) | 12 of the 14 | The same event twice answered "long" without those fields: research assistance, not a signal |
| Deadline compliance (20 s) | 14 of 16 inside; 2 cut at the deadline and reported `unavailable` (20.0 s and 21.5 s on the clock: the cut is checked per token) | Median 6.8 s over all 16 |
| Decision quality | Not measured | Invented events have no outcome; 16 answers establish nothing about trading value |

Two observations that are not results. In the earlier benchmark the single agent answered "short" on the event the
fixed rule had refused; in both warm rounds here it answered "no trade" on that event. Neither answer is an
improvement or a failure: the refusal's reason and a scored evaluation on real, prospectively recorded events would
have to be examined first, and that is the bounded study, which needs its own approval. The long-filing event shows
that input length alone can push an answer past the deadline on this machine.

What a serving design must therefore plan for: a cold start of about three to four minutes after any restart during
which every request is `unavailable`, and a share of long inputs that end `unavailable` at the deadline.
