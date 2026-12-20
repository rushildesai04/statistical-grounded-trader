# The one access list (2026-12-19, owner brief #70)

Everything that needs the owner, in one place, with the step already prepared. Nothing below is needed for the work
that is running now: the paper rehearsal records intended orders in plan mode, the options drill and the 12-30
options event are scheduled on the runner, and the read-only Schwab preparation has been run.

This replaces the owner-action list at the end of `activation_request_2026-12-19.md`. That request stays an
**optional execution experiment**: it is not a precondition for any item here and it is not an income strategy.

| # | What only the owner can do | Exact prepared step | What it turns on | If it is not done |
|---|---|---|---|---|
| 1 | Schwab weekly sign-in (lapsed Sat 2026-12-19 18:12 ET) | On the Mac: `.venv/bin/python scripts/schwab_auth.py --push-fly`, sign in in the browser (about two minutes) | The options drill's live quotes (first needed Mon 12-21 15:55 ET), broker holdings on the site, the read-only Schwab check | The drill's entry is recorded as "no quote" and named in the night report; the holdings section says "not refreshed" |
| 2 | Create one Alpaca paper account for the rehearsals | Alpaca dashboard: open a second paper account, generate its key pair. Then on the Mac: `.venv/bin/python scripts/long_paper.py keys` (two hidden prompts). The command verifies it is a different account from the 60/40 record's, stores the pair and stages it for the runner | Megacap long picks as real paper orders (and the turn-of-month rehearsal) | The rehearsal stays in plan mode: intended orders recorded, nothing sent |
| 3 | Allow ONE call by name: the Schwab order preview | Reply "preview allowed". I then run `scripts/schwab_smoke.py --preview` once: one POST of a 1-share IEF order body to Schwab's preview address. By its third-party description it places nothing; that is an assumption until Schwab's answer is seen. Needs no funding and no order authorization | Whether Schwab accepts this system's order body, before any order exists | That question stays open until a first real order |
| 4 | Optional: the execution experiment (turn-of-month SPY, at most $2,000) | `activation_request_2026-12-19.md`: yes / no / changes. Funding the chosen account is part of a yes (neither linked account currently covers one share of IEF) | The first observed order at Schwab | Nothing else waits on it |
| 5 | Optional: Schwab's official Trader API specification | Developer portal, signed in: export the specification file to the Mac | Replaces third-party descriptions of the order interface with Schwab's own text | Those items stay labelled assumptions |

Not on this list because nothing is asked: paid model calls (none proposed; the local model returns valid
decisions on all 8 invented events after the pipeline repair; decision quality is not measured yet, and the next
step, a comparison on recorded events, costs nothing), any purchase, any real order.
