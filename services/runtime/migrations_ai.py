"""Migration: ai_invocations table for LLM audit trail (D0.3).

PostgreSQL only. Separate from agent_invocations — AI-specific columns
(tokens, latency, redaction, model tier) don't belong in the agent execution table.
"""
from __future__ import annotations

POSTGRES_AI_SCHEMA = [
    """
    CREATE TABLE IF NOT EXISTS ai_invocations (
        invocation_id TEXT PRIMARY KEY,
        tenant_id TEXT NOT NULL DEFAULT 'synthetic',
        domain TEXT,
        actor TEXT,
        feature TEXT NOT NULL,
        model TEXT NOT NULL,
        model_tier TEXT,
        input_tokens INTEGER,
        output_tokens INTEGER,
        cache_read_tokens INTEGER,
        cache_creation_tokens INTEGER,
        latency_ms INTEGER,
        status TEXT NOT NULL,
        error_code TEXT,
        fallback BOOLEAN DEFAULT FALSE,
        redaction_policy_key TEXT,
        redaction_applied BOOLEAN DEFAULT FALSE,
        idempotency_key TEXT,
        run_id TEXT,
        template_id TEXT,
        request_hash TEXT,
        response_hash TEXT,
        provider TEXT,
        cost_usd NUMERIC(18,8),
        step_id TEXT,
        agent_id TEXT,
        preflight_input_tokens INTEGER,
        max_input_tokens INTEGER,
        usage_unavailable BOOLEAN DEFAULT FALSE,
        created_at TIMESTAMPTZ NOT NULL
    )
    """,
    "ALTER TABLE ai_invocations ADD COLUMN IF NOT EXISTS provider TEXT",
    "ALTER TABLE ai_invocations ADD COLUMN IF NOT EXISTS cost_usd NUMERIC(18,8)",
    "ALTER TABLE ai_invocations ADD COLUMN IF NOT EXISTS step_id TEXT",
    "ALTER TABLE ai_invocations ADD COLUMN IF NOT EXISTS agent_id TEXT",
    "ALTER TABLE ai_invocations ADD COLUMN IF NOT EXISTS preflight_input_tokens INTEGER",
    "ALTER TABLE ai_invocations ADD COLUMN IF NOT EXISTS max_input_tokens INTEGER",
    "ALTER TABLE ai_invocations ADD COLUMN IF NOT EXISTS usage_unavailable BOOLEAN DEFAULT FALSE",
    "CREATE INDEX IF NOT EXISTS idx_ai_inv_tenant_feature_ts ON ai_invocations(tenant_id, feature, created_at)",
    "CREATE INDEX IF NOT EXISTS idx_ai_inv_run ON ai_invocations(run_id)",
    "CREATE UNIQUE INDEX IF NOT EXISTS idx_ai_inv_idempotency ON ai_invocations(idempotency_key) WHERE idempotency_key IS NOT NULL",
]


def apply_postgres(conn) -> None:
    """Apply ai_invocations DDL to a psycopg connection."""
    with conn.cursor() as cur:
        for ddl in POSTGRES_AI_SCHEMA:
            cur.execute(ddl)
    conn.commit()
