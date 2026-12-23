"""Migration: team_sessions + onboarding_sessions tables.

Persistence migration — moves in-memory stores to PostgreSQL.
Idempotent: safe to re-run.
"""
from __future__ import annotations

POSTGRES_DDL = [
    """
    CREATE TABLE IF NOT EXISTS team_sessions (
        id TEXT PRIMARY KEY,
        tenant_id TEXT NOT NULL,
        data JSONB NOT NULL DEFAULT '{}',
        created_at TIMESTAMPTZ DEFAULT NOW(),
        updated_at TIMESTAMPTZ DEFAULT NOW()
    )
    """,
    "CREATE INDEX IF NOT EXISTS idx_team_sessions_tenant ON team_sessions(tenant_id)",
    """
    CREATE TABLE IF NOT EXISTS onboarding_sessions (
        id TEXT PRIMARY KEY,
        tenant_id TEXT NOT NULL,
        name TEXT DEFAULT '',
        intent TEXT DEFAULT '',
        data JSONB NOT NULL DEFAULT '{}',
        status TEXT DEFAULT 'active',
        created_at TIMESTAMPTZ DEFAULT NOW(),
        updated_at TIMESTAMPTZ DEFAULT NOW()
    )
    """,
    "CREATE INDEX IF NOT EXISTS idx_onboarding_sessions_tenant ON onboarding_sessions(tenant_id)",
]


def apply_postgres(conn) -> None:
    """Apply team_sessions + onboarding_sessions DDL. Idempotent."""
    with conn.cursor() as cur:
        for ddl in POSTGRES_DDL:
            cur.execute(ddl)
    conn.commit()
