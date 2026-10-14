"""Tax reconciliation output table — domain-owned schema.

Creates ``domain.reconciliation_results`` for the tax domain to persist
per-invoice reconciliation outcomes via ``db_insert`` workflow steps.

Row semantics:
  - One canonical result per (tenant_id, invoice_id) — the PRIMARY KEY.
  - ``tenant_id`` is auto-injected by the ``db_insert`` activity from the
    JWT ``chain`` claim; never supplied by the workflow author.
  - ``run_id`` is auto-injected from the execution context; links each row
    to ``public.runs`` for audit drill-down.
  - ``bi_amount`` / ``cqt_amount`` are the raw totals from BI and CQT systems
    respectively; both nullable (absent if one side had no record).
  - ``status`` carries the reconciliation verdict: 'match', 'mismatch',
    'only_bi', 'only_cqt', 'flagged'. Indexed partially for the two
    actionable states (mismatch + flagged) that drive review queues.

Schema lives in the ``domain`` schema (not ``public``) — the platform schema
isolation enforced by ``db_insert._validate_schema_conn`` ensures platform
tables (runs, approvals, etc.) are unreachable from workflow steps.

Idempotent: safe to re-run on any existing database.
"""
from __future__ import annotations

POSTGRES_DDL = [
    # ── Main reconciliation results table ────────────────────────────────────
    # PRIMARY KEY (tenant_id, invoice_id): one canonical result per invoice per
    # tenant. This enforces the business invariant (a reconciliation run for the
    # same period MUST resolve the prior result before re-inserting) while keeping
    # queries simple: SELECT ... WHERE tenant_id = $1 AND invoice_id = $2.
    # Contrast with PRIMARY KEY (run_id, invoice_id): that would accumulate one
    # row per run and require callers to know the latest run_id, making the table
    # an implicit time-series log rather than a current-state store.
    """
    CREATE TABLE IF NOT EXISTS domain.reconciliation_results (
        tenant_id   TEXT        NOT NULL,
        invoice_id  TEXT        NOT NULL,
        run_id      TEXT,
        bi_amount   NUMERIC,
        cqt_amount  NUMERIC,
        status      TEXT        CHECK (status IN ('match', 'mismatch', 'only_bi', 'only_cqt', 'flagged')),
        created_at  TIMESTAMPTZ NOT NULL DEFAULT NOW(),
        PRIMARY KEY (tenant_id, invoice_id)
    )
    """,
    # ── Indexes ───────────────────────────────────────────────────────────────
    # Tenant + status lookup: the review queue reads rows by tenant filtered to
    # actionable states. The partial index covers only the two non-trivial states.
    """
    CREATE INDEX IF NOT EXISTS idx_recon_results_tenant_status
    ON domain.reconciliation_results (tenant_id, status)
    WHERE status IN ('mismatch', 'flagged')
    """,
    # run_id lookup: the run detail UI drills down via run_id to show all rows
    # written by a single workflow execution. Nullable, but indexed when set.
    """
    CREATE INDEX IF NOT EXISTS idx_recon_results_run_id
    ON domain.reconciliation_results (run_id)
    WHERE run_id IS NOT NULL
    """,
    # created_at descending: chronological listing within a tenant.
    """
    CREATE INDEX IF NOT EXISTS idx_recon_results_tenant_created
    ON domain.reconciliation_results (tenant_id, created_at DESC)
    """,
]


def apply_postgres(conn) -> None:
    """Create domain.reconciliation_results and indexes. Idempotent."""
    with conn.cursor() as cur:
        for ddl in POSTGRES_DDL:
            cur.execute(ddl)
    conn.commit()
