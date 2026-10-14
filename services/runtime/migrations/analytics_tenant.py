"""objectives + bottleneck_snapshots tenant_id (Phase-1 schema invariant).

Both tables are keyed by a free-text ``workspace`` that ALREADY equals the
tenant (chain) — it is set from ``tenant_of(p)`` at the API layer
(``routes_goals`` / ``routes_diagnosis``) and every read is strictly filtered
``WHERE workspace = %s``. The user-facing readers are therefore already
tenant-scoped (see REPORT: both HAVE user-facing readers).

Phase-1 still adds an explicit ``tenant_id TEXT`` column + index so tenant
isolation is a uniform SCHEMA INVARIANT across every tenant-scoped table (not an
implicit convention tucked inside a column named ``workspace``). The writers
stamp ``tenant_id = workspace`` going forward; this migration backfills existing
rows the same way. Reads continue to use ``workspace`` (no behaviour change) —
the column future-proofs a later rename / cross-table tenant join.

Idempotent + self-healing. Bound/compared as TEXT.
"""
from __future__ import annotations

POSTGRES_ANALYTICS_TENANT = [
    # objectives.tenant_id (= workspace).
    """
    DO $$ BEGIN
        ALTER TABLE objectives ADD COLUMN IF NOT EXISTS tenant_id TEXT;
    EXCEPTION WHEN duplicate_column OR undefined_table THEN NULL;
    END $$
    """,
    "CREATE INDEX IF NOT EXISTS idx_objectives_tenant ON objectives(tenant_id)",
    """
    UPDATE objectives
       SET tenant_id = workspace
     WHERE (tenant_id IS NULL OR tenant_id = '')
       AND COALESCE(workspace, '') <> ''
    """,
    # bottleneck_snapshots.tenant_id (= workspace).
    """
    DO $$ BEGIN
        ALTER TABLE bottleneck_snapshots ADD COLUMN IF NOT EXISTS tenant_id TEXT;
    EXCEPTION WHEN duplicate_column OR undefined_table THEN NULL;
    END $$
    """,
    "CREATE INDEX IF NOT EXISTS idx_bottleneck_snapshots_tenant "
    "ON bottleneck_snapshots(tenant_id)",
    """
    UPDATE bottleneck_snapshots
       SET tenant_id = workspace
     WHERE (tenant_id IS NULL OR tenant_id = '')
       AND COALESCE(workspace, '') <> ''
    """,
]


def apply_postgres(conn) -> None:
    """Apply objectives/bottleneck_snapshots tenant column. Idempotent."""
    with conn.cursor() as cur:
        for ddl in POSTGRES_ANALYTICS_TENANT:
            cur.execute(ddl)
    conn.commit()
