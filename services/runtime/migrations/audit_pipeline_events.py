"""D1-P2 (tk_37e0947a30) thành phần 5 — bảng audit_pipeline_events (schema
chuẩn: flow_id/client_id/actor_hash/mcp_tools_called/files_read/diff_stats/
token_cost_usd/outcome). Idempotent."""
from __future__ import annotations

POSTGRES_DDL = [
    """
    CREATE TABLE IF NOT EXISTS audit_pipeline_events (
        id BIGSERIAL PRIMARY KEY,
        flow_id TEXT NOT NULL,
        client_id TEXT NOT NULL,
        actor_hash TEXT NOT NULL,
        payload JSONB NOT NULL DEFAULT '{}'::jsonb,
        outcome TEXT NOT NULL DEFAULT 'ok',
        created_at BIGINT NOT NULL DEFAULT 0
    );
    """,
    """
    CREATE INDEX IF NOT EXISTS idx_audit_pipeline_flow
    ON audit_pipeline_events (flow_id, created_at);
    """,
    """
    CREATE INDEX IF NOT EXISTS idx_audit_pipeline_client
    ON audit_pipeline_events (client_id, created_at);
    """,
]


def apply_postgres(conn) -> None:
    with conn.cursor() as cur:
        for ddl in POSTGRES_DDL:
            cur.execute(ddl)
    conn.commit()
