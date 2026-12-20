# Schwab order path: what is confirmed, what is only documented, what only the first order can show

Date: 2026-12-19 (owner brief #69, item 3). Scope: the real-money order path `sgt.brokers.schwab.SchwabBroker` +
`sgt.pilot` that the small execution pilot would use. No order has ever been sent to Schwab by this system and none
is authorized. This note replaces the unresolved `[VERIFY]` list in the adapter header with a status per assumption.

## Answer

The Schwab order path is **tested offline and not observed**. Reading the account works and is confirmed on the
owner's own link. Everything about placing, filling and cancelling an order rests on third-party descriptions of the
Trader API plus offline tests against a stand-in we wrote ourselves; the stand-in encodes the adapter's own
assumptions, so those tests show that our code is consistent with itself, not that Schwab behaves that way. Schwab
offers no practice environment and its official specification sits behind the developer-portal sign-in, which was
not read. The remaining unknowns can be closed only by the official specification (owner export, optional) or by the
first real order (after activation).

## Three evidence classes, kept apart

| Class | Meaning | Where it comes from |
|---|---|---|
| CONFIRMED (read-only) | Seen in Schwab's own answer on the owner's link | Runner probe of 2026-12-18 11:06 ET (`.claude/work/real/trd68_1106.txt`: field names and counts only, no amounts), the twice-daily `brokerlink` job |
| ASSUMPTION (third-party description) | Stated by independent client libraries, not by Schwab's specification. An assumption pending venue confirmation, not a verified fact | `schwab-py` documentation and `schwab-sdk` 0.4.1 source, read 2026-12-19. A lead, not a source of record |
| ASSUMPTION (stand-in tested) | Our code run against our own stand-in for the Trader API: shows our code agrees with itself, not that Schwab behaves so | `tests/brokers/test_schwab_lifecycle.py` (22 tests), `tests/pilot/test_schwab_strategy_lifecycle.py` (11 tests) |
| OPEN | Knowable only from the official specification or the first real order | Listed in the last section |

## Assumption by assumption

| # | Assumption in the code | Status | Evidence |
|---|---|---|---|
| 1 | Base host and `/trader/v1` paths for account numbers, account, orders list, user preference | CONFIRMED | Each answered HTTP 200 on 2026-12-18 |
| 2 | Account-numbers call returns a list of `{accountNumber, hashValue}`; other calls use the hash | CONFIRMED | 2 entries, exactly those two keys |
| 3 | Account call with positions returns `securitiesAccount` with `type`, `currentBalances`, `positions` | CONFIRMED | Both accounts answered; type `CASH` on both |
| 4 | `currentBalances` has `cashBalance`, `cashAvailableForTrading` | CONFIRMED | Present on both accounts |
| 5 | `currentBalances` has `buyingPower` and `equity` | **WRONG for these accounts** | Absent on both CASH accounts; `liquidationValue` is present. Code effect: `account_state` reports buying power 0.0, which no pilot code reads (searched); `account_flags` falls back to `liquidationValue`. Tested: `test_account_state_cash_account_no_buying_power_no_equity` |
| 6 | Position fields `instrument.symbol`, `instrument.assetType`, `longQuantity`, `shortQuantity`, `averagePrice`, `marketValue`, `settledLongQuantity` | CONFIRMED | Key list read on the account that holds positions; asset type seen: `EQUITY` only |
| 7 | Day-trade fields `roundTrips`, `isDayTrader`, `isClosingOnlyRestricted` | CONFIRMED | Present on both accounts |
| 8 | Orders list accepts `fromEnteredTime` / `toEnteredTime` in the adapter's time format | CONFIRMED (format), 59 days accepted | HTTP 200 over a 59-day window on each account. The upper bound (third party: one year for one account) is not tested; the adapter's own limit stays 60 days |
| 9 | Shape of one order (`orderId`, `status`, `filledQuantity`, `remainingQuantity`, `enteredTime`, `orderLegCollection`, `orderActivityCollection[].executionLegs[]` with `legId`, `price`, `quantity`, `time`) | ASSUMPTION pending venue confirmation (third-party description; no real order record ever read) | Both accounts returned 0 orders in 59 days, so no real order record has ever been read |
| 10 | Sign-in: token address, refresh grant, 30-minute access token, 7-day single-use refresh token | CONFIRMED in operation | The runner has refreshed and read with it daily since 2026-12-12; the weekly sign-in lapses on schedule |
| 11 | A new order is a POST that answers 201 with the order id in the `Location` header | ASSUMPTION pending venue confirmation (third-party description; our stand-in only agrees with our own code) | Never exercised at Schwab |
| 12 | Order body: `orderType`, `session`, `duration`, `price`, `orderStrategyType: SINGLE`, one leg with `instruction`, `quantity`, `instrument{symbol, assetType}` | ASSUMPTION pending venue confirmation (third-party description; our stand-in only agrees with our own code) | Never accepted by Schwab. The preview step below tests exactly this without an order |
| 13 | Cancel is a DELETE on the order; a filled order cannot be cancelled | ASSUMPTION pending venue confirmation (third-party description; our stand-in only agrees with our own code) | The response code for "already filled" is our assumption (400) |
| 14 | Status names | ASSUMPTION pending venue confirmation (third-party description; our stand-in only agrees with our own code) | 21 names listed by third parties; all 21 now mapped explicitly, five final (`FILLED`, `CANCELED`, `REJECTED`, `EXPIRED`, `REPLACED`); a name never seen keeps the order open and is read again (`test_an_unlisted_status_keeps_the_order_open_never_final`). `PARTIALLY_FILLED` in our map is not in the third-party list: harmless, kept |
| 15 | Duration names `DAY`, `GOOD_TILL_CANCEL`, `IMMEDIATE_OR_CANCEL` | ASSUMPTION pending venue confirmation (third-party description) | The pilot sends `DAY` only |
| 16 | Schwab has no caller-chosen order key, so a repeated POST can duplicate an order | ASSUMPTION pending venue confirmation (third party: "no client-controllable idempotency key"; stand-in tested) | Our own order ledger prevents a second POST; after a timeout the adapter looks for the order before sending again (`test_post_timeout_order_landed_adopts_no_resubmit`, `..._nothing_landed_single_resubmit`, `test_post_5xx_then_absent_resubmits_once`) |
| 17 | An order-preview call exists that checks an order without placing it | ASSUMPTION pending venue confirmation (third-party description only) | Added as `SchwabBroker.preview` + `scripts/schwab_smoke.py --preview`; "not offered" is handled as a valid answer |

## What the offline tests establish (about our code; every Schwab behaviour in them is an assumption pending venue confirmation)

All run the real adapter and the real pilot code against `tests/brokers/schwab_fake.py`.

| Behaviour | Result in the stand-in |
|---|---|
| Accept, refuse at send, refuse after acceptance, fill, expire, cancel, cancel that loses to a fill | Each ends in the right state in both ledgers |
| Partial fills | Each execution is applied once; quantities add up; the average price is the weighted one |
| Send that times out | Order found and adopted, or sent once more only when confidently absent; never two orders |
| Stale sign-in token | One refresh, one retry |
| Full turn-of-month cycle | Owner approval required, limit entry in the closing window, partial then full fill, hold, exit to flat with no approval, reconciliation clean |
| Restart between send and fill | No second order; the position follows the broker's record |
| Entry that expires unfilled | Budget released; a new approval is asked the next session |
| Pause flag and the $200 loss stop | New entries blocked; exits still go out |
| Owner's own shares in the same account | The pilot's ledger limits an exit to the pilot's own quantity, so it cannot sell the owner's shares; reconciliation tolerates other holdings. The adapter alone would not protect them (it caps a sale at the account's total): the protection is the pilot ledger |

Partial fills and the full strategy cycle are therefore **tested, not observed**, at Schwab. At the Alpaca paper
venue eight order-handling cases were observed on 2026-12-18 (see `pilot_rehearsal_record_2026-12-18.md`); that
venue fills partially at random and none occurred. Neither result establishes Schwab's order semantics.

## Account capability (read-only, 2026-12-18)

| Fact | Reading |
|---|---|
| Accounts on the link | Two, both type CASH (no margin: no short sale is possible, and none is proposed) |
| Day-trade flags | Not flagged, not restricted to closing orders, 0 round trips on both |
| Orders in the last 59 days | None on either account |
| Holdings | One account holds none; the other holds the owner's own positions (shown on the private site only) |
| Cash available for trading | Below $1,500 on both accounts at that reading. The $2,000 execution pilot cannot start until the chosen account holds the cash; moving money is the owner's action and is not requested here beyond the one activation decision |
| Options approval level | Not read: no field for it was seen in these answers. Real option orders are not part of the equity pilot |
| Which account the pilot uses | Chosen by the stored value `schwab_account_last4` (never logged). Recommendation: the account with no holdings, so the pilot's shares are the only shares there |

## What only the official specification or the first real order can show (OPEN)

1. Whether Schwab accepts our exact order body (items 11–12). First check after activation, in this order:
   `scripts/schwab_smoke.py --preview` (effect unverified: behind activation, see the 2026-12-19 correction), then `scripts/schwab_smoke.py --real-money`
   (one share of IEF, about $95, bought and sold).
2. The real order record: field names, the status sequence an order passes through, the execution-leg fields our
   fill accounting reads (item 9). The first order's raw record is compared with the stand-in, field by field.
3. Whether a cash account accepts a buy against unsettled sale proceeds, and how it reports that. The pilot's own
   cycle (one buy, a sale four sessions later, the next buy a month later) does not depend on it.
4. Request limits, and the real behaviour of a cancel that races a fill (item 13).
5. Real partial fills, queue position and price improvement: no offline test or paper venue shows these.

The optional owner action that would close items 9 and 11–15 before any order: export the Trader API specification
from the developer portal (it is behind the owner's sign-in; it was not accessed).

## Amendment, 2026-12-19 evening (owner brief #70): wording, and preparation that no longer waits for activation

Wording. Every row that rested on a third-party description or on our own stand-in is now labelled "ASSUMPTION
pending venue confirmation". Only rows seen in Schwab's own answers are CONFIRMED.

The first-order preparation is now three steps, separated by what each can do at Schwab:

| Step | What it sends | Can it create an order? | Needs |
|---|---|---|---|
| `schwab_smoke.py --check` | Builds the 1-share IEF order body locally; GET requests only (quote, account type, cash yes / no, order count). It runs through the connection layer's client, which refuses anything but a GET | No, by construction | Nothing beyond the weekly read-only sign-in. No funding, no chosen account, no activation |
| `schwab_smoke.py --preview` | One POST of that body to the order-preview address | By its third-party description no; this is an ASSUMPTION pending venue confirmation (no official text held, never called) | CORRECTED 2026-12-19 (owner brief #71): the activation decision, like an order. Its effect is unverified, so it is treated as able to create an order and the script refuses it while the activation switch is off |
| `schwab_smoke.py --real-money` | A 1-share buy, then a sell | **Yes. This is the only step that creates an order** | The activation decision and a funded account |

Read-only check run on the runner, 2026-12-19 18:03 ET (GET only; `.claude/work/real/chk70_1803.txt`, yes / no and
counts, no amounts):

| Finding | Status |
|---|---|
| Schwab's quote service lists IEF and SPY as `EQUITY` (sub-type `ETF`), real-time, status Normal | CONFIRMED: the order body's `assetType: EQUITY` matches Schwab's own listing |
| Both linked accounts: type `CASH`, not closing-only, 0 orders in 59 days | CONFIRMED (unchanged from 12-18) |
| The linked account with no positions holds neither IEF nor SPY | CONFIRMED: the pilot's shares could not be confused with an existing holding there |
| Available cash covers one IEF share (about $95) | No, on either account. Relevant only to the order step; the check does not need it |

## Correction, 2026-12-19 night (owner brief #71): the preview call

An earlier version of this note and of the access list said the preview POST "needs no funding and no order
authorization". That was wrong to state: the call is an undocumented POST of an order body and its effect at Schwab
is unverified.

| Question | What is held | Source grade |
|---|---|---|
| Exact endpoint | `POST /trader/v1/accounts/{account hash}/previewOrder` | Third-party client libraries only |
| Documented purpose | "Preview an order without placing it"; returns projected fees, buying-power effect, alerts or rejects | Third-party client libraries only |
| Effects (order created, buying power held, record in the order list) | Not known | No authoritative text held |
| Schwab's own specification | Not read. Two public searches on 2026-12-19 returned third-party libraries only; the specification sits behind the developer portal's sign-in | Open |

Until Schwab's own text is read, the call is treated as able to create an order: `schwab_smoke.py --preview` refuses
to run while the activation switch is off and never turns that switch on itself. It is off the owner's access list.
The GET-only `--check` is unchanged and independent of it.
