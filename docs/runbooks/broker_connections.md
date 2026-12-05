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

A sign-in completed on the Mac is a local read-only link. It is not an unattended integration until it is handed to the runner (next section). Robinhood's sign-in page being found (`preflight`) is discovery, not a sign-in, and does not show that an account has the beta.

## The runner's read-only link (built 2026-12-05)

| Step | Command (on the Mac) | What happens |
|---|---|---|
| Hand over | `python scripts/broker_setup.py handover schwab` (or `webull`; `setup` offers it after a sign-in that verified) | shows the broker's storage sentence, asks for a typed `y`, sends the app's key and secret and the current sign-in over the encrypted `fly ssh` session on standard input. The runner writes them to `/data/sgt/secrets/broker_link/<broker>.json` (folder 0700, file 0600, encrypted volume), verifies read-only from there, and only then does the Mac delete its own renewable copy. A hand-over the broker does not accept is deleted again on the runner; the Mac keeps its sign-in |
| Renewal | none | the runner's job `brokerlink` (08:20 and 18:20 ET, every day) verifies each link read-only, which renews what must be renewed, and writes `reports/brokers/runner_link.json` (no secret). It is the only writer |
| State | `python scripts/broker_setup.py runner`; the site's Books page; the nightly report | Books page: a table of what the server holds and last verified. Report: a line under NEEDS YOU only when a link that exists lapsed, was refused, failed three checks in a row or is due within 36 hours. A broker never linked stays a setup step |
| Weekly (Schwab) | `python scripts/broker_setup.py connect schwab` | Schwab's refresh token lasts 7 days and no program can renew it. The command signs in again in the browser and, because the link lives on the runner, goes straight to the hand-over question |
| Remove | `python scripts/broker_setup.py disconnect schwab --runner` | deletes the runner's copy. It does not end the sign-in at the broker: withdraw the app's access in the broker's own settings for that. The volume keeps daily snapshots for 14 days: a deleted file stays in them until they age out, so withdrawing at the broker is what ends a sign-in for certain |

What each broker supports (its own pages, read 2026-12-05):

| | Schwab | Webull | Robinhood |
|---|---|---|---|
| Runner link | built | built | not built |
| Why | browser sign-in every 7 days is Schwab's rule (community-documented; Schwab's portal refuses automated reading, so its own text is not quoted) | FAQ: "A token is not bound to a machine or IP address. You can verify it on one machine and use it on another server, or after your IP address changes."; "A token becomes invalid after 15 consecutive days without any API call."; IP whitelist is institutional only | help pages document one way in: an AI platform's connector to the agent endpoint, authenticated on a desktop device. An unattended program on a server is not a documented client |
| Storage rule | not verified: read your app's terms; the hand-over asks you | FAQ: "Do not upload or store your App Key and App Secret on third-party platforms or hosted services (for example, QuantConnect or ChatGPT). Run your code on your own computer or your own server, and keep the credentials there." Whether the rented runner is your "own server" is your reading; the hand-over shows the sentence and asks | not applicable |
| Least privilege | no read-only grant is known; enforced in our code (GET, and the token request) | none offered ("Market Data and Trading"); the client is built with `orders="none"` | one scope; our guard |

Order submission: the link's files are a store of their own. The order-capable pilot (`sgt.pilot`, off unless `SGT_PILOT_SCHWAB=1`) reads Schwab's sign-in from the environment and `schwab_token.json`; a hand-over writes neither (a test pins it), so a link gives that code nothing. If the pilot is ever enabled, moving it onto the link's sign-in (one refresh-token lineage) is its own reviewed change.

## What a connection proves, and what it does not

`verify` asks the broker, read-only, and lists each capability as yes, unavailable (with the HTTP status) or not
verified: account identity, positions and balances, market data, options data, short availability, environment,
the next required sign-in, and that orders are disabled here. A sign-in that works is not proof of executable
quotes, borrow approval or trading readiness. The record is kept in `reports/brokers/<broker>.json` with no
credential and no account number in it.

No book, registered study or report reads these connections: a test fails if anything in the trading path imports
the connection package.

## Limits to know

- The sign-in itself always happens on the Mac (a browser, the broker's page or app). A broker key reaches the cloud
  runner only through `handover`, on your typed `y`, per broker.
- Robinhood: whether a self-written program is an intended client of the agent endpoint is not documented. If
  Robinhood refuses the registration or the sign-in, the command says so and stores nothing. A read-only connector
  through a third-party aggregator exists (free for personal use today); it is not adopted here, because it puts a
  third party between you and the broker and that choice is yours.
- Robinhood's grant covers whatever Agentic Trading allows on your account, not only reading. The limit is in our code (the request guard), not at the broker. `disconnect robinhood` forgets our copy of the sign-in; to end the grant itself, also remove the connected app in Robinhood's own settings, or switch Agentic Trading off.
- Text that comes back from a broker is treated as untrusted: it is cut to plain printable characters before it is shown or stored, and a capability record that looks like it holds a credential or an account number is refused, not written.
- Order submission stays in the separate, disabled pilot code. Enabling any order path is its own authorization.
