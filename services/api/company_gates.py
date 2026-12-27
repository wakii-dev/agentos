"""Company gates — feed "Cần bạn" + resolve (orchestration gates + plan-gates
team-chat). Tách khỏi bot_detail cho đúng 500-LOC guardrail."""

from __future__ import annotations

import asyncio
import json
import os
import re
import shutil
from typing import Any

from fastapi import APIRouter, HTTPException, Request

from services.api.auth_routes import _require_role
from services.api.config import get_team_orch_bin
from services.api.bot_detail import (
    OrcaRpcError,
    _mutate,
    _orchestration_db,
    _ro_rows,
    _team_chat_db,
    get_client,
)
_GATES_CACHE: tuple | None = None

router = APIRouter()


async def _fetch_gates() -> list[dict[str, Any]]:  # monkeypatch seam for tests
    db = _orchestration_db()
    run_rows = _ro_rows(
        db,
        "SELECT DISTINCT run_id FROM decision_gates WHERE status='pending' LIMIT 20",
    )
    runs = [r["run_id"] for r in run_rows]
    if not runs:  # sqlite trống/mất → probe vài run mới nhất
        recent = _ro_rows(db, "SELECT id FROM runs ORDER BY rowid DESC LIMIT 8")
        runs = [r["id"] for r in recent]
    client = get_client()
    gates: list[dict[str, Any]] = []
    for run_id in runs:
        try:
            res = await client.call("orchestration.gateList", {"run": run_id}, timeout_s=8)
        except (OrcaRpcError, asyncio.TimeoutError):
            continue
        for g in res.get("gates", []):
            if g.get("status") != "pending":
                continue
            gates.append(
                {
                    "gateId": g.get("id"),
                    "runId": run_id,
                    "taskId": g.get("task_id") or g.get("taskId"),
                    "question": g.get("question") or "",
                    "options": json.loads(g["options"]) if g.get("options") else [],
                    "createdAt": g.get("created_at") or g.get("createdAt"),
                }
            )
    return gates


@router.get("/company/gates")
async def company_gates(request: Request, run: str | None = None) -> dict[str, Any]:
    _require_role(request, "map.read")
    gates = await _fetch_gates()
    if run:
        gates = [g for g in gates if g["runId"] == run]
    gate_by_task = {g["taskId"]: g for g in gates if g["taskId"]}
    for task_id, g in gate_by_task.items():
        rows = _ro_rows(
            _orchestration_db(),
            "SELECT assignee_orca_session_id FROM dispatch_contexts "
            "WHERE task_id=? AND assignee_orca_session_id IS NOT NULL LIMIT 1",
            (task_id,),
        )
        if rows:
            g["botId"] = rows[0]["assignee_orca_session_id"]
        else:
            g["botId"] = None
    # botName từ agent.list (naming-ignore: tên method/key RPC của orca)
    client = get_client()
    agents: dict[str, Any] = {}  # naming-ignore: tên method/key RPC của orca
    try:
        res = await client.call("agent.list", {}, timeout_s=8)  # naming-ignore: tên method/key RPC của orca
        agents = {a["orcaSessionId"]: a for a in res.get("agents", [])}  # naming-ignore: tên method/key RPC của orca
    except (OrcaRpcError, asyncio.TimeoutError, KeyError):
        pass
    for g in gates:
        a = agents.get(g.get("botId") or "")  # naming-ignore: tên method/key RPC của orca
        g["botName"] = (a.get("title") or a.get("agent")) if a else None  # naming-ignore: tên method/key RPC của orca
    # plan-gates team (bot xin duyệt plan trước khi ghi file) — B chốt: portal
    # là nơi điều hành duy nhất → hiện trong "Cần bạn" luôn
    tc = _team_chat_db()
    for row in _ro_rows(
        tc,
        "SELECT id, plan, worktree, created_at FROM gates "  # P0-allow: danh sách gate cho review UI
        "WHERE status='pending' AND kind='plan' ORDER BY created_at DESC LIMIT 20",
    ):
        # (tk_9dee3b2bac) gate theo bot + task: derive từ nhãn [TICKET:tk_*] trong plan
        ticket_id = ""
        m = re.search(r"\[TICKET:(tk_[0-9a-f]+)\]", row["plan"] or "")
        if m:
            ticket_id = m.group(1)
        bot_id = None
        room = None
        if ticket_id:
            from services.api.harness_watch import _ticket_room
            from services.api.orgs import _rows

            trows = _rows(
                "SELECT id, bot_id, worktree_id, route FROM tickets WHERE id=%s",
                (ticket_id,),
            )
            if trows:
                bot_id = (trows[0].get("bot_id") or "") or None
                room = _ticket_room(trows[0])
        gates.append(
            {
                "gateId": row["id"],
                "runId": None,
                "taskId": None,
                "ticketId": ticket_id or None,
                "botId": bot_id,
                "room": room,
                "question": f"[PLAN] {row['worktree']}\n{row['plan'] or ''}",
                "options": ["Duyệt"],
                "createdAt": row["created_at"],
                "kind": "plan",
            }
        )
    gates.sort(
        key=lambda g: g["createdAt"] if isinstance(g.get("createdAt"), (int, float)) else 0,
        reverse=True,
    )
    # (P0 churn 27/12) TTL cache 5s — poll FE không query sqlite mỗi lần
    global _GATES_CACHE
    import time as _t

    now = _t.monotonic()
    if _GATES_CACHE and now - _GATES_CACHE[0] < 5.0:
        return _GATES_CACHE[1]
    result = {"ts": "", "gates": gates, "count": len(gates)}
    _GATES_CACHE = (now, result)
    return result


