"""D1-P2 (tk_37e0947a30) thành phần 3 — bảng org_brain (namespace
org.brain.<client_id>.*). Idempotent."""
from __future__ import annotations

POSTGRES_DDL = [
    """
    CREATE TABLE IF NOT EXISTS org_brain (
        client_id TEXT NOT NULL,
        path TEXT NOT NULL,
        value JSONB NOT NULL DEFAULT 'null'::jsonb,
        updated_at BIGINT NOT NULL DEFAULT 0,
        PRIMARY KEY (client_id, path)
    );
    """,
]


def apply_postgres(conn) -> None:
    with conn.cursor() as cur:
        for ddl in POSTGRES_DDL:
            cur.execute(ddl)
    conn.commit()
