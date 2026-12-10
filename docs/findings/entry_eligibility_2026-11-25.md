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

Not read: the UTP plan's sale-condition matrix (the file fetched was its feed-services specification, which has no
such matrix), and the vendor's FAQ entry "how are bars aggregated". The vendor's article does not list which
conditions are excluded from a bar's OPEN, HIGH and LOW; the tape's own specification does (the row above), and the
measurement agrees with it: on delayed official data for 2026-12-09 (five stocks, 09:30 to 10:30 ET) 205 finished
candles matched the price-setting prints on open, high, low and close in 204, 205, 205 and 205, and matched "every
print" in 87, 145, 155 and 106 (`scripts/feed_trial_eval.py candles`).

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

**Answer.** The registered entry is the open of an official bar, and an official bar's open is its first trade that
is not an odd lot. So the registration itself needs a bar-forming trade; that is not a limitation added by the live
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

