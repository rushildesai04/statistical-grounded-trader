# Model books: closing unintended exposure found after the close (proposal, not implemented)

Date: 2026-12-02. Status: PROPOSAL for the owner. Nothing in this file is running. Until a rule is approved the
behaviour is report-only: the 16:05 ET check texts the book, its holdings and the dollars once, and the nightly report
repeats it in its "needs you" block.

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

## What exists now (after this change)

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

## Recommendation: B, with these exact rules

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

Effort for B: about one day with tests (an additive column for the fill time, the two-leg mark, the job, a replay
test that every existing book's history is reproduced to the cent). Not started.
