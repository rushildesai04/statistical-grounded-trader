# Broker connections: Schwab, Webull, Robinhood (connectivity only)

One command: `python scripts/broker_setup.py` (status and your checklist), then `connect <broker>`, `verify`,
`disconnect <broker>`. It cannot place, change or cancel an order, move money or accept an agreement. Keys are typed
at hidden prompts in your own terminal and kept in the Mac's keychain. Passwords, two-factor codes and consent are
entered only on the broker's own page or app. Never paste a key, a code or a token into a chat.

## The one flow

`python scripts/broker_setup.py setup` walks Schwab, Webull, Robinhood in order (the checklist below runs the same steps one broker at a time). It checks a connected broker (read-only), offers the next step of one that can move forward now and does it only on a typed `y`, and leaves one that waits on the broker's approval with its next step. A broker that fails never stops the others. It ends with the one checklist. `python scripts/broker_setup.py preflight` is what can be checked before any key exists: Robinhood's published sign-in metadata (observed served and usable 2026-12-05 11:19 ET); Schwab and Webull cannot be checked without your app key, and no made-up key is sent.

## What each broker officially offers (checked 2026-12-04; Webull and Robinhood read again 2026-12-12)

| | Schwab | Webull | Robinhood |
|---|---|---|---|
| Official interface for your own account | Trader API (developer portal) | OpenAPI (Developer Console) | no REST API for stocks or options; an agent endpoint ("Robinhood Trading MCP", launched in beta 2026-05-27; the current pages no longer say beta; open protocol, standard sign-in; equities, options and crypto) |
| What you must do first | create a developer app and wait for approval (days). Owner 2026-12-12: the app is approved | apply for API service (needs an opened brokerage account with at least $100 net value; "reviewed based on your risk profile and trading history"; 1 to 2 business days), register an application, generate a key (shown once) | open a dedicated MCP account when the sign-in prompts for it ("you must have a primary individual investing account in good standing"); its consent is yours to accept: "By creating an MCP Account, you authorize third-party AI agents to view your account data and execute trades on your behalf." |
| Sign-in | your browser, Schwab's page; again every 7 days | approve a token in the Webull App within 5 minutes (Menu, Messages, OpenAPI Notifications, Check Now, Authorize); valid while used at least every 15 days | your browser, Robinhood's page; lifetime not documented |
| Read-only key or grant | not verified (the portal refuses automated reading) | none: every key carries trading; read-only is enforced in our code | none: the published sign-in metadata names one scope, so the grant is NOT read-only. Our code calls four reviewed read tools by exact name (`get_accounts`, `get_portfolio`, `get_equity_positions`, `get_option_positions`), each marked read-only by the endpoint, and refuses every other tool call before it is sent. The only argument ever sent is the account number that `get_accounts` itself returned on the same connection |
| Paper or sandbox | none | yes (paperTrade): own keys, quotes 15 minutes delayed | none |
| Market data through it | quotes, option chains (real time needs the exchange agreements on your login) | needs a paid subscription "specifically enabled for OpenAPI usage" (avatar, Advanced Quotes, OpenAPI Advanced Quotes; price not published; not bought here) | "real-time equity quotes and prior close for up to 20 symbols" as a tool; our check does not call it |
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
| Hand over | `python scripts/broker_setup.py handover schwab` (or `webull`; `setup` offers it after a sign-in that verified) | shows the broker's storage sentence, asks for a typed `y`, notes on the Mac that a hand-over is under way, then sends the app's key and secret and the current sign-in over the encrypted `fly ssh` session on standard input. The runner writes them to `/data/sgt/secrets/broker_link/<broker>.json` (folder 0700, file 0600, encrypted volume) and verifies read-only from there, all under one lock. The Mac deletes its own renewable copy only after the runner's answer (see the outcomes below) |
| Renewal and reads | none (by hand: `fly ssh console -a sgt-runner -C "/app/deploy/entrypoint.sh brokerlink check schwab"`) | the runner's job `brokerlink` (08:20 and 18:20 ET, every day) verifies each link read-only, which renews what must be renewed, and writes `reports/brokers/runner_link.json` (no secret). The same check, run by hand at any hour, is how a broker is read between the two jobs: one function, one lock, so a renewed sign-in is stored before the next read starts. Each check is one moment, not a standing connection |
| State | `python scripts/broker_setup.py runner`; the site's Books page; the nightly report | Books page: a table of what the server holds and what the last check found, with the time of that check; the page is rebuilt after every check, hand-over and removal. Report: a line under NEEDS YOU only when a link that exists lapsed, was refused, failed three checks in a row or is due within 36 hours. A broker never linked stays a setup step |
| Weekly (Schwab) | `python scripts/broker_setup.py connect schwab` | Schwab's refresh token lasts 7 days and no program can renew it. The command signs in again in the browser and, because the link lives on the runner, goes straight to the hand-over question |
| Remove | `python scripts/broker_setup.py disconnect schwab --runner` | deletes our copy on the runner (the runner's word for it is `forget`). It does not withdraw the authorization at the broker: do that in the broker's own settings. The volume keeps daily snapshots for 14 days: a deleted file stays in them until they age out, so withdrawing at the broker is what ends a sign-in for certain |

Whose the link files are (2026-12-14). Every scheduled job, every hand-over and every check runs as the unprivileged
job user `sgt`: `/app/deploy/entrypoint.sh` (in the repository `deploy/fly/entrypoint.sh`) drops to it before it runs anything, and both the schedule and the Mac's
`broker_setup.py` call only that file. A command typed directly over `fly ssh` is root. On 2026-12-14 a diagnostic
script run that way asked for a Schwab token at 08:07 ET; the renewal replaced the link file, the new file belonged to
root, and the 08:20 ET check stopped with `PermissionError` until a restart re-owned the volume. Since then:

| Path | What keeps the user and the mode |
|---|---|
| Scheduled check and renewal (`job brokerlink`), data check (`job schwabdata`) | run as `sgt` through `entrypoint.sh`; the link file is written 0600 in a 0700 folder (tested after a hand-over, a renewal and a check) |
| Hand-over, removal, check by hand (`entrypoint.sh brokerlink …`) | the same file, so the same user |
| Setup on the Mac (`broker_setup.py`) | the macOS keychain; no file store is used there |
| Any other process (a root shell, a diagnostic script) | refused before the store is touched (`sgt.brokers.store_owner`): the link store, its lock, the order path's token store and the token manager's lock file each stop with a sentence that names the two users; nothing is read, made or written |
| A link file that already belongs to another user, or that others can read | the check's row says so in words (`could not be verified`, counted like any failed check) and the broker is not asked. It is not repaired from the runner: the job user cannot re-own a file, and root is refused |

A diagnostic script is run as the job user (`setpriv --reuid=sgt --regid=sgt --init-groups python …`), never as root.

What is true after each answer of a hand-over (2026-12-06):

| The runner answers | On the runner | On the Mac |
|---|---|---|
| `LINKED` | the sign-in is stored and verified read-only from there | the renewable copy is deleted; the runner is the one holder |
| `HELD, not verified` | the broker renewed the sign-in for the runner, then the read check did not complete. The copy is kept: it may be the only current one. The next check reports again | the renewable copy is deleted (it may be spent); `broker_setup.py runner` shows the state |
| `NOT linked` | the broker did not accept it, or could not be reached, and nothing was renewed. The copy sent is deleted; a link held before is put back exactly, with its row | the sign-in is kept |
| `refused` | not a usable hand-over, or older than the sign-in already held. Nothing changes | the sign-in is kept |
| no answer (the session dropped) | not known | the sign-in is kept but not used (`hand-over unresolved`). Run `handover` again: it is safe to repeat, because the runner never stores a hand-over of the sign-in it already holds |

What the times are:

| | Schwab | Webull |
|---|---|---|
| Access token | about 30 minutes (community-documented; Schwab's portal refuses automated reading). Never stored: every read renews first | none separate: requests are signed with the app's key and carry the token |
| What the link file holds | the refresh token. It ends 7 days after the browser sign-in whether or not it was renewed | the token. FAQ: "A token becomes invalid after 15 consecutive days without any API call." No refresh call is documented |
| Does a renewal replace the stored token | not stated on any page read. The code stores whatever comes back before using it and never sends a copy that may have been replaced, so it is safe either way | no renewal exists |
| What only the owner can do | sign in again in the browser every 7 days | approve a new token in the Webull App within 5 minutes |
| What a scheduled check proves | that the link worked at 08:20 or 18:20 ET. Nothing about the hours between | the same; it also keeps the 15-day clock from running out |

What each broker supports (its own pages, read 2026-12-05):

| | Schwab | Webull | Robinhood |
|---|---|---|---|
| Runner link | built | built | not built |
| Why | browser sign-in every 7 days is Schwab's rule (community-documented; Schwab's portal refuses automated reading, so its own text is not quoted) | FAQ: "A token is not bound to a machine or IP address. You can verify it on one machine and use it on another server, or after your IP address changes."; "A token becomes invalid after 15 consecutive days without any API call."; FAQ: "Individual developers do not need to set up an IP whitelist." The application form still offers optional IP segments: leave them empty, or the runner's address must be in them | read again 2026-12-12: the support page names the supported clients (Claude Code, Claude Desktop, ChatGPT, Codex, Cursor, Grok, Perplexity, OpenClaw, Replit, AWS Quick, Poke) "and any localhost platform". A program on your Mac is a localhost platform; an unattended program on a rented server is not a documented client, and the Customer Agreement (section 29, revised 2026-11-02) requires Robinhood's written consent for other API use. The earlier "desktop device" note belongs to the banking connector and is not confirmed for trading |
| Storage rule | not verified: Schwab's portal answered 403 to a plain browser run by a program on 2026-12-06, so its terms were not read. Community documentation is not used to decide this. Read your app's terms in your own browser; the hand-over asks you | FAQ: "Do not upload or store your App Key and App Secret on third-party platforms or hosted services (for example, QuantConnect or ChatGPT). Run your code on your own computer or your own server, and keep the credentials there." Whether the rented runner is your "own server" is your reading; the hand-over shows the sentence and asks | not applicable |
| Least privilege | no read-only grant is known; enforced in our code (GET, and the token request). Whether the market-data product must be added beside the account product is not verified: community documentation says the account product covers both. Read each product's description when you create the app and add the second only if quotes are not in the first | none offered ("Market Data and Trading"); the client is built with `orders="none"` | one scope; our guard |

Order submission: the link's files are a store of their own. The order-capable pilot (`sgt.pilot`, off unless `SGT_PILOT_SCHWAB=1`) reads Schwab's sign-in from the environment and `schwab_token.json`; a hand-over writes neither (a test pins it), so a link gives that code nothing. If the pilot is ever enabled, moving it onto the link's sign-in (one refresh-token lineage) is its own reviewed change.

## Owner checklist (2026-12-12, in execution order; replaces the list of 2026-12-06)

Yours alone: identity checks, passwords, two-factor codes, accepting terms, the final consent. Nothing below is typed
into a chat. Every command is run in a terminal on the Mac, from the repository folder.

| # | Broker | What to do | What to expect |
|---|---|---|---|
| 1 | (Fly) | `fly auth login` when a command answers "this Mac is not signed in to Fly" | your browser; your Fly sign-in. Needed for anything that reaches the runner (hand-over, its state, a deploy) |
| 2 | Schwab | In the developer portal (https://developer.schwab.com, Dashboard, Apps, your app): confirm the status reads Ready For Use and read the callback URL. Expected: `https://127.0.0.1:8182`. If it shows another address, do not edit it (an edit sends the app back to review): use step 3 with `--callback <that address>` | the app key and secret are on the same page |
| 3 | Schwab | `python scripts/broker_setup.py connect schwab` | two hidden prompts (key, then secret; skipped once stored); your browser opens this Mac's own address first and warns about its certificate: continue (Chrome: Advanced, Proceed to 127.0.0.1; Safari: Show Details, visit this website); it then goes on to Schwab's page by itself: sign in, two-factor code, tick the account, approve; the terminal prints the read-only check. The warning comes first on purpose (2026-12-12): Schwab's code is short-lived, and time spent on the warning after it was issued could outlast it |
| 4 | Schwab | `python scripts/broker_setup.py handover schwab`, read the storage sentence, type `y` | `LINKED`: the runner holds the sign-in and checks it at 08:20 and 18:20 ET. Repeat step 3 every 7 days (the report says when it is due within 36 hours) |
| 5 | Webull | At https://www.webull.com (signed in): avatar, Developer Console, Access Credentials, API Keys, Apply for API Service | needs an opened brokerage account with at least $100 net value; "1 to 2 business days at the earliest"; Webull emails the result and the status is on that page (its help page calls the same place Developer Tool, My Application) |
| 6 | Webull | When approved, on the API Keys page: Register an API Application. Application Name: any. API Permissions: Market Data and Trading (the only choice; no read-only key exists). IP address segments: leave empty. Enable 2FA Verification: leave on. There is no callback field. Then Generate Key | Webull asks for an SMS code and your trading password; the key and secret are shown once |
| 7 | Webull | `python scripts/broker_setup.py connect webull`, then in the Webull App: Menu, Messages, OpenAPI Notifications, the newest message, Check Now, Authorize, within 5 minutes | the terminal prints the read-only check; then `handover webull` and `y` (it shows Webull's sentence on where keys may be kept) |
| 7a | Webull (paper) | With a paperTrade key (Developer Console, switch to paperTrade, API Keys, Apply for OpenAPI for PaperTrade, Register an API Application, Generate Key): `python scripts/broker_setup.py connect webull --sandbox` | two hidden prompts, then a read-only check on Webull's paper host (simulated account, quotes 15 minutes delayed). No token and no approval in the Webull App is needed there (observed 2026-12-13 with the owner's paper key: 5 simulated accounts, balance, positions and a delayed snapshot served). A refusal prints Webull's own reason. The paper link stays on this Mac (no hand-over); the real account still needs steps 5 to 7 with its own key ("Production credentials do not work in the test environment, and vice versa"). To paste the paper key again: `disconnect webull --sandbox` first |
| 8 | Robinhood | `python scripts/broker_setup.py connect robinhood` | your browser opens Robinhood's sign-in; Robinhood asks you to open a dedicated MCP account and to accept its consent (quoted above). Accepting is your decision. After it, the terminal prints a read-only check made on this Mac. No runner link exists for Robinhood. Done ahead of you 2026-12-13: this Mac is registered at Robinhood as a public client (no account and no sign-in is involved in that step; Robinhood accepted it), so the command goes straight to the browser. Registered is not signed in: whether your account may open an MCP account is known only at your sign-in. Signed in by you 2026-12-13 (evening, New York): the check read back 2 accounts; Robinhood marks 1 of them open to agent trading and the sign-in can read the other too; portfolio, stock positions and option positions answered for both (no value is kept or shown). `verify robinhood` repeats the check. That evening 2 of 9 checks were answered HTTP 403 at the first request and each next one was served (cause not established; Robinhood gave no reason our code could read at the time): a 403 is reported as not verified with Robinhood's own words when it gives any, not as a lost sign-in. Run `verify robinhood` again; sign in again only if it repeats. Bounded diagnostic later that evening (21:12 to 21:16 ET; handshakes only, no tool called): 6 renewals, 14 handshakes, every one served, including 3 on one token within 3 seconds and 6 on the connection that had just fetched the sign-in metadata. What that rules out for the two refusals: an expired sign-in (every renewal was granted; no 401 was ever seen), a standing block on the account or the client (the same sign-in was served before and after), and a rate limit at the rate this check runs (no 429, no retry header, and faster repeats were served). What it leaves: a refusal on Robinhood's side that passed by itself, cause not established; both fell within 16 minutes of the first sign-in. No retry was added: the check says not verified and shows Robinhood's words |

Not needed for a connection, and not bought here: Webull's OpenAPI quote subscription. Without it Webull's account
reads work and its quote check reports "unavailable".

## What a connection proves, and what it does not

`verify` asks the broker, read-only, and lists each capability as yes, unavailable (with the HTTP status) or not
verified: account identity, positions and balances, market data, options data, short availability, environment,
the next required sign-in, and that orders are disabled here. A sign-in that works is not proof of executable
quotes, borrow approval or trading readiness. The record is kept in `reports/brokers/<broker>.json` with no
credential and no account number in it.

No book, registered study or report reads these connections: a test fails if anything in the trading path imports
the connection package.

## Limits to know

- 2026-12-12: a command that cannot reach the runner says why and what clears it ("this Mac is not signed in to Fly": `fly auth login`; "no tunnel to the runner": `fly agent restart`). In both cases nothing was sent, and a hand-over that meets one leaves the Mac's sign-in usable as before.
- 2026-12-12: whether Schwab's redirect returns the sign-in's `state` is confirmed only at the first real sign-in. If it does not, the listener refuses the redirect, the wait ends about 10 seconds later, and the command asks for the redirected address at a hidden prompt (the code in it is short-lived: paste it right away).

- The sign-in itself always happens on the Mac (a browser, the broker's page or app). A broker key reaches the cloud
  runner only through `handover`, on your typed `y`, per broker.
- Robinhood: a program on your own Mac is a "localhost platform", which its support page lists as supported; an
  unattended server program is not listed (its page says to contact support for another platform; that sentence was
  read by a research pass on 2026-12-12 and not re-read here). If Robinhood refuses the registration or the sign-in,
  the command says so and stores nothing. A read-only connector
  through a third-party aggregator exists (free for personal use today); it is not adopted here, because it puts a
  third party between you and the broker and that choice is yours.
- Robinhood's grant covers whatever the MCP account allows (reading every account; trading in the MCP account, with trade approvals off by default), not only reading. The limit is in our code (the request guard), not at the broker. `disconnect robinhood` forgets our copy of the sign-in; to end the grant itself, also remove the connected app in Robinhood's own settings, or switch Agentic Trading off.
- Text that comes back from a broker is treated as untrusted: it is cut to plain printable characters before it is shown or stored, and a capability record that looks like it holds a credential or an account number is refused, not written.
- Order submission stays in the separate, disabled pilot code. Enabling any order path is its own authorization.
- Exposure controls of a broker-connected book follow actual orders, fills and reconciled positions (owner 2026-12-07). The paper
  books release their limits when the system records a close, including a stop booked afterwards from the official tape:
  that is simulated position accounting and is never the basis of a real exposure decision.

## Schwab market data: what the linked sign-in serves (measurement from 2026-12-14)

One fresh quote is not a data solution. `python scripts/broker_runner.py data` (runner job `schwabdata`, on weekdays at
07:35 pre-market, 10:07 and 14:07 in regular hours and 16:37 post-market, all ET; it stops itself after 2026-12-18)
writes one record a run under `reports/brokers/schwab_data/` and one line in the nightly report on a day it ran (the
line describes the last regular-hours run). Rule name `schwab-data-probe-v4 2026-12-14`. A run is read-only: at most 20
GET requests to Schwab, 6 to the feed in use (counted by the shared request budget as a diagnostic, the class that
yields to the books), and one stream session of 45 seconds.

**Symbols.** SPY and AAPL as references; then the six symbols most recently posted in the alert log within the last
seven days, newest first, whatever became of the alert (two columns are read: symbol and time posted; no status, trade,
price or result); then Schwab's own movers list in the places left, ten symbols at most.

**A quiet name is not a failed answer.** A symbol posted days ago may hardly trade now. Each run gives every symbol
one of three states by a rule fixed on 2026-12-14, before any record was read: *not answered* (no look returned it),
*active* (its last trade was at most 300 seconds old at some look), *quiet* (answered, no such trade). The record
keeps, per symbol, the looks answered, the youngest trade age, how often the day's volume changed between looks,
today's candle count and the hours since its alert was posted. The nightly line counts the three states for the alert
names and gives spread and quote age for the active ones only. The time posted is context: it never changes which
names are chosen.

| Question | What the record holds | What it cannot show |
|---|---|---|
| Quotes | per symbol and look: the real-time flag, the age of the quote and of each side, two-sided or not, the spread in basis points, locked or crossed, displayed sizes as Schwab gave them, the security status; every symbol asked for and not answered | whether the quote is the consolidated best bid and offer: no field of the answer says so, and a volume share cannot establish it. That needs Schwab's documentation. The **unit of a size** (shares or round lots) is not verified either, for the request answers and for the stream apart: the record says `size_units: not verified`, nothing converts a size, and no figure made from one may feed order sizing, a capacity estimate or a comparison with another source's size |
| Trade detection | the age of the last trade and the day's volume at each look, beside the same symbols on the feed the alert books read now (is Schwab's last trade newer; how far apart the two last prices are; what share of the day's volume the free feed saw) | every print between two looks: a poll sees the last trade, not the tape. Complete trade coverage is not shown by a volume ratio either |
| Candles | minute history for every symbol, each request naming its end time (measured 2026-12-14 08:07 ET: a request with no end time was answered with the previous business day only; with the end time named it held today's minutes from 07:00): count, age of the newest, today's minutes in pre-market, regular and post-market hours; a 200 answer with no bar is a stock with no trade yet today, counted as answered, not as failed; and for SPY the same request asking for regular hours only, so the record shows whether the session filter works | whether Schwab's minute candle follows the same print rules as the registered ones |
| Stream | one bounded session (`sgt.brokers.connect.schwab_stream`): log in, subscribe the same symbols to level-one quotes and minute candles, listen 45 s, log out, close. Kept: answer codes, updates per symbol, field numbers and value kinds, the delay between Schwab's stamp and receipt, the longest gap, whether stream fields 1 / 2 / 3 agree with the polled bid / ask / last, how many size values came (their unit not verified) | a session longer than 45 s, reconnection, a busy open, more than ten symbols. No book reads the stream |
| Borrow fields | `isShortable`, `isHardToBorrow`, `htbRate` as given on the quote, under `borrow_indicator` | **an indicator only.** It is not a quantity available to the account, not a locate, and not Schwab's approval of a short order |
| Authentication | each run renews through the one token manager; a failed renewal is a recorded state | more than the days it ran; the weekly browser sign-in stays the owner's |
| Usage terms | nothing | Schwab's portal refuses automated reading (seven official pages, 2026-12-13: all refused). A plain headless browser was refused the same way on 2026-12-14 (three pages), and that was not worked around. Whether the agreement allows keeping its market data on a rented server, or showing it on the private site, is the owner's reading of the terms accepted at developer.schwab.com, not this program's |

**What is kept.** Ages, flags, sizes, volumes, spreads and differences in basis points, statuses, field names and
timings. No price level, account, customer or instrument identifier, and nothing of the streamer details.

**The stream test's switch.** An empty file `reports/brokers/schwab_data/STREAM_OFF` on the runner skips the stream
session from the next run on, with no deploy and no restart; the rest of the measurement goes on and the record says
`switched off`. The access token travels on the stream socket, so the address Schwab's preferences give is checked
first (`wss`, a host under schwab.com or schwabapi.com, the standard port); anything else and nothing is sent. The
basis for running it: Schwab's own preferences answer hands this sign-in the streamer details and marks the stream as
offered; the terms themselves were not readable by this program. Owner 2026-12-14: receiving the streamer details
shows technical access, not permission for every use. Until the terms are read the test stays exactly this size
(one 45-second session a run, ten symbols at most, the scheduled runs through 2026-12-18), nothing more is kept from
it, and no reader is built on it.

**What was checked against Schwab itself, and what was not (2026-12-13 23:15 ET, runner, market closed).** Seen in
Schwab's own answers: the market-hours, preferences, quote (25 names), reference (9 names) and candle field names;
the quote and trade times as milliseconds (both read Friday 20:00 ET); the real-time flag; the permission code `NP`;
level two and streamer both offered; the movers answer's list name (`screeners`). NOT seen: a mover ROW (every list
asked for was empty off-session: the row is read by its `symbol` field, the one name both published shapes share, and
a list whose rows lack it is recorded with the names it did carry); the venue identifiers (`bidMICId`, `askMICId`,
`lastMICId` were not among the 25 quote fields); non-zero sizes; anything about the stream. NOT confirmed from
documentation, because the portal refuses reading: the unit of the sizes (shares or round lots), which sessions
`needExtendedHoursData` adds, what the real-time flag and `NP` entitle, and whether quotes are consolidated. Each
record keeps every endpoint's status and the names of the fields returned, so each run confirms or refutes these again.

## Connection health without a chat session

| Broker | Checked without anyone at the keyboard | How a problem reaches the owner |
|---|---|---|
| Schwab | yes: the runner verifies (and so renews) the link at 08:20 and 18:20 ET every day | the nightly report's NEEDS YOU block: sign-in due within 36 hours (with the command), lapsed, refused, or 3 failed checks in a row; and a line if the check itself has not run for 30 hours |
| Webull (paper) | no: the key is on the Mac only, by design | only when `verify webull --sandbox` is run on the Mac |
| Robinhood | no: the sign-in is on the Mac only (an unattended server is not a documented client) | only when `verify robinhood` is run on the Mac |

Schwab's weekly sign-in: `python scripts/broker_setup.py connect schwab` on the Mac, then `y` at the hand-over so the
runner gets the new sign-in. Robinhood's grant and this code's access are two things: the grant lets an agent read
every account and trade in the one Robinhood marks; this code can send four read tools and nothing else.
