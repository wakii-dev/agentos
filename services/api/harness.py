"""HARNESS — ràng buộc cứng quy trình làm task (B chốt 2026-12-22).

Routes + intake validator + canonical expander. Phần dữ liệu/quy tắc
(PHASE_TEMPLATES, hội tụ + auto-advance, watchdog, audit) nằm ở
``harness_watch`` — tách cho đúng 500-LOC guardrail.

Rules được ép:
- epic/fullflow = worktree riêng (không có → từ chối dispatch)
- quickfix = worktree main, TUẦN TỰ per repo (intake 409 + watchdog)
- quickfix kết = branch + MR → ci (template phase cứng)
- bot chỉ đụng org mình (repos ⊆ org_repos + dispatch ∈ org_bots)
- gate resolved phải có confirmed_by người thật
"""

from __future__ import annotations

import asyncio
import json
import uuid
from typing import Any

from fastapi import APIRouter, HTTPException, Request

from services.api.auth_routes import _require_role
from services.api.bot_detail import (
    OrcaRpcError,
    _fetch_run_tasks,
    _mutate,
    _orchestration_db,
    _portal_identity,
    _sql_write,
    get_client,
)
from services.api.harness_watch import (
    PHASE_TEMPLATES,
    _inflight_quickfix_task,
    _org_run_id,
    _sync_ticket_statuses,
    _team_chat_db,
    _ticket,
    _ticket_repos,
    open_room_for_worktree,
    record_gate_decision,
    watchdog_findings,
)
from services.api.orgs import _exec, _rows, org_role

# re-export cho test + bot_detail (API công khai của harness)
__all__ = [
    "PHASE_TEMPLATES", "_sync_ticket_statuses", "watchdog_findings",
    "record_gate_decision", "_ticket", "_ticket_repos", "_org_run_id",
    "_inflight_quickfix_task", "_team_chat_db", "open_room_for_worktree",
]

router = APIRouter(prefix="/harness")

ROUTES = ("fullflow", "quickfix", "discovery")


def _org_repos(org_id: str) -> set[str]:
    return {
        r["repo"]
        for r in _rows(
            "SELECT r.name AS repo FROM org_repos g JOIN repos r ON r.id = g.repo_id "
            "WHERE g.org_id=%s",
            (org_id,),
        )
    }


async def _ensure_worktree(org_id: str, ticket_id: str, repo: str) -> str:
    """Fullflow bắt buộc worktree riêng — tạo `epic-<ticket prefix>` từ repo
    + mở room team-chat cho worktree đó."""
    ticket = _ticket(ticket_id)
    if ticket and ticket["worktree_id"]:
        return ticket["worktree_id"]
    client = get_client()
    name = f"epic-{ticket_id.split('-')[-1]}"
    res = await client.call("worktree.create", {"repo": repo, "name": name}, timeout_s=30)
    wt = res.get("worktree") or {}
    wt_id = wt.get("id") or ""
    if not wt_id:
        raise OrcaRpcError("worktree.create không trả id")
    wt_path = wt.get("path") or (wt_id.split("::", 1)[-1] if "::" in wt_id else "")
    if wt_path:
        open_room_for_worktree(name, wt_path, repo, ticket["title"] if ticket else name)
    _exec("UPDATE tickets SET worktree_id=%s WHERE id=%s", (wt_id, ticket_id))
    return wt_id


# ── POST /harness/tickets — intake + canonical expander ─────────────────────


