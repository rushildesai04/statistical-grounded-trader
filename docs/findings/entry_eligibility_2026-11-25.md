# Live short entries: decided inside the registered minute, else record-only (`live-entry-v2`)

**Date:** 2026-11-25. **Owner's decision (verbatim):** "Substitute short entries are record-only. If the registered
entry opportunity has already passed, a later free-feed print does not authorize a replacement trade. This decision
follows the specification, not the outcomes of BUUU or GLXG."

Paper only. The registered replay, the forward record, the frozen cohort and every stored trade are unchanged. No
already-observed trade is removed: BUUU 2026-11-23 and GLXG 2026-11-24 stay in the record as they are.

## 1. The specification

`prereg_alert_fade_2026-11-01.md`, frozen rule: "Entry time and price exactly as in that test": ONE bar, the first
official 1-minute bar at or after alert + 10 s (`telegram_alert_test.py:85`). The five minutes
(`telegram_alert_test.py:86`) bound how late that FIRST bar may be (a halt, no prints); they are not a window in
which a later bar is an entry. Amendment F5: "every qualifying event enters at the tested timing".

| | What it is | Registered? |
|---|---|---|
| Waiting for the first qualifying print | the official tape has not traded since alert + 10 s; the first bar, when it comes within five minutes, IS the entry | yes |
| A substitute entry | the official tape already traded in an earlier minute; a later print is taken instead | no: now record-only |

## 2. What can be known at the moment of the entry

Checked on the runner, read-only, 2026-11-25 00:5x ET.

| Question | Source that is timely | Answer |
|---|---|---|
| Did the stock trade on the official tape in the last 15 minutes? | none. The official feed answers `403 subscription does not permit querying recent SIP data`; it is readable from about 16 minutes back | **cannot be known in time** |
| Did it trade EARLIER, since its registered minute began? | the free feed's own trade list, odd lots included (its "latest trade" moves only on round lots) | **yes can be confirmed**: any trade there is also on the official tape |
| Did it NOT trade (a halt, a genuinely delayed first print)? | none. The free feed carries a small share of a stock's trades; its silence is not the tape's | **cannot be confirmed**; never inferred |

The two substitute entries show both sides. GLXG 2026-11-24: the free feed's trade list has three odd lots between
12:58:56 and 12:59:56, before the round-lot print the book used at 13:00:29: earlier trading is confirmed. BUUU
2026-11-23: the free feed shows no trade at all from 10:43:00 to 10:45:00 ET, while the official tape traded in the
registered minute 10:43: silence there would have been wrong evidence of "no trading".

## 3. The rule (`fade._enter`, version `live-entry-v2 2026-11-25`)

A live short entry is decided inside its registered entry minute (from the start of the first minute at or after
alert + 10 s, for 60 seconds) or not at all. Applied at the last step, to an alert that passed every other check
and would have been shorted:

| At the moment the price is there | Outcome | Recorded |
|---|---|---|
| inside the registered minute | entered, as before | `entry_elig` "inside the registered entry minute" |
| later, and the free feed shows an earlier trade | recorded, not shorted, no text | "substitute", the trade's time, size and price; the print not used |
| later, and nothing confirms earlier trading (silent feed, no list, a failed request) | recorded, not shorted, no text | "unknown", with the statement that a halt or an untraded minute is NOT confirmed |

Every row carries `entry_rule` (the version) and `entry_evidence`. The same night the official bars are read and
`entry_official` says what they showed: traded in the registered minute, first traded in a later minute, or no bar
within five minutes. That is how the cost of "unknown" is counted, never guessed.

The recorded alert stays an alert: the 7-day repeat rule counts it, the long book may trade it, the would-have
record scores it from official bars, the site lists it with its reason, and the nightly counts them.

## 4. What is unchanged, and what "genuinely delayed first trading" now means for the live book

- **The registered handling is preserved where it is computed:** the settle, the forward record and the would-have
  record all read official bars and enter at the first bar within five minutes, a delayed first bar included.
- **The live book cannot confirm a delay in time (section 2), so by the owner's rule it labels the case unknown and
  does not enter.** On the history this costs no trade: of 34 live short entries none was a confirmed delayed first
  print (30 inside the minute; 2 approved / auto entries of the withdrawn ask-first mode; 2 substitutes).
