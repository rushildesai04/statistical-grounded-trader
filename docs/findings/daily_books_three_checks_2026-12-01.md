# The daily books' three unverified items, checked against the code (2026-12-01)

The audit of 2026-11-22 left three items about the daily books unverified, due Fri 2026-12-04
(`closing_questions_2026-11-22.md`, section 7: "Daily books: three unverified items (live bars against test bars; ETF
weights' timing; partial-month rebalance) | each confirmed or refuted with file and line | ... | those three only").
No fuller wording of the items exists in the audit documents. Each is answered below from the code and the
registrations. Read-only: no result file was read, no job was run, nothing was changed.

| # | Item | Verdict |
|---|---|---|
| 1 | Do the daily model books decide on the same bars the test used? | **Not the same on a live-decided day, and declared so.** Daily bars are the same; the day's one-minute bars are one exchange live and the full tape in the test and in the catch-up |
| 2 | Are the ETF forward test's weights free of look-ahead? | **Confirmed: no look-ahead** |
| 3 | Does a partial first month or a missed month-end change the ETF forward book against its test? | **Confirmed: no; the forward result is the test's own calculation** |

## 1. Live bars against test bars (megacap, megacap 15, overlay, long calls)

| Side | Bars | Where |
|---|---|---|
| Live decision at 15:50 ET | today's one-minute bars from the **one-exchange feed** (`feed="iex"`), cut to the bars ending by 15:49 | `scripts/megacap_forward.py:146-148` |
| Live decision, daily bars | full tape, fully adjusted, through today, the last one capped 16 minutes back (today's official open) | `scripts/megacap_forward.py:72-75`, used at `:149` |
| Test, and the catch-up path that decides a day afterwards | one-minute bars from the **full-tape** store (`AlpacaHistoricalBars(feed="sip")`), the same 15:49 cut | `scripts/megacap_forward.py:110-112`, `:237-248` |
| Both | the same feature code and the same cutoff constant (`CUTOFF_K = 379`, the 15:49 bar) | `src/sgt/megacap/daily.py:13`, `:56` |

The registration states the difference: "Today's bars come from the IEX feed (the free real-time feed; the backtest
used SIP, a declared train/serve difference)" (`prereg_megacap_forward_2026-10-30.md:18-19`).

- What is the same: the daily bars, the cutoff, the feature and decision code.
- What differs: on a day decided live, the intraday features (the day's return to 15:49, the last hour, the range) are
  computed from one exchange's prints; in the test and on a day decided by the catch-up they come from the full tape.
- Can it change a decision? Yes, where a feature sits near a threshold. How often it has is NOT measured here: it
  needs the stored live decisions set beside a full-tape recomputation of the same days. That comparison is bounded
  and read-only, and was not made because the item asked for confirmation with file and line only.
- No test pins which feed each path reads. The existing tests cover the point-in-time and embargo rules, not the feed.
- The megacap 15 book runs the same code with its own names (`src/sgt/megacap/live.py`); the overlay's and the long
  calls' own registrations were not opened for a bar override.

Consequence: none new. The difference was declared when the forward test was registered, the forward test's own rule
decides it, and days decided by the catch-up are already counted and labelled as such (owner, 2026-11-24).

## 2. ETF weights' timing

| Step | What the code does | Where |
|---|---|---|
| Weights | computed from prices up to and including the signal date only (`px[universe].loc[:signal]`); every signal function reads `prices.loc[:t]` | `scripts/forward_paper.py:106`; `src/sgt/allocation/signals.py:4`, `:25-26` |
| Execution | at the NEXT trading day after the signal (`nxt = dates[dates > s]`); that day's return is earned on the old weights, the cost is charged that day, the new weights earn from the day after | `src/sgt/allocation/backtest.py:30-34`, `:43-60` |
| The forward curve | is this calculation run over the price history, not a sum of stored snapshots | `scripts/forward_paper.py:148-156` |

Matches the registration: "Signal at each month-end close using data up to and including that close; execution at the
next trading day's close" (`prereg_forward_paper_2026-10-29.md:18-19`). Pinned by
`tests/allocation/test_allocation.py:20` (signals ignore future rows) and `:36` (execution is the next day and the cost
is charged).

## 3. Partial-month rebalance

| Case | What happens | Where |
|---|---|---|
| The first, partial month | the book starts in cash and earns 0 until its first execution; the curve begins at that execution | `src/sgt/allocation/backtest.py:37-43`; `scripts/forward_paper.py:153-154` |
| Which month-ends count | every month-end close on or after the first signal whose month is complete (a later trading day in another month exists), taken from the price data | `scripts/forward_paper.py:112-115` |
| The job misses a month-end session | nothing is lost: month-ends come from the prices, not from when the job ran; the stored snapshots are append-only and are only CHECKED against the recomputation | `scripts/forward_paper.py:136-145` |

Registration: "First signal 2026-10-30; first execution 2026-11-02; the forward window starts at that execution"
(`prereg_forward_paper_2026-10-29.md:25`). Pinned by `tests/allocation/test_forward_paper.py:33` (the current month is
skipped), `:38` (snapshots are append-only and verified), `:57` (curves start at the first execution).

Not part of this item and not reconciled here: the separate paper 60/40 broker book (`scripts/rebalance_passive.py`),
which places paper orders on the first trading days of a month; its fills against the forward curve were not compared.

## What was not checked

- Whether the one-exchange bars have ever changed a daily decision (item 1): measurable, not measured.
- The overlay's and the long calls' registrations for a bar source of their own.
- The paper 60/40 broker book's fills against the forward curve.
