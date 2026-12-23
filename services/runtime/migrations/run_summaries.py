"""``run_summaries`` — the end-of-run summary card (spec teach-recorded-workflow-e2e
D-12 / D-14, R-15).

ONE row per run (``run_id`` is the primary key and an FK to ``runs``). ``numbers``
is the deterministic table taken from the run's reconcile/report output — the
source of truth. ``narrative`` is the optional sentence the light tier writes; it
is kept only if the verifier found every number in it in ``numbers`` and the output
guard passed:

* ``narrative_status`` — ``verified`` (kept) | ``held`` (rejected by the verifier
  or the guard; ``narrative`` is NULL so unverified text is never stored) |
  ``none`` (no narrative was attempted).
* ``object_keys`` — the result files on object storage (MinIO), served only through
  a short-lived presign behind the API's permission check.

Vocabulary from ``_status_vocab`` (named CHECK). Idempotent (``IF NOT EXISTS``);
requires ``runs`` (core DDL).
"""
from __future__ import annotations

from ._status_vocab import check_clause as _chk
from ._tenant_rls import tenant_rls_statements

STATEMENTS: tuple[str, ...] = (
    f"""
    CREATE TABLE IF NOT EXISTS run_summaries (
        run_id            TEXT PRIMARY KEY REFERENCES runs(run_id),
        tenant_id         TEXT NOT NULL,
        numbers           JSONB NOT NULL DEFAULT '{{}}'::jsonb,
        narrative         TEXT,
        narrative_status  TEXT NOT NULL DEFAULT 'none'
                          {_chk('run_summaries', 'narrative_status')},
        object_keys       JSONB NOT NULL DEFAULT '[]'::jsonb,
        created_at        TIMESTAMPTZ NOT NULL DEFAULT NOW(),
        CONSTRAINT chk_run_summaries_narrative_held
            CHECK (narrative_status = 'verified' OR narrative IS NULL)
    )
    """,
    "CREATE INDEX IF NOT EXISTS idx_run_summaries_tenant "
    "ON run_summaries (tenant_id, created_at DESC)",
    *tenant_rls_statements("run_summaries"),
)


def apply_postgres(conn) -> None:
    """Apply the table, its index and the tenant policy. Safe to call repeatedly."""
    with conn.cursor() as cur:
        for statement in STATEMENTS:
            cur.execute(statement)


__all__ = ["STATEMENTS", "apply_postgres"]
