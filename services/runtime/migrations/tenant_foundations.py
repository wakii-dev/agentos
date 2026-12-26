"""D1 Multi-tenant foundations (tk_22a7848e3a): composite identity —
client_id (= org_id, mapping chốt B), project_id trên bảng tenant-scoped.
Dữ liệu cũ: client_id fill = org_id của row; project_id default NULL."""
from __future__ import annotations

POSTGRES_DDL = [
    """
    ALTER TABLE employee_sessions ADD COLUMN IF NOT EXISTS client_id TEXT;
    """,
    """
    UPDATE employee_sessions SET client_id = org_id WHERE client_id IS NULL;
    """,
    """
    ALTER TABLE employee_sessions ADD COLUMN IF NOT EXISTS project_id TEXT;
    """,
    """
    CREATE INDEX IF NOT EXISTS idx_emp_sessions_client
    ON employee_sessions (client_id);
    """,
]


def apply_postgres(conn) -> None:
    with conn.cursor() as cur:
        for ddl in POSTGRES_DDL:
            cur.execute(ddl)
    conn.commit()
