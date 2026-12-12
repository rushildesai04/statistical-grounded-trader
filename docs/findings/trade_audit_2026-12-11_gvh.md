# Decision-level audit of the GVH short of 2026-12-11, with the owner's corrections

Asked by the owner on 2026-12-11 (about 14:09 ET) and corrected by his review of the findings the same afternoon
(about 16:30 ET). Sources: the runner's trade row 936 and its decision lines, the alert events, the entry card as
texted, the consolidated tape and quotes, the settled record written at 20:40 ET, the forward record written at 21:05
ET and the execution-model ledger written at 21:25 ET. The trade ran on build `d762eae`. It is a paper short: no
order was sent, the borrow was never tested, and every exit price below is an estimate or a reconstruction by rule,
not an observed fill. It was the only short entered that day.

## 1. Short answers

- The path had four legs: an earlier spike and pullback, a second rise through the entry, a favorable decline of up
  to 14% below the entry, and a second rally. It was not a stock that simply rose throughout.
- The alert was factually accurate. Its usefulness as a short signal rested only on the rule's historical average.
  Nothing specific to this push supported a short over no trade, and the context shown on the card decided nothing.
- The news gate returned "no news found by our provider". GVH had a public release that morning; the provider's
  empty result does not establish that the stock had no news.
- During the decline a cover near $1.02 was displayed in size for most of half an hour. The LOCK-10 definition,
  unchanged, gives a signal on the consolidated tape and none on the feed the live system reads.
- No implementation defect was found. Nothing in the trading path was changed, and no rule is proposed.
- Whether there is a recurring selection or management weakness is not decided by this trade or by the five trades
  of the last two days. Each question already has a registered forward test, and each is judged there.

## 2. The trade in three records, one measure at a time

Alert "gaining momentum" posted 10:51:44 ET. Paper short reference $1.07 at 10:52:39 ET (a free-feed print 6 seconds
old). Estimated cover $1.105 at 11:52:40 ET by the 60-minute timer. Weight 1.25%.

Population in every line: this one trade. Notional $1,190.85 (the book's value when the trade was booked, $95,267.73,
times the weight). Each row is one record and one measure; no figure from one row is set beside a figure from
another as if they were the same thing.

| record | priced from | entry to exit | gross | cost | net | dollars |
|---|---|---|---|---|---|---|
| Live paper | free-feed prints at each decision | $1.07 to $1.105 | -3.27% | 0.73% modeled + 0.5% locate | -4.50% | -$53.65 |
| Execution model (21:25 ET ledger) | consolidated quote one second after each decision: sold at the bid, covered at the ask | $1.08 to $1.10 | -1.85% | the spread is inside the prices; + 0.5% locate | -2.35% | -$28.01 on the same notional (a model figure) |
| Settled replay (20:40 ET; the booked record) | consolidated minute candles: open of the 10:52 candle, last close of the hour | $1.045 to $1.1301 | -8.14% | 0.73% modeled + 0.5% locate | -9.38% | -$111.67 |

The booked figure is the settled one, and it is what the night's text carried (-$112). The forward record's row for
GVH is the same replay (entry $1.045, -8.14% gross, -9.38% net). The execution-model row carries two flags: `thin`
(the quote was smaller than the order, assumed filled in full) and `borrow_conflict` (shares listed on the
stock-loan list, not shortable at the paper broker). It is net of modeled spread and delay and the assumed locate;
it excludes listed fees, impact and depth effects; a quote-based price is not proof of a fill. After this trade the
registered short review counts 21 of 50 and the forward record 212 of 300.

The three records differ because they price the same decision from different data: the live paper record from
free-feed prints at the moment of the decision, the execution model from the consolidated quote one second after
each decision, and the settled replay from the consolidated minute candles (the open of the entry minute, and the
last close of the hour).

## 3. The path on the consolidated tape, by its legs

