"""Per-employee session registry (tk_bbeaaeb3c6): 1 bot hỗ trợ tối đa
MAX_EMPLOYEE_SESSIONS (5) nhân viên đồng thời; nhân viên quay lại DÙNG LẠI
session cũ; dọn dẹp = đóng TERMINAL (idle LRU) mà GIỮ session metadata.

session_id trỏ tới session Orca (tạo/nhận từ app/runtime); registry chỉ
map (bot, employee) ↔ session + trạng thái terminal, không tự tạo session."""
from __future__ import annotations

POSTGRES_DDL = [
    """
    CREATE TABLE IF NOT EXISTS employee_sessions (
        id             TEXT PRIMARY KEY,
        org_id         TEXT NOT NULL,
        bot_id         TEXT NOT NULL,
        employee_email TEXT NOT NULL,
        session_id     TEXT NOT NULL UNIQUE,
        status         TEXT NOT NULL DEFAULT 'active'
                       CHECK (status IN ('active', 'idle_terminal')),
        terminal_handle TEXT,
        last_active_at TIMESTAMPTZ NOT NULL DEFAULT now(),
        created_at     TIMESTAMPTZ NOT NULL DEFAULT now()
    )
    """,
    "CREATE UNIQUE INDEX IF NOT EXISTS idx_emp_sessions_bot_email "
    "ON employee_sessions (bot_id, employee_email)",
    "CREATE INDEX IF NOT EXISTS idx_emp_sessions_bot_status "
    "ON employee_sessions (bot_id, status)",
]


def apply_postgres(conn) -> None:
    with conn.cursor() as cur:
        for ddl in POSTGRES_DDL:
            cur.execute(ddl)
    conn.commit()
