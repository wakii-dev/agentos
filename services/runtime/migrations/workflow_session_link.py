"""Add workflows.activated_by_session for push-on-delete session cleanup.

When a workflow is activated through the AI team flow, this column stores the
team session ID that created it. On workflow delete (archive), the route uses
this to directly update the session — no JSON column scan required.

NULL for workflows created outside the team flow (builder, direct API, clones).
"""
from __future__ import annotations

POSTGRES_DDL = [
    """
    DO $$ BEGIN
        ALTER TABLE workflows ADD COLUMN IF NOT EXISTS activated_by_session TEXT;
    EXCEPTION WHEN duplicate_column OR undefined_table THEN NULL;
    END $$
    """,
]


def apply_postgres(conn) -> None:
    with conn.cursor() as cur:
        for ddl in POSTGRES_DDL:
            cur.execute(ddl)
    conn.commit()
