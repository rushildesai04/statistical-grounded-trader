# Activation request: turn-of-month SPY, real money, at Schwab (2026-12-18)

> Superseded 2026-12-19 by `activation_request_2026-12-19.md` (owner brief #69: labelled a small execution
> pilot; tested and observed kept apart; first checks after authorization listed). Kept unchanged below as history.

Owner brief #68, item 4. One request. Nothing in it is switched on: real-money order submission stays disabled until
the owner says so. The ranking behind the choice is `book_ranking_2026-12-18.md`.

## The decision asked for

Run the turn-of-month SPY strategy with real money at Schwab, at most $2,000, starting with the window that opens on
Wednesday 2026-12-30 and closes on Wednesday 2027-01-06, for three windows, then review.

| Item | Proposed |
|---|---|
| Broker | Charles Schwab, one of the two linked accounts (both are type CASH; the strategy is long only and needs no margin). Which account is the owner's choice |
| Strategy | Turn-of-month SPY: buy on the second-to-last session of a month, sell on the third session of the next month. The real orders follow the paper book's own schedule |
| Instruments | SPY. IEF once, for the one-share test below. The code refuses any other symbol |
| Capital | $2,000 at most in the strategy (2 SPY shares at about $726, about $1,450). The account needs that much settled cash; on 2026-12-18 neither account showed $1,500 available for trading |
| Order behavior | Entry: a text on the entry morning (about 10:00 ET) asks for "OK <code>"; no reply by three minutes before the close means no entry. Approved shares go out in the last 15 minutes before the close as a day limit order 0.2% through the last trade. Exit: the same order type, sent without asking. An unfilled order expires at the close; the next session's run sends the difference again (an entry would then need a new OK) |
| Exposure limits | $2,000 in the strategy, $2,000 an order, $10,000 across everything the real path could ever hold. An entry limit more than 2% from the last trade is refused |
| Loss limit | $200 lost on actual fills (closed results) stops new entries for the strategy; one text says so; exits continue |
| Stops that already exist | PAUSE (no entries), FLATTEN (closes only what this path bought, then stops entries), a mismatch between our record and Schwab's positions seen twice stops entries and texts |
| Duration | Three windows (exits about 2027-01-06, 2027-02-03, 2027-03-03), then a review of real fills against the paper book before any change of size |

## Why this strategy first

| Book | Evidence | Why not first |
|---|---|---|
| Turn-of-month SPY | Registered test A3 PASS: 321 windows since publication, +0.258% a window net of 2 bp, lower bound +0.011%, both halves positive. Forward: one window, +1.39% (decides nothing) | chosen |
| Megacap 15 names, long and short | Best paper result of the comparable window (+5.43%, 27 sessions), late registered read CONTINUE | Needs short sales (both accounts are cash accounts), 15 instruments, no registered verdict yet |
| Megacap long stock picks | Registered read 2027-04-30; the registration itself says no real money on that test alone | Not decided |
| Alert shorts (fade) | Registered review at 28 of 50; lost in the comparable window | Needs margin, borrow and a verdict; reviewed on its own rules |

What it is worth: about $3.70 a window on 2 shares, about $45 a year, before a commission Schwab advertises as $0 for
online ETF orders (not verified at a trade). It is small on purpose. The point of the first activation is a real execution record on the one
strategy that has passed its registered test: real fills against the paper book's assumed close, the real order
lifecycle at Schwab, and the weekly sign-in in practice. Size is a later decision that the three-window review
informs.

A window can lose, and 139 of the 321 test windows did. The worst lost 7.9% (ending 2002-08-05, about $115 at this
size), the fifth percentile is -3.4%, five windows lost more than 5%, and the worst three in a row sum to -15.5%
(about $225). The $200 loss limit is therefore reached by a run about as bad as the worst on record, not by an
ordinary losing window. (Computed 2026-12-18 with the registered test's own function and data file; its 321
windows and +0.258% mean reproduce.)

## Evidence against this request

The registration that passed A3 also limits it. Its own text calls the effect "probably real, small", notes that the
lower bound clears zero narrowly, and that the repository's many other trials are not covered by the correction.
Its amendment F1 (2026-10-31) says A3 "is not a reason to trade by itself" and registers a forward paper record read
at 24 windows (late 2028), with KEEP meaning a timing overlay for new money. One forward window exists. This request
does not change that read, and real fills are not part of that record. The owner's pilot design of 2026-11-05 already
included turn-of-month at a $2,000 sub-cap; this request activates that leg alone. If the purpose were profit, this
would not be worth doing: at this size the expected gain is smaller than one bad fill. The purpose is the first real
execution record, on the least complicated strategy that has any registered support.

