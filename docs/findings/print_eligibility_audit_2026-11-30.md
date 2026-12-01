# The frozen execution model reads one condition letter the same way on every tape: audit and a proposed correction (2026-11-30)

Status: audit complete for the question below. A correction is PROPOSED and wired into nothing. The adoption boundary
in section 5 is the owner's decision. This document is separate from the sealed variant `short-ssr-limit-v1` and reads
none of its files.

## 1. The finding

The frozen execution model (`exec_model v1`, `docs/findings/exec_model_2026-11-21.md`) reads the official trades through
`sgt.decision.intrabar.clean_trades`. Its specification says: "price-setting conditions only". The implementation keeps
one list of excluded condition letters for every stock. The two plans that publish the tape do not share one table:

| Letter | Tapes A and B (CTA) | Tape C (UTP) | The frozen list |
|---|---|---|---|
| B | Average Price Trade: never updates last, high or low | Bunched Trade: an ordinary trade | not excluded on any tape |
| W | (no such code) | Average Price Trade | excluded |

Sources read 2026-11-30: CTS Pillar Multicast Output Binary Specification 2.11b (2026-01-29), field "Sale Condition";
UTP Data Feed Services Specification 4.1 (September 2026), sections 3.14.1 and 3.14.2; the data vendor's own code
tables per tape, which agree.

So for a stock listed on tape A or B an average-price print passes the cleaning as if it were a price-setting trade.
What that can and cannot do in the model (recorded by tests in `tests/fast/test_print_rules.py`):

- It cannot create a stop or target crossing by itself: the model looks for a crossing only in a minute whose official
  one-minute bar reached the level, and the bar ignores such prints.
- Inside a minute whose bar did reach the level, it can be taken as the FIRST crossing, which moves the time of the
  exit order by seconds.
- When no usable quote exists it could be taken as "the next trade" for a fill.

## 2. What was counted, and how

Read-only on the runner, counts only; no result of any record was read or printed for the count. The original ledger
(`reports/exec_model/ledger.jsonl`) was not changed and nothing was re-scored.

1. Every ledger record's stock was placed on its tape (one request per stock: the tape field of one of its trades).
2. For each record on tape A or B, every official print from the model's decision to its exit order plus 60 seconds was
   read with its conditions, and the prints carrying "B" were counted. Every such window was read whole.

| Population | Records |
|---|---|
| Ledger (39 shorts, 28 longs; 50 stocks) | 67 |
| On tape C, where the frozen list reads B and W correctly | 57 |
| On tapes A or B | 10 (4 shorts, 6 longs) |
| ... with no average-price print in the model's window | 9 |
| ... with one | 1 |
| Total | 67 = 57 + 9 + 1 |

The registered review's records since 2026-11-23 (4 longs and 6 shorts at the time of the count) are all on tape C:
none is in the group the finding concerns.

## 3. The one record that contains such a print

JMIA short, 2026-11-20 (tape A; before the review cohort). One average-price print of 202 shares, 2,021 seconds after
the entry and 1,580 seconds before the exit, at 0.775 of that record's stop level. The record's entry and exit were both
filled at quotes, and its exit was the 60-minute one. A print at 77.5% of the stop level cannot be a crossing of it, and
no fill of that record was taken from a trade. The print could not have changed the record.

**Result: 0 of the 67 stored records are affected. No re-score is needed and none was made.**

## 4. Limits of this audit

- It answers one question: the letter "B" on tapes A and B, in the records stored on 2026-11-30. It is not a review of
  every condition letter, and the correction is named for what it corrects (`average-price-per-tape-v1`).
- The window read is the model's decision to its exit order plus 60 seconds: the model's normal reads. A fill delayed
  by a halt can read trades up to five minutes further; that stretch was not included.
- The misreading stays LATENT: the next record in a tape A or B stock whose window holds an average-price print at a
  level that matters would be affected.

## 4a. The tape C letter "G", checked separately (2026-12-01)

Asked by the owner before any wiring: "Verify the noticed Tape C 'G' condition against authoritative specifications
and its actual use by the model. If relevant, document and test it separately. Do not quietly broaden the B-only
correction."

| Question | Answer | Source |
|---|---|---|
| What is it? | Bunched Sold Trade: tape C only (CTA has no "G"). In the UTP matrix it updates the consolidated high and low and updates the last sale only when it is the first or only eligible trade of the day: the same row as "Z", Sold (out of sequence) | UTP Data Feed Services Specification 4.1, sections 3.14.1 and 3.14.2 |
| How does the frozen list read it? | It is not in the list, so such a print is kept as price-setting. ("Z", its out-of-sequence sibling, is in the list and is dropped.) | `intrabar.EXCLUDED_CONDITIONS` |
| Does the model actually meet it? | **No occurrence.** Every print inside the model's window was read for all 60 ledger records in tape C stocks (read-only, counts only): over 1.35 million tape C prints, 0 carrying "G". The one window that first exceeded the page bound (FCUV short, 2026-11-13) was then read to its end in ten-minute pieces: 159,452 prints, 0 carrying "G". All 60 windows are complete | runner, 2026-12-01 |
| Is it relevant? | Not on the evidence: it has never been in the data the model read. It is documented here, pinned by a test as untouched, and NOT part of the correction | `tests/fast/test_print_rules.py` |

Seen in the same count and equally outside this correction: "T" (extended hours) on 20 tape C prints inside those
windows; the frozen list drops "U" (extended hours, out of sequence) and not "T". Counted, not examined, not changed.

