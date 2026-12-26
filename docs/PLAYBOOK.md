# SGT Playbook — the alert fade (living knowledge base)

Single source of truth for what the fade does, why, what we have learned, and how it gets smarter. Updated after every
study and every loss review (owner, 2026-11-06: "distill all of it ... keep making it more intelligent"). Numbers cite
the file that produced them; "train" = 2,349 fades 2025-01..2026-06, "held-out" = 764 fades 2026-07..10 never used to
build the rule.

## 0. Standing rules (owner)
**Longs first; shorting is deprioritized (owner 2026-11-12 night).** A short sells BORROWED shares: the broker owns them,
so every cent the stock rises above the entry is the short seller's loss with no ceiling (XLAB 11-12 went +95% after
the alert; a long can lose at most what was paid). Shorting needs a margin account and collateral beyond the trade
(Reg T: 150% of the short's value at entry; FINRA 4210 maintenance for shorts under $5: $2.50/share or 100% of
value, whichever is greater [VERIFY at the chosen broker]), pays a borrow fee on hard-to-borrow names (XLAB 482%/yr),
can be force-covered when the lender recalls the shares (buy-in), and many brokers refuse small-cap shorts outright.
Our paper fade charged only costs + a 0.5% locate and assumed shares were always there. So: no short rule goes live
or back on without (a) real borrow availability and fees inside its test, (b) a hard loss cap per trade, and (c) the
owner's explicit OK. New strategy work goes to the long side.

**Both alert books back ON, paper (owner 2026-11-16, 12:10 ET).** With the fade off (11-12) and the alert longs
measure-only (11-13) the runner received 26 alerts that morning and sent no text; the owner read the silent phone as a
failure. Shown the options and both books' numbers (fade: November forward -3.44% per trade, win 39%, n 61; longs:
-2.09% per trade in training), the owner chose: "turn them back on ... we need to see how they perform and test, thats
the whole point of this. i should be receiving all alerts and texts to my phone". `fade_off=0`, `long_off=0` since
12:13:57 ET (audit event `flag`); the drift guard still halves the fade's size. For the fade this is (c) only: (a) borrow
inside its test and (b) a hard loss cap per trade are NOT met; it runs on paper by the owner's word. Nothing is proven
by this: both books stay tested losers until 300 live trades say otherwise. Same day (owner: "pretend like its a real
scenario"; interview answer "IBKR has shares"): the LIVE book now takes a short only when IBKR lends the shares it needs
(section 2, row "borrow"). That closes (a) for the live book only: the backtest still has no borrow in it, and (b) is open. Standing consequence: an alert book is never
left off silently; "off" is the owner's choice in the moment, and the phone must still show the system is alive.

**A trade that was texted is never cut (owner 2026-11-18 night).** "you can't cut trades that already happened in real
life ... we are trying to model this like actual real life with actual trades when we connect up real money." The
cause: GMM long 11-18 was texted bought $1.785 and sold $1.88, then the nightly summary read "GMM void" and it left
the book: the tested order did not fill on the official tape (the fill minute opened at the stop), and the code
dropped such a trade. Two longs (VTSI 11-13, GMM 11-18) and two shorts (NTCL 11-05, OMH 11-09) had been cut this
way, winners and losers alike. Rule: a trade the system texted as taken always gets an official result. When the
tested order has none on the full tape, the result is what the system DID at the prices that were really there: for a
long, bought at the first official print after the fill text, its stop and target resting on the full tape from
there, else sold where the live hold ended; a live red-candle exit = bought and sold at once (`sgt.fast.text_order`;
no exit rule is re-decided from the new price); for a short, sold at the first official minute after the live entry,
the rule's stop, 60 minutes (`fade_live.at_live_entry`). GMM under this rule (checked on the official prints, to be
booked by the settle): bought $1.835 at the text (not the texted $1.785), target $1.875 reached 11:16 ET, about
+1.4% after costs instead of the +5.3% on the phone. The stored reason says which way a result was made. Void is left only for a
trade that could not have happened: no trade at all on the full tape after the text. Nothing is switched off without
the owner saying so in the moment.

**Price arithmetic of a registration (owner 2026-11-25).** Every NEW registration names its price arithmetic, and
that is `price-decimal-v1` (`sgt.fast.exact_price`: exact decimal levels, never rounded to a tick, exact comparison,
no tolerance). Records registered before that date keep `binary-v0` as their primary calculation to their
registered end; `price-decimal-v1` runs beside them in separate, labelled fields. Never restate a record, never mix
the two inside one, never let the parallel figure change a registered review decision. The live paper checks follow
the version of the record that settles them.

**Long book: what the owner's permission is, and the open blocker (owner 2026-11-25).** "Continue the existing frozen
paper measurement at its authorized test size. This is permission to measure the free-feed-defined rule, not
evidence that its setups are confirmed or suitable for real trading." No filter is adopted from one trade. Each long
is classed the same night as tape-confirmed, timing-different, feed-only or unknown, and the four are never pooled;
any comparison between them is registered before its outcomes are read, and trades already reviewed are development
data. **Blocker for any real long:** the bot sees a long's stop from a thin feed, a median 34 s and up to 21 minutes
after the tape (`long_stop_detection_2026-11-25.md`); a real long needs its stop resting at the broker. The long
book's "checks within 16 s" is how often it looks, never stop protection.

**Loss reviews (owner 2026-11-25).** A review keeps three things apart under their own headings: VERIFIED MECHANICS
(what the records establish: times, prices, which rule applied, what was detected when), UNCERTAIN ATTRIBUTION (what
may have contributed and cannot be established from one trade), and EXPLORATORY HYPOTHESES (labelled as such). A
review may name a research question. It may not prescribe a fix from hindsight, and it may not call a rule proven: a
rule change needs a registered test on data the idea was not found in. "Known limitation" is a description, never a
closure: the limitation stays listed with its owner decision or its open question.

**Simulated position accounting (owner 2026-12-07, after ICCM).** The paper books' limits (open count, gross, the
long book's lock on a stock we are short) release when the system RECORDS the close, whether the close was seen live
or booked afterwards from the official tape. Decided: keep it; no hold-until-the-60-minute-timer rule. This is
simulated position accounting and nothing more. Exposure controls of any future broker-connected book must follow
actual orders, fills and reconciled positions, never a retrospective replay close: a stop booked afterwards is a
model's statement about the past, and a real position is closed only when a real order has filled.

## 1. What we trade and why it works
Short small caps ($1-50) right after a MetaTradings momentum alert. Mechanism: retail-attention buying sprees in small
caps are followed by falling prices (Barber, Huang, Odean, Schwarz, "Attention Induced Trading and Returns"); the alert
marks the spree. Held-out result: **+1.12% per trade net of costs**, win 57%, n 764 (`prereg_alert_fade_2026-11-01`).

