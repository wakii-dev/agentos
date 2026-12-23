"""FX reconciliation run log table — domain-owned schema.

Creates ``domain.fx_run_log`` to persist per-run FX reconciliation audit trails
via ``db_insert`` workflow steps. One row per workflow run (keyed by run_id).

Row semantics:
  - ``run_id`` is the PRIMARY KEY — one canonical log entry per run, idempotent
    on retries. Auto-injected by the ``db_insert`` activity from the execution context.
  - ``tenant_id`` is auto-injected by the ``db_insert`` activity from the JWT
    ``chain`` claim; links the run to the owning tenant for audit isolation.
  - ``workflow_name`` identifies the workflow that produced this run (string literal
    from the step, always a scalar).
  - ``created_at`` is the insertion timestamp (database-side DEFAULT).

Schema lives in the ``domain`` schema (not ``public``) — the platform schema
isolation enforced by ``db_insert._validate_schema_conn`` ensures platform
tables (runs, approvals, etc.) are unreachable from workflow steps.

Idempotent: safe to re-run on any existing database.
"""
from __future__ import annotations

POSTGRES_DDL = [
    """
    CREATE TABLE IF NOT EXISTS domain.fx_run_log (
        tenant_id    TEXT        NOT NULL,
        run_id       TEXT        PRIMARY KEY,
        workflow_name TEXT       NOT NULL DEFAULT '',
        created_at   TIMESTAMPTZ NOT NULL DEFAULT NOW()
    )
    """,
    """
    CREATE INDEX IF NOT EXISTS idx_fx_run_log_tenant
    ON domain.fx_run_log (tenant_id)
    """,
]


def apply_postgres(conn) -> None:
    """Create domain.fx_run_log and indexes. Idempotent."""
    with conn.cursor() as cur:
        for ddl in POSTGRES_DDL:
            cur.execute(ddl)
    conn.commit()
