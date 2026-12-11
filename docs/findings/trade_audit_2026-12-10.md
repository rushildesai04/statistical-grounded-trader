# Decision-level audit of the four shorts of 2026-12-10 (BIOA, YXT, APUS, TOPP)

Asked by the owner on 2026-12-10 (evening) and tightened by his review of the preliminary findings the same night.
Sources: the runner's trade rows 898, 907, 909, 911 and their decision lines, the alert events, the entry cards as
texted, the consolidated tape and quotes, the settled record written at 20:40 ET and the execution-model ledger
written at 21:25 ET. The trades ran on build `73f610d`. All four are paper shorts: no order was sent, and every exit
price below is an estimate or a reconstruction by rule, not an observed fill.

## 1. Short answers

- The owner recalled losses in BIOA, YXT and APUS. The records agree on symbols and direction. The fourth trade was
  TOPP, a gain.
- Every entry was made by the same base-rate rule: a qualifying alert, inside the hours and price band, with listed
  shares, beta under 3, no company news in the news feed, no alert in the prior 7 days, first event of the day. No
  evidence about that particular move was required or read. The indicators shown on the trade card did not decide
  anything, and the card says so.
- That sentence describes the rule. It does not establish why the rule's forward results are below its tested
  results; a base-rate strategy does not need an individual reversal prediction to be profitable. What is
  established is narrower: the tested average is not being reproduced forward so far, and the reason is not known
  (section 7).
- No engineering or rule-enforcement defect was found. Nothing was changed in the trading path.
- The three losses do not share one path: BIOA and APUS kept rising; YXT fell almost 20%, held most of that for about
  35 minutes, then rose through the stop in four minutes.

## 2. The day in three records, one measure at a time

The preliminary report set a dollar total from one record beside a points total from another. They are separated
here. Population in every line: the same four trades. "Cost" is the modeled round-trip cost of the forward record
(0.73% to 0.77% here) plus the flat 0.5% locate charge. Dollars are the book's own: its value when the trade was
booked, times the 1.25% weight, times the net result.

### 2a. Live paper record (what was texted during the day)

Entry: the first free-feed print inside the registered entry minute. Exit: the free feed's last round-lot print when
the timer or stop was decided. One exchange; not executable prices.

| | entry reference | estimated cover | gross | cost | net | dollars on notional |
|---|---|---|---|---|---|---|
| BIOA | $6.345 at 09:39:44 | $7.195 at 10:39:53 (print 55 s old) | -13.40% | 1.27% | -14.67% | -$175.31 on $1,195.30 |
| YXT | $1.16 at 11:25:47 | $1.38 at 12:25:57, restated to the stop $1.392 at 12:39:28 | -20.00% | 1.23% | -21.23% | -$253.37 on $1,193.26 |
| APUS | $4.41 at 13:14:20 | $4.66 at 14:14:22 | -5.67% | 1.23% | -6.90% | -$82.15 on $1,190.09 |
| TOPP | $1.03 at 14:49:05 | $0.8997 at 15:49:12 | +12.65% | 1.23% | +11.42% | +$135.75 on $1,189.02 |
| sum | | | -26.42 points | | -31.35 points | -$375.08 |

The preliminary "-$376" was this record with a rounded notional; the exact figure is -$375.08.

### 2b. Settled record (what the book booked at 20:40 ET)

The registered rule replayed on the consolidated 1-minute candles: entry at the open of the first candle at or after
the alert plus 10 seconds, 20% stop checked inside each candle, otherwise the last close inside 60 minutes.

