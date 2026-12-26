# Pre-registration: shorting the day's large gainers into the close, only where shares are listed, at quotes and the recorded fee (`gainer-reversal-lendable-v1`, 2026-12-26)

Status: FROZEN by this commit, before the script exists and before any return of any event below is computed.
Script `scripts/gainer_reversal_study.py`: `dev` (run ONCE), then `decide` (run ONCE, only after a development pass).
Owner, 2026-12-26: "Do not wait passively until April for existing registrations to mature. Preserve those studies,
but develop independent, properly registered hypotheses in parallel where justified."

## Why this, and what argues against it
The largest regularity this project has measured is what happens after a small stock's attention day: from the
close of a channel alert day the stock was 2.5% lower a day later and 6.3% lower after five days (2,319 alert days,
2025-01 to 2026-06, `prereg_alert_after_day_2026-11-17`). It was never a trade: a short held overnight needs shares
every night, at a fee. Its forward test on lendable names (`prereg_after_day_borrow_forward_2026-11-17`) is sealed
at 120 of 300 events and the channel is dark until 2027-01-04.

The mechanism (buying pressure from attention, then reversal; Barber and Odean 2008; the extreme-daily-return effect
of Bali, Cakici and Whitelaw 2011) does not depend on that channel. The runner has stored the lender's list (shares
and annual fee, about 19,000 symbols) every 15 minutes since 2026-11-05. So the same question can be asked of every
US stock that gained 30% or more in a day, whether or not the channel named it: a much larger sample, available now.

Why this entry and not the intraday fade: the intraday fade's entry minute has a median range of 7% of price and
its best events are under the short-sale price test. A stock that is UP 30% on the day is, by that rule's own
definition, almost never under the price test that day; an order five minutes before the close is sent against a
standing quote with a known list in hand; nothing has to be filled in the first seconds of a spike.

Against it, stated first:
- Our own finding 11: spikes we detect ourselves fade +0.11% in the hour before costs; "the edge is the channel's
  selection, not the price pattern". That was the 60-minute intraday fade; the multi-day horizon on self-detected
  events has not been measured. It may fail the same way.
- The high-fee finding: on channel alerts the profit sat in the names with a fee of 100% a year or more. Lendable at
  a low fee may be exactly the gainers that do not fall.
- The development window overlaps a period whose channel-alert subset was already seen falling (above). Development
  is therefore a gate, not evidence. The judge is the lendable sample, which nothing has scored.
- One lender's list is not a granted locate; a quote is not a fill. A pass here earns a paper record, nothing more.
Prior: a FAIL is more likely than a PASS.

## Kept apart from the sealed study
No symbol-day inside the channel's forward record takes part: an event is dropped when the symbol had a channel
alert day (any row of `reports/alert_fade/forward.csv`, keys only) on D or on any of the five sessions before D or
after D. The sealed study's events and outcomes are not read, computed or pooled.

## Universe
US common stocks from the data vendor's asset list (active and inactive), listed on NYSE, NASDAQ or NYSE American.
Dropped by name: funds, ETFs, ETNs, trusts, notes, warrants, units, rights, preferred. Dropped by symbol: anything
not purely letters, and five-letter symbols ending in W, R or U.

## Development (price only; run once; a gate)
Sessions 2025-07-01 to 2026-10-30. Event: split-adjusted close-to-close gain of 30% or more on D; raw close $1 to
$50; raw close x volume at least $1,000,000; the first such day of a symbol in any six sessions. Trade: short at the
close of D, cover at the close of D+1 (S1) and of D+5 (S5). Cost: a flat 1.5% round trip. No borrow is known for
this period: the leg says only whether the drift exists at all outside the channel.
Hedged result = the short's net plus IWM's close-to-close return over the same days (the short is long the market's
fall; the hedge takes that out).
**Gate:** for at least one horizon, hedged mean net above 0 with the one-sided session-bootstrap lower bound above 0
at alpha = 0.05 / 2 (10,000 resamples of entry sessions, seed 20261226), and at least 300 events. No gate, no
`decide`: the lendable sample stays unread and the idea is closed.

## The decision (lendable sample; run once; only horizons that passed the gate)
Entry sessions D from 2026-11-05 to 2026-12-16 (so that D+5 is on file). Everything is taken as it stood before the
order:
- **Event at 15:50 ET.** From the stock's regular-session minute bars of D: last price at or before 15:49 is 30% or
  more above the previous close (split-adjusted to D); that price is $1 to $50; dollar volume through 15:49 is at
  least $1,000,000; first event of the symbol in six sessions. Candidates for the minute-bar read are the symbol-days
  whose daily HIGH is 25% or more above the previous close.