| leg | time (ET) | what happened |
|---|---|---|
| Before the alert | to 10:47 | Prior close $0.6999. An acquisition release at about 06:03. Pre-market high $0.9997. Open $0.8076, then $0.76 to $0.89 for an hour. First spike to $1.12 at 10:40, pullback to $0.89 by 10:45 to 10:47. |
| Rise | 10:48 to 10:59 | Second push; the alert near $1.03 to $1.04; $1.16 at the 10:52 close. The channel reported a halt at 10:53:11 (32 seconds after the entry) and the resumption at 10:58:11. High $1.20 at 10:59. |
| Favorable decline | 11:01 to 11:32 | Under the entry from 11:01. Low $0.92 at 11:18, 14.0% under the $1.07 reference. Then $0.97 to $1.05 until 11:32, on about 60,000 shares a minute after about 207,000 a minute during the fall. Of the hold's 56 minute candles, 30 closed under $1.07, 12 closed 5% or more under, and 1 closed 10% or more under. |
| Second rally | 11:33 to 11:52 | From 11:33 on about 334,000 shares a minute to $1.25 at 11:38, 16.8% against the reference. The $1.284 stop was not reached. $1.09 to $1.13 at the hour. |

## 4. Decision 1: the entry

**The alert's accuracy.** The alert said the stock was gaining momentum. It was: the stock went from $0.89 to $1.16
in six minutes and was halted 87 seconds after the alert.

**Its usefulness as a short signal.** The rule shorts every qualifying alert because, historically, the average
qualifying alert was followed by a lower price within the hour (the card: 57% of 1,074 past trades of this class,
+1.2% a trade). That average is the whole case for the short. The rule requires no evidence that this particular
move was ending, and none was read. A base-rate rule does not need such evidence to be profitable, but it also means
there was no trade-specific reason to prefer the short to abstaining.

**What was known at the entry and decided nothing.** Up about 48% on the day at the alert and 53% at the reference price, on the consolidated close; a new
session high inside the entry minute; 15 catalyst posts in the prior 24 hours quoting the acquisition release;
StockTwits 14 bullish and 0 bearish; a chart read of 3 of 6; 90,000 shares listed at 25% a year on the stock-loan
list; not shortable at the paper broker. The card labels the posts and the chart read "recorded, not a tested
filter".

**The news gate.** The gate asks the news provider for articles on the symbol since the prior weekday's 16:00 ET.
The provider returned none, and returns none for GVH from 2026-12-04 to the time of the audit; the gate re-run gives
the same answer. So the gate ran as registered, and the correct description of its result is "no news found by our
provider". The stock did have news: a press release on a wire the provider did not carry for this symbol. The
channel's own NEWS alert for GVH came at 10:52:48, nine seconds after the entry.

## 5. Decision 2: the decline

**What could be observed before the rebound.** The fall stopped at 11:18. Each later low was higher ($0.92, $0.97,
$0.98, $0.99) and volume fell to under a third of its level during the fall. The first sign of the rally was the
11:33 candle itself. Nothing measured before 11:33 separated "pause, then a rally" from "pause, then a further
fall", and no rule in the book acts on an open profit or on a stall.

**Executable profit after costs.** The consolidated ask was sampled at 22 instants; the entry is taken at the
decision's bid of $1.08; the locate charge is the flat 0.5%. These figures exclude listed fees, impact and depth
effects, and the borrow was never established, so execution feasibility is not established.

| time (ET) | ask and displayed size | net for the short at that ask | covers the ~1,100-share order |
|---|---|---|---|
| 11:03 to 11:17 | $1.02 to $1.04, 100 to 600 shares | +3.2% to +5.1% | no, at any single instant sampled |
| 11:19:00 | $0.98, 100 shares | +8.8% | no |
| 11:24:00 | $1.02, 2,000 shares | +5.1% | yes |
| 11:30:00 | $1.02, 20,900 shares | +5.1% (about +$60) | yes |
| 11:38:30 | $1.17 | a loss | |

The $0.92 low is a print, not a cover that was available to this order.

**LOCK-10 under its unchanged definition.** The function is the one the shadow runs (`sgt.fast.lock_shadow.row`);
its frozen check passed before the reading. The two tapes are different things and are kept apart:

