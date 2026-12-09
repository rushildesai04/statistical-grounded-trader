# Registration: where does an alert's opportunity go? One bounded diagnostic (`alert-path-diagnostic-v1`, 2026-12-09)

Status: REGISTERED before any of its outcome comparisons is computed. The harness (`scripts/alert_path_diagnostic.py`)
is committed with this file and tested on synthetic bars only. It is run once per period named below.

Owner, 2026-12-09: "Build one bounded diagnostic using the complete opportunity universe, including skipped alerts and
abstentions. ... Do not search hundreds of combinations or pick whichever holding period looks best afterward.
Register the diagnostic scope before examining new outcome comparisons. Respect sealed data and previously used
evaluation sets."

This is a DIAGNOSTIC. It describes; it accepts and rejects no trading rule. Nothing it reports is an achievable exit.

## 1. What is already known, so this does not rediscover it

From the registered record (files named; none re-run here): the stock has usually run 11 to 26% in the 15 minutes
before the alert and buying the alert lost in every cell (`prereg_telegram_alerts_2026-10-29`); the short at the alert
with a 20% stop for 60 minutes earned +0.97% a trade on training and +1.12% held-out, and about zero on the forward
record since (`prereg_alert_fade_2026-11-01`, `edge_assessment_2026-11-25`); its profit by horizon on training was
15 min +0.18%, 30 min +0.65%, 60 min +0.97% (playbook 3.3); entering 2 to 4 minutes late lost most of it.

What has NOT been measured, and is the reason for this diagnostic:

1. Both directions on the SAME events at the same fixed horizons, each with its own costs.
2. The path inside the hour: how much moved in favour, when, and how much of it the rule kept.
3. How much of the mean is a few trades.
4. The same measurements on the forward period, split by what the live book actually did with each alert
   (taken, filtered, skipped) and by whether shares were listed to borrow.
5. Whether the forward alerts differ from the development alerts BEFORE any outcome (kind, time, price, run-up,
   delay): hypothesis U3 of `edge_assessment_2026-11-25`, never measured.

## 2. Universe (no new choice)

The fade's tested event: the first alert of a tested kind for a stock on a session, whose entry bar (the first
one-minute bar at or after the alert + 10 s) exists within five minutes, opens at $1 to $50 and falls in 09:30 to
15:44 ET (`telegram_alert_test.primary_events`, `alert_fade_forward.forward_events`). Every such event, whatever the
live book did with it. Official one-minute bars (SIP), as in the registered tests.

| Period | Sessions | Role | Expected events |
|---|---|---|---|
| DEV | 2025-01-03 to 2026-06-30 | development data, explored many times: descriptive only | about 2,345 |
| HELD-OUT | 2026-07-01 to 2026-10-29 | **not read by this diagnostic** (a used evaluation set) | 0 |
| FWD | 2026-10-30 to the last complete session at the run | the forward record; its fade result is already seen every night | about 185 |

Beside the events, as COUNTS only: alerts of each period that were not events, by reason (outside hours, no entry
bar, price outside the band, a later alert of the same stock that day).

Excluded, and why: the price-test flag in any form (`short-ssr-limit-v1` is sealed until its 30th event; this
diagnostic computes nothing by that flag and reads no file of `reports/ssr_limit/`); the held-out period; any other
stop, target or hold than the ones named in section 3.

## 3. Measurements per event (all fixed here)

Notation: T = the alert's posting time. E = the registered entry price (open of the entry bar) at time t0.
P(T) = the close of the last one-minute bar that ended at or before T.

| Group | Measure | Definition |
|---|---|---|
| before the alert | run-up 5, 15, 60 min | P(T) / P(T - k min) - 1, any session segment; missing when no bar that old exists that day |
| the delay | posting to entry | E / P(T) - 1, and t0 - T in seconds |
| | receipt (FWD, live rows) | the live row's creation time - T, seconds; for a taken short, its live entry price / E - 1 and its entry time - T |
| after the entry | LONG gross at 5, 15, 30, 60 min and the close | open of the first regular-hours bar at or after t0 + h (the last close when the session ends first) / E - 1 |
| | SHORT gross at the same horizons | the negative of the long figure |
| the path, 60 minutes from t0, regular hours | lowest low, highest high, minute of each | as fractions of E |
| the rule | the registered short | 20% stop, 60 minutes, `alert_fade_test.cover`: gross, and gross with no stop |

