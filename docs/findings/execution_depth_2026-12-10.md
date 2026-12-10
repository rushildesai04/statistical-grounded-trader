# Execution depth: what the displayed quote supports (2026-12-10)

Owner, 2026-12-10: "Address execution depth as a readiness blocker. For the 14 of 16 shorts exceeding displayed
size, report order quantity, available quantity, and unfilled uncertainty. Prepare a separately versioned
partial-fill/conservative-depth model for review. Do not invent liquidity beyond the quote or rewrite the frozen
ledger."

**Status.** A readiness blocker for the short book, stated as one. The reading below (`exec-depth-v1`,
`sgt.fast.exec_depth`) is prepared for review and is NOT adopted: no registered figure, review count, criterion or
ledger line is changed by it. Read 2026-12-10 about 15:10 ET from the runner's frozen ledger and the official
quotes (53 small requests, read-only; the output is kept in `.claude/work/depth33_2026-12-10.out`).

**Population.** The trades the registered reviews count (`exec_book._sample`: ledger label MODELED, sessions from
2026-11-23): 16 shorts and 11 longs. The 10 unresolved shorts that stand beside the count are not in it: the frozen
model has no priced result for them. Entry quote read for 16 of 16 shorts and 11 of 11 longs; exit quote read for
16 of 16 shorts and 10 of 11 longs (one long left at a resting target, which has no displayed size to read).

## 1. What the frozen model assumes

`exec_model` v1 fills the WHOLE order at the standing best bid or offer one second after the decision, and again at
the exit. When the displayed size is smaller than the order it sets the flag "thin" and fills the whole order
anyway. It stores the flag, not the sizes. 14 of the 16 counted shorts carry that flag.

The order: weight x the $100,000 paper book / the booked reference price. For every counted short the weight on the
trade's own row is 1.25%, so each order is about **$1,250** (216 to 1,226 shares). The counted longs are $154 to
$511 each.

## 2. The 16 counted shorts: order, displayed, unfilled

A short SELLS at the bid going in and BUYS at the offer coming out. "Displayed" is the size standing at that price
on the official best quote at the frozen model's own instant (the vendor's reference: quote sizes are "in shares
(round lots prior to November 3, 2025)"; every size read here is a multiple of 100, the smallest 100, which is what
shares look like and round lots would not).

| Session | Stock | Exit | Order (shares) | Displayed at entry | Filled in | Not displayed (entry) | Displayed at exit | Open with no displayed exit | Frozen model $ | Displayed-both-sides $ |
|---|---|---|---|---|---|---|---|---|---|---|
| 11-23 | BRAI #443 | 60 min | 613 | 600 | 600 | 13 | 400 | 200 | -43 | -28 |
| 11-24 | JZ #480 | 60 min | 634 | 500 | 500 | 134 | 1,000 | 0 | +273 | +215 |
| 11-24 | GLXG #489 | stop | 1,226 | 11,100 | 1,226 | 0 | 20,500 | 0 | -251 | -251 |
| 11-25 | ALGS #521 | stop | 648 | 500 | 500 | 148 | 100 | 400 | -291 | -45 |
| 11-25 | FCUV #526 | stop | 221 | 200 | 200 | 21 | 200 | 0 | -254 | -230 |
| 11-27 | XLAB #539 | 60 min | 654 | 1,600 | 654 | 0 | 600 | 54 | -72 | -66 |
| 12-01 | BIAF #627 | stop | 613 | 100 | 100 | 513 | 400 | 0 | -251 | -41 |
| 12-01 | ELPW #649 | 60 min | 1,196 | 4,500 | 1,196 | 0 | 700 | 496 | +143 | +84 |
| 12-02 | TDIC #688 | 60 min | 548 | 100 | 100 | 448 | 100 | 0 | +21 | +4 |
| 12-03 | CYAB #729 | 60 min | 568 | 100 | 100 | 468 | 100 | 0 | +90 | +16 |
| 12-04 | SXTC #771 | 60 min | 216 | 400 | 216 | 0 | 100 | 116 | +255 | +118 |
| 12-07 | ICCM #789 | stop | 1,037 | 400 | 400 | 637 | 4,400 | 0 | -266 | -102 |
| 12-07 | STAK #801 | 60 min | 317 | 100 | 100 | 217 | 1,400 | 0 | +638 | +201 |
| 12-08 | TWG #819 | 60 min | 399 | 100 | 100 | 299 | 3,000 | 0 | +122 | +30 |
| 12-08 | CIGL #825 | 60 min | 252 | 300 | 252 | 0 | 100 | 152 | -39 | -15 |
| 12-08 | JZ #839 | 60 min | 940 | 1,500 | 940 | 0 | 1,000 | 0 | -16 | -16 |

