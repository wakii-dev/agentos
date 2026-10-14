"""run_steps UNIQUE(run_id, step_id) — at-least-once step-creation idempotency.

MR-F / P1-8. A Temporal activity executes AT LEAST ONCE: a transient failure
(worker crash / timeout / network blip) AFTER ``step_started`` committed its row
but BEFORE the activity's success was recorded makes Temporal RETRY the whole
activity — which re-runs ``step_started`` and, because that was a plain ``INSERT``
into a table with NO uniqueness on ``(run_id, step_id)``, created a PHANTOM
DUPLICATE ``run_steps`` row. For an APPROVAL step the duplicate row drags a
duplicate ``create_approval`` with it → a second PENDING approval the operator
must also clear, with the run able to resume on whichever one is signalled.

The fix makes step creation idempotent at the schema level: a UNIQUE constraint
on ``(run_id, step_id)`` lets ``step_started`` use ``INSERT … ON CONFLICT
(run_id, step_id) DO UPDATE`` (an UPSERT) so a retried creation REUSES the
existing row (returns its id) instead of inserting a phantom.

Why ``DO UPDATE`` and not ``DO NOTHING``: ``DO NOTHING`` returns NO row, so
``RETURNING id`` would be empty on a conflict and the caller could not recover
the existing step id. A no-op ``DO UPDATE SET step_type = EXCLUDED.step_type``
(re-asserting the same value) makes the row "affected" so ``RETURNING id`` always
yields the canonical id — on both the first insert and every retry.

Dedup-safe + idempotent (the §4.1 dirty-DB rule): a legacy table may ALREADY
carry phantom duplicates from before this constraint. Adding the UNIQUE index
on a table with duplicates would FAIL and break boot. So this migration first
COLLAPSES any existing duplicate ``(run_id, step_id)`` groups — keeping the
OLDEST row (MIN(id), the canonical first-attempt row) and deleting the later
phantoms — inside a guarded block, THEN creates the UNIQUE index. The index step is
idempotent via ``IF NOT EXISTS``; the dedup DELETE narrows its handler to the
legacy-shape errors ``undefined_table``/``undefined_column`` (TD-0122) so a re-run is
a no-op while a lock-timeout or any other unexpected error PROPAGATES instead of being
swallowed into a green-but-incomplete migrate.
"""
from __future__ import annotations

POSTGRES_DDL = [
    # 1. Collapse pre-existing phantom duplicates (keep the oldest = first attempt).
    #    Guarded so a dirty legacy table self-heals before the UNIQUE index lands.
    """
    DO $$ BEGIN
        DELETE FROM run_steps rs
        USING (
            SELECT run_id, step_id, MIN(id) AS keep_id
            FROM run_steps
            GROUP BY run_id, step_id
            HAVING COUNT(*) > 1
        ) dup
        WHERE rs.run_id = dup.run_id
          AND rs.step_id = dup.step_id
          AND rs.id <> dup.keep_id;
    EXCEPTION WHEN undefined_table OR undefined_column THEN NULL;
    END $$
    """,
    # 2. The UNIQUE index that makes (run_id, step_id) the idempotency key. A
    #    UNIQUE *index* (vs. a named constraint) is enough for ON CONFLICT
    #    (run_id, step_id) inference and is plainly idempotent via IF NOT EXISTS.
    "CREATE UNIQUE INDEX IF NOT EXISTS uq_run_steps_run_step "
    "ON run_steps(run_id, step_id)",
]


def apply_postgres(conn) -> None:
    """Add the UNIQUE(run_id, step_id) idempotency key to run_steps. Dedup-safe
    + idempotent: collapses any pre-existing phantom duplicates first, then adds
    the unique index. Never breaks boot on a dirty DB."""
    with conn.cursor() as cur:
        for ddl in POSTGRES_DDL:
            cur.execute(ddl)
    conn.commit()
