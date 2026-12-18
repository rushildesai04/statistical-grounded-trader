# Options book: one strategy, registered before any outcome (2026-12-18)

Owner brief #68, item 3. This replaces the recorder-only scope of `options_arm_plan_2026-12-02.md` for the options
book; the megacap option recorder keeps running unchanged. Rules below were fixed on 2026-12-18, before the first
event (entry session 2026-12-30). The code reads them from one structure (`sgt.options.tom_call.SPEC`) and the site
prints the same rows, so the page and the rule cannot drift apart.

## What it is

A simulated book with its own $100,000 (never added to any other book) that holds genuine option contracts: one SPY
call over each turn-of-month window, priced at Schwab's option chain. No order is sent. A leg that acts is recorded
as an order and an execution at the quote of that moment ("priced"), never as a fill. Every event is booked beside
the same notional of SPY shares taken at the same two snapshots, so the option's leverage cannot be read as better
selection.

## What the brokers can supply (read on the runner, 2026-12-18)

| Capability | Schwab (linked, read-only) | Alpaca paper | Robinhood / Webull (Mac only) |
|---|---|---|---|
| Option chain with two-sided quotes | yes: `status SUCCESS`, `isDelayed False`, exchange OPR, quote ages 0.3 to 4.7 s at 10:35 ET | not checked on 2026-12-18 (an option feed is a separate entitlement from the stock feed) | not used by the runner |
| Contract details | symbol, strike, expiration, multiplier, deliverables, exercise style, non-standard flag | - | - |
| Account permission for options | not given by the API; both accounts are type CASH | paper only | not verified |
| Option order capability | never exercised; a first real option order is part of the activation decision | not used | not used |

A live run of the book's own parsing and selection code against the real chain (11:14 ET, six requests, three seconds
apart): response in 0.4 to 0.55 s, the underlying quote usable six times of six, the selected call usable five times
of six (once 13.9% of mid wide, refused by the width rule), one contract, premium about $2,204. Asking for one strike
by name returned exactly that contract.

## Why SPY and the turn-of-month signal

The underlying signal must be justified on its own. Turn-of-month SPY is the only signal here with a registered PASS
(test A3 in `prereg_anomalies_2026-10-31.md`: 321 windows since publication, +0.258% a window net of 2 bp, lower
bound +0.011%, both halves positive). The megacap call substitute of the 12-02 plan was set aside: its 3%
in-the-money weekly calls were quoted 5.4% to 15.7% of mid wide at 10:35 ET, a one-day hold pays that twice against a
signal of about 0.1% a day, and that signal has no verdict. The SPY call about 2% in the money was 2.5% to 2.8% of mid
wide in five of six looks at 11:14 ET, about 8 bp of the underlying.

## The rules

| Part | Rule |
|---|---|
| Signal | Enter on the second-to-last session of a month, exit on the third session of the next month (the paper turn-of-month book's own window; a test pins the two calendars equal through 2027) |
| Decision time | The last five minutes before the regular close (15:55 to 15:59 ET; 12:55 to 12:59 on a half day), once a minute; the first usable quote acts, later minutes do nothing for that leg |
| Contract | Standard SPY call only: multiplier 100, 100 SPY deliverable, American, not non-standard, not mini |
| Expiration | The nearest listed expiration at least 7 calendar days after the planned exit session |
| Strike | The highest listed strike at or below 98% of the underlying mid. No fallback |
| Usable underlying quote | bid > 0, ask >= bid, at most 5 s old at receipt, width at most 0.1% of mid |
| Usable option quote | bid > 0, ask >= bid, at most 5 s old at receipt, width at most 5% of mid; ask size > 0 to enter, bid size > 0 to exit |
| Size | floor($100,000 / (100 x underlying ask)) contracts: the share count a stock book of the same capital holds in round lots. Premium above 5% of capital: not opened |
| Prices | Buy at the ask, sell at the bid. Fee $0.65 a contract a side (Schwab's advertised price; regulatory fees not included; not verified at a trade) |
| Management | No stop, no roll, no add, never exercised by us |
| Exit not possible | The contract stays held and is retried every later session. From 2 days before expiration the width and size rules are dropped (bid > 0 only). At the last minute of the expiration day, or any later session, it is booked at max(bid, 0); with no quote that is 0, the lower bound, and the record says so |
| Not opened | No usable quote in the five minutes, no listed expiration or strike, premium above the cap, or an earlier contract still held: stored with its reason, never dropped, never entered late |
| Delay | Each order stores the decision time, the request time, the receipt time and the quote time; the decision-to-receipt delay is a column |

## The comparison each event reports

Three rows from the same two snapshots: the option (ask in, bid out, fees), the same number of SPY shares (ask in, bid
out, no fee), and no trade. The option's return on premium is printed only with the words "leverage, not selection".
The book answers one question: does holding the window through a call cost more or less than holding the shares,
after the option's spread and time decay, for the same exposure. It does not ask whether turn-of-month works; A3 and
the stock book's forward record answer that.

## What it does not establish

It is simulated: priced at quotes, no order sent, no fill observed. One contract at the displayed ask or bid is
assumed available; the units of the displayed sizes are not verified. Schwab's terms for automated storage and
display of its quotes have not been read by us (their pages refuse automated reading). About 12 events a year: many
months pass before the comparison says anything. A quote older than 5 s or wider than 5% means no trade for that
session's leg, so some months will show "not opened"; those rows are part of the record.

## Where it lives

`sgt.options.chain` (strict parse of the chain; hostile bytes refused), `sgt.options.book` (its own ledger file,
`reports/options_book/book.db`: orders, executions, positions, marks, events), `sgt.options.tom_call` (the rules),
`sgt.options.book_report` (the file the site reads), `scripts/options_book.py` (`step`, `report`). Runner jobs:
`optionsbook` at 15:55 to 15:59 and 12:55 to 12:59 ET, `optionsbookreport` after the close. A file
`reports/options_book/OFF` stops every action. The Books page shows the contracts, orders, events and limitations
in its Options section.
