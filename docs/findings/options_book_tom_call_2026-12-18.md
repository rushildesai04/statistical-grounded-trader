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

## Operational verification, 2026-12-19 (owner brief #69)

The rules above are unchanged. What changed is how much of the path is shown to work before the first registered
event on 2026-12-30, and what each event reports. Four kinds of statement are kept apart:

| Kind | State on 2026-12-19 |
|---|---|
| Deployed | The book, its two jobs and its Books-page section (release v171, 2026-12-18). The changes of this section are in the branch that follows and are "deployed" only once the running release is verified by hash |
| Demonstrated with synthetic events | 22 of 22 lifecycle scenarios pass (`python scripts/options_book.py scenarios`; also run by the test suite). Synthetic option-chain answers in Schwab's own shape, the real parse / rule / ledger / report code |
| Demonstrated on live broker quotes | Nothing yet. A machinery drill is the first: see below |
| Economic evidence | None. Zero events. The first registered entry is Wednesday 2026-12-30, 15:55 to 15:59 ET; its exit is 2027-01-06 |

### The scenario suite

| Area | What is shown |
|---|---|
| Contract selection | Nearest expiration at least 7 days after the planned exit; highest strike at or below 98% of the underlying mid; chosen before any outcome |
| Non-standard contracts | Mini, adjusted, wrong multiplier, wrong root, non-standard deliverable, non-American exercise: each refused and counted |
| Session timing | Nothing before 15:55 ET; the first usable minute acts and later minutes do nothing; a half day uses 12:55 to 12:59; an ordinary session does nothing |
| Quote freshness and size | A quote older than 5 s is refused with its reason and retried the next minute; ask size 0 refuses an entry, bid size 0 refuses an exit; an option wider than 5% of its mid is refused |
| Multiplier and sizing | 100 shares a contract; whole contracts only, floor(capital / (100 x underlying ask)); a premium above 5% of capital is not opened |
| Entry | Priced at the ask plus $0.65 a contract; the report says "priced", never "filled" |
| Management | A daily mark at the bid; a session with no usable quote carries the last bid and flags it stale |
| Exit | Priced at the bid; an exit with no usable bid stays open and is retried; from 2 days before expiration the width and size rules drop and the position is forced out at the bid |
| Expiry | A contract past its expiration with no quote is booked at 0 (the lower bound) and frees the book |
| Restart | The same minute twice leaves one order, one execution, one position; a write that fails part-way rolls back whole (order, execution, position and event are one transaction since this date); a new process continues a held position |
| Missing data | A failing fetch, an empty chain, a missing underlying quote and a vanished held contract are each recorded with a reason; nothing crashes; an entry due while an earlier contract is still held is stored "not opened" once |

### The machinery drill

`python scripts/options_book.py drill-start --entry <session> --exit <session>` runs the SAME step, ledger and
report code on a synthetic entry / exit pair, against live quotes from the read-only Schwab link, on its own ledger
(`reports/options_book/drill/`). Everything it writes is labelled "machinery drill: synthetic event dates, live
quotes; not a strategy event and not performance". Its rows cannot reach the book's ledger, totals or comparison
(two files; a test pins that the book ignores a drill plan). Runner job `optionsdrill`: the book's own minutes plus
one run after the close; it starts nothing unless a drill is unfinished. A drill's dates are chosen by us, so its
result says nothing about the turn-of-month effect: it shows whether live chains pass the quote rules at 15:55 ET,
whether a contract is selected, and what the spread costs on that day.

### What each event now reports

| Figure | Definition |
|---|---|
| Premium capital | premium paid + entry fee: what the option position can lose |
| Underlying exposure | contracts x 100 x the underlying ask at entry: what the position moves like |
| Return on premium, return on exposure | the same P&L over each of the two |
| Entry spread, exit spread | (ask - mid) and (mid - bid) at the two snapshots, in dollars: the measured cost of crossing |
| Fees | $0.65 a contract a side (advertised; not verified at a trade; regulatory fees not included) |
| Broker delta at entry | the chain's own figure, shown as the vendor's number; no rule uses it |
| Same-notional shares | the same snapshots, no fee. It matches the exposure, not the capital at risk: the shares risk the full notional, the option risks its premium and fees. The report says so beside the comparison |

The claim stays exact: the turn-of-month test was run on SPY shares. It is not evidence that the call earns after
option spreads, time decay and fees. This book exists to measure that, at about 12 events a year.

### Monitoring of the next observations

For every entry and exit session of the last 14 days the report gives one of three answers: verified (the record the
session should have left is in the ledger, including a "not opened" with its reason), problem (no record, or a
record without a reason), incomplete (the session has not closed). A problem, an unreadable report, or a report not
rewritten after the close is named in the nightly report's "needs you" block (`sgt.options.monitor`), for the book
and, while one runs, for the drill. No person has to open the site for a missed session to be noticed.

Module map after this date: `sgt.options.calendar` (the window and the event calendar), `drill`, `scenarios`,
`monitor`; `scripts/options_book.py` gains `scenarios`, `drill-start`, `drill-step`.
