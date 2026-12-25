# IBKR paper venue: what was built offline, what IBKR's documentation fixes, what is not known (2026-12-25)

Status: code and offline tests only. No IBKR account exists, no gateway was ever contacted, no order was sent
anywhere. Every IBKR behaviour below that is not a quotation is an assumption until the venue confirms it.

## What IBKR's own documentation says (interactivebrokers.com/docs/tws-api, read 2026-12-25)

| Topic | Their words | Consequence for us |
|---|---|---|
| Sign-in | "the user must manually enter their username and password into a login window. For security reasons, a headless session of TWS or IBGW without a GUI is not supported." | The gateway cannot live on the cloud runner as it is. It runs on a machine with a screen (the Mac). |
| How long a sign-in lasts | With auto-restart it "can potentially run from Sunday to Sunday without re-authenticating. After the nightly server reset on Saturday night it will be necessary to again enter security credentials." | One owner sign-in a week, like Schwab's. A missed sign-in = the venue is unavailable, said as such. |
| One program per username | "It is not possible to login to multiple trading applications simultaneously with the same username." | Opening the phone app or the web portal with the same username can end the gateway's session. A second username is IBKR's own advice. |
| Whose orders a session sees | Orders "will always be bound to the client application (i.e. client Id) they were submitted from"; without the Master Client ID "only trades on the connected Client ID will be returning". | A restart under another client id did not see its own earlier order: fixed (see below). |
| How far back | "The IB Gateway is limited to only executions from the current trading day since midnight"; completed orders are "all orders for the given day". | An order from an earlier day cannot be looked up: a missing order is "not confirmed", never "absent". |
| Short sale | Error 404: "Shares for this order are not immediately available for short sale. The order will be held while we attempt to locate the shares." Error 426: "You are not able to enter short position with Cash Account". Action for most accounts: "only BUY or SELL". | A listed borrow is not a locate: the order can be accepted and then sit, held. A short is a SELL with no shares held. |
| Paper account | Available if the "regular trading account has been approved and funded"; it "relies on more simulated technologies ... certain behavior such as order execution may vary". Requirements: "A funded and opened IBKR Pro account". | The paper rehearsal needs the real account opened AND funded first. A paper fill is not evidence of a live fill. |

## Defects found in our existing adapter (`sgt/brokers/ibkr.py`, never exercised) and fixed

1. A refusal was not recognised. The installed library (ib_async 2.1.0, `wrapper.error`) marks a refused order
   `Cancelled` and logs the error code; the adapter only looked for `Inactive` / `ApiCancelled`. A refused order
   would have been recorded as a cancel. The existing test passed because its stand-in used a state the library
   does not produce on that path.
2. A refusal arrives after `placeOrder` has returned, so checking the order at once could not see it. The venue
   waits a bounded moment (2 s) for the first word and reports "no acknowledgement" otherwise.
3. The duplicate check looked only at this client id's orders: a restart under another client id would have sent
   the same order again. It now asks for every client's open orders.
4. Requests waited without limit (the library's default). A gateway that stops answering would have held the pass
   and its lock forever. Every request is now bounded and surfaces as "unavailable".

## What the venue (`sgt/pilot/ibkr_venue.py`) does

- Paper only: paper flag, a known paper port, the gateway itself must list the account, account id shaped like a
  paper id (this last one is an assumption; if wrong it refuses a real paper account, never admits a live one).
- A submit answer is never a fill and never terminal. Fills and closes are booked from a snapshot only. A fill
  without a readable whole quantity and price stays open; reconciliation against positions decides.
- Cancel answers "requested". The next snapshot says whether the cancel or a fill won.
- Short side OFF unless switched on in code. When on: refused locally without a stock-loan fact, with fewer shares
  listed than wanted, with the short-sale restriction state not known, under the restriction unless the limit is
  above a known bid, or when the account holds the symbol long. A cover never goes past flat. An order IBKR holds
  while it looks for shares is reported as held (not transmitted), stays visible and can be canceled.
- The long rehearsal uses it when the paper account id is stored on the machine (`ibkr_paper_account`); with none
  stored it stays in plan mode as before. Stored but no gateway answering = nothing sent, said in the state.

## Tested offline (stand-in follows the library's source), 27 tests + 2 at the script

Long: acknowledged, partial, filled; refused after the send; no acknowledgement; connection lost before the
acknowledgement (unknown, never sent twice); another client id's order; cancel / fill race; canceled after a
partial; unreadable numbers; order no longer visible; gateway not answering; positions. Short: each local refusal;
restriction; held for locate (404); account may not short (426); cover cap. Each of five deliberately broken
behaviours made a test fail.

## Not established by any of this

- That IBKR's paper environment behaves as the library source and documentation suggest (states, timing, codes).
- Whether paper simulates borrow at all: a paper short may fill where a live one would be held or refused.
- Live execution quality, real locate success on the high-fee names, real borrow cost at our size.
- The short rehearsal itself: only the venue's short rules exist. No job sends a short anywhere.

## Owner-side facts this adds (no action asked here)

The IBKR paper account requires the live account to be approved and funded. Funding is a separate decision and is
not requested by this note. Until then the IBKR venue stays in plan mode and Webull's test environment remains the
only venue where an order lifecycle can be observed (first attempt Monday 2026-12-28 after 09:30 ET).
