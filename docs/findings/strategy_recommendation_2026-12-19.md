# The profit objective: what the evidence supports, and where development effort should go (2026-12-19)

Owner brief #69, item 4: "Separate the execution pilot from the profit objective ... give a concrete development
recommendation among the existing strategies and options candidate. Use comparable capital, costs, exposure, sample
periods, and evidence quality. Distinguish the best observed paper performance from the strongest supported
strategy. If no candidate currently supports profitable live deployment, state that directly and identify the
specific bounded work that could change the decision. Do not compensate with greater size, leverage, or a
less-refusing model."

No new study was run for this note. Figures come from `book_ranking_2026-12-18.md` (ledgers through the 2026-12-17
close), the Books page of 2026-12-18 21:31 ET (book values through the 12-18 close) and the registrations named in
each row. Every book is its own simulated $100,000; nothing here is a funded account.

## 1. The answer

**No candidate currently supports profitable live deployment.** Each one fails a different condition:

| Candidate | Why it does not support live deployment for profit today |
|---|---|
| Turn-of-month SPY | Supported, and too small to matter: see section 2. It is an execution pilot. |
| Megacap long stock picks | No verdict. Its registration: "No real money on this test alone (PLAYBOOK section 7: proven on unseen data and tradeable at a broker)". Decision point 2027-04-30. |
| Megacap model tests (six and fifteen names, long and short) | No verdict (reads 2027-04-30 and 2027-10-29); they hold shorts and both linked Schwab accounts are cash accounts; fills, borrow and the one-exchange decision feed are assumptions. |
| Alert fade (shorts) | Negative as traded (-4.82% through 12-18); no borrow source; its registered review is at 28 of 50 trades and its forward record at 242 of 300 alerts. |
| Alert long book, scanner | Negative in every record, tests included. Retire candidates. |
| Turn-of-month SPY call (the options book) | No observation yet (first registered event 2026-12-30). The share test is not evidence for the call: section 4. |

Two labels the brief asks to keep apart:

- **Strongest supported strategy: turn-of-month SPY.** The only rule that passed a registered test on data it had not
  seen (A3: 321 windows, +0.258% a window after 2 bp, lower bound +0.011%, both halves positive).
- **Best observed paper performance: the megacap model family.** Six names: registered ledger +9.12% over 33 sessions
  while holding the six made -5.32% (through 12-17). Fifteen names: +2.22% over 27 sessions against -3.14%. These are
  33 and 27 sessions, with no registered verdict, and the six-name paper book then lost 4.00% on 12-17 and 1.52% on
  12-18 (short MSFT, NVDA and META into rising sessions; now 5.47% below its peak). Best observed is not supported.

## 2. The candidates on comparable terms

Capital: each on its own simulated $100,000. "Exposure" is the average gross position as a share of the book.
"Evidence" is graded by what kind of record it is, not by how good the number looks.

| Candidate | Evidence (kind, length) | Result on $100,000 | Exposure | Costs in the record | What is not established |
|---|---|---|---|---|---|
| Turn-of-month SPY | registered test passed on unseen data (321 windows, 2000-2026); forward: 1 window | test: +0.258% a window, about 12 windows a year = about +3.1% a year = about $3,100; at the test's lower bound (+0.011% a window) about $130 a year. Forward window: +$1,390 | 100% for about 4 sessions a month (about 19% of sessions), else flat | 2 bp in the test, 5 bp in the book | nothing material about fills (SPY at the close). 139 of 321 windows lost; worst window -7.9%; worst three in a row -15.5% |
| Megacap long stock picks (21 names, long only) | forward paper since 2026-11-16 (24 sessions); motivation only: the model's 2018-2026 out-of-sample long calls (+0.23% a call, n 4,724; long only +6.4% a year, drawdown -6%), already-seen data | book +$175 (+0.18%) through 12-18, drawdown -5.42% (first week at the old sizing); at the sizing of 11-20: 15 sessions, +2.21% (through 12-17) | about 0.30 since 11-20 | 5 bp per change of weight (about 0.39% of the book so far) | a 15:50 ET decision filled at the official close; decision made from one exchange's minute bars where the test used the full tape; no order has ever been sent for it |
| Megacap model test, six names (long and short) | forward paper, 34 sessions; registered ledger decides | ledger +9.12% (33 sessions, through 12-17); paper book +$1,165 (+1.17%) through 12-18 | ledger 0.35, book 0.42 | 5 bp per change | as above, plus a borrow at no fee, plus an account that can short |
| Megacap model test, fifteen names | forward paper, 28 sessions; registered 300 symbol-day read: CONTINUE (+1.14%) | ledger +2.22% (27 sessions, through 12-17); paper book +$4,642 (+4.64%) through 12-18 at about twice the ledger's exposure | ledger 0.34, book 0.74 | 5 bp per change | as above |
| Alert fade | registered test passed once; forward reads about zero; as traded negative | -$4,820 (-4.82%), 77 settled trades | 1.25% to 5% of the book per trade, intraday | round trip and an assumed 0.5% locate fee | borrow (none of the cohort shorts through 12-02 was shortable at the paper broker); depth; a one-exchange session feed |
| Alert long book | no positive test | -$1,958 (-1.96%), 35 trades | 0.16% to 5% per trade | round trip | - |
| Turn-of-month SPY call | none: 0 events | - | one contract per 100 shares the book could hold; premium about 3% of the notional | bought at the ask, sold at the bid, $0.65 a contract a side (advertised) | everything: section 4 |
| Yardsticks: 60/40, 60/40 with trend, dual momentum | - | -$1,673 / -$1,771 / -$6,304 through 12-18 | 100% | 5 bp per change | comparison lines |

