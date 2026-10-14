"""Migration: agent_token_budget table.

WS 3.5 — Token budget enforcement per agent/user/tenant.
Mirrors Phase 2 ws-2.2 multi-tenant migration pattern (idempotent).
"""
from __future__ import annotations

POSTGRES_AGENT_TOKEN_BUDGET = [
    """
    CREATE TABLE IF NOT EXISTS agent_token_budget (
        id BIGSERIAL PRIMARY KEY,
        entity_id TEXT NOT NULL,
        level TEXT NOT NULL CHECK (level IN ('agent', 'user', 'tenant')),
        period TEXT NOT NULL CHECK (period IN ('hourly', 'daily', 'monthly')),
        soft_limit BIGINT NOT NULL DEFAULT 0,
        hard_limit BIGINT NOT NULL DEFAULT 0,
        tokens_used BIGINT NOT NULL DEFAULT 0,
        period_start TIMESTAMPTZ NOT NULL DEFAULT NOW(),
        created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
        updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
        UNIQUE(entity_id, level, period)
    )
    """,
    "CREATE INDEX IF NOT EXISTS idx_atb_entity ON agent_token_budget(entity_id)",
    "CREATE INDEX IF NOT EXISTS idx_atb_level ON agent_token_budget(level)",
    "CREATE INDEX IF NOT EXISTS idx_atb_period_start ON agent_token_budget(period_start)",
]

def apply_postgres(conn) -> None:
    """Apply agent_token_budget table to PostgreSQL. Idempotent."""
    with conn.cursor() as cur:
        for ddl in POSTGRES_AGENT_TOKEN_BUDGET:
            cur.execute(ddl)
    conn.commit()