async def _create_phase_tasks(
    org_id: str, run_id: str, ticket_id: str, spec: str, repo_hint: str,
    bot_id: str | None = None,
) -> dict[str, Any]:
    """Canonical expander — DAG do code sinh theo template route.

    bot_id (orcaSessionId) optional — không có bot → task để ready trong DAG,
    coordinator/bot nhận sau (org_bots slice)."""
    ticket = _ticket(ticket_id)
    assert ticket is not None
    route = ticket["route"]
    phases = PHASE_TEMPLATES[route]

    identity = await _portal_identity()
    await _mutate("orchestration.runUse", {"id": run_id, "from": identity})

    # task cha = ticket (định danh flow, kiểu RAI session)
    root_res = await _mutate(
        "orchestration.taskCreate",
        {
            "spec": f"[TICKET:{ticket_id}] {ticket['title']}\nroute: {route}\n\n{spec}",
            "taskTitle": f"TICKET {ticket_id}: {ticket['title']}",
            "callerTerminalHandle": identity,
        },
    )
    root = root_res.get("task") or root_res
    root_id = root.get("id") or ""
    _exec("UPDATE tickets SET root_task_id=%s WHERE id=%s", (root_id, ticket_id))

    prev_phase_id: str | None = None
    phase_ids: list[dict[str, Any]] = []
    # room team-chat của task: epic worktree có room riêng, còn lại → #design
    wt_room = (
        f"epic-{ticket_id.split('-')[-1]}"
        if (ticket.get("worktree_id") or ticket.get("route") == "fullflow")
        else ""
    )
    room_directive = (
        f"TEAM-CHAT: mọi tin [PLAN]/[DONE]/[BLOCKED]/[ASK] post vào room #{wt_room or 'design'} "
        "(room dự án gắn task này — KHÔNG dùng room mặc định khác)."
    )
    for ph in phases:
        playbook = ph.get("playbook") or ""
        params: dict[str, Any] = {
            "spec": f"[PHASE:{ph['key']}] [TICKET:{ticket_id}] "
            f"{ph['title']}\nrepo: {repo_hint}\n{room_directive}\n\n"
            f"PLAYBOOK: {playbook}\n\nXem task cha {root_id} cho bối cảnh.",
            "taskTitle": f"{ticket_id}/{ph['key']} — {ph['title']}",
            "parent": root_id,
            "callerTerminalHandle": identity,
        }
        if prev_phase_id:
            # deps string = JSON array task ids (server yêu cầu string). Root
            # KHÔNG vào deps — nó là container (không ai complete nó), phase 1
            # phải ready ngay để dispatch được (bug smoke 2026-12-22).
            params["deps"] = json.dumps([prev_phase_id])
        res = await _mutate("orchestration.taskCreate", params)
        t = res.get("task") or res
        phase_ids.append({"phase": ph["key"], "taskId": t.get("id"), "kind": ph["kind"]})
        prev_phase_id = t.get("id")
    # dispatch phase đầu ngay (inject) — chỉ khi có bot gắn; không bot → ready
    dispatched = False
    first = phase_ids[0]
    if bot_id and first["kind"] == "bot" and first.get("taskId"):
        await _mutate(
            "orchestration.dispatch",
            {
                "task": first["taskId"],
                "run": run_id,
                "to": f"orca_session_id:{bot_id}",
                "from": identity,
                "inject": True,
            },
        )
        dispatched = True
    _exec(
        "UPDATE tickets SET status=%s WHERE id=%s",
        ("running" if dispatched else "open", ticket_id),
    )
    return {"rootTaskId": root_id, "phases": phase_ids, "dispatched": dispatched}


