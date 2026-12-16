# Intraday engine — operations runbook

Audience: the operator running research, shadow, paper and live trading on their own accounts. Design and rationale live in `docs/IMPLEMENTATION_PLAN.md`; this document is the how-to.

## 1. One-time setup

```bash
uv venv --python 3.12 .venv && uv pip install --python .venv/bin/python -e ".[dev,crowd]"
.venv/bin/python scripts/init_db.py
```

Secrets are never put in `.env` or the repo. Store them in the OS keychain (service `sgt`), or as `SGT_SECRET_<NAME>` environment variables on headless hosts:

```bash
python -c "import keyring; keyring.set_password('sgt', 'alpaca_key_id', '...')"
python -c "import keyring; keyring.set_password('sgt', 'alpaca_secret_key', '...')"
python -c "import keyring; keyring.set_password('sgt', 'control_plane_token', '<long random string>')"
```

| Secret name | Used by |
|---|---|
| `alpaca_key_id`, `alpaca_secret_key` | Alpaca market data + paper trading |
| `alpaca_live_key_id`, `alpaca_live_secret_key` | Alpaca live trading (separate keys by design) |
| `control_plane_token` | Control-plane API bearer token (unset ⇒ every control call returns 503) |
| `telegram_api_id`, `telegram_api_hash` | Telegram read-only collector |

Broker API keys should be created with trading scope only — never transfer/withdrawal permissions.

### Account registry: broker names are explicit about real money

| `broker` value | Endpoint | Allowed modes |
|---|---|---|
| `sim` | in-process SimBroker | shadow |
| `alpaca_paper` | Alpaca paper | shadow (simulated), paper |
| `alpaca_live` | Alpaca live | live only |
| `alert_only` / `robinhood` | push alert; operator executes and records the fill | paper, live |

A plain `alpaca` value is rejected — rename existing rows to `alpaca_paper` or `alpaca_live`. The CLI and the runner both refuse any adapter whose liveness does not match the mode (a live-money adapter can never run under paper rules, and live mode can never silently run on a paper adapter).

## 2. Research loop (free data)

1. **Capture bars.** `scripts/capture_session.py --symbols ... --date YYYY-MM-DD --source yfinance` for recent days (yfinance keeps ~7–30 days of 1-minute data), or `--source alpaca` for consolidated SIP history older than 15 minutes on the free plan.
2. **Audit before trusting.** `scripts/data_audit.py ...` — read the zero-volume columns. yfinance reports zero volume for virtually all pre/post-market bars, which silently disables volume signals there (finding F-2). Do not draw conclusions about extended-hours behavior from yfinance data.
3. **Backtest.** `scripts/backtest_intraday.py --strategy strategies/trader_v0.yaml --symbols ... --start ... --end ...`. Read the exit-reason attribution and skip-reason tables, not just net PnL.
4. **Search.** `scripts/search.py --space strategies/search/trader_v0_space.yaml --start ... --end ... --lockbox-start ...`. Sessions from `--lockbox-start` onward are never touched by the walk-forward search. Selection prefers parameter plateaus, and every trial is counted for the deflated Sharpe ratio.
5. **Lockbox.** `search.py` opens the lockbox exactly once for the selected finalist and writes the result into the candidate card. A second opening for the same config is refused by design, so a strategy cannot be re-tuned against its own holdout.
6. **Telegram alerts.** `scripts/telegram_backfill.py --since ...` then `scripts/alert_event_study.py` to measure which alert types actually led to moves, and how late the alerts were.

7. **Weekly learning loop.** `scripts/learn_from_results.py --strategy strategies/trader_v0.yaml --start ... --end ...` writes `reports/learning_<date>.md`. It covers:
   - cost attribution (before vs after costs)
   - the outcome of every signal by context (time of day, price, float, relative volume, RSI, ...)
   - a learned filter scored only on later, unseen sessions
   - a two-half stability check, and rule-based recommendations

   Treat its recommendations as hypotheses. A change goes into a new strategy file (e.g. `strategies/trader_v1.yaml`), runs in shadow, and must pass the search + lockbox gates before it can go live. See `docs/findings/learning_2026-10-17.md` for the first pass.

A strategy that does not pass the acceptance criteria in plan §1 does not advance. That outcome is a finding, not a failure.

### Daily accumulation (run this every trading day)

Free yfinance 1-minute history only reaches back ~30 days (and ≤ ~8 days per request), so the only way to have research history later is to capture it daily before it expires. `scripts/capture_daily.py` does this end to end: it screens for the day's movers, tracks each one for `--keep-sessions` trading sessions after it was last seen (so quiet days are captured too, not just the day a symbol moved — otherwise the sample is selection-biased toward big moves), captures the last `--lookback-sessions` complete sessions for every active symbol into the immutable Parquet store (never overwriting, never re-fetching a session already on disk), and snapshots float. Float comes from two sources: a one-time SEC EDGAR backfill for symbols with no share snapshot yet, and a point-in-time **vendor float snapshot** (yfinance `floatShares` / `sharesOutstanding`) written as a `FloatOverrideRow` with `source="vendor:yfinance"`, effective at UTC-midnight of that session. The reference layer already prefers a `FloatOverrideRow` over the stale EDGAR dei proxy, so this is what lets a newly discovered microcap clear the universe gate on the same day (EDGAR dei share counts lag dilution badly on microcaps — e.g. WFF reported ~5M outstanding vs ~42M actual on 2026-10-12). Vendor snapshots are only ever written for the current session, never backdated, because a float read today does not tell you the float on a past day.

Run it after the post-market close (20:00 ET / 17:00 ET on early-close days) so the day's session is complete and gets captured in the same run. It is idempotent: a second run the same day writes nothing new. `--dry-run` discovers and prints the capture plan without writing anything; `--no-float` skips both float steps; `--watchlist` adds always-active symbols; `--report-out` writes the markdown summary to a file.

```bash
# After the post-market close, capture the day and refresh float:
.venv/bin/python scripts/capture_daily.py --watchlist WFF,YMAT,SPCX --report-out data/accumulation/$(date +%F).md
```

Schedule it with cron (22:30 ET ≈ 02:30 UTC covers the normal 20:00 ET post-close) or launchd on macOS. Cron example (document only — do not install blindly; set the venv path and working directory for your host):