- An alert with no free-feed print for five minutes: skipped with the same reason as before (not an event).
- Approved and auto entries of the ask-first mode (off since F5): their own registered timing, untouched.
- Restart recovery: the rules of 2026-11-22/23, untouched.
- **Delivery delay: decided the same day.** Owner, 2026-11-25: "Delivery-late short alerts are record-only under the
  same registered-minute eligibility principle." An alert that itself reaches the book after its registered minute
  has ended is recorded, not shorted, and its evidence starts with when it arrived and how late. (First written
  here as "still open".) Of 422 alert rows 3 arrived more than 60 s after posting; no live entry was of this kind.

## 5. Not built: a timely source that could confirm a halt

Entering a genuinely delayed first print live needs a timely official source: the listing markets' public halt feed
(free; a new outside dependency to parse and bound) or real-time official data (paid; ruled out until a book is
proven). Owner, 2026-11-25: "Do not add a halt-feed dependency now." Neither is built; "unknown" stays record-only.

## 6. The registered cohort (execution baseline, from 2026-11-23)

Its definition is unchanged: the trades the book enters, priced from the bot's own decision. From this version the
book enters no substitute, so none joins the sample; the two already in its sessions stay (BUUU flagged and not
counted since 11-23, GLXG counted). Nothing is restated and the criteria are untouched.

## 7. Odd lots: a specification question (2026-12-10)

GMM 2026-12-09: the free feed's only print in the registered minute (09:39 ET) was an 82-share odd lot, the live
book did not enter, and the official tape had 395 trades in that minute. Owner: "Does the registered entry require a
round lot, or is that a last-price-reader limitation? Distinguish trade eligibility for detecting activity from bar
construction and executable fills."

**What the registration says.** `prereg_alert_fade_2026-11-01.md`: the entry is `entry_ts`, `entry` of the alert
test: the first official one-minute bar at or after alert + 10 s, at that bar's open. It names a bar, not a trade.

**How that bar is built** (measured, the vendor's official bars against the official trades of the same minute;
`.claude/work/tools/odd31.py`, read-only, entry minutes only, no result read):

| Minute | First official trade | First trade that is not an odd lot | Bar open | Bar volume |
|---|---|---|---|---|
| GMM 12-09 09:39 | 1.1396, 11 shares, odd lot | 1.13, 100 shares | **1.13** | 96,691 = every trade, odd lots included |
| GLXG 11-24 12:59 | 1.02, 21 shares, odd lot | 1.015, 200 shares | **1.015** | 14,255 = every trade |
| FAMI 12-09 10:27 | 0.65, 65 shares, odd lot | 0.65, 1,200 shares | 0.65 | 15,033 = every trade |

And on the free feed: GMM's 09:39 minute, with one odd lot and nothing else, has no bar at all (the first bar is
09:40); the same for GLXG's 12:59. In all three minutes every trade under 100 shares carried the odd-lot condition.
Three minutes show the construction; they are examples, not a survey.

