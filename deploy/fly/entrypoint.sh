#!/bin/sh
# Entry point for the Fly runner. `entrypoint.sh` = boot (catch-up once, then cron);
# `entrypoint.sh job <name>` = one scheduled job, output appended to its log on the volume.
set -eu
# Fly mounts the volume root-owned: fix ownership once, then re-exec unprivileged (uid 10001).
if [ "$(id -u)" = "0" ]; then
  # `as-job` (below) only drops to the job user: the ownership repair is for the boot, never a cleanup after a hand command
  if [ "${1:-}" != "as-job" ]; then mkdir -p "${SGT_HOME:?}" && chown -R sgt:sgt "$SGT_HOME"; fi
  exec setpriv --reuid=sgt --regid=sgt --init-groups "$0" "$@"
fi
cd "${SGT_HOME:?}"
# Hand commands (owner 2026-12-16: "use the job-user wrapper consistently and check ownership before mutations").
# `entrypoint.sh as-job <command...>` runs the WHOLE command as the job user, in the volume's folder: a `fly ssh`
# session is root, and a root `mkdir` or a root python left state the jobs could not write (2026-12-14, 2026-12-16).
# Nothing else is done here: no folder is made, no ownership is changed. Python refuses the same mistake by itself
# (sgt.core.runas).
if [ "${1:-}" = "as-job" ]; then
  shift
  [ "$#" -gt 0 ] || { echo "usage: entrypoint.sh as-job <command...>" >&2; exit 2; }
  exec "$@"
fi
mkdir -p reports/feed_trial reports/options_recorder reports/options_book reports/pilot_paper reports/long_paper reports/noise_area_forward reports/megacap_forward reports/megacap_ext reports/forward reports/rebalance reports/ops reports/fast reports/alert_fade reports/fade_challengers reports/fade_exits reports/fade_hold reports/fade_brain reports/fade_tod reports/learning reports/fade_confsize reports/megacap_overlay reports/fade_pricesize reports/fade_calmskip reports/fade_volup reports/fade_evsize reports/insights data/alpaca data/etf_yf data/borrow reports/early_alert_forward reports/borrow_scan

run() {  # run <log> <cmd...>: timestamped, exit code recorded, never silent
  log="$1"; shift
  echo "=== $(date '+%F %T %Z') $*" >> "$log"
  if "$@" >> "$log" 2>&1; then rc=0; else rc=$?; fi
  if [ "$rc" -ne 0 ]; then
    echo "!!! exit $rc" >> "$log"
    python /app/scripts/ops_notify.py "${JOB:-job}" --log "$log" \
      >> "$log" 2>&1 || echo "!!! alert failed" >> "$log"
  fi
  return "$rc"
}

optstep() {  # optstep <step>: one step of the options data recorder; logged like run(), never texted, never fails the job
  { echo "=== $(date '+%F %T %Z') python /app/scripts/options_recorder.py $1"
    python /app/scripts/options_recorder.py "$1" || echo "!!! exit $?"; } >> reports/options_recorder/run.log 2>&1
}

optbook_due() {  # false only when the options book's own note names a next acting session after today (2026-12-18)
  # reports/options_book/step_on holds "daily" (a contract is held: mark and exit every session) or the date of the
  # next entry session. No note, an unreadable one, or a date that is today or past: the step runs (fail open).
  on=$(cat reports/options_book/step_on 2>/dev/null) || return 0
  case "$on" in
    [0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]) ! expr "$on" \> "$(TZ=America/New_York date +%F)" > /dev/null ;;
    *) return 0 ;;
  esac
}

optdrill_due() {  # true only while a machinery drill is unfinished: a plan file and no done marker (2026-12-19)
  [ -f reports/options_book/drill/plan.json ] && [ ! -f reports/options_book/drill/done ]
}

quietstep() {  # quietstep <folder> <script> <step>: logged like run(), never texted, never fails the job (2026-12-18)
  # The simulated options book and the broker-paper rehearsal: a failed step is "!!! exit" in the folder's run.log,
  # which the nightly report lists; neither holds real money, so neither pages.
  { echo "=== $(date '+%F %T %Z') python /app/scripts/$2 $3"
    python "/app/scripts/$2" "$3" || echo "!!! exit $?"; } >> "reports/$1/run.log" 2>&1
}