## 2. The algorithm today (exactly what runs)
| step | rule | source |
|---|---|---|
| entry | first 1-min bar at or after alert + 10 s (live: latest IEX trade; a print older than 90 s after a >= 10% move in 5 min looks like a halt and is not a price; without such a move it is a thin-on-IEX stock and is used) | prereg_alert_fade; RAYA / SNT fixes 2026-11-06 |
| entry minute (2026-11-25, owner) | a live short is decided inside its registered entry minute (the first minute at or after alert + 10 s) or not at all. Later than that the alert is recorded, never shorted, no text: "substitute" when the free feed's trade list shows an earlier trade, "unknown" when nothing can confirm or rule out earlier official trading in time (the official feed refuses data younger than about 15 minutes; a silent free feed is never read as a halt). The official bars are read the same night and say which it was. Not covered, unchanged: no free-feed print for 5 minutes (skipped as before), approved / auto entries, restart rules, and an alert that itself arrives after its minute (delivery, open) | `entry_eligibility_2026-11-25.md`, `live-entry-v2` |
| filters | alert type in the 10 cells, 09:30-15:44 ET, $1-50, first event per symbol-day | prereg_alert_fade |
| first event (2026-12-07, owner: option A; `sgt.fast.first_event`, label `first-event-v1`) | a headline NEWS alert that qualifies as the stock's event of the day (entry bar inside the hours, a free-feed print within 5 minutes, $1-50) holds the day's slot: a later alert of that stock is recorded with its row id and is not shorted. Not qualified: the later alert is handled as before. Unknown at the later alert's entry minute: recorded "unknown", not shorted. The slot follows posting time. Qualifying is not trading: the NEWS row stays filtered (F6); the repeat rule and the long book read it as before. Nightly, the official verdict is written beside it (`event_official`) and a short taken after a registered NEWS event is marked (`event_note`, `event_ref`) with its status, result and review membership untouched | section 5, 2026-12-07; prereg_alert_fade |
| first event, refused for borrow (2026-12-09, owner; label `first-event-v2`) | an alert that reached its entry with a print inside $1-50 and was refused by the borrow rule (no shares, too few, or no fresh list) is the stock's event of the day as well: the refusal and the event record are one row update, and an alert posted after it is recorded with that row's id and is not shorted, whatever the list shows later. Qualification is the registered builder's definition (tested alert type, entry bar inside the hours, a print within 5 minutes, $1-50, not edited); the borrow check is permission and never changes it. Posting time decides, never arrival order; a refusal from before this version holds nothing; the nightly check stamps a refused row from official bars only when a short was taken after it, and marks that short without changing its status, result or review membership. Since `first-event-v3` (owner 2026-12-09, decision D3; `first_event.RULE_PERMISSION`) a first alert refused at the same point for unknown beta or because the book was off holds the slot in the same way; rows refused for either before that deploy hold nothing. Unchanged (decision D4): a session-closed or no-print skip keeps the slot although it is not an event; checks that refuse before the entry print is read (news on other alert kinds, high beta, repeat) hold nothing | owner 2026-12-09; `first_event.RULE_BORROW`, `RULE_PERMISSION`; tests/fast/test_first_event.py |
| repeat (F8), prior event on the official record (2026-12-16, label `repeat-v2`) | no short on a stock the channel alerted 1 to 7 calendar days earlier. A prior alert is an event when it was traded, refused for news / beta / F8 / borrow / book off, or skipped for an operational reason; one skipped because our feed showed no print within 5 minutes counts once settlement has written its official entry bar priced $1-50 on the row (10 of 28 such skips to 2026-12-15 had one), and stays uncounted with no official record. 3 of 342 decisions since adoption differ (CNEY 12-14 and NWGL 12-16 were entered) | prereg_fade_repeat_days; f8_prior_event_correction_2026-12-16 |
| stop | 20% above entry (worst case inside a bar). Live, the free feed can miss a move on a thin name, so since 2026-11-17 (owner decision 3A, `sgt.fast.tape_check`) the official one-minute bars, free once about 16 minutes old, are read every minute for each live short: an open trade whose stop the official tape crossed is closed there, and a trade covered later on the timer is corrected to the stop with one CORRECTION text. Estimates and texts only: the nightly official result was always computed from that tape | prereg_alert_fade (10/20/30/none explored on train); MPU 11-17 |
| exit | 60 minutes after entry, or the 16:00 close if earlier | prereg_alert_fade |
| beta (F7) | no short when the stock's beta >= 3 (owner 2026-11-10; past: >= 3 -2.14%/trade, < 1.5 +1.86%). The scanner followed the same rule on 11-10 and is paused since 11-11 (owner: longs first; it still records and scores spikes: digest line) Unknown beta still shorts: tested 2026-11-11, no-news unknown +1.03%/trade (n 367), not worse than beta < 3 (p 0.36) | fade.py, prereg_alert_fade F7; scanner.py, prereg_scanner_book A1 |
| repeat (F8) | no short on a stock the channel alerted 1-7 calendar days earlier (multi-day runner; owner 2026-11-12 deep review). No-news: kept +2.54% vs repeats -1.01% (train), +2.55% vs -1.33% (held-out). Longs still trade these alerts | prereg_fade_repeat_days_2026-11-12 |
| borrow (2026-11-16) | no short unless the IBKR lendable list stamped on the alert (snapshot at most 3 h old) shows at least the shares the trade needs (its dollars / entry price); none, too few or unknown = not taken, no text, row `filtered` with the reason. Checked at the tested entry after news / beta / price, before the switch. Still an event: F8 counts it, the long book trades it, the forward record scores it. Why: of the 22 settled paper shorts, 9 fail this rule: 7 had no shares at IBKR (and were not shortable at Alpaca; +$1,207 on paper) and 2 had fewer shares than the trade needed (CHSN 300 of 1,102; CISS 2,000 of 2,243; +$839). Paper counted +$2,046 no account could have earned; the 13 real ones lost about -$5,031 against the book's -$2,985. The tested average (+1.1%) was measured WITHOUT this rule (no borrow history exists for 2020-2026), so live-vs-tested compares the borrowable part to the whole | owner 2026-11-16 (interview: "IBKR has shares"); fade.no_shares |
| size | 5% of book NAV per trade by default; text `SIZE 10000` sets dollars per trade ($500 to 25% of the book; raising needs a code). Runaway guards only: 40 open, 200% of the book short. No daily cap or loss stop (F6) | fade.py, owner 2026-11-09 |
| **fade switch** | **ON again since 2026-11-16 12:13 ET** (owner: "we need to see how they perform"; section 0). Was OFF from 2026-11-12 night (owner, option A after the adversarial validation, finding 20). Flag `fade_off` (absent or "0" = on, anything else = off). The off check runs at the tested entry after the news / beta / price checks, so an off row is exactly a would-be short: no order, no text, F8 still counts it, the long book still trades it. The forward record keeps scoring every alert. Back on only by the owner's word, under section 0 | fade.py OFF_FLAG, owner 2026-11-12 |
| **long switch** | **MEASURE-ONLY from 2026-11-17** (owner, decision 1B, `prereg_long_nowin_2026-11-17`): the book watches every alert; the long it would have opened is texted once as "LONG SEEN, not traded" and stored as `seen`; no position, in no total; the nightly settle scores what it would have made. Was ON 2026-11-16 12:13 ET to 11-17 (owner; section 0): 4 trades on 11-17, about -$182. Was OFF from 2026-11-13 (owner, option A "measure-only"): the long book loses in every tested slice (A2 training -2.09% per trade, win 14%; every time-of-day bucket, setup and stop width) and the owner's bull flag and BoS rules failed too. Flag `long_off` (absent or "0" = on, anything else = off): no new longs, no texts; open longs still exit and settle; the nightly long shadow keeps scoring every alert. Back on only by the owner's word for a rule that passed its test | long_book.py OFF_FLAG, owner 2026-11-13 |
| drift guard | nightly: a live-monitor alarm (one-sided CUSUM k 0.5 / h 5 sd vs the tested expectancy, or win rate below tested at p < 0.01 after 20 trades) halves that book's size for NEW trades (floor 25%); never raises size, never closes a trade; restored only on the owner's word. Fade and long book. Since 2026-11-12 night it also judges the fade's FORWARD record (every alert, frozen rule, SIP; tested +1.12%, win 57.3%): an alarm there cuts the fade book. Read one session late (the record is written 21:20, the digest runs 20:50) | sgt.learning.live_monitor, owner 2026-11-12 |
| long book (paper) | first long setup to fill per alert WHOSE 2R TARGET BEATS THE ESTIMATED COST (2026-11-17, owner decision 4: 9% of tested trades could not win, 0 real winners; `long_book.no_win`); stop, 2R target, 30 min; since A2 (2026-11-12): size x min(1, 2.68% / stop distance) and out at the next open when the fill candle closes below the entry (tested -1.88% vs -2.29% per dollar: still losing) | prereg_long_risk_2026-11-12 A2 |
| long texts (2026-11-18) | a pending long order is texted once when its setup's last candle closes, before the fill (`sgt.fast.long_armed`); the fill text follows about a minute later as before. Nightly, the official price at each text is stored beside the booked fill (`sgt.fast.text_px`) and shown in the digest. Booking unchanged. | owner 2026-11-18, option 1; section 5 |
| how often it looks (2026-11-18, owner) | the alert channel is asked for new posts every 15 s during the session (`sgt.fast.chan_poll`; before, only Telegram's own timer, about 60 s: alerts reached the book a median 27.7 s late). Long book pass every 15 s (was 30). Official-tape stop check every 30 s (was 60). Short monitor every 10 s (unchanged). Flag `chan_poll_s` sets the channel interval (0 = off). | owner 2026-11-18 |
| scenario label (2026-11-18) | every alert is labelled nightly from official bars with its place in the move: RUN band (early up to 33.6% above the day's low, middle up to 63.1%, late above) and at / off the high (`sgt.fast.scenario`, `fade_trades.scen_*`); shown in the digest for each traded alert. A LABEL: no book reads it. It exists so scenario rules can be judged on new alerts (`prereg_early_alert_fade_forward_2026-11-18`: are fades on early alerts the losing third? decided once at 300 new alerts). | prereg_scenario_map_2026-11-18 |
| trader's matrix (2026-11-18, owner: "take the trader's advice to heart") | every long text (armed, entry, seen) carries the trader's trend matrix: green conditions out of six on the 1, 2, 3 and 5 minute charts (MACD 12/31/10, EMA 34, RSI 14, Bollinger middle, Supertrend 10/3, PVT 15) and what is red on the 1-minute one (`sgt.fast.trend_matrix`). His rule is tracked on every long of the day, traded or watched, also after the book's own exit: when MACD turns red after having been green since the entry, or at the close, one text "TRADER'S RULE" with his exit price, stored in `long_trades.tr_exit_*` and shown in the digest beside the book's exit (`sgt.fast.trader_rule`). The book's fills, exits and totals do not read it. Free-feed candles: estimates. | owner 2026-11-18; prereg_trend_book_2026-11-18 |
| no cut trades (2026-11-18, owner) | a texted trade whose tested order has no official fill is scored as the order a real account would have sent at the text (long: first official print after the fill text, its stop and target on the full tape, a live red exit = out at once; short: first official minute after the live entry, 20% stop, 60 minutes), costs as always; void only when the full tape has no trade after the text. | section 0 |
| blocked alerts (2026-11-18, owner: option A) | the gates stay in the money book (news, hours, price $1-50, borrow, repeat, beta). Every alert they stop is scored nightly from official bars as the rule's own short (first regular-hours minute after alert + 10 s within 5 minutes, 20% stop, 60 minutes, costs and locate; `sgt.fast.would_have`, `fade_trades.wh_*`) and the site's alert list shows it beside the reason, with a table per gate: alerts stopped, average would-have, how many would have won, the sum at the size of one short. A MEASUREMENT: in no total, no text; a no-borrow short could not have been placed. A gate is lifted only by the owner, on these numbers. | section 0 |
| nightly checks against the tests (2026-11-20, red-day review) | two lines of the nightly summary, measurement only. (1) The long-calls ledger line ends with the share of same-length stretches of the model's 2018-2026 record that were as weak as the live ledger or weaker (`longonly.rarity`, record in `config/models/long_ledger_history.json`; from the third session). (2) "gates check": per choice gate (news, hours, repeat, beta) the stock-days it stopped and what those shorts would have made (`would_have.gates_line`; each stock-day once, by its first alert, as the book trades); a gate whose stopped shorts win by more than chance (5+ stock-days, 95% lower bound of the average above zero) reads "AGAINST the gate" with its tested figure and "reread now" at 50 stock-days. Neither line changes a rule: the registered stop and date decide the long calls, and a gate is reread with the owner under section 0 | red_day_fixes_2026-11-20.md |
| every channel alert listed (2026-11-19, owner: "yes") | the site's alert list also shows the channel alerts that never became a row: alert types the rules do not use (premarket high) and news tags with no headline, marked "not in the rules". Read from the channel's own history at page build (`trade_charts.channel_alerts`, `alert_feed.unlisted`); nothing is written to `fade_trades`, so no rule, count or repeat check sees them. | section 0 |
| long test size (2026-11-19, owner: "act on it") | until the alert long book is PROVEN (section 7: 300 settled live trades, 95% interval of the mean net above zero) one long puts at most $500 to work (x the risk weight x the drift scale; was about $5,000). Every long still trades, is texted and shown; texts say "test size; full size $X". Flag `long_probe_usd` sets another amount; junk never raises size. Why: on the official tape the rules win 15.6% of trades and need 32.6% (held-out 13.9% / 31.2%); 45% of trades stop out in the entry minute (-3.5%), the rest still lose (-0.9%); no stop, target or size shape closes that (tight-stop trades lose LESS per dollar than wide-stop ones, so the risk weight stays). The "cannot beat costs" skip of 11-17 is nearly inert (it tests the gross target against cost, not the net reward against the net risk) and is no loss-reducer: kept, not relied on. No further entry / exit / stop variants on these alerts (section 4). | long_review_2026-11-19; adversarial pass 2026-11-19 |
| long entry: base break (2026-11-19, owner: "explore the problem and find a fix ... add on top of the complexity and cases") | the live long book buys the BASE BREAK (L8, `patterns.base_break`): after the alert at least 10 minutes in a range of at most 4% as the free feed shows it (8% until 2026-11-19 night: the feed carries about 1% of the volume and showed bases that are not bases on the tape), then a 1-minute candle closes above that range and above session VWAP, within 60 minutes of the alert's start bar; buy the next open, stop under the whole base, 2R target, 30 minutes, no red-candle exit (`rules = B1`). The bull flag breakout (L5v2) is also taken; first to fill per alert. The one-minute setups (first red candle, break of structure, halt reopen) are no longer bought live: 45% were stopped in the entry minute, 16% won, -2.05% / -2.32% a trade; they stay in the nightly shadow so both entries are compared on the same alerts. Base break on past alerts: 36% / 33% wins, -0.79% / -1.12% a trade; seen on the free feed and traded on the tape -0.82% / -1.29%. Still a loss after costs: test size until proven. About two alerts in three form no base and get no long (the old book lost -2.44% on those) | `docs/findings/long_cases_2026-11-19.md` (exploration, not a pre-registered pass) |
| sources for every alert (2026-11-19, owner: "connect to reddit and news articles and sources") | within seconds of EVERY alert row (traded or not, any reason) the free sources are read as of the alert and stored on it: company news before the alert and its kind (offering, earnings, clinical / FDA, deal, analyst, other, none; Alpaca / Benzinga), SEC filings (offering filed in 30 days, 8-K today; EDGAR), StockTwits message counts, Reddit mentions (ApeWisdom). Before, these ran only inside a short's entry text: 6 of 188 alerts from 11-12 to 11-19 had them and the long book used none. Shown: a line on the long entry text, a column in the site's alert list, and "longs by case" (company news / none / unknown) in the nightly summary. A record for scoring trades by case: it gates nothing and sizes nothing. X is not read here (it costs money per lookup; it stays on the short's entry). The news read has its own columns (`ctx_news_own`, `ctx_news_earn`, `ctx_head`) because `news_own IS NULL` is how the short's news gate knows it has not judged an alert. Bounded: 3 alerts a pass, 12 s per alert, only alerts under 10 minutes old; a source that does not answer is unknown, never "no news" | `sgt.fast.alert_context`; `tests/fast/test_alert_context.py` |
| long cost cap (2026-11-20, owner: "A add", after the SVRE loss; `prereg_long_cost_cap_2026-11-20`) | the long book does NOT buy a fill whose estimated round-trip cost is above 1% (`long_book.costly`; with the gapper spread model: a stock under $5 bought before 10:30 ET). No armed text, no LONG text; the alert's long is recorded as `costly` with its entry, the alert gets no other long (as in the test), and the nightly settle scores what it would have made on the official tape (in no total). Shown: on the site's alert list ("long not bought: trading cost above 1%" with the would-have result), in the replay lab, and in the nightly summary (the day's skipped longs; a running line "long cost check" against the tested -1.6%, reread with the owner at 50). Why: the long rules earn the same before costs in every cost band, so the dearest trades lose the most: bot replay -1.24% (n 111) against -0.53% (n 395) on training, -1.58% (n 33) against -0.61% (n 117) held-out (p 0.17; November's 21 trades the other way). It makes the book lose less, not win. The long texts quote the kept trades' record from this date (-0.5% a trade over 395, 34% wins) |
| no long while our short is open (2026-11-20, the owner's rule after JMIA; `prereg_long_while_short_2026-11-20`; live by the owner's merge of its PR) | the long book does NOT buy a fill on a stock whose fade is open at that moment (`long_book.short_open`: a `fade_trades` row of that stock and session with status open). No armed text, no LONG text; the alert's long is recorded as `short_open` with its entry, the alert gets no other long (as tested), and the nightly settle scores what it would have made (in no total). Shown on the site's alert list ("long not bought: our short on it was open"), in the replay lab and in the nightly summary (the day's skipped longs; a running "long short-open check" against the tested -1.5%, reread with the owner at 50). Why: one account cannot hold both sides of one stock (the buy would close the short); bot replay, longs taken while the short is open -0.95% (n 179) against -0.54% on training and -1.47% (n 64) against -0.35% (n 86) held-out, p 0.08 (PASS as registered, not proof). With the cost cap about half the longs remain: -0.26% / -0.23% a trade (about +0.4% before costs); the long texts quote that record (-0.3% over 255, 37% wins). Less loss, no profit |
| long entry moment (2026-11-20, owner: "the main thing was being able to get in at the right time"; `long_entry_timing_2026-11-20.md`; live by the owner's merge of its PR) | a base break is BOUGHT by the paper book when its candle closes, at that candle's close (`long_book.at_close`: the alert's only pending long order, seen within 90 seconds of the close). **Effective since 2026-11-27 (long-live-entry-v2, owner): the 90 s window is unchanged, but a buy also needs every closed minute since the close to be a candle the book holds, so on the free feed a break seen 60 to 90 s after its candle closed is NOT bought at the close (nothing recorded; the feed's next candle decides, the old path). A buy at the close now happens only when the break is seen less than 60 s after the close: the last 30 s are not equivalent to the window as approved on 2026-11-20. How many buys used to fall there has not been measured.** Until then the book booked the buy only when the feed's next candle had closed: every live long was booked and texted 62 to 88 seconds after the minute of its price. One LONG IN text at the candle close ("Break candle closed HH:MM:SS ET (Ns ago): buy at market now") replaces the heads-up text plus a LONG IN a minute later. The official result is the same market order on the tape from the minute the candle closed; the cost cap, the short-open rule, the no-win check and measure-only apply at that moment. Seen later than 90 seconds, or with another long order of the alert pending: the old path (the feed's next candle; the heads-up text still goes out). Why: on the 403 training base-break trades the same buy one minute later made 0.46 points less per trade (-0.67% against -0.24%; before costs +0.08% against +0.51%); an earlier buy (a buy-stop at the base top, no close needed) is worse (-0.48% a trade, 57 failed breaks at -3.0%); and the break candle's close is nearer the tape's price than the feed's next open (0.43% against 0.61% off). Training events only, no held-out run: this places the tested order on time, it is not a new rule, and it would not have turned the three losing longs of 2026-11-20 |
| long entry price (2026-12-09, owner; label `long-offer-entry-v1`) | the LIVE paper long is priced from the offer one exchange (IEX) shows at the booking, read once, before the booking: `est_entry` is that offer, the signal price is kept apart (`ref_entry`), and the row carries the quote's source, time, age and displayed size (`priced`). Size is the existing risk budget with the stop distance measured from the offer, then cut to the shares shown (shares beyond the displayed size are not priced and are not in the paper long). Stop and target stay the setup's own (the target is 2R from the signal price); the exit rules compare with the signal price as before. A quote that is missing, crossed, without a time, more than 60 s old (the owner's interim limit of 2026-12-09, decision D1; 90 s before its deploy, a number copied from the short book's last-trade bound; each pricing record carries `age_limit_s`; reviewed by quote counts only, `long_offer_entry_corrections_2026-12-09.md` section 2) or showing no shares = the setup is recorded `over` with class `unpriceable`, decided once, no text, never the candle close; an offer at or under the stop is recorded invalidated, at or above the target expired. No minimum reward-to-risk. The live estimate of a long priced this way is charged the EXIT half of the modeled spread only (`long-offer-cost-v1`, written on the row as `cost_rule`; a row without it keeps the round trip it was texted with). The settled replay (official candles, the registered calculation, entry at the signal price) and the execution model are unchanged, and the texts name the settled figure as the rule replay beside the offer-priced estimate; replays of the tick loop book at the signal price as before | owner 2026-12-09; `long_book.price_entry`, `long_quote.offer`; tests/fast/test_long_offer_entry.py |
| approval | not ARMed: enters at the tested time, text carries "NO <code> = exit now" (F5) | prereg_alert_fade F5 |
| confidence | 100 x P(trades like this are profitable on average): news x time of day, 38-99 | prereg_fade_news A2 |
| texts | trade card, news, SEC filings, StockTwits buzz, X buzz (counts exact; newest-10 sample; <= $0.055 per alert), Reddit buzz (ApeWisdom 24h mentions, free), chart read, borrow, TradingView link | fade_texts.py, xsocial.py, reddit.py |

## 3. What actually drives results (the knowledge)
1. **News kills the fade.** News-type alerts or company news: +0.00%/trade train (n 1,107), -0.37% held-out (n 277).
   No-news alerts: +1.84% / +1.97% and all of the profit. Real news gives buyers a reason; hype without news reverts.
   (Owner decision 2026-11-06: keep trading news alerts; confidence shows 38-66 for them.)
2. **Time of day.** Per trade: before 11:00 +0.58% / +0.39%; 11-14 +1.63% / +1.89%; after 14:00 +2.33% / +4.04%
   (train / held-out). Morning alerts are two thirds of the trades and the weakest.
3. **The drop starts at the alert and plays out over about an hour.** 15 min +0.18%, 30 min +0.65%, 60 min +0.97%,
   90 min +1.14%, 2 h +1.05%, to the close +0.75% (train). Entering 2-4 minutes late loses most of the edge.
4. **Squeeze-then-fade.** These stocks bounce hard inside the hour and then fall again. Any rule that reacts to a
   bounce (trail, VWAP, EMA cross, failed pullback, breakeven) covers right before the second leg down.
5. **Re-alerts mark the squeeze top.** A third of fades get re-alerted during the hold (on new highs); they lose
   -4.6% if held but -5.9% if covered at the re-alert. A repeat alert an hour later means a sustained run: fading
   it loses -3.19%/trade, and buying them lost -2.43% on the sealed test: no stable direction. Trade the first
   alert only.
6. **Hindsight always finds an exit.** 84% of fades show at least +3% profit at some point in the hour (75% show +5%).
   A chart review of any loser will find a "best exit"; that is not a rule.
7. **Underwater trades that come back usually keep falling.** Fades that went 5% against us and returned to the entry
   then earned +2.30% (train) / +4.21% (held-out) more by holding.
8. **The stop is a trade-off, not a free fix.** No stop +2.31%/trade on train but with -78% worst cases; 10% stop
   +0.74%, 20% stop +1.47%, 30% stop +1.74% (exploration on train): a tighter stop halves the edge. About 25% of fades lose more than 15%. RAYA (2026-11-06) was stopped at the top of
   its squeeze and fell back below our entry 15 minutes later.
9. **Borrow is the real-money question.** Names Alpaca can short lost -0.55%/trade held-out; live stamps show the
   biggest winners (CRIS, AEHL) had zero IBKR shares. Decided at forward n >= 300 on the IBKR-borrowable subset.
10. **Chart signals carry no edge here.** EMA 9/21 cross (46,711), RSI, MACD, PSAR, PVT, VWAP, the trader's full
   setup, 30+ signals in a learned model: about 0 before 0.7-1.4% costs. Shown in texts, never filters.
   On alert longs the trader's five rules pick WORSE trades: all true -3.13% vs -2.02%
   (`prereg_trader_rules_long_2026-11-12`). 9/21 cross at its EXACT price (69,720): -0.87% net; on prints
   with 3x volume (7,608): -0.71%; a minute later: 0.05% (`prereg_ema_instant_volume_2026-11-18`).
   Shorting while EMA 9 > EMA 21 IS the fade: 92-97% of alerts have 9 > 21 at entry, and those shorts made +0.73% /
   +0.94% (no-news +1.42% / +1.31%) train / held-out; buying there is the losing side (-1.65%, L1).
11. **The edge is the channel's selection, not the price pattern.** Spikes we detect ourselves (5% in 5 min, 5x
   volume, new high; 517 in training) fade only +0.11% before costs, -1.23% after; the 4% the channel also alerted
   earned +4.7% (`prereg_self_fade_2026-11-06`). The book depends on that channel staying as it is.
12. **Price matters, and it is not where you would guess.** By entry price (train / held-out): $1-2 +2.4% / +2.1% per
   trade (about two thirds of all profit), $2-5 +0.2% / +0.2%, $5-10 +0.9% / +1.2%, $10-50 +0.3% / +0.8%. A $0.02/share
   locate still leaves $1-2 fades at +1.4% / +1.2%. Descriptive (found after looking), so forward-only if used.
15. **Jumpy beats calm.** Pre-alert 1-minute volatility (last 30 bars) sorts fades cleanly: calmest fifth -1.32% /
   -1.18% per trade (training / held-out), jumpiest fifth +3.64% / +4.86%; holds in every time-of-day bucket, price
   band and news group, 15 of 18 months. Found after looking -> forward shadows `calm skip` and `vol up`
   (`prereg_fade_calmskip_2026-11-08`). Inverse-volatility sizing (the textbook version) is rejected.
19. **Two red weeks mean nothing; check for look-ahead first.** Even with the edge intact 36% of 2-week windows are
   negative (45.5% of days). A promising split (entering at a fresh high: -0.59% vs +1.99%) used the entry bar's own
   high, which happens after the entry: with point-in-time data it vanished.
20. **November 2026: the fade stopped working, and it is not a bug.** Forward record (every alert, same code and same
   channel-history source as the held-out test) Nov 2-12: **-3.44%/trade, win 39%, n 61**, against 57-58% wins in
   every held-out month; a 9-session stretch of held-out days is this bad 1.1% of the time (session bootstrap). Live
   paper agrees (21 trades, -3.39%). Adversarial validation 2026-11-12 night: an independent re-implementation from
   raw data reproduced held-out 764/764 and November 61/61 trades exactly; a red-team found no look-ahead or
   survivorship bias >= 1%/trade. November alerts look the same (type,
   price, cost, timing); only the outcome flipped: gross +2.52% -> -1.60%, stopped 25% -> 33% (no-stop hour still
   +2.33%). The held-out mean was thinner than it looked: September -0.15% after costs, the +1.1% rests on July and
   October. Reading: real-but-gone or a long bad patch; undecidable at n 61. The live drift guard missed it because it
   watched 7 live no-news trades; on the forward record its win-rate test would have alarmed on 11-10. Action: shorts
   OFF 11-12, ON 11-16 (section 2); guard: forward record (6).
18. **Real stop fills cost ~1% per stop; only no-news alerts survive them.** SIP trades at every historical stop:
   slippage +0.82% / +1.44% mean (median ~0.35%). Net with real stops: no-news **+1.70% / +1.77%** (lower bounds
   +0.88% / +0.47%), news **-0.20% / -0.60%**; with a 1.5% locate no-news stays +0.70% / +0.77%
   (`prereg_fade_stop_slippage_2026-11-09`). Longs on the same alerts all lose (`prereg_long_family_2026-11-09`), including the trader's setups:
   first red candle, bull flag breakout, break of structure, halt reopen (`prereg_long_setups_2026-11-10`).
17. **Halts right after the alert were a live-only loss.** The tested rule enters at the first bar after alert + 10 s
   within 5 minutes; a halt means no such bar, so the backtest never traded those alerts, but the live book shorted
   the last pre-halt print. Those events: -4.9% / -7.4% per trade, median -21% (5-8% of alerts). Corrected for live
   semantics the pooled edge was +0.86%, not +1.01%. Fixed 2026-11-09: live entry = tested entry (OMH review,
   `prereg_fade_halt_audit_2026-11-09`).
16. **Our cost model matches real spreads.** Real quoted bid/ask at entry and exit for 2,925 tested fades: round trip
   0.85% / 0.87% vs 0.90% / 0.89% modelled; net +1.18% / +1.33% at real spreads.
   The edge is not a cost illusion; borrow/locate is the open cost question.
   Resting limit exits do not beat the spread: fills save +0.58%, misses cost -0.59% (queue model, finding from
   `prereg_fade_passive_exit_2026-11-08`).
14. **Losing streaks do not predict the next fade; do not stop after losses.** After the day's last two known results
   were losses, the next fade earned +2.18% (training, n 205) / +2.53% (held-out) vs +0.86% otherwise; a daily breaker
   costs ~1.3% per session. (`prereg_fade_dayflow_2026-11-08`).
13. **Sizing by a model's ranking may help** (dev +2.37%/session, held-out secondary +8.31%), but forward evidence so
   far is negative (n 34). In shadow until n >= 300.

## 4. Rules tested and rejected (do not re-test without a new reason)
| idea | train per trade (champion +0.97%) | held-out (champion +1.12%) | file |
|---|---|---|---|
| trailing 5% stop | -0.18% | -0.50% | prereg_fade_exits_2026-11-05 |
| two-line exit (11-17): cover X% off the low while under the entry; X 5/10/15% | -0.21 / +0.40 / +0.47% | -0.57 / -0.24 / +0.32% | prereg_fade_profit_lock_2026-11-17 |
| half-time cut (11-17): leave a short losing at 20 / 30 min | +0.91 / +0.86% | +1.00 / +0.97% | prereg_fade_time_cut_2026-11-17 |
| timing maps (11-17): leave a winning short once its low is 5-20 min old; LONG 0-90 min after the alert | +0.29..+0.84%; longs -0.95..-3.17% | not opened (0 of 39 cells) | prereg_timing_maps_2026-11-17 |
| skip a stock already alerted before the open that day (11-17) | fresh +2.81% vs warm +1.63% (p 0.24) | not opened | prereg_fade_premarket_warm_2026-11-17 |
| sell limit 2-10% above the first print, else market | +0.53% .. -0.36% | +0.19% .. +0.32% | prereg_fade_limit_entry_2026-11-17 |
| enter at alert + 10..60 s instead of the next bar | +0.49% .. +0.82% | not opened | prereg_fade_entry_seconds_2026-11-17 |
| LONG from the alert day's close, overnight to 5 days | -1.1% .. -6.3% | not opened | prereg_alert_after_day_2026-11-17 |
| regime gate: no fades after a poor prior 5 sessions (win share < 50%, or mean net < 0) | skipped -0.24% / +0.47% (n 511 / 924): gate +0.05% / -0.19% per trade (p 0.36 / 0.83); no memory (lag-1 corr +0.06) | not opened; Nov 2026: skips 5 of 10 sessions (skipped -4.7%) | prereg_fade_regime_gate_2026-11-13 |
| LONG: owner's Clean Bull Flag Finder (exact port, EMA 9 > 21, whole session); 2R / 30 min, or hold while 9 > 21 | -1.60% / -1.78% (n 5,250 / 4,661; stopped at the flag low 55%); strength >= 75: 68 trades, noise | not opened; Nov 2026 -1.42% / -1.22% | prereg_bull_flag_finder_2026-11-13 |
| LONG: break of structure (pivot 5) while EMA 9 > 21; same two exits | -1.45% / -1.56% (n 5,017 / 4,531). Bar after a BoS: up 1%+ 21.4% vs 17.3% usual, mean +0.08%: true, a tenth of the cost | not opened; Nov 2026 -0.13% / -0.04% | prereg_bos_ema_2026-11-13 (A1, owner's Pine script: -1.45% / -1.59%) |
| cover on VWAP reclaim | +0.52% | +0.22% | same |
| cover on EMA 9/21 cross up | +0.68% | +0.99% | same |
| 15% profit target | +0.23% | +0.37% | same |
| hold 2 h / to close | +1.05% / +0.75% (n.s.) | +0.98% / +0.63% | prereg_fade_hold_2026-11-05 |
| learned exit (model at 10-50 min) | +0.81% (vs +0.92% same window) | - | prereg_fade_exit_learn_2026-11-06 |
| wait for breakdown + failed bounce | -0.08% | +0.24% | prereg_fade_confirm_2026-11-06 |
| cover when a pullback fails | +0.87% | +0.07% | same |
| breakeven exit after 5% underwater | +0.38% | +0.01% | same, addendum B |
| half at +3% / +5%, rest at breakeven | -0.50% / -0.16% | -0.67% / -0.48% | same, addendum C |
| enter 2 / 4 minutes late | +0.14% / -0.21% | +0.28% / +0.61% | prereg_fade_challengers_2026-11-04 |
| skip-filter model v1 | total profit not higher | - | prereg_fade_meta_2026-11-04 |
| SEC filings split (8-K today, offering 30 d) | no reliable split | flips sign | prereg_fade_filings_2026-11-05 |
| fade the channel's later alerts (repeat after 60 min) | -3.19% (n 402) | not scored | prereg_fade_later_alerts_2026-11-06 |
| BUY the channel's later alerts (from the short result) | +0.92% (one month = 61%) | **-2.43%** (n 147, sealed test) | prereg_later_long_2026-11-06 |
| cover when the channel re-alerts during the hold | +0.56% | +0.75% | same, addendum A |
| skip fades when small caps are risk-on (IWM >= +1% at entry) | risk-on fades did BETTER (+1.50% vs +0.94%) | n.s. | prereg_fade_mood_2026-11-06 |
| inverse-volatility sizing (smaller in jumpy names) | +0.17% per $ vs +0.97% | +0.37% vs +1.12% | prereg_fade_volsize_2026-11-08 |
| timed exit as a limit at the bid (2 min, then market) | queue model -0.00% (bars said +0.25%: fill artifact) | -0.06% | prereg_fade_passive_exit_2026-11-08 |
| LONG every alert (5% stop, +5% target, 15 min) | -1.65% (51% stopped) | -1.72% | prereg_long_family_2026-11-09 |
| LONG calm alerts (quintile that loses as a short) | -0.87% | -1.11% | same |
| LONG the reopen after a halt | -2.12% (63% stopped) | -3.52% | same |
| LONG first red candle (next open / break of its high) | -1.19% / -2.44% | -1.27% / -2.36% | prereg_long_setups_2026-11-10 |
| LONG bull flag breakout (5% pole, 2-4 bar flag, >= 2 red, <= 50% retrace, lighter volume) | -1.72% (gross -0.82%) | -1.55% | same |
| LONG a break of structure (close over the last swing high after a higher low) | -1.85% | -2.72% | same |
| LONG the first red candle after a halt reopen | -1.87% / -2.83% | -0.19% / -7.01% | same |
| SHORT failed bull flag (break below the flag low) | -1.38% | -0.74% | same |
| bull flag v2 (owner-graded: pole >= 10%, no gaps, new high of day, flag lighter than the push): LONG breakout / SHORT failure | -2.05% (n 199) / -1.85% (n 556) | not opened | prereg_flag_v2_2026-11-10 |
| BUY a sudden drop we detect (-5% in 5 min, 5x volume, new low; 20% stop, 60 min) | +0.32% (gross +1.07%; lower95 -0.39%, 2nd half -0.09%, top month 57%) | sealed | prereg_flush_long_2026-11-10 |
| BUY a big sudden drop (>= 10% in 5 min; from the row above) | +1.06% (seen, n 95; 2nd half -0.72%) | **-2.15%** (n 87, decided here) | prereg_big_flush_2026-11-10 |
| LONG book: sell half at the 2R target, trail the rest under the latest swing low (owner's GEVO note) | -2.42% vs live -2.29% (n 2,242; diff p 0.97); whole runner -2.55%, trail from entry -2.40% | not opened | prereg_long_runner_2026-11-11 |
| LONG book gated by the trader's five rules (9/24 EMA, 5x volume, MACD hist > 0, PSAR green, over VWAP) | kept -3.13% vs skipped -2.02% (n 546 / 1,696; p 0.997) | not opened | prereg_trader_rules_long_2026-11-12 |
| LONG the trader's own entry on alerts (fresh 9/24 cross + the other four, 30 min) | +0.60% but n 15 (p 0.075 vs book; no stop -0.67%) | not opened | same |
| LONG book: hold a 2R winner while MACD is positive (trader on GEVO) | -2.50% vs -2.29% (p 0.96); target trades +7.41% vs +8.78% | not opened | same |
| LONG book: skip stops wider than 7.09% (owner, POAS 11-12) | kept -2.01% vs skipped -3.44% (p 0.033 > 0.0125) | not opened | prereg_long_risk_2026-11-12 |
| LONG book: size by risk, w = min(1, 2.68% / stop distance) | per $ -1.96% vs -2.29% (p 0.004) | -1.96% vs -2.37% | same: passes, still losing |
| LONG book: sell at next open when the fill candle closes below entry (owner, POAS/ZDGE) | -2.09% vs -2.29% (p 0.007) | -2.22% vs -2.37% | same: passes, still losing |
| LONG book: both together (risk size + red-candle exit), adopted 2026-11-12 | per $ -1.88% vs -2.29% (p 0.002) | -1.91% vs -2.37% | same, A2: ADOPTED, still losing |
| LONG book (A2): breakeven stop after +1R (owner, RETO 11-12) | per $ -1.86% vs -1.88% (p 0.12; 162 of 2,242 changed) | not opened | prereg_long_breakeven_2026-11-12 |
| LONG book (A2): only on repeat alerts (multi-day runners) | per $ -1.78% vs first-time -1.91% (p 0.20) | not opened | prereg_repeat_regime_2026-11-12 R1 |
| fade (F8 kept): skip after hot-tape days (prior session > 9 alerts) | hot +1.72% vs not +2.90% (p 0.14); hot still profitable | not opened | same, R2 |
| fade (F8 kept): skip 5-day price runners (> +14.2%, split-adjusted) | runners +2.69% vs kept +2.49% (p 0.57); without F8 runners lose (77% are F8 repeats) | not opened | prereg_price_runner_2026-11-12 |
| LONG book: skip fills opening > 1R above the trigger (RETO) | 1 of 2,242 on SIP bars: an IEX-bar effect, not a rule | - | same |
| fade: cover when a bull flag breaks out (buy-stop at the flag high) | +0.09% per fade vs plain | +0.05% (p 0.38; no-news 0.00%) | prereg_fade_flag_2026-11-10 |
| fade: skip when a bull flag completed in the 15 min before the alert | skipped -0.87% (p 0.17) | skipped +2.91% | same |
| stop for the day after two losses | skipped +2.18% | +2.53% | prereg_fade_dayflow_2026-11-08 |
| skip after >= 3 fades in 30 min | +0.07% skipped (n.s.) | +1.65% skipped | same |
| fade our own spikes (no channel) | -1.23% (n 517) | sealed | prereg_self_fade_2026-11-06 |
| fade: re-short after its stop | -0.00% (n 170; 86 stopped again) | not opened | prereg_post_stop_reentry_2026-12-07 |
| other: trader rules, ORB, crypto C1/C2/C2M, earnings, large-cap intraday | all FAIL | | docs/findings |

- **Shorting the day's large gainers where shares are listed (`gainer-reversal-lendable-v1`, 2026-12-26): NOT
  ESTABLISHED, closed.** Registered, gated on 16 months of prices (2,379 events: +2.2% net after one session, +6.1%
  after five, a gate and not evidence), then read once on 29 sessions with the lender's list in hand and standing
  quotes. Of 124 gainers 65 were lendable and unrestricted (100 needed); they made -4.4% net after one session and
  +2.2% after five (lower bound -3.1%, five trades carry it, 22% recalled). The 35 that could not be borrowed fell
  25.6% in five sessions on closes. Same wall as the high-fee cohort and the price-test variant: the fall is where
  the shares are not. Do not re-test another threshold, horizon or filter on these samples.
  `docs/findings/prereg_gainer_reversal_lendable_2026-12-26.md`.

- **The daily model's down-day long calls on 80 large caps it never saw (`downday-fresh-v1`, 2026-12-26): FAIL, one
  of two tests met.** The calls beat the same session's plain dips by +0.100% (lower bound +0.006%, 1,147 sessions):
  the model picks on unseen stocks. Their session mean net of 4 basis points, +0.115%, has a lower bound of -0.017%,
  half the total from five sessions, and is gone at about 15 basis points of cost. No variant on this sample; the
  megacap forward ledger keeps 2027-04-30. `docs/findings/prereg_downday_fresh_names_2026-12-26.md`,
  `docs/findings/alpha_research_plan_2026-12-26.md`.

## 5. Loss reviews (each: facts, classification, lesson, test)
| trade | facts (official bars) | classification | lesson / action |
|---|---|---|---|
| RAYA 2026-11-06 -20% | alert during a LULD halt; live "entry" $1.425 was a stale print, real reopen $1.52; stop at the squeeze top, back below entry by 10:01 | execution bug + news trade + stop trade-off | stale-quote guard shipped; 3 exit/entry ideas tested, all lose |
| SERV 2026-11-06 -2.4% | +2.8% at 10:33, ground up, 60-min exit | rule loss, news trade | partial-profit idea tested: -0.50%/trade |
| STAK 2026-11-06 -2.3% | +4-8% for 40 min, rebound at 11:07 as the timer fired; rose to -9.6% after our exit | rule loss (timer saved a larger loss) | same |
| OMH 2026-11-09 -23% (live est) | alert 09:38:18, live short $27.04 at 09:38:33; LULD halts 09:39-09:47 and 09:55-09:58; reopened $32.80 over the $32.45 stop; live cover $33.33 (1-min monitor after the halt). Officially void (no tested entry bar within 5 min). Not shortable at IBKR / Alpaca | execution divergence (live entered where the rule cannot) | live entry aligned to the tested bar; halt audit: such events -4.9% / -7.4%; "Confidence 98" relabelled as win chance 57% |
| NWGL 2026-11-09 -20% (live est) | alert 10:25:37; short $4.38 at 10:26:31 (54 s); already +15% in 5 min, 14% over VWAP, RSI 75, 5x volume; stopped 6 min later; no halt; IBKR 0 shares | rule loss (stop), no-news | none new: 'wait for a breakdown' tested -0.08%/trade |
| FISN 2026-11-09 -20% (live est) | live entry $2.32 was a STALE IEX print: SIP traded $2.41-2.44 that minute; the live stop ($2.78) came from it (tested stop ~$2.92) | execution (stale thin-IEX price) | live entry now needs a print inside the tested bar (F6 branch); IEX-only stops lag on thin names -> paid SIP feed before real money |
| CKX 2026-11-09 +15.6% (live est) | news trade (company news), spike failed and broke down | rule win, news | no-news rule (F6) would have skipped it; news fades -0.20% / -0.60% over 1,384 trades; partial-profit idea tested -0.50% |
| AMIX 2026-11-10 -21.8% fade and -21.8% scanner (official SIP) | alert 09:42:25, no news; shorted 09:43 (fade) and 09:44 (scanner spike); stopped. Beta 4.8 | rule loss under the rules then live; rule F7 (no shorts at beta >= 3) went live 11:45 the same day and the scanner had no beta rule | F7 would have skipped the fade; scanner amendment A1 skipped it too, then A2 paused the scanner (owner: longs first; spikes still scored nightly) |
| RETO 2026-11-12 short -21% (live est) | alert 09:46:49 (resumed); short $8.10 at 09:47:43, a real post-alert print inside the SIP 09:47 bar ($8.00-9.12), not a pre-halt print; then 5 LULD halts in 40 min, stop | rule loss (stop); resumed alerts are the BEST fade cell (+3.16% held-out, n 218) | none: skipping resumed alerts is contradicted |
| POAS 2026-11-12 short skipped | SIP traded 981k shares in the 09:36 entry bar; live saw no usable IEX print until the 90 s stale guard (halt 09:37); tested short would have stopped ~-20% | live/test divergence (saved a loss) | log quote-attempt times [VERIFY cause] |
| Longs 2026-11-12: ADXN, XLAB, POAS, RETO | live IEX est +6.0 / +5.9 / -13.2 / -10.7%; official SIP replay -3.0 / -4.3 / -13.2 / +11.0% (ADXN, XLAB same-bar stops on SIP; RETO filled 8.82 on SIP, not 9.33) | book as tested (-2.29%); IEX texts disagree with SIP per trade on halting names | lessons tested: prereg_long_risk (risk sizing and red-fill-candle exit pass, still losing) |
| XLAB 2026-11-12 short -20.9% (live est, ~-$1,045) | alert 11:43:10 (gaining_momentum); short $1.29 at 11:44:13 (tested: the 11:44 open $1.28); a 45-minute grind up on rising volume to $1.58, stop 12:29; borrow fee 481%, dilution filing flag, 18.5% over VWAP, RSI 80, EMA 9 > 21 | rule loss (stop): the rise came after the entry | the note's lessons are tested: exit when price reclaims the entry (+0.87% / +0.07% vs champion), tighter stop (10% halves the edge), dilution filings (flip sign, prereg_fade_filings); EMA 9 > 21 at entry is where the fade's profit is (finding 10) |
| POAS 2026-11-19 long, about -5.6% (live est; official at the settle) | alert 09:42:04, one minute AFTER the day's high ($4.77 at 09:41); the stock was already down 28% in three minutes. Rule L4a bought the open after the first red candle at or after the alert's start bar: that candle was the start bar itself (09:43, the third red minute in a row). In $3.41, stop $3.26 (the red candle's low on the free feed); the official tape traded $3.26 ten seconds into the entry minute. Halted 09:45 to 09:50, reopened $3.06, squeezed to $4.69 by 09:53. Company news ("responds to unusual market activity"); the short was barred by the news rule. | Rule loss: the rule did exactly what is written. Stopped in the entry minute, like 68% of L4a trades in the test. | Suspected flaw, tested the same day on the 1,598 first-red-candle trades of the training sample (descriptive, held-out not read): the rule never asks that the stock ran UP before the red candle. It does not matter: red candle = the alert's own start bar -2.07% a trade (14.6% wins); at least one green candle after the alert first, the "proper" pullback, -2.39% (13.2%); already falling into it -1.64%; within 2% of the day's high -1.37%; more than 10% under it -2.20%. Every cut loses, the corrected definition slightly more. No rule change. |
| GP 2026-11-19 long, -2.7% live est, about -1.7% on the official tape | alert 11:37:54, in the minute of the day's high ($3.19 at 11:37, after +9.6% in three minutes). Rule L4b: buy-stop at the high of the first red candle (11:39, a 3-cent candle on the free feed: high $3.10, low $3.07). Filled $3.10 at 11:40 at full size ($4,925); stop $3.07 (1.0%), target $3.16 (+1.9%), round-trip cost about 0.8%. Official high after the fill $3.14; the official tape traded the stop at 11:44:16. The free feed had NO trade from 11:42 to 11:44 and opened 11:45 at $3.04, so the live book booked the exit at $3.04. Alerted in the prior 7 days: the short was barred by the repeat rule. | Rule loss + a free-feed pricing gap (the reviewer's "execution issue"): the texted loss is about one point worse than the official one will be. | The 3-cent stop at full size is what the test size (section 2, 2026-11-19) answers: $500 instead of $4,925. Red candles whose range is 1 to 2 times the cost: -1.59% a trade in training (n 80), not worse than the rest (-2.2%): no skip rule follows. The intraday estimate can be off by a point either way on a thin minute (here against us, on MRKR for us); the nightly result uses the full tape. |
| MRKR 2026-11-19 long, +3.1% live est (a win; listed because the day was reviewed whole) | alert 11:53:36 in the minute of the high so far ($1.35). Rule L4b on the 11:55 candle, which was RED on the free feed ($1.31 to $1.305 on a handful of trades) and GREEN on the official tape ($1.31 to $1.32). In $1.31, stop $1.29, target $1.35, reached 11:57 on the official tape (the free feed showed it at 11:59, $1.36). | Rule win on a setup that existed only on the free feed. | Same lesson as `prereg_long_feed_replay_2026-11-18`: the free feed changes WHICH trades are taken (live-style -1.34% vs official-tape -2.07% a trade); only a full real-time feed removes that. All four alerts of the day (with NCPL, armed twice, never filled) came in the minute of the spike's high or after it; three of the four stocks were lower 15 minutes later. That is the channel's nature and the short book's premise, not a defect to tune. |
| 2026-11-19 longs, OFFICIAL (settle 20:40 ET): POAS -6.76%, GP -1.70%, MRKR -1.31% (the phone said +3.1%: its target was a free-feed print; on the tape the fill candle closed red and the rule sold at the next open) | all three bought by the one-minute setups (first red candle), before the base break went live at 17:36 ET. The whole bot replayed on the same alerts with the base break: POAS no trade (no base formed), GP -4.3%, MRKR -5.6%, NCPL -0.5%: also a red day | rule losses of an entry already replaced; under the new entry two of them are thin-feed losses (the feed's base was narrower than the tape's) | the bot replay of all history and of November (`long_bot_replay_2026-11-19.md`): new logic about a third of the old dollar loss, never a profit; base width cap 8% -> 4% the same night (section 2) |
| restated 2026-11-19 (owner: the three trades cut before the no-cut rule): VTSI 11-13 long -0.73%, NTCL 11-05 short -21.4%, OMH 11-09 short -21.2% | booked as the order a real account would have sent at the text / at the live entry; both shorts hit the 20% stop | VTSI: thin-feed no-fill; NTCL: official price under $1 at entry (outside the rule's band); OMH: shorted into a halt (fixed 2026-11-09) | no rule change: each cause was already closed; the totals now carry them |
| 2026-11-19 the whole day red (owner: "not a single one green"): megacap long calls -2.54%, megacap -1.83%, megacap 15 -2.58%, overlay -2.77%, 60/40 -1.11%, longs -$351, fades no trade | all 21 large caps fell (average -2.80%, none up; fifth falling session in a row, about -8%). The model had made 9 long calls: -2.95% on average, the market's own move. Every book that held anything held it long; no book earns from a falling market (model shorts +0.01% a call tested). Fade: news and hours gates kept it out of five losing shorts (POAS -21.8%, MRKR -15.5%, VIVS -10.0%); the repeat gate kept it out of NCPL +6.0% and GP +2.7% | market day on long-only books; a known tail of the model's dip-buying (9+ call days: 73 in its record, average +0.91%, every call lost on 6, this bad on 3). Found on our side: the paper book swings about twice the equal-weight ledger that decides it (-2.54% against -1.28% on the same calls) | `red_day_2026-11-19.md`. Hedging with the average name leaves +0.03% a call: not a fix. Blocked repeats since 11-05: 9 alerts, would have made +11.8% against a tested -1.0% / -1.3%; too few to act on, counted nightly. Nothing changed |
| SVRE 2026-11-20 long, -6.43% official (the tape's $1.255 at 10:03 to the stop $1.19 at 10:04; -5.2% before costs; live est -7.0% before costs; $186 test size, -$12) | alert 09:37 (no company news; alerted in the prior 7 days, so the short was barred). First live base break under the 4% width cap: the free feed showed 6 candles in a range of 3.4% from 09:52 to 10:01 (1,396 shares), a close above it at 10:02 ($1.26); bought $1.28 at 10:03, stop $1.19 (7.0%), stopped 10:05. The official tape for the same ten minutes: range 10.3% ($1.1875 to $1.31) on about 164,000 shares, the real break at 10:00, the feed silent 09:59 to 10:01; the tape fell $1.265 to $1.18 at 10:04 on 101,681 shares. | **phantom base (thin feed)**: on the full tape there was no base and no trade; the bot bought the echo of a break that was already over | owner: "did you think about researching different rules that would have helped". Nine things known at the entry read on the 506 training bot trades (`prereg_long_cost_cap_2026-11-20`): base under the day's high, fill far above the base top, thin break candle, quiet minutes, far stop, news, time, price: none sorts the trades or they sort the wrong way (company news -0.88% against no news -0.52%, although published work finds no-news jumps reverse). One holds and is arithmetic: estimated cost above 1% (a stock under $5 before 10:30) -1.24% against -0.53%, the same result before costs. Registered and run once on the held-out bot trades: -1.58% (n 33) against -0.61% (n 117), p 0.17; November's 21 trades the other way. PASS as registered, weak; put to the owner (section 7). It loses less, it does not win. The real fix is the full tape (broker market data); no feed-only sign finds a phantom base |
| JMIA 2026-11-20, a challenge while the short was open (no loss) | the channel alerted "volume increasing" at 11:34:20, our lookup found no company news, the fade was allowed; at 11:34:45 the channel posted a NEWS alert for JMIA; our short went in at 11:35:18. The code reads the first alert's type and our lookup, not a later news alert of the channel | suspected gap in the news rule (F6), tested before anything was changed | `prereg_fade_channel_news_2026-11-20`, one held-out run: fades with a channel news alert between the alert and the end of the hold -1.25% (n 76) against +2.57% (n 411), p 0.019; but the ones whose news alert came BEFORE the entry made +3.27% (n 36; training had said -0.42%, n 90), and all of the gap is in news alerts DURING the hold (-3.62% training, -5.32% held-out), which arrive after the entry. FAIL as registered: no entry gate, the JMIA entry was right, the code stays. Not split again on these files; a forward record of news alerts during live holds is the only open route |
| JMIA 2026-11-20 long, -2.42% official (the tape's $2.66 at 11:55 to the stop $2.615 at 12:03; -1.7% before costs, as the live est; $500 test size, -$12) | alert 11:34, three minutes after the day's high ($2.81 at 11:31 after a 12-minute run from $2.52). The stock then only fell ($2.64 at 11:44, $2.525 at 12:15). The official tape shows a real pause from 11:44 to 11:53 ($2.615 to $2.67, 2.1%); the free feed had no trade from 11:44 to 11:47, showed its top at $2.655, and called a break at 11:54 (close $2.665) that the tape did not make (close $2.655 under $2.67). Bought $2.655 at 11:55, stopped $2.615 at 12:03. Our short on the same stock ran from $2.78 (11:35) to $2.575 (12:35), a win | **thin feed (a break that was not there)**, on a stock our own short was open on; with SVRE the day's two long losses would not exist on the full tape | owner: the exit was right, the entry should have been different; asked which, he chose "no long while the stock is fading / while our short on it is open". Every long entry after the alert lost within the hour on the tape. `prereg_long_while_short_2026-11-20`: "fading" (entry below the alert price) does not sort the 506 training longs (-0.77% against -0.64%); "our short is open" does, weakly: -0.95% (n 179) against -0.54% on training, and on the one held-out run -1.47% (n 64) against -0.35% (n 86), p 0.08. PASS as registered, not proof; the reason for the rule is that one account cannot hold both sides. Put to the owner (section 7). Also read: when a long setup fires on a stock we are short, the short has already lost (-2.7% to that point) and makes about nothing after it: no reason to cover |
| LVWR 2026-11-20 long, -4.54% official (the tape's $1.0099 at 15:32 to the stop $0.9715 at 15:34; -3.8% before costs; live est -5.2% before costs; $257 test size, -$12) | alert 15:06 (new high; its 09:41 alert was at $0.75, under the price floor; no shares to borrow, so no short). The stock broke $1.00 at 15:05 to 15:09 (high $1.08), fell to $0.926 at 15:12, then held $0.971 to $0.995 for ten minutes on the official tape (the feed: $0.9715 to $0.9922). The break candle closed at 15:32:00 ($0.9974 on the feed, $1.005 on the tape); the tape's first price of the next minute was $1.0099, the feed's $1.025 (the booked live price, 2.8% above the break close). Heads-up text 15:32:02 (tape $1.01); the book booked the buy and texted LONG IN at 15:33:02, when the tape was at $1.04. 15:34: the tape fell from $1.04 to $0.93 in one minute on 447,798 shares; stopped. The day's third losing base break; the two shorts of the day won (ZJK +33.0%, JMIA +6.3% official) | **a real base and a real break that failed; bought late** (the base and the break are on the tape, unlike SVRE and JMIA; the feed's fill was a minute late and 1.5% above the tape's) | owner: "nothing wrong with the long trades logic ... the main thing was being able to get in at the right time". Checked on the training bot trades only: stop width (4 to 6%: -0.72%, n 72; over 6%: +2.49%, n 18), entry after 15:00 (n 9), price $1 to $2 (+0.94%, n 25), break close against the high since the alert, a silent feed before the buy, and bought 0.5% or more above the break close (-1.02%, n 53, against +0.41%, n 175, p 0.08 on the trades the live rules keep; no difference on all 405 base breaks, p 0.32, and none in 2026): about 15 cells, nothing supported, nothing registered. The owner's own reading was then measured (`long_entry_timing_2026-11-20.md`): the book booked and texted every long 62 to 88 seconds late; one minute late costs 0.46 points a trade on training; an earlier buy without the close is worse. Built and merged the same evening: the base break is bought when its candle closes (section 2). At the text LVWR was -6.7% to the stop; on time it is this row's -3.8%: less loss, still a loss |
| APLD 2026-11-23 long, live est -1.0%, -1.17% on real quotes (14.54 ask to 14.37 bid; official tonight; $510 test size, about -$6) | alert 09:37 (new high; the short was refused for company news, a $5.4 billion lease); +23% gap, ran to 15.49, fell 9% to 14.05, based 24 minutes; base break bought 14.55 at 10:18 (the same base breaks one minute later on the tape, same stop 14.175); target 15.30 = +5.2% = 1.43 times the whole range of the prior half hour; high 14.73 at 10:21, time exit 10:47 | rule loss; a rebound 6.1% under the session high, not a continuation; a target the stock had not travelled in either half hour around it | the continuation version of the long ("held up", within 5% of the day's high and above VWAP) was already tested: -2.8% a trade, worse than the base break; targets of 1R, 2R, 3R and holds of 15, 30, 60 minutes all negative on the perfect tape. A target tied to the recent range was NOT tested: recorded as the one long idea not run, low priority (the entry has no gross edge). No new test (`strategy_review_2026-11-23.md`) |
| BRAI 2026-11-23 short, live est -3.4%, -3.4% on real quotes with the ASSUMED 0.5% locate (2.05 to 2.11; official tonight; $1,250, about -$43) | alert 10:29:33 (new high), received in 0.9 s; press release before the open, +17 to +24% premarket, an hour flat at 1.77 to 1.85, then 2.06 in three minutes on rising volume; short 2.04 at 10:30:23 with 100 shares on the bid against an order of 613; 665% borrow fee; high 2.27 at 10:53, cover 2.11 at 11:30; vendor news NONE, 26 X posts carried the release | rule loss into an active breakout; data limit (one news vendor); the real locate charge is unknown | dropping price-breakout alerts was checked on 1,238 past fades: they are never worse than volume alerts on the backtest's fills (+2.7% against +1.1%), in 2025 or 2026: rejected. The X-catalyst skip is a registered forward test (17 of 60 a group) |
| BUUU 2026-11-23 short, live est -8.7% (about -$109); carries an exclusion flag (price test in force: a short may not be sold at the bid), 5.6% spread, three halts; -25% if it could have been sold at the bid; labelled unresolved, not in the registered sample | "resumed" alert 10:42:06 after a halt 10:14 to 10:42 at 4.45 (+34% in 44 minutes); first usable print on the free feed 10:45:08, short 4.14 while the tape traded 4.08 to 4.54 that minute; halted again 10:46 and 10:52; tape high 4.84; cover 4.50 at 11:45 | execution: the booked trade could not have been made; the price test is not applied by the paper book (that is H1) | on past data halt reopenings are a strong kind for the backtest's fills (+5.7%, 155 trades; the best kind in 2026, not in 2025) and the kind most often carrying an exclusion flag on real quotes (of 12 forward ones, 9 flagged, 1 priced). A label in the accounting, not a filter. H1 is the test of whether such shorts can be sold at all |
| SCAG 2026-11-23 short, official -21.2% (-$253 at a quarter of full size); on real quotes -21.6% with the ASSUMED 0.5% locate; carries an exclusion flag (price test in force since the prior day: low 0.658 against a 0.75 close), so labelled unresolved: kept in the ledger, not in the registered sample | opened 0.64, ran to 1.19 by 12:24 (+81% from the low); "volume increasing" alert 12:24:26, received in 3.8 s, decided 12:25:23 on the first free-feed print. Three records, three stop levels: MODEL sold at the bid 1.14 (1,500 shown, order 1,092), stop 1.368, first crossed 13:11:23.6 by a 650-share print at 1.37, 11 s after a 5-minute halt ended; cover 1 s later at the ask 1.38 (400 shown: thin); halted again 14 s after the crossing until 13:16:38. LIVE (free feed) entry 1.145, stop 1.374, never printed before that second halt (tape high 1.37): seen 13:16:48.9 at 1.43, within one 10 s check of the reopening. OFFICIAL entry 1.1613 (minute open), stop 1.3936, first minute at or above it 13:16, booked at the stop. Tape high 1.50 at 13:19; 1.22 an hour after entry; close 1.09 | a stop-out after a late alert (the move was 81% old), between two halts. Costs are not the story: official 1.2% (0.73% round trip + 0.5% locate), model the spread plus the assumed locate; IBKR listed 100,000 shares at a 92.6% yearly fee, Alpaca not shortable (borrow conflict). Detection was not late against the book's own level; the 5 min 25 s between the model's crossing and the live exit is the halt plus a stop level 0.6 cents higher | none adopted. Under the price test the modeled sale at the bid is not allowed, so neither the official nor the modeled figure is a result a real account could have had: that question belongs to H1 (sealed; its outcome for this trade was not computed). A cover of 1,092 shares into 400 shown, 14 s before a halt, is an optimistic fill: the model flags it "thin" and does not price it worse |
| GLXG 2026-11-24 short, official -21.2% (-$253 at a quarter of full size); the texted estimate was +4.7% (+$56) and was replaced at the settle; on real quotes -20.5% with the ASSUMED 0.5% locate; no exclusion flag, so it is in the registered sample; borrow conflict (IBKR listed 50,000 shares at a 40.6% yearly fee at 12:34, Alpaca listed it not shortable) | opened 0.67, up 49% by the alert ("gaining momentum" 12:57:40, received in 2.1 s; our lookup found no company news at 12:58:02; the channel's own news alert came at 12:58:43, a case tested and closed on 11-20). Three records, two stop levels. OFFICIAL (tested timing): the open of the first minute after alert + 10 s, 12:58, $1.00 (first print 12:58:00.385), stop 1.20. The day's high was 1.2000 exactly: 7 prints, 9,011 shares, 13:08:50.293 to 13:08:51.661, with 26,400 shares offered at 1.20; booked at the stop. LIVE (free feed): no round-lot print from 12:58:00 to 13:00:26 (three odd lots, which do not move that feed's last price), so the entry came at 13:00:32.5 on a 1.02 print of 13:00:29; stop 1.224, never printed on either feed (official high 1.20, free feed 1.195); out on the timer at 14:00:37, 0.9598, +5.9% before 1.2% estimated costs. MODEL: sold at the bid 1.00 one second after the decision (quote 1.00 x 1.03, 11,100 on the bid; order about 1,190 shares), stop 1.20, covered 1.20 at 13:08:51.3. Price 0.91 six minutes after the crossing, 0.94 at the hour, close 1.04 | the expected replacement of a free-feed estimate by the official record: not a reporting error, not a late stop. Every stop check of the hour was on time (longest gap 11.0 s) and the live level was never reached. The live estimate was the outlier: its entry was a last print 2 cents above the bid a market sell would have hit. Knife-edge: the stop was touched to the cent; the same model with a 5 s delay sells at 1.01, is not stopped and makes +6.0%; the decision-minute check (13:01 open, 1.025) reads +6.2% | none adopted, no variant (owner 11-24). One trade says nothing about the 20% stop or the entry timing. The daytime official-tape check applies the trade's own (live) level, so it had nothing to correct: a gap between a texted result and the official one closes only at the settle. A nightly line naming any trade revised by 5 points or more is proposed, not built |
| ALGS 2026-11-25 short, live estimate -23.5% (about -$280 at a quarter of full size); on real quotes -23.3% with the ASSUMED 0.5% locate (5 s delay: -21.7%); settled tonight; no exclusion flag; borrow conflict (IBKR listed 9,000 shares at 8.2% a year 16 minutes earlier, Alpaca listed it not shortable) | "volume increasing" 09:57:16, received in 2.8 s; no company news (the feed still has none hours later); entry 1.93 at 09:58:18.8, inside the registered minute (official open 1.905), quote 1.93 x 1.97 with 500 bid for about 648 shares. Before it: prior close 1.49, volume from 10 to 245 thousand shares a minute between 09:48 and 09:55, high 2.12 at 09:55, a one-minute fall to 1.70 and back. After it: 1.81 at 10:03, then the 10:12 minute ran 1.95 to 2.41; the stop 2.316 first printed 10:12:48.2, the free feed showed it 0.7 s later, closed 10:12:53.0 at 2.35; halted 10:15 to 10:20, high 3.25 | a stop-out in continuous fast trading, two minutes before a halt: 20.0 points to the stop, 1.8 beyond it, about 1.7 of estimated costs. Not a missed stop, not a gap, not mainly slippage. The entry was the first pullback after a first leg, nine minutes into a volume expansion; nothing but the rule's average supported fading it | none adopted, no hypothesis proposed (`loss_audit_2026-11-25.md`): chart reads are tested and carry no edge; where in the move the alert arrives is already a registered forward test, sealed to 300; waiting is tested and worse. Fixed: the exit text no longer says "loss capped" |
| BNAI 2026-11-25 long, live estimate -5.1% (about -$15 at the test size, $303); on real quotes -6.1%; settled tonight | "new high" 09:30:09 with company news (a deal); two halts to 09:52, high 9.42, reopened 6.50 to 7.75, back to 8.80 at 10:16, down to 7.85. FREE FEED: base 10:22 to 10:30, 7.89 to 8.18, 3.68% wide; the 10:31 candle closed 8.255 over it and over VWAP. OFFICIAL TAPE: the same ten minutes ran 7.85 to 8.1899, 4.33% wide: not a base, no base break through 10:45. Booked 8.255 at 10:32:13.6 (the candle's close; the quote was 8.34 x 8.39), stop 7.89, target 8.985; high 8.41 three seconds later; the stop first printed 10:38:20, the free feed's next candle closed it at 10:41 at 7.87 | a base break that existed only on the thin feed, under a lower high after a 31% fall, and failed at once. The rule was applied as written ("as the free feed shows it"); that the feed accepts bases the tape refuses is known and registered (`prereg_long_setup_tape_2026-11-22`: 4 of 22 agree). The booked entry was 1.6% under the offer: the 2026-11-20 rule, measured nightly | none adopted, no hypothesis proposed: continuation-only breaks are tested and worse; no base length, width, target or hold is positive on the tape; the tape cannot be a live condition (15 minutes behind). Added: the setup as seen stays with the trade, and the official candles are read the same night |
| FCUV 2026-11-25 short, live estimate -21.7% (about -$271 at a quarter of full size); on real quotes -20.5% with the ASSUMED 0.5% locate (5 s delay: -21.1%); settled tonight; flag: thin; IBKR listed 30,000 shares at 598% a year 25 minutes earlier, Alpaca listed it not shortable | "new high" 12:28:00, received in 3.8 s; no company news; prior close 3.69, a run from 12:11; entry 5.65 at 12:29:20.19 on a free-feed round lot, inside the registered minute (official open 5.575); quote 5.60 x 5.65, 100 shares a side against about 221; volatility halt 12:29:43 to 12:34:43, 23 s after the entry; low 5.1001 at 12:37 (9.7% in favour); stop 6.78 first printed 12:47:18.166, the feed's round lot 12:47:23.1, detected 12:47:25.33 (7.2 s after the tape), cover 6.82; day high 7.00 at 12:48 | strategy risk, no implementation defect: an eligible entry, a correct no-news read, prompt detection; a no-news run that continued. Made worse than the record says by a halt in which the stop was not an exit, a quote smaller than the order, and a borrow listing the flat 0.5% does not represent | no rule from this trade (owner: no filters from FCUV, ALGS or BNAI alone). The question it belongs to is the stop-out share: 29.2% of 120 forward alerts against 25.4% tested on the same replay; with the tested averages the mean is zero at 29.0% (conditional on those averages and costs: `edge_assessment_2026-11-25.md`) |
| FCUV 2026-11-25 long, live estimate about -1.5% (about -$3 at the test size, $210); on real quotes -0.91%; settled tonight | after our short closed (12:47:25). FREE FEED: bull flag, pole 5.15 to 6.86, flag 12:49 to 12:50 between 6.18 and 6.57; the 12:51 candle opened 6.60 and closed 6.53, red, so out at the next open (6.53). OFFICIAL TAPE: no bull flag; its 12:51 candle ran 6.32 to 6.53, green; first print at the 6.57 trigger 12:51:10.751. Booked 12:52:06.89 at 6.60 (quote 6.50 x 6.59); exit decided 12:53:07.6 | a setup that existed only on the free feed, written down after it was over: booked 66 s after its fill candle began, when that candle had closed red and the exit price had already printed. The known limitation of trigger setups read from closed candles, not a rule defect | none adopted. Approved by the owner the same day, not yet built: a separately labelled entry estimate from current quotes beside the registered reference; a between-candle stop check for measurement only |
**Owner notes review (2026-11-11; all 20 notes, trades 11-06 to 11-11).** The notes keep proposing the same five ideas.
Each one is matched to evidence below:
| idea in the notes | trades | evidence |
|---|---|---|
| short only after the spike fails: support break, then a failed bounce | FISN NWGL OMH RAYA STAK x2 TVRD CKX(scan) ZDGE | tested and lost: -0.08% / +0.24% vs +0.97% / +1.12%; entering 2-4 min late also lost |
| take some profit into the first sharp drop, protect the rest | CKX SERV STAK NWGL(scan) CISS TTEC ZDGE AMIX | tested and lost: half at +3% / +5% -0.50% / -0.16%. Half at a target with the rest on the timer averages the target exit (15% target +0.23%) and the timer, so it is below the timer by construction |
| exit when the first pullback fails or price retakes the earlier high | AMIX x2 RAYA OMH NWGL STAK FISN | tested and lost: +0.87% / +0.07%; findings 4 and 7 |
| the 20% stop is too wide | NWGL OMH | 10% stop +0.74% vs 20% +1.47% vs 30% +1.74% (training, prereg_alert_fade); a tighter stop halves the edge |
| LONG: sell part at the 2R target, let the rest run, exit on a break of the last pullback low | GEVO | tested 2026-11-11 (owner OK) and lost: -2.42% vs -2.29% per trade; the trail gives back more than the move adds (prereg_long_runner) |
| LONG: only buy when 9/24 cross, volume spike, MACD+, PSAR green, above VWAP; hold while MACD positive (the trader, via the owner, GEVO) | GEVO | tested 2026-11-12 and lost: all five true picks worse longs (-3.13% vs -2.02%); his entry almost never fires after an alert (15 training trades vs the book's 2,242); holding for MACD -2.50% vs -2.29% (prereg_trader_rules_long) |
| LONG: wait for the pullback to hold, then buy the turn up | ZDGE (long) | = L4b / L6 (break of the red candle's high, break of structure): tested and lost |
The notes also flagged data and execution issues:
| issue | finding | action |
|---|---|---|
| STAK 11-10 short: IBKR 0 shares, Alpaca not shortable | paper-only result | the Notes page flags it; the real-money call is on the IBKR-borrowable subset (finding 9) |
| AMIX 11-10: posts describe a patent catalyst while company news = none | social catalyst outside the news check; Sol flagged the same | X catalyst posts recorded forward (prereg_fade_x A2) |
| CISS: chart ends at 10:24, exit at 10:32 | intraday SIP bars lag about 16 min | the page now says where the candles end |
| TVRD: live +0.7%, official -0.96% | round-trip costs plus SIP prices | the page labels live estimate vs official result |
| GEVO: $1.975 sell vs $1.96 target | the fill bar traded the target AFTER the buy (it crossed the trigger first), but the simulator skipped it and took the next bar's $1.975 open | **fixed 2026-11-11** (owner OK): the fill bar sells at the target in patterns.simulate and long_book._exit. On the 6,529 historical setup fills 29 change (23 target fills drop to the target price, 6 later stop-outs become target wins); every setup's mean moves <= 0.01%, no conclusion changes |
| ZDGE long: entry and stop in the same minute | the simulator counts it as a full stop (conservative), as tested | none |
| AMIX: $2.81 stop, $2.92 live cover | live IEX one-minute stop monitor; official $2.784 (SIP stop level) | known (FISN row): IEX stops lag on thin names |
| XLAB 11-12, owner's chart (night) | "easy 10%"; EMA 9 stayed above 21 all afternoon; two bull flags (owner's Clean Bull Flag Finder, strength 77.19 near $1.80 and 86.11 near $2.25). Facts: flat/down 09:30-11:00 ($1.05 -> $1.00), run from 11:15, alert 11:43 at $1.28, high $2.50 at 14:15; our LONG book bought it too (L4b $1.36, stopped $1.32, -5.0%) | both books lost on a +95% day: the short by design, the long on a tight stop at the first dip | shorts OFF (finding 20); the owner's indicator is pre-registered as a long setup watching the whole session (prereg_bull_flag_finder_2026-11-13); BoS / CHoCH next once its Pine source arrives |
| Longs 2026-11-13: SLSN -2.4%, FCUV -11.4% (live est); FCUV short +4.5% (last short before the switch) | SLSN: alert 09:33, red-candle-close long $1.27 at 09:35 one bar after the $1.35 spike high, stopped $1.24 in the same minute, stock $1.05 by 09:41. FCUV: halt-resume alert 09:57 while the reopen bar fell $7.92 -> $6.59; long $6.205 at 09:59, stop $5.66 was crossed on SIP at 10:02 (low $5.28) but IEX had no bar 10:00-10:03, so the live book sold $5.50 at 10:23; the official SIP result is the stop ($5.66, -8.8%). A2 risk sizing booked FCUV at 1.5% of the book instead of 5% (loss ~$170, not ~$570) | long book as tested: A2 expects -2.09% per trade and a 14% win rate; in training it loses in every time-of-day bucket (-1.8% to -2.4%), every setup, every stop width | no rule change: no slice of the long book is positive, and the owner's bull flag and BoS rules also fail (section 4). Known data limit: live exits see IEX only; a stop can show 20 minutes late on thin names, the official result uses SIP |
| 2026-11-13 notes review (all four trades, Luna notes; no owner notes) | SLSN long -2.4%: entry, high and stop in one minute, "no change follows". FCUV long -11.4%: note asks why the $5.66 stop crossed at 10:02 was sold at 10:23 (answer: no IEX bar 10:00-10:03; official result uses the stop) and flags the 8.8% stop (wider-than-7.09% skip was tested: FAIL p 0.033; risk sizing already cut it to 1.5% of the book). VTSI long -0.5%: bought as the spike reversed, 2-cent stop; note asks if so tight a stop is realistic (history: the tightest stops lose least, -1.44% vs -2.3% and worse). FCUV short +4.5%: note says IBKR and Alpaca both showed NO shares to borrow, so the gain was never tradable | rule losses on a book that is now measure-only; the one win was not executable | nothing new to test; the borrow note is section 0 in practice |
| 2026-11-13 official results (20:50 digest, SIP) | SLSN long -4.0% (in $1.275, stop $1.24; the live estimate -2.4% left out costs, large on a $1.27 stock). FCUV long -9.5% (in $6.20, stop $5.66: -8.7% before costs, as predicted from the SIP bars; the live $5.50 sale at 10:23 is not the record). VTSI long void (the live order never filled on SIP bars). FCUV short +11.6% official (SIP entry $6.86 vs the texted $6.29), opened 09:57, 58 minutes before the fade switch was set (10:55 ET); no shares to borrow at IBKR or Alpaca, so the +$557 in the day's total was never tradable: day -$1,164 as printed, -$1,721 without it | nothing new to test: all three longs are the A2 book (off since 11-13, measure only); the short is the fade (off) | digest: a book that holds nothing now prints "$0 today, flat since the <date> close" instead of "no close yet" (megacap made no calls on 11-12 and 11-13) |
| 2026-11-13 full review of every book (owner 11-14: "analyze every single one"; news checked by web search) | megacap 15 -$730 = Thursday's five calls held close to close: AMD long 13% -8.75% (-$1,173), AAOI long 7% -5.60% (-$402), TSLA short +$399, JPM long +$253, ORCL short +$193. Nvidia CEO resignation reported 11-12; AMD/AVGO rallied on it, then the chip group sold off 11-13 (SOX about -3.4%, 10-year yield 5%); AMD had no news of its own. Six-name megacap: all six forecasts inside the no-trade band, flat. ETF books -$679: no decision made (monthly rebalance); SPY -0.36%, IEF -0.19%, IWM -0.32%, DBC -0.39%. Alert longs: SLSN (record Q3) in $1.275 stop $1.24 same minute, low -20% in 7 min, close +19% vs entry; FCUV in $6.20 stop $5.66, low -16%, close +14%; VTSI (earnings beat) in $3.82, 2-cent stop, 4-cent target, low -6%, close +11%, void. FCUV was long AND short in the same minute | the code followed its rules in every case. Rule faults: (1) the daily model sees price/volume only: no event, no same-theme overlap check; (2) it trades a forecast that is high vs the stock's past forecasts, not vs its risk today (AMD +1.25% forecast vs 7.4% daily swings); (3) the alert long buys the first red candle after the spike, inside the 60 minutes where the fade test says these stocks fall; (4) stops/targets smaller than costs (VTSI target 1.0%, round trip about 1%). "All three closed higher" is not a rule: news-name longs, later-alert longs, earnings continuation, opening-range on stocks in play all FAILED before; the short held to the close still made +0.63..0.75% | to test on 2018-26 history: forecast / current risk gate; same-theme cap; no new long into a name's earnings. To build: one view per stock (never long and short together); no trade when target minus costs <= 0 (both part of the money-based score); digest headline separating yardstick books; texted estimates after costs |
| 2026-11-14 owner: numbers that did not match (page Friday -$100 on 4 trades vs Saturday +$216 on 3; midnight summary -$823 vs digest -$1,164) | page: until the 20:40 ET settlement it shows live estimates (free feed, before costs): SLSN -$117 -> -$198 official, FCUV long -$172 -> -$143, VTSI -$26 -> void, FCUV short +$215 -> +$557 (official entry $6.86 = the open of a bar that fell to $5.66; the live price was $6.29). Summary: it left out the alert long book (-$341) | the official entry on a fast halt-resume bar is not reachable by a real order; the digest already tracks this ("texted vs official") and it argues for trusting the estimate on such bars | fixed: summary includes the long book, uses the digest's book names and total; the page tile says "live estimate, official after 8:40 pm ET" until results are official. Open: an honest official entry on halt-resume bars (needs a prereg amendment, the fade is off) |
| Power hour 2026-11-13: no model trades | six-name set decided at 15:50: all six flat (a normal outcome). 15-name set: NO decision: RDDT had 186 one-minute bars on the free feed, under the 195 floor, and one name crashed the set (a failure text was sent). The paper book kept the 11-12 positions | infrastructure bug, not a model call | **fixed 2026-11-13**: live floor 60 bars + a print in the last 30 minutes; an unusable name is flat with its reason, the rest decide (amendments in the three megacap pre-registrations) |
| RETO 11-12 "pre-halt entry" and XLAB 11-12 "timestamp conflict" (Luna) | both false: the review saw IEX bars only (RETO's 09:47 entry bar had no IEX prints) and converted UTC with the summer offset (16:53 UTC is 11:53 ET in November) | **fixed 2026-11-12**: reviews get ET times and SIP bars (IEX only as fallback), and wait until SIP covers the trade |
Since 2026-11-11, Luna writes in this format and checks every idea (its own and the note's) against sections 3-4. The result is labelled "tested: lost", "untested" and so on. Luna re-reads a note once it is saved.

Process: `docs/runbooks/loss_review.md`; facts: `scripts/loss_review.py SYMBOL DATE`.
AI reviews: since 2026-11-10 the per-trade review, the nightly brain and the Notes tab include the long book (before, longs never reached them).
Long book official result (2026-11-11, owner: "real long scoring"): the live trade's OWN order (fill bar, buy-stop trigger, stop) replayed on SIP bars by the tested simulator, like the fade. Before, it was the shadow's SIP re-detection, which can be a different trade: KULR 11-10 lost live (IEX trigger $2.155, stopped -1.2%) but was recorded +1.63% (SIP trigger $2.115). Old rows are re-scored once. The long shadow stays as the rule's own measurement, so live vs tested = execution gap.

**2026-11-16, the morning both alert books were off (official numbers).** 31 alerts, no trade: books off until 12:13 ET,
and the 4 alerts after that failed the rules (repeat, news x2, price). The research record took 8 fades that day:
HIHO -21.8% (stop), GDHG -21.8% (stop), SLSN +7.5%, GP +8.9%, RCON +26.2%, NOMA +35.7%, TDTH +37.6%, FGL +38.6%:
average +13.9%, 6 of 8 won (record now 81 trades, -0.25% per trade, win 48%). The paper book with its rules on all day
would have taken three of them: GDHG -21.8%, RCON +26.2%, TDTH +37.6% (HIHO, SLSN and NOMA are news names; GP and FGL
had no shares at IBKR): about +$1,050 at the halved size. The long shadow lost on every setup that filled that day
(9 alerts, first setup each: -1.5% to -14.4%, average about -4.5%). One day: no rule changes on it. GDHG ran from $1.87
to about $7 through halts; the 20% stop is the only cap a short has (section 0, condition b, still open).

**Where every dollar went, all books, start to 2026-11-16 (owner that night: "why are we still losing money ... figure
out exactly what's going on"; ledger pulled read-only from the runner).**
| book | since | result | what it is made of |
|---|---|---|---|
| megacap (6 names, long and short) | 11-02 | +$4,435 | long calls +$3,624 (10 stock-days, 8 won), short calls +$1,140 (5, 3 won) |
| megacap 15 | 11-10 | +$1,224 | long calls -$640 (12 stock-days, 5 won; AMD -$1,916), short calls +$2,063 (6, 5 won) |
| long calls (trading book) | 11-16 | -$3 | one entry, cost only |
| overlay (holds the six) | 11-09 | -$2,866 | a held basket: NVDA -$1,267, AMZN -$568, MSFT -$475 |
| 60/40, dual momentum, 60/40 trend | 11-03 | -$1,555, -$3,204, -$1,239 | held baskets, no decisions: SPY, DBC, IWM fell |
| alert shorts (fade) | 11-04 | -$2,985 on 22 trades | 5 stops -$5,388; the other 17 +$2,403 (+2.8% each). The 13 a real account could borrow: -$5,031, 3 won |
| alert longs | 11-10 | -$1,212 on 10 trades | 7 stops -$1,833, 3 targets +$622 |
Monday 11-16 alone: baskets -$6,443 (market -2.1%), megacap 15 -$799 (Thursday's calls held because Friday's decision
crashed: a process loss, fixed that day), trading books -$3. Reading: the model books are UP since they started; the
red is (a) baskets that simply hold the market, (b) the two alert books. Classification of every loss so far:
**process** (stale megacap 15 positions -$727 to -$799; stale / pre-halt prints RAYA, FISN, OMH; all fixed in code),
**market** (every basket dollar), **rule as tested** (every alert stop: the fade's test has 25% of trades stopped at
-20%, the long book's test wins 14%), **not real** (9 paper shorts with no shares: +$2,046 never earnable; fixed by the
borrow rule). No loss is unexplained.
What the same evidence does NOT support (checked that night, descriptive):
- "Skip morning shorts": 16 of the 22 live shorts were before 11:00 and lost -$2,600, and on the forward record
  mornings are -2.3% (n 39) against +3.0% later (n 15). But under today's rule set (no news, beta < 3, no repeat;
  the repeat rule approximated from the tested events) the tested mornings made +2.68% / +1.32% per trade (training n 376 / held-out n 136; the first half-hour is the
  weak part, +1.85% / +0.28%): skipping them would give up about half the tested profit. Not a rule.
- Borrowable names only (the rule since 11-16): forward record, rule set and shares at IBKR, n 22: -2.7% per trade,
  36% won; without the borrow condition n 39: +1.4%. Too few to decide; history says Alpaca-shortable names lost
  -0.55% (finding 9). This is the open question that decides the fade, and only more forward trades answer it.
- The forward record's 25 stops would have averaged -19% without a stop as well (worst -193%): the stop is not the
  leak. Its 56 other trades averaged +10.9% before costs.
- Model long calls split by time (training only): +0.29% per call = overnight +0.16% and next-day session +0.14%;
  an overnight-only book has the same Sharpe (1.03 against 1.09) at half the return. Not a rule.
- The alerts carry three fields (ticker, type, price) and all three are used; nothing in a message is left unread.

**MPU short 2026-11-17 (first short after the switch went back on; owner: "why didnt we just sell the short when it
reached 10:04?"; owner's pasted note asks for a stop audit).** Official bars: open $1.29, $2.03 at 10:01, alert
10:02:02 (gaining momentum, no news, beta 0, 350,000 shares at IBKR, quarter size $1,250). Short $1.54 at 10:03. 10:04:
low $1.31 (+14.9% open profit), close $1.33; back at the entry by 10:10-10:15; $1.78 at 10:21, $1.81 at 10:37 and
10:51; **$2.05 at 10:54, above the $1.848 stop**; the live book covered on the 60-minute timer at 11:03 near $1.70
and texted -12.1% (-$152). The note is right: the stop was crossed nine minutes before the exit. Cause: the live
monitor sees the free feed only, which printed 12 one-minute bars in that hour (highest $1.80) while the official
tape traded 433,000 shares in the 10:54 minute. The official result is the stop: about -21% (-$266). Classification:
rule loss (a stop) plus the known live-data gap: the first of 23 live shorts where the free feed missed an official
stop entirely (the 5 earlier official stops were all seen live; AMIX 11-10 and the FCUV long 11-13 saw theirs late).
Real-time official data is paid (section 7 proof standard); the official bars arrive free 15 minutes late. Since 2026-11-17 the listener reads them each minute and closes or corrects a short whose stop they crossed (section 2, row "stop"): MPU would have been corrected at 11:10 instead of at the nightly settle. On the
10:04 cover: the rule has no profit line by design; +15% target, half off at +3% / +5% and a 5% trail all made less
than holding over 3,113 fades (section 4), because the usual path is bounce then second leg down; MPU went one leg
down and all the way back. Its low missed the tested +15% line by one cent. The owner's "two stoppage lines" (cover once price
rises X% off its low while still under the entry) was pre-registered and run the same day at X 5 / 10 / 15%: FAIL
(section 4): it rescues 5-25% of losers and ends 26-88% of winners early, a net cost of 0.5 to 1.2 points a trade. The note's
"record says shorts were OFF" came from stale lines in this file (finding 20, the score table, section 7), corrected
the same day.

**"It still waits too long" (owner, 2026-11-17 afternoon; challenged with the live record and one test).** Longs: 15
live trades, 11 stopped after a median of ONE minute (longest 11), none reached its 30-minute exit: the long book does
not wait, it is stopped at once (entries, not holds). Shorts: 22 settled, 5 stops, 9 timer exits that won (+11.0%)
and 8 that lost (-6.4%): slow grinds against the short, the owner's case. A clock rule for exactly that case, "leave
a short that is losing at half time", was pre-registered and run once (section 4): shorts losing at 30 minutes made
-6.1% cut there and -5.5% held to the end; three in ten come back to a profit. A wash, slightly negative: not added.

**Exit timing and long entry timing, mapped once (owner, 2026-11-17 15:00: "once a stock reaches its lowest and keeps
rising for a certain amount of time ... and we still have made profit, get out"; "the longs ... entering at the most
optimal time"; `prereg_timing_maps_2026-11-17`).** Instead of one more threshold, every such moment on 2,345 tested
shorts: low 5 / 10 / 15 / 20 minutes old, price above it, trade in profit, by the profit on the table (12 cells). No
cell favours leaving: with 10% or more on the table holding adds +0.4 to +2.0 points, with under 5% it is the same
either way (-0.13% to +0.30%), and only 1% to 12% of such trades go on to the stop. For longs, a buy 0 / 5 / ... / 90
minutes after the alert held 30 minutes (27 cells with the price against the alert price): every cell loses after
costs, from -3.2% at the alert to -0.95% at 90 minutes; the fall fades out over about 90 minutes and then nothing
happens, so there is no bounce to buy; buying a 10% drop is the worst cell. Both questions are closed on this
channel's alerts: the short's hour is not the leak, and no entry time makes the long work.

**The short's entry price: rest an offer above the market? (`prereg_fade_limit_entry_2026-11-17`, FAIL.)** A sell
limit 2 / 5 / 10% above the first print for 3 or 5 minutes, market if not filled: +0.53% / +0.39% / +0.04% / -0.36%
per trade against +0.97%. Measured why: a third of the trades squeeze 5% in the first 3 minutes; on those the offer
is 5.3 points better (+2.50% against the champion's -2.79%, 44% of them stopped). The other two thirds fall at once,
and they are the fade's whole profit (+2.48%, 15% stopped); entered 3 minutes late they make -0.70%. The first print
is the right entry: which trades will squeeze is known only afterwards, and waiting to find out costs the best ones.

**The short's entry second (`prereg_fade_entry_seconds_2026-11-17`, FAIL; official prints of 2,470 alerts).** The rule
waits 10 to 70 seconds for the next minute bar. Entering at alert + 10 / 15 / 20 / 30 / 45 / 60 seconds instead:
+0.49% to +0.82% per trade against +0.97%, less in total at every second. Measured: (1) the price is flat on
average through the first minute after an alert (entry price against the bar open: mean within 0.2%, median 0.00%),
so no second is a better price; the fall begins after it; (2) an entry inside the minute trades 85 of the 121
halted alerts and loses 5.5% on each; (3) it has no print to hit on the 151 thinnest fades, which make +3.44% under
the bar rule. Moving the live entry to the bar on 2026-11-09 was right. Being minutes late costs; seconds do not.

**After the close: the alert day is a top on every clock (`prereg_alert_after_day_2026-11-17`; 2,319 alert days).**
From the alert day's close: overnight -1.1%, one day -2.5%, two days -3.9%, five days -6.3% on average; the median
stock is 12.6% lower after five days and only 30% are higher. Worse with company news (-7.7% in five days) and after
a weak close (-7.9%); a strong close is flat for a day (+0.3%) and then falls too. No long cell is positive after
costs (0 of 25), although delisted names are missing, which flatters a long. With the 27 entry times inside the hour
this closes the long side on this channel from one minute to five days. The short side of the same drift is large
and unproven: it needs borrowed shares every night at unknown fees and has no loss cap over a gap (section 0); it
could only be measured forward, with the IBKR shares and fee recorded at each close.

**A cell from that map, tested on new data, vanished (`prereg_day2_open_short_2026-11-17`, FAIL).** The map's
largest short-side cell needed no overnight shares: short the open the day after an alert day that closed weak,
cover at the close (+1.05% net on 943 training days). On the held-out period, never read before: -0.28% (322 days,
lower bound -3.0%), while the opposite group, strong closes, made +4.0%. One cell of 25 picked for its size is
mostly selection; nothing from a map is a rule until a second sample agrees. The worst day-after short lost 213%
without a stop.

**The multi-day drift on stocks that can really be borrowed: a forward test, clock running
(`prereg_after_day_borrow_forward_2026-11-17`).** The runner has stored the IBKR stock-loan list (shares and annual
fee, about 19,000 symbols) every 15 minutes since 2026-11-04 (`data/borrow/`, about 11 MB a day). So from that date
the missing ingredient of the after-day finding exists. Frozen rule: on alert days whose stock is lendable at the
close for a $2,500 position, short the close and cover after one or five sessions (earlier if the shares disappear),
after the spread and the highest fee seen. Scored ONCE at 300 borrowable alert days, roughly three to four months
away; until then `scripts/after_day_borrow_study.py --count` shows only how many days are eligible. A PASS would
still need a loss cap and the owner's word (section 0).

**The long texts were late, and the paper fills were back-dated (owner, 2026-11-18: "challenge our work ... the
signals come in late for the actual buys"; live audit of all 18 longs with an entry, 11-10 to 11-17, on official bars
and prints).** Classification: **process** (our own design), on top of a rule that is late by construction.
Three layers: (1) the channel alert fires a median 27 minutes and +19% after the stock's last 9/21 cross (15 trades
with a warmed EMA); (2) the book then waits a median 3.8 minutes for its pullback candle; (3) the book learned of a
fill only when the FILL bar had closed (closed 1-minute bars of the free feed, read every 30 s), so the text went out
64 to 88 s (median 79 s) after the booked price. In those seconds the price moved a median 2.4% (mean 3.7%) against
a median stop distance of 2.8%: more than the whole stop in 8 of 14; the stop level had already traded in 6, the
target was already passed in 2 (GEVO, GP). ADXN: booked 5.30, stopped on a wick inside the entry minute (-3%), 5.52
when the text arrived, +22% within 30 minutes. ZDGE: booked 3.28 and a -2.8% stop loss; the first official print a
minute later was 2.89. So the long record is the rule's result at prices our own signal could not have traded, and a
person reading the texts could not follow it. Shorts: the live entry is a median 13 s after the rule's bar; live
price 1.2% worse than booked on 10 trades (not distinguishable from zero); not the problem.
Fix, owner's choice (option 1, then option 2 once this is validated): (a) `sgt.fast.long_armed`: the order is texted
the moment the setup's last candle is seen closed, BEFORE the fill ("LONG SETUP ARMED": buy-stop level, or buy at
market now with the last price; stop, target, how long the order lives), once per setup, at most two per alert, not
for an order that cannot beat costs; (b) `sgt.fast.text_px`: every night the official price at the moment each text
went out is stored beside the booked fill, with what buying THERE made (`text_px`, `text_how`, `text_gross`; armed
texts: `long_armed.px`), and the digest shows it. The book's own fills and totals are unchanged. Option 2 (bars
built in-process from the live trade stream, so a candle's close is known within about a second) follows after a
few sessions show the armed text arriving before the entry.
Not fixed by this: every long setup still loses in its test; an on-time text makes the rule followable, not
profitable. The trader's actual claim (buy the 9/21 cross while volume is already there) is under its own test on
official prints (`prereg_ema_instant_volume_2026-11-18`).

**Root cause of the three longs of 2026-11-18 (CUE, SVRE, CLRO; watched, not traded) and two gaps in our own
pipeline (owner: "was it because the alerts came in too late? ... find gaps in the implementation").** Rebuilt
minute by minute on the official tape and on the free feed the book reads.
- CUE (**rule as tested**): the spike topped at 4.00 in the 09:33 candle; the channel's alert was posted 09:34:08,
  after the top. The rule bought the first red candle's close at 3.61 (09:36), the stock fell to 3.27 by 09:42 and
  only then ran to 4.04 (10:04). The red-candle exit sold at 3.54 (-3.2%); holding to the stop would have lost 7.6%.
- SVRE (**rule as tested**): alert 09:51:14, top 1.15 at 09:54, -24% by 10:17. Bought 1.055, stopped in the same
  minute (-3.6%); the stop saved 18 points. The short was the right side and was blocked (no shares to borrow).
- CLRO (**process: our data feed**): the red candle's low was 7.16 on the free feed and 7.13 on the real tape. The
  stop at 7.16 was touched to the cent and the long was out at -1.7%; on the real candle it is not stopped and the
  target fills in the same minute (+2.0%).
First reading given to the owner that morning ("all three ran 9 to 12% after the entry, the direction was right")
was wrong for CUE and SVRE: it read the 30-minute high and ignored the path. Path first, then the extremes.
**Gap 1, the alert reaches us late.** Over all 362 alerts received (11-04 to 11-18) the row is written a median
27.7 s after the channel's posting time (mean 29.3, 90th percentile 52.9; within 5 s: 9%). On 11-18 every alert
landed at second :32 of its minute: the Telegram library re-asks the channel on the server's timer (about 60 s),
the channel is not pushed to us. It delays every text and the short's entry (live entry a median 13 s after the
tested bar's open); it did not decide the three longs (entries two minutes after the alert). Owner 2026-11-18:
leave it for now.
**Gap 2, the free feed is not the tape.** It carried 2.0%, 0.2% and 0.5% of the volume of those three stocks; 6
to 22 of about 70 minutes had no bar at all. On the 18 earlier live longs against the same setup found on the
official tape: same entry minute in 12, the live stop tighter than the real candle's low in 12 (median 0.5%),
and on the 14 scored both ways the live book made -3.54% per trade against -1.47% for the rule on real candles.
The live long book has not been trading the tested rule; it has been trading it on different candles. Owner
2026-11-18: connect Schwab market data, keep the free feed as the fallback. `sgt.intraday.schwab_md` reads Schwab's
1-minute candles (read-only, not wired into a book); `scripts/schwab_md_check.py` must first show on a real login
that they match the official tape and arrive in real time. Option 2 (bars in real time) is only worth building on
a full-tape source: faster bars from the free feed would be faster wrong candles.

**Rule survey, 2026-11-18 (owner: "survey the rules ... not one general rule for every scenario").** Two frozen
plans, each run once.
(1) `prereg_long_feed_replay_2026-11-18`: the long book replayed on the free feed's past candles for all 2,464
tested alerts. The free feed (a median 0.55% of the volume) does NOT make the long book worse: found on its
candles the book makes -1.34% per trade (1,463 trades), on real candles -2.07% (2,139); the 665 alerts the feed
shows no setup for are the rule's worst (-2.95%, 9% wins). The morning's claim from 14 live trades is withdrawn.
Its stops are 0.6% too tight (median). A lower stop passed the frozen gate on training and, for the registered
2.0% pad, on the held-out events too (822 events), but per trade it is worth +0.07 to +0.15 points there and not
distinguishable from zero: the gate (size x net) rewards the smaller size of a wider stop. Not adopted as a
repair; the same saving is a smaller size. Held-out confirms the main finding: free feed -1.84% per trade against
-2.32% on real candles. 45% of the rule's trades are stopped on the bar they fill; for "buy the open after the first red
candle" 68%, with 13% winners.
(2) `prereg_scenario_map_2026-11-18`: every alert placed by how far the stock had already run from its low
(RUN) and whether it was still at its high. The median alert arrives 45% above the day's low. The plain long
loses in all six scenarios in both samples (-0.1% to -4.5% in 30 minutes after costs). The fade's edge sits in
the middle and late bands; the one scenario that passed on training (late, off the high: +2.98%) did not confirm
on the held-out events (+1.51% against +1.04% for the rest). An entry that waits for the red candle's low to hold
one or two candles FAILED (-1.23% / -1.46% per trade against -1.17% for today's entry at equal size).
What it means: there is no better way into the same alert for a long. Lead for the short book, to be judged on
new alerts only: fades on EARLY alerts (RUN under about 34%) lost in both samples (-0.2% to -1.2%).

**2026-11-18, official (the day the site looked good; owner: "I've only seen good results on the site today").**
Trading books +$427: fade +$409 (one short), longs +$18 (one settled). Model books: megacap +$86, megacap 15 -$88,
long calls +$14, overlay +$302; yardsticks -$67 / -$936 / -$171 (market).
- Short GMM (intraday high; middle of its run, off the high): 2.0588 to 1.36 in the hour, +32.7% net, +$409 at
  the guard's 25% size. 10,000 shares on the IBKR list at a 505% annual fee. **Rule win.**
- Long SKYA (break of structure; middle of its run, at the high): 3.34 to 3.39 on the 30-minute timer, +0.78% net,
  +$18; the stock closed 4.13 (high 4.39). Rule win, small. The trader on it: see section 6b (his matrix, now in
  the texts and tracked on every long).
- Long GMM (red-candle break): the site showed +5.3% (+$262); **void** officially. The free feed's fill minute
  opened 1.78; the real one opened 1.74, at the stop, and traded 1.73, so the order is cancelled by the book's own
  rule. A resting buy-stop would probably have filled at 1.785 and reached the 1.875 target at 11:16: the void is
  the rule's caution, not a loss. Classification: **execution gap (thin feed)**, in our favour on the site and
  against us in the record.
- Three longs watched before the owner switched the book back on at 10:46 (CUE -3.19%, SVRE -3.62%, CLRO -1.74%;
  about -$358 at the book's sizes): not trades, not in a total. Root causes in the entry above.
So the day was good because of the short. The five long setups together: 2 small wins, 3 losses, about -$340 had
all been traded. Live long record after it: 16 trades, 5 wins.
What changed that day (all live by the night's deploy): armed long texts (first samples 60 s ahead of the fill
text), the alert channel asked every 15 s (the seven alerts after it arrived a median 11.6 s after posting, two
of them 22 and 42 s: watched), no text lost silently, the nightly scenario label (24 alerts labelled the first
night), the price at each long text (`text_px`: CUE 3.53 against a booked 3.57; SVRE already past its target at
1.11; CLRO 7.38; SKYA 3.37), the trader's matrix in the long texts and his rule tracked.
Deep look at the long book the same day (exploratory, both samples, 1,892 replayed live-style trades cut about 60
ways by setup, place in the move, alert type, news, time, price, stop distance and pairs of these): not one slice
positive in both samples; least bad $5-10 stocks (-0.31% / -0.42%) and 11:00-13:00 (-0.86% / -0.57%).
Correction: SKYA was first described to the owner as a "late, at the high" alert from a rough reading; the
official label is middle, at the high (61% above the day's low; the late band starts at 63.1%).

### 2026-11-30 (Mon): two losing longs (GLXG, WFF) and two skipped shorts (DDC, APUS)
Day: shorts 0 entered (36 alert rows: 33 filtered, 3 skipped); longs 3 bought, all base breaks at test size. Three
records per trade, never mixed: live paper path / settled replay / execution model. None is a broker fill.

| Trade | Live paper path | Settled replay (official candles) | Execution model (official quotes, 1 s) |
|---|---|---|---|
| GLXG long | 2.215 at 10:59:05 ET, out 1.975 at 11:03:33: -10.84% gross | 2.2099, out 2.02 at the stop inside the entry minute: -8.59% gross, -9.33% net | 2.20 at 10:59:06.5, out 2.01 at 10:59:56.0: -8.64% (5 s latency: -6.91%) |
| WFF long | 1.38 at 13:55:04, out 1.33 at 14:01:12.8: -3.62% gross | 1.3801, out 1.33 in the 14:00 candle: -3.63% gross, -4.36% net | 1.38 at 13:55:05.6, out 1.33 at 14:00:03.9: -3.62% (5 s latency: -4.32%) |
| SMMT long | 20.155 at 11:47, time exit 20.40: about +1.2% | +1.24% gross, +0.82% net | modeled, not reviewed here |

**Verified mechanics.**
- GLXG: the setup is confirmed on the tape (base 2.01 to 2.09, 3.98% wide; break candle closed 2.2001 on 221,536
  shares). The tape first traded at the 2.02 stop at 10:59:54.99 ET, 49 s after the booking. The free feed first showed
  a print under the stop at 11:03:33.7 (3 min 39 s later); the between-candle look acted 8 s after that print. Booked
  2.215 against an official offer of 2.20 (4,900 shares). Official bid at the live detection: 1.97.
- WFF: the official record says feed-only: on the tape the ten minutes before the break spanned 5.34% (1.31 to 1.38;
  limit 4%), so no base break existed there. The offer showed 100 shares against a 268-share order. Tape first traded
  at the 1.33 stop at 14:00:02.87; the free feed's first print there was 14:01:12.76 (100 shares, verified against the
  feed's own trade list); the between-candle look acted at 14:01:23.83: **11.1 s after its source print, 81 s after
  the tape.** Official quote at that moment 1.32 x 1.33.
- DDC short (skipped): the free feed had no print from 09:48 to 10:12 ET while the tape traded 1.74 million shares in
  the registered entry minute. APUS short (skipped): halted 09:40:49 to 09:45:49 per the alert service; the tape's gap
  agrees. WFF short (skipped): no free-feed print inside its registered entry minute.

**Uncertain attribution.**
- GLXG's loss is not a data loss. The failed price move is about -8.6% on every record, perfect data included. The
  live path's additional -2.2 points split into -0.6 (entry reference above the official offer) and -1.6 (the later
  exit). One trade; a later sighting of a stop can fall either way (between the two times the tape traded back to 2.08).
- WFF's three records agree at about -3.6% gross. The 11 s is the monitoring path's own lag; the 70 s before it is
  the feed's coverage. The between-candle look fired; that is not stop protection.
- Hypothetical, outside every total and never orders: DDC would-have +26.4%, WFF short would-have +5.1% (bar-priced).
  They describe data and eligibility, not profitability.

**Exploratory hypotheses.** None put forward; no rule search was opened from these losses. Checked against prior
work rather than treated as new: the 7.09% stop-distance cutoff is candidate W of `prereg_long_risk_2026-11-12`, FAILED
on training (p 0.033 against 0.0125), never a gate, and was tested on the old one-minute-setup book, not the base
break; the adopted risk sizing was applied to GLXG (30.4% of test size for an 8.8% stop distance) and the red-candle
exit is not part of the base break by its 2026-11-19 specification. "Skip breaks bought far above the base top" is
UNTESTED as a hypothesis: the one look that exists (`prereg_long_cost_cap_2026-11-20.md`, one of nine disclosed
exploratory looks on training alerts: bought 3%+ above the base top +1.09% on 57 trades against -0.62%) has no
interval, no later-period run and no fixed threshold; it neither supports nor rejects the idea. Buying at the base
top instead of the candle close was tested and is worse (-0.48% against -0.21%, `long_entry_timing_2026-11-20.md`).
Classification of both losses: failed price move, with a data/timing component on the live path that is the known
one-exchange limitation (owner, 2026-11-30: "confirmed examples of the existing market-data limitation").

### 2026-12-01 (Tue): BIAF short, stopped (live estimate -21.1% before costs)

A focused reconstruction (owner, 2026-12-01), from the alert rows, the decision record and the official tape
(43,084 prints and 13,819 quotes, 10:00 to 10:32 ET, read whole). Times ET.

| Step | Time | What |
|---|---|---|
| Alert (momentum) posted | 10:00:05 | received 10:00:16.5 (11.5 s; the channel's push) |
| Sources read | 10:00:21 to 10:00:23 | vendor news feed: nothing; EDGAR: S-1/A 5.7 days old, 8-K today; a broker's stock-loan list: 150,000 shares, 90.9% a year (a list, not a locate); the other broker: not shortable |
| Channel's own NEWS alert for the stock | 10:00:26 | its row refused (news rule); it does not touch the first alert's row, by design (below) |
| Entry, inside the registered entry minute | 10:01:02.87 | estimate 2.04 = the one-exchange print of 10:01:01.4. Tape then: bid 2.00 x 100, ask 2.06; one second later bid 2.00 x 100, ask 2.01 x 900. 613 shares ($1,250) |
| Path | | 2.31 at 10:02; 1.60 at 10:04 (the short +21.6% ahead); a 5-minute trading pause 10:05:07 to 10:10:07; about 1.80 until 10:22; 2.51 at 10:30 |
| First official print at the stop (2.448) | 10:30:28.200 | 2.45, 300 shares; first on the one-exchange feed 10:30:28.336 |
| Detected | 10:30:31.105 | 2.9 s after the first official crossing, on the feed's 2.47 print of 10:30:30.92. Ask then 2.49 x 500 |

**The loss in parts (unrounded: entry 2.04, stop 2.448, estimated exit 2.47).** Movement to the stop -20.000%.
Beyond the stop -1.078% (2.448 to 2.47: the market kept rising for the 2.9 s; average traded price in each second from
10:30:28 to 10:30:32: 2.44, 2.47, 2.48, 2.47, 2.49). Together -21.078%, the price result. Costs, a MODEL and not an observation: 1.750% =
modeled round-trip spread 1.250% + ASSUMED locate 0.5%. After costs -22.83% (about -$285). No double count: both
prices are trade prints, and the modeled spread is the allowance for selling at the bid and buying at the ask. What
the quotes showed: the bid was 0.5% to 2.0% under the entry print and the ask 1.0% over the exit print, 1.5% to 2.9%
for the two sides, so the modeled 1.25% is at or below what this trade's quotes showed, not above it. The locate was
never quoted; the list's indicated rate for one day (of 360) would be 0.25%.

**Did the prices support the size?** Not at the displayed quote: 613 shares against 100 shown at the bid at the
entry and 400 to 500 at the ask at the exit. The tape traded 224,000 shares in the entry minute and about 28,000 a
second at 2.45 to 2.50 at the stop, so the size is small against trading, large against the top of the book. The
execution model prices exactly this each night from the quotes.

**The filing.** The flag "S-1/A" is a form type on file within 30 days; the bot does not read the filing. Read now:
Amendment No. 1 (accepted 2026-11-25 16:00:59 ET) to the S-1 of 2026-11-20, file 333-300194: a RESALE registration.
Selling stockholders may resell up to 999,673 shares issuable on warrants from a private placement of 2026-10-08;
"We are not selling any Common Stock under this prospectus". A notice of effectiveness was posted 2026-11-30. The
bot knew the flag before the entry (it was 5.7 days old). It is not a company sale, it did not become available
that morning, and nothing shows it caused the rise. The texts overstated it; corrected (below).

**Entry hypothesis and the evidence at the decision.** The fade: a small stock spiking on an alert with no company
news gives the spike back within the hour. For it: a tested alert kind, nothing in the vendor's news feed, shares on
a loan list. Against it, and held by the bot at the time: an 8-K (press release) accepted at 08:30 that morning,
catalyst posts from 08:02 (a patent allowance), and the channel's news alert 36 s before the entry. The vendor's
feed held no article for this company in 14 days, so "no news" was a blank in the feed, not a fact about the company.

**Is that a recurring mechanism, and has it been tested?** Yes, three times, each on the relevant population:

| Evidence the news rule does not use | Test | Result |
|---|---|---|
| The channel's own news alert before the entry | `prereg_fade_channel_news_2026-11-20`, one held-out run | FAIL as a gate: those fades made +3.27% (n 36); the code stays |
| An 8-K since the previous close | `prereg_fade_filings_2026-11-05` | both gates FAIL: +0.79% (n 401) against +0.95% without; display only |
| Catalyst posts while the feed is blank (AMIX 2026-11-10) | `prereg_fade_x_2026-11-08`, recorded forward | undecided: decides once at 60 per group; not read early |

No new rule is proposed: the one untested route is already registered and running, and BIAF is one row in it.

**Classification: strategy loss (a stop) with no eligibility, arithmetic or stop-detection defect.** It is a short
of the registered cohort (from 2026-11-23; early look at 25 priced trades); the nightly ledger decides whether it is
priced or carries an exclusion flag. Two REPORTING defects were found and fixed:

- **The entry text never reached the phone.** `Sms.send` cut a body at 1,500 characters; the carrier limit of 1,600
  counts a styled letter or an emoji as two. The four longest entry texts attempted up to then were refused whole:
  NCPL, XLAB and KIDZ on 2026-11-27, BIAF today (two more followed before the fix was running: the AMBR review
  below). Each was listed in that night's digest as not delivered and was not acted
  on. A text is now sent whole, in parts, and a refusal is recorded with its status.
- **Wording.** The exit text appended "an offering was filed (S-1/A) in the last 30 days" to its "Why" line; the
  entry text said "offering filed ... company selling shares"; both texts said "no company news". The price move
  describes the result; a flag known at the entry does not explain it (owner: "a filing flag alone does not establish
  causation"). The flag is now its own line, named for what it is, and the news label says "no news in our feed".

The settled replay (20:40 ET) and the execution model (21:25 ET) write their own rows for this trade; they are in the
midnight summary and are not restated here.

### 2026-12-01 (Tue): AMBR short, 60-minute exit (live estimate -3.2% before costs, -4.5% after)

Added to the same focused review on the owner's word (2026-12-01); not a second audit. From the alert rows, the
decision record and the official tape (11,807 prints and 6,958 quotes, 12:55 to 14:02 ET, read whole). Times ET.

| Step | Time | What |
|---|---|---|
| Earlier that day | 09:35 to 09:41 | three channel alerts, all refused: 0.82 and 0.89 (under the $1 floor) and the channel's own NEWS alert at 09:36:09. Previous close 0.64 |
| Alert (new high) posted | 12:57:47 | received 12:57:52.0 (5.0 s; the channel's push) |
| Sources read | by 12:57:55.7 | vendor news feed: nothing today; EDGAR: a 6-K accepted 07:40:47 that morning, no registration or prospectus form in 30 days; a broker's stock-loan list: 900,000 shares, 5.35% a year (list stamped 12:34:21, received 12:45:02; a list, not a locate); the other broker: not shortable; 19 catalyst posts in 24 hours (third-quarter results that morning) |
| Entry, inside the registered entry minute | 12:58:05.02 | estimate 1.085 = the one-exchange print of 12:58:00.83 (4.2 s old). Tape at the decision: bid 1.09 x 9,000, ask 1.11 x 200, the same one second later. 1,152 shares ($1,250) |
| Path | | 1.13 in the entry minute, 1.12 at 12:59; under the entry from 13:05; low 1.02 at 13:10:36 (the short +6.0% ahead); back to the entry at 13:16; 1.06 to 1.10 until 13:31; 1.145 at 13:32; high 1.20 at 13:37:43 (-10.6%); 1.18 again at 13:46; 1.10 to 1.13 from 13:49 |
| 60 minutes after the entry | 13:58:05.02 | exit decided 13:58:10.15, on the loop's next pass 5.1 s later |
| Exit estimate | | 1.12 = the one-exchange feed's last round-lot print, of 13:56:00.94 (129 s old, recorded as such). Tape at the decision: bid 1.11 x 2,100, ask 1.12 x 800, the same one second later; last official print 1.1187 at 13:58:08.58 |

**The -4.5% reconciled (unrounded: entry 1.085, exit 1.12).** Price result -3.226%. Costs, a MODEL and not an
observation: 1.234% = modeled round-trip spread 0.734% + ASSUMED locate 0.5%. After costs -4.460%, texted as -4.5%
(about -$56). No stop was involved (it stood at 1.302). No double count: both prices are trade prints. What the
quotes showed at the two decisions: a sale at the bid (1.09) and a cover at the ask (1.12) is -2.75% before any
locate, against -3.96% in the live estimate before the locate: the entry print was 0.5% UNDER the bid by the time of
the decision. That comparison is displayed quotes, not a fill, and for this stock on this day not even a permitted
order: the short-sale restriction was in force (below), under which a short may not be sold at the bid. The locate was never quoted;
the list's indicated rate for one day (of 360) would be 0.015%.

**Entry eligibility, checked line by line: no defect.** A tested alert kind in regular hours; price inside $1 to
$50 at the entry (it had crossed $1 within the half hour before); no article for the company in the vendor's feed
since the previous close; beta 1.5; no alert on any of the seven prior days (rule F8); shares on the loan list. The
three earlier alerts do not make this one a duplicate: the tested rule and the live book both take the first alert
of the day that passes the price and hours checks (`telegram_alert_test.primary_events`, then the first per stock
and day), so in the tested events too this alert is AMBR's event. **Quote freshness:** 4.2 s at the entry; 129 s
at the exit, where the feed's last print equalled the official ask in force. **Size:** 1,152 shares against 9,000
shown at the bid at the entry and 800 at the ask at the exit (352 shares beyond the displayed size); the tape traded
256,000 shares in the entry minute and 12,000 in the exit minute. **Borrow evidence:** a list entry at one broker,
13 minutes old by receipt; not a locate, and the other broker listed none. **The timer:** 60 minutes plus one loop
pass; the exit text was delivered.

**One thing the live paper book does not model: the short-sale restriction.** AMBR's low on 2026-11-30 (0.6298) was
more than 10% under its previous close (0.7195), so the restriction carried into 2026-12-01: a short sale had to be
priced above the best bid, so the sale at the bid that every record here assumes was not available. The nightly
execution ledger marks exactly this (flag `ssr`, label UNRESOLVED) and leaves the trade out of the priced
baseline; whether such an order would have filled is the registered question of variant `short-ssr-limit-v1`,
whose results are sealed. Known, flagged every night, and not a new defect; no rule changes from this trade.

**Did the fade develop?** Yes, then it failed. Of the 60 official minute closes in the hold, 17 were under the entry
(between 13:05 and 13:17, and 13:24 to 13:29), 7 at least 2% in the short's favour, 4 at least 3%, one at 5.5%; one fifth of
the hour's 3.9 million shares traded under the entry and the hour's average traded price was 1.122. At 15, 30 and
45 minutes the minute close stood at +0.5%, +1.4% and -2.3% for the short.

**Hindsight against what could be seen.** Hindsight: the low of 1.02 (one print, 12.5 minutes in), and the fact
that 13:32 began a second leg up. Seen during the hold, by the book itself on its own feed: the same marks, among
them 1.02 at 13:10:36. Nothing in the registered rule acts on a mark other than the 20% stop and the clock, and
that is a tested choice, not an omission: 84% of tested fades show +3% at some point in the hour (section 3, 6);
leaving a winning short once its low is 5 to 20 minutes old favours no cell of 12 (`prereg_timing_maps_2026-11-17`);
a profit target, a trailing stop and a two-line exit all earn less than the hour (section 4). After the exit the
stock went on to 1.32 by 15:00, above where the stop stood: on this trade the clock cost less than staying.

**Would a shorter hold have helped?** On this trade a 30-minute exit shows +1.4% before costs. On the tested events
the answer is already on record and goes the other way: 15 minutes +0.18%, 30 minutes +0.65%, 60 minutes +0.97%
a trade (section 3, 3); leaving a short that is losing at half time is a wash (`prereg_fade_time_cut_2026-11-17`);
two hours and to the close earn less than the hour (`prereg_fade_hold_2026-11-05`). One trade does not reopen it.

**Against BIAF, without assuming one cause.**

| | BIAF | AMBR |
|---|---|---|
| Alert, time | momentum, 10:00 | new high, 12:57 |
| Stock on the day at the entry | about +38% | +69%, higher through the morning |
| Best point for the short | +21.6% after 3 minutes | +6.0% after 12.5 minutes |
| How it ended | one spike through the 20% stop at 29 minutes | a drift up, closed by the clock at -3.2% |
| Registration or prospectus form in 30 days | yes (a resale S-1/A) | none |
| Shared, and known to the bot at both entries | a company release that morning (8-K; 6-K), catalyst posts (16; 19) and the channel's own news alert, while the vendor's feed held nothing for that day | |

What is shared is an input, not a demonstrated cause: two trades cannot show that the missed release made either
loss, and the day's third short (ELPW, no catalyst posts, no 8-K) is one trade as well. The vendor's feed held one
AMBR article in 14 days, the notice of the report date (2026-11-24); it has none for the results themselves.

**Which research question this adds to.** One, already registered: `prereg_fade_x_2026-11-08`, amendment A2, fades
our news filter calls no-news with at least 3 catalyst posts in 24 hours against those with none; forward only,
decided once at 60 per group, not read early. AMBR (19) and BIAF (16) are rows of the first group, ELPW (0) of the
second. Closed tests it does not reopen: an 8-K or 6-K since the previous close (`prereg_fade_filings_2026-11-05`,
FAIL as a gate), the hold (above). `prereg_fade_channel_news_2026-11-20` is NOT its test: that population is a news
alert after the fade's own alert, and AMBR's came 3 h 21 min before it. One feature has no test of its own: earlier
alerts the same session that were refused on price. Such events are inside every tested average (they are the
day's first eligible alert); the nearest closed test is alerts before the open (`prereg_fade_premarket_warm_2026-11-17`,
p 0.24). It is recorded as an observation on one trade; no rule is proposed from it.

**Classification: strategy loss (the clock) with no eligibility, quote, arithmetic or exit defect.** A short of the
registered cohort, like BIAF. The reporting defect above recurred before its fix was running: the entry texts of
ELPW (11:57) and AMBR (12:58) were refused like BIAF's, so none of the day's three entry texts arrived; the three
exit texts did. Six entry texts in all (three on 2026-11-27, three today).

**The three records, as written that night (none is a broker fill).**

| | Live paper estimate (one-exchange prints) | Settled replay (official candles) | Execution model (official quotes, 1 s later) |
|---|---|---|---|
| BIAF | 2.04 to 2.47: -21.08%; after modeled costs -22.83% | 1.969 to the stop 2.3628: -20.00%; after modeled costs -21.75% | sale 2.00, stop 2.40 at 10:29:41: -20.00%; after the assumed locate -20.50%; with 5 s of delay -24.26%. Flags: quote smaller than the order, the two brokers disagree on borrow. Label MODELED (no exclusion flag): priced |
| AMBR | 1.085 to 1.12: -3.23%; after modeled costs -4.46% | 1.0851 to 1.1131: -2.58%; after modeled costs -3.81% | sale 1.09, cover 1.12: -2.75%; after the assumed locate -3.25%. Flags: quote smaller than the order, the two brokers disagree on borrow, short-sale restriction. Label UNRESOLVED: not priced |

The three differ by where the entry is read (a print 1.5 to 4 s old, the entry candle's open, the bid one second
after the decision) and by the costs each carries (modeled spread plus assumed locate in the first two; the quotes
themselves plus the assumed locate in the third).

### 2026-12-01 (Tue): the whole day, every trade and model-book decision

The owner asked for the day audited whole (winners, refused and missed setups, model books), not only its losses.
The audit is `docs/findings/day_audit_2026-12-01.md`; what it adds to the two reviews above:

- **Reconciled:** 94 alerts, 66 rows, 3 shorts (BIAF stop, ELPW +10.74% settled, AMBR -3.81%), 1 long (LAES +1.05%
  settled), 1 long qualified and not opened under the cost cap (GLAS), 1 skip (HXHX: a real pause inside the alert
  minute and a reopening the one-exchange feed did not show). Every table adds to its population.
- **The winner is a row like the others.** ELPW: the fade developed inside the entry minute and held to the clock;
  the hour's low was not an exit the rule could know.
- **Borrow:** none of the day's three shorts, and none of the 13 shorts of the registered cohort through 12-01 (16
  with the three of 12-02), was shortable at the paper broker; the other broker's list showed shares for all of
  them. Flags only. Unresolved, and the
  reason an order test at the paper broker would only exercise rejects.
- **Model books:** the returns of 12-01 belong to the calls of 11-30. What the missed close cost is the 12-02
  session: two books carried those calls with no decision behind them. A carried return is labelled in the reports
  from #245; it is never a model call.
- **Lesson (process):** a failure that recurs by a new path is a class. After 11-13 and 12-01 the whole path from
  "decision" to "close" was read and four more ways to the same state were closed before they happened (a half
  written decision file, an unreadable one, a request hanging past the close, a restart in the last ten minutes).
- **No new rule.** BIAF's pattern (the channel's own news alert before the entry) is the population the held-out
  test of 2026-11-20 already answered (FAIL as a gate).
- **Owner's answers, 2026-12-02 (built in #248, #249):** a model decision is applied only when its book orders are
  written; a book step that raises is retried inside the last ten minutes of the session, and what still fails is
  never marked done (with a valid decision the calls it does not renew are closed, the rest is named and texted).
  After the close a book holding calls nobody renewed is texted with its dollars and nothing is closed: closing at
  the next open was a proposal (`model_book_recovery_proposal_2026-12-02.md`), adopted by the owner that evening for
  the simulated books and built in #250 (exit at the listing exchange's opening-auction print, a labelled assumption). The ETF job writes no new signal from
  prices that failed their check, flattens nothing, and reports a due rebalance as pending every night.
- **Sizes are read, not solved back:** shorts 1.25% of $95,057.66 = $1,188.22 each (default 5% x drift scale 0.25);
  the long $428.64. The sender fix was seen working on 12-02 (three entry texts of about 1,600 characters accepted).
- **Options:** a call option in place of the stock on the megacap long-call signal is specified, not traded. The
  free option feed's quotes are modified by the vendor, so the recorder that now runs keeps no option price and
  answers only whether the selection rule and our capture work (`options_arm_plan_2026-12-02.md`).

### 2026-12-02 (Wed): BFRG short, stop seen late (three records: -20.0% live before costs, -21.2% settled, -21.2% modeled)

A focused reconstruction from the alert rows, the decision record, the exit-source record and the official tape
(20,118 prints, 9,275 quotes, read whole; the one-exchange feed's 360 prints beside it). Times ET. Size: 1.25% of
$94,881.20 = $1,186.01 (391 shares at 3.03), read from the decision record.

| Step | Time | What |
|---|---|---|
| Alert (volume increasing) posted | 13:46:47 | received 13:46:59.9 (12.9 s; push) |
| Sources read | 13:47:03 | vendor news: nothing; filings: none flagged; a broker's stock-loan list: 25,000 shares at 13.5% a year (a list from 13:37, not a locate); the paper broker: not shortable |
| Channel's own NEWS alert for the stock | 13:47:10 | its row refused (news rule); it does not touch the first alert's row, by design |
| Entry, inside the registered entry minute | 13:47:24.1 | estimate 3.03 = the one-exchange print of 13:47:20.3. Official quote then: bid 3.00 x 600, ask 3.01 x 500 |
| Path | to 14:11 | official low 2.98, high 3.49: the fade never developed (best about +1.7%) |
| **Stop crossed** (stop 3.636) | **14:11:35.151** | first official print at or above it: 3.64, 498 shares; 3.73 thirteen milliseconds later, the hour's high. Quote at the crossing: bid 3.59 x 100, ask 3.65 x 600; one second later bid 3.62 x 100, ask 3.65 x 500 |
| What our live feed showed | 14:11 to 14:27 | nothing at the stop: its highest print of the whole hour was 3.62. It carried 0.7% to 2.2% of the shares traded |
| The stop level reached again | 14:15, 14:23 | minute highs 3.6399 |
| **Detected** | **14:27:05.8** | by the official-tape check, reading the 14:11 one-minute candle once it was free: 15 min 30.6 s after the crossing. Our feed's last print then: 3.43 (14:26:41). Official quote then: bid 3.40 x 2,500, ask 3.41 x 300 |
| Exit text | 14:27:06 | "stop triggered on the official tape about 15 minutes ago (the free live feed did not show it); booked at the stop level, or at that minute's open when it opened above it" |

**What was booked, and what it is.** The live record books the cover at 3.636, the stop level, with the exit time
14:11:00 (the candle's start, labelled "not a print time" in the record). That price is the rule's assumption, not an
execution and not a price seen live: nothing of ours was watching the tape at 14:11:35. It is not the favourable
choice either: at detection the ask was 3.41 (the short would have been down about 12.5% there, an exit the rule
could not take because its stop had triggered 15.5 minutes earlier), and at the 60-minute clock 3.44. A resting stop
order would have become a market order at the crossing, where prints ran from 3.64 to 3.73 inside the same second
against 600 shares shown at 3.65: somewhere past the stop, by an amount nobody can know.

**The three records, side by side. None is a broker fill; none is preferred.**

| Record | Entry | Exit | Result | What it is |
|---|---|---|---|---|
| Live estimate | 3.03 (one-exchange print) | 3.636, the stop level, booked at 14:27:05 for the 14:11 candle | -20.00% before costs | what was texted; the exit is the rule's assumption |
| Settled, 20:40 | 3.0899 (the tested entry bar on the official tape) | 3.7079, that entry's own stop level | -20.00% gross, -21.23% after a modeled 0.73% cost: about -$252 | the registered replay; its stop is 20% above ITS entry, which the tape's 3.73 reached |
| Execution model, 21:25 | 3.00 (the bid one second after our decision) | 3.62 (the ask when that entry's stop, 3.60, was crossed at 14:11:19.0) | -20.67% gross, -21.17% net: about -$251; stressed fill -24.83% | real quotes at our own decision time; labelled UNRESOLVED (borrow conflict, short-sale-restriction flag) |

Each record has its own entry and therefore its own stop level (3.636, 3.708, 3.60) and its own crossing time. They
agree on the sign and within 1.2 points. The differences are the entry price each one is allowed to use, not noise
to be averaged away and not a menu.

**Was the correction recorded honestly?** Checked on the row: the revision record keeps what the check replaced (no
exit yet, last live print 3.43 at 14:26:41), when it decided (14:27:05.77), its source (the official one-minute
candle, about 16 minutes old), the candle time with the note that it is not a print time, and the age of the source
(966 s). The decision log has the same transition. Nothing was overwritten without a copy. One display defect, fixed
in #250: the trade's card showed "cover 3.64" on the 14:11 candle and did not say when the book learned of it; the
card now prints the booked price as an assumption, the minute the tape reached the stop, the time we saw it and our
feed's last print then.

**Classification.** (1) A loss of the rule: the stock rose 20% from the entry in 24 minutes and the stop is what the
rule pays for that. (2) A data limitation of the live path, the known class (MPU 11-17, GLXG, DDC): the one-exchange
feed never showed the crossing, so for 15.5 minutes the position had no stop in any live sense; the price happened
to fall back in that time and could as well have kept rising. (3) Not a recording defect; one display defect, fixed.

**Not concluded.** The channel's own news alert came 14 s before the entry, as with BIAF the day before. That is
the population the held-out test of 2026-11-20 answered (FAIL as a gate); two trades are an observation, the files
are not re-cut, and no rule follows. The stock-loan list showed shares; the paper broker did not; the trade also
carried the short-sale-restriction flag. Whether this short could have been opened at all is the open question of
the whole book, not of this trade.

**What would change the class (2) outcome, and what it would not prove.** A real-time full tape in the live stop
check: the crossing would have been seen at 14:11:35 instead of 14:27:05. That is a paid entitlement, not
authorized; its acceptance test is written down before any purchase (`locate_feasibility_2026-12-02.md`, section
4: the first print at or above the stop seen within 5 seconds, on 20 consecutive alerts). It would make the stop
timely. It would not make this trade a winner: every record above already charges the stop.

The day's other two shorts, same three records: EZGO +25.0% live, +22.54% settled, +26.61% modeled (UNRESOLVED:
thin, borrow conflict, restriction flag); TDIC +0.4% live, +2.38% settled, +1.65% modeled. Settled, the three
shorts sum to about +$44 on $1,186 each.

### 2026-12-07 (Mon): ICCM short, stop seen late (live record -20.0% before costs; our feed showed +10.4% when the stop was booked)

A focused verification of the known missing-stop class (MPU 11-17, GLXG, BFRG 12-02), not a new audit. Read from the
alert rows, the decision record, the exit-source record and the official tape (23,769 prints from 09:51 to 10:18,
read whole; the one-exchange feed's 105 prints beside it). Times ET. Size: 1.25% of $95,194.42 =
$1,189.93 (988 shares at 1.205), read from the decision record.

| Step | Time | What |
|---|---|---|
| Alert (volume increasing) posted | 09:50:10 | received 09:50:17.0 (7.0 s; push) |
| Sources read | 09:50:18 | a broker's stock-loan list of 09:40:28: 85,000 shares at 191% a year (a list, not a locate); the paper broker: not shortable. The vendor's news feed held nothing; the row carries a current-report flag (posts cite a 6-K that morning; the filing itself was not read for this review, and a flag is context, not a cause) |
| Channel's own NEWS alert for the stock | 09:50:33 | its row refused (news rule); it does not touch the first alert's row, by design |
| Entry, inside the registered entry minute | 09:51:08.3 | estimate 1.205 = the one-exchange print of 09:51:05.9. Official quote then: bid 1.21 x 300, ask 1.22 x 1,200 |
| Path | to 10:01 | official minute bars from the entry minute: low 1.19, high 1.43 |
| **Stop crossed** (stop 1.446) | **10:01:45.222** | first official print at or above it: 1.45, 2 shares (odd lot); the first of 100 shares or more 94 ms later (1.45, 129 shares). 352 prints and 71,052 shares at or above the stop, all inside 6.08 seconds (the last at 10:01:51.303); high 1.47. Quote at the crossing: bid 1.44 x 300, ask 1.45 x 2,500 |
| What our live feed showed | 09:51 to 10:18 | nothing at the stop: its highest print was 1.435 (26 shares, 10:01:44.997, a quarter of a second before the crossing) |
| After the crossing | 10:02 to 10:17 | the official tape fell to 1.00 (10:14) |
| **Detected** | **10:17:10.6** | by the official-tape check, reading the 10:01 one-minute candle once it was free: 15 min 25.4 s after the first print at the stop. Our feed's last print then: 1.08 (10:13:53). Official quote then: bid 1.08 x 5,100, ask 1.09 x 500 |

**Two records kept apart on the row.** The live paper observation: the position open, last print 1.08 at 10:13:53,
+10.4% before costs, no exit. The delayed reconstruction: cover booked at 1.446, the stop level, exit time 10:01:00
(the candle's start, labelled "not a print time"), decided 10:17:10.64, source age 970.6 s, -20.0% before costs. The
revision record holds every value the check replaced. The booked price is the rule's assumption. It is not an
execution and it is not a price anything of ours saw. It is not the favourable choice either: at detection the ask
was 1.09, where the short was up about 9.5%; the rule cannot take that exit because its stop had triggered 15
minutes earlier. A resting stop order would have become a market order at the crossing, against 2,500 shares shown
at 1.45 and prints to 1.47 in the next six seconds: at or a little past the stop, by an amount nobody can know. This
one difference of about 30 points is one observation. In BFRG the same delay hid a loss that stayed a loss. The delay
neither helps nor hurts as a rule; it removes the stop for a quarter of an hour.

**What the delayed booking changed in the live state, and what it did not.**

| State | Rule in the code | This trade |
|---|---|---|
| The position | open to closed at 10:17:10.64; live marks stop; the owner's pending NO request is expired ("trade closed") | so recorded |
| Short book limits | count requests and open shorts only: 40 open, 200% of the book | 1 open and 1.25% before, 0 after. Never near a limit: the next short (JLHL, 10:59:08) would have passed with ICCM still open |
| Size of later trades | book value from settled trades only | unchanged: JLHL sized on the same $95,194.42 at 1.25% |
| Second short on the stock, 7-day repeat rule | count the alert in any state | unchanged |
| A long on the same stock (owner 2026-11-20: no long while our short on it is open) | the lock follows the short's status | released at 10:17:10, by the reconstruction alone until 10:51:08 (when the live timer would have closed the short); on the full tape the short had ended at 10:01:45. In those windows no ICCM long was armed, opened or recorded |
| The day's texted total | closed estimates, open trades at their last mark | from 10:17:10 carries the booked stop in place of the last mark (1.08) |

So the delayed booking does change live state: it closes the position, removes it from the open count and releases
the long lock on that stock. Today it released no limit that was binding and permitted no trade that was taken.
That is one day's observation and no proof for a day when a limit binds: the general case is in the JLHL entry
below ("State after a stop booked afterwards") and in `tests/fast/test_retro_close.py`. After estimated costs
(1.750%) the live record is -21.750%, about -$258.81.

**One defect, fixed with this entry.** The exit text of 10:17:10 read "Shorted $1.21 → bought back $1.45" above the
late-stop line: a price booked by rule, worded as a cover, sent while the market was 1.08 x 1.09. (The trade card on
the site has said "an assumption, not an execution" since #250; the text had not been changed.) A stop booked
afterwards now reads "no cover was seen. Booked by rule at $1.45, the stop level: an assumption, not a fill", with
our feed's last print before the check on its own line; the long book's text the same ("no sale was seen"). Wording
only: no price, result, state or rule changes.

**The settled and execution-model records** are written tonight (20:40 and 21:25) and are added here when they
exist. Stated beforehand so it is not read as a contradiction: the settled replay uses its own entry (the first
official minute after the alert plus ten seconds) and therefore its own stop level; it need not show a stop where
the live record does. None of the three is a broker fill and none is preferred.

**Classification.** The known data limitation of the live path: the one-exchange feed missed the crossing by a cent
and a half, so for 15 minutes 25 seconds the paper position had no stop in any live sense. Not a recording defect;
one wording defect, fixed. No rule is proposed and no search is opened from this trade. Whether the short could have
been opened at all (the paper broker listed no shares; the other list showed them at 191% a year) is the open
question of the whole book, not of this trade.

**What would change it, and what that would not prove.** A real-time full tape in the live stop check would have
seen the crossing at 10:01:45. That is a paid entitlement, not bought: the runner's keys were refused the full tape
again today (seven checks, 11:10). The blocking step is the owner's four-question message about the stock-data plan
(`locate_feasibility_2026-12-02.md`, section 5, message A). A timely stop would make this record's stop an observation instead
of an assumption. It would not make the trade a winner: the full tape did trade through the stop.

### 2026-12-07 (Mon): JLHL short, stop seen live (-21.95% before costs, -22.90% after), and the two stops of the day side by side

Reported with ICCM (above) on the owner's word, as one investigation. Read from the alert rows, the decision record,
the exit-source record and the official tape (42,645 prints in the 13.5 minutes before the exit, read whole; the
one-exchange feed's 787 prints beside it). Times ET. Size: 1.25% of $95,194.42 = $1,189.93 (146 shares at 8.20).

| Step | Time | What |
|---|---|---|
| Before the alert | 10:44 to 10:47, 10:54 to 10:57 | two halts (no official minute bars); the channel posted "halted" 10:54:37 and a NEWS alert 10:55:41 that carried no headline flag (not a tested kind: no row). Reopening print 10:58:40.739: 7.77, 29,880 shares |
| Alert (resumed) posted | 10:58:41 | received 10:58:46.6 (5.6 s; push). A tested kind, the first tested alert of the stock that day |
| Eligibility | 10:58:48 to 10:58:52 | vendor news: none; beta 1.48 (under 3); no alert in the prior 7 days; price inside $1 to $50; a broker's stock-loan list of 10:43:04: 9,000 shares at 119.8% a year (a list, not a locate); the paper broker: not shortable. An F-3 filed in the prior 30 days is flagged on the row: context known at the entry, not a cause |
| Entry, inside the registered entry minute | 10:59:08.32 | estimate 8.20 = the one-exchange print of 10:59:06.05 (100 shares, 2.3 s old). Official quote 0.05 s before: bid 8.24 x 100, ask 8.26 x 100; 0.3 s after: bid 8.11 x 700; official prints in the next 2 s: 8.09 to 8.26 |
| Path | 10:59 to 11:39 | official low 6.89 (11:05, the short up 16%), then a rally: highs 8.70 (11:18), 9.59 (11:30), 9.69 (11:34). Every official minute from 10:59 to 11:50 has a bar: no halt between the entry and the stop, none in the 11 minutes after |
| **Stop crossed** (stop 9.84 = 8.20 x 1.2) | **11:39:03.387** | first official print at the stop: 9.84, 19 shares (odd lot, sweep); the first of 100 shares 0.15 ms later at 9.85. Quote just before: bid 9.76 x 200, ask 9.84 x 100. No official print reached 9.84 before this one (the highest was 9.6899) |
| What our live feed showed | 11:39:03.545 | its first print at or above the stop, 158 ms after the official one: **10.00, 300 shares** (a sweep). Its print before that: 9.735 (25 shares, 11:39:02.67). The feed stepped over 9.84 to 10.00 |
| **Detected and closed** | **11:39:09.30** | by the live monitor's next pass (it runs every 10 s): 5.92 s after the official crossing, 5.76 s after the feed's print. Booked at 10.00 |
| The market at the decision | 11:39:03.5 to 11:39:09.3 | 1,136 official prints, 81,696 shares, 9.77 to 10.21. Official quote at the decision: bid 10.09 to 10.10, ask 10.12 to 10.16 for 100 to 200 shares. Two seconds later: 9.80 x 9.90 |

**What $10.00 is (corrected on the owner's word, 2026-12-07).** An observed last trade: a print of our own feed,
recorded with its time, 5.76 seconds old when the monitor decided. It is not a retrospective assumption: nothing was
booked for a time before the monitor looked. It is also not a demonstrated executable buy price at the decision.
Kept apart:

| | Value | What it is |
|---|---|---|
| Booked cover | 10.00 (300 shares printed, 11:39:03.545) | our feed's last trade of 100 shares or more; three later prints it had were odd lots at 9.95, 9.95 and 10.10 |
| Age at the decision | 5.757 s | recorded, not judged: the live exit applies no age limit to the print it uses (a look that returns a price is used). So "fresh" or "not stale" cannot be said of it; no criterion exists here to say it by |
| Official ask at the decision (11:39:09.27 to 09.31) | 10.12 to 10.16 | what a buy order sent then would have faced first |
| Size shown at that ask | 100 to 200 shares | against 146 to buy: at 100 shown the order is larger than the quote, and nothing is known beyond the top of the book |
| Ask-based estimate of the cover | 10.12 to 10.16, i.e. -23.41% to -23.90% before costs | 1.46 to 1.95 points of the entry worse than what was booked; an estimate from a quote, not a fill |
| Official prints between our feed's print and the decision | 1,136 prints, 81,696 shares, 9.77 to 10.21 | the market moved through the booked price in both directions in those 5.76 s |

The execution model prices this cover from quotes tonight; its figure is reported beside the booked one, not in its
place.

**The reported loss, unrounded.** (8.20 - 10.00) / 8.20 = -21.951% before costs. Estimated costs 0.952% (spread
and the assumed locate). Net -22.903% = -$272.53. In parts: -20.000 points from the entry to the stop level, -1.951
points beyond it (the text's "2.0 points beyond the stop"), -0.952 points of costs (the text's "about 1.0"). The
1.951 points beyond the stop are our feed's step from 9.735 to 10.00; on the ask at the decision the overrun would
be 3.41 to 3.90 points. Arithmetic only: 20 of the 22.9 points lie between the entry and the stop level, so the
larger part of the reported loss is the adverse move up to the stop, not what happened at or after it.

**The two mechanisms.**

| | ICCM | JLHL |
|---|---|---|
| How the stop was found | afterwards: the official one-minute candle, read when it became free | live: a print of our own feed |
| Official crossing to our decision | 15 min 25.4 s | 5.92 s |
| Booked price | 1.446, the stop level: a rule's assumption, no print of ours | 10.00: an observed last trade of our feed, 5.76 s old; not a demonstrated executable price |
| Booked exit time | 10:01:00, the candle's start: 16 minutes before the decision | 11:39:09.30, the decision itself |
| State changed retrospectively | the position closed at the decision (10:17:10), with an exit time and price in the past | no: everything is dated at the decision |
| Entry support | 1.205 against an official bid of 1.21 x 300 for 988 shares: at the bid or better for 300, unknown beyond | 8.20 against an official bid of 8.24 x 100 that became 8.11 x 700 0.3 s later, for 146 shares: not supported for the whole order |
| Borrow | assumed: the paper broker listed none; another broker's list showed 85,000 at 191% a year | assumed: the paper broker listed none; the other list showed 9,000 at 120% a year |
| Cover support | a resting stop order would have met 2,500 shares shown at 1.45 and prints to 1.47; depth beyond the top unknown | a buy at the decision faces the ask, 10.12 to 10.16, with 100 to 200 shares shown for 146; depth beyond the top unknown |
| Halt, gap or missing interval at the stop | none on the official tape; the feed missed the crossing by 1.1 cents | none on the official tape; the feed stepped over the stop by 16 cents in one print |
| Defect beyond the known feed limitation | the exit text worded the booked price as a cover (fixed, #266); the decision line did not say the booking was retrospective (fixed with this entry) | none found |

**What these two trades show, and what they do not.** Verified mechanics: in each the price moved against the
short by enough to reach its stop inside the hour, and the records above say when and how that was seen. Not
established: why either stock rose (a filing flag, a news alert or a halt beside the entry is context, and no cause
is attributed); that the strategy is sound (two stop-outs prove nothing either way); that no enhancement exists.
The borrow is an assumption in both, which is the open question of the whole book: the paper broker listed no
shares, so neither trade is expected in the registered sample. The earlier favourable results for these alert
kinds are tests on historical bars with modeled costs; they stay subject to the execution and validation limits
listed in `exec_baseline_2026-11-21.md`, section 7.

**State after a stop booked afterwards: the general case, not this example.** "No binding limit was released" on
12-07 says nothing about a day when one binds. What the code does, now pinned by `tests/fast/test_retro_close.py`:

| State a decision reads | Source | A stop booked afterwards |
|---|---|---|
| Open count and gross of the short book (40 open, 200%) | the row's status at that moment | the position counts as open until the check decides, and not from then on. With the limit binding, an alert one second before the decision is refused and one second after is taken. Nothing reads the back-dated exit time |
| Second short on the stock that day; the 7-day repeat rule | any row of the stock, whatever its state | no effect: no second short before or after |
| The long book's lock on the stock | the short's status at that moment | ends at the decision. A long that fills between the official crossing and the decision is recorded "our short was open", although on the full tape it was not: the feed limitation again, on the cautious side |
| Size of later trades | settled trades only (book value), the nightly drift flag | no effect during the day |
| The day's texted total, the site | closed estimates at their booked price | carries the booked stop; labelled as an assumption on the card, in the text (#266) and now in the decision line |
| The nightly settle (the frozen replay) | official bars and the alert time; for the owner's NO, the live reason and exit time | **one coupling found and removed**: the check rewrites the live reason when it corrects a trade the owner had closed with NO, and the settle found the NO by that reason alone, so it would have replayed the full hour in place of the registered exit at the NO (amendment F5). It now reads the NO from the revision record as well. No such trade exists (0 rows on 12-07); no settled result changes |
| A real-order pilot (never enabled) | the paper row leaving "open" | would send its cover at the decision, at the market then |

The position does leave the live state through a retrospective booking, and that is deliberate: from the decision
on no accounting holds it open (the paper rule ended it at the stop; a real account would be covering at that
moment). What must not happen is a decision reading the booked time or price as if they had been observed, and
none does. The decision line of such a booking now carries the word "retrospective", the two times apart (the
candle's start and the decision), the live observation it replaced, and the open count and gross before and after.

**Decided by the owner, 2026-12-07.** A stop booked afterwards frees the simulated book's limits and the long
lock when the system records the close, as it always has; no hold-until-the-timer rule is added. It is simulated
position accounting. Exposure controls of a future broker-connected book must follow actual orders, fills and
reconciled positions, never a retrospective replay close (section 0).

**Is there a recurring decision failure worth its own hypothesis?** Checked against the tests that already exist;
none is opened.

| Pattern in these trades | Earlier test | Applies? |
|---|---|---|
| ICCM: the channel's own NEWS alert 23 s after the alert we shorted, before the entry (as BIAF 12-01, BFRG 12-02) | `prereg_fade_channel_news_2026-11-20`, one held-out run: FAIL as a gate (those fades made +3.27%, n 36) | yes: the same population. Three live stop-outs are an observation and do not reopen it; they do not confirm it either |
| JLHL: a channel NEWS alert without a headline flag, three minutes BEFORE the alert we shorted, during a halt | none: the 11-20 test reads news alerts after the fade's own alert, from the alerts that carry a headline | no. One trade; an observation, not a hypothesis |
| JLHL: a short on the "resumed" alert after a halt | the cells of the original test: on historical bars with modeled costs, resumed alerts were the best fade cell (+3.16% held-out, n 218); RETO 11-12 reviewed the same way | yes, within that test's limits (no executed fills, borrow assumed): skipping them was tested and was worse there |
| Both: an offering or current-report flag at the entry | the filing splits shown on every entry card; BIAF 12-01: a flag is context, not a cause | yes: no rule |
| Both: the stop reached within the hour | the stop study (194 of 764 held-out fades reach it) | yes: a stop-out is inside what that test counted; it says nothing about these two causes |

The instrument for "are these shorts profitable as executed" is the registered review (11 of 50, early look at 25),
not a filter cut from two losses.

**Three records for both trades** are completed here once the settle (20:40) and the execution model (21:25) have
written theirs.

### 2026-12-07 (Mon): the day's four shorts in one table (ICCM, JLHL, CHGA, STAK), the day-total text, and the payoff of the day

Added to the ICCM and JLHL entries above on the owner's word, as one reconciliation and not a separate audit. Read from
the alert rows, the decision record, the exit-source record, the official tape and the official quotes. Times ET. Every
trade: 1.25% of $95,194.42 = $1,189.93. The three records of each trade are kept apart; none is chosen.

**The day-total text (reconciled to the cent; one reporting defect fixed, no calculation wrong).**

| Text, sent | Said | What it held | Exact |
|---|---|---|---|
| ICCM exit, 10:17:10 | 1 trade, -$259 | ICCM closed | -258.8131 |
| JLHL exit, 11:39:09 | 2 trades, -$531 | ICCM + JLHL closed | -531.3452 |
| CHGA exit, 14:49:36 | 3 trades, **-$848** | three closed, -803.4641, **plus STAK, still open, at its last print, -44.8833** | -848.3475 |
| STAK exit, 15:33:09 | 4 trades, **-$220** | four closed | -220.1610 |

The -$848 carried the open STAK short at 4.04 (our feed's last print of 100 shares or more, 14:33:14.8, 16 minutes old:
the stock was halted). The count beside it was the closed trades only. So -$848 + $583 = -$265 counts that -$44.88 twice,
and the fourth text's -$220 is right. The line named one population and summed two. Fixed (PR #269, running since
16:17 ET): "Today: 3 closed trades, -$803 · 1 still open, -$45 at its last print". No revision of any trade lies behind
the difference: the only revision of the day is ICCM's late-booked stop, already in the first text.

**CHGA (fade 800): stop seen live, promptly. Not a late booking.**

| Step | Time | What |
|---|---|---|
| Earlier alerts | 13:38:29, 13:38:52 | volume alert: no trade, price 0.9942 outside $1 to $50. A NEWS alert of the channel 23 s later: recorded, not a tested kind |
| Alert (new high) | 13:56:57 | received 13:57:09.8 (12.8 s; push). Vendor news: none; beta 0.86; no alert in the prior 7 days |
| Borrow evidence | list of 13:35:14 | a broker's stock-loan list: 100,000 shares at 37.0% a year (a list, not a locate). The paper broker: not shortable |
| Entry | 13:58:18.61 | paper short reference 1.04 = our feed's print of 13:58:15.20 (3.4 s old; at 13:58:08.6 the feed had no print inside the entry minute yet, so the entry waited for one). Official quote at the entry: bid 1.03 x 3,500, ask 1.04 x 3,800; 1,145 shares needed. A short sells at the bid: 1.03 was shown for the size, one cent (0.96%) under the reference |
| Path | 13:58 to 14:48 | official high 1.21 (14:24); every minute has a bar; no halt |
| **Stop crossed** (1.248) | **14:49:24.026** | first official print at or above: 1.25 x 145. Quote just before: 1.23 x 3,900 / 1.24 x 3,100 |
| Our feed | 14:49:27.860 | its first print at or above the stop, 3.83 s after the official one: 1.265 x 100 |
| **Detected and closed** | **14:49:36.575** | the live monitor's next pass: 12.55 s after the official crossing, 8.709 s after the feed's print (the monitor runs every 10 s). Booked 1.265, an observed last trade; no age criterion applies to it |
| The market at the decision | 14:49:24 to 14:49:36.6 | 563 official prints, 192,438 shares, 1.24 to 1.27. Official quote at the decision: bid 1.25 x 11,400, **ask 1.26 x 5,700** (1,145 needed) |

Booked: gross -21.6346%, assumed costs 1.23386%, net -22.8685%, -$272.12. Ask-based estimate at the decision (1.26): gross
-21.154%, half a point better than the booked print. Beyond the stop: 1.63 points booked, 1.15 at the ask.

**STAK (fade 801): 60-minute exit. +49.02% after assumed costs is the LIVE PAPER ESTIMATE, not a verified executable
return (owner, 2026-12-07).** The official quote at the cover supports the cover side of the estimate. The entry side is
unresolved: the bid showed a third to two thirds of the size, and no borrow was located. The decline itself is real on
the official tape; a third of it happened across a 20-minute halt in which no cover was possible.

| Check | Result |
|---|---|
| Eligibility | channel NEWS alert 14:14:10 (not a tested kind: no row). New-high alert 14:31:55, received 14:32:01.6 (6.6 s). Vendor news: none; beta -2.34 (under 3); no alert row 11-28 to 12-06; price inside $1 to $50; inside the registered entry minute |
| Borrow evidence at the entry | a broker's stock-loan list of 14:22:02 (read 14:32:08): 100,000 shares at **326.2% a year**. A list, not a locate: no locate was requested or confirmed. The paper broker: not shortable, not easy to borrow |
| Short-sale price test | prior close 2.64, trigger 2.376. Day low before the entry 2.46 (pre-market included); 12-04 low 2.46 against the 12-03 close 2.55: no carry-over. **Not in effect at the entry, by the bars** (the exchange's own list was not read). First print at or under 2.376: 14:56:06.4, 23 minutes after the entry; from then it binds new short sales, not a cover |
| Entry | 14:33:08.286, paper short reference 3.94 = our feed's print of 14:33:06.26 (2.0 s old). Official quote 0.77 s before: **bid 3.92 x 100**, ask 4.00 x 6,000; 0.16 s after: bid 3.94 x 200. **303 shares needed: the bid showed 100 to 200.** Official prints 14:33:06 to 14:33:10: 3.88 to 4.09; the bid in the next 62 s ran 3.46 to 4.19 (502,736 shares that minute) |
| Halts | no official print and no quote 14:34:42.5 to 14:54:42.7 (20 min 0 s; last print 3.25, reopening cross 2.58 x 55,969) and 14:58:13.9 to 15:03:14.0 (5 min; reopening cross 2.05 x 10,787). Our feed: no print 14:33:14.8 to 14:54. The channel posted no "halted" alert we recorded. The kind of halt was not read from the exchange |
| Missing data | none outside the two halts: every official minute 15:03 to 15:38 has a bar |
| Corporate actions | none on the vendor's list for 11-20 to 12-15; adjusted daily closes equal the raw ones; price continuous across both halts (3.25 to 2.58, 2.02 to 2.05): a fall, not a split |
| Stop (4.728) before the timed exit | **not crossed**: official high after the entry 4.24 (1,933 prints to the halt read whole; 2.94 after it) |
| Timed exit | decided 15:33:09.579. Estimated cover 1.96 = our feed's print of 15:30:01.62, **188 s old**. Official quote at the decision (15:33:09.509): bid 1.95 x 700, **ask 1.96 x 1,400** (303 needed). Between that print and the decision: 207 official prints, 29,400 shares, 1.94 to 1.99 |

Live paper estimate: gross +50.2538%, assumed costs 1.23386%, net +49.0199%, +$583.30. Where the fall came from: entry
3.94 to the last print before the halt 3.25 (+17.5 points, 93 seconds); across the halt 3.25 to 2.58 (+17.0, no cover
possible, the reopening could have been on either side); 2.58 to 1.96 afterwards (+15.7).

**Borrow costs of STAK: known, assumed, unknown (kept apart; nothing is substituted for anything).** A locate charge
and an annualized stock-loan rate are different costs and both can apply to one short.

| | What | Status |
|---|---|---|
| Known | a broker's stock-loan list showed 100,000 shares at 326.2% a year (list stamped 14:22:02) | an indicative list rate at one broker; not a quote to us, not a locate |
| Known | the paper broker listed the stock as not shortable | no short was possible there |
| Assumed | 0.5% of the notional as a locate fee, the same for every short (`est_costs.LOCATE`); 0.734% round-trip spread | the registered cost model; unchanged, not replaced by any financing figure |
| Unknown | whether a locate existed at 14:33, for 303 shares, and its price | never requested |
| Unknown | whether a short opened and covered the same day accrues stock-loan interest at that broker, and on what day count | the broker's convention was not verified; no daily charge is assumed or added |
| Unknown | the entry fill for 303 shares against 100 to 200 shown at the bid | not modeled in the live estimate |

**The 14:14 channel NEWS alert before STAK's entry: kept as known context; its treatment matches the existing
definitions.** (1) A NEWS alert without the channel's headline flag is not a tested kind: the research drops it before
any event is formed (`telegram_alert_test.load_alerts`) and the live book records it with no row ("not a cell"). So the
stock's first tested event of the day is the new-high alert of 14:31:55, in the test and live alike. (2) Amendment F6
bars a news-type alert and company news found by the vendor lookup at the entry: the alert traded was not news-type and
the lookup found nothing. (3) Amendment F8 counts tested alerts on the seven prior days: none. (4) The closed test of
2026-11-20 concerned a channel news alert AFTER the alert we short and before the end of the hold; this one came 17
minutes 45 seconds BEFORE, so it is outside that population, and that test is not run again. No exclusion is added and
no sealed study was opened. The alert stays on the record (alert 27996).

**A mismatch found beside it, on CHGA (not on STAK): the owner approved its correction the same day (option A,
17:04 ET); first-event-v1, live on the runner since 17:50 ET (v138, commit 5570ecb, verified); the first nightly stamps ran at 20:40 ET: 15 NEWS rows stamped (12 registered events, 3 not: entry bar under $1), the four shorts below marked, 51 NEWS rows since 11-09 still to stamp at 15 a night; no NEWS alert has passed through the live rule yet.** CHGA's channel NEWS alert of 13:38:52 carried the headline flag. Under
the tested definitions it is the stock's event of the day: its entry bar (13:40, official open 1.0046) is inside the
hours and $1 to $50, and the tested population takes the first such event per stock and day (`primary_events`, then
`drop_duplicates(symbol, session)`). The no-news test then excludes it as a news event, and no later alert of that
stock-day is a tested event. The live book filed a news-type alert as "filtered", and a filtered row did not block a
later alert, so the new-high alert of 13:56:57 was traded. On the whole live record (counts only, no outcomes
compared): of 35 shorts taken from 2026-11-10 to 2026-12-07, 4 were of this kind (fade 127 AMIX 11-10 after news row
123; 365 GMM 11-18 after 364; 480 JZ 11-24 after 479; 800 CHGA 12-07 after 798). A fifth with an earlier headline NEWS
alert (654 AMBR 12-01, news row 618) was not: that alert's entry bar opened at 0.825, under $1, so it was no event.

The rule now (`sgt.fast.first_event`, label `first-event-v1`, part of `RULE_VERSION` on every decision line): a
headline NEWS alert is qualified as an event with the short book's own entry evidence (entry bar inside the hours, a
free-feed print within 5 minutes, $1 to $50). Qualified: a later alert of the stock that day is recorded with that
row's id and the reason, and is not shorted. Not qualified: the later alert is handled as before. Unknown (the listener
was away for its entry bar, or it is still undecided when the later alert's entry minute ends): the later alert is
recorded "unknown" and not shorted. The slot follows the channel's posting time, never the order of arrival; a NEWS
alert that arrives after another alert was decided changes nothing. Qualifying is not trading: the NEWS row itself
stays filtered under F6, and the repeat rule and the long book read it exactly as before. What it does not prove: the
live qualification reads the one-exchange feed, so it can differ from the official bar; the nightly job writes the
official verdict beside it (`event_official`) and marks a short taken after a registered NEWS event as outside the
tested population (`event_note`, `event_ref`), without changing its status, result or review membership. The four
rows above keep everything they had; whether they stay in the registered review's sample is a separate decision for
the owner and nothing was changed on it. STAK's 14:14 alert is not this case (previous paragraph). Not changed, each
its own decision: the long book takes a headline NEWS alert as the stock's first event even when it is not a
registered event (AMBR 12-01: long row 113 on news row 618, no long watch on the later registered event); 21 later
alerts since 11-22 were recorded "duplicate" on stock-days whose only earlier rows were not events (aligning those
would add trades); the same structure exists for rows filtered at entry for borrow, unknown beta or the off switch
(0 shorts in the record followed one).

**The four trades, three records each.** Retrieved from the records the scheduled jobs wrote (settle 20:40 ET, execution model 21:25 ET); nothing was recomputed.

| Trade | Live paper estimate (one-exchange feed) | Settled rule replay (official bars) | Execution model (real quotes; a model, not fills) | Ledger label; flags |
|---|---|---|---|---|
| ICCM (789) | short ref 1.205; stop level 1.446 booked by rule, seen 15 min 25 s late; -21.75%, -$258.81 | entry 1.235, so stop 1.482, which the official bars did not reach; out 1.195 at 60 min; +1.5% | entry 1.22 at the quote; stop exit 1.47 at 10:01:47.9; -21.0% (5 s delay: -21.3%) | MODELED; thin, borrow conflict |
| JLHL (794) | 8.20 to 10.00 (an observed last trade, not an executable price); -22.90%, -$272.53 | 8.195 to 9.834, stop; -21.0% | 8.09 to 9.77, stop; -21.3% (worst price of the minute: -27.3%) | UNRESOLVED; borrow conflict, price test |
| CHGA (800) | 1.04 to 1.265; -22.87%, -$272.12 | 1.05 to 1.26, stop; -21.2% | 1.03 to 1.24, stop; -20.9% (worst price of the minute: -23.8%; 5 s delay: -23.3%) | UNRESOLVED; borrow conflict, price test; marked after news row 798 |
| STAK (801) | 3.94 to 1.96 (print 188 s old at the exit); +49.02%, +$583.30 | 4.05 to 1.9591 at 60 min; +50.4% | 3.99 to 1.96 at 60 min; +50.4% (5 s delay: +49.8%) | MODELED; thin, borrow conflict |
| Day | -$220.16 | +$113 (the nightly report's line) | no day sum is written by the job | 2 MODELED, 2 UNRESOLVED |

The live estimate and the settled replay disagree on the day's sign, and the whole difference is ICCM: the replay enters
at the official open of the entry minute (1.235), its stop is 1.482, and the official high after entry was 1.47, so the
replay never stops and books +1.5% at 60 minutes. The live path entered at 1.205, its stop was 1.446, and the official
tape traded through it at 10:01:45. The execution model, entering at the real quote (1.22), is stopped at 1.47 and
books -21.0%. Two of the three records lose 21% on ICCM; the settled +1.5% is the replay's own entry price, not a
better outcome that was available. The settled record stays as the frozen replay wrote it. What this does not prove:
no fill occurred on any of the four; every borrow flag says the paper broker and the listed-shares source disagreed,
so shortability is unknown.

**The payoff of the day (descriptive; live estimates; same size and cost model for all four).**

| | Trades | Dollars | Per trade, net |
|---|---|---|---|
| Stops | ICCM, JLHL, CHGA | -803.46 | -21.75%, -22.90%, -22.87% |
| Timed exit | STAK | +583.30 | +49.02% |
| Day | 4 | -220.16 (-0.231% of the book) | mean -4.63% |

The one winner offset 72.6% of the three losses; it was 2.18 times the average loss. Break-even for the day needed
+67.5% net on the fourth trade. This describes one day of four trades. It is not a test, not an estimate of the
strategy's payoff, and no rule, size or stop is changed on it. The registered review stays count-only: shorts 13 of 50 with no exclusion flag after tonight's ledger (9 sessions; ICCM and STAK added, JLHL and CHGA flagged and not counted), longs 9 of 30. The review is not due (early look at 25 shorts) and no result is read from it here.

**The chart of a late-seen stop (ICCM): a demonstrated presentation defect, fixed (PR #271).** The trade chart drew
ICCM's "cover" marker above the 10:01 candle with the booked 1.446 in its label, in the same shape as an observed
exit, and nothing on the chart showed 10:17:10, when the stop was seen with our feed's last print at 1.08. Now every
marker with a price sits at that price, and the words say what the price is: "short ref" and "est. cover" for the
live paper record, "replay short" and "replay cover" for the settled replay. A stop booked by rule is a grey square
on the candle that reached it, "rule stop 1.446, no fill" (first written longer; on the deployed ICCM card the
chart cut the label's first words at the pane's edge, so it was shortened the same night), and a separate grey circle
at the candle of detection says "seen 10:17:10 ET, our feed last 1.08". Five separate things stay separate on the
record: the first official print at the stop (10:01:45.222), the detection (10:17:10.64), the booked price (1.446,
the level, an assumption), the official quote at detection (1.08 bid, 1.09 ask) and the marker (crossing candle,
at the level). A stop resting on the full tape would have triggered at 10:01:45, before the decline; its fill is
unknown. That the stock later fell is not a reason the short should have been kept: the stop is the rule, and
nothing is changed on it. No calculation, position state or registered result was touched.

**A separate short after the stop: asked on ICCM, registered, run once on training, FAIL.** The owner asked whether a
stock that stops the fade and then fails can be a new, separately defined short (not a wider stop, not a cancelled
loss, one attempt). No earlier test was this mechanism: the later-alerts test and its X-REALERT addendum enter on
the channel's next alert, not on the tape after our own stop. The rules that prevent it today (one event per stock
and day, the repeat rule, the late-seen stop) were listed with their purposes and left alone. One candidate was
registered before any result (`docs/findings/prereg_post_stop_reentry_2026-12-07.md`): after the stop bar, the first
completed bar that closes under the low of the post-stop high's bar, within 60 minutes; short at the next open; stop
at that high or 20%, whichever is nearer; 60 minutes; once. Counts first: 944 training parents, 210 stops, 189 with
unbroken bars, 188 triggers, 170 entries. The trigger fires on almost every stop, so it is a timing rule and was
never called a reversal detector. An independent check before the run found no blocker. Result, one run: mean net
-0.004% a re-entry (n 170), bound -2.2%, second half -1.63%, 86 of 170 stopped again. Per stock-day the strategy's
mean is unchanged (+2.77%) and its 1% tail goes from -21.8% to -42.5%; stock-days worse than -30% go from 1 to 78.
Where the stock reversed the re-entry made +5.66% (90); where it kept squeezing it lost -9.90% (37): the rule cannot
tell them apart beforehand. A defect in the run's baseline column (the parent's result was read without its stop
[corrected 2026-12-08: the column was the BUY side's return, with no stop; see the 2026-12-08 entry])
was found after the run and corrected beside the result file; the verdict does not depend on it. Nothing was opened
after the fail: no held-out, no variant. ICCM and the other reviewed live stops were never in the sample. No trading
path, baseline or registered review changed.

### 2026-12-08 (Tue): the re-short after a stop is closed as failed; its baseline defect described correctly; fade #480 stays counted
Not a loss review: two owner decisions and one check, kept here because both touch how a result is read.

**The re-short after the fade's stop: closed (owner 2026-12-08), failed on training, nothing else opened.** Why it
failed, in order of weight: the trigger fired on 188 of 189 stops, so it selects nothing; it made +5.66% where the
stock later reversed (90) and lost -9.90% where it kept squeezing (37), and the two are only known afterwards; 86
of 170 re-entries were stopped again (-14.21% each); the average was -0.004% with a lower bound near -2%; and the
1% stock-day tail went from -21.8% to -42.5%. Lesson for any later idea in this place: a rule that fires on nearly
every stop is a timing rule, and a second position after a stop doubles the stock-day tail unless something known
BEFORE the entry separates the two paths. No held-out, no variant.

**The defect in that run's baseline, described correctly this time.** The run took the parent's result from
`gross_60` of the long alert test's trade file: the return of BUYING the alert. On 2026-12-07 it was written up as
"the short without its stop". It was the opposite side of the fade, with no stop (on the 734 parents that never
stopped the saved figure has the opposite sign to the registered short on 723). The corrected table never used
that column and is unchanged; a second computation (`scripts/post_stop_reentry_check.py`) reproduces every figure
of it from the run's saved events and the fade's registered results, reading no bar. The run's files are as
written (hashes in the registration's "Closure"). No other study and no live, settled or ledger record read the
long test's result columns as a short's result (20 scripts read that file; 19 take only identity, entry and cost).
Lesson: a column name is not a definition. Before a result column of another study's file is used, read the line
that computes it, and check its SIGN and its exit rule against one known trade.

**Fade #480 (JZ, 2026-11-24) stays in the registered short review (owner 2026-12-08).** It was shorted on an alert
posted after the stock's registered news event of the day, so it lies outside the tested population, and the live
rule since 2026-12-07 would not take it. The review's sample is defined by session (from 2026-11-23), the MODELED
label and the order made (`exec_baseline_2026-11-21.md`, section 6); nothing in it looks at the alert, so the rule
does not make #480 ineligible and no trade was removed. The same rule on all four marked shorts: #127 and #365 are
older than the sample, #800 carries the price-test flag and was never counted, #480 is counted. The nightly line
now names it every night and gives the count without it (12 of 13 on 2026-12-07) as a diagnostic; that subset's
average appears only when the review itself is read. The cohort was not reset and no historical row changed.

### 2026-12-08 (Tue): the day's five alert trades in three records, the first short texts, and two open proposals
Owner briefs of 2026-12-08 (afternoon and evening). Every trade was read, the winners with the same care as the
losers. The three records are kept apart: none is a broker fill, and the last column is the one the books are judged on.

| trade | live paper estimate (free feed) | settled rule replay (official bars) | execution model (official quotes, 1 s after the decision) |
|---|---|---|---|
| TWG short #819 | 3.13 to 2.775, +9.6% | 3.17 to 2.82, +9.3% (+$111) | 3.15 to 2.83, +9.7%; +8.5% with a 5 s delay. MODELED; thin, borrow conflict |
| CIGL short #825 | 4.96 to 5.10, -4.6% | 5.165 to 4.845, +4.9% (+$59) | 4.97 to 5.10, -3.1%; +2.1% with a 5 s delay (the sign changes). MODELED; thin, borrow conflict |
| JZ short #839 | 1.33 to 1.29, +1.8% | 1.35 to 1.31, +1.7% (+$21) | 1.32 to 1.33, -1.3%; the same with a 5 s delay. MODELED; borrow conflict |
| MYSE short #840 | 1.55 to 1.355, +11.3% | 1.52 to 1.34, +10.6% (+$127) | 1.53 to 1.34, +11.9%; +11.3% with a 5 s delay. UNRESOLVED (short-sale price test in force); thin, borrow conflict |
| JZ long #157 | 1.11 to 1.07 (stop), -4.3% | 1.11 to 1.07 (stop), -4.3% (-$16) | 1.13 to 1.07 (stop), -5.3%. MODELED; thin |

All figures are after estimated costs. Texted that night: +$302 (shorts +$317, longs -$16, megacap long calls +$2). On
the execution model two of the four shorts lost, the largest winner is unresolved, and all four carry the borrow
conflict (the IBKR public list showed the shares, Alpaca marked the stock not shortable). Correction, 2026-12-09:
this entry first said that the conflict keeps all four out of the registered review's count. That was wrong. The
registered sample is every short the ledger labels MODELED with a model result from 2026-11-23 on; the borrow
conflict and "thin" are notes, not exclusions (every counted short carries the conflict). TWG #819, CIGL #825 and
JZ #839 are counted (16 of 50 after this night); MYSE #840 is not, because the short-sale price test leaves it
UNRESOLVED. One day describes nothing about the rule; it is recorded, not read.

**CIGL: three records, three answers, and none of them is wrong by its own definition.** The live exit at 11:15:24
ET was priced from our feed's last round-lot print (10:15:52 ET, $5.10, 3,571 seconds old). That complies with the
rule of 2026-11-06: a print older than 90 seconds is refused only after a 10% move in the five minutes before it on
our feed; without one it is a thin stock on one exchange and the print is used; no age limit applies at an exit.
The official tape traded in 60 of the 61 minutes. The 11:14 bar closed at 4.845, which is the replay's cover; the
11:15 bar opened at 5.0999 and fell back to 4.85 inside the minute; the official offer one second after the
decision was 5.10, which is the model's cover; five seconds later the model reads +2.1%. So the old print
happened to sit at the offer of that second, and the result of this trade is decided by which second is
assumed. Classification: known limitation of the free feed (one exchange), plus a text defect, fixed below.
Lesson: when the three records disagree in sign, say so and quote the delay sensitivity; never call the settled
figure "the" result. No rule follows from one trade.

**JZ long: no enforcement defect; the plan was priced from a price that was not on offer.** Booked at the break
candle's close, 1.11, stop 1.07, target 1.19: planned risk 3.6%, planned reward 7.2%, two to one. The official
quote read 2.5 seconds before the booking was 1.11 bid for 1,400 shares, 1.13 offered for 700 (our own exchange
showed 100 at 1.13); the order was about 335 shares ($372), so the offer covered it. Bought at the offer the same
stop and target give risk 5.3% and reward 5.3%, one to one. The size rule (2.679% of the $500 test size at risk,
measured from the reference) put on $372; measured from the offer it would be $252, about 223 shares. The cost
the cost cap reads is the modelled 0.7% (cap 1%); the quoted width was 1.8%. The specification (owner 2026-11-20
and 2026-11-25) books at the candle's close and records the quote beside it: "Nothing here decides anything."
Nothing requires re-pricing or re-validation after the signal, and every existing check ran as written. The stop
was crossed on the official tape at 11:32 and booked at 11:48 by the tape check; the model sold at the quote at
11:32:22. Of the six longs with an offer on record the offer-priced reward-to-risk was 1.0 to 4.5 (JZ lowest);
two offered fewer shares than the order on our exchange; six trades say nothing about outcomes.

**The texts (first night of the short form).** (1) Twilio accepting a text is not delivery: part 7 of 8 of the
12-07 report was refused by the carrier (error 30007) and nothing reported it. Since #278 the nightly report and
the midnight text name every text the carrier did not deliver, and every text half an hour old with no receipt;
a status list that cannot be read is said. Tonight's short report (1,432 characters, one message) was delivered.
(2) A short text that cannot be built now falls back to a compact stand-in, is recorded, and is listed the next
night; before, the long card went out and only the job log knew. Every historical trade row was run through the
new builders on the runner: 812 texts, no fault, none over one part (stand-in sizes and link; not the live call
path). (3) An exit priced from a print five minutes old or older now leads with "closed on a STALE price" and
claims no price move. (4) Not built: a warning for "fewer shares listed than the order". The borrow rule of
2026-11-16 already refuses that case; on the eight shorts of 12-07 and 12-08 the list was 11 to 23 minutes old
and showed 2.2 to 690 times the shares needed. A list is not a locate and approves nothing.

**JZ short #839 was taken on the stock's second tested alert of the day.** The first (#829, 10:53 ET, inside the
hours and the price band) was refused because no shares were listed; the list showed 2,000 at 14:23 and the 14:41
alert was shorted. The registered test holds the first event of a stock-day only, so it never held this trade.
Of the 55 shorts taken so far, 15 followed an earlier filtered alert of the same stock that day: four followed a
qualifying news event and are marked since 2026-12-07; ten followed only alerts outside the hours or the price
band, which the test does not count as events (one of the ten also followed a news alert that is not marked as
qualifying); #839 is the one that followed an event refused for borrow. Correction, 2026-12-09: #839 IS in the
registered review's count (see above); marking it changes no membership and makes the nightly review line name it.

**Two proposals, both waiting for the owner, neither applied.** (A) Long entries: record beside each booking the
risk, reward and size measured from the official offer, and read once, at the registered long review, whether
the execution-model result differs between longs whose offer-priced reward-to-risk was at least 1.5 and the
rest. No gate before that read; the booking, its reference, stop, target and size stay as registered. (B)
First event: a first tested alert refused for borrow holds the stock's slot for the day, as a qualifying news
alert does since 2026-12-07; the later alert is recorded and not shorted, and #839 is marked without changing
its membership (an alert recorded-only for its entry minute is the same case in principle; none so far). Deterministic, decided before the trade, and not chosen by
outcome (#839 was a small winner on two records and a small loser on the third).
Both were decided by the owner on 2026-12-09, in other terms than proposed for (A): see the next entry.

### 2026-12-09 (Wed): two decisions applied (long entries priced from the offer; a first event refused for borrow holds the slot), and the texts' "needs you" lines by class

Not a loss review: the record of two rule decisions and what they do and do not cover.

**Longs are priced from the contemporaneous offer** (owner: "Price new live-paper long entries from the
contemporaneous offer. Preserve the signal/reference price separately. ... Missing, stale, or unusable quotes need an
explicit unpriceable status. Do not substitute the old candle close. ... Keep registered replay calculations
unchanged. ... Do not add an arbitrary new minimum risk/reward threshold."). Section 2 has the rule. On the six past
longs that have a recorded exchange quote the quote was 0 to 2.3 s old and showed at least 100 shares each time: all
six would have been priced, two of them for fewer shares than the size rule wanted (WFF 100 of 268, JZ 100 of 335).
JZ 12-08 at its offer: 1.13 against a 1.11 signal, 5.3% to the stop and 5.3% to the target (2.0 to 1 was planned).
Six bookings describe the mechanics, not a rate. What this version does NOT do, each a choice the owner can reverse:
(1) the settled replay, which is the headline dollars and the registered sample's figure, still enters at the
candle by registration; only the live estimate, its size and the texts changed. (2) The live estimate still deducts
the modeled round-trip cost, so the entry half of the spread is counted twice on a priced long (lower, never
higher). (3) A setup recorded unpriceable, or rejected because the offer was outside the stop or the target, is not
a live long and does not join the registered long sample; its order is replayed nightly like every recorded setup.
(4) "Stale" is 90 seconds, the live reader's existing bound. (5) The quote is one exchange's: the national offer
can be lower and can show more shares, so a paper long can be smaller than a marketable order would have been.
(6) No quote is retried: the decision is made once, at the booking.

> Corrected the same day (owner: "Do not treat the rollout as finished merely because it deployed"; next entry).
> (2) was an accounting error, not a choice: it is fixed. (4) was an inherited constant, not a rule: it is now
> described as an interim allowance and a proposal is written. (3) is true but incomplete: it narrows which FUTURE
> setups become sample members, and "unpriceable" there is not the registration's word.

**A first event refused for borrow holds the day's slot** (owner: "Use the registered event-builder definition to
determine qualification. Separate event qualification from permission to trade. Later alerts must not substitute for
the first event merely because borrow becomes available."). Section 2 has the rule. JZ #839 is marked by the
next nightly check, from official bars; it stays counted. Not covered, by the wording of the decision: a first alert
refused because its beta was unknown, because the book was switched off, or recorded-only for its entry minute
(no case so far). "Borrow unknown" (no fresh list) holds the slot like "none" and "too few".

**The "needs you" lines** are shown under what they ask: action required, restriction active, historical notice
(`sgt.ops.needs`). The SHY price check and the ETF job that fails on it are one item; the drift line of the forward
record says "alerts replayed (every-alert forward replay, not executed live trades)"; a carrier failure is
reported once, closed when a later text is delivered, and otherwise carried as an earlier failure until one is.
No line is cut inside a sentence. Found the same night by rendering the runner's real lines with the deployed code,
and fixed (#281): when the text needed two parts anyway the lines had been worded for the smallest room (three
model-book lines each reduced to "the detail is in the full report"). A text of two parts now keeps its fullest
wording, a first sentence is kept whole, and model books holding without an applied decision for one reason are one
item.

### 2026-12-09 (Wed), later: corrections to the same day's rollout (entry cost, quote age wording, early renders, cohort wording)

Not a loss review. Detail, evidence and the open decisions: `docs/findings/long_offer_entry_corrections_2026-12-09.md`.

**Entry cost.** A long priced from the offer paid the entry spread twice in its live estimate (in the price and in
the model). Fixed with a rule written on the row at the booking (`long-offer-cost-v1`): exit half only. Rows without
the rule keep the round trip, so every estimate already texted is reproducible; NUS #163 (12-09, the first long
priced from the offer) was texted at -1.73% and would read -1.35% on the corrected basis. The settled replay, the
execution model, the cost cap and the no-win check are untouched. The model holds no fee, so none was removed.

**Quote age.** The 90 s limit is an interim allowance, not a requirement. Measured on the runner: the quote's stamp
is the exchange's time of its last top-of-book update (it does not move while the quote stands; it can move with no
visible change), so age says the book is alive, not that the price is new. Proposal for the owner: 60 s (one candle),
with 90 s and "stamped after the signal candle closed" as the alternatives. All three treat the eight recorded
quotes alike; the choice is never to be made from returns. A width limit was considered and not proposed (it judges
the bid; the long buys at the offer; it would have refused SPWR's usable quote).

**Early renders.** A report built before the close is a labelled PREVIEW and does not make the two checks that
describe a completed session (model-book holdings after the close; the channel's alert count). Found on my own
02:17 ET verification render; no scheduled text carried the false lines.

**Cohort.** The registered sample is made of trades the book enters. A setup the offer check does not open was
never a trade; it stays in the nightly funnel count, now named apart from "already over". This narrowed future
membership compared with the version before (BNAI #164 is the first); no member was removed. Counts at 11:35 ET
12-09 from the selector: shorts 16 of 50 (10 sessions, 10 flagged beside), longs 10 of 30 (7 sessions).

**Lesson for the process.** A list of "what this version does not do" is where an error and an undecided constant
were filed as if they were choices. Each such item is now either fixed, or written as a decision with its options.

### 2026-12-09 (Wed), after the close: no short was entered; the funnel, one long kept out by a one-exchange quote, one count corrected

Asked the same night: was anything disabled? Cutoff 23:17 ET. Nothing was: both books on (`fade_off` 0, `long_off`
0), sizing 25% (drift guard, unchanged), listener up all session (no error line, no restart until the 16:18 deploy),
every scheduled job ran, the model books decided at 15:50. The session ran on v146; the day's three merges started
at 16:18, after the close, and explain nothing in it.

| | 12-02 | 12-03 | 12-04 | 12-07 | 12-08 | **12-09** |
|---|---|---|---|---|---|---|
| alerts (in the entry hours) | 72 (35) | 73 (41) | 56 (34) | 55 (31) | 66 (42) | **80 (49)** |
| stocks alerted in the entry hours | 9 | 8 | 10 | 8 | 13 | **10** |
| stopped by a gate | 5 | 5 | 5 | 3 | 9 | **9** |
| reached the entry step | 4 | 3 | 5 | 5 | 4 | **1** |
| shorts entered | 3 | 1 | 1 | 4 | 4 | **0** |
| long watches / opened | 8 / 0 | 7 / 0 | 9 / 1 | 8 / 0 | 8 / 1 | **9 / 1** |

(Stock-days by the furthest any alert got, with the correction below applied to all six sessions; it moves only
FAMI.) The ten stocks of 12-09: company news 4 (CODX, NUS, HUBC, XHG); under $1 four (JTAI, FFAI, DTSS, which
reached $1.04 at 10:43 and had no shares listed, and FAMI, no free-feed print in five minutes, official entry bar
$0.65, no shares listed: not shortable on any feed); beta 3.05 one (BNAI); and one at the entry step, GMM: the free
feed's only print in its registered minute 09:39 was an 82-share odd lot, which does not move its last trade; first
round lot 09:40:03; the official tape had 395 trades in that minute. That is the limitation written down on 11-25,
and the day's one missed eligible entry.

Each recent change against the same inputs, old rule and current, no result read:

- First-event rule (12-07): XHG. NEWS alert 12:05:21 qualified and holds the slot; the alert of 12:07:28 and eight
  later ones were recorded, not shorted. Before 12-07 the 12:07 alert would have gone on: no company news in the
  news feed at 12:08:04 (control: HUBC at 09:44 returns its headline, as recorded), official entry price $5.70,
  70,000 shares listed, a free-feed round lot at 12:08:33 inside its minute, beta 1.68 in the session's cache. Every
  gate of the rule before 12-07 passes: it would have been shorted. An authorized change, and the registration's own
  definition of the event (a stock's first event of the day; a NEWS first event is never shorted).
- Offer rule for longs (12-09): BNAI #164, not opened because the one exchange we read showed an offer of $19.04
  against a target of $18.17; the consolidated quote at that instant was 16.60 x 16.66, inside the setup. Before
  12-09 it would have been opened at $16.87. NUS #163: the same offer ($5.20) on both. An authorized rule meeting a
  data limit; `long_offer_entry_corrections_2026-12-09.md` section 2.5, decision D6.
- Borrow-held slot (12-09): DTSS #869 qualified and was refused for borrow at 10:44; no DTSS alert came afterwards
  inside the hours. No effect on the day.
- 60 s quote limit, slot hold for unknown beta or book off: merged that day, not running in the session.

The one trade, NUS long #163, three records kept apart: live paper estimate -1.7% (-$9; offer $5.20, 6 s old, 300
shares shown for 96; stop $5.15 seen on a free-feed print at 09:53:02; charged the modeled round trip because it was
booked before the cost correction ran: on the corrected basis -1.35%); settled rule replay -1.83% (entry $5.205 on
the official 09:49 bar, stop in the 09:53 bar); execution model: bought at the official offer $5.20 (300 shown, 98
wanted), sold $5.15, -0.96% (its figure for that one trade).

Corrected: the nightly entry-coverage line counted FAMI (and DCX, 11-27) as "eligibility missed", because the
would-have replay prices every alert as if no gate had stopped it, the price band included. A print-skip whose
official entry bar was outside $1-50 is the price gate (`coverage.classify`); 2 of the 11 "missed" of the last ten
sessions move. Built: the nightly record of the consolidated quote at each offer-priced booking
(`offer_official`). Not changed: any gate, any entry rule, any registered sample.

Owner, 12-10 00:10 ET: the investigation is complete. BNAI is recorded as a quote-source rejection that differed
from the consolidated market: not a demonstrated protection, and not proof the trade would have made money. D6:
the offer-based eligibility stays for now, the signal price is never substituted, and the real-time
consolidated-data trial comes first. Done the same night: every live reader of the alert books follows one feed
setting (`live_feed`; the consolidated feed is refused until the switch is authorized); the nightly quote
comparison states its population, what was read and what is missing; NUS's four bases are set side by side
(`long_offer_entry_corrections_2026-12-09.md`, 1.3a: the execution model's -0.96% holds its costs inside its two
prices and has no fee term); odd lots answered as a specification question (`entry_eligibility_2026-11-25.md`,
section 7: the registered entry is a bar's open and a bar's open is never an odd lot; GMM is the data limit, not a
rule defect).

### 2026-12-10 (Thu): the consolidated-data engineering finished ahead of access

Owner: "Finish the remaining consolidated-data engineering now. Do not leave it behind an account-access blocker."
Built and deployed with the trial capture still inactive and nothing bought
(`proposal_realtime_feed_shadow_2026-11-27.md`, section 12):

- the trial evaluator (M1 to M11; missing observations, small samples, partial sessions and revised candles each
  have their own status; the criteria are constants no parameter moves);
- feed provenance on every new row, entry, exit and decision of the two alert books (earlier rows stay unknown);
- feed-failure behaviour on the feed read today as well: two failed passes stop entries and mark open positions
  unmonitored, one text, recovery only after two answered probes, no other feed read;
- a refused feed setting no longer stops the listener: the alert record and the reconciliation keep running;
- the eight feed-dependent rules reviewed: five keep their definitions, three need the owner's decision at a
  switch (delayed first print on the full tape; which candles the long book reads; the late official stop check
  during blindness);
- bar construction from the tape's own specification: an odd lot updates volume and never the open, high, low or
  last; a round lot is 100 shares only at $250 or less. On 205 official candles of 12-09 the price-setting prints
  reproduce open / high / low / close in 204 / 205 / 205 / 205;
- the execution model's figures are labelled "net of modeled spread and delay; excludes listed fees, impact, and
  depth effects". Fees are small at these sizes (checked against the broker's schedule); depth is not: 14 of the 16
  counted shorts assumed a fill larger than the quote showed.

### 2026-12-10 (Thu), afternoon: feed decisions F1 to F4, and four measurement gaps closed

Not a loss review: the owner's decisions on the feed questions and the gaps his review named. Details:
`docs/findings/proposal_realtime_feed_shadow_2026-11-27.md` section 13, `execution_depth_2026-12-10.md`,
`entry_eligibility_2026-11-25.md` section 7.

- **Decisions.** F1: a stop booked late from the official tape stays, as a labelled accounting assumption (never
  protection), with the live observation, the detection time and the state change kept. F2: the short's delayed
  first print on the full tape waits for the trial. F3: the long book's setup candles stay on the free feed through
  its registered review; setup, entry quote and stop monitoring are separate roles, each with its own feed,
  authorization and record. F4: two failed passes / two good probes approved, where "good" is fresh valid data
  (a snapshot of SPY, newer than 60 s in the regular session), not an HTTP code.
- **The trial can now answer its latency criterion.** Looks every second for 20 s after each minute's end place a
  candle's arrival to about a second on either side of the 15 s bound; the vendor's clock is checked against ours.
  The threshold is unchanged. No blocker beyond the entitlement.
- **One request budget for the host.** Monitoring is never held; jobs yield at 60% of the vendor's limit and
  diagnostics at 30%; a vendor refusal holds the lower classes. The lesson is general: a shared external allowance
  is budgeted in one place, never paced tool by tool.
- **The one candle-open mismatch** (GMM 12-09 09:30 ET) was the opening cross: the candle was right, our comparison
  list wrong (it excludes opening prints; the vendor's table and both tape plans include them). General correctness
  of bar construction is still not claimed.
- **Depth is a readiness blocker for the short book.** At $1,250 an order, 10 of the 16 counted shorts were larger
  than the displayed bid at the entry, 6 had shares with no displayed exit, 2 were fully displayed on both sides.
  The frozen model's +$58 on those 16 is -$126 on the part the quote showed on both sides (description of 16
  trades, not a test). The reading `exec-depth-v1` is for review; the registered baseline is unchanged.

### 2026-12-10 (Thu), evening: the day's four shorts audited at the decision level (BIOA, YXT, APUS loss; TOPP gain); one prospective exit shadow

Loss review asked by the owner; full record `docs/findings/trade_audit_2026-12-10.md`. Built on `73f610d`. Paper
shorts at 1.25% of the book each (drift guard at a quarter), 20% stop, 60 minutes.

- **Three records, kept apart.** Live paper (free-feed reference prices, net of the modeled cost): -$375.08. Settled
  and booked (registered entry, consolidated candles): BIOA -13.7%, YXT -21.2% (stop), APUS -7.2%, TOPP +12.3% =
  -$356.28; this is the figure the night's text carried. Execution model (sold at the bid, covered at the ask, one
  second after each decision): -15.8%, -15.5%, -9.8%, +12.8% = -$339.19 on the same notionals, a model figure.
  A points total and a dollar total are never set side by side from different records (corrected that night: an
  earlier "-24.8 points" was the settled record's gross, beside a live-record dollar figure).
- **Why each was entered.** The base-rate rule and its gates; no trade-specific evidence is required or read, and
  the card's context (social, filings, chart read) decides nothing. This describes the rule. It is not shown to be
  the cause of the forward shortfall: a base-rate rule needs no individual prediction to be profitable.
- **By cause.** BIOA: accurate momentum alert, the stock rose all hour, stop never reached, timer exit on time: the
  loss the rule allows, none added by detection. APUS: break of the day's high with a public catalyst that the news
  gate's definition does not read; reference entry above the consolidated ask; continued upward. YXT: fell 19.7%
  after the entry, held about 35 minutes, then rose through the stop in four minutes; the free feed (28 of 61 minute
  candles) never showed the crossing and the consolidated-tape check booked it (an accounting assumption). Whether
  YXT is a stop at all depends on the entry: stopped at any entry at or under about $1.19, not stopped at the quoted
  bid $1.20. TOPP: same rule, the weakest displayed context of the four, fell from the entry minute.
- **Feasibility.** Three of four not shortable at the paper broker (stock-loan fees 56%, 484%, 525% a year);
  displayed bid under the order for APUS and TOPP. For those: execution feasibility not established.
- **Defects.** None found; nothing changed in the trading path. The long setups on BIOA and TOPP were blocked by the
  open short (rule of 11-20): BIOA's reached its target, TOPP's would have stopped.
- **Earlier research, cited by net result.** Profit-locking exits earned less than holding in training and held-out
  with intervals excluding zero while ending fewer trades on the stop; time cuts and the EMA exit were not
  separable from holding either way; none is disproven in general (one source, candle replays, 2025-01 to 2026-10).
- **Withdrawn.** "Three losers in four is about a 30% event": it assumed independent trades and a stable win rate.
- **Decision D9-A (owner, 20:08:39 ET).** One prospective diagnostic shadow, `lock10-shadow-v1`: LOCK-10 unchanged
  beside the 60-minute rule on forward-record events posted after the approval, paired, counts only until the
  forward record reaches 300 (202 now), consolidated-candle reading kept apart from what the free feed could have
  shown, isolated from every book. Registration `prereg_lock10_shadow_2026-12-10.md`. The four trades of this day
  are exploratory and excluded (on them LOCK-10 differs from holding on YXT +27.0 points and TOPP -2.0, nothing
  else). Expected reading at 300 with about 98 events: insufficient evidence unless the difference is large.
- **Counts.** Registered short review 20 of 50 (early look at 25); forward record 202 of 300.

### 2026-12-11 (Fri): GVH short audited at the decision level; three corrections to how reviews are argued

Loss review asked by the owner and corrected by him the same afternoon; full record
`docs/findings/trade_audit_2026-12-11_gvh.md`. Built on `d762eae`. The only short entered that day; paper, 1.25%.

- **Three records, kept apart.** Live paper $1.07 to $1.105: -4.50% net, -$53.65. Execution model (bid in, ask out,
  one second after each decision) $1.08 to $1.10: -2.35% net, -$28.01, a model figure. Settled and booked $1.045 to
  $1.1301: -9.38% net, -$111.67 (the night's text).
- **The path has legs.** Earlier spike and pullback; a second rise through the entry (halt 32 seconds after it); a
  favorable decline to 14.0% under the reference, held near 5% under for half an hour; a second rally to 16.8%
  against, stop not reached. It is not described as rising throughout.
- **Entry.** The alert was accurate. Its usefulness as a short signal was the rule's historical average and nothing
  else; the card's context decided nothing. The news gate's answer is "no news found by our provider": the stock had
  a press release the provider did not return, and the channel's own NEWS alert came nine seconds after the entry.
- **Decline.** Nothing measured before the 11:33 candle separated a pause before a rally from a pause before a
  further fall. A cover at $1.02 (+5.1% net of the assumed locate) was displayed in size at 11:24 and 11:30; the
  $0.92 low is a print, not an available cover. Borrow not established: execution feasibility not established.
- **LOCK-10, unchanged definition, two tapes.** On the consolidated candles (a historical full-tape view, 15
  minutes late for the live system): signal at the 11:20 close, +0.22% net beside the rule's -9.38%. On the free
  feed, which is what the live system observes: never armed, "not seen" (0.56% of the hour's volume).
- **Early inspection, recorded.** That LOCK-10 outcome was read before the registered reading at 300, on the
  owner's request. A frozen definition preserves comparability; it does not make the look irrelevant. Recorded in
  `lock10_shadow_early_inspection_2026-12-11.md`; endpoint and criteria unchanged; no further looks, tuning or
  selective reporting. First scheduled run verified by counts only: 10 events, forward record 212 of 300.
- **Live against settled.** Equal counts of higher and lower do not show absence of bias. Over 60 settled shorts
  the paired difference (settled minus live gross) is +0.10 points a trade, standard deviation 5.91, 95% interval
  about -1.4 to +1.6: direction varies, a bias of about 1.5 points either way is not excluded. Not a study.
- **Selection and management are judged on their registered samples.** A condition need not separate every loser
  from every winner; "no condition shared by the losses and absent from the gain" on five trades rejects nothing.
  The catalyst-post question (provider found no news, three or more catalyst posts against none) is amendment A2
  of `prereg_fade_x_2026-11-08.md`, read on net results at 300 or more fades with 60 a group (25 and 15 now, not
  read). The channel-news gate is closed as failed and is not re-tested under another name. The exit question is
  the LOCK-10 shadow. No rule proposed, no variant added.
- **Defects.** None found; nothing changed in the trading path. The card's "up 62% today" used the free feed's
  prior close ($0.6601 on 100 shares; consolidated $0.6999 gives 53%): display context, the known one-exchange
  limit.
- **Counts.** Registered short review 21 of 50 (early look at 25); forward record 212 of 300. The keys still do not
  read the real-time consolidated tape (checked 21:52 ET).

### 2026-12-14 (Mon): four shorts audited (ESYN, YAAS, EPSM loss; CNEY gain); the looks were slower than the tested timing; three halt populations told apart

Loss review of the whole day, winners and refused alerts included; full record
`docs/findings/day_audit_2026-12-14.md`. Paper, 1.25% each. Running at the end of the day: v162 = `f12fb05`.

- **Facts.** 41 alert events, 4 shorts, 4 refused at intake, no long. Live estimates, gross: ESYN -44.7%, YAAS -26.6%,
  EPSM -23.2%, CNEY +21.5%. Settled replay by the tested rule, net: -29.5%, -21.8%, -21.2%, +20.4%. All four came
  from the general fade rule; nothing else on record supported any of them. Borrow: on the IBKR list, not shortable
  at the paper broker. Execution feasibility not established.
- **How 20% became 23% to 45%.** Three parts, in points of the entry reference beyond the level: a halt gap (ESYN
  8.6: the reopening cross was already over the level; no monitoring speed changes that), the one-exchange feed's
  first print over the level (1.2 to 3.7), and the wait until the book's next look (2.0 to 12.4, over 6.7 to 9.7 s).
  A stop is a trigger, not a limit; none of these differences is a measured saving.
- **Classification.** Rule losses on three; the third part above was a production-versus-test timing defect, on the
  stop side and on the entry side, and was fixed the same day. Not a reason for a filter.
- **Fixed.** `stop-look-v2` (#303): open shorts looked at every 2 s between passes (measured on isolated rows: 2.02 s
  median with one open; 3 s and 4 s with three and four, by design). `entry-look-v1` (#304, owner's decision A): a
  short waiting inside its registered minute looked at every 2 s (2.02 s median; an open short's stop looks stayed
  at 2.04 s beside it). Each exit and entry now carries a timing record. Neither gives a print the feed does not
  have; neither is evidence of better returns. Also: the model analysis is off by default (#301; no request since
  15:23 ET, the nightly job included; billing not verifiable from here) and the credential store refuses any user
  but its owner (#300).
- **Halts, three populations.** (1) The backtest's dropped events: any alert after which no traded minute began
  within 5 minutes (no halt field is read); the live book skips these since 11-09; none of this day's four. (2) The
  "resumed" cell, the best at backtest fills (+3.16%, 218 of the 764 held-out events): this day's three belong to
  it by kind and timing. (3) Halts during the hold: inside the tested population, paid at the reopening; no result
  of their own in the saved research. On real quotes 9 of 12 earlier halt-reopen alerts carried an exclusion flag.
  The saved test of dropping the kind was "not supported"; three losses do not overturn it. Four conforming trades
  do not show the live and tested populations to be the same.
- **Hold length.** Comparisons exist (15 / 30 / 60 / 90 / 120 minutes, to the close, the half-time cuts) and did not
  favour another hold on the backtest population; they are not yet read on the forward one (registered shadow, at
  300 alerts).
- **Schwab data.** Measured in regular hours as a candidate supplement (real-time two-sided quote, a halt status
  field, a stream of changed quotes); coverage, size units and permitted use are unread; nothing switched.
- **Counts.** Registered short review 23 of 50 (YAAS and EPSM counted; ESYN and CNEY carry the price-test flag and
  are not); early look at 25 not due; no average read.

### 2026-12-15 (Tue): two shorts audited (EJH gain under the price test, KYNB loss); the winner was again a short a real account could not have sold as booked

Loss review of the whole day, the winner and the refused alerts included; full record
`docs/findings/day_audit_2026-12-15.md`. Paper, 1.25% each. Running: v166 = `48e8a82`.

- **Facts.** 82 channel alerts: 22 not a tested kind, 18 outside the hours, 20 duplicates, 22 in-hours rows on 12
  stocks (2 shorted, 9 news, 4 repeats, 3 price, 1 no shares listed, 3 no print within 5 minutes). Settled replay
  by the tested rule, net: EJH +44.0%, KYNB -21.75%. Execution model at real quotes: EJH +44.6% (UNRESOLVED: under
  the price test, so not sellable at the bid the records use), KYNB -20.6% (MODELED; the 24th member of the
  registered short review). No failed text and no failed job on record.
- **EJH.** A `resumed` alert, no news, price about $1.60, 65,000 shares listed at a 75.8% annual fee. The stock
  halved inside the hour through two halts. The rule was followed and the direction was right on every record. The
  economic merit for a real account is not established: the price test applied (the stock had traded more than 10%
  under its prior close the day before), and what such a short earns at the only price it may be sold at is the
  sealed limit-order study's question. The live exit estimate used a print 12.7 minutes old and overstated the
  result by about 2.5 points; the settled record corrects that every night.
- **KYNB.** A `volume_increasing` alert at 10:06, no news, price about $2.30, 200,000 shares listed at 0.68%: no
  exclusion flag (MODELED; a listing is not a locate, and no depth or fill is established). The fade developed for one minute (+5.6%), drifted back to the entry, and was
  stopped by a two-minute spike on the day's heaviest volume (10:16 candle high 2.760 against a settled level of
  2.7598). Fifteen minutes later the stock was 7% above the entry: not a stop at the top of a move that then
  collapsed. A stop is a trigger, not a limit; live, settled and modeled levels differed (2.676, 2.7598, 2.628)
  because their entry references differed.
- **Classification.** KYNB: a stop during a squeeze inside the tested population, the rule followed at every step.
  The class is known (section 3, items 4 and 8) and every exit that reacts to it has been tested and rejected
  (re-short after the stop: `prereg_post_stop_reentry_2026-12-07`; cover on the re-alert: section 3, item 5). No
  rule is drawn from this loss. Uncertain, and left so: whether a wider stop or the modeled lower entry would have
  changed it; one trade cannot say.
- **Refused and missed.** The would-have results of the refused in-hours alerts ran from -22.1% to +17.7% with no
  side favoured; PPCB (no shares listed) would have been stopped at -21.2%. Three alerts had no trade print within
  5 minutes on the one-exchange feed (CGTL, SVRE, NWGL); NWGL's would-have was +0.2%.
- **The recurring observation.** On each day audited this way (11-16, 11-23, 12-14, 12-15) the shorts with no
  exclusion flag lost and the day's winner, where there was one, carried a flag. These are observations from
  different populations and are not added together; a flagged short can lose as badly (ESYN, 12-14). The backtest
  does not show the same thing (`prereg_fade_price_test_2026-11-21`: flagged +1.37%, unflagged +1.76% on 1,331
  training fades). Whether the forward record's result sits in shorts a real account could sell is now answered
  once, at the 300 decision (section 7: the accepted forward split).
- **Counts.** Registered short review 24 of 25 for the early look, 24 of 50 for the review; no average read.

### 2026-12-16 (Wed): three shorts, three gains; one classified MODELED (no borrow, depth or fill established); the first-25 look read -3.5% and did not cross its line

Every alert audited, gains like losses; full record `docs/findings/day_audit_2026-12-16.md`. Paper, 1.25% each.
Running from 16:13 ET: v167 = `7746381`.

- **Facts.** Three shorts, all closed at the 60-minute exit. Settled replay, net: XHLD +8.4%, SKIL +7.7%, NWGL
  +33.1%. Execution model at real quotes, net: XHLD +4.8% (MODELED: the 25th member of the registered short
  review), SKIL +8.1% and NWGL +28.2% (both UNRESOLVED: under the price test). Refused: news 6, repeat 1, beta 1,
  price 2, outside the hours 5. No failed job and no failed text on record.
- **The registered look.** The runner read the first-25 early look by itself after the 21:25 ledger: average -3.5%
  against a pause line of -5%, not crossed; the result text was delivered at 21:29 ET. The review continues to 50
  with every registered criterion: RETIRE at -2% or under; KEEP needs a mean above 0 and its lower bound above
  -2%; otherwise INCONCLUSIVE, extended once to 100 trades or 2027-02-26. The thresholds are not targets. No rule
  and no size changed. (Title and this line corrected 2026-12-17: MODELED is the registration's label for a short
  with no exclusion flag; XHLD carried `thin` and `borrow_conflict`, and no borrow, depth or fill is established.)
- **Entries.** XHLD's alert arrived 2.4 s into its official entry bar. The registered replay sells at that bar's
  open (1.58); the live mark was a print 5.4 s old (1.55); the official bid one second after the decision was 1.50.
  The 5% between the registered and the modeled entry is the difference between +8.4% and +4.8%.
- **Exits.** Live exit marks were prints 359 s (XHLD) and 503 s (NWGL) old. NWGL's 60-minute timer expired inside
  a volatility pause (13:46:18 to 13:56:18): the live record took the pre-pause print, the settled replay the last
  close before the pause (4.26), the model the reopening print (4.57, flag `halt`). None is a fill; priced from the
  quotes and trades after the reopening the cover scenarios run from +22.0% to +28.7% gross, with no evidence that
  the size was obtainable. On the training fades a pause-length gap before the exit is 8 of 1,335 and moves the
  average by +0.009 points (`prereg_fade_exit_mark_2026-12-16.md`): a labelling matter for one trade.
- **Not entered.** SEGG and MB: exchange halts through the whole entry window (first called feed coverage in this
  audit; corrected from the halt list and the official trades). GANX: the feed gap (309 official trades in its
  registered minute, none on the one-exchange feed).
- **Direction.** No trade had support specific to it beyond the gates. Category averages describe populations.
- **Repeat rule.** NWGL was entered although its 12-15 alert was a tested event on the official record; the live
  query dropped priors our feed showed no print for. Corrected as `repeat-v2` (section 2): 3 of 342 decisions since
  adoption were affected. Deployed; its first genuine production exercise is pending until observed. History and
  review membership unchanged.
- **The volatility input.** Features only, no result read (`prereg_fade_vol_executable_2026-12-16.md`, Parts B
  and C): the one-exchange feed puts 115 of 225 forward alerts on the registered side of M, official bars 16
  minutes old 168 of 211 (rule fixed beforehand: 90%). Neither is a stand-in for the registered sigma. The vol-up
  weight itself remains a training result; no sizing advantage is established before the 300-alert read.
- **Put to the owner.** One approval request for the already-built real-time data trial, in two parts: the written
  question to the vendor first, the month only on satisfactory answers (audit section 9). Nothing bought, no reader
  switched. D1 and D2 of the forward split stay on their defaults.
- **Counts.** Registered short review 25 of 25 for the early look (read), 25 of 50 for the review.

### 2026-12-17 (Thu): three shorts, three losses at the timer, in all three records; four alerts not entered, each cause read from its own source

Audit: `findings/day_audit_2026-12-17.md`. Early exposure recorded: `findings/fade_challengers_early_exposure_2026-12-17.md`.

- **Results (never mixed).** OCC, MLGO, BNKK, each closed by the 60-minute timer. LIVE estimate gross -6.51%,
  -6.48%, -5.60%. SETTLED net -7.65%, -5.43%, -5.59%. EXECUTION MODEL net -7.83%, -6.46%, -6.90%, all labelled
  MODELED (flags: `thin` on OCC and MLGO, `borrow_conflict` on MLGO and BNKK; the label establishes no borrow,
  depth or fill). No record turns a loss into a gain.
- **Why the records differ.** The settled replay sells at the entry bar's open; on MLGO and BNKK the bid a second
  after the decision was already 1.2% to 1.4% lower, which is 2.0 to 2.3 points gross between settled and modeled.
  The live exit marks were prints 11, 36 and 79 seconds old. The registered review reads the modeled record.
- **Classification.** Strategy losses at the timer: rule followed, stop never reached (BNKK's minute high came
  within 1.3% of it), no eligibility, arithmetic, stop-detection or entry-print defect. No shared cause assumed,
  no rule drawn from one day.
- **A cited test must fit the trade's timestamps.** The 11-20 channel-news test is written against the alert that
  is shorted and the START of the entry bar: MLGO (NEWS alert 23 s after its alert, 36 s before the bar) is in its
  `pre` cell, which made +3.27% held-out (n 36) in a test that failed as a gate; OCC (NEWS alert 80 minutes before
  its alert, before the open) is not covered by it. OCC and BNKK are instead in the warm group of the 11-17
  pre-market test (any channel alert before 09:30; failed, p 0.24). What is left is one narrow gap, the TYPE of the
  pre-market alert (a headline NEWS alert) inside the warm group: recorded, not evaluated, no gate.
- **What was known at a decision comes from records made then.** OCC's per-alert source record (9 s before the
  entry) shows the news feed serving 0 items and the filing lookup 0 filings; lookups repeated at 12:57 and 12:59
  are later checks and are labelled so. The channel's own headline shows the company's results were public at
  08:30: a blank feed is a fact about the feed.
- **Exits: three kinds of evidence.** Observed movement in a minute bar is not a rule and not a price at size.
  The only signals running were the stop and the timer. Quotes were read only at the entry and exit decisions
  (MLGO's cover of 552 shares met 400 at the best offer). No exit or hold-length claim is made.
- **Early exposure, recorded.** The audit first computed fixed-time closes for OCC and MLGO; the 30-minute ones
  approximate the H30 challenger and were favorable to it. The figures were removed, the exposure is on record in
  its own note, and that note goes with the 300 reading. Criteria and endpoint unchanged; day audits no longer
  print fixed-time closes or bars after the exit.
- **Not entered.** MYWN: a ticker the channel corrected to MWYN 2 min 39 s later (its edit; the research drops
  edited alerts). EUDA and WIMI: exchange volatility pauses over the entry window (halt feed). VBIO: the feed gap
  (220 official trades in the 9 seconds before its pause, none on the one-exchange feed). A gap in trades shows
  missing observations; the cause is stated only from its own source.
- **Shipped.** Amendment `scoreboard-rec-checks-v1` deployed and verified by hash (release v168, 8 of 8 files);
  the forward record's `decisions` key and the scoreboard's `checks` section ran in production the same night
  with nothing computed (242 of 300).
- **Counts.** Registered short review 28 of 50, collecting. Forward record 242 of 300.

## 6. How the system gets smarter
- Every idea becomes a pre-registered rule, tested once on train with a champion guard; held-out is secondary.
- Ideas that pass dev, and ideas that can only be tested forward, run as **shadow challengers** on every live alert
  (entry delay, holds, exits, brain sizing, time-of-day sizing, confidence sizing, price sizing, calm skip, vol-up sizing; StockTwits buzz recorded).
- **Drift guard** (2026-11-12): the live monitor compares each live book with its tested expectancy every night; an alarm halves that book's size for new trades and texts the owner (section 2). It also judges the fade's forward record (every alert), which is ~10x more trades than the live book and would have caught the November break on 11-10.
- The **learning scoreboard** (`scripts/learning_report.py`, nightly 22:05 ET, `reports/learning/scoreboard.md`, digest
  line) scores each challenger against the live rule on forward trades and marks it READY at n >= 300.
  Since 2026-12-17 it applies the size range three registrations require (time of day, confidence, price: forward
  mean size within 0.9 to 1.1): a bound that passes outside the range reads "READY: not a recommendation", never
  "beats". It had tested the bound alone (`findings/proposal_selection_value_2026-12-17.md`, section 2).
  Also since 2026-12-17 (amendment `scoreboard-rec-checks-v1`, owner: "Proceed with B";
  `findings/amendment_scoreboard_recommendation_checks_2026-12-17.md`, code `scripts/recommendation_checks.py`): on
  the first night a fade challenger has 300 events the additional recommendation checks are computed once and saved
  (`reports/learning/recommendation_checks.json`). They sit in their own section, key and chip beside the
  registered rows, which they never change; they can only withhold.
  The reading at 300 is reported with the two early-exposure notes attached:
  `findings/lock10_shadow_early_inspection_2026-12-11.md` (one LOCK-10 outcome, GVH) and
  `findings/fade_challengers_early_exposure_2026-12-17.md` (the paths of OCC and MLGO, which bear on H30 above all).
  Endpoints and criteria are unchanged by either.
- A READY challenger that beats the live rule is proposed to the owner with its numbers; with an OK it is written as
  a prereg amendment and becomes the live rule. A worse one is retired. Nothing is promoted automatically.
- Live data feeds the next questions: borrow stamps, StockTwits buzz, X buzz, Reddit buzz, signals at entry, news and filings per trade.
- **Daily ops texts**: 09:20 ET pre-market health check (silent unless the listener, market data, database or disk
  would cost the day, or a book is switched off / the system is paused: since 2026-11-17 that is said before every
  open it stays so, after the silent morning of 11-16), midnight day summary, nightly digest, Friday 23:15 weekly review.
- **Replay lab** (2026-11-17, owner: "see it visually very clearly ... what's going wrong"; `sgt.lab`,
  `scripts/lab.py`): any ticker and day (or N random past alerts, or today's tape up to 15 minutes ago) replayed with
  the books' OWN rule code and drawn on one page: the alert, the short (entry, 20% stop, exit), every long setup with
  its stop and target, the owner's bull flag finder, break of structure / change of character, our own spikes, halts,
  and a minute-by-minute list. A replay of the first k bars shows nothing the live system could not have known by then
  (tested). It is for finding rules that do not do what we think; an idea seen on a chart still goes through a
  pre-registered test before it changes a rule (finding 6). On the site (2026-11-17, owner decision 5): the link
  "Lab" next to the tabs opens a second page under the same secret address with every alerted stock of the last
  two sessions replayed and what the live books did with it; rebuilt every 10 minutes in market hours and after
  the nightly settle (job `lab`). Read-only: the page is one static file; nothing on it can change anything.
- **Channel health** (nightly digest): alerts today vs the usual day; a quiet channel or a listener that stopped
  receiving it is flagged the same night, because the edge is the channel's selection (finding 11).

## 6b. The daily per-stock model (Model Tape, `scripts/model_tape.py`)
At 15:50 ET each day it predicts the next close-to-close move per stock and goes long / short / flat (walk-forward,
each month predicted by a model trained on earlier months). Out of sample 2018-2026 on 20 large caps it beats simply
holding on NONE of them: best GOOGL Sharpe 0.74 vs hold 0.76 (+12%/yr vs +24%/yr); NVDA +10%/yr vs +55%/yr; six
names lose outright; hit rates 44-55%. AAOI (the trader's pick, `prereg_aaoi_daily_2026-11-06`): -6.7%/yr vs hold
+54%/yr, FAIL.
As a TIMING OVERLAY (hold, but step aside on its short days; `prereg_megacap_overlay_2026-11-06`) it raises Sharpe on
14 of 21 names and cuts drawdowns on all six development names (NVDA 1.11 -> 1.23), but only 7 of 12 unseen names:
a nightly forward shadow decides at 300 symbol-days. The live forward test on the original six (since 2026-10-30) took 11 calls in
5 sessions, 10 profitable (+1.6% average); far too few to judge. Kept as a forward test, not a money strategy.
Review 2026-11-13 (10 sessions): 17 calls, 14 profitable, ledger +4.44% while holding the six made about 0%. Its own
2018-2026 record has a 10-day stretch that good 3.9% of the time and 14 of 17 winners 2.4% of the time: luck until
proven otherwise. In that record longs earn +0.33% per call and SHORTS +0.01% (n 1,448): the short calls carry no
tested edge, yet most of the recent gain came from them. No look-ahead (every decision was written the same evening).
Do not size up; the fixed decision points stand. The digest now shows each model set next to holding the same names.
Uses of the model compared on its 2018-2026 record, all 21 names (2026-11-13, already-seen data, descriptive): full
long/short +4.4%/yr (Sharpe 0.59, max drawdown -11%); LONG CALLS ONLY +6.4%/yr (Sharpe 0.92, -6%; positive in 8 of 9
years; long calls average +0.23% against +0.12% for an average day; 18 of 21 names positive); short calls positive on
only 9 of 21 names; overlay +32.3%/yr (Sharpe 1.29, -27%) against simply holding +34.8%/yr (Sharpe 1.26, -31%).
Holding is flattered: the names were picked knowing they became giants. Reading: the model's value is in its long
calls and in stepping aside, never in its shorts. Per stock and side: `config/models/call_stats.json`, shown on the
site's Overview tab as the tested record of each call (the honest replacement for a "confidence" number).
**Confidence (fade):** the stored 38-99 score is 100 x the chance that the AVERAGE of trades like this is profitable,
not the chance a trade wins (XLAB 11-12 scored 99 and lost 21%). Trades like those won 53-65% of the time. The site
now labels it "group score" and says so.
**Long calls only (forward test from 2026-11-16, owner's go 2026-11-13;** `prereg_megacap_long_forward_2026-11-13`**):**
a third model book, `megacap_long`, takes only the +1 calls of both sets (21 names), flat otherwise; no new model.
Decided on its equal-weight ledger (`sgt.megacap.longonly`): stop below -5%, continue on 2027-04-30 only if above 0.
The stop is enforced in code since 2026-11-15 (audit: it was only printed before): below it every target is flat,
what is held is closed at that day's close, and every model long card reads NO-GO.
The digest shows the ledger next to the long-and-short models and holding. Paper only.
**How much money a long call gets (red-day review, `red_day_fixes_2026-11-20.md`; already-seen data, descriptive).** The
deciding ledger gives a call 1/21 of the book; the paper book sizes by its own rule (1% at risk over a day's range, at
most 25% a stock), so a lone call gets the full 25%. On the 2018-2026 record the paper book's rule makes +13.6% a year
(Sharpe 0.83, worst drawdown -16.7%, worst day -6.9%, 59 days of -2% or worse) against the ledger's +7.6% (1.08,
-5.0%, -2.4%, 3 days); 2/21 a call makes +13.7% (1.06, -10.6%, -4.6%, 21 days). Today's rule is worse per unit of risk
because a third of its money works on the days with one or two calls, which earn nothing; the ledger's size rises
with the number of calls, and that number is high after falls, where the gain is. The paper book swings 2.4 times
the ledger and stood 15% under its high when the ledger first reached its -5% stop. **Owner's decision 2026-11-20: 1/21 a call.** From the
first 15:50 run after the change is deployed the paper book gives every long call the ledger's weight (`sms_control.long_call_targets`; amendment A2
of the prereg), so the book moves like the ledger that decides it and the -5% stop means about -5% in the book. The
price, said to the owner before the choice: about half the tested return of the old size. The deciding ledger, its
stop and its date are not changed.
Closed the same night, do not re-propose for the long calls: cutting size when volatility is high (+5.6% a year
against +7.6%, Sharpe 1.11 against 1.08), a cap on the busy days (+4.9%, 0.96), a market hedge (leaves +0.03% a
call), and picking among the 21 names by short-term reversal against the average name (fallers beat risers by
+0.04% a day before costs, not distinguishable from zero). The bad tail of the long calls is the price of their
gain: only the size of a call controls it.

**The money score (owner 2026-11-14: "the confidence score must actually work based on how much money we think we
are going to potentially make or lose"; `sgt.ops.score`):** every trade card and Notes page shows expected dollars,
the swing of a normal outcome and GO / NO-GO. Two pre-registered tests looked for something that ranks one call above
another, and both FAILED (section 4): the size of the forecast against today's risk
(`prereg_money_score_2026-11-14`: the forecast runs about 9 times too big, calibration slope 0.11, and a bigger one
earns no more) and the stock's own record so far (`prereg_record_score_2026-11-14`). What is left, and what the score
is: the tested average of the KIND of trade, on the dollars in the position.

| kind | tested average per trade | verdict |
|---|---|---|
| model long call | +0.25% (3,448 calls, 53% won) | GO |
| model short call | -0.08% (3,405 calls, 50% won) | NO-GO |
| alert long (A2) | -2.09% (2,242 trades, 14% won) | NO-GO by the test; ON again on paper since 11-16 (owner) |
| alert fade | +1.70% tested; the forward record while its guard is in alarm (-1.8% on 11-14) | NO-GO while in alarm; ON again on paper since 11-16 (owner), quarter size |
| ETF and overlay holdings | none: a basket held for comparison | yardstick |

It cannot rank two trades of the same kind, so size inside a kind stays an equal risk budget. Worked example, AMD
long of 2026-11-12 ($13,400): expected about +$34 by the score (+$98 by AMD's own long record, which the second test
says not to trust), normal swing +/-$990, result -$1,173: one call is noise, the edge is the average of hundreds.
Per $100k the long-calls book has been expected to make about +$45 a day, +$230 a week, with 54% of weeks green and
a normal week swinging about +/-$2,800 at the live size.

*(Moved here from section 4 on 2026-11-17, which is kept for alert trades: the daily model's rejected rules are the money score `prereg_money_score_2026-11-14` (high forecast +0.24% vs rest +0.27%, p 0.57), the record score `prereg_record_score_2026-11-14` (p 0.29), earnings holds and crowded days `prereg_long_rules_2026-11-15` (p 0.73 / 0.98), the market filter, the fresh names and the market timer below; none passed.)*

**Earnings and crowded days (`prereg_long_rules_2026-11-15`, both FAIL, nothing changed):** the two risk fixes named
in the 11-13 review were tested on the long calls. (E) Skipping a long call held through the stock's own earnings: the
47 such calls made +0.78% on average (62% won) against +0.25% for the rest, so skipping costs money; each swings
about 7.5% against 3.2% for an ordinary call (worst: NFLX 2022-01-20 -21.8%). (V) Cutting crowded days (calls that
move together) back to the typical day's risk: those days are where the money was made (Sharpe 0.57 to 0.32 at the
same money). So the book takes a long call into earnings like any other and has no theme cap; size is the only risk
lever, and the owner set it on 11-14. Honest note from the same run: by year the long-calls book made, in hundredths
of a percent a day, +16.0 (2020), +7.0, -1.8 (2022), +6.6, +3.5, +4.2 (2025) and -13.5 in January to June 2026: the
most recent half-year of the record is its worst, and July to October 2026 has never been opened.

**Audit of 2026-11-15 (independent code review and red team of the 11-14 build; no blocking finding):** fixed: a
trade card's dollars left out the book's cost on a resize and charged costs on the wrong day's value (cards read
slightly better than the book; they now equal the book's own change for a one-stock book); the score of a model call
now says it is per day held and carries its caveat (backtest on stocks chosen with hindsight, not yet proven live,
last half-year negative) with the live ledger next to it once there is one; the nightly digest now reads every job
log (the 15-name set's 11-13 crash was not in NEEDS YOU) and a repeating failure is one line; one bad number can no
longer stop the page from building. Confirmed sound: no look-ahead in either score study, held-out never touched,
numbers reconcile with their result files, the page cannot be injected through alert text. Monday's long-calls order
path was dry-run on the runner against the 11-12 decisions (AAOI 7%, AMD 11%, JPM 25%, proposed once).

**Cards against books, checked on the runner after the deploy (2026-11-15):** the "equal the book" claim above held
only where a book re-orders every session. Replaying each book from daily closes reproduced every stored value, and
the cards were below their books by $38 to $57 on the three ETF books, $48 on the overlay and $3 on the six-name set.
Two causes. (1) The book holds a constant weight on each day's value (`book.py`: "weights are held constant between
fills"); a card priced a multi-session hold from fill to fill, as shares held. Neither is wrong, but they are not the
same number, and the texts quote the book. (2) Three NVDA orders in one session (out, short, smaller short) are one
change of weight to the book and were three paid changes to the card. Fix: the book now stores what each held symbol
made each session (`book_legs`, written with the mark it explains), a card adds up those rows, and a session's orders
for one symbol count once. History is replayed once from closes (`sms_control.py booklegs`), refused for any session
more than $1 from the stored value. Dry run on a copy of the runner's book: 105 rows, none refused; four books to the
cent, the other two $0.10 and $0.17 off (an Apple dividend restated the earlier adjusted closes). A stretch with a
session the book has no row for keeps the older estimate. Known and left: the book gives a held basket a free daily
rebalance, worth about 0.04% to 0.06% of a 60/40-style book over these nine sessions, in the book's favour this time.

**Headline and measurement (owner 2026-11-14, interview):** the nightly, midnight and weekly totals count TRADING
books only (the long-calls book and the alert books). The two long-and-short model tests and the overlay are
MEASUREMENT: they keep running untouched for their evidence, their short calls are labelled NO-GO, and their dollars
are shown on a "not in the total" line with the ETF yardsticks. The long-calls paper book keeps its size (up to 25%
per stock): the owner chose it over 12.5% knowing the numbers (same expected dollars, about +$45 a day; normal day
+/-$1,240 against +/-$860; worst historical drop -22% against -14%; the deciding equal-weight ledger -5%).


**Live estimates are after estimated costs (2026-11-16, `sgt.fast.est_costs`).** Before the 20:40 ET settle a trade is
known only by the listener's prices, and every text, card, page total and the midnight summary showed that estimate
BEFORE costs, so a day read better live than it settled (11-13: -$100 live, lower official). One pure helper now applies
the official cost model (gapper round-trip spread at the entry time and price, plus the 0.5% locate on shorts) to the
live entry; every place that quotes an estimate uses it: the FADE OUT and LONG OUT texts and their day total, the
digest's long line, the midnight summary, the cards and their dollars, the Notes page (each alert trade carries
`est_cost`) and the AI review's title line. Size of it: a $3 long costs about 0.7% midday and 1.25% in the first
hour; a $3 short 1.2% to 1.75%. A flat trade is a loss, and a target closer than the cost is a loss when hit (a
4-cent target on a $3.82 stock, as VTSI 11-13, is +1.0%: against 1.25% in the first hour it loses, midday it keeps 0.3%). The official result still replaces the estimate at the settle
(official prices, same model). Mutation-checked: 20 of 20 reverted lines fail a test.

**Model books review, 2026-11-16 (owner: "we lost most of the alpha model trades performed today").** The positions
on the site were megacap 15's calls of Thursday 11-12, not today's: Friday's 15:50 decision crashed (one name had no
intraday bars; fixed in 432c7fb), no order was written, and the book kept one-day calls for two extra sessions.
Friday's decision (rebuilt from closes) had AMD, JPM, TSLA and ORCL flat. Monday to 15:40 ET, against Friday's close:
AMD long 13.1% -5.9% (-$785), AAOI long 7.0% -9.5% (-$677), JPM long 25% -2.7% (-$681), TSLA short 21.4% +$743,
ORCL short 13.6% +$747: about -$653 (official at the settle). The market: SPY -2.1%, QQQ -2.8%, SMH -5.2%, NVDA
-4.6% the day before its earnings; no news item dated 11-16 was found for a cause. Faults: (1) ops: a failed decision
left positions on; fixed 2026-11-16: with no valid live decision in the 15:50 slot a model book closes what it holds
(`sms_control.flat_without_decision`; megacap, megacap 15 and the long-calls book; the overlay basket is untouched);
with that rule Monday would have been $0, not -$653. (2) model: AAOI was the model's own repeated long (pred +2.4%
on a stock that moves 9% a day; -5.6% Friday, -9.5% Monday) and it is called long again for Tuesday (6.1%, also the
long-calls book's first trade). Nothing tested ranks one call above another (prereg_money_score, prereg_record_score,
prereg_long_rules: all FAIL), so no rule removes it. The one idea left, a market filter on new long calls, was
pre-registered and run once the same evening (prereg_long_market_filter_2026-11-16): **FAIL, in the opposite
direction.** No new long call while SPY is below its 200-day average would have cut the long book's 2020 to mid-2026
total from +82.6% to +2.2% (Sharpe 0.57 to 0.09, largest drawdown -22.3% to -30.3%; p 0.96). The 1,139 long calls made
below the trend earned +0.64% each (56% won); the 2,309 made above it +0.06% (52%). The model's long calls are
dip-buying that paid in falling markets and about broke even in rising ones: 2022 had 203 below-trend sessions and
the book made money on them; January to June 2026, its worst stretch, had 12. Idea closed (no other average, index or
threshold); held-out not opened. Do not re-propose a trend or "risk-off" filter for the long calls.

**The long calls on 80 large caps the model had never seen (`prereg_fresh_names_2026-11-17`): FAIL.** The +0.25% per
call was only ever measured on 21 names picked knowing they did well. Test: the same frozen model on the 80 most
traded US stocks of 2019 that it had not seen (chosen on 2019 volume, so it includes later losers: BA, INTC, ROKU,
PYPL, SNAP), 2020 to June 2026, 13,542 long calls. Both of two conditions were required. (1) The equal-weight
long-calls book makes money: +0.017% a day, lower bound just above zero (p 0.019): holds, barely. (2) A long call
beats the average of all 80 stocks that same day: +0.036%, p 0.069: fails. What it means: a long call made +0.15%
after cost against +0.06% for an ordinary day, in every year, so the idea is not empty, but it is 60 to 75% of the
21-name number, and what the model adds is mostly WHEN (it buys after falls, when everything tends to bounce), not
WHICH stock. Sized like the live long-calls book it made +53% with a -39% drawdown where simply holding the same
stocks made +123% with -36%. So: the long-calls book is a low-exposure dip-buying timer with a small positive tested
average, not a stock picker and not a replacement for holding. Its score on the site keeps +0.25% with the label
"not confirmed on unseen stocks". Do not widen the book to more names on this evidence; do not re-run or vary this
test on these names. The held-out months stay closed.

**The long calls as a market timer (`prereg_dip_timer_2026-11-17`, owner decision 2A): FAIL.** If the model knows
WHEN and not WHICH, hold the market itself on the days it calls many longs (the busiest fifth of days, cut known at
the time). 352 such days, 2020 to June 2026: SPY the next day +0.157% against +0.039% after other days; difference
+0.118%, p 0.067 (needed < 0.05); QQQ the same picture. All of it is 2020 (+0.73% a day); 2022 and 2023 were
negative. And a rule with no model, "the days SPY fell most", made +0.196% the next day; the model's signal days that
were NOT such falls made +0.063%, an ordinary day. So the model's timing is "the market fell today", nothing more,
and as a book the timer made +60% where holding SPY made +152%. Closed: do not propose the model's breadth, or a
buy-after-a-down-day index rule, from this evidence. With the fresh-names FAIL this settles what the daily model is:
a small, fading dip-buying tilt on large caps; not a stock picker, not a market timer, not better than holding.

**A scanner on the alphas: the signal list tested first (owner 2026-11-18, option A;**
`prereg_scanner_signals_2026-11-18`**).** Our own channel-style alerts (volume spike, new high / low of day, burst,
9/21 cross on volume; up and down) on the 20 liquid alphas, 2016-2024 minute candles, 68,474 signals: after each
signal the stock moves -0.02% to +0.05% in the next 15 minutes to the close, against a 0.04% cost. No cell passes
following or fading; held-out not opened. Fourth fast-signal family to find nothing on these stocks. The free
feed is good enough there (candles within 0.05% of the tape on 94-99% of minutes), the data is not the limit: the
signals carry no information. The scanner is not built on price-and-volume events.
**Model scorecard, 2026-11-18 (owner: "the models are getting better", asked for a plain score per model;
descriptive, already-seen record).** Grade = do the model's LONG calls beat an ordinary day of that stock
(2018-2026 out of sample, then the last 12 months): A GOOGL (+0.48% a call), AMZN (+0.36%); B AMD, WMT, AVGO;
C MSFT, NFLX, JPM, NVDA, MA, AAPL, AAOI, V, TSLA, UNH, META; D XOM, RDDT, LLY, COST, ORCL. All 21: long calls
+0.27% against +0.12% for an ordinary day over 8 years, but -0.03% over the last 12 months (556 calls); 11 models
worse lately, 7 better. Live (13 sessions for six names, 6 for fifteen): 46 calls, 30 winners, mostly NVDA (6 of
6) and SHORT calls (20 calls, +0.90% each) that have no edge in the long record (4,551 calls, -0.03%). The live
run does not show the models getting better; it is a short lucky stretch until it lasts. None beats holding.

**The trader's trend matrix as the long book's exit (SKYA, 2026-11-18;** `prereg_trend_matrix_exit_2026-11-18`**).**
SKYA: bought 3.33, the 30-minute timer sold 3.40, the stock closed 4.13 (high 4.39). The trader: stay in while the
1-minute column of his matrix (MACD 12/31/10, EMA 34, RSI 14, Bollinger middle, Supertrend 10/3, PVT 15) is all
green; MACD red = start leaving. Tested from the book's own entries on 2,139 trades: MACD exit -2.31% per trade,
any-of-six exit -2.20%, the book's exits -2.07%. The median trade lasts ONE minute under either: two in three are
stopped before a trend exists, the rest see a red condition at once. Entering only when the column is all green
is worse (-2.15% against -1.77%). SKYA by the same code: MACD and PVT were red at the candle before the entry, so
the rule sells a minute later for +0.3%. The matrix describes a trend once it is under way; it does not pick the
one alert in six that has legs. Kept as context for a card, never as the exit. Fifth "stay in the runner" idea to
lose (MACD hold, swing-low trail, half at target, runner exits, this).
**Earnings follow-through on mid-size stocks (**`prereg_earnings_midcap_2026-11-18`**; scanner input, owner's
pick).** Large caps were tested 2026-11-03 and failed on held-out. The same single rule (a move of 5% or more on
the earnings day, enter at that close in its direction, five sessions, hedged) on 683 mid-size stocks, 2017-2023:
6,522 events, -0.28% per event after a 0.30% cost (+0.02% before it); both legs negative; held-out not opened.
Not a scanner input.

**The trend matrix as the trader uses it (**`prereg_trend_book_2026-11-18`**; owner 2026-11-18: "take the
trader's advice to heart").** His words read again: in while the 1-minute column is all green, out when MACD GOES
red, in again when it is green again; a rule for a stock in play all session, not one exit on our entry. On every
alerted stock-day of the training set (2,464): 16,643 round trips, 7 a day, 11 minutes each; -0.21% a round trip
before costs, -1.15% after; 24% winners; the best 1% average +62%. The first entry after the alert loses (-1.58%
before costs); all later ones together are flat. Better on stocks above $10 (+0.29% before costs). So the rule
does what he says, it stays with the rare runner, and applied to everything it does not pay: his edge is in which
alert and which moment, which is what to learn from him. Decision (owner): the matrix is shown in the long texts
and cards and his rule is tracked on every live long.
**Scanner inputs, second round (owner 2026-11-18: "let's do both").** (1) Pre-market gaps by kind of news
(`prereg_gap_news_2026-11-18`): 6,311 gaps of 10% or more, 2024-10 to 2026-03, classed from company headlines
before the open. A gapper falls 1.0% from its open on average; buying it loses 2% after costs whatever the news.
Earnings gaps hold (0.0%), deal and contract gaps give back 4.1% by the close, offerings 3.5%; no cell passes long
or short (best: short a deal gap to the close, +2.54%, lower bound -1.23% over 28 tests). Held-out not opened.
Leads only: deal and offering gaps fade; no-news gaps of 20 to 50% rose. (2) The stock-loan list as a scanner
(`prereg_borrow_scan_forward_2026-11-18`): shares drying up or the fee doubling, scored both ways over 1 and 5
sessions; forward only, decided once at 300 events; until then only counts are read. The recorder runs on the
runner every weeknight at 21:12 ET (`scripts/borrow_scan.py record`, job `borrowscan`, log
`reports/borrow_scan/run.log`): it compares yesterday's closing list with the one before and stores the events; a
night it cannot finish is texted and caught up on the next run.

## 7. Open questions and decision points

### 2026-12-17: what a "beats" at 300 forward alerts is allowed to mean (option B accepted by the owner the same day)

Proposal: `findings/proposal_selection_value_2026-12-17.md`. Definition as built (it governs):
`findings/amendment_scoreboard_recommendation_checks_2026-12-17.md`. No forward result was read for either; counts only.

- **Where selection evidence comes from.** Every selection idea that survived training is already a forward shadow
  read at 300 forward alerts (234 in 33 sessions after 12-16: about ten sessions away). No new rule is proposed.
- **Two problems, kept apart.** Selection is demonstrated, or not, on the official record whatever the live book
  can see. Data decides what can be applied: time-of-day, confidence and price sizes need only what the book has;
  the learned size, calm skip, vol up and expected-value size need real-time official bars
  (`prereg_fade_vol_executable_2026-12-16.md`, Parts B and C).
- **The gap.** The registered statistic is a difference of sums per session, so it cannot tell selection from a
  change of total exposure where no size range is registered (four sizing shadows). On synthetic data a random
  skip of a fifth that knows nothing about the outcome passes it 40% of the time when the live rule's true mean is
  -3%, 22% at -2%, 6% at 0; a per-dollar test holds about 5% throughout. Those passes are correct answers to the
  registered question (fewer dollars on a losing rule lose less per session); what they do not show is selection
  value. The distinction is exposure reduction versus selection value. And "beats" is relative: a challenger can
  pass while losing on every dollar.
- **Accepted (B), built as amendment `scoreboard-rec-checks-v1`.** Registered tests and verdicts stay as they are.
  A "beats" is recommended only if all hold: selection value per dollar (the challenger's dollar-weighted result
  minus the live rule's, skips in neither sum) has its lower bound above zero at the registered alpha; the
  challenger's own per-dollar result is above zero (a point estimate; its 95% bound is always shown, with "not
  established" when the bound is at or under zero); amendment F1 reads KEEP (DROP withholds; "continue to 600" and "not decided" are pending); and the
  choice among the challengers read together holds (adjusted p under 0.05 by the maximum statistic over the fade
  family on shared whole-session resamples). In the amendment's simulation that last rule takes the share of
  readings that put forward at least one challenger without selection value from about three in eight to about 7%,
  and passes a true selection value of about 1.6 points per dollar about three times in four (0.8 points: about one
  in five). One read, saved the first night at 300, never replaced. It can only withhold; no size, rule or trade
  changes.

### 2026-12-09: where the alert books lose (one registered diagnostic on every event, both directions)

Owner: "Determine where the system loses its advantage, if it has one. Do not stop at 'the rule was followed'."
Full text, tables and intervals: `findings/alert_path_diagnosis_2026-12-09.md` (registration
`prereg_alert_path_diagnostic_2026-12-09.md`, written before the run; harness `scripts/alert_path_diagnostic.py`).
The held-out period was not read and nothing was computed by the price-test flag.

| Finding | Development (2,345 events) | Forward (190 events, 27 sessions) |
|---|---|---|
| The alert posts after the run | +16.0% in the 15 minutes before | +20.1% |
| Buying every event at the entry bar loses, before and after costs | net -2.2% at 5 min to -4.1% at 60, every interval below zero | net -3.3% at 5 min, -3.7% at 60; interval below zero at 5, 15 and 60 min, not at 30 min or the close (184 scored events; corrected the same day: the first version included six half-day alerts scored against a price from before their entry and read -4.1% to -4.5%) |
| Shorting it has a small gross drift | rule gross +2.37%, modeled costs 1.39, net +0.97% [+0.33%, +1.57%] | gross +1.67%, net +0.24% [-2.48%, +2.97%] |
| The short's mean is its best trades | -1.00% without the best 5% of events | -1.92% |
| The mix of alerts changed | $1 to $2 stocks 28%, run-up of 30% or more 13% | 43%, 21% |

Forward outcome figures use the 184 events the registered rule scores (6 of the 190 have no regular-hours bar after
the entry). Read, on the population tested (every first alert, bought or shorted at the registered entry bar): the
average direction after the entry is down, and buying every event loses net of the spread at every horizon on
development and at 5, 15 and 60 minutes forward. That does not prove that no selective long rule could work; the selective setups evaluated so far
lost. The short book has no established edge: a gross drift about 1.7 times its modeled cost, an unknown real
borrow cost, and a forward interval five points wide. Live selection, entry price, timing and the borrow listing
are each "not shown" as the place the result is lost. The diagnostic describes the present results; it proves no
cause.

Every alert trade was selected by a fixed rule with its reason stored at the decision. The model-written review on
the trade page is written after the close with the outcome known; it selected nothing and now says so on the page.

No new rule on these alerts is proposed. **Decided by the owner the same afternoon:**

- **Long book (A).** The registered review runs to its end, early-pause condition included (at 15: pause under
  -3%; at 30: retire at or under 0; 10 today). No further strategy refinement of the alert-based long; correctness,
  recording and operational fixes continue. "The registered retirement criteria remain authoritative. An earlier
  instruction against recommending shutdown must not override a subsequently approved retirement rule." If it
  fails it is retired under that process.
- **Source screen: not adopted.** A research proposal only. Three times cost is an arbitrary margin; dropping the
  best 5% is a stress test, not a rejection rule. A future source gets its own registration, approved before any
  evaluation (event construction and eligibility; gross and net under explicit cost scenarios; liquidity, borrow,
  capacity; dependence on exceptional events and tail losses; multiple testing; independent validation and a
  bounded budget). The stock-loan source keeps its 300-event registration unchanged.
- **Execution wording.** The short book is "execution feasibility not established" while broker approval, order
  feasibility or costs are unresolved. A missing locate does not prove a short was impossible; listed shares and a
  positive replay never establish an executable edge. "Not executable as modeled" is said of a specific trade when
  evidence shows its assumed order was invalid or unavailable.
- **Three figures computed outside the registration** (half-year split, average absolute move, run-up correlation)
  are exploratory and can never be cited as validation for a later choice.

The short is decided by the reviews already registered (forward replay at 300: 184 today; real-quote cohort at 50:
16 today). Next economic milestone: evidence at those reviews plus usable broker and data access.

### 2026-12-05: the dollars of an alert trade are what the book booked (one figure on every page)

Audit of the site against the ledgers. Every book reconciles to its own ledger. One display inconsistency was found and removed: the Fade Tape cards sized a settled trade on the book's value before its DAY; the book compounds its settled trades in settlement order. For a trade settled the same night the two differ by a few dollars. For a trade restated later they differ by the move of the book in between, and every later card moved when the old trade was restated.

| Trade | Booked | Card showed | Apart |
|---|---|---|---|
| NTCL short, session 11-05, restated 11-20 (-21.4412% at 5%) | -$1,041.73 on $97,170.34 | -$1,086.72 on $101,367.70 | $45.00 |
| OMH short, session 11-09, restated 11-20 | -$1,019.41 on $96,128.61 | -$1,048.77 on $98,897.15 | $29.36 |

The other four shorts of 11-05 differed by +$2.40 together, which is the $42.60 day gap first reported as "about $43". Since 2026-12-05 both pages take the booked figure from one function (`positions.booked`), which adds up to the book's value exactly; a trade booked late is flagged with both amounts. No stored record changed, and the book's value is the same under either order (a product does not depend on order).

Turn-of-month SPY: checked against its specification (pre-registered test passed; listed as a strategy that trades; tested books trade automatically by the owner's word of 11-09). It stays in the report's headline, now under its own name instead of "books". Its paper size is 100% of a $100,000 book: 11-27 -$50.00, 11-30 +$631.27, 12-01 +$841.24, 12-02 -$26.07, 12-03 -$6.78, total +$1,389.66.

### 2026-12-04: why alert trades fell (one on 12-03, none by noon on 12-04). No intake regression found; no defect; three approved restrictions quantified

Owner's question, answered from the alert tables, the decision log, the listener log and the official bars. Cutoff
for 12-04: alerts posted before 12:00:00 ET (data read 12:06 to 12:12 ET). No result of any trade was read.

**No intake regression found; the alert books' code did not change.** (Corrected 12-04 afternoon, owner: the
first wording, "the flow is not down", claimed more than the evidence holds. Message-id gaps alone neither prove
missed alerts nor establish complete delivery; this is looked at again only if independent evidence names an
actual missing relevant alert.) Alert messages received before noon on 11-25,
11-27, 11-30, 12-01, 12-02: 40, 39, 28, 60, 34; on 12-03: 45; on 12-04: 37. All by live push, none recovered, no
gap recorded; stored message ids cover 87% to 94% of each day's id span on every day (the rest are not alerts or
were not seen: the channel cannot be read a second time to tell which, so "posted at the source" is known only
through that continuity). Alert types are the same mix. No error, no lock wait above half a second, no rate
refusal in the listener's log on 12-03 or 12-04. Between the commit that ran on 12-02 (three shorts) and the one
running now, nothing under `src/sgt/fast` or `scripts/fade_live.py` differs.

**Shorts, by stock (the best thing that happened to any of its alerts), six full sessions 11-25 to 12-03:**

| | Stock-days | Share |
|---|---|---|
| Alerted that day | 107 | 100% |
| Only outside the entry hours (09:30 to 15:44) | 45 | 42% |
| Price outside $1 to $50 | 9 | 8% |
| Repeat within 7 days (F8) | 12 | 11% |
| Company news (F6) | 12 | 11% |
| Beta 3 or more (F7) | 5 | 5% |
| No shares on the lending list | 1 | 1% |
| **Reached the entry step** | **23** | **21%** |
| of those: entered | 12 | |
| of those: the registered replay entered on the official tape and our feed had no print to decide on | 7 | |
| of those: no trade on the official tape within five minutes either | 4 | |

(Corrected 12-04 afternoon. The first version of this table put a stock that was alerted before the open and
again, and refused, inside the entry hours under "outside the entry hours": 52, news 6, repeat 11. A gate inside
the hours is the further stage, and the nightly count below uses that order. The entry-step rows are unchanged.)

Entered per session: 2, 3, 0, 3, 3, 1. Reached the entry step: 3, 6, 3, 4, 4, 3. So 12-03 was one of three where
the usual day is two or three of three to six; 11-30 was none of three. On 12-03 the other two were CHSN and CCTG,
both "resumed" alerts with no official bar in the entry minute either. Its ten repeat refusals before noon were
two stocks: RETO alerted eight times (alerted 11-27, 11-30 and 12-02) and BIAF three (traded 12-01). On 12-04
before noon the ten "no shares to borrow" refusals were one stock, GOVX, alerted ten times, absent from a lending
list that was healthy (about 19,000 names, a snapshot every 15 minutes) and not shortable at the paper broker.
Two stocks reached the entry step: JAGX (no official bar in the entry minute or the five after) and OFAL.

**What the one-exchange feed costs at the entry step.** Of the 11 stock-days that reached the entry step and were
not entered in the six sessions, the nightly registered replay on the official tape entered 7 (AEHL, WFF, DDC,
DCX, HXHX, AIXI, CCTG) and found no trade within five minutes for 4 (BGLC, RETO, APUS, CHSN). The first version of
this paragraph counted only the four of 13 skips whose tape traded in the registered minute itself and so
understated it. Seven of 23 stock-days that reach the entry step are not decided because our feed is silent while
the tape trades: under the owner's rule of 2026-11-25 a live short is decided inside the registered minute or not
at all, and that rule is the registration's. The rate did not change this week. The remedy is the full real-time
tape, a paid entitlement that is not authorized; with it the entry code also has to learn that "no earlier trade"
is then knowable (the tape's first trade within five minutes is the registered entry), a reviewed change of its
own. From 12-04 the nightly report carries this count as one line over the last ten sessions, by stock-day, with
no result in it (`sgt.fast.coverage`).

**Longs: the baseline moved on 11-19, by decision.** The live long book opened 3 to 5 longs a day from 11-11 to
11-20 and 0 to 3 a day since 11-23, because on 2026-11-19 it stopped taking the one-minute setups (which fill on
most alerts and lost the most) and takes the base break and the bull flag, which are rare. Since 11-25: about 8
watches a session, 10 setups detected in all, 6 opened, 4 not opened under the 1% cost cap (XLAB, BRAI, GLAS,
BIAF). On 12-02 no setup formed on our feed in 8 watches; on 12-03 one did and the cost cap held it. Checked
against the cached official bars, presence only, 54 watches: 43 none on both, 5 a setup on both, 5 a setup only on
our feed's sparser candles, 1 only on the official bars (BFRG 12-02). The book is not missing setups in bulk.

**Classes for 12-03 and 12-04.** Expected under unchanged rules: entry hours, price, news, beta, repeat, borrow,
no entry bar. Expected under an authorized change: OFAL (registered minute, 11-25); the cost-capped long (11-20).
Defect: none found. Unresolved: whether the source posted alerts we never received (not checkable beyond id
continuity). The four long watches of 12-04 that had ended with no setup by noon (ELPW, OFAL, ABTS, GOVX) were
checked the same afternoon against the official tape read directly: no base break and no bull flag there either.

**Decisions this puts to the owner (nothing was changed; owner 12-04: the cost cap and the long setups stay, and
changing either needs a distinct economic hypothesis, not a wish for more trades).** (1) The full real-time tape:
it is what would let the seven of 23 be decided; $99 a month by the vendor's plan page, the rest in the vendor
message. (2) The long cost cap
removes four of ten detected setups; it was adopted on a held-out result (-1.58% a trade above the cap) and stays
unless the owner reopens it. (3) The base-break-only long book trades about once a session: that is the rule
working, and "four or five trades a day" was the one-minute setups, which were dropped for losing.

Daily model books are separate from all of the above and were not affected: their decisions were applied at the
close on 12-03 as on every session that week.
- **The long book replayed as the bot (2026-11-19 night, `long_bot_replay_2026-11-19.md`, `scripts/long_bot_replay.py`).**
  The live code run alert by alert on free-feed candles with official results; it reproduces the live book's 21
  trades (same setup 21 of 21, identical result 17). Old logic -1.29% / -1.83% / -2.54% a trade (training / later /
  November), base break -0.89% / -1.01% / -1.85%: about a third of the dollars, never a profit; no base length,
  width, target or hold is positive on the tape either. Found in our implementation: the free feed carries about
  1% of the volume and shows bases that are not there (November: 12 of 31, -2.8%); width cap 8% -> 4% as a stop-gap
  (-0.69% / -0.83% / -0.19%). The real fix is a full-tape live feed (broker market data). Plainly: the long side of
  these alerts has no tested edge; the base break is the least bad long.
- **No long while our short on the stock is open: DECIDED 2026-11-20 (the owner merged the rule; JMIA,
  `prereg_long_while_short_2026-11-20`).** Held-out -1.47% (n 64) against -0.35% (n 86), p 0.08; training -0.95%
  against -0.54%. Live rule in section 2; skipped longs scored nightly, reread at 50. Open lead, not tested: the
  longs that remain are on news alerts and on stocks alerted in the prior 7 days (about +0.4% before costs in both
  samples); which of the two carries it needs its own registered test or the forward record.
- **Long entry timing (2026-11-20, `long_entry_timing_2026-11-20.md`; the owner: "get in at the right time").** The live
  book booked and texted every long 62 to 88 seconds after its price; on training one minute late costs 0.46 points a
  trade, the whole result before costs. Built: the base break is bought when its candle closes (section 2). Earlier
  than the close is worse. What is left is the feed against the tape (phantom bases, feed-only breaks, prices a
  percent apart) and the seconds inside the minute: both need full-tape real-time prints (broker market data), not
  closed 1-minute candles. Not tested: a confirmation inside the minute, a limit buy on a pullback to the base top.
  Forward record: the tape's price in the minute of the buy against the paper price and the first print after the
  text, reread at 50 base-break longs.
- **Cost cap for longs: DECIDED by the owner 2026-11-20 ("A add"; SVRE review, `prereg_long_cost_cap_2026-11-20`).**
  No long when the estimated round-trip cost is above 1% (a stock under $5 before 10:30 ET): held-out -1.58% (n 33)
  against -0.61% (n 117), p 0.17, the same before costs; November's 21 trades the other way. Live rule in section
  2; the skipped longs are scored nightly and reread at 50. The long book still loses on the record; the full
  tape (broker market data, the owner's Schwab developer app) is what removes the phantom bases.
- **The trader's five answers (2026-11-19, `long_cases_2026-11-19.md` section 7).** The alert is his watchlist, not
  his trade; he waits for a tight range and buys the break; stop under the range, size by the dollar loss at the
  stop: the base break shipped the same day, found independently. No all-green rule (a higher timeframe for
  context); part out, manage the rest. Tested on the live entry: a 5-minute context adds nothing (flips between
  periods), a part-out is a blend of exits already compared, and heavy dollar volume in the base marks the WORSE
  longs. The one lead: base breaks whose round trip costs 0.7% or less are about break-even (169 trades); recorded
  on every live long, decided by the live record. His answers carried no numbers; nothing is named after him.
- **Day review 2026-11-20 (paper trading books -$2,450: long calls -$2,882, fade +$468, alert longs -$36).** LONG CALLS:
  the 14 names held from 11-19 at the old size fell 2.96% on a day the six megacaps fell 3.1% and 60/40 1.8%. The
  deciding ledger stands at -4.4% after 4 sessions (26 calls, 4 won; under 0.5% of 4-session stretches of its record
  were this weak; holding the 21 names -9.0%): its registered stop is -5%, about 0.6 points away, and crossing it
  ends the registered test as STOP. The paper book is at -5.4% (drift flag; it only flags a model book, nothing is
  switched off): most of that is the old sizing, which swung 2.4 times the ledger; 1/21 a call is in the book from
  the 11-20 close (16 calls, 76% invested). FADE: both shorts won at a quarter of full size (the drift guard of the
  fade's every-alert record, 98 trades, win 49% against 57% tested, still holds new fades at 25%: restored only on
  the owner's word). ALERT LONGS: three base breaks, three stops (section 5). Lead kept from LVWR, not supported on
  training: buys far above the break close. Since the book now buys AT the break close, the forward record is the
  tape's price in the buy minute against that close (`long_trades.entry` / `est_entry`), reread at 50 base-break
  longs. FOUND AND FIXED: the borrow scan and the trend-rule record asked the vendor for ranges ending in the
  future (HTTP 403): the scan ran a session behind and failed nightly, the trend record missed its first night
  (no session lost; both catch up on the next run).
- **System audit 2026-11-21 (`docs/findings/system_audit_2026-11-21.md`): the software follows its rules; the RECORD
  assumes things a real account may not get.** Shorts: on 9 of 29 the alert reached the bot after the minute whose
  opening price the official result uses (alerts arrive 12 to 40 s after posting; the backtest assumes 10 s); the same
  29 from the bot's own decision average -0.8% against -1.7% official, a difference inside the noise (standard error
  1.7), so the direction is unknown. Longs: all 16 official stop exits are booked at exactly the stop price; that
  minute's low was 3.1% lower on average (book -2.5% official, about -4.4% at the lows). No book has credible
  evidence of an edge: shorts unconfirmed live, longs negative in backtest and live. Forward record, no new trades:
  the nightly "execution check" line (`sgt.fast.exec_check`), reread at 50 shorts with both figures and at 30 long
  stop exits. Open for the owner: a registered re-score of the fade's forward record at real receipt times; unknown
  news or beta as "no trade" (today a failed lookup does not block a short; unknown borrow does).
- **Executable baseline 2026-11-21 (`docs/findings/exec_baseline_2026-11-21.md`; model frozen first in
  `exec_model_2026-11-21.md`): every alert trade re-priced from the official quotes and trades of the bot's own
  decision.** Fills are not the problem (29 shorts: -1.7% original, -1.7% re-priced). The result differs by two
  flags fixed before the results: the 15 taken shorts with NO exclusion flag (shares on IBKR's list, no short-sale
  price test) average -8.9%; the 14 flagged ones +5.9%. "No flag" is not "placeable": no broker approved anything,
  and 11 of those 15 were "not shortable" at a second broker. Forward record: 73 priced events, 37 unflagged at
  -5.2%, 36 flagged at +6.2%; 25 of them ARE the taken shorts, so there are 77 distinct alerts, not two samples (the
  independent part: 48 not-taken alerts, 23 unflagged at -5.0%, 25 flagged at +6.4%). The gap sits with the price
  test (23 forward alerts at +10.7%) more than with missing shares (about flat). Longs: 18 priced at -3.6%; 6 would
  not have been bought. The nightly ledger (`sgt.fast.exec_book`) is a research ledger, NOT stop protection: the live
  feed showed 15 of 23 stop crossings within a minute, 3 late, 5 never; real-time full-tape data and broker-resting
  stops remain an unmet deployment requirement. Registered review from 2026-11-23 on the unflagged, re-priced
  trades: longs first 30 (retire at an average at or under 0), shorts first 50 (retire at or under -2%); keep needs an
  average above 0 with a session-resampled lower bound above -1% / -2%; anything else is INCONCLUSIVE, extended once
  (60 / 100 trades or 2027-02-26), then final. Daily books: the booked close differs from the 15:51 price by a median
  22 bp an order (signed -5.7 bp, not against the books; at worst 16 to 21 bp of book value a session); the
  long-calls ledger and its paper book are 1.0 to 1.9 points apart, not reconciled. No strategy search (owner). Registered check of the split on the training file
  (`prereg_fade_price_test_2026-11-21.md`, run once): NOT SHOWN. 467 price-test fades +1.37%, 864 others +1.76%:
  the live split is not in the backtest and stays an observation on 77 alerts.
- **Funnel audit 2026-11-22 (`docs/findings/funnel_audit_2026-11-22.md`): all 801 channel alerts of 13 sessions
  traced, not only the trades.** 261 are not a tested kind; 117 are a stock's later alerts that day; of the 422 rows
  the short book blocked 169 for hours, 115 for news, 57 for price, 12 as repeats, 12 with no print, 8 with no shares,
  4 on beta, and traded 29. No alert was lost to lateness (median receipt 26 s, none over 5 minutes). Every
  deterministic gate checked on every taken short and long: no violation. Of 82 first alerts the long book watched 66 (no
  setup on 37, bought 24, seen while off 3, fill seen too late 2) and never watched 16 (8 before it was running, 8
  while switched off); 87 later alerts never start a watch. The rule was followed in every reconstructed decision.
  That is compliance, not soundness: see the next entry for what the losses are made of. The long-calls ledger and its paper book: the gap in their VALUES is explained (the
  book's old position sizes and a one-day offset; from 11-23 both hold 1/21 a call; the old sessions are not restated). That
  was called "reconciled" here; it covered the values only, not which source the stop reads (see the 2026-11-24 entry). No enhancement to a trading rule
  is supported. Research queue of five questions, all about what could be executed or seen; the first is registered
  (`prereg_short_price_test_limit_2026-11-22.md`, variant `short-ssr-limit-v1`: a short under the price test sold
  with a limit at the offer; own ledger, never mixed with the baseline). New: table `decisions` records every state
  change of both alert books with the facts of that moment.
- **Closing questions 2026-11-22 (`docs/findings/closing_questions_2026-11-22.md`): compliance is not
  effectiveness.** Each loss placed by a comparison that exists. Longs, 18 losses: 6 on orders that were not valid on
  real quotes, 2 on patterns not on the full tape, 8 on real setups that lose on real quotes too, 2 not reproduced;
  and 4 of the 6 wins are losses on real quotes, so correcting the data makes the long record WORSE (-3.63% against
  -2.25% as booked). Shorts, 16 losses: 5 on orders not sellable as assumed, 10 with no flag that lose on real quotes
  too (-15.9%), 1 not reproduced. Unexplained, with no valid comparison: why unflagged shorts lose against a +1.76%
  backtest. **Full-tape setup check (`prereg_long_setup_tape_2026-11-22.md`, plan frozen, run once):** of 29 recorded
  long setups 19 existed, 7 at another minute, 3 only on the thin feed; the tape's stop differs by more than a
  quarter of the risk in 14 of 26. For the base break live now, feed and tape agree on 4 of the 22 alerts where
  either shows one: setup validity is NOT established on the free feed, and it is a data-source problem no rule
  repairs. H1's fill model is specified and tightened (Amendment 1; the registered threshold must hold under both
  versions; passing only permits proposing a follow-up). The decision record cannot hold a trading loop (0.5 s),
  spools what it cannot write, and the nightly summary says "complete" or names what is missing, including a
  channel alert that never reached the book (VRAX 11-04: most likely a listener restart; such an alert is still not
  replayed). Standing: longs are measurement only until a real-time full-tape source exists; shorts are limited to
  H1 and the registered review. Owner review Friday 2026-12-18; final date 2027-02-26. Deploys outside 09:25 to
  16:00 ET from now on.
- **Operational risks 2026-11-22 (`docs/findings/ops_risks_2026-11-22.md`); owner chose A for a week (longs frozen
  measurement, shorts H1 + registered review, no new search; revisited Mon 11-30).** (1) Every database block takes
  the single write lock, reads too; a held lock delays the stop check, the exit and its text one for one (3 s held =
  3.06 s late, shown locally). Measured on the runner on a quiet Sunday: median wait 0.5 ms, longest 0.33 s, caused
  by the notes page reading under the write lock. Session hours are NOT yet measured. Fixed separately: reads that
  take no write lock (`OpsStore.read`), every wait of 0.25 s or more written down, a `database:` clause in the
  nightly line. (2) An alert posted while the listener is down is never handled (memory-only "seen" state). Design,
  not built: durable cursor moved in the alert's own transaction, replay on start (200 posts, same day), three
  layers of deduplication, and expiry: a recovered alert older than 5 minutes is recorded, never traded. Populations:
  24 trades, 29 recorded setups (24 + 3 seen + 2 missed), 22 = today's rule re-run on all 82 alerts (only 3 were
  trades). Existing on the tape is not equal risk: 14 of 26 stops differ by more than a quarter of the risk. H1's
  0.5% locate is an assumption: sensitivity fixed in Amendment 2 (1%, 2%, 5%, break-even, charged per order).
- **Listener restart recovery, BUILT 2026-11-22 (`docs/findings/listener_recovery_2026-11-22.md`; owner: "build
  it now, do not wait for another missed alert").** The channel is read in order from a durable cursor; every alert
  has a durable identifier written in the same transaction as its row, so nothing is handled twice; the cursor
  passes an unhandled message only with a row in `alert_gaps`. An alert posted while the listener was down is
  labelled `replay` with both times and then goes through the SAME rules with the real clock: recovery is not
  eligibility. Older than 5 minutes: "alert received late", recorded, never entered. Fresh: it may enter only on a
  print from AFTER the recovery, inside the 5 minutes, with every gate checked then. Made stricter for restarts
  only: no short entry on a print from before the listener was back; a short that waited through its window while
  the listener was down is skipped (it used to be entered late: an existing defect); a long fill on a candle that
  began before the listener was back is `missed`. Nightly line: an `alerts:` clause (recovered by stage, gaps, an
  unfinished catch-up). Not covered: a post Telegram never delivers; an alert late WITHOUT a restart keeps the old
  late rule. The database's write lock in session hours stays an OPEN risk (measurement of #198 kept).
- **Recovery verified after the merge, 2026-11-23 (`docs/findings/recovery_verification_2026-11-23.md`); live as
  runner v108 = main `5be1ae9` since Sun 11-22 23:24 ET, before the forward cohort's first session.** (1)
  Eligibility of a recovered SHORT is AMBIGUOUS: the registered five minutes bounds how late the first tradable bar
  may be; the code also tolerates late receipt; F5 withdrew late entries on evidence. Record-only for recovered
  shorts is prepared as its own change, the owner's call. The long book is defined (a setup that completes after the
  listener is back is live; one from before is `missed`). (2) Three engineering defects found and fixed, none of
  which produced a trade: a missing cursor was set at the channel's newest message (now: after the last message on
  record; an unread interval gets a gap row); the replay's database work ran on the event loop and could hold back
  a stop check (now on its own thread); after a rollback and roll-forward a filtered alert got a second row (now
  recognised by its row). (3) Controlled drill, `scripts/recovery_drill.py`: a real process killed and restarted
  with alerts posted meanwhile, 12 of 12 checks. (4) The restart corrections (no stretched short window, no long
  fill from before the listener was back) apply to the whole cohort and can only remove a restart-case trade.
- **Recovered SHORT alerts are record-only (`fade.RECOVERED_SHORT_ENTRIES = False`), by the owner's merge of the
  safeguard change.** An alert found by the replay after a restart is recorded with its label and never shorted;
  reason "recovered after a restart: recorded, not entered". It stays an event (repeat rule, long book). Why: the
  registered rule enters at the first bar after the alert; nothing authorizes an entry after downtime, and F5 showed
  late entries are a worse bet. Alerts handled live are untouched. Changing it back is a trading-rule decision.
- **Operational risks reviewed adversarially, 2026-11-23 (`docs/findings/ops_risk_register_2026-11-23.md`: every
  risk with its path, class, evidence and status; effective versions v107 to v110).** Fixed: (1) a waiting alert's
  slow lookups delayed the stop check of open positions in the same pass (reproduced by an independent red-team):
  open positions are now checked FIRST in every pass and again every 10 s (shorts) / 15 s (longs) while entries are
  worked on; (2) alert handling, edits and flag reads did database work on the event loop: all off it; (3) flag
  reads took the write lock: now reads; (4) the two books' passes run on threads of their own; (5) a listener
  silent in session was unnoticed until 20:50 ET: the per-minute job now texts after 3 minutes (a failure notice,
  at most 6 a day) and the nightly line gains `stop checks:` (late checks, restarts in alert hours); (6) a wrong
  page from the channel is an error, not a silent skip; (7) rule-version labels now name the restart rules. OPEN:
  the database's write lock in session hours (holds of 0.44 to 0.65 s seen on a quiet night; first session data Mon
  11-23 20:50 ET); an alert received late WITHOUT a restart still enters by the old late rule (a specification/code
  discrepancy: owner's decision, not changed); a real replay with posts and a backlog over 100 not yet seen live.
- **Register, second pass 2026-11-23 (same document; runner v110 = main `d603298` since Mon 01:34 ET).** Fixed: the
  hourly research catch-up wrote its database ON the event loop (reproduced: one slow write held every task); now off
  it, and any stall of the loop is written down. Stop-check intervals are now MEASURED (each gap and each check's
  duration, reported for alert hours); idle hours are not evidence, and a frequent check of the thin free feed does
  not show a stop crossing is seen in time. The watchdog reads three signs of life (short book, long book, channel
  read), none of them "an alert arrived"; tested against a frozen process. The 09:20 ET check now covers the alert
  intake and is the durable pre-open check (a look scheduled inside a chat session is not). Relabelled: the disk is
  mitigated, not disproven (2.1 of 5.2 GB; the 1.8 GB market-data cache has no retention rule); the status guard
  stops duplicates but NOT a text lost when the process dies right after a state change (open limitation: nothing
  records it). Late receipt: 9 of 29 past shorts reached the book after their tested entry minute began, 2 entered
  over 60 s into it; owner's decision, not to be taken on cohort returns. No check runs from outside the machine.
- **Follow-ups, cohort day 1 (`docs/findings/ops_followups_2026-11-23.md`).** #204 merged Mon 10:52 ET in session:
  it deploys after the close (the script refuses session hours). First production numbers, 09:30 to 10:53 ET on
  v110: no write waited 0.25 s, one held the lock 0.30 s (the beta table at the open), no late stop check, no
  restart; 34 alerts, receipt delay median 10 s, none over 60 s. Prepared, inactive: an outside probe for a dead
  machine (one call a minute to a monitoring service; owner's account and one secret; reported free). Cache: the
  1.8 GB of minute bars is the daily models' registered training data, not disposable; proposal is to delete
  nothing, warn at 70% and grow the volume. Unresolved on purpose: a text lost on a crash; late-receipt entries.
- **Outside probe and disk, made honest (same document, updated 11-23 midday).** The probe's "ok" now means the
  listener shows all its signs of life at that hour, not "the scheduler ran"; it is cut off after 6 s and lives only
  in the control job, so it cannot hold a trading task. Vendor's own pages: free plan 20 checks, no SMS credits
  listed; setup is the owner's (account, one check, one secret set in his terminal, never pasted in chat). Disk
  warnings: nightly line from 70%, text at 09:20 ET from 90%, watchdog when the heartbeat stops; on a full disk the
  watchdog would have texted every minute (it could not record that it had): now spaced by a marker file.
- **Long stops seen late, long entries booked at a stale price (owner 2026-11-25, `long_stop_detection_2026-11-25.md`).**
  Measured on 15 past stop exits: the free feed first printed at or under the stop a median 34 s after the tape (twice
  after 13 and 21 minutes, twice not at all); the candle that showed it closed a median 39 s after. A between-candle
  look on the feed's last print was approved by the owner the same day "for paper measurement only" and is built
  (`long_book.between_candles`): same stop level, a print made after the booking at or under the stop closes the
  live paper long; it stands aside when a fill candle closed red under A2 or the window has ended (the proposal's
  "never a different decision" was wrong there); one request a look, at most 10 looks a check; target, time and
  red-candle exits and every registered figure untouched. It gains at most one candle and does not remove the
  blocker (section 0). Owner, evening: it closes the live paper long (decision A); its effective version
  is `long-stop-look-v1 2026-11-25`, on every such exit's record. Its turn list shared a name with the candidate
  rotation's on the merged code (each wiped the other's turns); found and fixed before any deploy. The entry rule has no
  maximum price and no "market moved away" condition, so nothing existing was enforced; the booked price is now
  recorded and texted as a reference with its age and the feed's last trade. Owner the same day: keep the
  registered reference and put a quote beside it. Built: one exchange's offer at the booking (IEX; a BOUND, since
  the national best offer is at or under it and is not available live without paid data), with its age, its size
  against the order and its distance from the booked price; and the official offer at the booking instant, read
  nightly into the ledger and reported in one line. A last trade is never called a price on offer. DECIDED the same evening (it was an open
  policy question): a long whose exit is already determined when the book sees its fill (FCUV 11-25, booked 66 s
  late) is recorded, never opened, no text (`long-live-entry-v2`, `long_over_record_only_2026-11-25.md`); its order
  is replayed nightly on official candles, labelled hypothetical, in no total. Prospective: no stored row changes.
  It narrows the live long book (no red-exit trade can be opened any more) and which future longs join the
  registered sample; the nightly report counts opened against recorded. Scope confirmed 2026-11-26: every setup
  kind by its own specification (the base break has no red-candle exit), a still-valid setup is opened however long
  ago its candle closed, and each recorded setup carries a class on the row, the site and the nightly count:
  expired (window or target), invalidated (stop or red close), insufficient data (said with its cause, never
  booked). A minute with no free-feed candle is never taken as quiet, with or without a later candle (owner 2026-11-27:
  label "missing candle; later data available"): the long is not opened across it, and insufficient data is
  recorded if the existing five-minute window ends; no timer is added. The 90 s buy-at-close window is unchanged
  and meets the same evidence requirement (seen 60 to 90 s late: not bought at the close, the next candle decides). Wording
  tightened: "valid on the free feed" is not "valid on the tape"; "no enhancement supported" covers only the
  candidates and definitions reviewed; the source-price check is an observation on six symbol-days, repeated before
  any further consumer is wired.
- **Two losses audited, 2026-11-25 (ALGS short, BNAI long; `loss_audit_2026-11-25.md`; owner: no "normal variance",
  no new rule made to fit).** Both were rebuilt from the decision record, the tape and the free feed, with the three
  records apart. ALGS: an eligible entry, a correct no-news read, a stop detected 4.8 s after the tape in continuous
  trading; the loss is the 20% to the stop plus 1.8 points beyond it plus costs. BNAI: a base that qualified on the
  free feed and not on the tape, a known limit of the data source. No enhancement hypothesis is proposed: each
  candidate is already tested (chart reads, waiting, continuation breaks, base shape) or already registered forward
  (where in the move the alert arrives). Corrected the same day: "loss capped" is gone from every text (a stop is a
  trigger, not a cap; the exit gives the intended price risk, the estimated exit, the points beyond the stop and the
  costs); entry texts say their past figures are a bar replay with no borrow check or fills, not a forecast; "too
  few to judge" now says which way the live record stands and which registered reviews decide; each long keeps the
  setup as the book saw it and, the same night, what the official candles show. Delivery-late short alerts are
  record-only too (owner, same day). Source prices were checked from the vendor's text to our stored value: 11,592
  of 11,592 identical. Put to the owner: whether the longs keep trading setups the free feed cannot confirm (kept
  as is unless he says otherwise).
- **Arithmetic, option A adopted (owner 2026-11-25): `price-decimal-v1` beside the registered `binary-v0`.** Wired
  for two consumers only, the live short book's settle and the live long book's settle: each settled trade keeps its
  registered figures (labelled `calc` = binary-v0) and gets the same replay under exact decimals in its own columns
  (`*_v1`, `calc_v1`: "same decision", "DIFFERS ..." with both exits, or "not computed ..." with the reason). One
  nightly line counts the trades computed both ways and names every difference with both results; nothing else reads
  the parallel columns. Isolation: the registered long simulator's walk is untouched (a frozen copy is compared with
  it on 20,000 random setups); a value that is not a reported price is said on that trade, never rounded, never a
  crash. Nothing before 11-25 is restated. Not enabled until validated separately: the forward and would-have
  records, the long shadow, the nightly studies, the execution model, every research file.
- **Substitute short entries are record-only (owner 2026-11-25; `live-entry-v2`).** "If the registered entry
  opportunity has already passed, a later free-feed print does not authorize a replacement trade. This decision
  follows the specification, not the outcomes of BUUU or GLXG." What the book can know at the moment: earlier
  trading can be CONFIRMED (the free feed's trade list, odd lots included: GLXG's three odd lots were there);
  absence of trading cannot (the official feed answers 403 for the last 15 minutes; BUUU's registered minute traded
  officially while the free feed showed nothing for two minutes). So a live entry is decided inside the registered
  minute or the alert is recorded with its eligibility ("substitute" or "unknown"), its evidence and the rule's
  version; the official bars are read that night. The registered replay, the forward record, the cohort and every
  stored trade are unchanged. A genuinely delayed first print stays entered where it is registered (official bars);
  live it is "unknown" and not entered, which has cost no trade so far (0 of 34 live entries were one). Still open:
  an alert that itself arrives late (delivery), and a timely halt source that could confirm a delay (not built).
- **Stop arithmetic and entry timing: two corrections prepared, nothing registered changed (owner 2026-11-25).**
  (1) Arithmetic. Every price threshold is computed in binary floating point (`binary-v0`), so whether an exact
  touch counts depends on the entry price. The owner does not accept that as the permanent definition. Prepared,
  with no caller yet: `sgt.fast.exact_price` (`price-decimal-v1`): a price is the decimal its source sent (at most 6
  places, else refused), a level is exact and never rounded to a tick, the comparison is exact, no tolerance.
  Measured on the stored history (counts of decisions, no return used): shorts 0 of 34 settled and 0 of 126 alerts
  differ; the price test 0 of 34; longs 1 of 26 settled (RAIN 11-17: registered -3.9% at the stop; under v1 the fill
  minute's 1.17 high reaches the 1.17 target. Replayed on the tape: the touch came 8.3 s after the trigger and 11
  minutes before the stop, but neither the 1.10 entry nor a fill of the order at 1.17 is established, so no v1
  figure is claimed; the execution model reads -8.7%) and 3 of 163 in the long shadow (the target minute only).
  The proposal and the cohort options are in `amendment_stop_arithmetic_2026-11-25.md`; recommended: v1 beside v0
  for every running record, adopted only at a record's next registration, never part-way. (2) Entry timing. The
  registered short enters at ONE bar, the first official minute at or after alert + 10 s; its five minutes bound how
  late that first bar may be. WAITING for the first qualifying print (a halt) is that rule. Entering LATER although
  the official tape already traded in the registered minute is a substitute entry the registration does not define;
  the live code cannot tell the two apart, because it waits for a round-lot print on the free feed. Of 34 live short
  entries 4 came in a later minute: 2 were approved / auto entries of the withdrawn ask-first mode (CRIS, PMAX
  11-04; first written here as waits on a delayed tape: wrong, corrected 11-25), 2 were substitutes (BUUU 11-23,
  GLXG 11-24), both with the alert received in under 3 s. That is neither delivery delay (open, unchanged) nor
  restart recovery (record-only since 11-23). My 11-24 wording that the five-minute wait "is the rule" described
  the code and is withdrawn; the question is the owner's (`ops_risk_register_2026-11-23.md`), to be taken on the
  specification and F5, not on the cohort's returns. The labels "filled against a quote smaller than the order" and
  "changes sign with a 5 s delay" on the ledger line disclose limits of the model; they establish no fill.
- **Three records of one trade, and the revision block (owner 2026-11-24 night; reporting and records only, no
  rule, size, sample or criterion changed).** A trade has three records and none is a broker fill: the LIVE paper
  path (the listener on the free feed: its own entry print, its own stop level), the SETTLED rule replay (the
  registered rule on official one-minute bars; for a short from the first minute after alert + 10 s, so its own
  entry and its own stop level), and the EXECUTION MODEL (orders against real quotes from the bot's decision, a
  research ledger written at 21:25). GLXG 11-24: the live path stayed open because its stop (1.224) was never
  reached; the replay stopped at 1.20 from a 1.00 entry; the model sold the 1.00 bid and was stopped too, and
  the same model with a 5 s delay sold 1.01 and was not (-20.5% and +6.0%: both kept as sensitivity, neither
  chosen, nothing inferred). What now shows this: (1) the nightly report lists every trade whose net return moved
  5 points or more, or changed sign, between the texted estimate and the settled result, with both entries, both
  stop levels, both exits and the cause when the two stored records establish it (else "unresolved"); the model
  is never in that block. A late settle is listed once by the next report; an unsettled trade is marked. (2) The
  site's settled card keeps the live record beside the settled one and says which it shows. (3) The ledger's short
  rows carry the settled exit beside the live one (additive keys); its nightly line labels counted trades filled
  against a quote smaller than the order and trades whose sign differs between the two delays, and says when the
  ledger is incomplete. (4) A short entry that waits writes down why, once, and the time of the print it used
  (GLXG waited 2 min 32 s for a round-lot print on the free feed and no record said so). Edge cases checked the same
  night: a list read without the write lock cannot close a position twice or reopen a settled one (every change is
  one guarded statement; tests let another task act between the read and the write); a page built from older data
  cannot replace a newer one; the nightly job list reads every job's log, not nine named ones. Left to the owner,
  unchanged: the stop is "high at or above entry x 1.2" in binary arithmetic in all three records, and for 23 of the
  981 five-cent entry prices from $1 to $50 that level lands a hair above the whole cent, so a touch exactly at it
  would not count. It has never decided a trade (of 34 settled shorts only GLXG came within 0.5% of its level, and
  it counted); changing it is a change to the registered replay and needs a dated amendment.
- **Three items of the 2026-11-24 reports (owner review 11-24 night; no rule, size or threshold changed).**
  (1) GLXG: texted +4.7%, settled -21.2%; the row in section 5 has the tape. Expected replacement of the free-feed
  estimate; no late stop; a result that turns on one cent of entry price. (2) Database: the nightly said "longest
  wait 1.3 s (alert_context.py:due), longest hold 0.8 s (fade.py:monitor)". Both were outside trading: 08:00:22 and
  05:56:42 ET, no position open (first entry 10:23). The wait was in the context pass, a different thread: the
  stop-check record of its window is 60 of 60 and 40 of 40 on time, gaps 10.0 and 15.0 s. The hold is the
  heartbeat's one-row write (commit and close on the volume; no network or file read inside) and it sits in the
  short loop's own pass, so the next check came that much later: longest gap of its window 10.9 s against a 25 s
  late limit (the same write took 1.2 s at 19:49 ET that evening: gap 11.2 s, nothing open). Of the day's 13 slow
  lines one fell while a position was open (14:25:24, a 0.26 s hold by the paused scanner's list, BENF long): that
  window's 40 long-book checks were on time, longest gap 15.2 s. No stop check was late and none was missed; a slow
  heartbeat write does push the next short check back by its own length. The 1.3 s wait has NO holder in the record, which timed write blocks only; start-up
  of a job takes no write lock (tested), so what is left is a close of an untimed block (a read block that closes
  last does SQLite's checkpoint: reproduced) or the volume itself: not established. Fixed: four lists the loops
  only read took the write lock (`alert_context.due`, `tape_check._rows`, `long_book._advance`,
  `scanner.step`: each is in the record as a waiter or a holder) and now read without it; the close of a read
  block is timed and written down. Not changed: one connection per block (so the checkpoint runs at many closes)
  and a disk sync at every commit; both are storage design, put to the owner. (3) Charts: "jobs FAILED: charts
  11-24 16:14" was two chart builds 3 s apart at the deploy (the container's start-up build and the deploy
  script's) sharing one temporary file; the second died on its rename. The page was whole and was rebuilt at 16:20
  and 20:50; trading, the settle and the ledger do not use that job. Fixed: a temporary file per run. Also the
  nightly's borrow line said "a real account could not" for three different reasons; it now counts them and says
  what IBKR's list showed at the alert ("that broker at that time, not every broker"); the stored reason text is
  a key and keeps its wording. Registered sample after 11-24 (ledger written 21:25): shorts 3 of 25 / 50 with no
  exclusion flag (BRAI -3.4%, JZ +21.8%, GLXG -20.5%; mean -0.7%, original record -1.0%), 2 flagged and not
  counted; longs 2 of 15 / 30 (APLD -1.2%, BENF +4.7%; mean +1.8%, original +1.2%). Under 10 trades cannot be
  judged; a day with two winners changes no size and no rule.
- **Research drift monitor: registered, NOT implemented (2026-11-24, `prereg_fade_drift_monitor_2026-11-24.md` with
  amendment A1, `fade-drift-monitor-v1`).** Registered at the owner's word as a forward-only monitor beside the
  existing guard (three looks at 20 / 40 / 60 sessions from 2026-11-25, 5 points of false-warning probability in
  all, sessions as clusters; controls nothing, restores nothing). The post-merge check the same day found one
  mismatch, corrected in A1 before any data (the severity event is a stop-out, gross -20%, the same event as its
  25.4% reference; it had been net -20% against a before-costs count), and fixed the look rule so that no extra
  look can exist. It also found the proposal had skipped a search: amendment F1 of the fade's own registration
  already decides this same record at fixed counts (300 alerts, about 2026-12-31: keep if the mean and its lower
  bound are above zero, drop if the mean is at or under zero; else 600). The monitor would add a test on unseen
  alerts against +1.12% and a stop-out test, and no decision; it cannot tell +1.1% from zero in 60 sessions.
  Recommendation on file: leave it unimplemented. Lesson (again): look for the registered test before proposing one.
- **Long calls: breach and batch days, described as they are (2026-11-24; note N1 of the registration; nothing
  changed).** The breach is determined at a close, written that evening, acted on at 15:50 the next session, and the
  book is flat at THAT close: "breach determined at close; liquidation at the next eligible session close". That is
  not "stop at any time": one full session passes with up to the whole book in calls (tested record: under 1% a
  session on 99 days in 100, -2.4% at worst; live has already had -3.2%). Kept by the owner's word; an exit change
  is a separate review. Costs: the ledger charges a round trip every day a call is on, the book when a weight
  changes: registered (amendment A2), the ledger the stricter. Batch-decided days stay in the ledger as registered
  and the nightly line names them; none has occurred since 11-16.
- **Long-calls stop: which source it reads (2026-11-24, control path; -5% and the record unchanged).** Registered
  (`prereg_megacap_long_forward_2026-11-13`, Evaluation): "Stop at any time if the LEDGER's cumulative net falls
  below -5%"; the paper book "is shown, does not decide". Traced: (1) the only path that changes positions,
  `sms_control.cmd_megacap_long` at 15:50 ET, reads the ledger and sets every target flat below -5% (since the audit
  of 11-15): correct. (2) the card's NO-GO and the digest's ledger line read the ledger: correct. (3) the nightly
  monitor (`live_monitor.check_model_book`) read the paper BOOK's value. It only texts and writes a digest line, it
  never changed a position or a size; but on 11-20 it texted "cumulative -5.4% below the pre-registered stop -5%"
  when the ledger's lowest point was -4.40% and the stop had not tripped. Fixed: for this book the monitor reads the
  same ledger with the same function and shows the book's value as a value. No position was ever changed by the
  mismatch; no history, flag or threshold is reset. Status of "ledger against book", in two parts: VALUES explained
  and not restated (the book was sized by risk until the 11-20 close; it stays about a point under the ledger for
  good); STOP SOURCE one source in all four paths once this is deployed. Still open and not closed by this: the
  ledger and the book charge costs differently (4 bp a position-day against 5 bp of turnover) and the ledger counts
  batch days the book never traded, so the two will go on drifting apart slowly; and the stop is read at 15:50 from
  marks written the night before, so a breach flattens the book at the NEXT close.
- **Nightly reports of 2026-11-23, reconciled (owner 2026-11-24; no rule changed).** Fade -$438 (digest) against
  -$439 (midnight summary): one settlement (20:40 ET, v111), two sums. The book's value compounds its trades one
  after the other (-$438.14); the summary took each on the evening-before value (-$438.72). Both now come from the
  book's value. The drift line read "105 trades, win 50% ... win rate 0.418 ... p=0.0076": 0.418 was the forward
  record's win rate at its 67th alert, the last time the test tripped (11-16); 57.3% is the tested (held-out, 764
  trades) rate; over all 105 the test did not trip (p above 0.05; 0.04 at 113 the next night). The line now says which trade an
  alarm tripped on. The cut to 25% stands: an alarm latches, nothing restores size but the owner's explicit word,
  and the texts no longer say "ask Claude to restore". The monitor looks after every trade with no allowance for
  repeated looks, and its +/- treats trades as independent (16 sessions, up to 11 alerts in one): read both as rough.
  Stale labels corrected: scanner "decide at 300" (paused, 5 trades, none added); long book "until 300 live trades
  prove it" (that is the SIZE rule; the paper review is 15 / 30 / 60); the long drift sample (13 trades of the A2
  rules, ended 11-19); the fade card's count (1,238, its cited source; 1,335 is another no-news file, same +1.70%);
  the long-calls book (-1.2%) against its ledger (-0.1%): sized by risk until the 11-20 close, 1/N since. Samples
  that differ for a reason: 32 settled shorts = 29 before the cohort + 3 on 11-23; 21 = those with a decision-minute
  price (from 11-09); 16 = no-news rule since 11-10. The 20:50 digest is sent BEFORE the 21:25 ledger: its ledger
  line is a session behind and now says through which session. The long calls' +$4,213 (SPY +2.4%, QQQ +3.4% that day;
  16 calls) says nothing about the alert books, which lost on the day.
- **Strategy review 2026-11-23 (`docs/findings/strategy_review_2026-11-23.md`; owner: "the rule was followed is not
  sufficient ... stop allocating effort to approaches that cannot justify themselves").** Three losses rebuilt on the
  tape (rows in section 5). Three candidate rules examined, none built: dropping breakout and halt alerts finds no
  support in 1,238 past fades (those kinds are the best there, at the backtest's fills); the X-catalyst skip is
  already a registered forward test; the continuation long was already tested on the full tape and lost more. Limit
  of the two short checks: no borrow data exists before 2026-11-04, so their populations include shorts that could
  not have been sold as assumed: absence of support, not disproof, and no reason to re-run them with new thresholds.
  What the record shows is an OBSERVATION, not a confirmed finding: the 15 pre-cohort shorts with no exclusion flag
  lost with the backtest's fills (-9.2%) and on real quotes (-8.9%, 27% winners), so for those 15 the fill model is
  not why they lost; the 14 carrying a flag won 64% of the time (median +7.3%). That split is 29 trades, cut after
  the results were known and looked at in several audits; a label set before the entry removes one source of
  hindsight and does not make it independent confirmation; and the registered training test of the price-test flag
  (1,335 fades) did NOT show it (flagged +1.37%, unflagged +1.76%, difference -0.38 pt [-2.50, +1.70]). "No
  exclusion flag" is never "can be traded": no broker approved or filled anything. The long idea earns nothing
  before costs on the perfect tape. The system ranks nothing: it trades every alert that passes fixed checks. The
  short card's GO rested on 105 forward alerts averaging +1.0% (-1.0% without the five best; flagged shorts are in
  that average): the verdict is removed for the short book and the card says what its average is. Day 1 of the
  registered sample was seen (dashboard, texts, this rebuild): no rule, criterion or variant was changed or chosen
  on it, and its official and modeled results did not exist when this was written.
  Recommendation: finish the registered early looks (shorts 25 trades, about end of December; longs 15, two to
  three weeks), pause new entry, exit and filter variants on both books, keep H1.
- **Watch after the red day of 2026-11-19 (`red_day_2026-11-19.md`).** (1) The long-calls forward record: 12 calls, 2 won,
  ledger -1.28% in three sessions (a fall that size is 1.4% of the three-session windows of its record); stop -5% on
  the ledger, while the paper book moves about twice the ledger. (2) The repeat gate (F8): the 9 alerts it has
  blocked since 11-05 would have made +11.8% (7 won), against its tested -1.0% / -1.3%. Not lifted: reread when the
  nightly would-have count of blocked repeats reaches 50.
- **Answers to that review (2026-11-20, `red_day_fixes_2026-11-20.md`; owner: "find solutions to this attack for all
  of them").** DECIDED by the owner 2026-11-20: a long call in the paper book gets 1/21 (the ledger's weight; was up to 25%),
  live from the first 15:50 run after its deploy (section 6b). REPEAT GATE: the one lead from the training events, "repeats alerted the day before are not the
  losing ones" (+2.27%, n 93, best of 14 cells), was registered and run once on the held-out events: FAIL, -1.56% (n
  34) against -1.25% for later repeats, p 0.54 (`prereg_fade_repeat_day1_2026-11-20`). F8 stays; repeats are not
  split again on these files. CORRECTION to the review's "+11.8%": the 9 blocked repeats are 7 stock-days, and by
  the book's unit (first alert of a stock-day) they average +8.4%, lower bound -2.4%: within chance, no gate is
  against its test (news 42 stock-days at -1.4%, hours 10 at -4.9%, beta 3 at +12.8%). NIGHTLY: the summary now carries the long-calls ledger's rarity
  against its record and a gates check with a fixed reread at 50 stock-days (section 2). NOT FOUND: any rule that
  makes a book green on a day the market falls 3%; hedge, trend filter, timer and intraday momentum are all closed.
- **Daily model: long calls on down days, a second ledger (2026-11-19, owner: "Second ledger";
  `prereg_megacap_downday_forward_2026-11-19`).** On the model's past record all of the long calls' edge is in
  calls made on a day the stock is down 1% or more by the decision (+0.70% on the 8 names first looked at, +0.58%
  on the other 13; any other day +0.18% / +0.11%, an ordinary day). Read off seen data, so recorded forward from
  2026-11-20 beside the registered `megacap_long` ledger (which is not changed): same mark files, same
  arithmetic, only the down-day calls (`sgt.megacap.downday`). One line in the nightly summary. Decided once on
  2027-04-30: total above 0 and average per call above that of all long calls on the same sessions.
- **Intraday trend rule on SPY / QQQ: recorded forward, never traded (2026-11-19, owner: "Record forward";
  `prereg_noise_area_forward_2026-11-19`).** The rule failed its test on SPY; QQQ looked good but was only a
  robustness check. From 2026-11-20 the nightly job `noiseforward` (21:16 ET) scores each finished session of both
  with the frozen rule and appends it to `reports/noise_area_forward/ledger.csv`; the nightly summary shows one
  line. No order, no text, in no total. Decided once at 250 sessions each (about a year): mean daily net return
  above zero with its lower bound above zero, alpha 0.05 / 2. Until then the running numbers are not a result.
- **The other books by case (2026-11-19, `docs/findings/book_cases_2026-11-19.md`; exploration).** The long book's
  question put to every other book. FADE: its entry is right. Waiting for the stock to prove itself, which fixed
  the long entry, destroys the short (short a base breakdown: -1.86% / -1.32% on alerts where the rule made +7%);
  covering when the long book's base break fires changes nothing. The fade's lever is which alerts: it is paid on
  big fast spikes (up 50%+ from the day's low: about +5% in both periods) and loses on small ones (under 20%:
  -2%), which is the early-alert forward test already running. DAILY MODEL: more than half of its long calls (days
  the stock is not down 1%) earn an ordinary day; all the edge is in down-day calls (+0.70% on the 8 names looked
  at, +0.58% on the 13 not looked at, against +0.25% / +0.33% for any down day without the model). The registered
  `megacap_long` book is not changed; a second ledger of down-day calls is put to the owner. SCANNER: what sorts
  the channel's alerts does not sort our own spikes; it stays paused and its sealed sample stays sealed. ETF
  baskets are a yardstick. For real money: 36% of fades overlap a long base break on the same stock, so one
  position per stock is needed there.
- **Long book cases (2026-11-19, `docs/findings/long_cases_2026-11-19.md`): the entry was the flaw the earlier tests
  could not see.** Every earlier long test asked "one rule for every alert" and bought a one-minute structure with
  a one-candle stop; none looked at what the stock did after the alert before buying. Exploration over 3,277 alerts,
  five actions by situation: waiting for a base (10 minutes in a narrow range, then a close above it and VWAP)
  wins twice as often and loses about half as much, in both periods and on the free feed's candles. It is live as
  the long entry at test size (section 2). It still loses after costs on past alerts, and it was picked after
  looking at both periods: the live record is its only clean test (300 settled trades, interval above zero).
  Leads, not rules: longs on alerts with company news lose less than on no-news alerts under every action;
  offering and deal headlines are the worst kinds, clinical the best (tens of trades each). Next: stamp the news,
  filings and social reads on EVERY alert at alert time (today only on alerts the short book enters, about 3%),
  so each long is scored by its case live.
- **Intraday momentum on SPY, the published "noise area" rule: FAIL out of sample (`prereg_intraday_momentum_2026-11-19`,
  2026-11-19).** The rule of Zarattini, Aziz and Barbon (2024; long or short at half-hour marks when price leaves a
  volatility band, VWAP trailing stop) reproduced inside the paper's sample here (2016 to 2024-04: +7.0% a year,
  Sharpe 1.04) and earned nothing on the 628 sessions after it (2024-05 to 2026-10: -2.3% in total after careful
  costs, Sharpe -0.13). QQQ under the same rule made +26.8% (Sharpe 1.12) but was a robustness check by the plan
  and is not a pass. With `prereg_anomalies_2026-10-31` A1 (the simpler published version, also FAIL) this closes
  intraday index momentum: do not re-test it in another form on this data. Process notes kept in the plan: the
  earlier test was missed when the idea was first offered (amendment A1), and the replication gate's unit was
  wrong (orders, not round trips; amendment A2, ruled on by an independent referee before the unlock).
- **Long book review 2026-11-19 (`docs/findings/long_review_2026-11-19.md`).** Live: 17 longs, 6 wins, -2.18% per
  trade, book -$1,495. Tested on the official tape: -2.07% / -2.32% per trade, 15.6% wins; about thirty long ideas on
  these alerts, none positive in both samples, most negative before costs. Cause: the stock falls after the alert on
  average, the trades are scalps against a 1% round-trip cost, the entry is right one time in six. Outside research
  points the same way (attention stocks fall; most day traders lose). Put to the owner: (1) smaller size per long
  while every long still trades and is texted, (2) the trader's method built as his rule once his five answers
  are in, (3) a long-side test in liquid instruments (the published intraday trend rule). No new entry / exit /
  stop variant on the same alerts.
- **Proof standard (owner 2026-11-09, fixed in advance):** a book is PROVEN only when its own LIVE trades reach
  n >= 300 and the 95% interval of mean net per trade (official, after real costs) is entirely above zero. No new
  spending (paid data, AI beyond ~$1/month) until a book is proven. Tracked nightly in the digest "Live vs tested".
- Forward, at 300 borrowable alert days: the multi-day short on lendable stocks (`prereg_after_day_borrow_forward_2026-11-17`).
- Forward, at 300 no-news alerts with a band (about four months at 3 to 4 a day; counted nightly by
  `scripts/early_alert_forward.py`, decided automatically once): no fade on EARLY alerts
  (`prereg_early_alert_fade_forward_2026-11-18`; 24 of 73 forward alerts so far had a live news flag and a band).
- Forward n >= 300 (about 6-8 weeks): keep/drop the fade; IBKR-borrowable subset; news vs no-news live; brain and
  time-of-day sizing; StockTwits buzz hypothesis (`prereg_fade_stocktwits_2026-11-06`); X buzz hypothesis (`prereg_fade_x_2026-11-08`, A1 cheap collection); Reddit buzz hypothesis (`prereg_fade_reddit_2026-11-08`).
- Real money only on a strategy proven on unseen data and tradeable at a broker (borrow). Shorts also need section 0.
- **Fade back on: done 2026-11-16 by the owner's word, on paper** (section 0), at quarter size (drift guard) and only
  on names IBKR can lend. Still to bring before any real money: the forward record recovering (win rate back near 57%
  over 100+ new forward trades) AND the borrowable part alone being positive (forward n 22 so far: -2.7%).
- **The fade trades on paper since 2026-11-16; the long book is measure-only with "seen" texts since 2026-11-17** (owner). Neither has a
  rule that passed its test; still measured nightly: the fade forward record, every shadow challenger, the long
  shadow book. Real money only for a pre-registered rule that passes training and held-out.
- **Long side (owner's focus):** the owner's Clean Bull Flag Finder (prereg_bull_flag_finder_2026-11-13, run once);
  BoS / CHoCH with EMA 9 > 21 (owner: "nowhere to go but up") once the Pine source arrives.
- Broker path (`docs/research/broker_borrow_2026-11-06.md`): IBKR has no locate fee and no borrow fee on same-day
  shorts [VERIFY] but often no shares; locate brokers (TradeZero, Cobra, CenterPoint) can short them for a per-share
  fee. Break-even locate = 1.6% of price (e.g. $0.04/share at $2.50); two thirds of trades are under $5.
- **Adversarial pass 2026-11-19 (owner: "adversarially review and challenge what we have built").** Two
  independent reviews of everything changed since 11-15. One confirmed defect: the 15-second channel check and the
  push path shared one "seen" guard, so an alert the check found first would have been dropped for both books
  (no alert was lost: every in-cell alert of 11-17 to 11-19 has a row); fixed the same day, a second independent
  pass found the fix sound. Nothing else changes a trade. The long book's design was attacked separately: its
  win rate is half of break-even and no geometry rule can close that; acted on by the test size (section 2).
- **Edge assessment, 2026-11-25 (`edge_assessment_2026-11-25.md`; owner: establish whether there is a defensible edge,
  stop patching single losses).** Read-only. Shorts: positive executable expectancy is NOT demonstrated. On the SAME
  replay as the test the forward record is +0.11% a trade (120 alerts, 18 sessions; 95% -3.3% to +3.6%) against
  +1.12% tested (lower bound +0.05%). It has the tested shape: a stop-out costs 22.0 points (tested 22.3), a trade
  not stopped earns 9.2 (tested 9.1); stop-outs are 29.2% against 25.4% tested (194 of 764), inside sampling range
  (21.7% to 37.0%), and that difference alone takes the mean to zero. With the tested averages and costs (0.5%
  locate ASSUMED) the mean is zero at a 29.0% stop share: a 3.6-point margin (training 3.3), conditional on those
  averages, not a fixed property. The forward record neither contradicts the test nor supports it.
  Live book -2.44% (34): same stop share, but its trades not stopped earn 5.5 points, not 9; IBKR-listed trades
  -3.3% (26) against +0.4% (8); pre-cohort shorts with no exclusion flag on real quotes -8.9% (15): overlapping
  samples, one observation, beside the test's own -0.55% on easy-to-borrow names. No implementation defect explains
  it. Longs: negative in every record, tests included. At the forward dispersion (about 19 points a trade) a true
  +1.1% needs about 800 trades to clear zero half the time; the decision at 300 can drop the fade and is unlikely
  to confirm it (planning approximations: they assume the dispersion, the dependence and the alert rate hold).
  **Found on the way:** the short entry card says "16% stopped" as the tested record (`fade_rule.STOP_RATE`, since
  11-04); the registered count is 25.4%. Fixed in #223 on the owner's word (the share derived from the count, its
  population shown). Tested figures are read from registrations and stored outputs, never from code constants.
  Borrow is four unknowns kept apart: availability, locate cost, financing, order feasibility. Drafted for review,
  not registered and not run: a composition check that reads no outcome; a clarification of the forward
  flagged / unflagged split already registered beside F1 (a new borrow test would duplicate it). Locate requests,
  broker setup and paid data are NOT authorised. Open policy question: a trigger setup seen after it is over
  (`long_stop_detection_2026-11-25.md`, 6 C). Decision dates unchanged.
- **Economic assessment and the ranked queue (2026-11-27, `economic_assessment_2026-11-27.md`).** No book shows
  credible progress toward positive net expectancy. The largest unresolved constraint is whether the short edge
  exists in stocks that can be borrowed: IBKR-listed live shorts -4.59% (28) against about +0.4% for the other 8,
  the same direction as two earlier small observations (not a confirmation). The scheduled reviews can drop a rule
  at or under zero; none can confirm +1.1% before about 800 trades. Longs on these alerts: exhausted as a research
  source (engineering on them stops unless a defect is found; the book stays on at test size by the owner's word).
  Borrow source checked first (owner 2026-11-27; `borrow_source_feasibility_2026-11-27.md`; no account, nothing
  uploaded, no result read): the candidate history is a daily copy of the same public broker file we store, but
  the hour of its daily pull is not published, its terms keep the data on the vendor's platform, and on our own
  15-minute lists a daily list misstates the alert-time state (of 420 alerts with shares listed the evening before
  and a list before the alert, 101 were off it at the alert; of 319 listed both times the count was lower in 183
  and HIGHER in 68; all 552 rows accounted for in that document's section 4).
  Feasibility not established; the historical study is withdrawn; the borrow question is answered forward by the
  registered records. Rule kept from this: borrow state is read at the alert, never from a daily file. If research
  on the short rule stops, the one alternative is the stock-loan list as its own event source, already running.
- **Real-time full-tape live feed (2026-11-27, `proposal_realtime_feed_shadow_2026-11-27.md`): Stage 0 built, the
  paid stage a proposal.** Verified on the vendor's documentation: Alpaca Algo Trader Plus is $99 a month, real-time
  on all US exchanges; a minute with no trade has no bar on that feed either. Open, the owner's to confirm in
  writing: whether the paper keys get the entitlement (the documentation says a paper-only account gets the
  single-exchange feed only), agreements, cloud use, billing. **Stage 0 (no cost, `sgt.fast.feed_shadow`, on with
  `SGT_FEED_SHADOW=1`):** a passive record of which candles the long book's reader held at each look, written by its
  own thread to its own file; the 21:40 ET job classifies every watched minute with no live candle as no trade on
  the tape / traded on the tape only / never delivered, with delivery delays (`reports/feed_shadow/daily.jsonl`).
  Validation on delayed data (one stock-day, an illustration): FCUV 2026-11-25, 133 of 279 minutes with no
  free-feed candle traded on the tape. Paid stage `feed-shadow-sip-v1`: ten measures, each labelled structural
  (follows from the 15 s and 10 s passes and the entry windows), measured, or provisional (a working threshold with
  no measurement behind it, fixed from Stage 0 before it decides anything). No cost per second of delay is
  interpolated from the one-minute result. Displayed size against the order is market capacity, not feed quality,
  and never decides the purchase. The nightly record is adjudicated from the tape's prints, not assumed right. On a
  feed failure an open paper position is marked unmonitored and its live estimate outcome uncertain: no other feed
  is read and nothing is called protection. Recommendation: do not buy yet; read Stage 0 for five sessions first.
  Not claimed: that a better feed improves returns; nor that the feed leaves live outcomes untouched.
- **2026-11-30 / 12-01: decisions, milestones and the recorder's first full session.**
  Owner decisions: option A continues unchanged to the Fri 2026-12-18 review (longs frozen paper measurement; shorts
  the sealed test plus the registered reviews; no new strategy search). The sealed variant `short-ssr-limit-v1` is
  built, validated on mechanics only (23 pre-cohort events, four checks and five hand checks pass, no outcome
  computed) and runs nightly at 21:32 ET from 2026-12-01 (#236, #237); its Amendment 3 was approved on the basis that a
  missing operational size is NOT ASSESSABLE, the population is unchanged, the fixed-size arm cannot satisfy the
  two-arm follow-up criterion alone, and no trading, sizing or live-readiness conclusion follows. A draft, not
  running, of a prospective operational-size measurement: `draft_prereg_operational_size_2026-12-01.md`.
  Milestones closed: the decision record was "complete" on five sessions in a row (11-23, 11-24, 11-25, 11-27, 11-30);
  database lock waits near or above 1 s occurred three times, all outside session hours with nothing open (Tue 11-24
  08:00 ET 1.3 s, since fixed; Tue 11-24 19:19 ET 0.98 s; Wed 11-25 23:10 ET 1.7 s during a restart).
  Condition codes (`print_eligibility_audit_2026-11-30.md`): the frozen execution model reads "B" the same way on every
  tape; on tapes A and B it is an average-price trade. 0 of 67 stored ledger records were affected; a parallel,
  diagnostic calculation with the per-tape reading runs beside the ledger for sessions from 2026-12-03 (the frozen
  figure stays authoritative). "G" (tape C) was verified and never occurs in the model's data.
  Daily books, the three items left unverified on 11-22 (`daily_books_three_checks_2026-12-01.md`): the day's
  one-minute bars are one exchange on a live-decided day and the full tape in the test and the catch-up, a difference
  the registration declares (daily bars, cutoff and code are the same; how often it changed a decision is not
  measured); the ETF forward test's weights have no look-ahead; a partial first month or a missed month-end changes
  nothing, the forward result being the test's own calculation.
  **Feed recorder, first full session (2026-11-30): one figure outside its frozen tolerance; the recorder switched
  itself off.** Longest pass of the long book's loop 0.6 s against a 0.5 s limit; the other timing figures inside
  (1,523 of 1,523 passes on time, 0 late, 90th percentile 0.1 s); integrity inside (3,733 looks offered and written, 0
  dropped, 0 failed writes). The nightly check created the OFF file at 21:40:05 ET and the running recorder confirmed
  off 2.5 s later; it stays off until the owner explicitly authorizes re-enabling it. What the records separate: the
  three slowest periods each contain a long being closed (with its text sent in the same second); candle requests,
  the part the recorder taps, took 115, 18 and 60 ms in those passes; no database wait; no slow-offer trip. The same
  kind of pass was already the slowest without the recorder (0.3 to 0.4 s on 11-24 and 11-25). Not established: why
  the 2026-11-30 passes were 0.1 to 0.3 s longer (the recorder's writer thread, or ordinary variation in exit
  handling); three exits on each side at 0.1 s resolution cannot tell. No threshold was changed.

- **Forward record by exclusion flag: defined, accepted, built, amended; read ONCE at F1's decision (2026-12-16).**
  The owner accepted `docs/findings/clarification_forward_borrow_split_2026-11-25.md` with the volatility-group column
  ("Yes, accept option A."). The runner job `forwardsplit` reports amendment F1's record by stock-loan label (shares
  listed, zero listed, not on the list, unknown: four rows, never merged) and by the price test, with the registered
  volatility group beside each row. Every figure is F1's bar-replay net, never an execution-model net. Amendment A1
  of the same day (that document's section 3c) sorted the first build's six notes into faithful, routine and changes
  of definition after the owner's brief ("silence is not acceptance"): a label comes from the list this system HELD
  at the alert's posting time (stored receipt time; a list's stamp alone is not possession), the price test is read
  at the same cutoff, what arrived later is counted and used for no label, an insufficient sample is said as that
  and never as a result, an alert missing from the volatility shadow is kept and named, and a read that cannot be
  completed is pending. Nothing is computed before F1's 300 point and nothing is labelled before F1's KEEP or DROP.
  It has no verdict. Two decisions are the owner's and open (D1: when to read if F1 says "continue to 600"; D2:
  evidence of possession for lists stored before 2026-11-27). The acceptance approves no sizing change.
- **Sizing by pre-alert volatility, on shorts a real account could sell: the question the 300 read now answers.**
  A registered training-only diagnostic (`docs/findings/prereg_fade_vol_executable_2026-12-16.md`, run once,
  adopts nothing) found the registered `vol up` advantage on both sides of the price test: not under it +1.16 points
  per dollar on 864 alerts (95% interval +0.58 to +1.75), under it +1.44 on 467 (+0.72 to +2.15). Against it: the
  two calmer groups lost in training on the unflagged side (-0.71% on 203 and -0.56% on 281 alerts) and the
  advantage is carried by the most volatile group (+4.85% on 363), which is also where stops are most frequent
  (28%). Stock-loan availability could not be tested on training data. The recommendation on record
  (`docs/findings/day_audit_2026-12-15.md` section 6) is the registered weight scaled so no position exceeds
  today's size, decided at the 300 forward read on the criteria written there, never before.
