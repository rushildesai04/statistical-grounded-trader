# Pre-registration: the alert short only where shares are available at a high borrow fee (2026-12-23)

Status: REGISTERED before any alert after 2026-12-18 was read (the channel delivered none on 12-21, 12-22, 12-23).
Forward only. Paper only. It changes no live rule, no size and no registered criterion of any other test.

## Why (owner brief of 2026-12-23: find what is structurally wrong)
The short rule on every alert reads +0.95% a trade forward (250 alerts, 2026-10-30 to 12-18; test: +1.12% on 764).
The trades the book could take read -0.75% (77). The registered test already said easy-to-borrow names lose (-0.55%).
Splitting the 250 forward alerts by the borrow fact the book recorded AT the alert (`fade_trades.ib_avail`,
`ib_fee`: IBKR's public stock-loan list, read before the trade):

| Borrow fact at the alert | Alerts | Win | Mean net (rule replay, no locate fee) | t |
|---|---|---|---|---|
| shares available, fee >= 100% a year | 54 | 65% | +7.78% | +2.97 |
| shares available, fee < 100% a year | 93 | 42% | -2.55% | -1.38 |
| no shares at IBKR | 46 | 48% | -1.50% | -0.52 |
| no borrow fact recorded | 57 | 58% | +2.16% | +0.84 |

High-fee group: November +5.34% (24), December +9.74% (30); first half +4.30%, second half +11.27%; fee thresholds
50 / 75 / 100 / 150 / 200 give +4.98 / +6.23 / +7.78 / +6.99 / +5.01%; by entry price $1-2 / $2-5 / $5-50: +8.02 /
+8.10 / +6.92%; stop rate 19% against 29% for all alerts; 27 sessions, 44 symbols; session-bootstrap 90% interval
+4.27% to +11.66%. Of the 54, the book took 28 (booked +5.26%); the low-fee trades it took booked -5.85% (40).

## What this is NOT
A discovery on the sample it was found in. About 25 cuts of the same 250 alerts were looked at on 2026-12-23
(exit kind, alert type, time, price, stop, month, each live filter, borrow). One of them reading t = 3 is expected to
be partly luck; the 5 best trades carry 49% of the group's total. No independent history exists: the fee was not
recorded before 2026-11-04. A second cut of that night ($2-5 entry price, +2.5% forward) was checked against the
764-alert test set and read +0.05%: dropped. So the figures above decide nothing. Only the forward read below does.

## Mechanism (stated before the forward read)
A very high fee with shares still on offer marks a name that is already crowded short and richly priced; the alert
marks the push that fails. A low fee marks an ordinary name where the alert carries real buying.

## Frozen rule
- Events: exactly the events of `prereg_alert_fade_2026-11-01` amendment F1 (first alert per symbol-session,
  09:30-15:44 ET, entry $1-50), sessions after 2026-12-18, as written to `reports/alert_fade/forward.csv`.
- Cohort HF: the book's first recorded borrow fact for that symbol-session has `ib_avail > 0` and `ib_fee >= 100`.
  Cohort LF: `ib_avail > 0` and `ib_fee < 100`. Alerts with no shares or no recorded fact are counted, in neither.
- Trade, stop, window, costs: identical to the base rule (20% stop, 60 minutes, `cost_rt`), no locate fee
  (IBKR charges none on a same-day short per `docs/research/broker_borrow_2026-11-06.md`; assumption, to be
  confirmed at the broker before any real order). Sensitivity reported with the base test's 0.5% locate.
- The threshold 100 is fixed. It is the middle of the range that read alike (75 to 150), not the best cell.

## Read and verdict (computed once per read point; nothing is computed before)
- First read at 60 HF alerts. PASS needs ALL: mean net > 0; session-bootstrap one-sided 95% lower bound > 0
  (10,000 resamples, seed 20261223); the 5 best trades under 50% of the total; HF mean above LF mean.
- FAIL if the HF mean net is <= 0 at 60. Otherwise INCONCLUSIVE: continue to 120 and decide on the same four checks.
- PASS means: one proposal to the owner to make it the short book's selection rule. It authorizes no order.
- FAIL means: the idea is closed and is not reopened under another threshold or name.

## Known limits
The stock-loan list says shares were on offer, not that an order would have been filled at size; short-sale
restriction days, halts and the free feed's prices apply as for the base rule. The channel must deliver alerts again
for this test to run at all (silent since 2026-12-18).

## Read infrastructure (added 2026-12-25; changes no criterion)
`scripts/fade_high_fee_read.py` (logic: `src/sgt/fast/high_fee_read.py`) runs nightly after the forward record. Before a
read point it prints counts only and does not load the result columns; a read is computed once and stored in
`reports/alert_fade/high_fee_read_<60|120>.json`. Four readings the text above leaves open are stated in the module's
header (whole sessions up to the one holding the 60th high-fee alert; the bootstrap resamples sessions that hold a
high-fee alert; top-five share = five largest nets over the total; at 120 all four checks = PASS, otherwise FAIL).

Pipeline check on the discovery sample (`reproduce`): 54 / 93 / 46 / 57 alerts, high-fee mean +7.78%, low-fee -2.55%,
bootstrap +4.27% to +11.66%, top five 49.4%: equal to the figures above.

Found while checking membership: 3 of the 54 high-fee alerts took their cohort from a LATER alert of the same session
(no borrow fact was on record at the event itself), so a live selection could not have used it. Without them: 51
alerts, +7.12%. The registered rule ("first recorded borrow fact for that symbol-session") is unchanged; each read also
reports the mean on the alerts whose fact was on record at the event, as a sensitivity and not as a criterion.
The alert channel announced a break (its last message, 2026-12-18) until Monday 2027-01-04, so counting starts then.

## Point-in-time companion (added 2026-12-25, before any forward alert existed; NOT part of the registration)
Nothing above changes: population, cohorts, read points, criteria, cost and the single verdict stay as registered.

Why: the registered cohort is a symbol-session's first RECORDED borrow fact. On the discovery sample 3 of 54 such
facts sat on a later alert of the session and 13 high-fee events carried no recorded fact at all
(`high_fee_point_in_time_2026-12-25.md`). A live selection can only use what was in hand at the event.

What: at each registered read, and only then, `sgt.fast.high_fee_pit` rebuilds every event's cohort from the stored
stock-loan lists (the list in hand when our row for the first regular-session alert was written: receipt time at or
before that moment; a list older than three hours is not used; absent symbol = no shares) and applies the same
arithmetic to the read's own sample cut. It is stored in its own file
(`reports/alert_fade/high_fee_read_<point>_point_in_time.json`), carries no verdict, never alters or delays the
registered read, and is reported BESIDE it. If the two disagree, the registered verdict stands as the registered
verdict and the point-in-time figure is the one that says what could have been selected.

To be stated beside the read (by hand, from the nightly execution ledger's own restriction flag; no code computes
it yet): how many high-fee alerts fell under the short-sale restriction and their share of the total. On the
discovery sample that share was nearly nine tenths (27 of 67 alerts), and a short under the restriction cannot be sold at the bid as
the result assumes.

Correction to the companion's definition (2026-12-25, night; still before any forward alert exists; nothing
registered changes): its event moment is the registered event's decision time, not the first row of the session: the
forward record's own event, the stored receipt of exactly that alert, and the later of that receipt and the start of
the tested minute. An alert with no stored receipt, or received more than five minutes after its post, is unknown.
Reason and figures: `high_fee_point_in_time_2026-12-25.md`, correction.