@router.post("/tickets")
async def create_ticket(request: Request) -> dict[str, Any]:
    """INTAKE VALIDATOR + EXPANDER — cổng duy nhất sinh task cho org."""
    claims = _require_role(request, "tasks.dispatch")
    body = await request.json()
    org_id = str(body.get("orgId") or "").strip()
    route = str(body.get("route") or "").strip()
    title = str(body.get("title") or "").strip()
    spec = str(body.get("spec") or "").strip()
    repos = [str(r).strip() for r in (body.get("repos") or []) if str(r).strip()]
    bot_id = str(body.get("botId") or "").strip() or None
    if bot_id:
        # bot phải GẮN org (org_bots) — bot lạ không đụng project (B chốt)
        org_bots = {
            r["orca_session_id"]
            for r in _rows(
                "SELECT orca_session_id FROM org_bots WHERE org_id=%s", (org_id,)
            )
        }
        if bot_id not in org_bots:
            raise HTTPException(
                404, "bot chưa gắn organization này — owner gắn qua /orgs/{id}/bots"
            )

    if org_role(org_id, claims["sub"], claims["role"] == "admin") == "":
        raise HTTPException(403, "bạn không thuộc organization này")
    if route not in ROUTES:
        raise HTTPException(422, f"route phải là 1 trong {ROUTES}")
    if not title or not spec:
        raise HTTPException(422, "title + spec bắt buộc")

    # INV repos ⊆ org_repos — bot không đụng repo ngoài project
    allowed = _org_repos(org_id)
    bad = [r for r in repos if allowed and r not in allowed]
    if bad:
        raise HTTPException(403, f"repo ngoài organization: {', '.join(bad)}")
    if len(repos) > 1:
        raise HTTPException(422, "multi-repo: slice sau — pilot 1 repo/ticket")

    run_id = _org_run_id(org_id)
    if not run_id:
        raise HTTPException(409, "org chưa có run orca — tạo lại org hoặc gắn run")

    ticket_id = f"tk_{uuid.uuid4().hex[:10]}"
    worktree_id = ""
    if route == "fullflow":
        repo = repos[0] if repos else (next(iter(allowed), None) or "")
        if not repo:
            raise HTTPException(409, "fullflow cần org có ít nhất 1 repo")
        try:
            worktree_id = await _ensure_worktree(org_id, ticket_id, repo)
        except (OrcaRpcError, asyncio.TimeoutError) as exc:
            raise HTTPException(502, f"tạo worktree lỗi: {exc}") from exc
    _exec(
        "INSERT INTO tickets (id, org_id, route, title, status, worktree_id, created_by) "
        "VALUES (%s,%s,%s,%s,'open',%s,%s)",
        (ticket_id, org_id, route, title, worktree_id, claims["sub"]),
    )
    if bot_id:
        _exec("UPDATE tickets SET bot_id=%s WHERE id=%s", (bot_id, ticket_id))
    for r in repos:
        _exec("INSERT INTO ticket_repos (ticket_id, repo) VALUES (%s,%s)", (ticket_id, r))

    # Rule tuần tự quickfix (B chốt): đang có quickfix chưa xong cùng repo →
    # từ chối tạo mới (harness ràng buộc cứng, không ghi note cho captain tự xử)
    if route == "quickfix":
        inflight = _inflight_quickfix_task(org_id, ticket_id)
        if inflight:
            _exec("DELETE FROM tickets WHERE id=%s", (ticket_id,))
            _exec("DELETE FROM ticket_repos WHERE ticket_id=%s", (ticket_id,))
            raise HTTPException(
                409,
                f"repo đang có quickfix chưa xong (task {inflight}) — "
                "quy tắc tuần tự: đợi xong hoặc cancel ticket đang chạy",
            )

    try:
        expanded = await _create_phase_tasks(
            org_id, run_id, ticket_id, spec, repos[0] if repos else "", bot_id=bot_id
        )
    except (OrcaRpcError, asyncio.TimeoutError) as exc:
        _exec("UPDATE tickets SET status='failed' WHERE id=%s", (ticket_id,))
        raise HTTPException(502, f"expand lỗi: {exc}") from exc

    return {
        "ticketId": ticket_id,
        "route": route,
        "worktreeId": worktree_id,
        "rootTaskId": expanded.get("rootTaskId"),
        "phases": expanded.get("phases"),
        "dispatched": expanded.get("dispatched", False),
    }


