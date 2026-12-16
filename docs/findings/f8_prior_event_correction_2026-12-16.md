# The repeat rule (F8): what a "prior alert" is, and one correction (repeat-v2, 2026-12-16)

Owner brief 2026-12-16: "Trace the exact registered and tested definition of 'prior alert,' then compare it with the
live query. Establish whether prior-event membership depends on alert receipt, qualification, official trading, or a
free-feed observation. ... If production departs from an already-adopted definition, implement the faithful
correction."

Result in one line: the tested definition is an **official entry bar priced $1-50**; the live query dropped a prior
alert whenever **our one-exchange feed** showed no print, even when the official bars show that entry bar. That is a
departure from the adopted definition in the direction nobody recorded at adoption. It is corrected from the deploy of
this change on (label `repeat-v2`). No historical row, result or registered-review membership is changed.

## 1. The definition, traced

| Step | Source | What it says |
|---|---|---|
| Registered | `prereg_fade_repeat_days_2026-11-12.md`, "Population and data" | "A fade is a REPEAT when the same symbol has an event in these files 1 to 7 calendar days before its session". The files are `reports/fade_news/{dev,holdout}_events.csv` |
| Tested | `scripts/fade_repeat_days_study.py::mark_repeats` | gap in calendar days to the same symbol's previous row of those files, 1 to 7; "all events count" (news events included) |
| What a row of those files is | `scripts/fade_news_study.py` reads the alert test's `trades_pooled_first.csv`; built in `scripts/telegram_alert_test.py` (lines 83-90, 117, 166) | a channel alert in a tested cell whose first official one-minute bar at or after posting + 10 s starts within 5 minutes of posting (`status == "ok"`, else `no_entry`), entry bar inside the session window, entry price between $1 and $50, first per symbol and session |
| Adopted live rule | same registration, "Live rule"; `fade.prior_alert` | counts alerts traded, refused for news / beta / F8 / borrow / book off, and operational skips; "alerts shown not to be events (price/window filters, no entry print, session closed) never count" |

What membership of a prior event depends on:

| Candidate | Tested definition | Live query before repeat-v2 |
|---|---|---|
| The time we received the alert | no (the channel's posting time) | no for the row itself; an alert received late is an operational skip and counts |
| Qualification (tested cell, entry window) | yes | yes |
| Official trading: a regular-hours bar within 5 minutes | **yes** | not read |
| Price $1-50 | yes, on the official entry bar | on the live print, when there was one |
| A print on our free one-exchange feed | **no** | **yes**: no print within 5 minutes made the alert "not an event" |

The live rule used our feed's silence as a stand-in for "no official entry bar" (the comment at
`fade.NOT_EVENT_SKIPS`: "skips that show the alert had no tested entry bar"; the test's own words: "no entry bar: not
a tested event"). The stand-in is wrong often: of the 28 such skips from 2026-11-12 to 2026-12-15 that settlement has
scored, the official bars show an entry bar priced $1-50 for 10, an entry bar outside the band for 4, and no trade
within 5 minutes for 14 (read-only query of the runner's records, 2026-12-16 15:05 ET; two more skips, of 12-16,
were not scored yet).

The adoption text recorded one direction of difference only: "the live set can be slightly larger than the tested one"
(alerts refused before any price or bar was checked still count). The smaller direction, a tested event the live
query does not count, was not recorded at adoption. How often our feed is silent while the tape trades was measured
later (the nightly coverage line and playbook section 7, December).

The other reading, stated so it can be judged: the adopted text names "no entry print" among the alerts that never
count, so the live query did what the text says. The correction keeps that text's own test, "shown not to be events":
our feed's silence shows that only until the official bars exist. The repository already settles the same question
the same way for a traded row: settlement voids a short that was "not a research event" on the official bars.

## 2. The two examples

| Stock | Prior alert | Our feed then | Official record of the prior alert | Later decision under the live query |
|---|---|---|---|---|
| CNEY | 2026-12-10, new high | no print within 5 minutes: skipped | entry bar at $1.12 | 2026-12-14 (4 days later): passed the repeat step, short entered |
| NWGL | 2026-12-15, new high | no print within 5 minutes: skipped | entry bar at $3.50 | 2026-12-16 (1 day later): passed the repeat step, short entered |

Both prior alerts are events of the research. Under the tested definition both later alerts are repeats and are not
shorted. Both shorts were gains on the records available today; that is neither a reason to keep the difference nor
evidence for the correction. The correction rests on section 1 alone.

## 3. The affected population, selected by definition only

Every short-book decision that reached the repeat step from 2026-11-12 (adoption) to 2026-12-16 15:05 ET: 437. Refused
as a repeat: 95. Passed: 342. The replay of the live query used for this count reproduces all 95 refusals; of the 342
passed rows one has a live-counted prior (RETO 2026-11-12, entered that morning before the rule existed).

| Of the 342 that passed | Count | What happened next |
|---|---|---|
| A prior alert (1 to 7 days) that the live query dropped for no print and the official bars show as a tested event, and no other counted prior | **3** | YSXT 2026-12-11: no print again, not entered. CNEY 2026-12-14: entered. NWGL 2026-12-16: entered |
| The same question for a prior alert refused on a live price outside $1-50 whose official entry bar is inside | 0 | |

No outcome was used to select these rows. Three decisions in five weeks, two of them trades: the correction is small
in count. It matters because the rule it restores is the tested one, and because the difference comes from the same
cause as the missed entries (our feed is silent on a share of thin names while the tape trades).

The recorded opposite direction, for scale and unchanged: 12 of the 95 refusals (7 stock-days: NCT, OMH, RAIN, CIRC,
OLOX, FAMI twice) rest only on prior alerts refused for news whose official entry bar was outside $1-50 or absent.
The research would not count those priors. The adoption accepted this direction in writing (4 of 100 decisions then,
"all OMH"); it is about 13% of refusals now. Aligning it would remove refusals, so more shorts: that is a change of
exposure and is not made here.

## 4. The correction (repeat-v2)

`fade.prior_alert`: a prior row skipped for one of `NOT_EVENT_SKIPS` counts as an event when settlement has written
an official entry bar on it with a price from $1 to $50 inclusive (`fade_trades.wh_entry`: the open of the first
regular-hours minute at or after alert + 10 s, within 5 minutes; `sgt.fast.would_have`, from official bars, at the
nightly settlement, hours before the next session). Nothing else changes:

- No official record on the row (settlement has not scored it, or had no bars): not counted, as before.
- The official record says no trade within 5 minutes, or an entry bar outside $1-50: not counted, as before.
- Price and window refusals, the 7-day window, same-day alerts: as before.
- The would-have result (`wh_net`) is never read by the rule; only the bar's existence and price.
- Every decision made from the deploy on carries `repeat-v2` in its rule label. Earlier rows keep theirs.
- One known edge, in the direction the rule already accepts (a refusal): the row passed the entry-window check on the
  alert's own minute, and the official bar can start up to 5 minutes later. In the window's last minutes the
  correction can count a bar the research places just after 15:44. The bar's time is not stored on the row.

Not reachable the same way: the same-day rule (first event per stock and day). The official bars are not available
inside the session, so a first alert our feed is silent on cannot be known as an event before a later alert of that
day. That needs the full real-time tape (decision D6, not authorized yet).

Tests: `tests/fast/test_fade_repeat.py` (the three skip reasons against an official bar in the band, at both ends of
the band, outside it, "no trade" on the official record, no bars, not scored; the next-day alert refused with the
rule label on its decision; nothing else turned into an event).
