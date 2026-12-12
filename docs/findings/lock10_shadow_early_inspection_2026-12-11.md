# LOCK-10 shadow: an early inspection of one event, recorded (2026-12-11)

This note stands beside `prereg_lock10_shadow_2026-12-10.md`. The registration's text, definition, boundary,
endpoint and criteria are unchanged, and this note amends none of them.

## What happened

The registration says the shadow's outcomes are read once, at the 300-alert point of the forward record, and that
before then only counts are reported. On 2026-12-11 one event's outcome was read before that point.

- The event: GVH, alert posted 2026-12-11 10:51:44 ET, one of the 10 forward-record events of 2026-12-11, the first
  session after the approval boundary (2026-12-10 20:08:39 ET).
- Who asked and why: the owner, in his audit request of 2026-12-11 (about 14:09 ET), asked whether the approved
  shadow "would have acted, using its unchanged prospective definition".
- How it was read: by calling the shadow's own frozen function (`sgt.fast.lock_shadow.row`, after its frozen check
  passed) on the day's candles from a read-only diagnostic session at about 14:15 ET, before the shadow's first
  scheduled run at 21:45 ET. The shadow's record file was not opened then and has not been opened since.
- What was seen: on the consolidated candles, a signal with a cover at +0.22% net beside the 60-minute rule's
  -9.38% net (a paired difference of about +9.6 points); on the free feed, no signal (class "not seen"). The figures
  are in `trade_audit_2026-12-11_gvh.md` section 5.

## The first scheduled run, verified by counts only

The shadow's first scheduled run was at 21:45 ET on 2026-12-11. It was verified from the job log, the summary line
and a line count of the record file, which was not parsed: no failure marker, the frozen check passes on the
runner, 10 events recorded, forward record 212 of 300. The nightly report reads the previous night's summary, as
it does for every shadow, so the count of 10 first appears in the report of the next session.

One more thing is recorded for completeness. The read-only check that evening printed the forward record's own
rows for all 10 events of the session where GVH's row alone was needed. Those rows are the 60-minute rule's
results, which the forward record publishes every night; they are one side of each pair. No LOCK-10 outcome other
than GVH's was computed, opened or seen.

## What it does and does not change

The definition was frozen before the event and was not touched, so GVH's row is computed exactly as every other
row will be, and it stays in the population. That preserves comparability. It does not make the inspection
irrelevant: one outcome of the planned sample of about 98 is now known to the people who will read the result, and
it is a favorable one for LOCK-10. The reading at the 300-alert point must be reported with this note attached.

Held unchanged from the registration: the endpoint (the forward record's 300th alert), the population and
boundary, the measures, the sufficiency rule and the three possible readings, including "insufficient evidence".

Commitments from this date:

- No further outcome of the shadow is inspected before the registered reading, for any reason short of a new
  written instruction from the owner, which would be recorded here in the same way.
- No tuning: no threshold, variant, exclusion or change of population follows from the GVH reading.
- No selective reporting: the registered reading reports every recorded event, GVH included, and states that GVH
  was seen early.
- Until the reading, the nightly line and any report carry counts only.
