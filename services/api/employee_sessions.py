"""EMPLOYEE-SESSIONS — registry phiên nhân viên per bot (tk_bbeaaeb3c6).

1 bot hỗ trợ tối đa MAX_EMPLOYEE_SESSIONS (5) nhân viên đồng thời; nhân viên
quay lại DÙNG LẠI session cũ; dọn dẹp = đóng TERMINAL (LRU idle) mà GIỮ
session metadata. session_id do app/runtime cấp — registry chỉ map + cap."""
from __future__ import annotations

import uuid
from typing import Any

from fastapi import APIRouter, HTTPException, Request

from services.api.auth_routes import _require_role
from services.api.employee_sessions_store import (
    MAX_EMPLOYEE_SESSIONS,
    close_terminal_idle,
    get_by_employee,
    list_active,
    mark_idle_terminal,
    upsert,
)
from services.api.orgs import org_role
from services.api.tenant import composite

router = APIRouter(prefix="/orgs/{org_id}/bots/{bot_id}/employee-sessions",
                   tags=["employee-sessions"])


def _guard(org_id: str, request: Request) -> None:
    claims = _require_role(request, "map.read")
    if org_role(org_id, claims["sub"], claims["role"] == "admin") == "":
        raise HTTPException(403, "bạn không thuộc organization này")


@router.get("")
async def list_employee_sessions(org_id: str, bot_id: str, request: Request) -> dict[str, Any]:
    _guard(org_id, request)
    return {"orgId": org_id, "botId": bot_id,
            "tenant": composite(org_id, project_id=None, bot_id=bot_id),
            "sessions": list_active(org_id, bot_id),
            "cap": MAX_EMPLOYEE_SESSIONS}


@router.post("")
async def create_employee_session(
    org_id: str, bot_id: str, request: Request,
) -> dict[str, Any]:
    """(tk_bbeaaeb3c6) Nhân viên gắn bot: trùng employee → trả existing
    (REUSE session cũ); đủ cap active → 409; chưa có session app cấp →
    client truyền sessionId từ Orca app."""
    _guard(org_id, request)
    body = await request.json() if request.headers.get("content-type") else {}
    employee = str((body or {}).get("employeeEmail") or "").strip()
    session_id = str((body or {}).get("sessionId") or "").strip()
    terminal = str((body or {}).get("terminalHandle") or "").strip() or None
    if not employee or not session_id:
        raise HTTPException(422, "employeeEmail + sessionId bắt buộc")
    existing = get_by_employee(org_id, bot_id, employee)
    if existing:
        return {"reused": True, "session": existing}
    if len(list_active(org_id, bot_id)) >= MAX_EMPLOYEE_SESSIONS:
        raise HTTPException(
            409,
            f"bot đã đủ {MAX_EMPLOYEE_SESSIONS} nhân viên đồng thời — "
            "đóng session idle (close-terminal) trước khi thêm",
        )
    sess = {
        "id": f"es_{uuid.uuid4().hex[:12]}",
        "org_id": org_id,
        "bot_id": bot_id,
        "employee_email": employee,
        "session_id": session_id,
        "status": "active",
        "terminal_handle": terminal,
    }
    import sys  # noqa: PLC0415
    print("DBG sess:", sess, file=sys.stderr)
    upsert(sess)
    print("DBG after upsert:", file=sys.stderr)
    return {"reused": False, "session": sess}


@router.post("/{session_row_id}/close-terminal")
async def close_session_terminal(
    org_id: str, bot_id: str, session_row_id: str, request: Request,
) -> dict[str, Any]:
    """(tk_bbeaaeb3c6) Dọn dẹp = đóng TERMINAL, GIỮ session metadata
    (nhân viên quay lại attach session cũ vẫn còn)."""
    _guard(org_id, request)
    ok = mark_idle_terminal(org_id, bot_id, session_row_id)
    if not ok:
        raise HTTPException(404, "không thấy session row")
    handle = ok
    if handle:
        try:
            from services.api.orca_rpc import get_client  # noqa: PLC0415

            await get_client().call(
                "terminal.close", {"terminal": handle}, timeout_s=8
            )
        except Exception:  # noqa: BLE001 — terminal đã chết vẫn idle hợp lệ
            pass
    return {"closed": True, "terminalHandle": handle or None}


async def close_idle_terminals_lru(idle_hours: int, now_ms: int | None = None) -> list[str]:
    """LRU sweep (gọi từ tick) — đóng terminal session idle quá idle_hours;
    session metadata GIỮ (status idle_terminal). Trả danh sách handle đóng.
    RPC terminal.close qua orca (fail-soft — terminal đã chết vẫn hợp lệ)."""
    import time  # noqa: PLC0415


    cutoff_ms = (now_ms or int(time.time() * 1000)) - idle_hours * 3_600_000
    handles = close_terminal_idle(cutoff_ms)
    closed: list[str] = []
    if handles:
        try:
            from services.api.orca_rpc import get_client  # noqa: PLC0415

            client = get_client()
            for handle in handles:
                try:
                    await client.call(
                        "terminal.close", {"terminal": handle}, timeout_s=8
                    )
                    closed.append(handle)
                except Exception:  # noqa: BLE001 — terminal chết vẫn hợp lệ
                    pass
        except Exception:  # noqa: BLE001 — RPC sập: handles đã cleared DB
            closed = handles
    return closed
