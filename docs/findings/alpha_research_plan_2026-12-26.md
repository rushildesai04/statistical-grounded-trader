# Where an edge could still be, and the bounded plan to find out (2026-12-26)

Owner brief of 2026-12-26: use the registry to find the strongest remaining opportunities, challenge the signals and
mechanisms, test against simple and demanding benchmarks with costs from the start, reject weak candidates quickly,
advance promising ones to paper, do not wait for April. This note is the ranking, what was tested the same night,
and what is next. Nothing here is a book change or an order.

## 1. What the registry says, by mechanism

| Family | Best evidence on file | What stops it being money | Status after tonight |
|---|---|---|---|
| Reversal after a retail-attention spike, SHORT (channel alerts, after-day drift, all daily gainers) | The largest and most repeated regularity we have: channel alert days -6.3% in five sessions (2,319 days); every 30% gainer in the market +6.1% net of a flat 1.5% in five sessions (2,379 events, 16 months); high-fee channel cohort +5.20% (61 alerts, lower bound +1.56%, five trades = 65% of it) | The fall is where the shares are not. Tonight: the 35 gainers that could not be borrowed fell 25.6% in five sessions; the 65 that could be sold made -4.4% net after one session and +2.2% after five (lower bound -3.1%). The price-test variant was not established either | **Closed on listed shares** (`gainer-reversal-lendable-v1`). Alive only as two sealed reads that keep their dates: the registered high-fee read and the after-day borrow forward study (120 of 300) |
| Daily model long calls, 21 megacaps | Forward ledger +2.19% in 27 sessions against +0.47% for holding the names; 2018 to 2026 record +0.23% a call | Selection is not shown: a call beat the same day's average of the 21 names by +0.21% (5 to 95%: -0.08% to +0.53%), and the five best calls are 150% of the total. Execution cost on 152 orders +7.4 bp (-2.3 to +18.4), a session standard deviation of 23 bp | Not established; registered read 2027-04-30. A more plausible execution environment, not an execution-verified or profitable strategy |
| The same model's long calls on DOWN days | +0.70% / +0.58% a call on two sets of names against +0.25% / +0.33% for any down day (2018 to 2026, already seen) | Never tested on stocks that did not suggest it | **Tested tonight on 80 unseen large caps: section 3** |
| Turn of the month, SPY | The only registered PASS of 116: +0.258% a window | Small: about twelve windows a year; an execution experiment, not an income strategy | First live-data window 2026-12-30 (share book and the simulated call) |
| Alert longs, overnight SPY, earnings drift (large and mid cap), gap on news, day-two short, self-detected spikes, buying sudden drops, intraday momentum, market filters | none positive after costs | no edge to capture | Closed. Not reopened under new names: a daily "big loser rebound" long was considered tonight and refused as the closed buying-drops family |

## 2. What the pattern is
Three independent samples now say the same thing about the short side: the return after an attention spike is a
payment for a constraint (no shares to borrow, or the price test), and it does not survive on the stocks where the
constraint is absent. That is a finding about the mechanism, not about one rule, and it changes what is worth
building:
- More fade machinery, more short venues, or another filter on listed shares buys nothing until one of the two
  sealed reads says otherwise. An account at the lender does not change the list that was read tonight: it is that
  lender's own list.
- What has NOT been shown: that no lender, pre-borrow or option structure can collect it. Those are spending and
  account questions with a measurable first step (locate quotes on names the public list shows empty), and they are
  the owner's decision when a margin account exists. No request is made here.

On the long side the only numbers that are not zero come from one model on liquid large caps, and there the open
question was never "is the average positive" but "does the model pick, or does it only time the market's bounce".
That question is answerable today on data that did not suggest it. Section 3 is that test.

## 3. The down-day long call on unseen large caps (`downday-fresh-v1`)
Registered and run once tonight (`prereg_downday_fresh_names_2026-12-26.md`). **FAIL as registered: one of two
tests met.**
- Met (T2): on the same session, among stocks down 1% or more at the decision, the ones the model calls beat the ones
  it does not by +0.100% (lower bound +0.006%; 1,147 sessions, 5,445 calls against 25,591 plain dips; 57 of 77 names).
- Not met (T1): the calls' session mean net of 4 basis points is +0.115% with a lower bound of -0.017%; half of the
  session total comes from five sessions.
- Cost decides it: +0.115% at 4 basis points, about zero near 15, -0.145% at 30. The megacap book's own orders,
  priced at quotes at 15:52, cost +7.4 basis points a side (-2.3 to +18.4) against the close the ledger books.
So the model picks, a little, on stocks it never saw; whether that is money depends on getting the closing price it
assumes. That is an execution question with a measurable answer, and it is the one place where the next unit of work
changes a decision.

## 4. Rules for every candidate from here (unchanged, restated once)
1. Registered before the first number; one run; a second run refuses.
2. A price-only leg is a gate. The decision leg uses standing quotes, the list in hand at the decision, carry and
   commissions, and exchange-calendar clocks.
3. A simple benchmark that could explain the result away is a criterion, not a footnote (a placebo of quiet stocks;
   the plain dip of the same day; holding the same names).
4. Count and concentration are criteria. Too few events is "not established", never a pass.
5. A PASS earns a record-only prospective ledger with a fixed read count, then paper orders. Never money.
6. A FAIL closes the family on that sample. No variant on the same data.

## 5. Next, in order
1. **Measure the one quantity that decides the only live lead: the cost of the megacap close.** The ledger books the
   official close for a decision made at 15:50 ET; the rehearsal sends orders at 15:52 against quotes. Monday's
   Webull lifecycle check, then the megacap long rehearsal there, with the quote at the order and the official
   close stored per order. In parallel, from documentation only: each listing market's cut-off for a
   market-on-close order and whether either broker accepts one; if the cut-off is before 15:50 the question becomes
   whether the model's calls made ten minutes earlier are the same calls, which is a registered study on the
   2018 to 2026 minute record (no new model). Kill rule: if the measured round trip stays above 15 basis points
   and no closing-auction route exists, the megacap long book is reported as not capturable and gets no more work.
2. **2026-12-30: the turn-of-month window**, share book and simulated call, read as an execution observation.
3. **The two sealed reads keep their dates** (the registered high-fee read; the after-day borrow forward study at
   300). They are the only things that can reopen the short side.
4. **No new fade or short machinery, no new venue work for shorts**, until item 3 says otherwise.
5. **One new family at a time, registered first**, only where the mechanism does not rest on borrowing scarce shares.
   None is proposed tonight: after 118 registrations the registry holds no further untested lead with evidence
   behind it, and inventing one to keep busy is how a search turns into data mining. The honest state is two
   closed questions, one small lead whose value is an execution number, and one small registered pass.

Owner decisions needed now: none.