- **List in hand.** The lender's latest list stamped at or before 15:40 ET that had been received by 15:45 ET (lists
  stored before receipt times existed: stamped at or before 15:30 ET). Older than 3 hours: borrow unknown. LENDABLE
  = the list shows at least ceil(2,500 / price) shares.
- **Price test.** Restricted when the regular-session low of D through 15:49, or the daily low of D-1, is 10% or more
  under that day's previous close (from bars, not the listing market's notice). A restricted event is counted and
  NOT priced: a short cannot be sold at the bid there.
- **Prices are standing quotes, not closes.** Sell 2,500 dollars at the national best BID at 15:55:00 ET on D. Cover
  at the national best ASK at 15:55:00 ET on D+1 (S1) or D+5 (S5). S5 covers earlier, at 15:55:00 of the first
  following session whose list in hand no longer shows the shares (a recall) or is missing. No usable quote at the
  entry (none, a zero side, ask at or under bid, older than 60 s): no trade, counted. No usable quote at the cover:
  the event is UNRESOLVED and the result is then not established for that horizon if more than 2% of events are so.
- **Costs.** Carry: the highest annual fee in the lists in hand over the days held, / 360, x calendar days. Commission
  each side: the lender's published fixed schedule, 0.005 dollars a share, at least 1 dollar, at most 1% of the trade
  value (advertised, not verified at an account). A split inside the hold is applied from the adjusted bars.
  Returns clipped at -95% / +300%.
- **Benchmarks.** (1) Hedged: net plus IWM's return over the same days, close to close. (2) Placebo: on the same D,
  every lendable, unrestricted stock of the universe in the same price and dollar-volume band whose day's gain is
  between -5% and +5%; its close-to-close short over the same horizon, against the events' close-to-close short.
- **PASS for a horizon needs ALL:** at least 100 priced events on at least 15 entry sessions; mean net above 0;
  one-sided session-bootstrap lower bound of the mean net above 0 at alpha = 0.05 / 2; hedged mean net above 0; the
  events' mean close-to-close short return above the placebo's with the session-bootstrap lower bound of the
  difference above 0; the five best trades make less than half of the total. Fewer than 100 priced events or 15
  sessions: NO VERDICT (recorded as not established, never as a pass).
- Reported with it, never criteria: the share of gainers that were lendable, restricted, unknown; results by fee
  band (under 10%, 10 to 100%, 100% and over); the not-lendable gainers at closes (what paper would have claimed);
  recalls; share losing more than 20% and the five worst (there is no stop); quoted spread and shown size at entry;
  sensitivity to a 20% and a 50% threshold and to a $10,000 position against the shown size.

## What follows
- PASS: not a live rule and no money. A record-only prospective book starts on the next session: decisions stamped
  at 15:50 ET from live data with the list in hand, quotes captured at 15:55, scored as above, read once at a fixed
  count registered before its first event. Broker-paper orders only when a margin paper account exists.
- FAIL or no gate: recorded; shorting daily gainers is closed, and the sealed channel study keeps its own date.
- Not done: no other threshold, horizon, entry time, stop or filter is tried on these samples after a result.

## Build choices for the development leg (2026-12-26, written before the leg was run)
The registration above is silent on four points. Each choice below was fixed with the script, before any outcome
existed, and none is a change of a registered term.
1. **A day's gain needs the previous session on file.** A gain measured across a missing session (a halt, a listing
   gap) is not a one-day gain and is not an event.
2. **A missing exit close.** When the stock has no bar on D+1 (or D+5), its next close within five sessions is the
   exit; with none, that horizon is unresolved for the event: counted, not scored. The count is printed.
3. **Channel keys.** The (symbol, session) pairs come from the Mac's copy of the forward record (249 rows, sessions
   2026-10-30 to 2026-12-18). No other column is read. Channel alert days before the forward record began are NOT
   removed: the registration names the forward record only, so the development sample overlaps the channel's own
   history and is a gate, not independent evidence. The decision leg uses the runner's copy.
4. **The hedge** is IWM's close-to-close return over the nominal one or five sessions, also when an exit was late.
Known limit of the data, not corrected: the vendor's asset list can reuse a symbol for a later company; a jump across
two companies under one symbol would count as a gain. The dollar-volume floor is the only guard.
Script: `scripts/gainer_reversal_study.py` (`fetch` caches bars and computes no outcome; `dev` runs once and refuses a
second run). Tests: `tests/fast/test_gainer_reversal_study.py`, synthetic bars only.

**Count-only check before the run (2026-12-26 ~02:50 ET, no return read):** 5,508 symbols with bars, 395 sessions;
2,379 development events on 1,274 symbols and 336 sessions; median gain 44%, 1% of events above 497%, largest
15,926%. The eight largest were checked against the vendor's reverse-split list (1,530 reverse splits in the window):
none falls on a reverse split's first day, so they stay in as the data shows them. No event was removed by hand.

