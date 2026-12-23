"""Migration: ai_team_audit_events table (Addendum A7).

Audit trail for AI team creation sessions — tracks every user action
through the 6-phase workflow.

DDL only — runtime helpers live in services.runtime.ai.ai_team_audit.
"""
from __future__ import annotations

POSTGRES_AI_TEAM_AUDIT = [
    """
    CREATE TABLE IF NOT EXISTS ai_team_audit_events (
        id TEXT PRIMARY KEY,
        tenant_id TEXT NOT NULL,
        session_id TEXT NOT NULL,
        user_id TEXT NOT NULL DEFAULT '',
        action TEXT NOT NULL,
        phase TEXT,
        before_state JSONB,
        after_state JSONB,
        llm_request_id TEXT,
        token_usage JSONB,
        created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
    )
    """,
    "CREATE INDEX IF NOT EXISTS idx_ai_team_audit_tenant_session ON ai_team_audit_events(tenant_id, session_id)",
    "CREATE INDEX IF NOT EXISTS idx_ai_team_audit_created ON ai_team_audit_events(created_at)",
]

def apply_postgres(conn) -> None:
    """Apply ai_team_audit_events DDL to PostgreSQL. Idempotent."""
    with conn.cursor() as cur:
        for ddl in POSTGRES_AI_TEAM_AUDIT:
            cur.execute(ddl)
    conn.commit()
