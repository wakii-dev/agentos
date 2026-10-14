"""Value-tracking / ROI layer schema (T-01, R-06/R-13).

Idempotent. Follows the ``multi_tenant.py`` pattern (a ``apply_postgres(conn)``
entrypoint registered from ``migrations.apply``).

What it does:
  * Ensure ``runs.tenant_id`` column exists and backfill it from the
    server-authoritative ``inputs_json->>'chain'`` (the established tenant
    source, see ``routes_runs_views._run_chain``). The column is an indexed
    convenience for fast tenant-scoped aggregation; queries still treat
    ``inputs_json->>'chain'`` as the source of truth where the column is NULL.
  * Composite indexes for the group-by dimensions used by the metrics pipeline
    (R-07/R-13): runs(tenant_id, started_at), run_steps(run_id, step_type,
    status), approvals(run_id, status).

No new business table is created — durable trend snapshots reuse
``business_outcomes`` and assumptions reuse ``tenant_config`` (see spec §4.5).
"""
from __future__ import annotations

POSTGRES_VALUE_METRICS = [
    # business_outcomes — durable KPI/trend snapshot sink (D2). Defined here
    # idempotently because the legacy casan_business_outcomes.sql is not wired
    # into the runtime migration chain; the ROI rollup writes period snapshots
    # into this table, so it must exist. Schema matches the canonical CASAN one.
    """
    CREATE TABLE IF NOT EXISTS business_outcomes (
        id BIGSERIAL PRIMARY KEY,
        tenant_id TEXT NOT NULL DEFAULT 'default',
        domain_pack TEXT NOT NULL,
        metric_name TEXT NOT NULL,
        metric_value NUMERIC NOT NULL,
        unit TEXT NOT NULL DEFAULT '',
        period_start TIMESTAMPTZ NOT NULL,
        period_end TIMESTAMPTZ NOT NULL,
        captured_at TIMESTAMPTZ DEFAULT NOW(),
        captured_by_agent_id TEXT,
        source_run_id TEXT,
        metadata JSONB DEFAULT '{}'::jsonb
    )
    """,
    "CREATE INDEX IF NOT EXISTS idx_business_outcomes_tenant ON business_outcomes(tenant_id)",
    "CREATE INDEX IF NOT EXISTS idx_business_outcomes_metric ON business_outcomes(metric_name)",
    # runs.tenant_id — convenience column for fast tenant-scoped scans. Nullable;
    # backfilled below from inputs_json->>'chain'. Wrapped so a concurrent apply
    # cannot fail the whole migration on a duplicate column.
    """
    DO $$ BEGIN
        ALTER TABLE runs ADD COLUMN IF NOT EXISTS tenant_id TEXT;
    EXCEPTION WHEN duplicate_column OR undefined_table THEN NULL;
    END $$
    """,
    # Backfill from the authoritative chain claim recorded at run start.
    """
    UPDATE runs
       SET tenant_id = inputs_json->>'chain'
     WHERE tenant_id IS NULL
       AND inputs_json ? 'chain'
       AND COALESCE(inputs_json->>'chain', '') <> ''
    """,
    # Group-by / window indexes (R-07/R-13).
    "CREATE INDEX IF NOT EXISTS idx_runs_tenant_started ON runs(tenant_id, started_at)",
    "CREATE INDEX IF NOT EXISTS idx_runs_workflow_started ON runs(workflow_id, started_at)",
    "CREATE INDEX IF NOT EXISTS idx_run_steps_type_status "
    "ON run_steps(run_id, step_type, status)",
    "CREATE INDEX IF NOT EXISTS idx_approvals_run_status ON approvals(run_id, status)",
    # business_outcomes durable-snapshot lookups by (tenant, metric, period).
    "CREATE INDEX IF NOT EXISTS idx_business_outcomes_tenant_metric_period "
    "ON business_outcomes(tenant_id, metric_name, period_start)",
]


def apply_postgres(conn) -> None:
    """Apply value-metrics schema to PostgreSQL. Idempotent."""
    with conn.cursor() as cur:
        for ddl in POSTGRES_VALUE_METRICS:
            cur.execute(ddl)
    conn.commit()