trialstep() {  # trialstep <step>: the full-tape trial capture; logged like run(), never texted, never fails the job
  # Inactive (no ON file, or an OFF file): nothing is started at all, not even python, and nothing is logged.
  if [ ! -f reports/feed_trial/ON ] || [ -f reports/feed_trial/OFF ]; then return 0; fi
  { echo "=== $(date '+%F %T %Z') python /app/scripts/feed_trial.py $1"
    nice -n 19 python /app/scripts/feed_trial.py "$1" || echo "!!! exit $?"; } >> reports/feed_trial/run.log 2>&1
}

# Read-only broker links (owner 2026-12-05; sgt.brokers.connect.runner). `entrypoint.sh brokerlink <action> [broker]`
# is what the Mac's broker_setup.py runs here over `fly ssh`: adopt (a hand-over arrives on standard input and is never
# echoed), revoke, state. Its lines go back to the caller and to the link's own log; a refusal is the caller's answer,
# not a failed job, so nothing is texted from here. The scheduled check is `job brokerlink` below.
if [ "${1:-}" = "brokerlink" ]; then
  shift
  mkdir -p reports/brokers
  echo "=== $(date '+%F %T %Z') broker_runner $*" >> reports/brokers/run.log
  if out=$(python /app/scripts/broker_runner.py "$@" 2>&1); then rc=0; else rc=$?; fi
  printf '%s\n' "$out" | tee -a reports/brokers/run.log
  # not the failure marker of a scheduled job (the nightly report counts those): this ran by hand and its answer
  # went to the caller
  [ "$rc" -eq 0 ] || echo "--- ended with code $rc (answered to the caller; not a scheduled job)" >> reports/brokers/run.log
  # 2026-12-06 (owner: "avoid leaving a successful weekend connection apparently disconnected until Monday"): the
  # Books page is a built file, so it is built again after anything that can change a link. The answer above has
  # already gone to the caller; the build is read-only, writes one file in one step, and its outcome is its own job's.
  case "${1:-}" in
    adopt|forget|revoke|check) "$0" job books >/dev/null 2>&1 || true ;;
  esac
  exit "$rc"
fi

# Optional model analysis (owner 2026-12-14; sgt.ai.switch): OFF unless the file reports/ai/ON exists. This is the
# one place to turn it on or off by hand: `entrypoint.sh ai on|off|state`. No deploy, no restart; every use is logged.
if [ "${1:-}" = "ai" ]; then
  mkdir -p reports/ai
  case "${2:-state}" in on|off|state) ;; *) echo "usage: entrypoint.sh ai on|off|state"; exit 2 ;; esac
  if out=$(python -m sgt.ai.switch "${2:-state}" 2>&1); then rc=0; else rc=$?; fi
  echo "=== $(date '+%F %T %Z') ai ${2:-state}: $out" >> reports/ai/switch.log
  printf '%s\n' "$out"
  exit "$rc"
fi

# Evidence collector (owner 2026-12-15; sgt.evidence.collector): record only. `entrypoint.sh evidence on|off|state|status`
# is the one place to switch it by hand; off = the file reports/evidence/OFF, read at every poll (no restart).
if [ "${1:-}" = "evidence" ]; then
  mkdir -p reports/evidence
  case "${2:-state}" in on|off|state|status) ;; *) echo "usage: entrypoint.sh evidence on|off|state|status"; exit 2 ;; esac
  if out=$(python /app/scripts/evidence_collector.py "${2:-state}" 2>&1); then rc=0; else rc=$?; fi
  case "${2:-state}" in on|off) echo "=== $(date '+%F %T %Z') evidence ${2}: $out" >> reports/evidence/switch.log ;; esac
  printf '%s\n' "$out"
  exit "$rc"
fi