| | entry | cover | gross | cost | net | booked dollars |
|---|---|---|---|---|---|---|
| BIOA | $6.45 (09:39 candle open) | $7.25 (hour's last close) | -12.40% | 1.27% | -13.67% | -$163.44 |
| YXT | $1.1499 (11:25 open) | $1.37988 (the stop level) | -20.00% | 1.23% | -21.23% | -$253.37 |
| APUS | $4.37 (13:14 open) | $4.63 | -5.95% | 1.23% | -7.18% | -$85.49 |
| TOPP | $1.0352 (14:49 open) | $0.8953 | +13.51% | 1.23% | +12.28% | +$146.02 |
| sum | | | -24.84 points | | -29.81 points | -$356.28 |

The "-24.8 points" of the preliminary report was the GROSS column of this record. On the same record the day is
-29.81 points net and -$356.28 booked. The live record and the settled record differ by $18.80 for the day: three
entries and three exits are a few cents apart between the one-exchange print and the consolidated candle (BIOA
+$11.87, APUS -$3.34, TOPP +$10.27 for the settled record); YXT is identical because both book the stop.

### 2c. Execution model (consolidated quotes, 21:25 ET)

The same four decisions priced from the consolidated quote one second after each decision: the short is sold at the
bid and covered at the ask, the stop is 20% above the model's own entry, and 0.5% is charged for the locate. A model
on real quotes, not fills; it excludes listed fees, impact and depth; a quote is not proof of a fill.

| | model entry (bid) | model cover (ask) | gross | locate | net | on the same notional | flags |
|---|---|---|---|---|---|---|---|
| BIOA | $6.32 at 09:39:45 | $7.29 at 10:39:46, timer | -15.35% | 0.5% | -15.85% | -$189.43 | none |
| YXT | $1.20 at 11:25:48 | $1.38 at 12:25:49, timer (no stop) | -15.00% | 0.5% | -15.50% | -$184.96 | borrow conflict |
| APUS | $4.30 at 13:14:21 | $4.70 at 14:14:22, timer | -9.30% | 0.5% | -9.80% | -$116.66 | thin, borrow conflict |
| TOPP | $1.03 at 14:49:06 | $0.8933 at 15:49:07, timer | +13.27% | 0.5% | +12.77% | +$151.86 | thin, borrow conflict |
| sum | | | -26.38 points | | -28.38 points | -$339.19 (a model figure; nothing is booked from it) | |

Differences between the records, each with its cause:

- BIOA: the model sells at the bid ($6.32) where the live reference was a print at $6.345 and the settled record the
  candle open $6.45, and it covers at the ask ($7.29) where the others use a last print ($7.195) or a close ($7.25).
  The spread on both sides is the whole difference: -15.85% against -13.67% settled.
- YXT: the three records disagree on whether this trade was stopped. The stop is 20% above each record's own entry:
  $1.392 on the live reference $1.16, $1.37988 on the settled entry $1.1499 (the open of the 11:25 candle, 48
  seconds before the bot's decision), and $1.44 on the model's entry $1.20 (the bid one second after the decision).
  The consolidated high was $1.4297, so any entry at or under about $1.19 is stopped and any entry above it is not.
  The live and settled records book the stop (-20.0% gross); the model holds to the timer and covers at the ask
  $1.38 (-15.0% gross). The nightly decision-time replay (first consolidated minute after the decision, $1.17) is
  also a stop. The result of this trade therefore turns on three cents of entry price in a stock quoted $1.19 /
  $1.20. None of the figures is a fill.
- APUS: the bid one second after the decision was $4.30; the live reference $4.41 was above the ask. Cover at the ask
  $4.70 against $4.66 / $4.63. Net -9.80% against -7.18% settled. Displayed size was under the order (flag "thin").
- TOPP: entry equal ($1.03); cover at the ask $0.8933 against $0.8997 / $0.8953. Net +12.77% against +12.28%
  settled: the model charges the spread through its prices and 0.5% for the locate, the settled record subtracts a
  modeled 1.23%.
- Day: live paper -$375.08, settled and booked -$356.28, execution model -$339.19 on the same notionals. The order
  is not "better execution": it comes from YXT's stop being conditional on the entry price.

Three of the four carry the borrow-conflict flag (the stock-loan list showed shares; the paper broker marked the
stock not shortable). For those the wording is "execution feasibility not established". All four enter the
registered short review, which stands at 20 of 50 counted trades after this session (early look at 25).

The every-alert forward record scored 8 events on this session: the four above, plus CNEY, YSXT and JUNS (the live
book skipped them: no free-feed print inside five minutes, or halted) and JZ (filtered by the 7-day repeat rule).
Their settled nets were -25.9%, -21.8%, -21.2% and +0.8%; the record's day averaged -12.2% net over the 8, and it
now holds 202 trades. The live book's four are a subset of that day, not the whole of it.

### 2d. The exploratory exit comparison, on one basis

The preliminary report also applied exits that were tested and not adopted in November to these four trades. Same
basis as 2b (registered entry, consolidated candles), gross, same four trades:

| | 60-minute rule | LOCK-10 |
|---|---|---|
| BIOA | $7.25 at the hour, -12.40% | the same (never armed) |
| YXT | stop $1.37988 in minute 59, -20.00% | signal, cover $1.0695 in minute 20, +6.99% |
| APUS | $4.63 at the hour, -5.95% | the same (never armed) |
| TOPP | $0.8953 at the hour, +13.51% | signal, cover $0.9160 in minute 56, +11.51% |
| sum, gross | -24.84 points | +0.15 points |
| sum, net of the same 4.97 points of cost | -29.81 points | -4.82 points |

The whole 24.99-point difference is one trade: YXT +26.99, TOPP -2.00, the other two unchanged. On the same basis
the other exits gave, gross: LOCK-5 -9.6 (it would have cut TOPP from +13.5% to +1.5%), LOCK-15 +2.1, CUT-20 -16.6,
CUT-30 -14.4, CUT-30-5 -18.7, X-TRAIL -7.7, X-VWAP +0.3, X-EMA +4.2. The covers are consolidated candle prices read
after the close; the free feed printed 28 of YXT's 61 minute candles, so whether the live data would have shown
that signal in time is not known from this.

This is four trades of one day. It is exploratory, it is not part of any evaluation, and it is excluded from the
LOCK-10 shadow's record (section 8).

## 3. Each trade

Common to all four: paper short, weight 1.25% of the book (5% base x 0.25, the drift guard's scale since 12-08),
about $1,190 intended, stop 20% above the entry reference, 60-minute timer, no profit target.

### BIOA (#898), loss

- Alert: "gaining momentum", posted 09:38:00 ET, received 5.8 s later. The stock was up 19.8% on the day (prior
  close $5.35). The channel's own follow-up at 09:39:02 said no news.
- Entry: reference $6.345 at 09:39:44 from a free-feed print at 09:39:39. Consolidated quote at that moment
  $6.32 x 200 / $6.45 x 100; intended about 188 shares. Entry was on time and inside the registered minute.
- Path: it rose through the hour. 4 of 60 minutes closed below the entry; the best point was +2.0% for the short; the
  high was $7.41 (16.8% against). The stop ($7.614) was never reached on either tape.
- Exit: timer at 10:39:53, reference $7.195 (a print 55 s old; consolidated quote $7.21 / $7.29).
- What failed: the fade did not develop at all. The alert was accurate; the stock kept doing what the alert said.
- Late exit? No. The exit followed the rule on time. The rule has no action for a steady rise that stays under 20%,
  so the loss is the loss the rule allows; none was added by detection. An executable round trip would have been
  worse than the reference (sell at the bid $6.32, buy at the ask $7.29).
- Borrow: 350,000 shares listed at 0.48% a year; easy to borrow at the paper broker. The only one of the four.
- Long book: the long setup fired on BIOA at 09:50 (entry about $6.58, target $7.08) and was blocked by the owner's
  rule of 11-20 (no long while our short on the stock is open). The target was later reached. Recorded as an
  observation; one case each way that day (see TOPP).

### YXT (#907), loss

- Alert: "gaining volume", posted 11:24:45, received 1.0 s later, up 28.9% on the day (prior close $0.8766).
  Follow-up at 11:25:48 said no news.
- Entry: reference $1.16 at 11:25:47 from a free-feed print, while the consolidated quote was $1.19 x 1,000 /
  $1.20 x 100: the reference was 2.5% under the bid. Intended about 1,030 shares.
- Path: up to $1.33 first, then down to $0.931 at 11:41 (19.7% in favour), then between about $1.06 and $1.16 for
  roughly 35 minutes (24 minutes closed 5% or more under the entry). From 12:20 to 12:24 it rose to $1.4297. The
  consolidated tape crossed the stop ($1.392) in the 12:23 candle (high $1.40). The free feed printed 28 of the
  hour's 61 minute candles and its high was $1.39: it never showed the crossing.
- Exit: the timer at 12:25:57 at $1.38; the consolidated-tape check at 12:39:28 restated it to the stop, $1.392.
  This late booking is an accounting assumption (decision F1), not a protective execution. The crossing came three
  minutes before the timer, so no loss was added by late detection in the booked figure; what a real stop order
  would have paid in a four-minute spike is unknown.
- Was profit available? The decline was real and after the entry. Whether it was executable profit is not
  established: the low is one print, the reference entry was below the bid, and the listing showed 90,000 shares at
  a 56% yearly fee with the stock not shortable at the paper broker. The lowest print is not a missed exit.
- What the system knew as the decline stalled: the free feed's prints. No existing rule acts on an open profit or
  on a stall; the book has a stop and a timer only. So no earlier action was required by an existing rule.

### APUS (#909), loss

- Alert: "new high", posted 13:13:36, received 4.0 s later, up 31.4% on the day (prior close $3.15), a break of the
  day's high ($4.19). No halt: the consolidated tape has no 5-minute gap in regular hours.
- Context that existed and did not decide: the channel posted a news-type alert for APUS at 06:11:53 before the open
  (outside the book's hours, so filtered), and the card showed "5 catalyst posts in 24h" (a partnership release).
  The no-news gate is defined on the news feed's own-company items since the prior 16:00 ET; that lookup returned
  none, so the gate passed as registered. Pre-market volume was 3.35 million shares.
- Entry: reference $4.41 at 13:14:20 from a free-feed print, while the consolidated quote was $4.36 x 100 /
  $4.38 x 400: the reference was above the ask. Intended about 271 shares against 100 displayed at the bid.
- Path: low $4.13 (6.3% in favour); 33 of 60 minutes closed under the entry, none by 5% or more; high $4.72.
- Exit: timer at 14:14:22, $4.66.
- Same mechanism as BIOA? Partly. Both continued upward and neither reached the stop. They differ in what was
  visible beforehand: APUS had a public catalyst that the gate's definition does not read; BIOA had none. TOPP had
  more catalyst posts than APUS and fell (below), so the catalyst flag does not separate that day's results.
- Borrow: 9,000 shares listed at 525% a year; not shortable at the paper broker.

### TOPP (#911), gain

- Alert: "new high", posted 14:48:29, received 1.0 s later, up 134% on the day (prior close $0.4288) on about 100
  million shares. Two earlier alerts that day were filtered because the price was under $1.
- Entry: reference $1.03 at 14:49:05, equal to the consolidated bid ($1.03 x 500 / $1.04 x 15,000). Intended about
  1,160 shares against 500 displayed.
- Path: down from the entry minute; 59 of 60 minutes closed under the entry; low $0.83 (19.4% in favour).
- Exit: timer at 15:49:12, $0.8997.
- Why it was entered: exactly as the three losses. The card showed 23 catalyst posts and a same-day 8-K, and the
  chart read favoured the short on 1 of 6 readings, the lowest of the four. The winner had the least support from
  the displayed context.
- Borrow: 30,000 shares listed at 484% a year; not shortable at the paper broker. Long book: a long setup at 15:41
  was blocked by the same 11-20 rule and would have stopped out.

## 4. What caused entry (the six questions, all four trades)

1. Was the alert merely reporting rising volume or a new high? Yes. All four alerts described the tape correctly.
2. What supported short over long or no trade? Only the rule's historical average on alerts of these types. Nothing
   specific to the trade.
3. Was reversal evidence required? No. The entry trigger is the first free-feed print inside the registered minute.
4. Which displayed indicators influenced the decision? None. Social counts, filings, the chart read and the
   "confidence" figure are written at context time and shown on the card labelled "not a tested filter"; the code
   assigns them and gates on none of them (`sgt/fast/fade.py`, the context block). The chart read favoured the
   short on 2 of 6 readings for the three losses and 1 of 6 for the gain.
5. Was the explanation recorded before entry? The context was read 9 to 90 seconds before the entry and texted at
   the entry. It was a description, not a selection.
6. Did eligibility and execution match the historical claim? The gates did. The execution conditions did not: the
   tested figures are a candle replay with a modeled cost; they do not check that shares could be borrowed or that
   the size was displayed. Three of the four were not shortable at the paper broker; two entries referenced a price
   outside the consolidated quote.

Rejected alternatives that day: 28 alert rows reached the short book; 21 were filtered (hours, price under $1, news,
the 7-day repeat rule), 3 were skipped (no print inside five minutes, or halted), 4 traded.

## 5. Classification

| class | finding |
|---|---|
| Incorrect alert detection | None. |
| Accurate alert, directional reading not supported by trade-specific evidence | All four, the gain included. This is how the rule is built. |
| Incorrect setup qualification | None under the registered definitions. APUS's catalyst is outside the gate's definition of news. |
| Poor or delayed entry | Timing was inside the registered minute on all four. The reference price was outside the consolidated quote for YXT (under the bid) and APUS (above the ask). |
| Failed management or exit logic | The rule was followed. It has no action for a steady rise under the stop (BIOA, APUS) or for a gain that stalls (YXT); whether it should is a research question, not a defect. |
| Data or implementation defect | None found. The free feed did not show YXT's stop crossing; that is the known one-exchange limit, already covered by the consolidated-tape check. |
| Execution constraint | Borrow: three of four hard to borrow and not shortable at the paper broker. Depth: displayed bid under the order for APUS and TOPP. |
| Unresolved strategy uncertainty | Whether the tested average holds forward (section 7). |

## 6. Earlier research on the two questions, with net result, uncertainty and risk

Each was registered and run once. The exit and entry-timing studies used the 2,345 paired training events (2025-01
to 2026-06) against the same 60-minute rule (+0.97% net a trade, 1st-percentile trade -23.7%, 25% of trades ended
on the stop) and were read once on the 764 held-out events (rule +1.12%); the last two rows name their own
populations. "Paired" is the difference of total net per session, variant minus rule, with
the registered one-sided bootstrap bounds on each side.

| idea | net a trade, training | paired a session [bounds] | tail and stops | held-out | what it supports |
|---|---|---|---|---|---|
| Cover on a 5% bounce after a 5% gain, 120 min (X-TRAIL) | -0.18% | -7.66% [-11.54%, -3.79%] | 1st pct -21.8%; stops 13% | -0.50%; -14.56% [-24.59%, -5.07%] | lower net in both periods; lighter tail |
| LOCK-5 | -0.21% | -7.81% [-11.51%, -4.08%] | -21.8%; 12% | -0.57%; -15.25% [-24.60%, -6.13%] | lower net in both; lighter tail |
| LOCK-10 | +0.40% | -3.82% [-6.57%, -1.07%] | -21.8%; 17% | -0.24%; -12.26% [-19.57%, -5.23%] | lower net in both; somewhat lighter tail |
| LOCK-15 | +0.47% | -3.33% [-5.43%, -1.40%] | -21.8%; 21% | +0.32%; -7.21% [-12.95%, -1.81%] | lower net in both |
| Cut at 20 min if not in profit (CUT-20) | +0.91% | -0.39% [-1.96%, +1.15%] | -22.8%; 19% | +1.00%; -1.13% [-4.66%, +2.19%] | no difference shown either way |
| CUT-30 | +0.86% | -0.78% [-1.90%, +0.30%] | -23.2%; 22% | +0.97%; -1.36% [-3.79%, +0.91%] | no difference shown either way |
| CUT-30 only if 5% against (CUT-30-5) | +0.90% | -0.47% [-1.30%, +0.34%] | -23.2%; 23% | +0.96%; -1.43% [-3.40%, +0.48%] | no difference shown either way |
| Cover on a close back above VWAP (X-VWAP) | +0.52% | -2.99% [-6.18%, +0.12%] | -21.8%; 17% | +0.22%; -8.10% [-15.03%, -1.17%] | not separable in training; lower in held-out |
| Cover on EMA 9 over 21 (X-EMA) | +0.68% | -1.97% [-4.08%, +0.09%] | -23.8%; 21% | +0.99%; -1.17% [-5.05%, +2.84%] | not separable in either period |
| Cover when a pullback fails (X-FAILPB) | +0.87% | -0.71% (lower bound -2.51%; upper not stored) | -21.8% | +0.07%; -9.47% (lower -15.81%) | not separable in training; lower in held-out |
| Wait for a breakdown and a failed bounce before shorting (E-CONFIRM) | -0.08% on the 93% it traded | -6.92% (lower -10.24%; upper not stored) | -21.8% | +0.24%; -8.11% (lower -16.85%) | lower net in both periods |
| Skip a stock alerted before the open (rule W) | live rule set, 977 trades: fresh +2.81%, alerted earlier +1.63% | difference 1.18 points, p 0.24 | not measured | not scored | direction as guessed; not separable from chance; the skipped group was profitable in training |
| A per-trade score from alert-time features | 1,333 out-of-sample trades | Brier 0.2478 against 0.2473 for the base rate | not applicable | not applicable | price, run-up, distance off the high, relative volume, time and alert type did not separate winners |

What this table supports and what it does not:

- The profit-locking exits earned less than holding in two separate periods, with intervals that exclude zero, while
  ending fewer trades on the stop. "They cut winners" is one part of why; the finding is the net comparison.
- The time cuts and the EMA exit were not shown to help and not shown to hurt. They did not pass a gate that asked
  for a demonstrated improvement. That is different from being shown harmful.
- Forward, for the exits that already run as nightly shadows on every forward event (194 through 12-09, not
  executed trades): holding +0.57% a trade, X-TRAIL +0.22%, X-VWAP -0.43%, X-EMA +0.08%. Descriptive only; none of
  these has reached its decision point of 300, and LOCK-10 was not among them before 2026-12-10.
- None of this is universal. Every result is for this alert source, these entries, a candle replay, and the 2025-01
  to 2026-10 period. Features that were not available then (stock-loan fee at the alert, float, short interest, the
  news text, quote imbalance) were not tested, and the forward mix of alerts differs from the development mix
  (`alert_path_diagnosis_2026-12-09.md`).
- Applicability to the owner's two questions: the entry-selection slot is covered for the inputs the system has at
  the alert, and the "stalled favourable move" slot is covered by the lock, trail and failed-pullback exits. A new
  development test of either with the same inputs would be a rejected idea under a new name. That is why no new
  development hypothesis is registered, and why the one new record is prospective (section 8).

## 7. What is and is not concluded

Supported by the records:

- All four entries came from the base-rate rule with no trade-specific evidence. This is a description of the rule.
- The alerts were accurate; the entries were on time; the exits followed the rule; no defect was found.
- Two of four reference entries were outside the consolidated quote, and three of four trades had no demonstrated
  borrow. For those trades the modeled result is not executable as modeled.
- The forward record is below the tested figures so far: 194 forward trades through 12-09, 50.5% won, +0.57% net a
  trade, against +0.97% in development (the registered diagnostic of 12-09 put its first 184 at +0.24%
  [-2.48%, +2.97%]: the interval includes both zero and the development figure). The live paper record is 55 trades
  at -0.8%. The drift guard has held the size at a quarter since 12-08.

Not concluded:

- That the absence of a per-trade exhaustion signal is the cause of the forward shortfall. A base-rate strategy can
  be profitable without individual predictions; the shortfall could equally come from a changed mix of alerts,
  from costs and executability, or from sampling. The registered decision points exist to tell these apart.
- That one day's three losses in four trades are improbable or probable. The preliminary report's "about a 30%
  event" is withdrawn: it assumed independent trades and a stable win probability, and neither holds for four
  same-day shorts in small stocks under a win rate that is itself drifting.
- That these four trades show a recurring predictive failure. That needs the forward sample, not one day.
- That any earlier-tested idea is disproven in general (section 6).

Shared mechanism, as far as the evidence goes: the three losses share the entry rule and nothing else demonstrated.
BIOA and APUS are continuation after an accurate momentum alert; YXT is a reversal after a real decline. The gain
came from the same rule with the weakest displayed context.

## 8. What was fixed, and the one record that was added

Nothing was fixed in the trading path, because no defect was demonstrated.

On the owner's decision D9-A (2026-12-10 20:08:39 ET) one prospective diagnostic shadow was registered and built:
LOCK-10, unchanged, beside the 60-minute rule on the forward record's events posted after the approval; counts only
until the forward record reaches 300 trades; paired on identical opportunities; the consolidated-candle reading kept
apart from what the free feed could have shown. Registration: `prereg_lock10_shadow_2026-12-10.md`. It is isolated
from orders, limits, sizes, review cohorts and sealed studies, and it changes no rule. With about 98 events after
the boundary the likely reading at 300 is "insufficient evidence" unless the difference is large; the registration
says so in advance.

## 9. Blockers, by kind

- Access: real-time consolidated data needs the vendor's entitlement answer (one prepared message, the owner
  sends); the broker link needs the owner's sign-in (`python scripts/broker_setup.py setup`). Until then the live
  book sees one exchange, and a consolidated-tape signal is 15 minutes late.
- Execution: stock-loan availability at a broker that would take the order, and displayed size, are not
  established for most of these names (three of four on this day).
- Economic: the forward record is at 202 of 300 after this session; the registered short review is at 20 of 50
  counted trades (early look at 25). No size is restored and no rule is changed before those points.
