# Which book deserves capital and development effort (2026-12-18, owner brief #68)

Built from the existing ledgers and findings; no new study was run. Every book is its own simulated $100,000
(`sgt.ops.book.NAV0`); nothing below is a funded account and no two books are added into one. Figures were read on
the runner on 2026-12-18 between 10:30 and 11:00 ET (book values, registered ledgers and SPY closes, all through
the 2026-12-17 close). Samples are 5 to 33 sessions: none of them shows a book to be consistently
profitable, and the ranking says so where it matters.

## 1. Ranked recommendation

| Rank | Book | Recommendation | Reason in one line |
|---|---|---|---|
| 1 | Turn-of-month SPY (`tom`) | **Advance** to a small real-money pilot | the only book whose rule passed a registered test on data it had not seen, and the only one a cash account can trade as it is |
| 2 | Megacap long stock picks (`megacap_long`) | **Continue evaluating** | long-only stock, tradable in a cash account; flat since its start, positive at its current sizing over 15 sessions; registered read 2027-04-30 |
| 3 | Megacap model tests (`megacap_ext`, `megacap`) | **Continue evaluating** (research) | the best paper results, on a registered ledger that beat holding the same names; they hold shorts, so no linked account can trade them, and neither has a verdict |
| 4 | Alert fade (`fade`) | **Continue its registered review; no priority, no new development** | negative as traded (-4.84%); its review reads at 50 trades (28 so far) and gates nothing else |
| 5 | Megacap overlay (`megacap_overlay`) | **Continue to its registered read; no effort** | mostly market exposure: -3.82% with an 11% drawdown |
| 6 | Alert long book (`long`), scanner (`scan`) | **Retire** (the long book at its registered 30-trade review unless that review says keep; the scanner is already paused) | negative in every record, tests included; 4 winning days of 16 |
| - | 60/40, 60/40 with trend, dual momentum | yardsticks | comparison lines, not candidates |

Nothing is in "repair" as an engineering item today. One registered read had been missed and is recorded in section 6.

## 2. Every book on comparable terms

Since each book's own first session, through the 2026-12-17 close. Return and drawdown are on the book's $100,000;
"exposure" is the average gross position as a share of the book (and the average net for the long-and-short books);
"cost" is what the record charges.

| Book | Since | Sessions | Net result | Return | Max drawdown | Exposure | Cost in the record | SPY over the same dates |
|---|---|---|---|---|---|---|---|---|
| `tom` | 11-27 | 5 (one window) | +$1,390 | +1.39% | -0.03% | 100% for 4 sessions, then flat | 5 bp per change of weight | +1.49% inside the window |
| `megacap_long` | 11-16 | 23 | +$201 | +0.20% | -5.42% | gross 0.30 on average, up to 1.0 before 11-20 | 5 bp per change (about 0.39% of the book so far) | -4.67% |
| `megacap_ext` (15 names) | 11-10 | 27 | +$5,430 | +5.43% | -5.67% | gross 0.74, net +0.36 | 5 bp per change (about 1.15%) | -4.46% |
| `megacap` (6 names) | 11-02 | 33 | +$2,731 | +2.73% | -4.91% | gross 0.42, net +0.05 | 5 bp per change (about 0.97%) | -4.84% |
| `megacap_overlay` | 11-09 | 28 | -$3,823 | -3.82% | -11.16% | gross 0.83, long only | 5 bp per change | -4.46% |
| `fade` | 11-04 | 27 days with a trade (72 trades) | -$4,841 | -4.84% | -6.88% | 1.25% to 5% of the book per trade, intraday | round trip and an assumed 0.5% locate fee | -4.67% |
| `long` | 11-10 | 16 days with a trade (35 trades) | -$1,958 | -1.96% | -1.84% | 0.2% to 5% per trade, intraday | round trip | - |
| `scan` | 11-09 | 2 (5 trades) | -$19 | -0.02% | - | paused | - | - |
| 60/40 | 11-03 | 32 | -$2,584 | -2.58% | -6.08% | 100% | 5 bp per change | -4.67% |
| 60/40 with trend | 11-03 | 32 | -$2,643 | -2.64% | -6.04% | 100% | 5 bp per change | -4.67% |
| Dual momentum | 11-03 | 32 | -$6,245 | -6.25% | -9.68% | 100% | 5 bp per change | -4.67% |