**First start of `dev` stopped on a defect of mine (2026-12-26 ~02:52 ET), before any result existed.** The hedge's
IWM bars were asked from the same cache folder as the universe's first chunk, so the cache answered with other
stocks; the run crashed on the duplicate days ("cannot reindex on an axis with duplicate labels") before one return
was computed for a report, printed or written. No result file exists. Fixed: one cache tag per symbol list, a refusal
when a cache holds symbols that were not asked for, and a check of the IWM series; a test covers it. The run after
this note is the one development run.

## Development result (2026-12-26 ~02:53 ET; the one run; `reports/gainer_reversal/result_dev.json`)
Price only, flat 1.5% cost, no borrow known: a gate, not evidence of a tradable result.

| Horizon | Events | Sessions | Mean net | Lower bound | Hedged mean | Hedged lower bound | Winners | Lose over 20% | Five best, share of total |
|---|---|---|---|---|---|---|---|---|---|
| S1 (one session) | 2,379 | 336 | +2.22% | +1.18% | +2.30% | +1.26% | 58.6% | 10.0% of 2,379 | 8% |
| S5 (five sessions) | 2,378 (1 unresolved) | 336 | +6.14% | +4.69% | +6.50% | +5.07% | 65.2% | 14.2% of 2,378 | 3% |

Both halves of the window are positive at both horizons. By size of the gain (hedged, S1): 30 to 50% -0.17% (1,416
events, lower bound -1.12%); 50 to 100% +2.77% (600); 100% and over +11.17% (363). The five worst at each horizon
all sit at the -95% clip: a short of these names without a stop can lose nearly everything it sold.
**Gate passed for S1 and S5.** The drift exists outside the channel's forward record on prices alone. Whether any of
it can be borrowed and sold is what the decision leg reads, once.

## Amendment A1 (2026-12-26 ~03:00 ET, before the decision leg was built or any of its prices read): half days
The registration gives clock times for a full session only. 2026-11-27 closed at 13:00 ET; it is the cover day of
every S1 event of 11-25 and every S5 event of 11-19. Read as written, those covers have no quote at 15:55 and the
result would be "not established" by my omission, the same calendar mistake as in the price-test read. Fixed before
the read, by one rule: **every clock time is a distance from that session's regular close taken from the exchange
calendar.** Decision 10 minutes before the close (last minute bar 11 minutes before), quotes 5 minutes before, the
list stamped at least 20 minutes before and received at least 15 minutes before (lists without a receipt time: stamped
at least 30 minutes before), list age measured from the decision. On a full session these are exactly the registered
times. A half day can be an entry day (11-27) under the same rule. Nothing else changes.
What was in hand when this was written: the development result above; the lender's lists in hand for the 33 sessions
2026-11-05 to 2026-12-23 and the channel's 250 keys, pulled read-only from the runner (no price, no outcome).

## Build choices for the decision leg (2026-12-26, before any of its prices were read)
1. Last price "at or before 15:49" = the close of the last regular-session minute bar that starts at or before 15:49.
   Dollar volume = the sum over those bars of the bar's average price x volume.
2. A day's gain needs the previous session on file, as in the development leg. With no D-2 close on file the D-1
   price-test trigger cannot have fired: not restricted on that ground.
3. A recall for S5: on a following session the list in hand shows fewer than ceil(2,500 / decision price) shares, or
   the symbol is absent, or there is no list. The fee for the carry is the highest listed over D and every session
   up to and including the cover day; no fee listed on any of them: carry 0 and the event is flagged.
