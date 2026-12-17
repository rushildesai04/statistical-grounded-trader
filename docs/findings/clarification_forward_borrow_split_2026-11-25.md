# Clarification: the forward "flagged / unflagged" split that is already registered (no new test)

**Status: ACCEPTED BY THE OWNER, 2026-12-16 ("Yes, accept option A."): points C1 to C8 and section 3a as written,
with extension E1 (section 3b). AMENDED the same day by amendment A1 (section 3c), before any number exists.
Nothing has been computed: the split is read ONCE, at amendment F1's decision, by `scripts/forward_split.py` (rule
id `forward-split-v1 2026-12-16, amendment A1`), and until then that script labels nothing and counts nothing by
flag. The acceptance covers the definition and its build. It approves no sizing change, no live change and no added
exposure. Two decisions in section 3c (D1, D2) are the owner's and are OPEN; until they are answered the build
follows the default named there, and the owner's silence is not read as acceptance of anything.** This file was
`draft_clarification_forward_borrow_split_2026-11-25.md` until the acceptance; the text of sections 1 to 3b below is
the text that was accepted, with only the words "draft" and "proposed" brought up to date and two bracketed pointers
to amendment A1.

**How it began.** Owner, 2026-11-25: "P3 must
identify overlap with the already registered borrow study and H1. Prefer a documented clarification or extension if
it asks the same question. No duplicate testing, altered thresholds, or early reading of sealed outcomes."

**Decided by the owner, 2026-11-25 evening (point C2a, the two existing "none listed" rules):** "A - report both
definitions, with the registered definition primary and the other explicitly diagnostic. Define overlap,
missingness, and denominators before evaluation. Do not select the favorable definition or duplicate an existing
sealed study."

**The owner's two messages of 2026-11-26.** First: "use the definition actually named in the relevant registration,
citing its exact source. If the forward study and executable cohort use different borrow definitions, preserve each
within its own study. Neither becomes universally authoritative. Report the alternative as diagnostic, with missing
data separate from confirmed zero listed shares." Then, on reading the result: "Do not resolve the ambiguous
forward-split wording by declaring either interpretation historically authoritative. Preserve the original
as-computed definition and explicitly document its mismatch with the written cross-reference. In the new, unrun
registration, specify each population and borrow definition prospectively. Use the cohort definition for the
cohort; keep alternative definitions diagnostic. Do not invent position sizes for untaken alerts. 'Too few shares'
requires a predefined quantity; otherwise mark it not assessable. Keep confirmed zero, absent listing, and missing
data separate."

