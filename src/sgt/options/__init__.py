"""Options arm scaffolding (2026-12-02): contract selection and an isolated, read-only data recorder.

Approved scope (owner, 2026-12-02): the specification and a no-cost recorder. No option order exists in this package
and none is authorized. The recorder measures feasibility and data quality only; it stores no option price and
computes no cost, return or edge (docs/findings/options_arm_plan_2026-12-02.md, Stage 2).

Isolation: nothing here imports a book, a ledger, a broker adapter or a registered study, and nothing outside this
package's own folder under reports/ is written.
"""
