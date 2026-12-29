"""Company task lifecycle actions — retry, force-dispatch, update, and cancel."""

from __future__ import annotations

import asyncio
from typing import Any

from fastapi import APIRouter, HTTPException, Request

from services.api.auth_routes import _require_role
from services.api.bot_detail import _mutate, _orchestration_db, _ro_rows
from services.api.orca_rpc import OrcaRpcError, get_client
from services.api.portal_identity import _portal_identity

router = APIRouter()


def _find_task_row(task_id: str) -> dict[str, Any]:
    rows = _ro_rows(
        _orchestration_db(),
        "SELECT id, run_id, task_title, display_name, spec, status FROM tasks WHERE id=? LIMIT 1",
        (task_id,),
    )
    if not rows:
        raise HTTPException(404, "task không tồn tại")
    return rows[0]


def _find_assignee(task_id: str) -> str | None:
    rows = _ro_rows(
        _orchestration_db(),
        "SELECT assignee_orca_session_id FROM dispatch_contexts "
        "WHERE task_id=? AND assignee_orca_session_id IS NOT NULL ORDER BY rowid DESC LIMIT 1",
        (task_id,),
    )
    return rows[0]["assignee_orca_session_id"] if rows else None


@router.post("/company/tasks/{task_id}/retry")
async def retry_task(task_id: str, request: Request) -> dict[str, Any]:
    claims = _require_role(request, "tasks.dispatch")
    body = await request.json() if await request.body() else {}
    row = _find_task_row(task_id)
    run_id = row["run_id"]
    spec = row.get("spec") or row.get("task_title") or ""
    title = row.get("task_title") or row.get("display_name") or spec[:80]
    bot_id = str(body.get("botId") or "").strip() or _find_assignee(task_id)
    identity = await _portal_identity()

    try:
        await _mutate("orchestration.runUse", {"id": run_id, "from": identity})
        params: dict[str, Any] = {"spec": spec, "callerTerminalHandle": identity}
        if title:
            params["taskTitle"] = title
        created = await _mutate("orchestration.taskCreate", params)
        new_task = created.get("task") or created
        new_id = new_task.get("id")
        dispatched = False
        if bot_id and new_id:
            try:
                await _mutate(
                    "orchestration.dispatch",
                    {
                        "task": new_id,
                        "run": run_id,
                        "to": f"orca_session_id:{bot_id}",
                        "from": identity,
                        "inject": True,
                    },
                )
                dispatched = True
            except (OrcaRpcError, asyncio.TimeoutError):
                dispatched = False
    except (OrcaRpcError, asyncio.TimeoutError) as exc:
        raise HTTPException(502, f"retry task lỗi: {exc}") from exc

    return {
        "dispatched": dispatched,
        "queued": not dispatched,
        "task": {
            "taskId": new_task.get("id"),
            "title": new_task.get("task_title") or title,
            "spec": spec,
            "status": "dispatched" if dispatched else (new_task.get("status") or "ready"),
            "deps": [],
            "botId": bot_id,
            "runId": run_id,
            "result": None,
            "requestedBy": claims["sub"],
        },
    }


@router.post("/company/tasks/{task_id}/dispatch")
async def force_dispatch_task(task_id: str, request: Request) -> dict[str, Any]:
    _require_role(request, "tasks.dispatch")
    body = await request.json() if await request.body() else {}
    row = _find_task_row(task_id)
    run_id = row["run_id"]
    bot_id = str(body.get("botId") or "").strip() or _find_assignee(task_id)
    if not bot_id:
        raise HTTPException(409, "task chưa gắn phiên worker để giao")
    identity = await _portal_identity()

    try:
        await _mutate("orchestration.runUse", {"id": run_id, "from": identity})
        await _mutate(
            "orchestration.dispatch",
            {
                "task": task_id,
                "run": run_id,
                "to": f"orca_session_id:{bot_id}",
                "from": identity,
                "inject": True,
            },
        )
    except (OrcaRpcError, asyncio.TimeoutError) as exc:
        raise HTTPException(502, f"dispatch lỗi: {exc}") from exc

    return {
        "dispatched": True,
        "queued": False,
        "task": {
            "taskId": task_id,
            "title": row.get("task_title") or row.get("display_name") or (row.get("spec") or "")[:80],
            "spec": row.get("spec") or "",
            "status": "dispatched",
            "deps": [],
            "botId": bot_id,
            "runId": run_id,
            "result": None,
        },
    }


@router.patch("/company/tasks/{task_id}")
async def update_task_spec(task_id: str, request: Request) -> dict[str, Any]:
    _require_role(request, "tasks.dispatch")
    row = _find_task_row(task_id)
    if row.get("status") not in ("ready", "pending", "waiting", "blocked"):
        raise HTTPException(409, "chỉ sửa được task đang chờ trong hàng đợi")
    body = await request.json()
    title = str(body.get("title") or row.get("task_title") or "").strip()
    spec = str(body.get("spec") or row.get("spec") or "").strip()
    if not spec:
        raise HTTPException(422, "spec bắt buộc")

    try:
        await _mutate(
            "orchestration.taskUpdate",
            {"task": task_id, "run": row["run_id"], "taskTitle": title, "spec": spec},
        )
    except (OrcaRpcError, asyncio.TimeoutError) as exc:
        raise HTTPException(501, f"orca runtime chưa hỗ trợ cập nhật task trực tiếp: {exc}") from exc

    return {
        "task": {
            "taskId": task_id,
            "title": title or spec[:80],
            "spec": spec,
            "status": row.get("status") or "ready",
            "deps": [],
            "botId": _find_assignee(task_id),
            "runId": row["run_id"],
            "result": None,
        }
    }


@router.post("/company/tasks/{task_id}/cancel")
async def cancel_task(task_id: str, request: Request) -> dict[str, Any]:
    _require_role(request, "tasks.dispatch")
    row = _find_task_row(task_id)
    if row.get("status") in ("completed", "cancelled"):
        raise HTTPException(409, "task đã kết thúc")
    identity = await _portal_identity()
    try:
        await _mutate(
            "orchestration.taskCancel",
            {"task": task_id, "run": row["run_id"], "from": identity},
        )
    except (OrcaRpcError, asyncio.TimeoutError) as exc:
        raise HTTPException(501, f"orca runtime chưa hỗ trợ huỷ task trực tiếp: {exc}") from exc
    return {"ok": True}