if [ "${1:-}" = "job" ]; then
  JOB="${2:-}"                                  # names the job in plain-English failure texts (ops_notify)
  case "${2:-}" in
    megacap)   run reports/megacap_forward/run.log python /app/scripts/megacap_forward.py auto
               run reports/ops/run.log python /app/scripts/sms_control.py megacap ;;
    # Adversarial pass 1 (F-10): train the current month's models in the morning, so the 15:50 live run on the first
    # session of a month finds them (the evening batch used to be the only trainer). Idempotent: "models exist".
    megacapretrain) run reports/megacap_forward/run.log python /app/scripts/megacap_forward.py retrain --month "$(date +%Y-%m)"
               if [ -d reports/megacap_ext/models ]; then
                 run reports/megacap_ext/run.log python /app/scripts/megacap_forward.py retrain --set ext --month "$(date +%Y-%m)"
               fi ;;
    # Adversarial pass 4 (P4-4): under set -e a failure in the six-name set used to skip the ext set; run() already
    # logs and texts every failure, so continue to the independent ext decision.
    megacaplive) run reports/megacap_forward/run.log python /app/scripts/megacap_forward.py decide || true
               # 2026-12-02 (owner): a valid decision is not applied until its book orders are written. The six-name
               # step gets one early try here (a failure is printed, not texted: the full pass below retries it).
               run reports/ops/run.log python /app/scripts/sms_control.py modelbooksfirst || true
               # 2026-12-02: the 15-name decision used to be guarded by the MONTH's model file. On 2026-12-01 that
               # file was missing (the monthly retrain had been killed for memory), so the block was skipped, the two
               # book steps with it: both books kept the calls of 11-30 through the close with no decision for the
               # day, the failure of 11-13 by another path. The guard is only "the 15-name set is installed" (the
               # same test megacapretrain uses). With no model the decision fails loudly (logged, texted).
               if [ -d reports/megacap_ext/models ]; then
                 # Audit 2026-11-21 (D-3): under set -e a failed ext decision ended the job here, before the book
                 # steps, which are the steps that CLOSE what a book holds when today has no live decision (owner
                 # 2026-11-16, after exactly this on 11-13). run() has logged and texted the failure; go on.
                 run reports/megacap_ext/run.log python /app/scripts/megacap_forward.py decide --set ext || true
               fi
               # All three book steps, always (also when the 15-name set is not installed: its step then prints one
               # line). Inside the last ten minutes of the session a step that raises is retried every 15 s until it
               # succeeds; what still fails at the end is not marked done: with a valid decision the calls it does not
               # renew are closed, the rest is named and texted (sms_control.cmd_model_books). Without a live 15-name
               # decision the long-call book writes no order and closes (it trades only when both sets decided live).
               run reports/ops/run.log python /app/scripts/sms_control.py modelbooks ;;
    # Audit 2026-11-21 (D-2), 12:50 ET: only the book steps, no decision. On a half day there is no live decision,
    # so each step closes what its book holds at that day's 13:00 close (owner 2026-11-16: a one-day call that is not
    # renewed is not a position). On a full day 12:50 is outside the live slot and each step only prints a line.
    megacaphalf) run reports/ops/run.log python /app/scripts/sms_control.py modelbooks ;;
    # 2026-12-02: after the close (16:05; 13:05 on a half day), text once when a model book holds calls that no
    # applied live decision of the day backs, with the dollars held. Report only: it closes nothing.
    lifecycle) run reports/ops/run.log python /app/scripts/sms_control.py lifecycle ;;
    # 2026-12-02 (owner: next-open recovery adopted for the paper model books): before the open (09:20 and 09:24 ET),
    # a book that came out of the last session holding calls no applied live decision backs has what is not renewed
    # closed at today's official open. Writes only between 09:15 and 09:28 ET; once per book and session; a flag
    # named model_recovery_off makes it report only.
    modelrecover) run reports/ops/run.log python /app/scripts/sms_control.py modelrecover ;;
    # Options data recorder (2026-12-02; docs/findings/options_arm_plan_2026-12-02.md, Stage 2): feasibility and data
    # quality only, GET requests, no order, no option price kept. Like the SMS poll it never texts: a failed step is
    # logged ("!!! exit") and listed by the nightly report, which reads every reports/*/run.log. A file named OFF in
    # reports/options_recorder stops it at the next run.
    # Full-tape trial capture (2026-12-04; proposal_realtime_feed_shadow_2026-11-27.md section 5 and its amendment).
    # INACTIVE unless a file named ON is in reports/feed_trial (the owner's go, after the entitlement) and no file
    # named OFF is: without ON it makes no request. A separate process at the lowest priority, its own files, the
    # operations database opened read-only. It never texts; the nightly report carries its health line.
    feedtrial) trialstep run ;;
    optprepare) optstep prepare ;;
    optcapture) optstep capture ;;
    optafter)   optstep after ;;
    # Simulated options book (owner brief 2026-12-18; sgt.options.tom_call): one strategy, a SPY call over the
    # turn-of-month window, priced on the option chain the read-only Schwab link serves. GET requests only; no order
    # is sent anywhere. `step` runs once a minute in the last five minutes of the session (it acts on entry, exit and
    # mark sessions and is idempotent); `report` rewrites reports/options_book/book.json, which the Books page reads.
    # A file named OFF in reports/options_book stops the step at the next run.
    optionsbook) if optbook_due; then quietstep options_book options_book.py step; fi ;;
    optionsbookreport) quietstep options_book options_book.py report ;;
    # Machinery drill of the options book (owner brief #69, 2026-12-19; sgt.options.drill): the same step code on a
    # synthetic entry / exit pair, live quotes, its OWN ledger under reports/options_book/drill, labelled a drill
    # everywhere and never counted as performance. Started by hand (`options_book.py drill-start`); while no drill is
    # unfinished this job does not start the interpreter. The after-close run rewrites the drill's report so its
    # session checks get their answer, and marks the drill finished once its exit session has closed.
    optionsdrill) if optdrill_due; then quietstep options_book options_book.py drill-step; fi ;;
    # Execution rehearsal at the broker PAPER venue (owner brief 2026-12-18; scripts/pilot_paper.py): the real-money
    # pilot's own code (sgt.pilot.executor + book_real) for the turn-of-month book, against the paper venue, in its own
    # ledger file. Paper orders only: the module refuses any host but the paper one. `pilotpapercheck` is the
    # order-lifecycle check, started by hand inside a session. A file named OFF in reports/pilot_paper stops all three.
    # `pilotpaper` (the pass that holds the turn-of-month position) is not in the crontab and refuses a paper account
    # that holds SPY or IEF for another record (the monthly 60/40 paper rebalance plans from that account).
    pilotpaper) quietstep pilot_paper pilot_paper.py run ;;
    pilotpaperstate) quietstep pilot_paper pilot_paper.py state ;;
    pilotpapercheck) quietstep pilot_paper pilot_paper.py check ;;
    # Megacap long stock picks at the broker PAPER venue (owner brief 2026-12-19 #70; scripts/long_paper.py): the
    # simulated book's own orders, sent as paper orders minutes before the close, recorded from intended order to
    # reconciliation and laid beside the simulated book. It decides nothing. Without a paper account of its own it
    # runs in plan mode (intended orders only, nothing sent). A file named OFF in reports/long_paper stops both.
    longpaper) quietstep long_paper long_paper.py run ;;
    longpaperstate) quietstep long_paper long_paper.py state ;;
    megacapext) run reports/megacap_ext/run.log python /app/scripts/megacap_forward.py auto --set ext
               run reports/ops/run.log python /app/scripts/sms_control.py megacapext ;;
    etf)       run reports/forward/run.log python /app/scripts/forward_paper.py refresh || true
               run reports/forward/run.log python /app/scripts/forward_paper.py snapshot
               run reports/forward/run.log python /app/scripts/forward_paper.py evaluate ;;
    rebalance) run reports/rebalance/run.log python /app/scripts/rebalance_passive.py --execute \
                 --max-order-notional "${SGT_MAX_ORDER_NOTIONAL:-75000}" ;;
    # SMS control (2026-11-02). The per-minute poll logs only when it acts or fails, and never pages
    # (a Twilio outage would page every minute); failures surface in the daily digest instead.
    sms)       python /app/scripts/sms_control.py poll >> reports/ops/poll.log 2>&1 || \
                 { echo "=== $(date '+%F %T %Z') poll"; echo "!!! exit"; } >> reports/ops/poll.log ;;
    tom)       run reports/ops/run.log python /app/scripts/sms_control.py tom ;;
    etfbook)   run reports/ops/run.log python /app/scripts/sms_control.py etf ;;
    digest)    run reports/ops/run.log python /app/scripts/sms_control.py digest ;;
    # Fast alert-fade book (2026-11-03): official results from SIP bars before the digest.
    fadesettle) run reports/fast/run.log python /app/scripts/fade_live.py settle ;;
    # Plan 2026-11-04: IBKR borrow snapshots (W1) and the decisive forward research record on the runner (W2).
    borrow)    run reports/fast/borrow.log python /app/scripts/fade_live.py borrow ;;
    # 2026-11-18 (prereg_early_alert_fade_forward): after the record, the early-alert test's count (decided once at 300).
    fadeforward) run reports/alert_fade/run.log python /app/scripts/alert_fade_forward.py --no-telegram
               run reports/early_alert_forward/run.log python /app/scripts/early_alert_forward.py night
               # 2026-12-25 (prereg_fade_high_fee): counts only until 60 high-fee alerts; then the read, once.
               run reports/alert_fade/high_fee_read.log python /app/scripts/fade_high_fee_read.py ;;
    # 2026-11-18 (prereg_borrow_scan_forward): the stock-loan list as a scanner; events of finished sessions, counts only.
    borrowscan) run reports/borrow_scan/run.log python /app/scripts/borrow_scan.py record ;;
    # 2026-11-19 (prereg_noise_area_forward; owner: "Record forward"): the frozen intraday trend rule on SPY and QQQ,
    # scored on finished sessions. A ledger and one summary line: no order, no text.
    noiseforward) run reports/noise_area_forward/run.log python /app/scripts/noise_area_forward.py record ;;
    feedshadow) mkdir -p reports/feed_shadow
                run reports/feed_shadow/run.log python /app/scripts/feed_shadow.py compare ;;
    # 2026-12-15 (owner: "Text me the first-25 result automatically when ready"): after the append, in its own step and
    # its own log, the registered first-25 short review is read when the ledger holds 25 qualifying trades
    # (sgt.ops.early_review; once, its text sent by the every-minute job). It runs whatever the append returned (the
    # ledger of earlier nights stands) and never changes the job's exit code.
    execledger) mkdir -p reports/exec_model reports/followups
               led=0     # not "rc": run() sets that name itself
               run reports/exec_model/run.log python /app/scripts/exec_ledger.py --append reports/exec_model/ledger.jsonl || led=$?
               run reports/followups/run.log python /app/scripts/sms_control.py followups || true
               exit "$led" ;;
    # 2026-12-01 (print_eligibility_audit_2026-11-30, option A): the same model beside the ledger with the average-price
    # cleaning read per tape. Diagnostic only: it reads the ledger and the ops database read-only and writes its own file.
    execparallel) mkdir -p reports/exec_parallel
               run reports/exec_parallel/run.log python /app/scripts/exec_parallel.py nightly ;;
    # 2026-11-30 (prereg_short_price_test_limit_2026-11-22, Amendment 3): the sealed variant short-ssr-limit-v1, after
    # the ledger's append, in its own step and its own file; a failure here cannot touch the ledger. Counts only in its log.
    ssrlimit)  mkdir -p reports/ssr_limit
               run reports/ssr_limit/run.log python /app/scripts/ssr_limit.py nightly ;;
    fadechallengers) run reports/fade_challengers/run.log python /app/scripts/fade_challengers.py shadow ;;
    fadeexits) run reports/fade_exits/run.log python /app/scripts/fade_exits.py shadow ;;
    fadehold)  run reports/fade_hold/run.log python /app/scripts/fade_exits.py shadow --study hold ;;
    fadebrain) run reports/fade_brain/run.log python /app/scripts/fade_brain_study.py shadow ;;
    fadetod)   run reports/fade_tod/run.log python /app/scripts/fade_tod_study.py shadow ;;
    fadeconfsize) run reports/fade_confsize/run.log python /app/scripts/fade_confsize_study.py shadow ;;
    fadepricesize) run reports/fade_pricesize/run.log python /app/scripts/fade_pricesize_study.py shadow ;;
    lock10shadow) mkdir -p reports/lock10_shadow
               run reports/lock10_shadow/run.log python /app/scripts/lock10_shadow.py record ;;
    analyst) run reports/insights/run.log python /app/scripts/trade_analyst.py ;;
    fadevol) run reports/fade_calmskip/run.log python /app/scripts/fade_volsize_study.py shadow ;;
    # 2026-12-16 (owner: clarification_forward_borrow_split_2026-11-25 accepted with extension E1): the forward record
    # by exclusion flag, read ONCE at amendment F1's decision point. One line in its log every night until then; no
    # label, count or average is computed before the read is due. Read-only on the ops database; writes its own folder.
    forwardsplit) mkdir -p reports/forward_split
               run reports/forward_split/run.log python /app/scripts/forward_split.py ;;
    megacapoverlay) run reports/megacap_overlay/run.log python /app/scripts/megacap_overlay.py shadow ;;
    learning)  run reports/learning/run.log python /app/scripts/learning_report.py ;;
    # Live pilot (2026-11-05): real 60/40 + turn-of-month at Schwab; a no-op unless SGT_PILOT_SCHWAB=1.
    pilotbook) run reports/ops/pilot.log python /app/scripts/sms_control.py pilot ;;
    # Fade Tape chart page (2026-11-05): rebuilt from the ops DB + SIP bars; served by sgt.ops.chartserver.
    charts)    run reports/charts/run.log python /app/scripts/trade_charts.py --out reports/charts/fade_tape.html ;;
    # Replay lab page (2026-11-17, owner decision 5): every alerted stock of the last two sessions replayed with the
    # books' own rules; served by sgt.ops.chartserver at /<token>/lab. Read-only: bars in, one file out.
    lab)       run reports/charts/run.log python /app/scripts/lab.py --site --out reports/charts/lab.html ;;
    # Books page (owner 2026-12-05): what every book holds now, what it traded, how each position changed; served by
    # sgt.ops.chartserver at /<token>/books. Read-only on the operations database, no network: one file out.
    books)     run reports/charts/run.log python /app/scripts/books_page.py --out reports/charts/books.html ;;
    # Desk page (owner 2026-12-23): every recent alert step by step (heard, rules, quote, traded, result) with the
    # recorded reason where it stopped; served at /<token>/desk. Read-only on the operations database, no network.
    desk)      run reports/charts/run.log python /app/scripts/desk_page.py --out reports/charts/desk.html ;;
    # Read-only broker links (owner 2026-12-05): verify, and so renew, every link handed to this machine; write what
    # was found (no secret) for the site and the nightly report. With no link it writes "not linked" and asks no
    # broker anything. It sends GET requests and a broker's own token request only: no order call exists in it.
    brokerlink) mkdir -p reports/brokers; run reports/brokers/run.log python /app/scripts/broker_runner.py check
               # the page shows what this check found now, not at the next weekday build (2026-12-06)
               "$0" job books || true ;;
    # Schwab market data, measured read-only inside the session (owner 2026-12-13): what the linked sign-in serves
    # (real-time flag, sizes, venue ids, trade recency against the feed in use, minute candles). GET only; one small
    # record a run under reports/brokers/schwab_data; a line in the nightly report; ends by itself (END in the module).
    schwabdata) mkdir -p reports/brokers; run reports/brokers/run.log python /app/scripts/broker_runner.py data ;;
    # Midnight day summary (owner request 2026-11-05): trades, count, $ made/lost, $ traded.
    summary)   run reports/ops/run.log python /app/scripts/sms_control.py summary ;;
    preflight) run reports/ops/run.log python /app/scripts/preflight.py ;;
    weekly)    run reports/ops/run.log python /app/scripts/sms_control.py weekly ;;
    # One-off, by hand (2026-11-15): per-symbol dollars for sessions marked before book_legs existed. Not in cron.
    booklegs)  run reports/ops/run.log python /app/scripts/sms_control.py booklegs ;;
    *) echo "unknown job ${2:-}" >&2; exit 2 ;;
  esac
  exit $?