| tape | what it is | LOCK-10 on GVH |
|---|---|---|
| Consolidated candles | A historical full-tape view. The live system receives it 15 minutes late, so this signal was not observable in time on the current feed. | Armed by the $0.92 low (arm level $0.95, 10% under the forward-record entry of $1.045). Signal at the 11:20 close of $1.03. Cover at the 11:21 open, $1.0298: +1.45% gross, +0.22% net, beside the 60-minute rule's -8.14% gross and -9.38% net. |
| Free feed | What the live system could observe. | Low $0.97; the arm level was never reached; no signal. Class "not seen". The free feed printed 49 of the 56 minutes and 0.56% of the hour's volume. |

At 11:21:01 the consolidated ask was $1.03 for 600 shares against an order of about 1,100. A signal found afterwards
on historical candles is not a demonstrated executable exit.

**This reading was an early inspection.** GVH is one of the 10 forward-record events of 2026-12-11, the first session
after the shadow's approval boundary. Its LOCK-10
outcome was read on 2026-12-11, before the registered reading at the 300-alert point, at the owner's request for
this audit. That is recorded beside the registration (`lock10_shadow_early_inspection_2026-12-11.md`). The frozen
definition keeps the event comparable with the others; it does not make the early inspection irrelevant.

## 6. The five trades on measured conditions

BIOA, YXT, APUS and TOPP are the four shorts of 2026-12-10 (`trade_audit_2026-12-10.md`).

| | BIOA | APUS | YXT | TOPP | GVH |
|---|---|---|---|---|---|
| Alert | momentum | new high | volume | new high | momentum |
| Up on the day at the alert | 20% | 31% | 29% | 134% | 48% |
| Best point for the short (consolidated low) | +2.0% | +6.3% | +19.7% | +19.4% | +14.0% |
| LOCK-10 armed on the consolidated tape | no | no | yes | yes | yes |
| Live paper gross | -13.4% | -5.7% | -20.0% | +12.7% | -3.3% |
| News gate | none found | none found | none found | none found | none found |
| Catalyst posts, 24 hours | 0 | 5 | 0 | 23 | 15 |
| Borrow fee a year (listed) | 0.5% | 525% | 56% | 484% | 25% |

By path, GVH measures with YXT (a favorable move of 10% or more, then a negative finish) and not with BIOA and APUS
(never 10% favorable). That is a description of five trades. Five trades can neither support nor reject a
condition, and a condition does not have to separate every loss from every gain to be useful: the test of a
condition is its incremental net outcome and risk on an appropriate sample.

## 7. A recurring weakness: the evidence for and against, and where each question is judged

### Selection

The candidate condition already has a written definition: among fades where the provider found no news, those with
three or more catalyst posts in the prior 24 hours earn less than those with none (amendment A2 of
`prereg_fade_x_2026-11-08.md`, registered 2026-11-09 before any catalyst data was recorded).

- For: GVH and APUS each had a public release the provider did not return, as did AMBR and BIAF on 2026-12-01.
- Against, as far as it goes: TOPP had the same condition with more posts and gained. One gain does not reject the
  condition.
- What earlier tests constrain. Skipping a fade when the channel later posts its own NEWS alert was tested once and
  failed as a gate (those fades made +3.27% a trade, 36 trades; `prereg_fade_channel_news_2026-11-20.md`, closed),
  so that form may not be re-tested under another name. The alert-time features model did not separate outcomes on
  1,333 trades (Brier 0.2478 against 0.2473); that covers the features it used, not every possible condition.
- Where it is judged. A2 is read once, with the primary question, at 300 or more live fades with catalyst data and
  at least 60 in each group, by its registered session bootstrap on net results. The groups hold 25 and 15 trades
  as of this audit (counts only; outcomes not read). It is not due, and this trade does not open it early.

### Management

- For: YXT and GVH each gave back a favorable move of more than 10%. In the LOCK-10 development table (2,345 events,
  2025-01 to 2026-06, already used) the signal came before a losing finish on 272 events, 11.6% of all events and
  26% of the 60-minute rule's losers, and was 16.8 points better on each.
