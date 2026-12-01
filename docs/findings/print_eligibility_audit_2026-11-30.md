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
  every condition letter. One other per-tape difference was noticed and NOT examined: "G" (Bunched Sold Trade) exists
  on tape C only, is an out-of-sequence type there, and is not in the frozen list. Whether any record contains one in
  its window was not counted.
- The window read is the model's decision to its exit order plus 60 seconds: the model's normal reads. A fill delayed
  by a halt can read trades up to five minutes further; that stretch was not included.
- The misreading stays LATENT: the next record in a tape A or B stock whose window holds an average-price print at a
  level that matters would be affected.

## 5. The proposed correction, and the adoption boundary for review

**The correction** (`sgt.fast.print_rules.clean_trades_per_tape`, version `price-setting-per-tape-v1 2026-12-01`): the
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

Recommendation: A. It costs one extra computation on lines that are rare (1 of 67 so far, and that one would have been
identical), it never alters a registered figure, and it turns a latent difference into a recorded one.
