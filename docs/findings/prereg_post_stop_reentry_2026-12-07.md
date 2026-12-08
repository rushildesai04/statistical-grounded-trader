# Pre-registration: a separate short after the fade's stop, on a new setup (2026-12-07)

STATUS: DRAFT FOR THE OWNER'S REVIEW. No result of the candidate has been computed on any sample.
The study script refuses to score until this file carries the line `STATUS: APPROVED BY THE OWNER <date>`.

Owner brief 2026-12-07 (ICCM): "The objective is to identify a genuinely new opportunity after invalidation, not
rescue a losing trade through hindsight." This file is the registration he asked to see before any outcome is read.

## 1. The case that raised it, and what it does not show

ICCM 2026-12-07 (fade 789; the full record is in `docs/PLAYBOOK.md`, section 5). The short at 1.205 had its stop at
1.446. The official tape first traded at the stop at 10:01:45, with 352 prints and 71,052 shares at or above it
inside six seconds, high 1.47. A stop order resting on the full tape would have triggered there, before the
decline; its fill price is unknown (the ask was 1.45 for 2,500 shares at the crossing, prints ran to 1.47). The stock
then fell to 1.08 by 10:17. Our one-exchange feed never showed the stop (its high was 1.435), so the book learned of it at
10:17:10 from the delayed official candle and booked the stop level by rule.

Two things follow, and only two. First, staying short was not available under the risk rule: the 1.08 our feed
showed at 10:17 belongs to a position that the rule had closed sixteen minutes earlier. Second, after the stop the
book had no way to look at the stock again. Whether looking again is worth anything cannot be read from this one
stock. It is one stopped trade that fell afterwards; the question is what happens across all stopped trades, the
ones that keep squeezing included.

## 2. What stops the book from looking again today, and why each rule exists

| Restriction | Where | Its purpose | Touched by this study |
|---|---|---|---|
| One short per stock a day | `fade._insert` (duplicate rule), index `ux_fade_event` | The tested population is the first event of a stock-day. Later alerts were tested on their own and lost (section 3) | No. The study is separate research |
| First-event rule | `sgt.fast.first_event` (2026-12-07) | A headline NEWS event holds the day's slot, as in the tested population | No |
| No short 1 to 7 days after an alert (F8) | `fade.prior_alert` | Multi-day runners keep running: repeats -1.01% a trade in training, -1.33% held-out | No. It applies to later days |
| The watch ends at the exit | `fade.monitor` reads open rows only | The book has one decision per alert: enter at the alert, leave at the stop or after 60 minutes | No |
| A short enters only at "alert + 10 s" | `fade._enter`, the entry-minute rule | A later print is not the tested entry ("substitute", record only) | No |
| No price-setup detector for shorts | none exists (the long book has setups, the short book does not) | Shorts were tested as alert fades only | The research module adds one, outside the books |
| Stops seen late on the free feed | one-exchange feed live; official candles about 16 minutes old | Data entitlement (the open access item) | No. It decides whether this could ever run live (section 8) |
| One account, one side | long book's "no long while our short is open" | Never long and short one stock at once | The live version would need the mirror: no re-entry while a long on the stock is open |

None of these is removed or loosened by this registration.

## 3. Has this been tested before? Not this mechanism

| Earlier test | What it tested | Result | Same as this? |
|---|---|---|---|
| `prereg_fade_later_alerts_2026-11-06` | Shorting the channel's LATER alerts of a stock-day, each at least 60 minutes after the previous entry, whatever the first trade did | FAIL. 402 trades, -3.19% a trade in training; held-out not scored | No. Its trigger is another channel alert (the channel re-alerts on new highs, at the top of the squeeze). It did not require the first trade to have been stopped, and it could not enter in the hour after the first entry, which is when a stop and its failure happen |
| Same file, addendum A | Covering the first short when the channel re-alerts during the hold | FAIL. Covering there buys back near the top "before the fade resumes" | No. An exit rule. Its reading is the only earlier hint that the fall often comes after the squeeze's last push |
| `prereg_fade_entry_seconds_2026-11-17`, `prereg_fade_limit_entry_2026-11-17` | Delaying or limiting the ORIGINAL entry | See those files | No. A later first entry has no stop behind it and no new invalidation |
| Chart reads as entry filters (playbook section 3, item 10) | EMA 9/21, RSI, MACD, PSAR, PVT, VWAP and a learned model on the first entry | About zero before costs | Related. It lowers the prior that a price pattern helps; it did not test a pattern after a stop |