C2a and section 3a are written to that. Two earlier versions are withdrawn: one made the as-computed rule
"the registered definition", the next made the written words "the registered definition". Neither is claimed now.
(Until 2026-12-16 this paragraph ended: "Still a draft, and still nothing computed: the other points (C1 to C8) wait
for acceptance." They were accepted that day; still nothing is computed.)

## 1. Finding: the proposed forward borrow split would duplicate registered work

`edge_assessment_2026-11-25.md` proposed registering a forward comparison of alerts by their borrow listing. Read
against what is already registered, it asks a question that is already being asked three times:

| Registered | Population | What it asks | Decides | Overlap |
|---|---|---|---|---|
| Executable baseline, short cohort (`exec_baseline_2026-11-21`, section 6) | shorts the live book took from 2026-11-23, priced on real quotes, NO exclusion flag | are shorts with no exclusion flag profitable as the bot could have traded them? | first 50 (early look 25), extended once | the same question for the trades that were taken |
| Amendment F1's forward record, "reported with the flagged / unflagged split" (the same section 6) | every in-cell forward alert | does the forward record's result sit in alerts that carry an exclusion flag? | reported at F1's decision (first month-end with 300); never changes F1's verdict | **the same question, the same population the proposal named** |
| `prereg_after_day_borrow_forward_2026-11-17` | forward alert days, borrowable at the close or not | the multi-day short on names that could be borrowed, with "the same trades on the NOT borrowable days" beside it | 300 borrowable alert days | the same borrow dimension on the same alerts; a different trade (close to close, 1 and 5 days) |
| H1, `short-ssr-limit-v1` (`prereg_short_price_test_limit_2026-11-22`) | the first 30 forward events under the price test | what a short under the price test is worth at the only price it may be sold | 30th event or 2027-02-26; sealed | none on borrow: "The `no_borrow` flag is recorded and reported; it does not remove an event." |
| `prereg_borrow_scan_forward_2026-11-18` | every listed stock, not the alerts | the loan list as a scanner (shares vanishing, fees jumping) | 300 events of a kind | none: a different population and question |

**So no new test is drafted.** A fourth registered comparison on the same alerts would be a duplicate, and its
result would not be independent of the other three.

## 2. What is missing instead: the registered split is not fully defined

The baseline says the forward test is "reported with the flagged / unflagged split" and stops there. Read against
the code, three things are open, and all three should be fixed before the split is ever computed on new alerts:

1. **The borrow stamp does not exist for every forward alert.** `exec_ledger.forward_rows` takes it from the bot's
   own row (`ib_avail`). The baseline says so itself: of 48 forward alerts the bot did not take, 12 "never were"
   stamped, and "the unflagged set contains shorts whose borrow is simply unknown".
2. **Which flag.** "Flagged" pools the price test, no listed shares, and both. The baseline reported them apart
   once (price test 25, no borrow 20, some both); the registered sentence does not say that the report must.
3. **When it is computed.** The nightly ledger does not re-price the forward record (it runs without `--forward`:
   `deploy/fly/entrypoint.sh`), so nothing from 2026-11-23 on has been computed. That is the right state; the
   sentence does not say it must stay so until the decision.

## 3. The clarification (points C1 to C8, accepted 2026-12-16 as written)

**C1. One label for every alert; missing data is never a zero.** Every forward alert gets exactly one of the four
labels of section 3a: SHARES LISTED, ZERO LISTED, NOT ON THE LIST, UNKNOWN. A confirmed zero (the symbol
is on the list with no shares), an absence from the list and missing data (no list could be read) are three
different rows in every table. UNKNOWN is never counted as unflagged. (The registration's own forward figures left
unstamped alerts inside the unflagged set and said so, `exec_baseline_2026-11-21.md` lines 128 to 130; taking them
out is part of this extension and is the owner's to accept.)

**C2. One source for the listing, the same for taken and untaken alerts, under the rules that already exist.** The
runner has stored IBKR's full loan list every 15 minutes since 2026-11-04 (`data/borrow/YYYYMMDD/HHMM.parquet`). The
listing of an alert is read from the last stored list stamped at or before the alert's posting time, under the SAME
age rule the bot's own stamp uses (`borrow.STALE`: a list more than 3 hours old is not used); none such: UNKNOWN. No
new age limit is introduced. For alerts the bot did stamp, its stamp is shown beside the list's and any
disagreement is counted, not resolved.
*[Pointer added 2026-12-16: amended by A1.2, section 3c. The list must have been RECEIVED by the posting time; its stamp alone does not show that.]*
*This is an extension, not a restatement:* it defines the part the registration left open, with existing rules
only. It needs the owner's word because it fixes how a registered report is computed.

**C2a. What the existing registration wrote and what it computed (recorded, not resolved).**

| Study | Written | Computed |
|---|---|---|
| Executable cohort (shorts the bot took from 2026-11-23) | `exec_model_2026-11-21.md` line 65: "`no_borrow`: IBKR's list showed no shares, or fewer than the trade needed"; `exec_baseline_2026-11-21.md` lines 63 to 64: "flagged `no_borrow` (IBKR's list showed none or too few)" | `scripts/exec_ledger.py` lines 190 to 194: no stamp is `borrow_unknown` (not an exclusion flag); `avail <= 0 or (shares and avail < shares)` is `no_borrow`. Written and computed agree |
| Forward split of amendment F1's record | `exec_baseline_2026-11-21.md` line 326: "its own rule, unchanged; reported with the flagged / unflagged split"; lines 128 to 130: "The borrow flag exists only where the bot stamped IBKR's list". No borrow definition of its own is written: "flagged" points back to the `no_borrow` sentence above | `scripts/exec_ledger.py` lines 265 to 266: `no_borrow` only when the bot's stamp shows zero (`ib_avail <= 0`); no stamp, no flag. The clause "or fewer than the trade needed" was applied to no forward row. The forward figures of 2026-11-21 (`exec_baseline_2026-11-21.md` section 2.2) were computed this way |

**The mismatch, stated and left unresolved.** For the forward record the written cross-reference ("no shares, or
fewer than the trade needed") and the computation (zero only) are not the same rule. This draft does not say which
of them the registration "meant", and neither is declared the historical definition. The 2026-11-21 forward figures
remain what they are, figures computed with the zero-only rule, and are to be labelled so wherever they are quoted.
Nothing historical is recomputed or relabelled under either reading.

**Prospective definitions (they apply only to what this clarification would compute, on sessions from 2026-11-23;
fixed here before any number exists):**

| Population | Borrow definition | Role | Quantity it needs |
|---|---|---|---|
| The executable cohort (shorts the bot took), in ITS study | the cohort's: zero listed, or fewer than the trade needed | that study's own definition, unchanged. Not computed, restated or re-cut by this clarification | the trade's own recorded size (`scripts/exec_ledger.py` line 168) |
| Every forward alert of F1's record (D, section 3a), in THIS split | the original as-computed one: flagged when no shares are listed (ZERO LISTED and NOT ON THE LIST, shown apart) | the split's headline definition, preserved as it was computed; assessable for every alert | none |
| Forward alerts, the "too few shares" reading | zero listed, or fewer than the trade needed | DIAGNOSTIC only. Assessable only where a predefined quantity exists: an alert the bot took, with its recorded trade size. For every alert the bot did not take it is **NOT ASSESSABLE**: no position size is constructed | the recorded trade size, or none |

Each definition belongs to its study. Neither is the project's borrow definition; a sentence about borrow names the
study and the rule it uses, and neither study's result is restated under the other's rule. The diagnostic is shown
beside the headline whichever looks better, is never the headline, and never replaces it.

Whether `borrow_unknown` should stay inside the cohort's MODELED sample is a question about a registered sample and
is NOT proposed for change here; it is stated so that "no exclusion flag" is read for what it is.

**C3. Reasons kept apart.** The report shows the registered headline (any exclusion flag against none) and, beside
it, the rows: price test only, none listed only, both, neither, unknown. No row is pooled with another to make a
comparison look larger.

**C4. Two periods, never pooled.** Sessions before 2026-11-23 were read on 2026-11-21 (no flag -5.20% on 37 alerts,
flagged +6.21% on 36): development data, shown in its own column. Sessions from 2026-11-23 are unseen and are read
ONCE, at F1's decision. Nothing is computed before that; no count, no average. The nightly ledger stays without
`--forward`. *[Pointer added 2026-12-16: which moment "F1's decision" is when F1 reads "continue to 600" is A1.3 and open decision D1, section 3c.]*

**C5. A reported split, with no verdict of its own.** It does not change F1's KEEP or DROP, it has no threshold, and
it is not a second confirmation of the cohort review: the taken shorts are inside the forward alerts, so the two
overlap and count once.

**C6. The fee is described, not banded.** For SHARES LISTED rows: the median and quartiles of the listed annual fee.
No fee band and no fee cut-off: either would be a new split with a new threshold.

**C7. What the split can say.** It speaks to ONE of four separate unknowns:

| Unknown | Does this split speak to it? |
|---|---|
| Availability: were shares listed for loan at one broker shortly before the alert | yes, and only this |
| Locate cost: what an intraday locate would have cost | no. A listed annual fee is an indicative rate, not a locate quote |
| Financing: fees and interest on a carried position | no. The rule covers inside 60 minutes; a position stuck in a halt is not priced |
| Order feasibility: the price test, displayed size, halts, the broker's approval | the price test by its own flag; the rest no |

**C8. What decision it informs.** At F1's decision: whether the verdict describes alerts with shares listed. If F1
reads KEEP and the SHARES LISTED rows from 2026-11-23 are at or under zero, the owner is told that the record's
result does not sit in alerts with shares listed, before anything else follows from the KEEP. If F1 reads DROP, the
split is recorded and changes nothing.

## 3a. Fixed before any evaluation: denominators, missingness, overlap

**Denominator.** D = every forward alert the forward record scores (status ok: the same rows amendment F1
averages), sessions from 2026-11-23 to F1's decision session, each alert once. Alerts of those sessions the record
cannot score are counted beside D with their reason and are in no row. Sessions before 2026-11-23 form their own
table with their own denominator and are never added to D (C4).

**Every alert of D has exactly one label, and the labels sum to D.** The label is a fact about the list.

| Label | What it means | Headline (as computed) |
|---|---|---|
| SHARES LISTED | the list read under C2 shows more than zero shares | not flagged |
| ZERO LISTED | the symbol is on the list that was read, with zero shares: a confirmed zero at that broker at that time | flagged |
| NOT ON THE LIST | a list was read and the symbol is not on it: an absent listing. The bot's own stamp stores this as 0 (`src/sgt/fast/borrow.py` line 122: "not in IBKR's lendable list = not shortable there"), which is why the as-computed flag includes it; it is an absence from a file, not a listed zero, and is always its own row | flagged |
| UNKNOWN | missing data: no list could be read under C2 | its own row, on neither side |

**The diagnostic "too few" reading is a second column on SHARES LISTED rows, with three values and no fourth:**
ENOUGH (taken; listed shares at or above the recorded trade size), TOO FEW (taken; fewer), NOT ASSESSABLE (the alert
was not taken, or the trade's size is not on record). NOT ASSESSABLE is counted and shown; it is never imputed,
never treated as enough and never treated as too few.

The headline is reported as computed. Beneath it ZERO LISTED and NOT ON THE LIST are always shown apart, so a
reader can see how much of "flagged" is a confirmed zero and how much is an absent listing. The bot's stamp cannot
separate the two (it stores 0 for both), which is one more reason the stored list is the single source (C2). "No
shares listed at IBKR" is a statement about that broker at that timestamp; no row is called impossible to borrow.

**Missingness.** UNKNOWN has exactly these causes, each counted on its own line: no list stored for the session;
the last list at or before the posting time is older than the existing age rule (`src/sgt/fast/borrow.py` line 27);
the stored file cannot be read. UNKNOWN is never imputed, never merged into either side, never read as zero and never dropped: its row
shows its count and its result like the others. If UNKNOWN is the largest row, the report says in its first line
that the split describes a minority of the alerts.

**Overlap between the headline and the diagnostic.** They share every label. The diagnostic differs from the
headline only by the SHARES LISTED rows marked TOO FEW; that count is reported, with the NOT ASSESSABLE count beside
it so that its coverage is visible. They are never two findings: one split, and one diagnostic column.

**Overlap with other registered work.** The taken shorts of the cohort are inside D and count once (C5). H1's
events are inside D as alerts; H1's own figures are not read, computed or reproduced. The after-day borrow test
(`prereg_after_day_borrow_forward_2026-11-17`) uses the same alerts for a different trade; its sealed results are
not read, and no close-to-close figure is computed here.

**No selection.** The report's wording, row order and headline are fixed by this section before any number
exists: the headline is the as-computed definition; the diagnostic column follows, labelled diagnostic. Neither is dropped,
re-ordered or re-labelled after the numbers are seen.

## 3b. Extension E1 (2026-12-16): one more column, the registered volatility group

**Status: ACCEPTED with the rest of this document, 2026-12-16. Nothing computed.** Proposed with
`day_audit_2026-12-15.md` (section 7). It adds no sample, no threshold and no reading date.

**Why.** The strongest lead on the forward scoreboard is sizing by pre-alert volatility
(`prereg_fade_calmskip_2026-11-08`, challengers `vol up` and `calm skip`, decided once at 300 forward alerts). A
training-only diagnostic (`prereg_fade_vol_executable_2026-12-16`) found the effect on both sides of the price test.
Nothing says whether it exists on forward alerts a real account could have sold, and the audits keep finding the
book's winners among shorts that carry an exclusion flag. Without this column the 300 read decides the volatility
challengers on every alert only; a split made afterwards would be a second look at alerts already seen.

**What is added.** For every alert of D (section 3a), one more fact: its volatility group, from the value the
volatility shadow itself stored for that alert (`reports/fade_volup/shadow.csv`, column `sigma`; the registered
function and constants, nothing recomputed): UNDER CALM, CALM TO UNDER M, M AND ABOVE, UNKNOWN (fewer than 10
bars, or the alert is not in the shadow). Every alert has exactly one group; the groups sum to D.

**What is reported, once, at the same read as the split.** The two registered statistics of the volatility
challengers (return per dollar under the `vol up` weight minus equal size; the alerts `calm skip` keeps minus all),
computed as registered, on these rows, each with its count:

| Row | Alerts |
|---|---|
| Headline | SHARES LISTED and not under the price test |
| Beside it, never pooled | under the price test only; no shares listed only (ZERO LISTED and NOT ON THE LIST shown apart); both; UNKNOWN |

and the count of alerts in each volatility group on each row. No position size is constructed; the "too few
shares" diagnostic of section 3a is unchanged and is not crossed with the volatility group.

**What it can and cannot say.** It has no verdict of its own and changes neither the volatility challengers'
registered decision nor F1's. It informs one thing: if `vol up` or `calm skip` reads as ahead at the 300 read and
its statistic on the headline row is at or below zero, the owner is told that the lead does not sit in alerts a
real account could have sold, before anything else follows. If the headline row holds fewer than 30 alerts in the
M AND ABOVE group, the report says in its first line that the row is too small to read and gives the counts only.

**Overlap.** The same alerts as the split and as the volatility shadow; counted once. Sessions before 2026-11-23
keep their own table (C4) and are labelled development. H1's figures are not read.

**Effort.** One join and one table added to the build of section 5; its tests: every alert in exactly one group,
UNKNOWN never merged, the too-small line, no size constructed.

## 3c. Amendment A1 (2026-12-16, 13:25 ET onward; before any number exists)

**Why an amendment.** The first build (merged the same morning, commit `b190c99`; it never ran on a due read and
labelled nothing) carried six notes, N1 to N6, each described as "the owner's to strike or change before the read".
The owner's brief of 2026-12-16 (about 13:25 ET): "Read the existing registration and distinguish faithful
implementation from substantive amendments. Resolve routine implementation details yourself. Where the definition
changes, record a dated amendment and identify any actual owner decision explicitly; silence is not acceptance."
Three of the six notes were not details: one contradicted an owner ruling already on file, one settled a point the
registration leaves open, two departed from the accepted words. This section replaces them. The notes as first
written are in the history of this file at `b190c99`.

Each point is sorted into one of three classes: FAITHFUL (the accepted text, an existing registration or an owner
ruling already says it; the build follows it), ROUTINE (a detail the text needs and does not decide; settled here),
CHANGE OF DEFINITION (what is computed differs from the accepted words; the authority for the change is named).
Decisions that are the owner's are listed apart, at the end, each with the default the build follows meanwhile.

### A1.1 The unit of every figure (was N1). FAITHFUL

Section 3a: D is "every forward alert the forward record scores (status ok: the same rows amendment F1 averages)",
and C8 asks whether F1's verdict describes alerts with shares listed. F1's verdict is on F1's own net, so every
figure in the split is that net: the forward record's registered bar replay (entry at the open of the first
1-minute candle at or after the alert plus 10 s, the 20% stop, 60 minutes, the record's own cost and its assumed
0.5% locate), computed by its own scorer, unchanged.

It is not an execution-model net (real quotes one second after the bot's decision, the ledger's fills and costs).
The report says so above its first table and the nightly line says "bar-replay nets". The figures of 2026-11-21
quoted in C4 (no flag -5.20% on 37 alerts, flagged +6.21% on 36) were execution-model nets, on alerts the bot
received (77 of 105 had a stored receipt time), under the bot's zero-only stamp: another unit, another population
and another listing source. The development table of this split is therefore not a recomputation of them and is
never compared with them row by row. A difference between a figure here and the execution ledger's figure for the
same alerts is a difference of pricing and cost convention; the report says it is not evidence about the strategy.

### A1.2 One information cutoff, and possession by receipt time (was N2 and N5). CHANGE OF DEFINITION

**Accepted words (C2):** "the last stored list stamped at or before the alert's posting time".
**Authority for the change.** Owner, 2026-11-27, two days after C2 was drafted: "Preserve source time and receipt
time separately; later-arriving snapshots must never be used retrospectively as entry-time knowledge." Owner,
2026-12-16: "apply the registered information cutoff consistently. A list's publication timestamp does not prove
our system possessed it then. Preserve receipt time and identify information received after the cutoff." The first
build's N5 ("the stamp decides") was against the first ruling, and its N2 read the price test at a later instant
than the list. Both are withdrawn.

| | Accepted text / first build | Amendment A1 |
|---|---|---|
| The cutoff | C2: the alert's posting time, for the list. First build: the forward record's entry time, for the price test | ONE cutoff for both facts: the alert's posting time, C2's own instant. (F1's rule treats the alert as known 10 s later; those 10 s are not used. An earlier cutoff can withhold information; it cannot add any) |
| The list | the last list STAMPED at or before the cutoff | the newest stored list whose stored RECEIPT time is at or before the cutoff: the list this system held. The age rule is unchanged and is measured from the list's own stamp, as the bot measures it |
| The price test | first build: the minutes completed before the entry | the minutes completed by the cutoff, same reader and rule (`exec_ledger.Api`, `exec_model.ssr`) |
| A list stamped by the cutoff, received after it | used; counted on a line | NOT used. Identified per alert (`newer_after_cutoff`, `stamp_list`, `stamp_label`) and counted: how many alerts, and for how many of them the later list says something else than the label |
| A price test that began between the cutoff and the entry | made the alert "under the price test" | the label stays as it was at the cutoff; the state at the entry is kept beside it per alert (`pt_at_entry`, `pt_after`) and counted |
| A stored list with no stored receipt time | used by its stamp | UNKNOWN, with a FOURTH cause line beside the three of section 3a: "the list's receipt time was not recorded". What its stamp would say is shown as counts only, never as a label |

Receipt times are stored since the change of 2026-11-27 (commit `a76bc7c`, field `received`). Lists stored before
it carry none. That covers every development session and the first sessions of D (2026-11-23 to 2026-11-25, and
2026-11-27 up to the deploy of that change). Which stored lists carry a receipt time is read from the runner's files, read-only,
and recorded under D2 below before the read. Consequence, stated before any number: UNKNOWN is larger than under
the accepted words, for those sessions; it is never imputed, and the first line of the report says so if it is the
largest row (section 3a, unchanged).

Per alert the output keeps: the list read, its stamp, its receipt time, the newest list by stamp and what it says,
the price-test state at the cutoff and at the entry. Nothing received after the cutoff is overwritten or dropped.

### A1.3 When the split is read, and how many times (was N3). FAITHFUL where the texts agree; one case OPEN (D1)

The texts:
- Amendment F1 (`prereg_alert_fade_2026-11-01.md`): "Decision at the first month-end with n >= 300 forward trades:
  KEEP if mean net > 0 and the session-bootstrap 95% lower bound > 0; DROP if mean net <= 0; otherwise continue to
  n >= 600 and decide on mean net > 0 alone."
- `exec_baseline_2026-11-21.md`: "Alert short, registered forward test (300 alerts, amendment F1) | its own rule,
  unchanged; reported with the flagged / unflagged split".
- C4: "read ONCE, at F1's decision." C8 has a sentence for KEEP and one for DROP, and none for "continue".
- E1: "It adds no sample, no threshold and no reading date", and it speaks of "the 300 read", because the
  volatility challengers are "decided once at 300 forward alerts" by their own registration.

They agree when F1 reads KEEP or DROP at its 300 month-end: the split is read then, once. They do not agree in one
case: F1 reads "continue to 600" there. C4 and C8 point to F1's decision, which is then taken at 600; E1's words and
the challengers' registration point to 300. The first build read at 300 whatever F1 said and never again: that
settled an open point by itself. It is withdrawn.

What the build does now:
1. Before the first finished month with 300 forward trades: nothing, as before. Not even F1's status.
2. From that month on: F1's OWN status at that month-end is computed (its events, its scorer, its rule and seed;
   the figure F1's nightly job prints; nothing by flag).
3. KEEP or DROP: the split is read, once.
4. "continue to 600": nothing is labelled, counted or averaged by flag. The job prints one line saying so and
   waits. At the first finished month with 600 trades F1 decides, and the split is read then, once.

Step 4 is the branch that consumes nothing: a record that has not been read can still be read at either moment; a
read cannot be taken back. It is the default, not a decision made for the owner: see D1.

### A1.4 Insufficient sample is not an unfavourable result (was N4). FAITHFUL; the first build departed

**Accepted words (E1):** the two statistics are "computed as registered, on these rows, each with its count", and
"If the headline row holds fewer than 30 alerts in the M AND ABOVE group, the report says in its first line that
the row is too small to read and gives the counts only." The rule is written for the headline row. The first build
withheld the statistics on every row under 30; that is not what was accepted, and it is withdrawn.

- Headline row (SHARES LISTED, not under the price test) with fewer than 30 alerts in M AND ABOVE: counts only, and
  the first line says: too small to read, "an insufficient sample for the volatility challengers, not a result for
  or against them".
- Rows beside it: their statistics with their counts, as written. The text sets no minimum for them; the report
  says beside the table that a statistic on a few alerts describes those alerts and nothing more.
- C8's sentence carries its count and standard error. Where D holds no SHARES LISTED alert the sentence is "missing
  evidence, not a result". (The first build would have printed "above zero" there: a defect, fixed, with a test.)
- A statistic that cannot be computed is "not computable", never "at or below zero".
- No wording anywhere turns a small or missing sample into "the lead does not sit in sellable alerts". That
  sentence needs a computed statistic at or below zero on a headline row of 30 or more.

### A1.5 Missing records are kept, named and investigated (was N6). FAITHFUL to E1; the first build departed

**Accepted words (E1):** "UNKNOWN (fewer than 10 bars, or the alert is not in the shadow)." The first build stopped
the read on any alert without a line, on the reasoning that this "can only be" a fault in the job. Absence does not
establish its own cause. Withdrawn.

- An alert with no line in the volatility shadow is kept in every table. Its volatility group is UNKNOWN at the
  live rule's weight (1.0, what the shadow's own registration gives an unknown sigma). It is named in the report
  with whether the shadow holds any other line for its session, and the first line of the report says the
  volatility column is INCOMPLETE, how many alerts, and that the cause is not established.
- UNKNOWN volatility has two causes, counted apart: no line; a line with too few bars for a sigma.
- The read is PENDING, and nothing is written but the count of nights, the reason and the names of the alerts
  concerned (`reports/forward_split/postponed.json`), when: a shadow file cannot be read; the shadow's own run has
  not finished (it writes its table first and its summary last: a summary older than its table); its summary is
  dated before the decision month's last session; or more than 2% of the scored alerts have no line. In the last
  case the names are on file so that the cause can be found before anything is read.
- No alert is excluded, silently or otherwise, by any of this. Every check uses the alerts' keys and file state,
  never a result.

### Routine details settled with the build (none changes what is reported about an alert)

| Detail | Setting |
|---|---|
| Failed price-test requests | more than 2% of the alerts: the read is pending that night. A failed request under that share is "price test undetermined": the unknown row, never "not under the price test" |
| A stored list that cannot be read, or whose stamp disagrees with its file name by more than 90 s | UNKNOWN, cause "the stored file cannot be read"; no older list stands in for it |
| Symbol matching | exactly as the bot's own stamp matches (`borrow.BorrowBook.lookup`: the list's spelling) |
| Lists opened for one alert | the 16 newest stamped by the cutoff (4 hours; the age rule is 3) |
| F1's published month count against its recomputed status | if the count says 300 (or 600) and F1's rule, recomputed, says "collecting": pending, never a read |
| A pending read | logged, the job ends normally; said to the owner on the third night, then weekly while it lasts |
| The result file | written last, whole; once it exists the script computes nothing again |

Where it lives: logic `src/sgt/fast/forward_split.py`, runner script `scripts/forward_split.py` (job
`forwardsplit`, 22:25 ET on weekdays), tests `tests/fast/test_forward_split.py` and
`tests/fast/test_forward_split_read.py`. Output, once: `reports/forward_split/report.md`, `alerts.csv`,
`result.json` and one line on the nightly report page, shown for five days from the read.

### Decisions that are the owner's (OPEN; the default is in force until answered)

**D1. If F1 reads "continue to 600" at its 300 month-end, when is the split read?** Arises only in that case.

| | (a) DEFAULT: at F1's KEEP or DROP, at 600 | (b) at the 300 month-end, once, and not again |
|---|---|---|
| Follows | C4 and C8 ("at F1's decision") | E1's "the 300 read"; the first build |
| Consequence | the volatility challengers decide at 300 on every alert, WITHOUT the column by flag; the recommendation of `day_audit_2026-12-15.md` section 6 (the vol-up weight on shorts a real account could sell) cannot be judged on its criteria until the 600 read | C8 has no KEEP or DROP to speak to at the read; the record from 300 to 600 is never split |
| Reversible | yes: nothing has been read | no |

Needed before the first night after the month in which the 300th forward trade falls. The record held 228 after
2026-12-15; if it reaches 300 in December that night is 2027-01-01.

**D2. Lists stored before receipt times were recorded: is any other evidence of possession accepted?**

| | (a) DEFAULT: none | (b) the stored file's own write time |
|---|---|---|
| Label of those alerts | UNKNOWN, cause "the list's receipt time was not recorded" | from the list, if the file's write time is at or before the cutoff |
| Condition | none | only if, on lists that carry both, the file's write time and the stored receipt time agree; checked read-only on the runner and recorded here BEFORE the read, without any result |
| Risk | a larger UNKNOWN row for the first sessions of D | a file copied or rewritten later would carry a false time; the check above is the only guard |

Check for D2 (read-only on the runner as the job user, keys and file times only, no result; run 2026-12-16 16:14 ET):

| | Folders | Files | What was found |
|---|---|---|---|
| Lists stored without a receipt time | 18 day folders, 2026-11-04 to 2026-11-27 | 33 to 36 a day | no file carries the `received` column |
| Lists stored with one | 13 day folders, 2026-11-30 to 2026-12-16 | 32 to 35 a day | every file carries it |
| Write time against recorded receipt, where both exist | the 13 folders | 5 files sampled a day, 65 in all | the file was written 0 to 8 seconds AFTER its recorded receipt (daily medians 1 to 3 s); never before it |
| Write time against the list's own stamp | all 31 folders | the same sample, 155 files | 77 to 968 s after the stamp on the days with a receipt time; 50 to 979 s on the earlier days: the same range, so no sign that an earlier file was copied or rewritten later |

What the check supports and what it leaves open. On the sampled files the write time is a receipt time to within 8
seconds and errs late, which is the safe side (a list read as not yet held gives UNKNOWN, never a label from a list
we did not have). It is a sample of 5 files a day, not every file, and file times cannot show a rewrite that kept the
old time. Scale of the choice: amendment F1's status through 2026-11-27 was "collecting (134/300 trades)", so under
the default (a) about 134 of the first 300 forward trades would carry an UNKNOWN borrow label for this cause.

Recommendation, not a decision (the default (a) stays in force; silence is not acceptance): (b), on one condition
checked before the read and recorded here: every file of the 13 folders, not a sample, has its write time at or
after its recorded receipt and no more than 60 seconds after it. If one file fails, (a) stays.

## 4. What this does not do

No new hypothesis, no new sample, no threshold, no early reading. H1 stays sealed and is not touched. The cohort
review and amendment F1 keep their rules and dates. No locate request, no broker account, no paid data: none is
authorised, and none is needed for this.

## 5. Effort (as estimated in the draft; built 2026-12-16, amended the same day, section 3c)

About a third of a working session: one function that reads the stored list at an alert's time, its tests (the
existing age rule, each of the four labels, UNKNOWN and each of its causes, a list that is missing or malformed, the
diagnostic column with NOT ASSESSABLE), and the report table, built to run only when F1's
decision point is reached. One independent review before it is accepted.
