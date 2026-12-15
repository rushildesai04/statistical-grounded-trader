"""The evidence record: what the system had observed about each alert, and when it first observed it.

Owner 2026-12-15 (council brief, step 1): "Build ... the record-only evidence collector." "Use an event-triggered
collector or bounded queue rather than a nightly job that reconstructs an alert retrospectively. Reuse existing
observations where possible; avoid duplicating news, beta, and quote requests." "A story published earlier but
discovered afterward was not necessarily available to our system at entry. Preserve that distinction. Never silently
backfill an earlier evidence pack." "Store collected evidence, not generated explanations or future outcomes."

``collector`` is a separate process. It makes NO request to any vendor and writes to no trading table: it opens the
ops database read-only, sees each alert the listener has recorded, and for the minutes that follow writes one
append-only line each time one of the listener's own observations about that alert first appears (the borrow
facts, the news gate's verdict, the context read, the beta, the print the entry used). Nothing here imports a
trading module, an HTTP client or a model library (``tests/evidence/test_isolation.py``).

A "pack" (what was available before a deadline) is DERIVED from those lines on request (``collector.pack``) and is
never stored, so it can never be rewritten or backfilled. Collection is not evidence that any of it predicts
anything.
"""