Stated plainly: the nearest earlier evidence is negative (shorting strength again loses), and chart reads have not
separated winners from losers at the first entry. The candidate below shorts weakness after the stop, which neither
test covered. The prior that it works is low. That is a reason to test it once, cleanly, and not a reason to expect
a pass.

## 4. The candidate: one setup, one attempt ("failed squeeze")

Code: `src/sgt/research/post_stop_reentry.py` (pure functions; no live book imports it; a test pins that).
Everything is decided from completed official one-minute bars in time order.

| Element | Definition | Why this and not something else |
|---|---|---|
| Parent | A fade of the registered population (first event of the stock-day, no news F6, not a repeat F8) whose 20% stop was hit inside its 60 minutes. Its loss is booked and stays booked | A re-entry only exists after the risk rule closed the first trade |
| High bar | The bar with the highest high since the stop bar (stop bar included; a tie goes to the later bar). A bar that reaches the high becomes the high bar and is never a trigger | Exists only after the stop: new information |
| Trigger | The first completed bar after the stop bar that does not reach the high and CLOSES below the high bar's low | The stock stopped making highs and took out the low of its highest minute. A fresh setup, not the first trade's thesis repeated: it needs a completed bar of failure that did not exist at the stop |
| Expiry | The trigger must come within 60 minutes of the stop bar | After that it is no longer this stop's setup |
| Entry | The open of the next bar, within 5 minutes of the trigger bar's end, inside the entry hours (to 15:44 ET, earlier on a half day), $1 to $50 | The fade's own entry convention and band |
| Invalidation (stop) | The post-stop high, but never further than 20% above the entry | Its own level from its own setup; never wider than the registered stop |
| Exit | The stop, or 60 minutes after the entry, or the close | The fade's own exit, so the two are comparable |
| Attempts | One per stock and day, whatever happens to it | No retries |
| Size | The same as the parent. Worst case of the stock-day at the rule's prices: 20% (parent) plus at most 20% (re-entry) of one position, plus costs twice, plus any gap through a stop | Stated, bounded, never netted against the first loss |
| Costs | The parent's estimated round-trip spread plus a 0.5% locate, charged again in full on the re-entry | A second short needs its own shares. Both are ASSUMED costs, as in every fade study; the stock-loan rate is not modeled |

It ABSTAINS, and the record says why, when:

| Reason | Meaning |
|---|---|
| no trigger within 60 min of the stop | The squeeze never failed in that way (this is where "keeps squeezing" mostly lands: no trade, no second loss) |
| bars missing between the stop and the trigger | More than 5 minutes without a bar: a halt or missing data. The state is unknown, so no trade |
| no bar within 5 min of the trigger | Nothing to enter on |
| entry bar outside the entry hours | Too late in the day |
| entry price outside $1-50 | Outside the band |
| opened at or above its invalidation | The setup was gone before the entry |
| invalidation closer than 5% | The stop would sit inside one-minute noise (ASSUMPTION: 5%, a quarter of the registered stop; reported with 3% and 8% as sensitivity, never used to choose) |

## 5. Sample, split and gates

Parents come from the registered files with the registered functions (`reports/fade_news/*_events.csv`,
`fade_repeat_days_study.mark_repeats`, `reports/telegram/trades_pooled_first.csv`). ICCM and every live trade since
2026-11-10 are outside the sample: the case that raised the idea is not evidence for it.

