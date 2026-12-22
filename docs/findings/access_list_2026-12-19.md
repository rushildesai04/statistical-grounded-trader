# The one access list (2026-12-19, owner brief #70)

Everything that needs the owner, in one place, with the step already prepared. Nothing below is needed for the work
that is running now: the paper rehearsal records intended orders in plan mode, the options drill and the 12-30
options event are scheduled on the runner, and the read-only Schwab preparation has been run.

This replaces the owner-action list at the end of `activation_request_2026-12-19.md`. That request stays an
**optional execution experiment**: it is not a precondition for any item here and it is not an income strategy.

| # | What only the owner can do | Exact prepared step | What it turns on | If it is not done |
|---|---|---|---|---|
| 1 | Schwab weekly sign-in (lapsed Sat 2026-12-19 18:12 ET) | On the Mac: `.venv/bin/python scripts/broker_setup.py connect schwab`, sign in in the browser, then `.venv/bin/python scripts/broker_setup.py handover schwab` and type y (corrected 2026-12-22: this list first named `schwab_auth.py --push-fly`, which uses a callback address that is not the one registered on the Schwab app, so Schwab's page fails after the one-time code) | The options drill's live quotes (first needed Mon 12-21 15:55 ET), broker holdings on the site, the read-only Schwab check | The drill's entry is recorded as "data unavailable" with Schwab's reason, graded a problem, and named in the night report; the holdings section says "not refreshed" |
| 2 | Create one Alpaca paper account for the rehearsals | Alpaca dashboard: open a second paper account, generate its key pair. Then on the Mac: `.venv/bin/python scripts/long_paper.py keys` (two hidden prompts). The command verifies it is a different account from the 60/40 record's, stores the pair and stages it for the runner | Megacap long picks as real paper orders (and the turn-of-month rehearsal) | The rehearsal stays in plan mode: intended orders recorded, nothing sent |

Amended 2026-12-19 night (owner brief #71): the required list is these two items only.

**Removed: the Schwab order preview.** The earlier item 3 said the call needs no order authorization. That was wrong
to state: it is an undocumented POST of an order body, its effect is unverified, and it is now treated as able to
create an order (behind the activation switch). It returns to a list only when its endpoint, purpose and effects can
be quoted from Schwab's own specification. Detail: `schwab_execution_verification_2026-12-19.md`, last section.

**Not required, nothing waits on them:** the optional execution experiment (`activation_request_2026-12-19.md`), and
reading Schwab's official Trader API specification (behind the developer portal's sign-in), which is what would
replace the third-party descriptions.

Not on this list because nothing is asked: paid model calls (none proposed; the local single agent returns schema-valid
decisions on all 8 invented events after the pipeline repair; decision quality is not measured), any purchase, any real order.