**The authoritative sources, read 2026-12-10** (owner: "The three-minute observation supports those examples only.
Check the vendor's documented trade-condition and odd-lot treatment, including instrument-specific lot definitions."):

| Source | What it says |
|---|---|
| Consolidated Tape System, Multicast Output Binary Specification (2026-01-29), field "Sale Condition" | condition "I, Odd Lot Trade": consolidated LAST no, HIGH / LOW no, OPEN no; participant LAST no, HIGH / LOW no; VOLUME yes. Field "Round Lot Size": "can consist of 1, 10, 40 or 100 shares" |
| The vendor's API reference, latest trade (version of 2026-12-01) | "Trades with any conditions that causes them to not update the bar price are excluded. For example a trade with condition I (odd lot) will never appear on this endpoint." |
| The vendor's article on minute bars | odd lot is in its table of conditions excluded from a close price; open is the "price of first trade (by participant timestamp)"; "each field ... filters by different conditions"; the bar "is then recalculated after 30 seconds" |
| SEC release 34-101070 (Rule 600(b)(93)) and press release 2024-137 | a round lot is 100 shares for a stock at $250.00 or less, 40 from $250.01 to $1,000, 10 from $1,000.01 to $10,000, 1 above; compliance from the first business day of November 2025 |

**The one mismatch, classified (2026-12-10 afternoon).** Owner: "Resolve the single candle-open mismatch. Classify it
using the source trades, conditions, and revision times. Complete the relevant second-tape verification where
necessary before claiming general bar-construction correctness. Keep this bounded to the observed discrepancy."

The first check (`scripts/feed_trial_eval.py candles`, delayed official data, 2026-12-09, five stocks, 09:30 to
10:30 ET) found 205 finished candles equal to "the price-setting prints" on open, high, low and close in 204, 205,
205 and 205. The one open that differed, read again from its source trades (`.claude/work/tools/mis33.py`,
read-only; NUS, GMM and XHG re-read in full, 176 candles, the same single mismatch):

| | |
|---|---|
| Candle | GMM (Nasdaq-listed, tape C), 2026-12-09 09:30 ET. Open 0.97, high 0.9884, low 0.9547, close 0.9839, volume 23,697, 38 trades |
| First print of the minute | 09:30:00.030980692 ET, 0.97, 2,294 shares, exchange Q (Nasdaq), conditions `@`, `O`, `X`: the opening cross |
| Second print | 09:30:00.031195866, 0.97, 2,294 shares, conditions `@`, `Q`: the market center's official open (the same auction, stated again) |
| Next six prints | odd lots (condition `I`; three of them also `4`), 1 to 16 shares, 0.97 and 0.9775 |
| First print our comparison counted | 09:30:00.722083083, 0.9661, 100 shares, condition `@` alone |
| Corrections | none: no print of the minute carries the vendor's update mark (canceled, corrected, incorrect) |
| Class | **the comparison's rule was wrong, not the candle.** Our one list of excluded conditions (`sgt.decision.intrabar.EXCLUDED_CONDITIONS`) excludes `O` (opening print) and `6` (closing print). The candle's open is the opening cross |

Who is right, from the documents:

| Source, read 2026-12-10 | Opening print `O` | Odd lot `I` |
|---|---|---|
| UTP Data Feed Services Specification, version 4.1, September 2026, section 3.14.2 "UTP Sale Condition Matrix" (tape C: the second tape, now read) | consolidated high / low **Yes**, last **Yes**, volume Yes | high / low **No**, last **No**, volume Yes |
| Consolidated Tape System specification (tapes A and B; read earlier, the row above) | Market Center Opening Trade updates last and high / low | last no, high / low no, volume yes |
| The vendor's market-data FAQ, "How are bars aggregated?" (page of 2026-09-21), its table per tape for minute bars | updates open / close, high / low and volume | updates volume only |

The vendor's FAQ also says how its candles DIFFER from the two plans, which is why neither plan alone describes a
vendor candle: "In the original CTS / UTP specifications, there are some more complicated update rules (see the
footnotes in the linked specifications), but we don't use any of these." Read against the UTP matrix:

| Code (tape C) | UTP consolidated rule | Vendor's minute candle |
|---|---|---|
| `T` Form T (extended hours) | high / low no, last no | **updates** open / close and high / low (so pre-market candles exist) |
| `Z` sold out of sequence, `P` prior reference price, `4` derivatively priced, `G` bunched sold | high / low yes; last only "if the trade is the first or only last sale eligible trade transaction of the business day" | **does not update** open / close or high / low |
| `Q` official open, `M` official close, `9` corrected consolidated close | market-center values only | no update, volume included |
| several conditions on one print | "a 'no' update for any one of the statistics will take precedence" | "the strictest rule is applied" (the same) |

So the rule a vendor candle is built by is the vendor's own table, per tape, and it is now in code as its own
versioned reading (`sgt.fast.print_rules.vendor_bar`, `vendor-minute-bar-v1`: on tapes A and B the codes B, C, H, I,
M, N, P, Q, R, U, V, Z, 4, 7, 9 do not set a minute candle's price; on tape C the codes C, G, H, I, M, N, P, Q, R,
U, V, W, Z, 4, 7, 9). The candle check and the trial evaluator's candle comparisons (M3, M4) use it; a fixture of
the GMM minute is in the gate. Under it the GMM candle's open is reproduced.