@router.get("/tickets/{ticket_id}")
async def get_ticket(ticket_id: str, request: Request) -> dict[str, Any]:
    claims = _require_role(request, "map.read")
    ticket = _ticket(ticket_id)
    if ticket is None:
        raise HTTPException(404, "ticket không tồn tại")
    if org_role(ticket["org_id"], claims["sub"], claims["role"] == "admin") == "":
        raise HTTPException(403, "bạn không thuộc organization này")
    ticket["repos"] = _ticket_repos(ticket_id)
    root = ticket.get("root_task_id") or ""
    phases = []
    if root:
        run_id = _org_run_id(ticket["org_id"])
        try:
            for t in await _fetch_run_tasks(run_id):
                if t.get("parent_id") == root or t.get("id") == root:
                    phases.append(
                        {
                            "taskId": t.get("id"),
                            "title": t.get("task_title") or "",
                            "status": t.get("status") or "pending",
                            "result": t.get("result"),
                        }
                    )
        except (OrcaRpcError, asyncio.TimeoutError):
            pass
    ticket["phases"] = phases
    return ticket


@router.post("/tickets/{ticket_id}/cancel")
async def cancel_ticket(ticket_id: str, request: Request) -> dict[str, Any]:
    """Hủy ticket — xoá task chưa chạy khỏi DAG orca, ticket → 'cancelled'.

    Dispatched/completed giữ nguyên (việc đang chạy không bị giết ngang)."""
    claims = _require_role(request, "tasks.dispatch")
    ticket = _ticket(ticket_id)
    if ticket is None:
        raise HTTPException(404, "ticket không tồn tại")
    role = org_role(ticket["org_id"], claims["sub"], claims["role"] == "admin")
    if role == "":
        raise HTTPException(403, "bạn không thuộc organization này")
    if role != "owner" and ticket["created_by"] != claims["sub"]:
        raise HTTPException(403, "chỉ người tạo ticket hoặc owner org được hủy")
    if ticket["status"] not in ("open", "running", "failed"):
        raise HTTPException(409, f"ticket ở trạng thái {ticket['status']} — không hủy được")

    root = ticket.get("root_task_id") or ""
    cancelled: list[str] = []
    kept: list[dict[str, Any]] = []
    if root:
        run_id = _org_run_id(ticket["org_id"])
        try:
            tasks = await _fetch_run_tasks(run_id)
        except (OrcaRpcError, asyncio.TimeoutError):
            tasks = []
        family = {t.get("id") for t in tasks if t.get("id") == root or t.get("parent_id") == root}
        db = _orchestration_db()
        for t in tasks:
            if t.get("id") not in family:
                continue
            if (t.get("status") or "") in ("pending", "ready"):
                if db:
                    _sql_write(db, "DELETE FROM tasks WHERE id=?", (t["id"],))
                cancelled.append(t["id"])
            else:
                kept.append({"taskId": t["id"], "status": t.get("status")})
    _exec("UPDATE tickets SET status='cancelled' WHERE id=%s", (ticket_id,))
    return {"ticketId": ticket_id, "status": "cancelled",
            "cancelledTasks": cancelled, "keptTasks": kept}


