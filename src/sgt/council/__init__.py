"""Benchmark scaffold for an agent council (owner brief 2026-12-15): research plumbing only.

Nothing here is on a trading path. No module of the books, the brokers or the nightly jobs imports this package, and
this package imports none of them, no HTTP client and no model vendor's library (``tests/council/test_isolation.py``).
The only providers that exist are ``Disabled`` (the default: every call is refused) and ``Scripted`` (fixtures), so no
paid inference can be made from here. A decision produced here places no order and sizes nothing: size is not a field
of the schema.

- ``schema``: the decision a council or a single agent must return to count as a trading signal at all.
- ``evidence``: timestamped evidence packs with an information cutoff; retrieved text is data, never instructions.
- ``provider``: the model interface, with token and latency accounting.
- ``budget``: per-event and per-day ceilings on calls, tokens and dollars, checked before a call is made.
- ``council``: one single-agent arm and one compact council arm (independent first round, one challenge round, a
  committee), with a deadline.
- ``evaluate``: the same events for every arm, entries priced when the decision becomes available, no-trade counted.
"""
