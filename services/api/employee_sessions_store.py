"""Store CRUD cho employee_sessions (tk_bbeaaeb3c6) — PG portal registry."""
from __future__ import annotations

from typing import Any

from contextlib import contextmanager

from services.api.config import get_db_url
from services.runtime.db_pool import pooled_connection

MAX_EMPLOYEE_SESSIONS = 5


@contextmanager
def _cursor():
    """CM giống orgs._rows/_exec — commit/rollback qua db_pool."""
    with pooled_connection(get_db_url()) as conn, conn.cursor() as cur:
        yield cur


def _rows(sql: str, args: tuple = ()) -> list[dict[str, Any]]:
    with _cursor() as cur:
        cur.execute(sql, args)
        rows = cur.fetchall()
        cols = [c.name for c in cur.description] or []
    # pooled path đã dict_row (r là dict); direct path trả tuple → zip theo cột
    if rows and isinstance(rows[0], dict):
        return rows
    return [dict(zip(cols, r)) for r in rows]


def _exec(sql: str, args: tuple = ()) -> None:
    with _cursor() as cur:
        cur.execute(sql, args)


def list_active(org_id: str, bot_id: str) -> list[dict[str, Any]]:
    return _rows(
        'SELECT id, org_id AS "clientId", employee_email AS "employeeEmail", '
        'session_id AS "sessionId", status, terminal_handle AS "terminalHandle", '
        'extract(epoch from last_active_at)*1000 AS "lastActiveAtMs" '
        'FROM employee_sessions WHERE org_id=%s AND bot_id=%s '
        'ORDER BY last_active_at DESC',
        (org_id, bot_id),
    )


def get_by_employee(org_id: str, bot_id: str, employee: str) -> dict[str, Any] | None:
    rows = _rows(
        'SELECT id, employee_email AS "employeeEmail", session_id AS "sessionId", '
        'status, terminal_handle AS "terminalHandle" FROM employee_sessions '
        'WHERE org_id=%s AND bot_id=%s AND employee_email=%s LIMIT 1',
        (org_id, bot_id, employee),
    )
    # nhân viên quay lại: chạm last_active_at + kích hoạt lại nếu idle
    if rows:
        _exec(
            "UPDATE employee_sessions SET last_active_at=now(), "
            "status='active' WHERE id=%s",
            (rows[0]["id"],),
        )
        rows[0]["status"] = "active"
    return rows[0] if rows else None


def upsert(sess: dict[str, Any]) -> None:
    _exec(
        "INSERT INTO employee_sessions (id, org_id, bot_id, employee_email, "
        "session_id, status, terminal_handle) VALUES (%s,%s,%s,%s,%s,%s,%s)",
        (sess["id"], sess["org_id"], sess["bot_id"], sess["employee_email"],
         sess["session_id"], sess["status"], sess.get("terminal_handle")),
    )


def mark_idle_terminal(org_id: str, bot_id: str, row_id: str) -> str | None:
    rows = _rows(
        "SELECT terminal_handle AS h FROM employee_sessions "
        "WHERE org_id=%s AND bot_id=%s AND id=%s AND status='active' LIMIT 1",
        (org_id, bot_id, row_id),
    )
    if not rows:
        return None
    _exec(
        "UPDATE employee_sessions SET status='idle_terminal', last_active_at=now() "
        "WHERE id=%s",
        (row_id,),
    )
    return rows[0]["h"]


def close_terminal_idle(cutoff_ms: int) -> list[str]:
    """LRU sweep — ACTIVE có terminal + last_active cũ hơn cutoff → mark
    idle_terminal + xoá handle (session metadata GIỮ). Trả handle đã dọn."""
    rows = _rows(
        "SELECT id, terminal_handle AS h FROM employee_sessions "
        "WHERE status='active' AND terminal_handle IS NOT NULL "
        "AND extract(epoch from last_active_at)*1000 < %s",
        (cutoff_ms,),
    )
    cleaned = [r["h"] for r in rows if r["h"]]
    if cleaned:
        _exec(
            "UPDATE employee_sessions SET status='idle_terminal', terminal_handle=NULL "
            "WHERE terminal_handle = ANY(%s)",
            (cleaned,),
        )
    return cleaned


def count_by_bot() -> dict[str, int]:
    rows = _rows(
        "SELECT bot_id, count(*) AS n FROM employee_sessions "
        "WHERE status='active' GROUP BY bot_id"
    )
    return {r["bot_id"]: r["n"] for r in rows}