@router.post("/tickets/{ticket_id}/retry")
async def retry_ticket(ticket_id: str, request: Request) -> dict[str, Any]:
    """Giao lại — phase failed được reset về ready + dispatch lại cho bot.

    Ticket 'failed' mới nhận. Phase trước failed giữ nguyên (completed);
    phase sau vẫn chờ deps như cũ — retry chỉ tái chạy đúng phase hỏng."""
    claims = _require_role(request, "tasks.dispatch")
    ticket = _ticket(ticket_id)
    if ticket is None:
        raise HTTPException(404, "ticket không tồn tại")
    role = org_role(ticket["org_id"], claims["sub"], claims["role"] == "admin")
    if role == "":
        raise HTTPException(403, "bạn không thuộc organization này")
    if role != "owner" and ticket["created_by"] != claims["sub"]:
        raise HTTPException(403, "chỉ người tạo ticket hoặc owner org được giao lại")
    if ticket["status"] != "failed":
        raise HTTPException(409, f"ticket ở trạng thái {ticket['status']} — chỉ 'failed' được giao lại")

    run_id = _org_run_id(ticket["org_id"])
    try:
        tasks = await _fetch_run_tasks(run_id)
    except (OrcaRpcError, asyncio.TimeoutError):
        raise HTTPException(502, "orca không trả lời — thử lại sau")
    root = ticket.get("root_task_id") or ""
    keys = [ph["key"] for ph in PHASE_TEMPLATES.get(ticket["route"] or "", [])]
    failed_phases = [
        t for t in tasks
        if t.get("parent_id") == root
        and (t.get("status") or "") == "failed"
        and any((t.get("task_title") or "").startswith(f"{ticket_id}/{k}") for k in keys)
    ]
    if not failed_phases:
        raise HTTPException(409, "không có phase failed trong DAG — đợi sync hoặc hủy ticket")

    identity = await _portal_identity()
    await _mutate("orchestration.runUse", {"id": run_id, "from": identity})
    retried: list[str] = []
    bot_id = ticket.get("bot_id") or ""
    for t in failed_phases:
        await _mutate(
            "orchestration.taskUpdate",
            {"id": t["id"], "status": "ready", "callerTerminalHandle": identity},
        )
        if bot_id:
            await _mutate(
                "orchestration.dispatch",
                {
                    "task": t["id"],
                    "run": run_id,
                    "to": f"orca_session_id:{bot_id}",
                    "from": identity,
                    "inject": True,
                },
            )
        retried.append(t["id"])
    _exec("UPDATE tickets SET status='running' WHERE id=%s", (ticket_id,))
    return {"ticketId": ticket_id, "status": "running", "retriedTasks": retried}


@router.get("/tickets")
async def list_tickets(request: Request, orgId: str = "") -> dict[str, Any]:
    """Tickets của org — member chỉ thấy ticket mình tạo, owner/admin thấy hết."""
    claims = _require_role(request, "map.read")
    if not orgId:
        raise HTTPException(422, "orgId bắt buộc")
    is_admin = claims["role"] == "admin"
    role = org_role(orgId, claims["sub"], is_admin)
    if role == "":
        raise HTTPException(403, "bạn không thuộc organization này")
    if role == "owner" or is_admin:
        rows = _rows(
            "SELECT id, route, title, status, created_by, created_at FROM tickets "
            "WHERE org_id=%s ORDER BY created_at DESC LIMIT 50",
            (orgId,),
        )
    else:
        rows = _rows(
            "SELECT id, route, title, status, created_by, created_at FROM tickets "
            "WHERE org_id=%s AND created_by=%s ORDER BY created_at DESC LIMIT 50",
            (orgId, claims["sub"]),
        )
    return {"tickets": rows}


@router.post("/tickets/{ticket_id}/close")
async def close_ticket(ticket_id: str, request: Request) -> dict[str, Any]:
    """Đóng việc — xác nhận nghiệm thu của người thật (ticket 'done' mới đóng)."""
    claims = _require_role(request, "tasks.dispatch")
    ticket = _ticket(ticket_id)
    if ticket is None:
        raise HTTPException(404, "ticket không tồn tại")
    role = org_role(ticket["org_id"], claims["sub"], claims["role"] == "admin")
    if role == "":
        raise HTTPException(403, "bạn không thuộc organization này")
    if role != "owner" and ticket["created_by"] != claims["sub"]:
        raise HTTPException(403, "chỉ người tạo ticket hoặc owner org được đóng")
    if ticket["status"] != "done":
        raise HTTPException(409, f"ticket ở trạng thái {ticket['status']} — chỉ đóng ticket 'done'")
    _exec("UPDATE tickets SET status='closed' WHERE id=%s", (ticket_id,))
    # AUDIT — confirmed_by người thật (B chốt)
    record_gate_decision(f"close-{ticket_id}", ticket_id, claims["sub"], "closed",
                         ticket.get("title") or "")
    return {"ticketId": ticket_id, "status": "closed"}


@router.get("/watchdog")
async def watchdog(request: Request) -> dict[str, Any]:
    _require_role(request, "map.read")
    await _sync_ticket_statuses()
    findings = watchdog_findings()
    return {"ts": "", "findings": findings, "count": len(findings)}
