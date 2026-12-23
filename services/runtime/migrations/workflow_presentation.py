"""Separate portal-v2 presentation read model; the v1 workflow row is unchanged."""
from __future__ import annotations


def apply_postgres(conn) -> None:
    with conn.cursor() as cur:
        cur.execute("SELECT to_regclass('public.workflows') AS workflow_table")
        row = cur.fetchone()
        table = row["workflow_table"] if isinstance(row, dict) else row[0]
        if table is None:
            return  # first pass on a fresh DB; second pass follows phase3
        cur.execute("""
            CREATE TABLE IF NOT EXISTS workflow_presentations (
                workflow_id TEXT PRIMARY KEY REFERENCES workflows(id) ON DELETE CASCADE,
                tenant_id TEXT NOT NULL,
                activated_by_session TEXT NOT NULL,
                presentation_json JSONB NOT NULL
            )
        """)
    conn.commit()