| Step | Sample | Rule |
|---|---|---|
| Counts (done, no result) | Training | 944 parents, 210 stopped (22%). Of the 210: 170 setups that would be entered, 40 abstentions (21 bars missing, 13 invalidation closer than 5%, 2 price outside the band, 2 no entry bar, 1 outside the hours, 1 no trigger). No entry was scored |
| Training, run once | Sessions before 2026-07-01 | PASS needs all of: at least 100 re-entries; mean net above 0; day-cluster bootstrap one-sided 95% lower bound above 0 (10,000 resamples, seed 20261207); both halves positive; no month above 50% of the total; worst 1% of re-entries no worse than -27% (20% stop + 5 points of gap + costs). Fewer than 100: INSUFFICIENT DATA, not a fail and not a pass |
| Held-out, run once, only after a training PASS | 2026-07-01 to 2026-10-29 (these stops' later paths have never been read) | Same criteria, at least 40 re-entries |
| Forward record, only after a held-out PASS and the owner's word | Live alerts, record only, no order | Section 8 |

A FAIL or INSUFFICIENT DATA at training ends it: the held-out period stays closed and no variant is tried.


**One property the counts show, for the review.** Of the 189 stops whose bars are unbroken (21 of the 210 have a gap and are abstentions), the trigger
fired on 188. It is therefore not a
filter that separates the squeezes that fail from those that continue: almost every stopped stock prints a minute
that closes under the low of its highest minute within the hour, the continuing ones included. What the candidate
tests is whether shorting that first failure bar, with the post-stop high as its own stop, pays after costs across
all of them. If the owner wants a setup that must be rarer than that, it is a different candidate and should be
written before this one is run; nothing here was tuned after the counts.
## 6. What the output must show (both kinds of stop, and the second loss)

Named before any result is read (`post_stop_reentry.path_class`): in the 60 minutes after the stop a parent
"kept squeezing" (traded 20% above the stop level), "reversed" (traded back to the parent's entry), did both, or
neither. The report gives, for every class: stops, re-entries taken, abstentions by reason, mean net of the
re-entries. Beside the primary figure it gives: how many re-entries were stopped again and their mean; the worst
and the worst 1%; the stock-day result with and without the re-entry (parent loss included in both); the same for
all stopped parents, so the re-entries are never shown without the stops that produced no setup.

## 7. What a pass would not prove

- Fills. The entry is a bar's open, the stop a level touched inside a bar: bar rules, not quotes and not sizes.
- Borrow. No historical record says shares could be located a second time minutes after a 20% squeeze; hard-to-borrow
  is most likely exactly then. The forward record must stamp it at the re-entry.
- The short-sale price test. A stock down 10% from the prior close can only be shorted on an uptick; not modeled.
- That it helps the book. The parent's loss is unchanged; a pass says the second trade pays for itself after
  assumed costs, nothing about the first.

## 8. Live preconditions (why this cannot be switched on from a pass alone)

| Requirement | State today |
|---|---|
| The stop is seen when it happens | No. Free feed, one exchange; the official candle is 16 minutes old. ICCM's own re-entry would have been an abstention live: the book knew at 10:17, after the fall. Depends on the data entitlement |
| Executable quote and size at the entry | Not available on the free plan |
| Shares to borrow, stamped at the re-entry | The IBKR list is read at alerts only; a second read would be needed |
| Price-test status | Read from bars only, not from the exchange list |
| Capacity | The caps count open positions; a closed parent frees its slot. The cumulative stock-day worst case in section 4 would need its own check |
| No long open on the stock | Mirror of the long book's lock; not built |

So the order is: approval of this registration, training once, held-out once on a pass, then a forward record that
only starts counting when real-time data exists. No rule of the live book changes at any step without the owner.

## 9. Files

`src/sgt/research/post_stop_reentry.py`, `scripts/post_stop_reentry_study.py` (`counts`, `dev`, `holdout`),
`tests/test_post_stop_reentry.py`. Trial ledger run ids `post-stop-reentry-2026-12-07-dev` and `-holdout`.
