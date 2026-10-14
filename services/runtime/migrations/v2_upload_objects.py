"""Portal-v2 upload ownership registry; v1 upload behavior is unchanged."""
from __future__ import annotations


def apply_postgres(conn) -> None:
    with conn.cursor() as cur:
        cur.execute("""
            CREATE TABLE IF NOT EXISTS v2_upload_objects (
                object_key TEXT PRIMARY KEY,
                tenant_id TEXT NOT NULL,
                owner_username TEXT NOT NULL,
                created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
            )
        """)
    conn.commit()
