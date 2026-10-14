"""Human tasks table — human-in-the-loop inbox for OTP/captcha/manual entry.

Stage 3 deliverable D7 — Agent Browser Recording (Phase B+C).
"""
from __future__ import annotations

POSTGRES_HUMAN_TASKS = [
    """
    CREATE TABLE IF NOT EXISTS human_tasks (
        id TEXT PRIMARY KEY,
        task_type TEXT NOT NULL,
        title TEXT NOT NULL,
        description TEXT NOT NULL DEFAULT '',
        input_fields JSONB NOT NULL DEFAULT '[]'::jsonb,
        status TEXT NOT NULL DEFAULT 'pending'
            CHECK (status IN ('pending','completed','expired','cancelled')),
        response_data JSONB,
        tenant_id TEXT NOT NULL,
        agent_id TEXT NOT NULL,
        recording_id TEXT,
        step_seq INTEGER,
        created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
        expires_at TIMESTAMPTZ,
        completed_at TIMESTAMPTZ,
        completed_by TEXT
    )
    """,
    "CREATE INDEX IF NOT EXISTS idx_human_tasks_tenant_status ON human_tasks(tenant_id, status)",
    "CREATE INDEX IF NOT EXISTS idx_human_tasks_agent ON human_tasks(agent_id)",
]


def apply_postgres(conn) -> None:
    """Apply human_tasks table to PostgreSQL. Idempotent."""
    with conn.cursor() as cur:
        for ddl in POSTGRES_HUMAN_TASKS:
            cur.execute(ddl)
    conn.commit()



