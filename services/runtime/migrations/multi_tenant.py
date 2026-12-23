"""Multi-tenant schema: tenant_config + tenant_cost_ledger tables.

WS 2.2 — Per-tenant configuration and cost accounting.
"""
from __future__ import annotations

POSTGRES_MULTI_TENANT = [
    """
    CREATE TABLE IF NOT EXISTS tenant_config (
        id BIGSERIAL PRIMARY KEY,
        tenant_id TEXT NOT NULL,
        key TEXT NOT NULL,
        value TEXT NOT NULL DEFAULT '',
        secret BOOLEAN NOT NULL DEFAULT FALSE,
        created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
        updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
        UNIQUE(tenant_id, key)
    )
    """,
    "CREATE INDEX IF NOT EXISTS idx_tenant_config_tenant ON tenant_config(tenant_id)",
    # NOTE: provisioned-ahead — `tenant_cost_ledger` is created but not yet written
    # or read by application code (no INSERT/SELECT outside its isolation test). It
    # is the planned sink for per-tenant compute cost feeding `cost_per_run_usd` in
    # the ROI/value-tracking layer (see docs/specs/value-tracking-roi-layer.html and
    # docs/roadmap/decisions/0019-multi-tenant-architecture.md). Kept so the wiring
    # lands without a follow-up migration; do NOT drop while that roadmap item is open.
    """
    CREATE TABLE IF NOT EXISTS tenant_cost_ledger (
        id BIGSERIAL PRIMARY KEY,
        tenant_id TEXT NOT NULL,
        period TEXT NOT NULL,
        category TEXT NOT NULL DEFAULT 'compute',
        amount_usd NUMERIC(12, 4) NOT NULL DEFAULT 0,
        metadata_json JSONB NOT NULL DEFAULT '{}',
        created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
        UNIQUE(tenant_id, period, category)
    )
    """,
    "CREATE INDEX IF NOT EXISTS idx_tenant_cost_tenant ON tenant_cost_ledger(tenant_id)",
    "CREATE INDEX IF NOT EXISTS idx_tenant_cost_period ON tenant_cost_ledger(period)",
]

def apply_postgres(conn) -> None:
    """Apply multi-tenant tables to PostgreSQL. Idempotent."""
    with conn.cursor() as cur:
        for ddl in POSTGRES_MULTI_TENANT:
            cur.execute(ddl)
    conn.commit()