The one window every book shares starts 2026-11-27 (the turn-of-month book's first session), 15 sessions to 12-17:

| Book | Net result | Return | Max drawdown |
|---|---|---|---|
| `megacap_ext` | +$6,500 | +6.57% | -1.05% |
| `megacap_long` | +$2,168 | +2.21% | -0.43% |
| `tom` (5 of the 15 sessions) | +$1,390 | +1.39% | -0.03% |
| `megacap_overlay` | +$945 | +0.99% | -5.52% |
| `fade` (13 days with a trade) | +$489 | +0.52% | -1.14% |
| 60/40 with trend | +$223 | +0.23% | -3.96% |
| 60/40 | +$6 | +0.01% | -3.44% |
| `long` (5 days with a trade) | -$29 | -0.03% | -0.03% |
| Dual momentum | -$456 | -0.48% | -6.78% |
| `megacap` | -$1,216 | -1.17% | -4.37% |
| SPY (close 11-25 to close 12-17) | - | +0.34% | - |

How reliable each record's execution assumptions are, from the existing findings:

| Book | What the record assumes | What is not established |
|---|---|---|
| `tom` | SPY bought and sold at the official close; 5 bp | nothing material: SPY's closing auction is the deepest market we touch. The real path would use limit orders in the last 15 minutes, which is a small, measurable difference |
| `megacap_long`, `megacap`, `megacap_ext` | a 15:50 ET decision filled at that day's official close; 5 bp | the live decision reads one exchange's minute bars while the test read the full tape (declared in the registration; how often it changes a call is not measured: `daily_books_three_checks_2026-12-01.md`); the short legs assume a borrow at no fee |
| `fade` | three records kept apart: live estimate, settled replay, execution model (MODELED is a label, not a fill) | borrow: none of the cohort shorts through 12-02 was shortable at the paper broker and no locate source exists; depth at the size; the session's prices come from a one-exchange feed |
| `long` | the live order replayed on the official bars | fills on thin names; negative regardless |

## 3. What made the headline while the fade lost

The nightly headline adds the trading books only (megacap long stock picks, turn-of-month, fade, alert longs,
scanner); the model tests and the yardsticks are shown and never added. Over the last eight sessions (12-08 to
12-17) the headline days were +302, +52, -405, +495, -772, -14, +849, +152: +$659 in all. By book: megacap long
stock picks about +$833, fade about -$148, alert longs -$25, turn-of-month $0 (flat since 12-03). The profitable
headline of December is therefore the megacap long stock picks, and before that the one turn-of-month window
(+$1,390, 11-27 to 12-03). The largest paper gain of the period, `megacap_ext` (+$5,430), is not in the headline at
all.

## 4. Strategy return, capital scale, market exposure, benchmarks

**Market.** SPY closed 754.35 on 11-03 and 719.14 on 12-17 (-4.67%), with a drawdown of 10.2% on closes in
between and a +3.3% day on 12-17. Anything long and fully invested lost money over the period; the three yardsticks
did (-2.6% to -6.2%).

**Turn-of-month.** Its +1.39% is SPY's own move over its four sessions (+1.49% close to close, less costs): by
design it is market exposure on chosen days. One window says nothing about whether the days were well chosen; the
registered test (321 windows, 2000 to 2026: +0.258% a window after 2 bp, lower bound +0.011%, both halves positive;
`prereg_anomalies_2026-10-31.md`) is the evidence, and the registration itself calls it "probably real, small".
Its amendment F1 adds that it "is not a reason to trade by itself" and reads the forward record at 24 windows (late
2028). Of the 321 test windows 139 lost; the worst lost 7.9%.

**Megacap long stock picks.** Long only, +0.20% since 11-16 while SPY lost 4.67% and holding the 21 names lost about
2.9% (weighted from the two ledgers' hold columns). That is not market exposure, and it is not yet
evidence: the first week ran at the old sizing (up to 100% of the book, -5.4% drawdown); at the sizing adopted on
11-20 (1/21 of the book per pick) the record is 15 sessions, +2.21%, on an average gross exposure near 0.3.

**Megacap model tests.** The deciding records are the registered ledgers, where every name weighs 1/N and a
decision made at one close is marked at the next (a row dated 12-16 is the result of the 12-17 session, so ledger
and book cover the same sessions). Six names: +9.12% over 33 sessions while holding the six made -5.32%. Fifteen
names: +2.22% over 27 sessions while holding them made -3.14%. The paper books are a different record of the same
decisions, with their own sizing (up to 25% of the book per call):

| Set | Registered ledger | Paper book | Average gross exposure, ledger / book | Reading |
|---|---|---|---|---|
| Fifteen names | +2.22% | +5.43% | 0.34 / 0.74 | the book ran about twice the ledger's exposure and made about 2.4 times its result: capital scale, not a better signal |
| Six names | +9.12% | +2.73% | 0.35 / 0.42 | the book made less than the ledger at slightly more exposure. Known parts of the gap: before 2026-11-09 the book filled the previous evening's decision a session late; it sat out the 11-30 session (after the half day of 11-27) where the ledger shows +1.02%; on 11-23 it booked +5.85% where the ledger shows +8.22% (not reconciled here); its larger size cost more on losing days (12-17: -4.00% against -3.28%) |

The six-name book lost $4,283 on 12-17 alone, short three names into a +3.3% market day. Net exposure was small on
average (+0.05 and +0.36), so the results are not a market bet, but a -3% to -4% session twice in a 33-session
record (11-20 and 12-17) is the measure of the risk. The per-session comparison was read on the runner on
2026-12-18 (`book_nav` against each ledger's `marks.csv`).

**Fade.** -4.84% at 1.25% to 5% of the book per trade. Scaling it up would scale a loss.

## 5. Carried positions and other known limits

| Item | Finding | State |
|---|---|---|
| Model books carried without a live decision | 2026-12-01: the monthly retrain was killed for memory, the 15-name decision was skipped, `megacap_ext` and `megacap_long` kept the calls of 11-30 through the close (about $59,000 long and $25,000 short; about $19,000 long) (`model_book_recovery_proposal_2026-12-02.md`) | next-open recovery adopted 12-02 and built (#250); the nightly report labels a carried day's return "not a model call" |
| Same check for 2026-12-17 | all three model books were backed by a valid live decision written at 15:50 ET | no carried position (read 12-18) |
| ETF books after a data halt | the signal evaluation is skipped, position management never is (owner decision 12-02) | built |
| One-exchange feed | stops seen 81 s and 3 min 39 s after the tape, qualifying shorts not entered (11-30); VBIO missed 12-17 | open: the owner's data decision |
| Borrow | no locate source; presence on a stock-loan list is not a locate | open: needs a margin account at a broker with a locate desk |
| Accounts | both linked Schwab accounts are cash accounts: no shorts; their option approval level is not given by the API | owner's account page |

## 6. A registered read that had not been recorded

`prereg_megacap_ext_forward_2026-11-09.md` decides the fifteen-name set at 300 symbol-days: CONTINUE as a forward
test if the cumulative portfolio net is above zero, otherwise STOP. The ledger reached 300 symbol-days with the
decisions of 2026-12-07 (marked at the 12-08 close) at a cumulative net of +1.14% (285 symbol-days: +1.13%; 315:
+1.22%). The registered answer is **CONTINUE**. No job recorded it; it is recorded here and in the registration on
2026-12-18, ten days late. The value is the one at the registered point, not today's (+2.22% at 405 symbol-days).

## 7. Why the first live candidate is the turn-of-month book, and what it is worth

| Question | Turn-of-month SPY | Megacap long stock picks | Megacap model tests | Fade |
|---|---|---|---|---|
| A registered test passed on unseen data | yes (A3) | no verdict before 2027-04-30; its registration says no real money on this test alone | no (backtests failed their bars) | passed once, reads about zero forward |
| Tradable in the linked accounts | yes: one long ETF position | yes: long stock | no: needs shorts | no: needs shorts and a locate |
| Execution risk | one liquid instrument, limit orders near the close | up to 21 names every day | the same plus borrow | thin names, halts, borrow |
| Order path in code | exists (`sgt.pilot.book_real`), never run | none | none | exists for shorts, never run |

What it earns is small and should be read as such. The test's mean is +0.258% a window, about twelve windows a
year: on the pilot design's $2,000 that is about $5 a window; on $10,000 about $26. A real-money pilot of this book
buys one thing: a verified live order path (submission, fills, reconciliation against the broker) at a risk of a
few sessions of SPY's movement on a small amount. The case for more capital rests on its forward record (24
windows, late 2028) and on the megacap tests reaching their reads, not on the pilot's own result.

## 8. What this does not establish

- No book is shown to be consistently profitable: the longest record is 33 sessions.
- The megacap results are paper fills at the close with free borrow assumed; nothing was sent to a broker.
- The ranking orders candidates for effort and for a first small pilot. It approves no capital, no size change and
  no change to any registered criterion.