What is and is not claimed after this:

- Claimed: the one observed discrepancy is explained by a documented rule, the vendor's table and both tape plans
  agree on the two codes involved (`O`, `I`), and the evaluator now compares candles by the rule they are built by.
- Not claimed: "bar construction is verified in general". The evidence is 205 candles of one morning on five stocks,
  one of them on tape A. A code that did not occur there (the first-trade-of-the-day codes, `T` in the pre-market,
  corrections after the candle was sent) has been read in the documents and not observed.
- Re-run on the deployed code, 2026-12-10 16:14 ET (the same five stocks and hour; this time no read failed, so
  271 candles instead of 205): equal under the vendor's table on open, high, low and close in **271, 271, 271 and
  271**; under the frozen one-list reading 270, 271, 270 and 271; equal to every print 118, 207, 210 and 138; no
  minute with prints and no candle. Still one morning on five stocks.
- Not changed: the frozen list itself. The registered execution model reads its trades through it, so in that model
  an opening or closing auction print cannot touch a stop and an average-price print on tape A (`B`) can. It was
  already recorded on 2026-11-30 that the list reads every letter the same way on every tape
  (`docs/findings/print_eligibility_audit_2026-11-30.md`); `O` and `6` are a second such difference, found here. A
  correction to the frozen model is its own versioned change, by the owner's decision, and none is made here.

What the lot definition means here: "odd lot" is not always "under 100 shares". For a stock above $250 a round lot is
40, 10 or 1 share. The repository's `print_rules.ROUND_LOT = 100` and the size test in the sealed limit variant are
right for stocks at $250 or less, which covers every stock the alert books may trade (the rule's own band is $1 to
$50). The entry logic itself never tests a size: it reads the vendor's latest trade, which the vendor filters by
condition. A book that traded stocks above $250 would have to read the tape's round-lot size, not assume 100.

**The three things kept apart.**

| | Odd lot | Round lot |
|---|---|---|
| Activity: did the stock trade? | yes. It is a real trade on the tape; the book already uses it as evidence of earlier trading (`traded_between`) | yes |
| Bar construction: does it set the bar's open, high, low, close, or make a bar exist? | no (measured above). It adds to volume and trade count only | yes |
| Executable fill: does it show a 100-share order could trade at that price? | no. It shows that fewer than 100 shares traded there | it shows 100 or more did, once; still not a fill for us |

**Answer.** The registered entry is the open of an official bar, and an official bar's open is its first trade whose
conditions set a candle's price (the vendor's table above): never an odd lot, and the opening cross when there is
one. So the registration itself needs a bar-forming trade; that is not a limitation added by the live
reader. The live reader ("latest trade", which moves on round lots only) applies the same kind of print on ONE
exchange. The implementation does not differ from the specification in which prints count. It differs in how much
of the tape it sees: on 12-09 the official minute had 215 trades of 100 shares or more and the one exchange had
none. That is the data limitation, and the consolidated feed is its fix
(`proposal_realtime_feed_shadow_2026-11-27.md`, measure M11 and section 11). No correction to the entry rule
follows from this.

**Not proposed as a rule.** Entering on an odd-lot print would price a short at a trade that forms no bar and shows
no 100-share liquidity: a different entry from the registered one, a strategy change needing its own evaluation.

Owner 2026-12-10: "Do not add the optional odd-lot study." The paragraph below stays as written, not built.

**Proposed measurement, separately versioned, not built (`odd-lot-activity-v1`).** For every short alert that
reaches the entry step and is not entered for want of a print: whether the free feed showed an odd-lot trade inside
the registered minute (yes / no / not readable), beside what the official bars showed that night (already recorded
as `entry_official`). Counts only, by stock-day; no price, no result, no outcome column read; reported in the
existing entry-coverage line as one clause. What it would say: how often the one exchange's odd lots were the only
sign of trading the book had. What it cannot say: what such entries would have made. It needs the owner's word
before it is built; the consolidated-data trial's M11 answers the larger question on the full tape.