# ── GET /bots/{id}/tasks — tasks của 1 bot ──────────────────────────────────


def _coordinator_handle(run_id: str) -> str | None:
    rows = _ro_rows(
        _orchestration_db(),
        "SELECT terminal_handle FROM run_coordinator_handles "
        "WHERE run_id=? ORDER BY first_bound_at DESC LIMIT 1",
        (run_id,),
    )
    return rows[0]["terminal_handle"] if rows else None


async def _resolve_direct(handle: str, gate_id: str, resolution: str, run_id: str) -> None:
    await _mutate(
        "orchestration.gateResolve",
        {"id": gate_id, "resolution": resolution, "from": handle, "run": run_id},
    )


async def _relay_via_chat(session_id: str, gate_id: str, question: str, resolution: str) -> None:
    """Coordinator là chat session — orca cấm nêu tên chat từ bên ngoài; duyệt
    hộ bằng cách nhắn chính bot đó chạy gate-resolve (chat.send đã verify sống)."""
    text = (
        f"[GATE] Duyệt hộ gate từ portal.\n"
        f"gate: {gate_id}\n"
        f"question: {question}\n"
        f"resolution: {resolution}\n"
        f"Chạy: orchestration gate-resolve --id {gate_id} --resolution {resolution}"
    )
    await _mutate("agent.send", {"id": session_id, "text": text})  # naming-ignore: tên method/key RPC của orca


async def _resolve_via_team_orch(worktree: str) -> None:  # monkeypatch seam
    """(tk_b81ffb666d/F1) Duyệt plan-gate qua bin team-orch — đóng marker + approve
    DB gates + emit plan.approved cùng lúc; SQL thẳng bypass cả ba → Wakii thấy stale."""
    bin_path = (get_team_orch_bin() or shutil.which("team-orch")
                or os.path.expanduser("~/.claude/bin/team-orch"))
    proc = await asyncio.create_subprocess_exec(
        bin_path, "gate-resolve", "--plan", "--worktree", worktree,
        stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT,
    )
    try:
        out, _ = await asyncio.wait_for(proc.communicate(), timeout=30)
    except asyncio.TimeoutError as exc:
        proc.kill()
        raise HTTPException(502, "team-orch không trả lời sau 30s — gate chưa resolve") from exc
    if proc.returncode != 0:
        raise HTTPException(
            502,
            f"team-orch gate-resolve lỗi (exit {proc.returncode}): {out.decode(errors='replace')[:200]}",
        )


async def _resolve_via_team_orch_reject(worktree: str) -> None:  # monkeypatch seam
    """(P0-DUALDB) Reject plan-gate qua bin team-orch gate-resolve --reject —
    mutation gate 1 đường fence; marker GIỮ OPEN (đúng semantics reject)."""
    bin_path = (get_team_orch_bin() or shutil.which("team-orch")
                or os.path.expanduser("~/.claude/bin/team-orch"))
    proc = await asyncio.create_subprocess_exec(
        bin_path, "gate-resolve", "--reject", "--worktree", worktree,
        stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT,
    )
    try:
        out, _ = await asyncio.wait_for(proc.communicate(), timeout=30)
    except asyncio.TimeoutError as exc:
        proc.kill()
        raise HTTPException(502, "team-orch không trả lời sau 30s — gate chưa reject") from exc
    if proc.returncode != 0:
        raise HTTPException(
            502,
            f"team-orch gate-resolve --reject lỗi (exit {proc.returncode}): {out.decode(errors='replace')[:200]}",
        )


