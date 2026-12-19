# Activation request: a small execution pilot (turn-of-month SPY, at most $2,000, at Schwab)

Date: 2026-12-19. Owner brief #69, item 5. This replaces `activation_request_2026-12-18.md` (kept as history).
**Nothing here is switched on. No live order is authorized.** Real-money order submission stays disabled until the
owner decides. This is the one activation request; there is no second one behind it.

> **Amendment, 2026-12-19 evening (owner brief #70).** This request is an optional execution experiment. It is
> not needed for any preparation: the read-only first-order check (`schwab_smoke.py --check`) has been run without
> it, and the order preview is now a separate call the owner can allow by name with no funding. It is not a
> demonstrated income strategy. The owner-action list at the end is replaced by `access_list_2026-12-19.md`.

## What this is, and what it is not

It is an **execution pilot**: the first real orders this system would ever send, on the simplest strategy that has
passed a registered test, at a size chosen so that a mistake is cheap. It is **not** the answer to the profitability
goal. Its expected gain is about $3.70 a window, about $45 a year, on about $1,450 of shares: smaller than one bad
fill. The registration that supports the strategy says in its own amendment that the passed test "is not a reason to
trade by itself", and its forward read is at 1 of 24 windows. The profit question is answered separately in
`strategy_recommendation_2026-12-19.md`: today no candidate supports profitable live deployment.

## The decision asked for

| Item | Exactly |
|---|---|
| Broker and account | Charles Schwab. The linked account that holds no positions (both linked accounts are type CASH; the Books page lists each by its ending digits). The owner confirms the account by its ending digits when approving; the code then selects it by a stored value that is never printed |
| Strategy | Turn-of-month SPY, as the paper book schedules it: buy on the second-to-last session of a month, sell on the third session of the next month. Long only |
| Instruments | SPY. IEF for one share, once, in the one-share check below. The code refuses every other symbol |
| Capital | At most $2,000 in the strategy: 2 SPY shares, about $1,450 at the 12-18 price. The account must hold that much cash available for trading. At the read-only check of 2026-12-18 11:06 ET neither account showed $1,500 available, so the pilot cannot start until the owner has put the cash there |
| Order behavior, entry | On the entry morning (about 10:00 ET) a text asks for "OK <code>". No reply by three minutes before the close means no entry. Approved shares go out in the last 15 minutes of the session as a day limit order priced 0.2% above the last trade, rounded to a cent. An entry limit more than 2% from the last trade is refused |
| Order behavior, exit | The same order type (day limit, 0.2% below the last trade), sent without asking. An order that does not fill expires at the close; the next session's run sends the remaining difference (an entry then needs a new OK) |
| Exposure limits | $2,000 in the strategy; $2,000 an order; $10,000 across everything the real path could ever hold; never a short sale; never more shares sold than this path itself bought |
| Loss limit | $200 lost on closed real fills stops new entries for the strategy and sends one text. Exits continue. This is a trigger on realized results, not a cap on what a gap can cost |
| Duration and default end | Three windows (exits about 2027-01-06, 2027-02-03, 2027-03-03). After the third exit the switch goes back to off by default and a review is written. Continuing, or any change of size, is a new owner decision |

## What is expected to be learned

| Question | How it is answered | Why it cannot be answered without real orders |
|---|---|---|
| Does Schwab accept this system's order body, and what does its real order record look like? | The preview call, then one share of IEF bought and sold, then the first SPY order; each raw record compared field by field with the stand-in our tests use | Schwab has no practice environment; its specification is behind the developer-portal sign-in; both accounts have had no order in 59 days, so no real order record has ever been read |
| Do closing-window limit orders fill, fully, and at what price against the paper book's assumed close? | Six orders (three entries, three exits): fill or expiry, shares filled, fill price minus the session's official close, in basis points | A paper venue's fills show order handling, never real fills, queue position or liquidity |
| Does the record stay reconciled? | After each order: our ledger against Schwab's positions and order record | Same |
| What does running it cost in attention? | Counted: sign-ins, OK replies, any manual step | Only practice shows it |

What it will **not** show: whether the strategy earns. The effect being relied on is about a quarter of a percent a
window; an ordinary bad window in the test lost 3.4% (fifth percentile) and the worst lost 7.9%. Three windows
cannot separate that effect from zero, in either direction, and will not be read as if they could.

## What would stop the pilot

| Trigger | Effect |
|---|---|
| The preview is refused by Schwab, or the one-share round trip does not pass | Switch back to off before any SPY order; the report says exactly what Schwab answered |
| Any order sent that this request does not describe (other symbol, more shares, outside the closing window, a short sale) | Switch off at once; one instance is enough |
| Our record and Schwab's positions disagree twice in a row | Entries stop automatically, a text is sent, exits continue (existing behavior) |
| An order whose outcome Schwab does not confirm | Its budget stays held, a text says so, nothing is re-sent on a guess (existing behavior) |
| $200 of realized loss | Entries stop automatically (existing behavior) |
| The owner texts PAUSE or FLATTEN, or the switch is set to off | Immediate (existing behavior). FLATTEN closes only what this path bought |
| A lapsed weekly sign-in | No orders can be sent; an open position then needs the Schwab app or a new sign-in to close |
| Third exit done | Default end; review |

Proposed reading rule for the review, fixed now: if the entry and exit fills together cost more than 10 basis points
a window against the paper book's close, averaged over the three windows, the review says the order design does not
support a larger size (the whole expected gain is about 26 basis points a window). Fewer than six completed orders
is reported as "incomplete", not as a result.

## What has been done, by kind of evidence

| Part of the path | Observed | Tested offline only | Never exercised |
|---|---|---|---|
| Schwab account reads (accounts, balances, positions, order list) | Yes: read-only, on the runner, daily | | |
| Order handling by the pilot's own code at a broker's paper venue (Alpaca): accept, fill, cancel, reject, our own refusal, restart, duplicate, sell to flat, stop flag | Yes: 8 of 8 cases, 2026-12-18 11:19 ET | | |
| The same cases through the Schwab adapter | | Yes: 22 tests against our own stand-in for Schwab's interface | At Schwab |
| Full strategy cycle (approval, closing-window entry, partial then full fill, hold, exit to flat, restart, expiry, loss stop, pause) | | Yes: 11 tests, real adapter and real pilot code against the stand-in | At any venue |
| Partial fills | | Yes | Not observed anywhere: the paper venue fills partially at random about one order in ten, and none occurred in eight |
| The owner's own shares in the same account are never sold | | Yes | |
| Schwab order submission, acknowledgment, fill, cancel | | | Never. Order body and status names come from third-party descriptions |
| Sign-in for orders | | | Not present: the existing Schwab link is read-only by construction; the order path needs its own sign-in |
| Multi-day rehearsal of the schedule-to-order path at a paper venue | | | Not run: it needs a paper account of its own (owner item 3 below). The shared paper account is no longer used for any rehearsal; the two SPY round trips of 12-18 left no order and no position there, read back 2026-12-19 11:34 ET |

Detail: `schwab_execution_verification_2026-12-19.md` (each assumption, one by one) and
`pilot_rehearsal_record_2026-12-18.md` (the rehearsal receipt and the shared-account read-back).

## Checks that can run only after authorization, in order

| Step | Who | What | Real money |
|---|---|---|---|
| 1 | Owner | Confirm the account by its ending digits; put at least $2,000 of cash in it on Schwab's site | Owner's own transfer |
| 2 | Lead | Store the account's last four digits as a runner secret, taken from Schwab's own account list, never printed | none |
| 3 | Owner | On the Mac: `python scripts/schwab_auth.py --push-fly` (browser sign-in, about two minutes; weekly; the runner texts a reminder under 36 hours) | none |
| 4 | Lead | `scripts/schwab_check.py`: read-only, through the order path's own sign-in: account resolved, type, cash sufficient | none |
| 5 | Lead | Set `SGT_PILOT_STRATEGIES=tom` and `SGT_PILOT_SCHWAB=1` on the runner (a restart: outside market hours, no alert trade open) | none yet |
| 6 | Lead | `scripts/schwab_smoke.py --preview` (may already have run: it can be allowed on its own, see the amendment at the top): Schwab checks the first order body; that it places nothing is an assumption until its answer is seen. "Not offered" is a possible answer and is reported as such | none |
| 7 | Lead | During a session: `scripts/schwab_smoke.py --real-money`: buys and sells ONE share of IEF (about $95). The first real order. Its raw record is compared with the stand-in. If it does not pass, the switch goes back to off | about $95 for seconds |
| 8 | Owner | Entry morning, about 10:00 ET: reply "OK <code>". The order goes out from 15:45 ET | up to about $1,450 |
| 9 | Lead | After each real order: Schwab's record against ours, fill against the paper book's close, in the night report | |

Earliest window: entry Wednesday 2026-12-30, if steps 1 to 7 are done by then; otherwise the pilot starts with the
next window (entry about 2027-01-28) and still runs three. Until step 5 nothing can send a real order.

## The one owner-action list

| # | Item | Needed for | Cost / commitment |
|---|---|---|---|
| 1 | The activation decision above (yes / no / changes) | the execution pilot | up to $2,000 of capital at risk; commission advertised as $0 for online ETF orders, verified only at the first order |
| 2 | Schwab read-only sign-in, due Saturday 2026-12-19 18:12 ET (weekly) | broker holdings on the site, the options book's quotes | none |
| 3 | Open a second Alpaca paper account and store its key pair on the Mac (never in chat) | an isolated multi-day rehearsal of the schedule-to-order path | none: the venue's page says paper accounts are free and can be created from the dashboard |
| 4 | Optional: export the Trader API specification from Schwab's developer portal | closing the "third-party only" items before any order | none |
| 5 | AI model study, paid step | choosing a model by measured decision quality | estimated $2 to $6, ceiling $25; priced separately; commentary stays off either way |

Items 2 to 5 do not depend on item 1, and item 1 does not depend on them.