- Against: the same signal came on 682 events that the 60-minute rule finished as gains (29.0% of all events) and
  was 8.7 points worse on each. Over all events LOCK-10 earned +0.40% net a trade against +0.97%; the paired
  difference a session was -3.82% [-6.57%, -1.07%], and in the held-out period -12.26% [-19.57%, -5.23%], with a
  somewhat lighter tail (1st-percentile trade -21.8% against -23.7%; `trade_audit_2026-12-10.md` section 6).
- Where it is judged. The LOCK-10 prospective shadow (`prereg_lock10_shadow_2026-12-10.md`) is the fair validation,
  with its endpoint and criteria unchanged. GVH is one of 10 events recorded on its first session and of about 98 it can collect. Because the signal on GVH
  existed only on the consolidated tape, the shadow's "free" classes and the consolidated-data access question bear
  on any use of it.

## 8. Live reference against the settled replay

The afternoon report said the gap between the two records showed "no systematic bias" because the live reference
was higher in as many trades as it was lower. Equal counts do not establish that. The paired differences are:

Population: the 60 settled shorts that have both records (23 sessions), GVH included. Measure: settled gross minus
live-reference gross, in points per trade.

| | points per trade |
|---|---|
| Mean | +0.10 |
| Median | +0.13 |
| Standard deviation | 5.91 |
| Mean absolute difference | 2.96 |
| Quartiles | -0.64 / +0.13 / +1.58 |
| Range | -25.90 to +23.24; 8 of 60 beyond 5 points |
| 95% interval for the mean, trades treated as independent | -1.43 to +1.63 |
| 95% interval for the mean, clustered by session | about -1.46 to +1.66 |
| Direction | settled lower in 25, higher in 35 |
| GVH | -4.87 |

The direction varies and the mean is small beside its uncertainty. The data do not show a bias, and they do not
exclude one of about 1.5 points a trade in either direction. On single trades the two records routinely differ by
several points (GVH by 4.9), so a single trade's live figure is a weak guide to its booked figure.

This is a description of the two records, not a study, and none is opened.

## 9. Checked for defects

- The entry was inside the registered minute on a free-feed print 6 seconds old; the consolidated tape shows 286
  prints between $1.07 and $1.09 in the same 8 seconds.
- The halt began after the entry; this is not the stale-print case. The exit was on time and inside the quote.
- The news gate reproduces its answer.
- No note, insight or review row describes the path wrongly.
- The card said "up 62% today" where the consolidated prior close gives 53%. The card's context comes from the free
  feed's snapshot, which the code documents as approximate. Verified: the free feed's 2026-12-10 close for GVH was $0.6601 (100 shares traded there that day), and $1.07 over $0.6601 is +62.1%. It is
  display context and gates nothing; it is an instance of the known one-exchange limit of the current feed.

## 10. What this audit does not establish

- That any cover price above was obtainable at the order's size, or that the short could have been borrowed.
- Anything about LOCK-10 going forward: one event, inspected early.
- That the provider's coverage gap is a cause of losses: that is the open A2 question.
- That the live reference and the settled replay agree on average within any tolerance tighter than the interval
  in section 8.

## 11. Revisions to the findings given in chat on 2026-12-11 (about 14:20 ET)

| afternoon statement | revision |
|---|---|
| The live-against-settled gap "is not a bias" (29 higher, 29 lower). | Withdrawn. Direction varies; the paired differences and their uncertainty are in section 8. |
| "No measured entry condition is common to the four losses and absent from the gain." | Not a rejection test. Section 6 is a description; section 7 states where each condition is judged. |
| The early look leaves "the reading at 300 unaffected". | Withdrawn. The inspection is recorded as an early inspection beside the registration. |
| News gate "none"; "no news". | "No news found by our provider"; the stock had a public release. |
| LOCK-10 "would have acted". | On the historical consolidated tape only. On the feed the live system reads it was "not seen". |
| GVH is "the first post-approval shadow event". | It is one of 10 events of the first post-approval session. |
| Live paper -$53.60. | -$53.65 (the cost carried to full precision). |