Costs, by direction, always named:

- LONG net = gross - the modeled round-trip spread (`cost_rt`, the gapper model).
- SHORT net = gross - the same spread - 0.5% locate. The locate is an ASSUMED charge. No historical borrow record
  exists for DEV, so DEV shorts assume every stock could be borrowed.
- FWD shorts are also shown for the events where IBKR listed shares at the alert (`ib_avail` > 0), where it listed
  none, and where the listing is unknown. A listing is not a locate and its fee is not netted; the median listed fee
  is reported beside the count.

Horizons 5, 15, 30 and 60 minutes and the close are the whole set. They describe the path. None is a candidate exit,
and no horizon is chosen from this output.

## 4. Summaries (the whole table, fixed)

For each measure: n, mean, median, share above zero, 5th and 95th percentile. For every mean in the "all events" row
of each period and in the strata below: a 95% interval by session bootstrap (2,000 draws, seed 20261209). A stratum
under 30 events is printed with n and mean only and marked "too few".

Strata: all events; company news or not (a NEWS alert, or company news found before the alert: the live rule's own
definition; DEV from `reports/fade_news/dev_events.csv`, FWD from the live row); time of the entry (before 11:00,
11:00 to 14:00, after 14:00 ET); entry price ($1 to 2, $2 to 5, $5 to 50).

FWD only: what the live book did (short taken; filtered for news; filtered by another rule: beta, repeat; refused
for borrow; operational: book off, not approved, no print, late, outside the hours at receipt; no live row);
listed to borrow or not; sessions before 2026-11-25 and from it (`live-entry-v2`).

Derived, each defined now:

| Name | Definition | Which possibility it speaks to |
|---|---|---|
| capture | mean rule gross / mean best point (E - lowest low) for the short | the rule gives back movement |
| gave back | share of events whose best point was 5% or more and whose rule result was zero or worse | the same |
| minute of the low | median, and share in the first 10 minutes | favourable only briefly |
| stopped then right | of the events stopped at 20%, the share whose no-stop 60-minute result was above zero | stop matched to the movement |
| trimmed mean | mean rule net without the best 1% and without the best 5% of events; the same without the worst | a few trades make the average |
| gross against net | mean gross and mean net side by side, per direction | costs consume it |
| mix | DEV against FWD: share by alert kind, time bucket, price bucket; run-up and delay distributions | conditions differ from development |
| selection | FWD taken shorts against all FWD events: the same mix table, then outcomes | live eligibility selects another population |

## 5. How a result is read (fixed before the run)

- A possibility is called SUPPORTED only where the named comparison's 95% interval excludes the alternative.
  Otherwise it is "not shown", with the interval. "Not shown" is not "ruled out".
- DEV has been explored for months: nothing on DEV confirms anything. It locates; it does not validate.
- FWD is about 185 events on about 27 sessions: its intervals are wide and are printed, not summarised away.
- A best point (lowest low, highest high) is a description of the path. It is never called an exit, a missed profit
  or an achievable result.
- A direction that does better is not a rule: longs and shorts have different costs, availability and tails, and
  this output inverts nothing.
- If no possibility is supported, the conclusion is "no stable edge has been established", said as such.

## 6. Baseline reconciliation (before any new figure is read)

The harness must first reproduce two published figures from its own event loop, or it stops:

- DEV: the registered short's net per event equals `reports/fade_news/dev_events.csv` (`net`) for every event
  (tolerance 1e-9), mean +0.97%.
- FWD: the registered short's gross and net per event equal `reports/alert_fade/forward.csv` for every event.

## 7. What follows from it

At most two proposed changes, each written with its decision, inputs, rule, baseline, costs and acceptance criteria,
and validated on data this diagnostic has not shown: a prospective shadow record with a fixed endpoint. No change
is adopted from this output.
