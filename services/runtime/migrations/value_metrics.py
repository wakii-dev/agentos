"""Value-tracking / ROI layer schema (T-01, R-06/R-13).

Idempotent. Follows the ``multi_tenant.py`` pattern (a ``apply_postgres(conn)``
entrypoint registered from ``migrations.apply``).

What it does:
  * ``business_outcomes`` — the durable KPI/trend snapshot sink the ROI rollup
    writes period snapshots into (``captured_by_worker_id`` names the digital
    worker that captured the number).
  * Composite indexes for the group-by dimensions used by the metrics pipeline
    (R-07/R-13): runs(tenant_id, started_at), run_steps(run_id, step_type,
    status), approvals(run_id, status).

``runs.tenant_id`` is NOT touched here any more — ``agentos_core`` declares it and
``store.create_run`` stamps it at write time, so there is no column to add and no
``inputs_json->>'chain'`` backfill to run on a v3 database.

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
        captured_by_worker_id TEXT,
        source_run_id TEXT,
        metadata JSONB DEFAULT '{}'::jsonb
    )
    """,
    "CREATE INDEX IF NOT EXISTS idx_business_outcomes_tenant ON business_outcomes(tenant_id)",
    "CREATE INDEX IF NOT EXISTS idx_business_outcomes_metric ON business_outcomes(metric_name)",
    # ``runs.tenant_id`` is declared by ``agentos_core`` (stamped at create time by
    # ``store.create_run``), so the v2 "ADD COLUMN + backfill from
    # inputs_json->>'chain'" pair is gone: there is no pre-tenant_id run to repair
    # in a v3 database.
    # Group-by / window indexes (R-07/R-13). The two ``runs`` index NAMES below are
    # the canonical ones declared by ``agentos_core``, so these are no-ops rather
    # than a second copy under a different name.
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
