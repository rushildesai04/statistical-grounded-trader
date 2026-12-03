# Model books: closing unintended exposure found after the close (adopted 2026-12-02)

Date: 2026-12-02. Status: ADOPTED by the owner on 2026-12-02 (evening) for the three simulated daily model books:
option B, close at the next open. Implemented as written below, with two differences stated under "As built".
Real-account use is a separate decision and nothing here touches a broker.

## As built

| Rule | Built |
|---|---|
| 1 Scope | `megacap`, `megacap_ext`, `megacap_long` only. The overlay yardstick keeps its registered behaviour |
| 2 Trigger | 09:20 ET and a retry at 09:24 ET (`job modelrecover`), also at a restart; a book for which `unbacked(previous session)` is not empty |
| 3, 4 Action | no valid decision: everything the book holds goes at the open. Valid decision not applied (or held against it): only what it does not renew; renewed holdings stay at their size; a new call is not opened |
| State first | the plan is built from the book's current state (latest mark plus every scheduled order), so an exit the 15:50 last resort already wrote is not written again and a renewed holding is never closed; a book not marked through the previous session is not touched (reported, failed job) |
| 5 Accounting | a holding closed at the open earns previous close to open and nothing after; 5 bp on its turnover at the open, the close's turnover separately; every other holding is marked close to close exactly as before. The day's return keeps the "carried: not a model call" label, with the names closed at the open |
| 6 Once | one action per book and session (checked in the same transaction as the insert); an order is written only between 09:15 and 09:28 ET, judged at the moment of the write. A run that wrote the exits and died before its record: the next run completes the record from the exits in the book and writes nothing. A run from 09:28 on that finds a book not handled records it as NOT recovered once (text, failed job), also after the closing run |
| Opening price | the opening-auction print of the stock's listing exchange (the print that exchange marks as its official open), read from the vendor's auction records of the consolidated tape, put on the closes' adjustment basis; the raw print, its time, size and exchange are kept in the audit log. NOT the daily bar's "open": checked on six names over 11-30 to 12-02, the bar's open differed from the auction print by up to 31 bp (JPM 11-30) and 59 bp (LLY 12-02, whose auction printed at 09:32:36). No substitute price is ever used. If the records cannot be READ, the book's settlement stops and tries again the next night. If they are read and hold NO listing-exchange print for a name (1 of 24 name-days checked: NVDA 12-01), that name is not closed at the open: it is carried through the session and closed at that session's close, which is what happened to every such holding before this rule; the order, the night's problems and the recovery line say so |
| Separate record | `recovery:<book>:<session>`: what was held, closed, kept, not opened, the dollars carried overnight, and the fill assumption; the nightly report prints the opening prints and what the carried dollars made, on their own line |
| 7 Switch and text | every use is texted once per session (not only the first) |

Two differences from the proposal text:

1. Rule 6 said an order is never dated to a session whose open passed "more than the job's window ago". Built
   stricter: nothing is written from 09:28 ET, because an opening print was not available to an order entered after
   the exchanges' market-on-open cutoff. A run after that names the book as NOT recovered (text, failed job) and the
   book holds its calls until the 15:50 run.
2. Rule 7 said "off by default behind a flag the owner sets". The owner's adoption is that switch: recovery is ON,
   and a flag named `model_recovery_off` (any value) returns the books to report-only.

What the fill assumes, and is recorded with every use: a market-on-open order entered before the cutoff received the
listing exchange's opening-auction print; auction imbalance and size are not modelled; not a broker fill; not
measured by us. The auction can print minutes after 09:30 (LLY above): the holding carries that move too.

## The problem

A daily model call is held from one close to the next and is not a position unless that day's live 15:50 decision
renews it (owner, 2026-11-16). Inside the last ten minutes of the session the book steps enforce that. After the
close they cannot: the paper book fills only at a session's close (`sgt.ops.book.settle`), and an order dated to a
session that has closed would be filled at that close in the evening mark, which is a retrospective order. So a book
that reaches 16:00 with calls nobody renewed holds them until the next closing run, 24 hours later.

That is unintended exposure, not a managed position. On 2026-12-01 it was, on paper:

| Book | Held after the 12-01 close with no live decision | Dollars (weight x book value) |
|---|---|---|
| megacap 15 (`megacap_ext`) | AMD long 9%, JPM long 25%, LLY long 25%, WMT short 25% | about $59,000 long, $25,000 short |
| megacap long calls (`megacap_long`) | AMD, JPM, LLY, MSFT long 4.8% each | about $19,000 long |

Both were carried through the whole 12-02 session, gap and day, with no decision behind them.

## What existed before adoption (inside the live slot this is unchanged)

| Case | Inside the live slot | After the close |
|---|---|---|
| No valid decision | the book closes what it holds at the close (existing rule) | report only |
| Valid decision, book step fails | retried every 15 s; at the end the calls the decision does not renew are closed, renewed ones kept at their size, new ones not opened; never marked done; texted | report only |
| Step never ran (job killed) | a restart inside the slot runs the steps | report only |

## Options for the part after the close

| | A. Report only (today) | B. Close at the next open | C. Close at 09:35 on a one-minute price |
|---|---|---|---|
| Exposure carried | overnight gap and the full next session | overnight gap only | overnight gap and five minutes |
| New code | none | a second fill time in the book ledger; a 09:20 ET job; a two-leg mark for that session | B plus one-minute prices in the mark |
| What is assumed | nothing | that the official opening print was a price the book could have had (a market-on-open order must be entered before the exchange cutoff; megacap opening auctions are deep; not measured by us) | that a market order at 09:35 gets the 09:35 price; spread not modelled |
| Risk of the change | none | `settle` is the accounting of every book: a second fill time touches all of it | larger |
| Registered records | untouched | untouched: the forward-test ledgers read the decision files, never the book | untouched |

## The rule as proposed (B), kept for the record

1. Scope: the three daily model books only (`sgt.ops.model_books.BOOKS`).
2. Trigger: at 09:20 ET on a session, a book for which `unbacked(previous session)` is not empty.
3. Action when there was no valid decision: every holding of that book goes to zero at that session's official open.
4. Action when a valid decision existed and was not applied: the holdings it does not renew go to zero at the open;
   renewed holdings stay; a call it made that the book does not hold is NOT opened (entering at the next open is a
   different trade from the registered close-to-close call, and would be a position booked late).
5. Accounting: the session is marked in two legs, previous close to open on the old holdings and open to close on the
   new ones; 5 bp on the turnover, as at any fill. The return of the first leg stays labelled "carried: not a model
   call" in both reports.
6. One action per book and session; a restart repeats nothing; an order is never dated to a session whose open has
   passed more than the job's window ago.
7. Off by default behind a flag the owner sets; the first real use is texted.

What the rule cannot do: the overnight gap is taken in full. It also cannot be validated on history in any useful
number: two events on record (11-13, 12-01).

## Decisions this needs from the owner

| # | Decision | Recommendation |
|---|---|---|
| 1 | Adopt a next-open close for unbacked model-book holdings (B), keep report-only (A), or C | B |
| 2 | Accept the official opening print as the paper fill for it, labelled as an assumption | yes |
| 3 | For a valid decision that was not applied: close only what it does not renew (rule 4), or close everything | rule 4 |

Owner (2026-12-02): adopt next-open recovery for the simulated books and implement this proposal. Decision 1 = B.
Decisions 2 and 3 were not answered one by one; they are built as recommended here (opening print as a labelled
assumption; rule 4) and either changes on the owner's word.