The sample periods are not the same length and cannot be made so: the books started on different days. The one
window all books share (2026-11-27 to 12-17, 15 sessions) is in `book_ranking_2026-12-18.md` section 2; it ranks the
fifteen-name test first (+6.57%) and the long picks second (+2.21%). Fifteen sessions decide nothing.

## 3. Why the $2,000 SPY pilot is an execution pilot and not the profit answer

At the pilot's $2,000 the test's mean is about $5 a window, about $62 a year before costs, and about $45 a year in the
activation request's own estimate after the limit-order allowance; at the lower bound it is about $3 a year. No size
within the pilot's limits changes that reading, and the registration's own amendment (F1) says the test "is not a
reason to trade by itself", with a forward read at 24 windows (late 2028).

What the pilot buys is different: the first observed order at Schwab, fills against the limit rule, reconciliation
against a real account that also holds other positions, and the weekly sign-in in real operation. Those are needed by
whichever strategy is traded later. That is the whole case for it, and the activation request says so.

Making the turn-of-month book larger would scale a small, supported effect together with a worst window of -7.9%. That
is a capital decision about a small edge, not a way to meet a profit objective, and it is not proposed here.

## 4. The options candidate: what the share test does and does not say about the call

The turn-of-month test was run on SPY shares. It is not evidence that a call earns after option costs. Three costs sit
between the two, and only one has been measured, once:

| Cost | Status |
|---|---|
| Bid-ask spread, paid in full over a round trip (buy at the ask, sell at the bid) | measured once, 2026-12-18 11:14 ET, six reads of the contract the rule selects (SPY 711 call, 21 days to expiry, underlying about 725.65): 21.46 / 22.04, a width of 2.5% to 2.8% of the option's mid = about $58 a contract = about 0.08% of the $72,565 of shares the contract stands for. One of the six reads was 13.9% wide and was refused by the rule. Not measured at 15:55 ET, the minute the rule acts |
| Time value: about $7.40 of the $22.04 ask was not intrinsic value (about 1.0% of the underlying), and it shrinks every day the contract is held | not measured. Whether the shrinkage is repaid by movement is the question the book answers |
| Fees: $0.65 a contract a side (advertised); regulatory fees not included | assumption |

Against that, the share test's mean move is 0.258% of the underlying a window: about $187 on the shares one contract
stands for, of which a call with a delta below one captures less. The measured spread alone is roughly a third of
that. This arithmetic is an illustration from one day's quotes, not a result; it says only that the call is not a
free way to hold the same effect with less capital, and that a positive share test can coexist with a losing call.
The options book exists to measure this, at the registered events only. Nothing about it is a profit claim.

## 5. Recommendation: where development effort goes

**Develop the megacap long stock picks toward a decision, by closing the second half of its own condition:
"tradeable at a broker".**

Why this one:
- It is the only candidate with more than a token expected return that the linked accounts can trade as they are
  (long stock, no borrow, no margin). The turn-of-month book is supported and small; the long-and-short tests need an
  account type the owner does not have and assumptions (borrow) nobody has verified.
- It belongs to the family with the best observed forward results, and it is the long-only projection its own
  registration chose in advance.
- Its registration sets two conditions for real money. "Proven on unseen data" is a calendar matter: the read is
  2027-04-30 (stop at -5% before then) and nothing may hurry it. "Tradeable at a broker" is engineering and can be
  finished before that date. Today it is not started: no order has been sent for this book anywhere, its record
  assumes a fill at the official close after a 15:50 ET decision, and its decision reads a one-exchange feed.

The bounded work (no cost; no registered criterion, sizing or outcome touched; estimated 2 to 3 working days):
1. An order path for the book's daily basket at a broker PAPER venue, in a paper account of its own: the 15:50 ET
   decision sent as closing orders, reconciled against the venue, with the existing pilot ledger and limits.
2. A venue record kept beside the registered ledger, never in place of it: for each session, the decision, the order,
   the venue's fill and the official close the ledger assumed. It answers one question the ledger cannot: how far the
   assumed close is from an order a broker actually took. Reported as execution evidence only; the registered read
   stays the ledger's.
3. At the 2027-04-30 read, the request (if the verdict is CONTINUE) arrives with its execution record already made,
   and one decision is asked.

What would change the recommendation: the ledger reaching its -5% stop; the venue record showing that the close cannot
be had near the assumed price for a 21-name basket; or the fifteen-name or six-name read failing in a way that
reflects on the shared models.

What is not recommended: more size on the turn-of-month book; a margin account now for the long-and-short tests
(there is no verdict to trade); any change to the fade before its registered reads; trading the call before it has
events; an AI model in any decision path.

## 6. What this note does not establish

- No book is shown to be profitable. The longest forward record is 34 sessions.
- The megacap figures are paper results at an assumed close with an assumed 5 bp; the six-name book's two-day loss of
  12-17 and 12-18 is inside the record quoted above only for the book value, not for the ledger (ledger through 12-17).
- The recommendation orders effort. It approves no capital, no account change, no size and no registered criterion.
