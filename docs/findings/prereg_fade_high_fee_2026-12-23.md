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