```cron
# m h dom mon dow   — weekdays at 22:30 America/New_York
30 22 * * 1-5 cd /path/to/statistical-grounded-trader && TZ=America/New_York .venv/bin/python scripts/capture_daily.py --watchlist WFF,YMAT,SPCX --report-out "data/accumulation/$(date +\%F).md" >> data/accumulation/cron.log 2>&1
```

launchd example (`~/Library/LaunchAgents/ai.metalinked.sgt.capture-daily.plist`, `StartCalendarInterval` weekdays 22:30 local) runs the same command; prefer launchd on laptops that sleep, since it runs a missed job on wake while cron does not.

## 3. Promotion ladder

| Stage | How to run | Exit criteria |
|---|---|---|
| Shadow | `scripts/run_live.py --strategy ... --mode shadow --accounts sim --symbols WFF,YMAT --feed delayed_sip` | ≥ 4 weeks, signals and modeled fills match backtest expectations |
| Paper | `--mode paper --feed sip --risk <risk.yaml>` (requires a real-time consolidated feed) | ≥ 2 weeks, broker order lifecycle clean, realized slippage ≤ 1.5× modeled |
| Live micro → small → standard | `--mode live --feed sip --risk <risk.yaml> --confirm-live`, then arm via control plane | Plan §11.5 gates; promotion is a human decision, demotion is automatic |

Live mode refuses to start on a delayed or IEX-only feed, refuses a strategy without a validated decay baseline in the strategy registry, refuses `--allow-unknown-float`, and refuses an Alpaca live account that has shorting enabled (this system is long-only; disable shorting in the Alpaca account configuration first, so the broker itself rejects any accidental over-sell).

### Model strategies (`kind: model`)

A strategy YAML with `kind: model` names a decision-model artifact (`model.artifact_path`, relative to the repo root). The policy is built from the bracket (`k_tp`, `k_sl`), the model block (`z`, `h`, `p_min`, `max_size_fraction`) and the artifact's own effective sample size. An artifact is tradeable only when its training verdict is PROMOTE-CANDIDATE or PROMOTE-CANDIDATE-UNVERIFIED-COSTS **and** its dataset was promotion-eligible (the strict discovery-gated dataset). The trainer writes anything else as `*.quarantine.joblib`. Shadow, paper and backtest runs refuse such an artifact unless you pass `--allow-research-artifact`, which is for inspection only. Live mode refuses that flag outright.

## 4. Control plane

```bash
python scripts/run_control_plane.py          # binds 127.0.0.1:8787 only
```

Every call needs `Authorization: Bearer <control_plane_token>`. Common operations:

| Action | Call |
|---|---|
| Status | `GET /control/status` |
| Arm paper | `POST /control/arm {"namespace":"paper","actor":"you","reason":"..."}` |
| Arm live | same, plus `"confirm":"ARM LIVE"` |
| Disarm (always allowed) | `POST /control/disarm {...}` |
| Promote a stage | `POST /control/strategies/{id}/stage {"namespace":"live","stage":"micro","actor":"you"}` |
| Disable an account | `POST /control/accounts/{id}/disable {...}` |
| Record a manual execution (alert-only accounts, e.g. Robinhood) | `POST /control/manual-fills {...}` |
| Audit trail | `GET /control/audit?namespace=live&limit=200` |

Every process start is **disarmed**. A restart mid-session therefore always requires a human to re-arm.

## 5. What the system does on its own

| Event | Automatic response |
|---|---|
| Daily loss limit hit (account or global) — measured on realized **plus unrealized** (mark-to-market every bar) | New entries blocked for the rest of the session and every open position in the breached scope is flattened with marketable exits; exits are never blocked |
| Daily profit lock reached | New entries blocked; exits still allowed |
| Learning budget / strategy budget exhausted (realized + unrealized, live only) | Positions in scope flattened; program disarmed / strategy disabled; audited |
| Position held where no broker-side stop can work (pre/post market, halts) | Protective exits are marketable limits (default 3% through the last close), re-priced every bar until filled |
| Decay monitors (CUSUM, rolling expectancy, drawdown budget, win-rate break, slippage drift) | Halve size → demote → disable → disarm, by severity; audited and alerted |
| Feed stale > 150 s in a tradable window | New entries blocked until fresh bars resume; with open positions a critical alert fires and missing broker stops are re-placed |
| Process restart | Starts disarmed; reconciles with the broker; re-seeds open positions with protective stops; rebuilds decay monitors from the trade journal and keeps any reduced size multiplier |
| Broker auth failure | Namespace disarmed; alert |
| Reconciliation mismatch (our ledger vs broker) | That account halted; alert |
| Halt on a held symbol | Exits wait for resumption; entries blocked |

## 6. Incident checklist

1. `POST /control/disarm` — exits remain allowed, protective stops stay at the broker.
2. `GET /control/audit` and the run's JSONL event log under `data/eventlog/` — every decision, order, fill and rejection is recorded with its inputs.
3. Compare broker positions with `GET /control/status`; resolve any mismatch at the broker before re-arming.
4. Re-arm only after the cause is understood. Promotion back up the ladder follows the normal gates.

Research tool. Not investment advice.

## Passive 60/40 rebalance (2026-10-29)

The research concluded that no active strategy beat passive investing after costs
(`docs/findings/prereg_*`). The system therefore runs a disciplined passive allocation:
60% SPY / 40% IEF, rebalanced on the first trading day of each month at about 15:40 ET.

- Dry run any time: `python scripts/rebalance_passive.py --force` (prints the plan, never trades).
- Paper, on rebalance day: `python scripts/rebalance_passive.py --execute --max-order-notional 75000`.
- Schedule: `scripts/install_schedule.sh` (from any directory). It writes
  `~/Library/LaunchAgents/local.sgt.rebalance-passive.plist` with the repo's absolute path, converts
  15:40 ET to this Mac's local time, and loads it with `launchctl bootstrap`. `--dry-run` prints the
  plist; `--remove` uninstalls. It refuses to install while the repo is under ~/Downloads, ~/Desktop
  or ~/Documents (macOS blocks background jobs from those folders). After moving the repo, re-point
  the virtualenv: `uv pip install -e . --python .venv/bin/python`.
- Safety: dry run unless `--execute`; paper unless `--live --confirm-live` (live also requires live
  Alpaca keys in the keychain and shorting disabled); one rebalance per month (order ids
  `rebal-YYYYMM-*`); sells before buys; limit orders 0.3% through the last trade; per-order cap;
  only SPY/IEF are managed, other holdings are never touched. Each run writes
  `reports/rebalance/YYYY-MM.json`.