fi

# Boot: catch up anything missed while the machine was down, then hand over to cron.
"$0" job megacap || true
# 2026-12-02: the three book steps too. A restart inside the last ten minutes of a session (the 15:50 job killed, or
# missed because the machine was down at 15:50) used to leave the 15-name and long-call books untouched: only the
# six-name step runs above. Outside the live slot each step prints one line and writes nothing.
"$0" job megacaphalf || true
# 2026-12-02: and the next-open recovery, for a machine that was down at 09:20. Outside 09:15 to 09:28 ET of a
# session it writes nothing (it says so when a book needed it and the window has passed).
"$0" job modelrecover || true
# 2026-12-04: the trial capture again after a restart inside a session, in the background (it runs to the close).
# Without its ON file it prints one line and ends at once.
( ( "$0" job feedtrial || true ) & )         # detached twice: it is nobody's child to reap when it ends
# Fast alert-fade listener (2026-11-03): only with its own Telegram session secret; restarted on exit.
# Health shows in the digest (heartbeat), not pages, so a Telegram outage cannot flood SMS.
if [ -n "${SGT_SECRET_TG_FADE_SESSION:-}" ]; then
  ( while true; do
      python /app/scripts/fade_live.py run >> reports/fast/listener.log 2>&1 || true
      echo "=== $(date '+%F %T %Z') listener exited; restart in 30s" >> reports/fast/listener.log
      sleep 30
    done ) &
