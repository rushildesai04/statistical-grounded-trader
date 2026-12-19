# Execution rehearsal at the Alpaca paper venue: the record of 2026-12-18 and its effect on the shared account

Written 2026-12-19 (owner brief #69: "Confirm the two SPY round trips left no residual position or order and did not
contaminate the 60/40 record. Preserve the rehearsal history. Arrange an isolated rehearsal where supported; do not
repeat trades in a shared account merely to demonstrate progress."). Nothing here is a real-money order and nothing
here is evidence about Charles Schwab's order handling.

## 1. What ran

One lifecycle check, `scripts/pilot_paper.py check`, from the Mac on Fri 2026-12-18 at 11:19 ET (16:19 UTC), with the
real pilot's own code (`sgt.pilot.executor.Pilot`, `sgt.pilot.ledger`) against Alpaca's PAPER endpoint (host guarded
to `paper-api.alpaca.markets`). Its own ledger file; 1 share of SPY per order.

| Case | Result | What the receipt says |
|---|---|---|
| accepted buy, filled | pass | acknowledged, filled 1 SPY @ 725.35, ledger position 1, reconcile clean |
| non-marketable limit, cancelled | pass | working then cancelled; budget released (strategy exposure 1437 -> 725) |
| broker reject | pass | the broker rejected a sub-penny limit; ledger row `rejected`, no new position |
| own refusal | pass | refused before the broker (nothing sent): QQQ is not on the long allow-list |
| restart recovery | pass | a new process placed no second order (1 at the broker); sync kept the position at 1 |
| duplicate submit | pass | the same client order id returned the same broker order; 1 order at the broker |
| close flat | pass | sold 1 SPY; ledger flat; the account's SPY back to its starting 78 |
| kill flag | pass | entry refused, exit filled, flat |

Receipt files (kept, local): `.claude/work/real/pilot_check/reports/pilot_paper/check_20261218T161952.json`,
`check.db`, `check_run.log`. This table is the repository's copy of that receipt.

## 2. What it left in the account (read back Sat 2026-12-19 11:34 ET, GET requests only)

| Question | Answer | Source |
|---|---|---|
| Open orders | 0 | `GET /v2/orders?status=open` |
| Positions | SPY 78, IEF 431: the 60/40 paper record's own holdings, the same SPY quantity as before the check | `GET /v2/positions` |
| Orders the check created | 5 at the venue, all with the `pilot:tom:` client id prefix: 2 buys filled, 2 sells filled, 1 buy cancelled unfilled. (The sub-penny order was rejected at submission and is not in the list; the allow-list refusal never left the process.) | `GET /v2/orders?status=all&after=2026-12-18` |
| Net shares from those orders | 0 | sum of filled quantities by side |
| Net cash from those orders | **-$0.08** (bought at 725.35 and 725.26, sold at 725.30 and 725.23) | sum of filled quantity x price by side |
| Orders with the 60/40 record's prefix (`rebal-`) since 12-01 | none | same list |
| Account blocked / trading blocked | no / no | `GET /v2/account` |

## 3. Did it contaminate the 60/40 paper record?

- The 60/40 **yardstick book on the site** (`etf:B_6040`) is computed from prices in the ops database. It does not
  read the Alpaca paper account. It is unaffected.
- The **monthly paper rebalance in that Alpaca account** (`scripts/rebalance_passive.py`) plans from the account's SPY,
  IEF and cash, and recognises its own orders by the client id prefix `rebal-YYYYMM-`. Its positions are unchanged and
  none of the check's orders carries that prefix, so its once-a-month guard is unaffected. Its cash is **$0.08 lower**
  than it would have been. That is the whole effect: the next plan (first five sessions of January) starts from $0.08
  less cash on an account of about $100,000. It is not zero and it is not removed: the five orders stay in the
  account's history, and this note is the record of why they are there.
- Two day trades of 1 SPY were made in that account on 12-18. The account is not flagged or blocked.

## 4. What changes (2026-12-19)

- **No further order is sent in the shared account.** `pilot_paper.py check` and `pilot_paper.py run` now refuse
  unless the rehearsal has a paper account of its own (key pair `alpaca_pilot_key_id` / `alpaca_pilot_secret_key`).
  `pilot_paper.py state` stays (read only) and its file says which account it read.
- **Isolated rehearsal is supported by the venue.** Alpaca's paper-trading page, section "Reset Your Paper Trading
  Account": "We've updated the dashboard to allow you to create and delete paper accounts, rather than resetting
  them."; the step: "click the paper account number in the upper left corner of the dashboard and select "Open New
  Paper Account.""; "Don't forget to generate new API keys for any newly created account."; the page's opening line:
  "Free and available to all Alpaca users." The page states no limit on the number of accounts (a forum post says
  three; not verified). Opening the account and creating its keys is an account action: it is on the owner list, once.
- With that account: the lifecycle check once in a regular session, then the multi-day rehearsal pass of the whole
  turn-of-month flow (entry, hold, exit), scheduled on the runner.

## 5. Tested versus observed (order handling)

| Behaviour | Status | Where |
|---|---|---|
| Accept, fill, cancel, broker reject, own refusal, restart, duplicate, close, kill flag | **observed once at the Alpaca paper venue** (section 1) | receipt above |
| Partial fills | **tested only** (simulated broker). The paper venue's page: "When orders are eligible to be filled, they will receive partial fills for a random size 10% of the time." None occurred in the eight cases and one cannot be produced there on demand | `tests/pilot/test_executor.py` |
| The whole strategy flow (entry session, approval, order, hold, exit session) | **tested only**; not observed at any venue. Observation needs the rehearsal's own paper account | `tests/pilot/test_book_real.py` |
| Anything at Charles Schwab's order endpoint | **not observed**. Alpaca's paper venue says nothing about Schwab's order semantics | see the Schwab verification note of 2026-12-19 |

What the paper venue does not model, from its own page ("paper trading does not account for:"): "Market impact of
your orders", "Information leakage of your orders", "Price slippage due to latency", "Order queue position (for
non-marketable limit orders)", "Price improvement received", "Regulatory fees", "Dividends".