4. Commission per side = min(max(0.005 x shares, 1), 1% of the side's value), shares = 2,500 / bid. The clip is
   applied to the net.
5. Placebo and the events' close-to-close short use the development leg's exit rule (next close within five
   sessions). A placebo stock's price test is read from daily lows (D and D-1): thousands of stocks have no minute
   read. The 20% sensitivity reads minute bars for every stock whose daily high was 20% or more above the previous
   close; the registered 30% events are a subset, so the registered candidate rule (25%) loses none of them.
6. Two steps: `prepare` stores bars and quotes and prints counts only; `decide` computes from the stored data and
   writes its result once (a second run refuses).

## Decision result (the one read, 2026-12-26 03:16 ET; `reports/gainer_reversal/result_decide.json`, SHA-256 a95162aa...3d03ba5)
**NOT ESTABLISHED at both horizons, and the estimates give the idea no support.** Two registered conditions fail
before any economics: 65 events were lendable and unrestricted (100 needed), and 9% (S1) and 11% (S5) of them have
no usable cover quote (2% allowed). No figure below is a fill: a bid or an ask at one second, 2,500 dollars, a
listed share count that is not a locate.

Population (124 events at the 30% threshold on 29 entry sessions, 2026-11-05 to 2026-12-16; adds to 124):

| Class at the decision | Events | Share of 124 | Close-to-close short, one session | five sessions |
|---|---|---|---|---|
| Lendable and unrestricted (the priced class) | 65 | 52% | -0.42% | +7.02% |
| Not lendable (31 absent or zero on the list in hand, 4 with too few shares) | 35 | 28% | +4.78% | +25.56% |
| Lendable, under the price test | 24 | 19% | -1.72% | +2.78% |
| Borrow unknown | 0 | 0% | | |

The close-to-close columns are what a price-only study claims. The fall is in the class that could not be sold.

The priced class at standing quotes (sell the bid, cover the ask, 5 minutes before the close):

| | S1 (one session) | S5 (five sessions) |
|---|---|---|
| Entered / priced / unresolved cover / no entry quote | 65 / 59 / 6 / 0 | 65 / 58 / 7 / 0 |
| Entry sessions with a priced event | 22 | 23 |
| Mean gross | -3.63% | +3.29% |
| Carry, commission (means) | 0.41%, 0.37% | 1.22%, 0.38% |
| **Mean net, per priced event** | **-4.41%** | **+2.16%** |
| One-sided lower bound (sessions resampled, alpha 0.025) | -8.01% | -3.09% |
| Hedged mean net (lower bound) | -4.03% (-7.45%) | +1.51% (-3.54%) |
| Winners, of priced | 39% of 59 | 59% of 58 |
| Lost more than 20%, of priced | 14% of 59 | 14% of 58 |
| Five worst | -57.7, -57.3, -38.8, -37.4, -28.4% | -95.0 (clip), -43.7, -38.8, -34.0, -25.1% |
| Five best as a share of the total | total is negative | 144% |
| Recalled before the fifth session | not applicable | 13 of 58 (22%) |
| Events' close-to-close short against the quiet lendable stocks' (39,936 stock-days) | -0.42% against -0.08%; difference -0.34%, lower bound -2.68% | +7.02% against +1.31%; difference +5.71%, lower bound -0.64% |

Criteria: S1 meets one of seven (15 sessions). S5 meets three (15 sessions, mean net above 0, hedged mean above 0)
and fails four (100 events, lower bound, placebo bound, concentration).

Reported, never criteria. By fee in the list at the decision, mean net per priced event: under 10% a year S1 -2.08%
(32) / S5 +2.16% (32); 10 to 100% -13.56% (14) / -1.22% (15); 100% and over -0.28% (13) / +6.77% (11). Median quoted
spread at entry 0.68%. Shown size at the bid covered 2,500 dollars on 41% of 59 if the feed's size is in shares, on
all if it is in round lots: the unit is not verified. Threshold 20%: 314 events, 193 priced, S1 -1.41% on 174 (lower
bound -3.61%), S5 -0.19% on 173 (-3.62%). Threshold 50%: 32 events, 14 priced, S1 +2.68% on 13 (-4.41%), S5 +10.10%
on 11 (-0.49%). 10,000 dollars: 61 lendable and unrestricted, S1 -4.22% on 55, S5 +1.57% on 55.

**The unresolved covers are a defect of my registration, said as such.** All 6 at S1 and 8 of the 9 nominal
fifth-session covers failed one rule: the standing quote was older than 60 seconds (62 to 890 seconds old); one had
no quote in the half hour. A day after their spike these stocks are quoted thinly, and a best bid and offer that has
stood for two minutes is still the standing quote. I wrote the 60-second rule to catch halts and did not check it
against how these names are quoted. The registered result stands as read; nothing is re-scored with another rule.
The half-day amendment worked as intended: 2 priced events covered on 2026-11-27 and both had a quote.

### What it says
1. The reversal after a large one-day gain is real on prices in 16 months of development data and again here: +25.6%
   in five sessions on the 35 stocks nobody could borrow from this lender's list.
2. On the stocks that could be sold, it is not there at one session (-4.4% net, 39% winners) and is unproven at five
   (+2.2% net, carried by five trades, one in five recalled, a -95% loser in 58).
3. This is the third time the same wall appears: the channel's high-fee cohort, the price-test variant, and now every
   gainer in the market. The return is the price of a constraint (no shares, or the price test), not a pattern a
   small account with a listed-share feed can collect.
4. Not shown: that no lender, pre-borrow or option structure could collect it. The read prices one lender's list at
   2,500 dollars and no other route.

### What follows
Per the registration a result that is not a PASS starts no book. Shorting daily gainers on listed shares is closed:
no other threshold, horizon, entry time, stop or filter is tried on these samples, and the 50% and 100%-fee rows
above are descriptions, not candidates. The sealed channel study keeps its own date and is not touched.