## Deploying to the Fly runner by hand (written 2026-11-27)

There is no scheduled or automatic deploy. A commit reaches the runner only when a person, or a working session
on the owner's machine, runs the steps below; a deploy that was "queued" in a working session is a process of that
session and is gone when the session or the machine stops. If that happens nothing is half-done: the runner keeps
the version it had. To recover, run these steps for the commit that should be live. All commands are run from the
repository root.

**Guards (all must hold; none is skipped).**

1. The checkout is clean `main` at exactly the commit to deploy: `git status --porcelain` prints nothing and
   `git rev-parse --short HEAD` is that commit.
2. The clock is outside the no-deploy windows (America/New_York, `TZ=America/New_York date`): 09:25-16:10
   (session), 20:25-20:56 (settle and digest), 21:00-23:05 (nightly jobs). Open windows on a session day are
   16:11-20:20 and 23:06 onward; a deploy restarts the listener, so it is never made while a job or a session runs.
3. No alert paper trade is open on the runner. Read-only check; both numbers must be 0:

   ```sh
   fly ssh console -a sgt-runner -C "python -c \"import sqlite3; c = sqlite3.connect('file:/data/sgt/reports/ops/ops.db?mode=ro', uri=True); print('open shorts', c.execute('SELECT COUNT(*) FROM fade_trades WHERE status IN (\\\"ask\\\", \\\"pending\\\", \\\"open\\\")').fetchone()[0], '| open longs', c.execute('SELECT COUNT(*) FROM long_trades WHERE status = \\\"open\\\"').fetchone()[0])\""
   ```

4. Lint and the test suite pass on that commit (one run at a time: a timing test is unreliable under load):

   ```sh
   ruff check --select E9,F63,F7,F82,F811 src scripts tests
   .venv/bin/python -m pytest -q --ignore=tests/research -p no:cacheprovider
   ```

**Deploy, then rebuild the two pages.**

```sh
fly deploy -c deploy/fly/fly.toml --remote-only --depot=false
fly ssh console -a sgt-runner -C "/app/deploy/entrypoint.sh job charts"
fly ssh console -a sgt-runner -C "/app/deploy/entrypoint.sh job lab"
```

`deploy/fly/deploy.sh` runs guard 4 and the deploy; it does not check guards 1 to 3.

**Verify what is running** (the image carries no commit id; compare files). For each file the commit changed:

```sh
git show <commit>:src/sgt/ops/own_thread.py | shasum -a 256
fly ssh console -a sgt-runner -C "sha256sum /app/src/sgt/ops/own_thread.py"
```

`src/...` and `scripts/...` are at `/app/src/...` and `/app/scripts/...`; `deploy/fly/crontab` and
`deploy/fly/entrypoint.sh` are at `/app/deploy/`. Then `fly status -a sgt-runner` (machine `started`, the new
version number) and, read-only in the ops database, the flags `fade_off` and `long_off` (both `0` unless the owner
turned a book off) and `fade_heartbeat` (seconds old).

A deploy is reported as done only after this verification, never from the deploy command's own output.

**The feed recorder's OFF file** (`/data/sgt/reports/feed_shadow/OFF` on the runner). While it exists the recorder
is off and does not start. The nightly check creates it on a confirmed breach; nothing removes it automatically.
Removing it is the owner's decision to put the recorder back on, and takes effect at the next deploy. To switch the
recorder off by hand: `fly ssh console -a sgt-runner -C "touch /data/sgt/reports/feed_shadow/OFF"` (no restart;
nothing else is touched).

## When the live market-data feed fails (2026-12-10, `feed-failure-v2`)