Read across: **Not displayed (entry)** = order minus what the bid showed: shares the frozen model sells that no
displayed quote stood for. **Open with no displayed exit** = of the shares that could be sold at the entry, the ones
no displayed offer stood for at the exit instant. The last two columns are dollars at the frozen model's own
prices: the whole order, and only the part displayed on both sides (less the assumed 0.5% locate on that part).

| Of the 16 counted shorts | Count / amount |
|---|---|
| Order fully displayed at the entry | 6 |
| Order larger than the displayed bid at the entry | 10 (the bid showed 100 shares for 5 of them) |
| Nothing displayed at the entry | 0 |
| Position with no displayed exit for part of it | 6 |
| Shortfall on either side (the frozen model's "thin") | 14 |
| Fully displayed on BOTH sides | 2 (GLXG #489, JZ #839) |
| Orders, in all | 10,082 shares, $20,040 |
| Displayed at the entry price | 7,184 shares, $13,643 (68% of the order dollars) |
| Displayed at entry AND exit | $10,400 (52%) |
| Shares the model sells with no displayed bid | 2,898 |
| Shares open with no displayed exit | 1,418 ($3,255 of position); no price is assigned to them |
| Median share of an order displayed at the entry | 85% |
| Median dollars displayed at the entry | $1,052 |
| Median share of an order displayed on both sides | 43% |
| The 5 stop exits | 4 had an entry shortfall (ALGS, FCUV, BIAF, ICCM); 1 had shares with no displayed exit at the stop (ALGS: 400 of 500) |

## 3. The unfilled uncertainty, named

For the shares the quote did not show, this record knows nothing. Each of these is possible and none is measured:

| What could have happened to the undisplayed part | Effect against the frozen model |
|---|---|
| Filled deeper in the book at a worse price | entry lower for a short, cover higher: a worse result. The vendor's feed carries the top level only, so the next levels cannot be read |
| Filled against hidden or refreshed size at the same price | the frozen model's figure |
| Not filled at the entry | a smaller position: fewer dollars won or lost |
| Not filled at the exit | a short left open past its exit, bought back later at an unknown price. At a stop this is the dangerous case |
| The displayed size itself was gone before the order arrived | a displayed quote is not a fill either; this reading does not test that |

It is also not the only open feasibility question on these rows: all 16 carry the ledger's borrow flag
(`borrow_conflict`), which is why the short book already stands at "execution feasibility not established".

## 4. The reading prepared for review (`exec-depth-v1`)

Per trade, from the frozen ledger's own instants and prices:

- `filled_in` = min(order, displayed at the entry);
- `filled_out` = min(filled_in, displayed at the exit);
- `entry_shortfall` = order - filled_in: not opened under this reading; real outcome unknown;
- `exit_shortfall` = filled_in - filled_out: open with no displayed exit; no price assigned;
- `priced_usd` = filled_out x the frozen model's price difference, less the locate on that part for a short.

What it deliberately does not do: walk a book (there is none to walk), read a later quote, treat a later print as
available liquidity, or assign any price to a share the quote did not show. An exit the frozen model did not fill at
a quote is reported as having no displayed size and left out of the both-sides figures by name. It writes its own
file (`reports/exec_model/depth_v1.jsonl`, only when asked) and never the ledger; a test pins that the ledger's
bytes are unchanged after a run.

On the 16 counted shorts:

| | Frozen model (whole order at the top of the book) | Part displayed on both sides |
|---|---|---|
| Dollars, all 16 | +$58 on $20,040 of orders | -$126 on $10,400 |
| The 7 trades the frozen model has as gains | +$1,542 | +$668 |
| The 9 it has as losses | -$1,483 | -$794 |

The percentage per filled share is the same in both columns: the prices are the frozen model's. The dollars differ
because the quote showed less size on the trades that gained (STAK: 100 of 317 shares at the entry; TWG 100 of 399;
CYAB 100 of 568) than the totals assume. **This is 16 trades. It is a description of what the quote showed on
them, not a test, and not evidence that the short rule gains or loses.** It does show that the registered figure for
this book cannot be read as dollars that were available at the displayed size, even at $1,250 an order.

## 5. What this says about capacity, and what it cannot say

- At the top of the book the median counted short had about **$1,050** displayed at its entry price and less on
  both sides. An order of $1,250 was already larger than the displayed bid in 10 of 16.
- Nothing here supports a figure for a larger order. Scaling the frozen model's result to a larger size assumes
  liquidity this record does not show.
- A capacity estimate beyond the top level needs one of two things that are not in hand: depth-of-book data (an
  access question: the current vendor feed is top-level; no purchase is proposed or authorized here), or real fills
  at small size from a broker (an execution question: no order path is enabled).

## 6. The 11 counted longs

| Session | Stock | Exit | Order (shares) | Displayed at entry | Filled in | Not displayed (entry) | Displayed at exit | Open with no displayed exit | Frozen model $ | Displayed-both-sides $ |
|---|---|---|---|---|---|---|---|---|---|---|
| 11-23 | APLD #67 | time | 35 | 700 | 35 | 0 | 2,900 | 0 | -6 | -6 |
| 11-24 | BENF #82 | time | 389 | 4,600 | 389 | 0 | 1,400 | 0 | +17 | +17 |
| 11-25 | BNAI #84 | stop | 37 | 200 | 37 | 0 | 600 | 0 | -19 | -19 |
| 11-25 | FCUV #89 | red | 32 | 200 | 32 | 0 | 200 | 0 | -2 | -2 |
| 11-30 | GLXG #101 | stop | 70 | 5,100 | 70 | 0 | 200 | 0 | -13 | -13 |
| 11-30 | SMMT #104 | time | 25 | 200 | 25 | 0 | 200 | 0 | +4 | +4 |
| 11-30 | WFF #107 | stop | 273 | 100 | 100 | 173 | 500 | 0 | -14 | -5 |
| 12-01 | LAES #115 | time | 195 | 16,300 | 195 | 0 | 7,400 | 0 | +4 | +4 |
| 12-04 | SPWR #142 | target | 88 | 300 | 88 | 0 | n/a | n/a | n/a | n/a |
| 12-08 | JZ #157 | stop | 342 | 600 | 342 | 0 | 200 | 142 | -20 | -12 |
| 12-09 | NUS #163 | stop | 98 | 300 | 98 | 0 | 5,500 | 0 | -5 | -5 |

10 of 11 orders were fully displayed at the entry (the orders are $154 to $511); 8 of the 10 with both sides read
were fully displayed on both; one had shares with no displayed exit (JZ #157, 142 of 342, at its stop); one left at
a resting target (SPWR #142), which has no displayed size to read. Dollars: frozen model -$54, the part displayed on
both sides -$37, on 10 trades. Depth is not the binding constraint for the long book at these sizes; it would be at
larger ones, and nothing here measures that.

## 7. For the owner's review (no change is made until one is chosen)

| | Choice | What it does |
|---|---|---|
| A (recommended) | Keep the frozen model as the registered baseline, unchanged, and state this reading beside it when a registered review is due: orders fully displayed, dollars displayed, shares with no displayed exit | the review's criteria and counts stay as registered; the reader sees how much of the figure rests on undisplayed size |
| B | A plus a registered capacity condition for any real-money pilot of the short book (for example: the pilot's order no larger than the displayed size at the entry, measured at the order) | needs its own registration before more trades are counted; it is a new condition, not a reading |
| C | Leave it as this document | nothing recurring |

Not proposed: changing the registered review's criteria, re-pricing any counted trade, or sizing anything from
these 16.

## 8. Reproduce

`python scripts/exec_depth.py report --rows` on the runner, outside 09:25 to 16:10 ET (two small quote requests a
counted trade, on the diagnostic class of the request budget). `--write` appends the per-trade records to the
reading's own file.