fi
# Evidence collector (2026-12-15, evidence-collector-v1): a process of its own, lowest priority, restarted on exit.
# It reads the ops database read-only, makes no request and writes only reports/evidence. It starts with a clean
# environment: none of the trading secrets (it needs none). Its log holds starts and failures only (its counts are in reports/evidence/status.json and on the nightly report).
mkdir -p reports/evidence
( while true; do
    env -i PATH="$PATH" PYTHONPATH="${PYTHONPATH:-}" HOME="${HOME:-/tmp}" LANG=C.UTF-8 TZ="${TZ:-America/New_York}" \
      PYTHONUNBUFFERED=1 nice -n 19 python /app/scripts/evidence_collector.py run >> reports/evidence/collector.log 2>&1 || true
    echo "=== $(date '+%F %T %Z') evidence collector exited; restart in 30s" >> reports/evidence/collector.log
    sleep 30
  done ) &
# Fade Tape server (2026-11-05): only with a valid secret link token (>= 32 chars); restarted on exit. It runs with
# a clean environment holding ONLY its token, never the trading secrets (security review L2/L4).
mkdir -p reports/charts
CHARTS_TOKEN="${SGT_SECRET_CHARTS_TOKEN:-}"
if [ "${#CHARTS_TOKEN}" -ge 32 ]; then
  ( while true; do
      env -i PATH="$PATH" PYTHONPATH="${PYTHONPATH:-}" HOME="${HOME:-/tmp}" LANG=C.UTF-8 \
        PYTHON_KEYRING_BACKEND=keyring.backends.null.Keyring \
        SGT_SECRET_CHARTS_TOKEN="$CHARTS_TOKEN" \
        python -m sgt.ops.chartserver >> reports/charts/server.log 2>&1 || true
      echo "=== $(date '+%F %T %Z') chart server exited; restart in 10s" >> reports/charts/server.log
      sleep 10
    done ) &
  "$0" job charts || true
  "$0" job books || true
fi
exec supercronic -passthrough-logs /app/deploy/crontab