## 5. The proposed correction, and the adoption boundary for review

**The correction** (`sgt.fast.print_rules.clean_trades_average_price_per_tape`, version `average-price-per-tape-v1 2026-12-01`): the
frozen cleaning row for row, except that an average-price print is dropped on every tape ("B" on tapes A and B, "W" on
tape C, and "B" on a row whose tape is unknown). Tests show it returns exactly what the frozen cleaning returns on
every other row, and that with it the average-price print of section 1 no longer sets the time of a crossing. A test
also pins that the ledger script, the frozen model and the live loop do not use it.

It is not wired into anything. Three ways to adopt it, for the owner to choose:

| | What changes | For | Against |
|---|---|---|---|
| **A. Beside the frozen figure (recommended)** | From a named first session, a ledger line whose stock is on tape A or B and whose window holds an average-price print also carries the model's result under the per-tape cleaning, labelled with its version. The frozen figure stays the authoritative one for the registered reviews. New registrations name the per-tape version | The registered reviews keep one calculation from first trade to last; the difference becomes visible the first time it exists; matches the 2026-11-25 decision on the arithmetic versions (the old one authoritative for existing registrations, the new one beside it) | Two figures on the rare line that differs |
| B. Authoritative from a named first session | From that session every new ledger line is priced with the per-tape cleaning and stamped with its version; earlier lines are untouched | One figure per line; the model matches its own specification from then on | The registered review's sample would mix two cleanings (stamped, but mixed); it changes an authoritative calculation mid-sample |
| C. Leave as is | Nothing | No change to anything registered | The misreading stays latent and unseen until someone recounts |

Under every option: the 67 stored records and their figures stay as they are; nothing is re-scored; the frozen model's
file is not edited (the per-tape cleaning lives beside it); and the first session of adoption is a date AFTER the
decision, never a past one.

**Decision (owner, 2026-12-01): A.** "Prospective parallel calculation only. Frozen cleaning remains authoritative for
existing registered reviews." The wiring is its own reviewed change; merging this document and function activates
nothing.

Recommendation as put to him: A. It costs one extra computation on lines that are rare (1 of 67 so far, and that one would have been
identical), it never alters a registered figure, and it turns a latent difference into a recorded one.

## 6. The wiring of option A (2026-12-01): a parallel calculation, beside the ledger

Its own change (`scripts/exec_parallel.py`, job `execparallel`, 21:29 ET on weekdays, after the ledger's 21:25 run).
What the owner asked of it, and how each point is met:

| Requirement | How |
|---|---|
| "Name the effective session before it begins" | `EFFECTIVE_FROM = "2026-12-03"`, written on 2026-12-01. Settled trades of earlier sessions are never touched (test). If the deploy were to slip past that session's open, the date is moved forward in a new commit before deploying; it is never set to a session that has begun |
| "Preserve both cleaning-version identifiers and outputs" | every line carries `cleaning_frozen` ("exec_model v1 + intrabar.clean_trades (frozen; the authoritative figure)") and `cleaning_parallel` ("exec_model v1 + average-price-per-tape-v1 2026-12-01 (diagnostic only)"), with the whole model result under each |
| "Compute the parallel result for eligible tape A/B records even when no relevant print occurs" | every settled trade in a tape A or B stock is computed twice, whether or not an average-price print was read; the line says how many such prints the calculations read |
| "Distinguish identical, different, and not computed, with reasons" | `identical`; `different` with the fields that differ; `not computed` with why (tape C stock: not an eligible record; the tape could not be read; the official data could not be read; an error, by its type). The last three are tried again on a later night |
| "Do not change sample membership, trading behavior, historical records, or registered decisions" | the step opens the ops database read-only, reads the ledger, and writes one file in its own folder (`reports/exec_parallel/`). The ledger script, the frozen model, the review code, the live loop and the nightly summary do not reference it (test) |

Both results of a record are computed on the SAME night from the SAME fetched quotes and prints (fetched once, cleaned
twice), so a difference between them can only come from the cleaning. The line also says whether tonight's frozen
recomputation equals the line the ledger stored; if it does not, the tape or the row changed after the ledger wrote
it, and the comparison of the two cleanings is still like for like.

Its log line states counts only: settled trades covered, how many in tape A/B stocks (identical / different / not
computed), how many in tape C stocks, how many to be tried again. A record that is to be tried again (tape unread,
data unread or cut at its page bound, an error) makes the step exit as failed, so the existing failure text and the
nightly digest show it; a tape C record is final and does not.

Two cases a reader might otherwise misread (independent review, 2026-12-01):
- **An incomplete tape is never "identical".** A window cut at its page bound, or a failed request, fails the frozen
  side too (both read the same fetched rows): the record is "not computed" and is tried again.
- **A tape the cleaning empties is "different".** If the frozen side has a result and the parallel side has no data,
  the cleaning removed the prints the model needed; that is recorded as a difference with both outputs.

Timing against the ledger (measured on the runner, 2026-12-01): the ledger's 21:25 job made 30 to 47 vendor requests on
each of the last five sessions, 10 to 15 seconds at its own pace, so the 21:29 start does not overlap it. Were it ever
to, a refused request becomes "no data" on either side and is tried again the next night; no figure can be wrong.

What it is not: it is not the authoritative figure for any registered review; it does not correct "G", "T" or any
letter but the average-price code; and a count of "identical" lines is evidence about those records only.