@router.post("/company/gates/{gate_id}/resolve")
async def resolve_gate(gate_id: str, request: Request) -> dict[str, Any]:
    claims = _require_role(request, "gate.approve")
    body = await request.json()
    resolution = str(body.get("resolution") or "").strip()
    if not resolution:
        raise HTTPException(422, "resolution bắt buộc")

    rows = _ro_rows(
        _orchestration_db(),
        "SELECT run_id, task_id, question FROM decision_gates WHERE id=? LIMIT 1",
        (gate_id,),
    )
    if not rows:
        # plan-gate team (bot xin duyệt plan)? — approval = update gates Wakii
        plan_rows = _ro_rows(
            _team_chat_db(),
            "SELECT id, worktree, plan FROM gates "
            "WHERE id=? AND status='pending' AND kind='plan' LIMIT 1",
            (gate_id,),
        )
        if plan_rows:
            from services.api.harness_watch import record_gate_decision

            ok = resolution.lower().startswith(("approv", "pass", "duyệt"))
            if ok:
                await _resolve_via_team_orch(plan_rows[0]["worktree"])
            else:
                # (P0-DUALDB) reject qua bin team-orch gate-resolve --reject —
                # fence 1 mạch: UPDATE rejected + event, marker GIỮ OPEN (worker
                # vẫn chặn tới plan mới được duyệt — đúng mục đích)
                await _resolve_via_team_orch_reject(plan_rows[0]["worktree"])
            m = re.search(r"\[TICKET:(tk_[0-9a-f]+)\]", plan_rows[0]["plan"] or "")
            ticket_id = m.group(1) if m else ""
            record_gate_decision(gate_id, ticket_id, claims["sub"], resolution,
                                 f"plan-gate {plan_rows[0]['worktree']}")
            # Wake bot: approval chỉ nằm trong db — bot done/idle không tự dậy,
            # kẹt chờ tin duyệt vô hạn (live tk_b98d8e286e 2026-12-23).
            bot_id = ""
            if ticket_id:
                from services.api.orgs import _rows

                trows = _rows("SELECT bot_id FROM tickets WHERE id=%s", (ticket_id,))
                bot_id = (trows[0]["bot_id"] if trows else "") or ""
            if bot_id:
                try:
                    await _mutate("agent.send", {"id": bot_id, "text": (  # naming-ignore: tên method/key RPC của orca
                        f"[GATE] Plan [TICKET:{ticket_id}] "
                        + ("ĐÃ DUYỆT" if ok else "BỊ TỪ CHỐI")
                        + f" bởi {claims['sub']} qua portal (gate {gate_id}). "
                        + ("Tiếp tục phase kế theo playbook, post kết quả vào room ticket."
                           if ok else
                           "Chỉnh plan rồi post [PLAN] lại vào room.")
                    )})
                except (OrcaRpcError, asyncio.TimeoutError):
                    pass  # wake fail không cản approval — watchdog INV báo bot kẹt
            return {"mode": "plan-gate", "gateId": gate_id, "resolution": resolution,
                    "wakeBotId": bot_id or None}
        raise HTTPException(404, "gate không tồn tại (orchestration.db)")
    run_id = rows[0]["run_id"]

    # Xác nhận còn pending qua RPC (sqlite có thể stale)
    client = get_client()
    try:
        gl = await client.call("orchestration.gateList", {"run": run_id}, timeout_s=8)
    except (OrcaRpcError, asyncio.TimeoutError) as exc:
        raise HTTPException(502, f"orca không với tới: {exc}") from exc
    gate = next((g for g in gl.get("gates", []) if g.get("id") == gate_id), None)
    if gate is None:
        raise HTTPException(404, "gate không còn trong run này")
    if gate.get("status") != "pending":
        raise HTTPException(409, f"gate đã xử lý ({gate.get('status')})")

    handle = _coordinator_handle(run_id)
    if handle is None:
        raise HTTPException(409, "run không có coordinator handle — không duyệt được từ portal")
    if handle.startswith("orca_session_id:"):
        session_id = handle.removeprefix("orca_session_id:")
        try:
            await _relay_via_chat(session_id, gate_id, rows[0]["question"], resolution)
        except (OrcaRpcError, asyncio.TimeoutError) as exc:
            raise HTTPException(502, f"relay qua chat lỗi: {exc}") from exc
        return {
            "mode": "relayed",
            "gateId": gate_id,
            "botId": session_id,
            "note": "coordinator là chat bot — portal nhắn bot tự resolve (orca cấm nêu tên chat)",
        }
    try:
        await _resolve_direct(handle, gate_id, resolution, run_id)
    except (OrcaRpcError, asyncio.TimeoutError) as exc:
        raise HTTPException(502, f"gateResolve lỗi: {exc}") from exc
    from services.api.harness_watch import record_gate_decision
    record_gate_decision(gate_id, "", claims["sub"], resolution, "")
    return {"mode": "direct", "gateId": gate_id, "resolution": resolution}


# ── POST /company/tasks — giao việc từ portal, đúng model orchestration ─────
# Portal tự có terminal identity (terminal.create — KHÔNG mượn terminal của B),
# runUse bind run rồi taskCreate trên cùng kết nối (binding per-connection,
# đúng cách CLI orchestration làm).

_PORTAL_HANDLE: str | None = None