## What has been verified, and what has not

| Part of the path | State on 2026-12-18 |
|---|---|
| Order lifecycle with the same code (`sgt.pilot.executor.Pilot` and its ledger) against a broker's paper venue | Exercised: eight cases at the Alpaca paper venue, 11:19 ET, 8 of 8 passed, ended flat. Accepted buy acknowledged and filled, position and reconcile correct; working order canceled and its budget released; broker reject recorded with no position; our own refusal before the broker; restart sends no second order; duplicate submit returns the same order; sell to flat; with the stop flag set an entry is refused and an exit still fills |
| From the paper book's schedule to orders (`sgt.pilot.book_real`: target shares, the approval, the close window, the loss limit) | Tests against a simulated broker only. The rehearsal pass that would run it at a venue is not run: the one paper account also carries the monthly 60/40 paper record, and a position held there for days would change that record's rebalance plan. The script refuses such an account; the pass needs a paper account of its own |
| Partial fills | Tests against a simulated broker (cumulative reports applied once, over-fill refused, replay does nothing). A paper venue cannot produce a partial fill |
| Never-acknowledged order after a crash | Tests only (budget stays held until the broker answers) |
| Schwab account reads | Exercised read-only on the runner: account list, positions, balances, order list all answer. Both accounts CASH, not restricted to closing orders |
| Schwab order submission, acknowledgment, fill, cancel | Never exercised. Schwab has no test venue. The order body follows Schwab's published format and tests, and has not been accepted by Schwab once |
| Sign-in for orders | Not present. The existing Schwab link is read-only by construction and the order path cannot read it. The order path needs its own sign-in (step 3 below), repeated weekly |
| Turn-of-month alone | `SGT_PILOT_STRATEGIES=tom`: without it the real path would also ask to enter the 60/40 book |

Paper-venue fills show order handling. They say nothing about real fills, queue position or liquidity.
The check itself traded on that shared paper account: two round trips of one SPY share within eleven seconds, net
-$0.08, flat at the end.

## Sequence once approved

| Step | Who | What |
|---|---|---|
| 1 | Owner | Say which account (for example "the one with no positions") and put at least $2,000 of settled cash in it, on Schwab's site |
| 2 | Lead | Set the account's last four digits as a runner secret, read from Schwab's own account list, never printed |
| 3 | Owner | On the Mac: `python scripts/schwab_auth.py --push-fly` (browser sign-in, about two minutes; weekly; the runner texts a reminder once under 36 hours remain) |
| 4 | Lead | `scripts/schwab_check.py`: read-only, confirms the account, cash and type through the order path's own sign-in |
| 5 | Lead | Set `SGT_PILOT_STRATEGIES=tom` and `SGT_PILOT_SCHWAB=1` on the runner (a restart: outside market hours, no alert trade open) |
| 6 | Lead | During a session: `scripts/schwab_smoke.py --real-money`: buys and sells ONE share of IEF (about $95) through the full path. This is the first real order and the first check of Schwab's order format. If it does not pass, the switch goes back to off and the report says why |
| 7 | Owner | 2026-12-30 about 10:00 ET: reply "OK <code>" to the entry text. The order goes out from 15:45 ET |
| 8 | Lead | After each real order: Schwab's record against ours, fill against the paper book's close, in the night report |

Steps 2, 4, 5, 6 and 8 need nothing more from the owner. Until step 5 nothing can send a real order.

## What stops it

The loss limit, PAUSE or FLATTEN by text, a position mismatch, an order whose outcome Schwab does not confirm (its
budget stays held and a text says so), a lapsed sign-in (no orders; an open position then needs the Schwab app or a
new sign-in to close), or setting `SGT_PILOT_SCHWAB` back to off.

## The other owner items (the whole list)

| Item | Needed for | Cost |
|---|---|---|
| The activation above | real orders | up to $2,000 of capital at risk; $0 advertised commission |
| Schwab read-only link sign-in, due Saturday 2026-12-19 18:12 ET | option chain for the options book, Schwab quotes | none; the weekly routine |
| AI model study, paid step | choosing a model by measured decision quality | estimated $2 to $6, ceiling $25; plus a local model runtime installed in its own folder on the Mac. Commentary stays off either way |
