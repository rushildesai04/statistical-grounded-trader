# Corrections to the offer-priced long entry, and what is still the owner's to decide (2026-12-09)

Status: corrections implemented (sections 1, 3, 4 and the wording of section 2). The quote-acceptance rule of
section 2 is a PROPOSAL: nothing of it runs. Section 7 lists the decisions as choices.

Follows `long-offer-entry-v1` and `first-event-v2` (both 2026-12-09, PRs #280 and #281). The owner's brief of the same
day: "Do not treat the rollout as finished merely because it deployed."

Every count below carries its time. Runner reads were made read-only between 11:27 and 11:45 ET on Wed 2026-12-09,
during the session; nothing was sent and no trade was induced.

## 1. The entry spread was charged twice on a long priced from the offer

### 1.1 What the live estimate of a long is made of

| Component | Where it comes from | A long priced at its signal price (before 12-09) | A long priced from the offer (v1) |
|---|---|---|---|
| entry price | `long_trades.est_entry` | the signal price (candle close or next open) | the offer one exchange showed at the booking |
| exit price | `est_exit` | a level (stop, target) or a feed price the paper book assumes: a model assumption, not a fill | the same |
| entry half of the modeled spread | `est_costs.parts(...)["entry"]` | charged: the signal price is a trade price, the buy would cross to the offer | **was charged as well**, although the entry price already IS the offer |
| exit half of the modeled spread | `est_costs.parts(...)["exit"]` | charged: the sale crosses to the bid | charged |
| locate | shorts only (0.5%, an assumed charge) | none | none |
| commission, exchange and regulatory fees | not in the model | none | none |

The cost model is a spread model and nothing else (`est_costs`, from `GAPPER_COST_MODEL`): half a spread in, half a
spread out, each the price bucket's half-spread times the time-of-day multiplier, as a fraction of the entry price.
There was no fee to preserve; none was removed. Sale-side regulatory fees are not modeled anywhere in this system
(an unmodeled cost, small next to the spread, named here so it is not read as zero by proof).

So on a v1 long the estimate paid for the entry spread twice: once in the price, once in the model. The error could
only lower the estimate, never raise it. In the note of the v1 rollout this was written down as item (2) of "what
this version does not do". That was the wrong treatment of it: it was an accounting error, not a choice.

### 1.2 The correction (`long-offer-cost-v1 2026-12-09`)

A long priced from the offer is charged the exit half only. Which rule a row follows is written on the row when it
is booked (`long_trades.cost_rule`, set by `long_book.price_entry`) and is never inferred afterwards:

- a row with the rule: gross return from the offer, minus the exit half;
- a row without it: the round trip, exactly as its texts said. That is every short, every long booked at its signal
  price, and the longs priced from the offer on 2026-12-09 before this correction was running (NUS, below, and any
  other booked before the deploy).

Every place that shows a long's live estimate reads the row's rule: the entry and exit texts, the day line, the
nightly and midnight texts, the journal, the trade charts, the positions page, the revisions record, the official-tape
check, and the review model's input (`est_costs.cost` / `est_costs.net` callers; tests/fast/test_offer_cost.py).

Not changed, each for a stated reason:

| Thing | Why it is untouched |
|---|---|
| the settled replay (`long_book._score`, 20:40 ET) | registered: it enters at the signal price on official candles and charges its own round trip. It never read `est_entry` and does not read `cost_rule` |
| the execution model (21:25 ET ledger) | prices from official quotes by its own specification; it reads none of this |
| the cost cap (`costly`, 1%) and the no-win check (`no_win`) | entry gates decided on the modeled round trip at the signal price. Changing their basis would change which longs are opened. Owner 2026-12-04: "Keep the cost cap and current long setups unchanged." |
| shorts | a short's live entry is the feed's last trade, not the bid, so no half is in its price |
| the replay of the tick loop (lab) | books at the signal price, as before |

### 1.3 The arithmetic on the first real case

NUS, long #163, 2026-12-09, booked 09:49:07 ET: signal $5.215, offer $5.20 (300 shares shown, quote 6.0 s old), 96.15
shares, closed at the stop $5.15 (a level the paper book assumes, not a sale).

| | Calculation | Result |
|---|---|---|
| gross from the offer | 5.15 / 5.20 - 1 | -0.96% |
| one half of the modeled spread ($5 to $20, first hour) | 0.00279 x 1.38 | 0.385% |
| as texted (round trip, no rule on the row) | -0.96% - 0.770% | **-1.73%**, about -$8.66 on $500 |
| on the corrected basis (exit half only) | -0.96% - 0.385% | -1.35%, about -$6.73 |

The row keeps the basis it was texted on. Tonight's settle replaces the estimate with the rule replay either way.

### 1.3a The same trade on every basis, and what each figure includes (added 2026-12-10)

Owner 2026-12-10: "Its $5.20 to $5.15 price move is approximately -0.96%, matching the reported execution-model
result. State explicitly whether that model figure includes costs and identify every included or omitted component."

| Record | Entry | Exit | Price move | Cost taken off | Figure |
|---|---|---|---|---|---|
| Live paper estimate, as texted | $5.20, the one exchange's offer | $5.15, the stop level | -0.96% | 0.770%: both halves of the modeled spread | **-1.73%** (texted "1.7%") |
| The same, corrected basis | $5.20 | $5.15 | -0.96% | 0.385%: the exit half only | -1.35% |
| Settled rule replay (registered) | $5.205, the signal price on the official 09:49 bar | $5.15 | -1.06% | 0.770%: the modeled round trip | **-1.83%** |
| Execution model (official quotes) | $5.20, the consolidated offer 1 s after the decision | $5.15 | -0.96% | none as a separate term | **-0.96%** |

The execution model's -0.96% is a figure AFTER the costs that model contains, and for a long those are all inside
its two prices (`exec_model.long`: its cost term is 0.0, so its "gross" and "net" are the same number):

- included: the entry spread (it buys at the offer, 0.19% wide at that moment); one second from decision to order;
  the exit at the quote one second after the first official trade at or under the stop, never better than the stop.
  Here the bid was still at or above $5.15, so the sale is booked at the stop and no exit spread shows;
- omitted: commission (the model assumes none); listed fees; market impact and queue position; any fill worse than
  the top of book (depth); a halt or a gap through the stop beyond what the quote shows.

The label for such a figure, from 2026-12-10 (owner's wording; `exec_book.COSTS`, on the nightly line): "net of
modeled spread and delay (shorts also net of an assumed 0.5% locate); excludes listed fees, impact, and depth
effects; a quote-based price is not proof of a fill".

Are the omitted costs material? Checked before calling any of them small (owner: "Verify whether omitted costs could
materially affect any claimed readiness conclusion before calling them negligible"):

| Omitted | Size, and its source | Material? |
|---|---|---|
| Listed fees | the broker's fee schedule as fetched: SEC fee $0.0000206 of the sale's value (the SEC's advisory: $20.60 per million from 2026-04-04), FINRA trading-activity fee passed through at $0 per share (FINRA's own schedule: $0.000166 per share sold, at most $8.30 a trade; its effective date was not confirmed on the page read), consolidated-audit-trail fee $0.000003 per share on both sides. NUS: between about 1 and 3 cents on a $505 sale, 0.002% to 0.005% | no, at these sizes and prices: under a hundredth of a percent against figures quoted to a tenth. Not zero on a sub-dollar stock in size: the per-share fees grow with the share count |
| Depth | of the 16 shorts counted in the registered review through 12-08, 14 were "filled against a quote smaller than the order (assumed filled in full at that quote)" (the nightly line). NUS was inside the size shown (98 of 300) | **yes, and not measured.** The short figures assume fills the displayed size did not cover. The trial's M8 measures displayed size against the order; nothing prices the shortfall |
| Impact, queue | no source: no order has been sent | unknown; cannot be called small |
| Locate (shorts) | an assumed 0.5%, never quoted by a broker | unknown; an assumption, on the label |

No readiness conclusion in these documents rests on the omitted costs being small: the short book is labelled
"execution feasibility not established", and nothing here changes that. The fees are the only omitted item that can
be called small, and only with the figures above.

So the three figures differ by convention, not by arithmetic error: the texted estimate charges a modeled round
trip on an entry already at the offer (the double count, corrected for rows booked after 16:18 ET on 12-09); the
replay enters half a cent higher and charges its registered round trip; the model reads the spread off the quotes
it fills at. The one defect is the first, and it is a labeling defect on this row only: NUS was booked before the
correction ran. The row keeps what was texted; the trade card now states "-1.35% on the corrected basis" beside it
(`charts.trade_view`). No stored figure is changed.

### 1.4 Two figures that must not be read as one

Since v1 a long has two different numbers that used to be nearly the same:

- **the live paper estimate**: priced at the offer, sized to the shares shown, charged the exit half;
- **the settled figure**: the rule replay from the signal price on official candles, which is the headline dollars
  and the registered sample's basis.

They now carry their names wherever they appear together: the exit text ("The settled figure tonight is the rule
replay from the signal price, a separate record"), the day line ("rule replay from the signal price; live estimate
priced at the offer +x.x%"), the nightly and midnight texts ("Longs on alerts (settled = rule replay from the signal
price)"), and the trade card on the site ("live estimate basis"). Whether the headline should instead be the
offer-priced figure is a policy question, listed in section 7 (D5).

## 2. Quote freshness

### 2.1 What runs today, described accurately

`long_quote.MAX_AGE_S = 90`. It is an interim allowance, not an approved trading requirement. It was copied on
2026-12-09 from the short book's bound for a last TRADE (`fade_live` `STALE_QUOTE`, the halt heuristic of 2026-11-06,
which applies only after a 10% move in five minutes). Nobody decided it for a quote. The refusal now says so: "the
quote was N s old (interim allowance 90 s)". `CLOCK_SLACK_S = 5` (a quote stamped up to 5 s after our clock is
accepted) was chosen the same day without a decision and is in the same position.

### 2.2 What the quote's timestamp means (measured, not assumed)

Three reads of the same quote, 4 s apart, at 11:40 ET (`.claude/work/tools/qstamp27.py`, read-only):

| Stock | Stamp across the three reads | Age at each read | Displayed bid x offer |
|---|---|---|---|
| NUS | unchanged | 22.1, 26.1, 30.1 s | 5.13 x 5.14 (1,200 x 3,200), unchanged |
| DTSS | unchanged | 3.1, 7.1, 11.1 s | 0.6804 x 0.82 (100 x 100), unchanged |
| BNAI | moved between reads 1 and 2 | 2.9, 0.4, 0.8 s | 13.84 x 18.79 (100 x 100) at reads 1 and 2: the stamp moved, the display did not |
| SPY | moved every read | 0.5, 0.1, 0.3 s | sizes 80 and 40 |

What this supports:

- The stamp is the exchange's time of its last top-of-book update. It is not the time we fetched it. The quote is
  fetched at the booking and never cached, so "age" = how long ago the exchange last touched its top of book.
- The stamp can move with nothing visible changing (BNAI). So the displayed price can have stood LONGER than the age
  says. A small age shows the exchange's book is alive; it does not show the price is new.
- A standing quote tens of seconds old is ordinary in a stock that is trading (NUS, a quiet mid-session minute).
- Sizes are in shares, not round lots (SPY 80 and 40). `[VERIFY]`: read off four stocks, not from the vendor's
  specification; confirmed only by the vendor's documentation or their answer.
- Our clock and the exchange's agreed to under a second at the probe (SPY). The age includes that difference and the
  network time.

What age can never show: whether the wider market has moved away from a quote one thin exchange left standing, and
whether a halt began after the quote. The free feed carries neither.

### 2.3 The recorded evidence (all eight quotes read at a long's booking; as of 11:45 ET 12-09)

| Long | Session | Age | Stamped after the signal candle closed | Offer vs signal | Bid to offer, of the middle | Shares shown vs wanted |
|---|---|---|---|---|---|---|
| GLXG #101 | 11-30 | 2.3 s | yes | +2.0% | 5.5% | 100, enough |
| SMMT #104 | 11-30 | 0.1 s | yes | +0.2% | 0.2% | 200, enough |
| WFF #107 | 11-30 | 1.5 s | yes | +0.7% | 1.4% | 100 of 268 |
| LAES #115 | 12-01 | 2.0 s | yes | +0.4% | 0.4% | 1,200, enough |
| SPWR #142 | 12-04 | 1.2 s | yes | -1.9% | 14.2% | 100, enough |
| JZ #157 | 12-08 | 0.0 s | yes | +1.8% | 1.8% | 100 of 335 |
| NUS #163 | 12-09 | 6.0 s | yes | -0.3% | 0.2% | 300, enough (priced, opened) |
| BNAI #164 | 12-09 | 1.8 s | yes | +12.9% | 28.9% | 100 (not opened: offer above the target) |

The first six were recorded beside a booking at the signal price (before v1); the last two are v1 decisions. Eight
quotes describe the mechanics. They are not a rate, and no return was read to write this section.

### 2.4 The proposed acceptance rule (`long-quote-accept-v1`; not implemented)

A quote prices a long when ALL of these hold. Each failure is "unpriceable" with its reason, decided once.

| # | Criterion | Proposed | Why |
|---|---|---|---|
| 1 | read | once per setup, at the booking, from the exchange's latest quote; never cached, never reused, never retried | the record must show the quote that priced the long; a retry would pick a moment after the decision |
| 2 | timestamp present | a time with a zone is required; none, or unreadable = unpriceable | the endpoint returns the latest quote however old; without a time yesterday's quote cannot be told from this minute's |
| 3 | timestamp ahead of our clock | more than 5 s ahead = unpriceable | a quote "from the future" means the clocks disagree, and then no age can be trusted. Measured difference: under 1 s; 5 s is margin for network time |
| 4 | age at the read | **at most 60 s** | the signal is made of one-minute candles. A top of book the exchange has not touched for longer than the whole candle that made the signal is treated as not contemporaneous with it. Measured at the instant the read returns (not at the start of the pass) |
| 5 | crossed | bid above offer = unpriceable; bid equal to offer is usable; no bid shown is usable | a crossed top of book on one exchange is a feed state, not a market. The long buys at the offer; a missing bid is recorded, not a reason |
| 6 | displayed size | at least 1 share on offer; priced shares = the smaller of the wanted shares and the shares shown; odd lots count | owner 12-09: "Do not assume the full order fills at the best offer when size is insufficient." No minimum size: it would be a new filter |
| 7 | price movement between the signal and the read | not bounded by a new number. The offer must lie above the stop and below the target (at or under the stop = invalidated, at or above the target = expired); risk and reward are measured from the offer and recorded; the offer's distance from the signal is on the row | the stop and the target are the setup's own limits. A separate bound on the distance would be the minimum reward-to-risk threshold the owner declined on 12-09 |
| 8 | price movement between the read and the booking | none possible in the record: the row's entry is the offer that was read, written in the same pass; the row's booking time is the time of the read | what moves after the read is a real order's latency. The nightly execution model prices that separately on official quotes at 1 s latency |

Considered and NOT proposed: a limit on the bid-to-offer width. A width limit of 10% would also have refused a
quote like SPWR's, whose offer was BELOW the signal price and perfectly usable; only its bid was far away. Width
judges the bid; the long buys at the offer.

Correction, 2026-12-10: this paragraph first said "the existing check already kept BNAI out (the offer was above the
target)", as if the check had protected the book from a bad entry. That was written without the full market's quote.
Read afterwards, the consolidated quote at BNAI's booking was 16.60 x 16.66; the 19.04 was one exchange's offer, not
the market's. The check did not keep a bad entry out: a one-exchange quote kept a setup out (section 2.5). The
reason for not proposing a width limit stands (it would not have opened BNAI either: nothing but the candle close
was left to book at, and the owner's rule is "do not substitute the old candle close").

Effect on the eight recorded quotes: the proposal accepts and refuses exactly what v1 does. So do the alternatives
below. The choice between them cannot be made from the data in hand, and must not be made from returns.

Alternatives for criterion 4, the only one where a real choice exists:

| | Rule | For | Against |
|---|---|---|---|
| A (recommended) | 60 s, one candle | tied to the unit the signal is built from; simple to state, test and report | still a judgment; no recorded quote lies between 6 s and 90 s, so its effect is unobserved |
| B | keep 90 s, now as an approved number | no change of behaviour; nothing to deploy | its origin is a rule for last trades after a 10% move; approving it does not give it a reason |
| C | the quote must be stamped at or after the close of the signal's candle | the strictest reading of "contemporaneous": the exchange touched its book after the signal existed | refuses a genuine standing offer that simply has not changed since before the close; effect unobserved; could cost trades for no shown benefit |

How the accepted rule is reviewed, fixed now: after 30 offer-check decisions (priced or refused) the report states
the distribution of quote ages and how many decisions each of A, B and C would have refused. Quote counts only. A
long's return is never an input, and the number is not moved between that review and the next.

### 2.5 The one exchange's offer against the full market's (added 2026-12-10)

The offer the live book prices from is one exchange's (IEX). Section 2.2 said what its age can never show: "whether
the wider market has moved away from a quote one thin exchange left standing". The first two decisions of the offer
check, set beside the consolidated quote of the same instant (official quotes, free once 15 minutes old;
`.claude/work/tools/day30c.py`, read-only, no result read):

| Long | Booked (ET) | The exchange we read | Consolidated quote, same instant | Setup (stop / target) | What the check did |
|---|---|---|---|---|---|
| NUS #163 | 09:49:07 | 5.19 x 5.20 (500 x 300) | 5.19 x 5.20 (600 x 300) | 5.15 / 5.345 | priced at 5.20, opened. Same offer on both |
| BNAI #164 | 10:51:03 | 14.24 x 19.04 (100 x 100) | 16.60 x 16.66 (300 x 200) | 16.22 / 18.17 | recorded, not opened: "the offer at the booking ($19.04) was at or above the target". The market's offer was inside the setup, 12.5% under the one we read |

Two decisions describe the mechanism; they are not a rate. What they show: on a stock where the one exchange's book
is thin, "the offer we can see" can be far from the offer a routed order would meet, and the check then records a
setup the rule before 2026-12-09 would have opened at its signal price ($16.87). The book cannot know this while it
decides: the consolidated quote is not on the free feed.

How BNAI is recorded (owner 2026-12-10): a **quote-source rejection that differed from the consolidated market**.
It is not a demonstrated protection (the check did not keep a bad entry out), and it is not proof the trade would
have made money (no result enters this record; a displayed consolidated offer is not a fill either).

What was built (`sgt.fast.offer_official`, `offer-official-v1`; a measurement, no rule): every night, for each long
row with a pricing record, the consolidated quote that stood at the booking (the last one stamped in the 60 s before
it; an older one is "no standing quote", never used as current) is written once beside the pricing record
(`long_trades.priced_official`) with where its offer lay against the setup's own stop and target. It opens nothing,
changes no class, no sample and no total, and reads no result. It does not say a real order would have filled.

The nightly "long entry check" line states the population before any result of the comparison (2026-12-10, owner:
"so '1 of 1 measured' cannot be mistaken for a complete opportunity count"): the number of offer-check decisions
(opened, recorded only); how many have a consolidated quote; how many are missing, by reason (not read yet, no
standing quote in the 60 s before the booking, quotes could not be read, no booking time); then, of the recorded
ones measured, how many had a consolidated offer inside their stop and target; and the count of setups that never
reached the offer check (over the cost cap, already over, our own short open), for which no booking quote exists.
As of 2026-12-10 00:00 ET: 2 decisions (1 opened, 1 recorded only), 2 read, 0 missing. Two decisions are the whole
record so far: the rule began on 2026-12-09, and no long before it has a booking quote of this kind.

What it is for: the size of what the one-exchange quote costs the long book, in counts, for the decision on
full-market data (section 7, D6).

## 3. Date-based warnings that were false before the close

The defect: `digest.build` treated the calendar date as a completed session at any hour. A read-only render of the
report on production data at 02:17 ET on 12-09 (my own verification of the #281 deploy) listed three model books as
holding positions without a decision "after the 12-09 close", and "0 alerts today vs usual 38", seven hours before
that session opened. The scheduled report runs at 20:50 ET, after the close, so no scheduled text carried these
lines; any manual or early run would have.

The correction (`digest.session_phase`, from the exchange calendar, early closes included):

| When the report is built | What it is | Model-book holdings check | Channel-quiet check |
|---|---|---|---|
| a session day, before the open | PREVIEW, labelled in the first lines of the report and of the text, naming the last completed session | not made | not made |
| a session day, during the session | PREVIEW, the same | not made | not made |
| a session day, after its close (13:00 ET on an early close) | the report | made | made |
| a weekend or holiday | the closed-day report, as before | as before | not made (no alerts is the expected count) |
| the calendar cannot be read | the report, with its own line saying so | made | made: a calendar failure never hides a warning |

The listener-down line, failed jobs, delivery failures and every other warning are said at any hour. The label
chosen is "label the preview" rather than "show the last completed session": a render at 11:00 is asked about today,
and silently answering about yesterday would be a second way to mislead. Tests: tests/ops/test_digest_layout.py
(before the open, during, after the close, early close, Saturday, Thanksgiving, calendar failure). No text was sent
to test this.

## 4. Cohort accounting

### 4.1 What the registration says

`exec_baseline_2026-11-21.md`, section 6, fixed before any trade of the sample existed: "Trades of sessions from
2026-11-23 on ..., labelled MODELED by the nightly ledger (priced at 1 s latency, no exclusion flag), in the order
they were made. The review reads the FIRST N of them, never a later window. Flagged, NO TRADE and unpriceable trades
are reported beside it and never counted."

Two different things are called "unpriceable", and they must not be merged:

- in the registration: a TRADE the book made that the execution model cannot price on official quotes. It is a
  ledger row, reported beside the sample, never counted.
- in the live class of v1: a SETUP the book never opened because no usable offer could be read. There is no trade,
  so there is no ledger row. It is not "beside" the sample; it was never a candidate for it.

The sample is made of trades the book enters. The precedent is `long_over_record_only_2026-11-25.md`, section 4.3: a
setup recorded and not opened does not join; nothing already in is removed; the change is prospective and counted
every night.

### 4.2 What v1 changed, stated plainly

v1 changed which FUTURE setups become trades, on the owner's decision: a setup with no usable offer, or with the
offer at or beyond its stop or target, is now recorded and not opened. Under the version before, such a setup was
opened at the signal price and joined the sample. BNAI #164 (12-09) is the first: before v1 it would have been a
member. No existing member was removed, no row was relabelled, and no exclusion was applied to a past trade.

The setup stays in the opportunity funnel. The nightly "long entry check" line counts it, and from this correction
names the offer check apart from the older "already over" check: "Of the recorded, N by the offer check
(long-offer-entry-v1): a with no usable offer, b with the offer already at or beyond the stop or the target. Each
stays in this count and is replayed nightly; the registered sample is made of trades that were opened." Its order is
replayed on official candles like every recorded setup, in no total.

On the short side the same holds for a first event refused for borrow (first-event-v2): it is a `filtered` row with
its qualification record, never a trade, so never a ledger row; it is counted by the nightly first-event check.

### 4.3 The counts, recomputed from the authoritative selector

`exec_book._sample` on the runner's ledger, read at 11:35 ET on 12-09 (before that day's 21:25 ledger run, so through
the session of 12-08):

| Book | Counted | Of | Sessions | State | Reported beside, never counted |
|---|---|---|---|---|---|
| shorts | 16 | 50 | 10 | collecting; early look at 25 | 10 UNRESOLVED, each with the price-test flag |
| longs | 10 | 30 | 7 | collecting; early look at 15 | none |

Short ids: 443, 480, 489, 521, 526, 539, 627, 649, 688, 729, 771, 789, 801, 819, 825, 839. Long ids: 67, 82, 84, 89,
101, 104, 107, 115, 142, 157. The ten long ids are the ten `settled` rows since 11-23; the other 91 long rows of
those sessions, by stored status (83 `none`, 5 `costly`, 1 `over`, 1 `short_open`, 1 `est_closed`: NUS, which settles
tonight) are not settled trades, and the ledger prices settled trades only.

### 4.4 Earlier statements, corrected

- The 12-08 statement of the review count was wrong and was corrected in the playbook on 12-09 (finding F-12).
- The v1 note said an unpriceable setup "does not join the registered long sample". True, but it did not say that
  this narrows FUTURE membership compared with the version before, or that "unpriceable" there is not the
  registration's word. Both are said above.
- The v1 note listed the double-counted entry spread and the 90 s limit among things "this version does not do", as
  if they were settled choices. The first was an error (section 1). The second is an open decision (section 2).

## 5. The remaining entry semantics, checked narrowly

### 5.1 The red-candle exit compares with the signal price: intended, and registered

`prereg_long_risk_2026-11-12`, E: "a BASE trade not closed on its fill bar ... whose fill bar CLOSES below the entry
price is sold at the next bar's open". The entry price of that registration and of its test is the signal price. The
live book compares with the signal price (`long_book._signal_px`), so the live rule is the tested rule. Under v1 the
paper entry (the offer) can differ from it, so two readings exist:

- a candle that closes between the signal price and a higher offer is NOT red by the rule, although the paper long
  is under water;
- a candle that closes between a lower offer and the signal price IS red by the rule, although the paper long is up.

Comparing with the offer would be a different, untested rule. It is not switched. It is decision D2.

### 5.2 The first-event definition, gate by gate

The registered builder: one event per stock and day = the first alert of a tested kind whose entry bar is inside
hours, exists within five minutes, and opens at $1 to $50. The live order of checks and what each does with the slot
(counts: every row on the runner at 11:38 ET 12-09; no outcome was read):

| Live check, in order | Is the alert an event by the builder? | Holds the day's slot? | Agrees with the registration? | Rows; followed by a taken short |
|---|---|---|---|---|
| session closed before the entry | no | yes | no: holds a slot for a non-event. Fewer trades than tested, never one outside it | 25 rows for these three skips together |
| disarmed before the entry | yes (our state, not the alert's) | yes | yes |  |
| company news (headline NEWS alert) | decided by the nightly check on official bars | yes when it qualifies (first-event-v1, owner 12-07) | yes | marked nightly |
| company news (other alert kinds), high beta, repeat within 7 days | unknown: refused BEFORE the entry print is read | no | not decidable live: no price was read, so qualification was never established | 122, 34, 81 rows; 0 followed |
| no print within five minutes | no on the free feed; the official tape can differ | yes | only when the official tape also had no entry bar | in the 25 above |
| price outside $1 to $50 | no | no | yes |  |
| beta unknown | yes (print read, price in the band) | **no** | **no: a qualifying event that releases the slot** | 0 rows |
| borrow (none, too few, unknown) | yes | yes since first-event-v2 (owner 12-09) | yes | 31 rows, 1 followed (JZ #829 then #839, before v2) |
| book switched off | yes | **no** | **no: the same gap** | 12 rows; 0 followed |
| entry minute already passed (record-only) | yes | yes | yes |  |

Two mismatches in the direction that could let a later alert stand in for a first event (unknown beta, book off);
neither has ever been followed by a taken short. One in the conservative direction (a session-closed or no-print
skip holds the slot). Nothing was broadened: these are decisions D3 and D4.

### 5.3 One-shot "unpriceable", and what the size cap means

- The offer is read once, when the setup is booked. If it is not usable the setup is recorded (`over`, class
  `unpriceable`, the reason and whatever of the quote could be read), with no position and no text. It is not asked
  again a moment later: a retry would open the long at a time and price the setup's rule never named, and "ask
  until it works" picks the moments the quote looks good. The setup's order is still replayed that night.
- The size is the existing risk budget with the stop distance measured from the offer, then cut to the shares the
  exchange showed. Shares beyond the displayed size are not priced and are not in the paper long (WFF: 100 of 268
  would have been priced).
- What the displayed quote supports: the ASSUMPTION that an order arriving at the booking instant could have bought
  the shares shown at that price on that one exchange. It is not a fill. The shares can be gone before an order
  arrives, and another buyer can take them first. In the other direction, other exchanges and hidden orders are not
  counted, so a real order could also have bought more. The record says "priced at the offer", never "filled".

## 6. Real outputs observed (nothing induced)

| What | Observed | Status |
|---|---|---|
| first long priced from the offer | NUS #163, 09:49 ET 12-09: priced at $5.20, 96.15 of 96.15 shares, quote 6.0 s old; closed at the stop | seen on the row; its settle tonight not yet seen |
| first setup the offer check did not open | BNAI #164, 10:51 ET: offer $19.04 at or above the target $18.17, recorded `expired`, no text | seen on the row |
| first borrow-held slot | DTSS #869, 10:43 ET: no shares to borrow, qualification recorded. No later DTSS alert had arrived by the read, so the slot being HELD against a later alert is not yet observed | row seen; the hold itself not yet exercised |
| nightly text in the readable format | the 20:50 ET text of 12-09 | not yet observed at the time of writing |
| carrier delivery | every text of the 24 h before 02:17 ET showed delivered | seen |

## 7. Decisions that are the owner's

| # | Decision | Choices | Recommended |
|---|---|---|---|
| D1 | the quote-age limit (section 2.4) | A: 60 s, one candle. B: keep 90 s as an approved number. C: stamped at or after the signal candle's close | A. All three treat the eight recorded quotes alike, so this is a choice of principle |
| D2 | what the red-candle exit compares with (5.1) | A: the signal price, as registered and tested. B: the offer the paper long was priced at (a new rule that needs its own registration and test) | A |
| D3 | a first event refused for unknown beta or because the book is off (5.2) | A: leave it; report the count nightly. B: hold the slot, on the same principle as borrow | B is the consistent reading of "qualification apart from permission"; A costs nothing today (0 cases). Recommended: B |
| D4 | a session-closed or no-print skip holds the slot although it is not an event (5.2) | A: leave it (fewer trades than the tested population, never one outside it). B: release the slot to match the builder (more trades) | A |
| D5 | which figure is the long book's headline (1.4) | A: the rule replay from the signal price on official candles, as now, with the offer-priced estimate named beside it. B: the offer-priced live estimate | A: the replay is reproducible from official data; a one-exchange quote read once is not |

Added 2026-12-10 (after BNAI, section 2.5):

| # | Question | Choices | Recommended |
|---|---|---|---|
| D6 | the offer rule prices from one exchange's quote, which on a thin book is not the market's offer | A: keep the rule as decided; the setup stays recorded, and the nightly line now counts how many the full market's offer would have left inside the setup. B: real-time full-market quotes for the booking (the cause; needs the vendor's answer on the plan, then a spending decision). C: when the one exchange's offer is outside the setup, book at the signal price as before 12-09 (reverses "do not substitute the old candle close" and needs a new number for "outside") | A now, and B as the data-access milestone. Not C |

D6 decided, 2026-12-10 ~00:10 ET: "keep current offer-based eligibility temporarily, and prioritize the real-time
consolidated-data trial. Do not substitute the signal price when the observed offer is outside the setup." Applied:
nothing in the rule changes; the readers now follow one feed setting and the activation path is in
`proposal_realtime_feed_shadow_2026-11-27.md`, section 11.

### 7.1 Decided by the owner (2026-12-09, afternoon)

| # | Decision | Applied |
|---|---|---|
| D1 | "interim 60-second quote limit" (A) | `long_quote.MAX_AGE_S` = 60 s from the deploy of this change (90 s before); every pricing record written since carries `age_limit_s`; the rule label of the pricing is unchanged. Still interim: reviewed after 30 offer-check decisions by quote counts only (section 2.4), never from returns |
| D2 | "signal-price red-candle comparison" (A) | no change: as registered and tested |
| D3 | "qualifying first events hold the slot across unknown-beta/book-off refusal" (B) | `first-event-v3`: a first alert refused for unknown beta or because the book was off, after its entry print was read inside $1 to $50, is the stock's event of the day; a later alert is recorded with its row id and not shorted. Rows refused before the deploy hold nothing. A later alert that gets no row is not a long-book event either, as after a borrow refusal since v2 |
| D4 | "preserve the current session/no-print behavior pending specification comparison" (A) | no change: a session-closed or no-print skip keeps the slot. Open item: the comparison of those skips with the registered builder on official bars (whether each skipped alert was an event); 25 rows as of 11:38 ET 12-09 |
| D5 | "replay headline with offer estimate beside it" (A) | no change: as built in `long-offer-cost-v1` |