What the books do by themselves (`sgt.fast.feed_health`): after two failed passes in a row, no paper trade is
opened, each open paper position is marked UNMONITORED (no exit check, nothing closed or priced), and one text goes
out ("Live market data unavailable ..."). No other feed is read. A pass fails when every live request of it failed,
or when its canary (one snapshot of SPY on the feed, every 30 s in the regular session) shows the feed answering
with nothing newer than 60 s, or not answering usably: HTTP 200 over stale data is a failure. Outside the regular
session an old stamp is a quiet market and is not judged. When two probes in a row show fresh, valid data (or a
valid quiet market), the books resume and a second text says which positions were unmonitored and for how long;
their exit texts and the nightly "feed" line say the estimates are uncertain. The official-tape stop check keeps
running through an outage (it reads the tape's delayed candles): a stop it books then is an accounting assumption
at a rule price, labelled as that on its decision line, never protection.

| You see | It means | Do |
|---|---|---|
| "Live market data unavailable: the feed is not giving current data (HTTP 429 / 5xx / stale data: ... / no answer)" | the vendor is not serving the configured feed, or is serving stale data | nothing: recovery is automatic and texted. If it lasts, check the vendor's status page |
| "... the configured feed may not be read (the setting is refused)" | `SGT_LIVE_FEED` asks for the consolidated feed before the switch is authorized, or is not a feed | remove the variable where it was set (the runner's secrets or `deploy/fly/fly.toml`) and restart inside a deploy window with no alert trade open. Nothing recovers by itself |
| nightly line "feed (feed-failure-v2): ... Positions unmonitored today" | the day's outage and the trades it touched | read those trades' settled figures, not their live estimates |

State on the runner: flag `feed_state` (empty = answering), `feed_last_outage`, audit events `feed_down` / `feed_back`,
`unmonitored` on the trade rows. The listener's log line at start: "live feed for the alert books: iex (iex-v0); by
role: short iex-v0, long setup iex-v0 (pinned), long entry quote iex-v0, long stop iex-v0, context iex-v0", or
"live feed REFUSED: ...". Each role has its own setting (`SGT_LIVE_FEED_<ROLE>`) and its own authorization in
`sgt.fast.live_feed`; the long book's setup candles are pinned to the free feed until its registered review ends.

Trial evaluator (reads only): `python /app/scripts/feed_trial_eval.py report` (add `--rehearsal` to read every
measure before the trial is complete; the output then says it is a rehearsal). It uses the listener's keys and sends
one request a second, on the diagnostic class of the request budget below. Run it outside 09:25 to 16:10 ET.

## The vendor's request allowance is shared (2026-12-10, `vendor-budget-v1`)

The data vendor counts requests per minute for the account's keys (200 on the plan on record). The listener, the
scheduled jobs and anything run by hand use the same keys, so every process on the runner builds its client through
`sgt.ops.vendor_budget`, which keeps one ledger (`reports/ops/vendor_budget.json`):

| Class | Who | What happens at the ceiling |
|---|---|---|
| `monitor` | the two books and the official-tape stop check | nothing: never held, only counted |
| `background` | research loops, settle, the execution model, charts, the pre-open check, model books | waits up to 20 s for the minute to move, then that one request fails (the job's own handling sees a failed request) |
| `diagnostic` | evaluators, the trial capture, the depth reading, checks by hand | waits up to 45 s, then fails; held 60 s after any vendor refusal; no ledger, no request |

Ceilings: jobs send while the host's last 60 s are under 60% of the limit, diagnostics under 30%; both also yield
when the vendor's own remaining count is low (another machine on the same keys shows there). After a vendor
refusal (HTTP 429) jobs are held until the vendor's reset time and diagnostics for a minute. A book's refused read
is not retried: its next pass is the retry, and two failed passes are a feed outage (section above).

- See it: `python /app/scripts/vendor_budget.py` (limit, last 60 s by class, today's peak minute, held and refused).
  The ledger is found through `SGT_HOME` (the data folder), so a command started from any directory shares it.
- A check by hand on the runner must use `vendor_budget.client("diagnostic", ...)` (or `fade_live.data_client(
  vendor_budget.DIAGNOSTIC)`), never a bare `httpx` client: a bare client is not held and can cost the books a look.
- The nightly report carries a "vendor requests" line only on a day something was refused or held back.
- Depth reading for review: `python /app/scripts/exec_depth.py report --rows` (outside 09:25 to 16:10 ET).

## LOCK-10 exit shadow (2026-12-10, `lock10-shadow-v1`)

Owner decision D9-A; registration `docs/findings/prereg_lock10_shadow_2026-12-10.md`. A record, not a rule: job
`lock10shadow` at 21:45 ET scores the forward record's events posted after 2026-12-10 20:08:39 ET with the unchanged
60-minute rule and the unchanged LOCK-10 exit, on the consolidated candles (research view) and on the free feed's
candles (what the live data could have shown). It writes only `reports/lock10_shadow/`.

| what you see | what it means | what to do |
|---|---|---|
| nightly line "LOCK-10 shadow (record only): N events since the 12-10 approval ..." | counts only, by design; outcomes are not printed before the reading | nothing |
| "... K waiting for candles" | the forward record or the free-feed read was not ready for K events; they are tried again the next night (three days, then the free-feed side is recorded as a failed read) | nothing unless it repeats for days |
| failed-job text "LOCK-10 exit shadow record" with `Frozen` in `reports/lock10_shadow/run.log` | `sgt.fast.exits` or the LOCK-10 parameters changed; the recorder refuses to follow | restore the exit code, or amend the registration with a date and update `lock_shadow.IMPL`; never edit rows |
| line "LOCK-10 shadow read at the 300-alert point: ..." | the forward record reached 300 trades; `evaluation.json` was written once and recording stopped | read `reports/lock10_shadow/evaluation.json`; any rule change is the owner's decision |

`python scripts/lock10_shadow.py status` prints counts. There is no command that prints outcomes before the
reading, and `events.jsonl` is not to be summarised by hand before it. To stop the record early: remove the crontab
line in a normal deploy; the file stays.

## The texts the owner receives (format of 2026-12-08)

Owner, 2026-12-08: "I should understand each message in approximately ten seconds." Every text answers: what happened,
which stock or book, what was gained or lost, what matters next, is anything needed. The detail that used to be in the
texts is on the site, word for word.

| Text | Built by | Carries | No longer carries (where it is now) |
|---|---|---|---|
| Entry (short, long) | `sgt.fast.brief.short_entry` / `long_entry` | stock, direction, about how many dollars, reference price and what it is, the recorded reason (a generic rule, said so), stop and time exit, material warnings, link | past win rates, tested payoff, beta split, filings history, social counts, chart reads, live record (the entry card, kept by `report_page.keep_card`: site, report page) |
| Exit | `sgt.fast.brief.exit_text` | estimated dollars and percent, why it closed, how the price is known, a warning when the price is old or untimed, the day so far, link | the stop arithmetic in parts, chart links |
| Stop found afterwards | `brief.exit_text(late=...)` | "reconstructed result", when the official tape crossed, how late it was booked, that the price is the rule's, what our feed last showed | (nothing dropped) |
| Correction | `sgt.fast.brief.correction` | the new result against the texted one, why, that the price is the rule's | |
| Nightly (20:50 ET) | `sgt.ops.day_brief.night` | result and record type, dollars by trading book, what is open, what needs the owner, broker paper line, link to the full report | RECORD, RESEARCH, every diagnostic line (`digest.build` in full: site, report page) |
| Midnight (00:05 ET) | `sgt.ops.day_brief.midnight` | final dollars by book, changes at the settle, the feed recorder's answer, link | the recorder's full check (`summary.build` in full: site, report page) |

Rules that hold for every text: a paper price is a reference or an estimate, never a fill; a result booked afterwards
is a "reconstructed result", never "closed at"; a stop is a trigger, never a limit on the loss; a past average is
never shown as a forecast; the reason given is the recorded one.

"Needs you" lines in the nightly text (since 2026-12-09, by class: table at the end): an action and a restriction are
texted every night while they stand. Only a historical notice that is the same as on an earlier night is named on one
"Earlier notices, unchanged" line instead of being repeated; it is texted in full again when its wording changes,
every 7 days while it stays, and every night when it is a failure that is not resolved. Limit: a notice whose only
change is a number is treated as unchanged until its repeat day; the report page has every line in full every night.

Fail-safe: if a short text cannot be built, a compact stand-in is texted and the fault is recorded (table at the end
of this section; until the evening of 2026-12-08 the full report was the substitute). If the report page cannot be
rebuilt, the text says so in place of the link.

The report page is `/<token>/report` (`sgt.ops.report_page`, served by `sgt.ops.chartserver` like the other three
pages: same secret path, same headers, GET and HEAD only). It is rebuilt by the nightly and the midnight job.

Added 2026-12-08 (evening), from the first review of the short texts:

| Case | What the owner is sent | Where it is recorded |
|---|---|---|
| A short text cannot be built (a fault in the wording) | A compact stand-in: the recorded figures and the details link (`brief.basic`); for the nightly report the head of the full report with every "needs you" line, in one part (`day_brief.night_basic`). The long card or the full report is only the last resort (the stand-in failed too, or the report page could not be rebuilt). | Job log, and an audit row `text_fallback`; the next nightly report lists them under "needs you" ("short texts FAILED to build (24h)"). |
| The carrier does not deliver a text Twilio accepted | The nightly report names every outbound text of the last 24 hours whose Twilio status is `undelivered` or `failed`, with its time and the carrier's error code; the midnight text leads with it when the nightly report itself was not delivered. A text 30 minutes old or older with no receipt from the carrier (Twilio status still `sent` or `queued`) is named as "no delivery receipt": whether it arrived is not known. A status list that cannot be read, or one cut at 400 messages, is said as such, never read as delivered. Since 2026-12-09: a failure is closed the same night when a text sent after it was delivered (a historical notice, said once); with no later delivered text it is an action and is carried (flag `delivery_open`) as "carrier failure first reported <day>" until a later text is confirmed delivered, then said once as resolved. | `sgt.ops.delivery`; one bounded read of Twilio's message list per report. Found on 2026-12-08: part 7 of 8 of the 12-07 report, error 30007 (carrier filtering), which nothing had reported. |
| A long setup is recorded "unpriceable" (site, nightly "long setups recorded, not opened" line) | Since 2026-12-09 the live paper long is priced from the IEX offer read at the booking. No usable quote (read failed, no offer, no shares shown, crossed, no time, older than 60 s: the owner's interim limit of 2026-12-09, 90 s before its deploy; the record's `age_limit_s` says which applied; see `docs/findings/long_offer_entry_corrections_2026-12-09.md` section 2) = the setup is recorded with status `over`, class `unpriceable` and the reason; no position, no text, never the candle close, not retried. The row's `priced` column holds what was read. Many in one session with "the quote request failed" points at the data API, not at the stocks. | `sgt.fast.long_quote.offer` (criteria), `sgt.fast.long_book.price_entry`. The settled replay is unaffected. |
| The nightly report or its text begins with "PREVIEW at HH:MM ET" | It was built before that day's close (a manual run, a verification render). Today's figures are not final, and two checks are deliberately not made: what the model books hold after the close, and the channel's alert count for the day. The scheduled 20:50 ET report is built after the close and never carries the label; if it does, the job ran at the wrong time or the exchange calendar is wrong. | `sgt.ops.digest.session_phase`, `preview_words`; tests/ops/test_digest_layout.py |
| A long's live estimate and its settled figure differ by more than the costs | Expected since 2026-12-09: the live estimate is priced at the offer (exit half of the modeled spread only, `long_trades.cost_rule`), the settled figure is the rule replay from the signal price on official candles. Two records, both kept; the texts name each. | `sgt.fast.est_costs` (`OFFER_RULE`), `long_book._score` |
| The nightly text's "needs you" block | Three headings since 2026-12-09 (`sgt.ops.needs`): Action required (failing, waiting or due; texted every night), Restriction active (a guard in force: a size hold, a pause; texted every night), Historical notice (over, or an alarm not tripped since; texted once, then named on an "earlier notices, unchanged" line). A line of no known shape is an action. Lines are whole sentences; a text over one part is split at line ends and then keeps its fullest wording. Model books that hold positions without an applied decision for one reason are one item (books by name, dollars in total, what happens next). The ETF price check and the ETF job that fails on it are one line (the job stays its own failure when it failed for another reason). | Full wording of every line, every night: the site's report page. |
| An exit is priced from a print 5 minutes old or older | The exit text leads with "closed on a STALE price", calls the estimate not reliable and claims no price move. The estimate, the settled replay and the execution model stay three separate records. | `brief.exit_text`; the threshold (`OLD_PRINT_S`, 300 s) words the text and decides nothing. |

To check delivery by hand (read-only, no numbers shown): `bash .claude/work/tools/ro.sh .claude/work/tools/delivery.py` lists each text since a date with Twilio's status.


## Optional model analysis: off by default (2026-12-14)

The per-trade reviews ("Luna"), the note re-reviews and the weeknight report ("Sol") are the only things that call
OpenAI. They explain closed paper trades; no order, size, stop or rule reads them (a test pins that nothing under
`sgt.fast`, `sgt.megacap`, `sgt.pilot`, `sgt.allocation`, `sgt.options`, `sgt.intraday`, `sgt.strategy`, `sgt.risk` or
`sgt.brokers` imports `sgt.ai` or reads its tables), so the switch changes no trade.

| State | What it is | What happens |
|---|---|---|
| OFF (default) | no file `reports/ai/ON` on the runner | no request to OpenAI from the listener's review loop (not even the hourly model check), none from the 22:58 ET job (it prints one line and ends with code 0), no bars request for a review, no retry of an earlier failed review; the key is not read. Earlier reviews, reports and the brain file stay as they are and stay on the site. The nightly line says `AI: analysis off (no requests)`; the journal page says the same in one sentence |
| ON | the file exists | as before 2026-12-14, with one difference: only a trade that closed, or a note that was saved, at or after the moment it was turned on is sent. Nothing that happened while it was off is caught up |

Turn it on, off, or read it (no deploy, no restart; takes effect within a minute; each use is written to
`reports/ai/switch.log`):

    fly ssh console -a sgt-runner -C "/app/deploy/entrypoint.sh ai on"
    fly ssh console -a sgt-runner -C "/app/deploy/entrypoint.sh ai off"
    fly ssh console -a sgt-runner -C "/app/deploy/entrypoint.sh ai state"

The check is made again at every single request (`sgt.ai.openai_api`), so turning it off in the middle of a run stops
the next request, and a review that was not sent is not counted as a failed attempt. The key itself (`openai_key`) is
not changed by the switch. What is measured: tokens a day in the ops flags `ai_tokens:<UTC date>` (requests of both
models together). Dollars are not measured here: they are on OpenAI's billing page.

## Stop looks of open shorts between the passes (2026-12-14, `stop-look-v2`)

**The mismatch.** The registered stop study (`prereg_fade_stop_slippage_2026-11-09`) triggers on the first print at or
over the stop level on the full tape and prices the cover over the 2 seconds after it. The live book polled the
one-exchange feed's last print once a pass, every 10 s. On all 15 live stops to 2026-12-14 the look that booked the
stop came a median 6.7 s (longest 17.9 s) after the feed's own first print over the level.

**The path, step by step.**

| Step | What happens | Where time goes |
|---|---|---|
| Feed update | the free feed is one exchange (IEX); its "latest trade" moves only when that exchange prints a round lot | on 2026-12-14, 0.8 to 4.3 s after the full tape's first trade over the level; once 322 s of silence before the print (SCAG 2026-11-23). Not ours to shorten on this feed |
| Polling | one request per open short for the latest trade | was once every 10 s; now every 2 s between passes |
| Processing | the request (about 0.1 to 0.4 s) and one small database read | unchanged |
| Decision | `fade._exit`: stop first, then the owner's NO, then the timer | at once, on the look's print |
| Exit reference | the print the look saw, never under the level (`max(last, level)`); a gap is booked in full | unchanged |

**What changed.** Between two passes the open shorts, and nothing else, are looked at every 2 s by the same exit
check (`fade.look_stops`, the listener's `looks_between_passes`). The stop level, the print that is read, the booked
price, the texts and the nightly official replay are exactly as before. Entries, qualification and the feed guard
stay in the pass.

**Bounds.**
- One last-print request per open short per look, and the looks slow down so these never exceed 60 a minute:
  1 or 2 open, every 2 s; 3 open, every 3 s; 6 open, every 6 s. With no short open there is one database read a
  pass and no request. On top of those 60: a short whose print is stale after a large move costs one halt judgement
  (one request) at most every 8 s, about 7 a minute per such short; and a close makes its own few requests once.
- Measured before the change (vendor ledger, 2026-12-14): the limit is 200 a minute by the vendor's own header;
  the day's busiest minute was 60 requests (34 monitoring, 26 background), no request was refused. The looks are
  monitoring requests (never held); background and diagnostic requests are the ones that wait when a minute is busy
  (`vendor_budget`: background sends under 120 in the last 60 s, diagnostic under 60).
- A halted stock's stale print is judged ("likely halted") once per 8 s for the looks in between, not once a look.
- A look that finds the same print writes nothing; the veto check is a read. No look runs while the feed is marked
  unavailable; a failed request is no price and no exit, and the next look or pass reads again.
- The feed-failure rule is untouched: a look's requests are not counted towards a pass's verdict
  (`Health.unnoted`), so "two failed passes" is judged on the passes' own requests, as before.

**What it does not give.** A look within 2 s of the full tape's crossing. That needs a consolidated real-time feed
(the vendor's paid tape, or a broker stream whose terms allow it); neither is read today. A halt gap is not touched
by any cadence: the first print after a halt can already be past the level (ESYN 2026-12-14: 1.71 before the halt,
2.07 at the reopening, level 1.932).

**The record.** Every live exit of a short now carries `stop_look` (JSON): the rule name, whether a pass or a look
between passes booked it, the seconds since the look before it, the number of looks and the longest gap between two
looks while it was open in that process. Earlier rows hold nothing there: their cadence was one look a pass.

## Entry looks of waiting shorts between the passes (2026-12-14, `entry-look-v1`)

**The mismatch.** The tested rule enters at the open of the registered minute (the first official 1-minute bar
starting at or after alert + 10 s). The live book looked for that minute's print once a pass, every 10 seconds (the
configured interval; not a measured bound on the delay), on the one-exchange feed. On the 64 live shorts on record
(2026-11-04 to 2026-12-14) its decision came a median 18.4 s after the minute began; the print it used was a median
12.9 s after it (`docs/findings/day_audit_2026-12-14.md`, section 7.1).

**What runs now.** Between two passes, a short that is waiting inside its registered minute is looked at every 2
seconds by the pass's own entry check (`fade.look_entries` -> `fade._enter`): the same gates, the same print, the
same reference, the same texts and records. The round looks at the open shorts first (`stop-look-v2`, at its own
pace, which entries never change), then at the waiting ones. An alert that arrives while nothing is open or waiting
starts the rounds without a database read (an in-memory counter of alert rows written).

**What did not change.** Which alerts are eligible, the registered minute, the 5-minute limit, the price band, the
borrow rule, the first-event rule, the size, the stop, the hold. An entry after the registered minute is still
record-only and is still decided by the pass.

**Bounds.** At most 30 last-print requests a minute for the entry looks of all waiting shorts together (2 waiting:
every 4 s; 3: every 6 s), beside the stop looks' 60 and the passes' own requests, all on the monitor class of the
shared vendor budget, which counts every consumer of the allowance. An entry look makes the quote request only: a
row whose borrow facts, news flags or beta are not yet on record is left to the pass. No entry look runs while the
feed is marked unavailable, and its requests are not counted towards a pass's feed verdict.

**The record.** `fade_trades.entry_look` (JSON), written with the entry and with a no-print or late-print skip: the
rule name, which look decided (`pass` or `between passes`), the registered minute's start, the source print's own
time, the decision time, the seconds from the minute's start to each and from the print to the decision, the looks
made, how many found no qualifying print, the seconds from the minute's start to the first look, the gap before
this look and the longest gap, and `waited`: whether the book had been waiting for a qualifying print or the print
was already on the feed at its first look. NULL on earlier rows; never backfilled. A record, never a rule.

**What it does not give.** A print the one-exchange feed does not have (a feed that is silent for the first 40
seconds of a minute still gives its first print after 40 seconds), the minute's official open, or any evidence that
a faster look earns more. Two seconds is a target: the interval is the wait plus the time the round takes.

**What production showed, and `entry-look-v2` (2026-12-15).** On the first five real rows carrying the record
(2026-12-15: two entries, three alerts that never printed) the looks ran every 2.0 to 2.1 s once they ran, and the
two exits carried `stop_look` with a longest gap of 2.1 and 2.7 s over 267 and 1,793 looks. But the FIRST check of
each minute came 0.7 to 8.4 s into it: `entry-look-v1` left a row whose news flags or beta were not on record to
the pass, and the pass reads those two gates only once the minute has begun, so every first check waited for the
next pass. No decision of that day was changed by it (neither entry had a print waiting that long). `entry-look-v2`:
a look makes that one news read and one beta read itself, through the pass's own entry check, once per row; a gate
that stays unknown after it is the pass's to read again, as before. A row without borrow facts is still left to
the pass. The reads are the ones the pass would have made a few seconds later, after the stop looks of the round.

**Reported every night.** On a day with such a record the nightly report carries one line, `looks`: how many
entries, how far into the minute their first check came, how long after the print they were decided, how many
waited for a print; alerts checked to the limit with no print; exits and the longest gap between two looks. Seconds
only. It describes the book's cadence on the one-exchange feed, not the full tape and not returns.

## Optional model analysis while off: what the nightly report watches (2026-12-15)

Owner: "Report any unexpected request or counter increase through normal monitoring; no further dedicated audit is
needed." and "distinguish: verified zero requests within a stated observation window; a detected request or token
increase; missing or incomplete monitoring evidence. Missing logs must not produce 'no requests'."

While the switch is off the nightly line comes from `sgt.ai.switch.off_watch`, which gives one of four answers:

| Answer | Words on the line | When |
|---|---|---|
| verified | "analysis off; no request and no counter change, <start> to <now> UTC (2 logs read in full, token counters; billing not visible)" | every log was there and was read from where the last check stopped; no line names the vendor's host; the counters' sum did not rise |
| detected | "⚠️ analysis is OFF, yet <window>: N request lines to the model vendor in the logs and/or the token counter rose by N (unexpected)" | said every night, never re-based, until the switch is turned on |
| incomplete | "⚠️ analysis off; request check incomplete for <window>: <which log, and why>. Not a confirmation of no requests ...; the watch starts again now" | a log is missing, unreadable, or shorter than at the last check |
| started | "analysis off; request watch started <time> UTC, first window in the next report" | the first report after the analysis went off |

The logs are the listener's (`reports/fast/listener.log`) and the nightly job's (`reports/insights/run.log`): the
two processes that can ask. The watch keeps the byte offset it has read to in each, so a night reads only what was
written since and a window has no gap however long it runs. Lines are counted, never kept or printed. It cannot
see the vendor's billing or a process that neither counts tokens nor writes one of these logs. A report that cannot
run the check at all says "request check could not be made (not a confirmation of no requests)".
Building the report only reads the watch; the nightly job stores its state once the report has been sent, so a
report that is built twice, or not sent, moves nothing.

## The evidence record (2026-12-15, `evidence-collector-v1`; record only)

**What it is.** A process of its own on the runner (`scripts/evidence_collector.py run`, lowest priority, restarted on
exit) that writes, for every alert the listener handles, WHEN each of the listener's own observations about it
first appeared: the book's status and reason at intake and at entry, the feed, the borrow facts, the news gate, the
every-alert context read (news, filings, StockTwits, Reddit), the beta, and the print and timing the entry used. It
is step 1 of `docs/findings/proposal_agent_council_2026-12-15.md` and feeds nothing: no book, gate, size, review or
study reads it.

**What it reads and writes.** The ops database, opened read-only, one poll a second: `alert_events` and an allowlist
of `fade_trades` columns (no exit, result or outcome column). It opens a connection for each poll and closes it (none is kept open, so the listener's own connections open and close as before); it starts with a clean environment (no trading secret); it makes no request to any vendor and writes only
`reports/evidence/`: `obs.<UTC day>.jsonl` (append-only lines), `cursor.json`, `status.json`, `switch.log`,
`collector.log` (starts and failures).

**The lines.** `event` (the alert: stock, kind, posting time, receipt time, the book's intake status and reason, how
long after receipt the collector saw it, and whether it is watched), `obs` (one source's values, `at` = when the
collector first saw them, `after_receipt_s`, `system_at` = the listener's own time where the row has one,
`baseline` = already on the row at the first look), `close` (the watch ended after 660 s: which sources were seen
and which never), `gap` and `note`. Every alert is in it, entered or refused or not a tested kind, with the book's
own reason; an alert the book gave no row has an `event` line only. Headline text is not copied: its length and a
digest are. Whether the news vendor's terms allow the text to be kept apart or sent on is unresolved (its agreement
was not readable on 2026-12-15); filings are public (sec.gov: "may be copied or further distributed").

**No outcome, and what that does not cover.** No exit or result column is read. Once a row says how a trade ended, the
book's status and reason are never read again; every other source goes on being read to the watch's ordinary end,
and the watch closes with its ordinary line at its ordinary time. A trade's end can still be INFERRED from what is
missing in two cases, both needing a stretch without looks: the first look at a row came after its end (no status
line exists at all), or entry and end both fell between two looks. Every such stretch is on the record by a rule
that does not depend on an outcome: a watch seen late is marked so at its start, and a gap over 5 seconds writes a
`look_gap` line on every watch it crossed. `pack` marks those watches not usable. Left open: an entry and an end
inside one gap of under 5 seconds.

**Never backfilled.** A value is stamped when the collector saw it, never earlier. An alert whose window passed
while the collector was down, or that arrived while it was off, is recorded as not collected (or counted in a `gap`
line) and nothing about it is gathered afterwards. "What was available by a deadline" is derived on request
(`evidence_collector.py pack EVENT SECONDS`) and never stored. A pack lists what was available and, in ONE list,
what was not: whether a source turned up later is information from after the deadline and is not given.

**The context read's own record (`ctx-meta-v1`).** The listener's every-alert read now also stores `ctx_meta` on the
alert's row: when it asked, which sources answered and in how many seconds, the news items' publication and update
times (ids and digests, no text) and the filings' acceptance times and accession numbers. That is what lets "published
before the alert" be told from "found by us afterwards". A record: nothing reads it to decide.

**Bounds and the switch.** 64 alerts watched at once (beyond that: "not watched: at capacity"), 20 MB a day and 500
MB in all (then it stops writing and says so; it never deletes). Off: `fly ssh console -a sgt-runner -C
"/app/deploy/entrypoint.sh evidence off"` (the file `reports/evidence/OFF`; read at every poll, no restart); `on`,
`state`, `status` the same way. The nightly report carries one line: the day's alerts, watched and observations, or
that the collector is off, has stopped reporting, was at capacity, or stopped writing.

**What it is not.** Evidence that any of this predicts anything. Request and response times exist for the context
read only; the news gate, the beta read and the quote are recorded by when their result appeared (and the quote by
its print time and decision time), not by their request times.


## Checks the runner completes by itself (2026-12-15, `early-review-v1`)

Owner 2026-12-15: "Automate the remaining checks on the runner so they complete without an open chat or another
monitor." Four items. Each reads records the books and the collector write anyway: none waits for, asks for or causes
a trade. State is in the `flags` table of the operations database, so a restart loses nothing.

| Item | Trigger (existing job) | Complete when | Where it is said |
|---|---|---|---|
| Registered first-25 short review | `job execledger` 21:25 ET, chained step `sms_control.py followups` (log `reports/followups/run.log`); caught up by the 20:50 report job | the ledger holds 25 qualifying trades: result saved to `reports/followups/first25_short.json` and the report page, one text queued | one text (below); a line in the nightly report until the text is closed |
| Evidence capture in regular hours | nightly report 20:50 ET (`followups.evidence` -> `sgt.evidence.verify`) | one regular-hours alert and one TRADED alert watched to the ordinary end, every watched alert equal to the database's, no column outside the allowlist, no outcome state, collector running | nightly report, once, with the collector's reads, failures, CPU and memory since its last start |
| First entry under the newest entry check | nightly report 20:50 ET (`followups.entry_look`) | the first entered short from session 2026-12-16 whose `entry_look` carries `fade.ENTRY_LOOK_RULE` | nightly report, once, with its timing |
| First verified analysis-off window | nightly report 20:50 ET (the AI line's own answer) | `switch.off_check` answers "verified" ("started" and "incomplete" are not that) | nightly report, once |

**The first-25 text.** `sgt.ops.early_review` reads `exec_book.early("short")`: the plain mean of the first 25 trades of
the registered sample, never the all-trades mean that `exec_book.review` shows while it collects. The recommendation
follows from that one number and the registered -5% line; no later trade and no other study is read. Under the line
it asks the pause question and names the exact command (`PAUSE SHORTS`, below); nothing is paused by the runner. A check that cannot be completed (the review's state and the average disagree, a result that is not a
plausible fraction, a ledger that lost its trades) gives no number: the fault is kept and one notice is texted,
however many nights it fails. A trade priced later that changes the first 25 is read again; a text follows only if the
conclusion changed (at most 3 corrections).

**Sent once, receipt followed** (`sgt.ops.tracked_text`; reworked 2026-12-16). The text is queued under a key that
can be queued once, ever. The every-minute job (`sms_control.py poll`) writes "sending" before the request leaves, so
two jobs cannot both send and a job killed mid-send does not send again.

How a send is looked up. The carrier's answer to the request holds its own id of the message it created; that id is
kept in the text's state (not in the audit) and the message is read BY IT (`Sms.fetch`, one exact record). The
carrier documents no idempotency key for creating a message (Twilio, Message resource and "Requests to Twilio", read
2026-12-16), so a request that got no answer cannot simply be repeated.

| What happened at the send | State | What follows |
|---|---|---|
| answered, message created | `sent` | read by its id until `delivered` / `read` (done) or `failed` / `undelivered` |
| refused (HTTP 4xx) | `retry` | no message was created: sent again after 5 min |
| no answer: timeout, broken connection, HTTP 5xx, the job died | `unknown` | reconciled against the carrier's list of messages to the owner (`Sms.listed`), found by the text's own words; reported every night while unknown |

A text is sent again ONLY on evidence that the attempt before cannot deliver any more, 3 attempts at most: (1) the
gateway refused it; (2) the carrier's final verdict is `failed` or `undelivered`; (3) for an `unknown` attempt: every
request carries the carrier's `ValidityPeriod` of 15 minutes ("If a queued Message exceeds the validity_period, the
Message is not sent"), and 30 minutes after that limit the carrier's WHOLE list (no further page) still holds no
message with these words. "Not in the list" by itself, an unreadable list, or a list that is not whole never sends
anything. An accepted text with no verdict is closed after 24 hours as "no receipt"; an unknown attempt that could not
be reconciled is closed as "unresolved". Neither is sent again; the nightly report names both.

The trade-off that remains: rule (3) rests on the carrier's list being complete 30 minutes after the limit, which the
carrier does not document. If a created message appeared later than that, the owner would get the text twice. In the
other direction, a text closed as "unresolved" or "no receipt" may never have arrived and is not sent again: the
result is then in the nightly report and on the report page only. The site's link is put in at the send and is not
stored.

**Self-test of that path.** A test text queued under a key `selftest_<date>` is reported in the same nightly block:
done when the carrier's receipt says delivered (with the send time and the receipt time), a fault when it failed or
its delivery is not known. The nightly text carries one sentence for either.

**Pausing new alert shorts only** (owner 2026-12-16). Text `PAUSE SHORTS`: no new alert-short entries from then on. No
code is asked (it only reduces exposure). Open shorts keep their stops and timers; the long book, the model books and
the global pause are untouched. `RESUME SHORTS` texts a 6-digit code; `RESUME SHORTS <code>` allows new shorts again.
The command sets the short book's own switch (`fade_off` in the `flags` table), so every report already names the
state, an alert refused meanwhile is recorded as "book off", is still scored by the forward record and is still seen
by the long book. `PAUSE` / `RESUME` are unchanged and independent: `RESUME` does not undo `PAUSE SHORTS`, and a
`RESUME SHORTS` code cannot resume all trading. `STATUS` shows the scoped pause. Nothing pauses by itself.

**Hand commands on the runner run as the job user** (owner 2026-12-16). A `fly ssh` session is root; every job is the
user `sgt`. Twice a root hand command left state the jobs could not write (2026-12-14 a link file, 2026-12-16 a report
folder). Run a hand command as `/app/deploy/entrypoint.sh as-job <command...>`: the WHOLE command (also its `mkdir`)
runs as the job user in the volume's folder, and nothing else is made or re-owned. Python refuses the mistake by
itself: `OpsStore` checks who owns the place before it creates or migrates anything and raises `WrongUser` when the
process is root and the place is the job user's (`sgt.core.runas`).

**A fault** in one of the three nightly checks (the record differs from the database, an outcome in the record, the
collector stopped, a real entry without the new record, a request seen while analysis is off) is in the nightly report
every night it stands and is texted once per item. A check that has not happened yet is one "waiting" line.

**Reading the state by hand** (read-only): flags `followups`, `early_review:short`, `tracked_text_open`,
`tracked_text:<key>`; audit events `followup_complete`, `early_review_read`, `early_review_failed`, `tracked_text`.
