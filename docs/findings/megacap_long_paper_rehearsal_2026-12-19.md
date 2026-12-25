# Megacap long stock picks at a broker paper venue: the execution rehearsal (2026-12-19)

Owner brief #70, item 1. Code: `src/sgt/pilot/long_paper.py`, `src/sgt/pilot/long_paper_report.py`,
`scripts/long_paper.py`. Jobs: `longpaper`, `longpaperstate`.

## Status, by kind of evidence

| Kind | State |
|---|---|
| Built and tested against our own stand-in for the paper broker | Done: order sizing from the book's weights, every recorded stage, partial fill, reject, unknown outcome, restart, reconciliation stop, next-open exits, plan mode |
| Running on the runner | After the next deploy, in **plan mode**: intended orders are recorded each session, nothing is sent |
| Orders at the paper venue | **None yet.** Needs a paper account of the rehearsal's own (one owner step, below) |
| Economic evidence | None. A paper venue's simulated fill is order handling and a quote-time price, not a real fill |

## Which strategy this is

The registered standalone long-only test: `docs/findings/prereg_megacap_long_forward_2026-11-13.md`, simulated book
`megacap_long` (the +1 calls of both forward sets, 21 names, 1/N of the book each since 2026-11-20, flat at the -5%
stop, flat when a session has no live decision). It is not a mixed long-and-short book with the shorts removed. If
the simulated book ever showed a short weight, the rehearsal refuses the whole pass and says so.

The rehearsal decides nothing and changes nothing in the registration, the deciding ledger or the simulated book. It
reads the weights the book's own orders give, after the book's 15:50 ET step has recorded what it did, and sends the
same weights as orders. The book never reads anything from the rehearsal.

## What is recorded

| Record | Where | When |
|---|---|---|
| Intended order: symbol, side, shares, the book's weight, decision mark, limit | `lp_orders`, status `intended` | Before anything is sent |
| Broker acknowledgment: broker order id, the broker's status word, time | same row | On the broker's answer |
| Fills: cumulative shares and average price; partial fills kept as they are | same row + `lp_positions` | Each later pass |
| Terminal state: filled / canceled / rejected / expired, with the reason | same row | When the broker says so |
| Cost: paper fill against the book's close print, in basis points, dollar-weighted; beside the book's assumed 5 bp | state file, `compare` | After the book settles the session |
| Reconciled positions: this ledger's shares must equal the broker's in every symbol it ever traded | `lp_recon` | Every pass |
| Differences from the simulated book: orders not filled, orders awaiting the book's settlement, value path against the book's | state file, `compare` | Nightly |

A reconciliation difference seen twice stops new entries (exits continue) and is named in the nightly report. An
order whose outcome is unknown is looked up at the broker and never sent again.

## Differences from the simulated book that exist by design

| Simulated book | Rehearsal | Why |
|---|---|---|
| Fills at the official close | Marketable day limit, 0.2% through the last trade, sent 15:52 to 15:57 ET | A market-on-close order must be entered before the 15:50 decision exists |
| Fractions of the book | Whole shares on the rehearsal's own value (starts at $100,000) | A broker order is in shares |
| Weights held constant every day | A renewed call keeps its shares; resized only when off by 10% of its leg | A daily resize would be orders the book never pays for |
| Every order fills | One order per symbol and session; an unfilled order is recorded, not chased | The fill is the thing being observed |
| Exit at the opening print (recovery rule) | Marketable limit one minute after the open | Same reason |

These are conventions of the execution layer. The comparison measures their cost; none is a decision rule.

## The one owner step (about five minutes)

1. In the Alpaca dashboard, open a second paper account and generate its API key pair. Alpaca creates paper accounts
   only there; no program can do it.
2. On the Mac, in the repository: `.venv/bin/python scripts/long_paper.py keys`
   Two hidden prompts (key id, secret). Nothing is echoed, logged or passed on a command line.

The command then does the rest by itself: tries the pair against the paper host only, checks the account is active,
checks it is **not** the account the 60/40 paper record uses (the two key pairs must answer with different account
ids; if they are the same account, nothing is stored), stores the pair in the keychain, and stages it for the runner
without a restart. The next deploy applies it. From the first session after that, orders go to that account; the
plan-mode record stays in its own file and is never mixed with venue orders.

The same account also serves the turn-of-month rehearsal (it trades SPY and IEF only; this one never does).

## What is not established

- Nothing has been sent to the paper venue by this code; every venue behaviour in the tests is our stand-in's.
- The paper venue fills at its own simulated prices with no queue, no depth and no fees. A cost measured there is a
  lower bound on attention, not an estimate of real slippage.
- Whether a marketable limit in the last eight minutes fills in all 21 names every session is what the first weeks
  will show.

## Initialization and the comparison's starting point (2026-12-22, owner brief #72)

First production pass, Mon 2026-12-21, plan mode: one intended order, buy 13 UNH. The book wrote no order that day; it
already held UNH from an earlier session. The rehearsal starts flat, so the order **caught up to an existing target
holding. It was not a new signal of that session.**

| Rule | Definition |
|---|---|
| Strategy order | The book wrote its own order for that symbol on that session. Only these are compared with the book's print |
| Catch-up order | No book order for that symbol on that session: initialization, or a resize of drifted shares. Counted apart, never compared, never "awaiting settlement" |
| Common starting point | The close of the rehearsal's first session. Both returns run from that close |
| The first session itself | In neither return. The book held its positions all day, the rehearsal only from minutes before the close. No earlier fill is invented for the rehearsal |

The kind is derived from the book's own order record, so it also labels orders recorded before this rule. When the
rehearsal moves from plan mode to its own paper account, that ledger starts flat again: its first orders are catch-up
orders and its first session is the new starting point.

## Venues (added 2026-12-25, owner direction)

The owner chose IBKR as the venue for shorts and longs, with the longs switchable between IBKR and Webull. The
rehearsal now has one setting for it (`src/sgt/pilot/venues.py`):

| Venue | State on 2026-12-25 |
|---|---|
| `ibkr_paper` (default) | Named only. No account and no venue class yet, so the rehearsal stays in plan mode: nothing is sent. IBKR's retail API access needs a logged-in gateway; where that runs is an open decision. |
| `webull_paper` | Venue class built on Webull's test environment (`src/sgt/pilot/webull_venue.py`): simulated cash account, plain long limit orders only. Not yet exercised with an order: the test host refuses orders outside trading hours and 12-25 is a holiday, so its answer shapes are unverified and every read is strict (an answer it does not understand is never a fill, never "absent", never an empty account). |
| `alpaca_paper` | As before (needs the dedicated paper account, parked). |

`python scripts/long_paper.py venue` shows the venue in force; `python scripts/long_paper.py venue webull_paper`
switches. A switch is refused while the venue being left still holds shares or an open order. Each venue has its own
ledger file, so records are never mixed. The Webull keys are stored on the Mac only: Webull's own FAQ says not to
store them on hosted services, so the Webull venue runs where those keys are until the owner decides otherwise.
