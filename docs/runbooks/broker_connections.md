# Broker connections: Schwab, Webull, Robinhood (connectivity only)

One command: `python scripts/broker_setup.py` (status and your checklist), then `connect <broker>`, `verify`,
`disconnect <broker>`. It cannot place, change or cancel an order, move money or accept an agreement. Keys are typed
at hidden prompts in your own terminal and kept in the Mac's keychain. Passwords, two-factor codes and consent are
entered only on the broker's own page or app. Never paste a key, a code or a token into a chat.

## The one flow

`python scripts/broker_setup.py setup` walks Schwab, Webull, Robinhood in order. It checks a connected broker (read-only), offers the next step of one that can move forward now and does it only on a typed `y`, and leaves one that waits on the broker's approval with its next step. A broker that fails never stops the others. It ends with the one checklist. `python scripts/broker_setup.py preflight` is what can be checked before any key exists: Robinhood's published sign-in metadata (observed served and usable 2026-12-05 11:19 ET); Schwab and Webull cannot be checked without your app key, and no made-up key is sent.

## What each broker officially offers (checked 2026-12-04)

| | Schwab | Webull | Robinhood |
|---|---|---|---|
| Official interface for your own account | Trader API (developer portal) | OpenAPI (Developer Console) | no REST API for stocks or options; an agent endpoint in beta since 2026-05-27 (open protocol, standard sign-in); a crypto-only API |
| What you must do first | create a developer app and wait for approval (days) | apply for API service (1 to 2 business days), generate a key (shown once) | switch on Agentic Trading in your account (its terms are yours to accept) |
| Sign-in | your browser, Schwab's page; again every 7 days | approve a token in the Webull App within 5 minutes; valid while used at least every 15 days | your browser, Robinhood's page; lifetime not documented |
| Read-only key or grant | not verified (the portal refuses automated reading) | none: every key carries trading; read-only is enforced in our code | none: the published sign-in metadata names one scope, so the grant is NOT read-only. Our code calls two reviewed read tools by exact name, each marked read-only by the endpoint, with no arguments, and refuses every other tool call before it is sent |
| Paper or sandbox | none | yes (paperTrade): own keys, quotes 15 minutes delayed | none |
| Market data through it | quotes, option chains (real time needs the exchange agreements on your login) | needs paid non-display subscriptions for the API (price not published) | quote tools listed; entitlement and freshness not stated |
| Short availability or locate | flags on a quote at most (seen only when verified); never a locate | none documented | none listed |
| Cost of the interface | not verified | "no extra charges for accessing the API" | not stated |
| Where the keys may run | not verified | "your own computer or your own server"; not third-party hosted services | not stated |

Sources and exact quotes: `.claude/work` notes of the research are not shipped; the module docstrings in
`src/sgt/brokers/connect/` carry what each claim rests on. Everything about Schwab's portal is unverified by us
because the portal refuses automated reading: read its pages when you create the app.

## The Mac and the cloud runner (checked 2026-12-05)

| | Where it is | What that means |
|---|---|---|
| Keys and sign-ins | this Mac's keychain (service `sgt`), written only by `broker_setup.py` at hidden prompts | the runner has none: its secret list holds no Schwab, Webull or Robinhood name (listed by name 2026-12-05) |
| Refresh | Schwab: access token 30 minutes, renewed by the one-writer token manager; sign-in again in the browser every 7 days. Webull: valid while used at least every 15 days. Robinhood: lifetime not documented | each renewal happens on the Mac, when a command runs. Nothing renews a sign-in while the Mac is off |
| Local-only parts | the browser sign-in, the loopback listener that receives the broker's answer, the keychain | none of them can run on the runner as built |
| What reads a connection | `broker_setup.py verify` and nothing else | no book, report or study; no order path |

A sign-in completed on the Mac is a local read-only link. It is not an unattended integration. For the runner to use a broker, each of these is still to be built and separately approved: a secret on the runner per broker; for Schwab a weekly hand-over of the new sign-in (the token store for a headless host exists, `schwab_token_store`, and is not switched on); for Webull the token approval and the 15-day use; for Robinhood nothing is designed (a beta interface). Robinhood's sign-in page being found (`preflight`) is discovery, not a sign-in.

## What a connection proves, and what it does not

`verify` asks the broker, read-only, and lists each capability as yes, unavailable (with the HTTP status) or not
verified: account identity, positions and balances, market data, options data, short availability, environment,
the next required sign-in, and that orders are disabled here. A sign-in that works is not proof of executable
quotes, borrow approval or trading readiness. The record is kept in `reports/brokers/<broker>.json` with no
credential and no account number in it.

No book, registered study or report reads these connections: a test fails if anything in the trading path imports
the connection package.

## Limits to know

- Runs on the Mac. Nothing here puts a broker key on the cloud runner; that is a separate decision per broker
  (Webull's terms allow "your own server"; Schwab's weekly sign-in would have to be pushed each week).
- Robinhood: whether a self-written program is an intended client of the agent endpoint is not documented. If
  Robinhood refuses the registration or the sign-in, the command says so and stores nothing. A read-only connector
  through a third-party aggregator exists (free for personal use today); it is not adopted here, because it puts a
  third party between you and the broker and that choice is yours.
- Robinhood's grant covers whatever Agentic Trading allows on your account, not only reading. The limit is in our code (the request guard), not at the broker. `disconnect robinhood` forgets our copy of the sign-in; to end the grant itself, also remove the connected app in Robinhood's own settings, or switch Agentic Trading off.
- Text that comes back from a broker is treated as untrusted: it is cut to plain printable characters before it is shown or stored, and a capability record that looks like it holds a credential or an account number is refused, not written.
- Order submission stays in the separate, disabled pilot code. Enabling any order path is its own authorization.
