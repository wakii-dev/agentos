"""Canonical expander — DAG phase tasks cho ticket (tách khỏi harness_watch
đúng 500-LOC guardrail; tk_922d6a407d thêm cleanup DAG mồ côi khi expand lỗi)."""
from __future__ import annotations

import asyncio
import json
import logging
from typing import Any

from services.api.bot_detail import OrcaRpcError, _mutate, _portal_identity
from services.api.harness_watch import PHASE_TEMPLATES, _ticket, _ticket_room
from services.api.orgs import _exec, mr_spec_line

logger = logging.getLogger(__name__)


_BACKOFF_S = (2, 5)


async def expand_with_retry(
    org_id: str, run_id: str, ticket_id: str, spec: str, repo_hint: str,
    bot_id: str | None = None, attempts: int = 3,
) -> tuple[dict[str, Any], int]:
    """(tk_b6e112b9cc) Intake retry/backoff — bọc _create_phase_tasks.

    Mỗi attempt bắt đầu SẠCH: lần fail trước đã block các task vừa tạo
    (T2 cleanup trong expand) — không retry phi-idempotent. Backoff 2s/5s.
    Trả (expanded, attempts_used); hết attempts → re-raise lỗi cuối."""
    created_ids: list[str] = []
    last_exc: Exception | None = None
    for attempt in range(1, max(1, attempts) + 1):
        created_ids.clear()
        try:
            expanded = await _create_phase_tasks(
                org_id, run_id, ticket_id, spec, repo_hint, bot_id,
                created_out=created_ids,
            )
            return expanded, attempt
        except (OrcaRpcError, asyncio.TimeoutError) as exc:
            last_exc = exc
            logger.warning(
                "expand attempt %d/%d thất bại (%s) — đã block %d task vừa tạo",
                attempt, attempts, exc, len(created_ids),
            )
            if attempt < attempts:
                await asyncio.sleep(_BACKOFF_S[min(attempt - 1, len(_BACKOFF_S) - 1)])
    assert last_exc is not None
    raise last_exc


async def _create_phase_tasks(
    org_id: str, run_id: str, ticket_id: str, spec: str, repo_hint: str,
    bot_id: str | None = None,
    created_out: list[str] | None = None,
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

    # (tk_922d6a407d) task đã tạo trong lần expand lỗi lần nữa phải bị khóa lại —
    # không để DAG mồ côi 'sẵn sàng' sống sót khi tạo ticket thành công 502 (ca P0.1 trùng)
    created_ids = created_out if created_out is not None else []
    created_ids.append(root_id)
    prev_phase_id: str | None = None
    phase_ids: list[dict[str, Any]] = []
    room_directive = (
        f"TEAM-CHAT: mọi tin [PLAN]/[DONE]/[BLOCKED]/[ASK] post vào room #{_ticket_room(ticket)} "
        "(room dự án gắn task này — KHÔNG dùng room mặc định khác). "
        f"Tin [PLAN] PHẢI có nhãn [TICKET:{ticket_id}] để portal đối chiếu plan-gate."
    )
    for ph in phases:
        playbook = ph.get("playbook") or ""
        mr_line = mr_spec_line(repo_hint) if ph["key"] == "mr" else ""
        params: dict[str, Any] = {
            "spec": f"[PHASE:{ph['key']}] [TICKET:{ticket_id}] "
            f"{ph['title']}\nrepo: {repo_hint}\n{room_directive}\n\n"
            f"PLAYBOOK: {playbook}\n\n{mr_line}Xem task cha {root_id} cho bối cảnh.",
            "taskTitle": f"{ticket_id}/{ph['key']} — {ph['title']}",
            "parent": root_id,
            "callerTerminalHandle": identity,
        }
        if prev_phase_id:
            # deps string = JSON array task ids (server yêu cầu string). Root
            # KHÔNG vào deps — nó là container (không ai complete nó), phase 1
            # phải ready ngay để dispatch được (bug smoke 2026-12-22).
            params["deps"] = json.dumps([prev_phase_id])
        try:
            res = await _mutate("orchestration.taskCreate", params)
        except (OrcaRpcError, asyncio.TimeoutError):
            # (tk_922d6a407d) dọn DAG vừa tạo — blocked tất cả, rồi re-raise
            for cid in created_ids:
                try:
                    await _mutate("orchestration.taskUpdate", {
                        "id": cid, "status": "blocked",
                        "callerTerminalHandle": identity,
                    })
                except (OrcaRpcError, asyncio.TimeoutError):
                    logger.warning("cleanup expand lỗi: không block được task %s", cid)
            raise
        t = res.get("task") or res
        if t.get("id"):
            created_ids.append(t["id"])
        phase_ids.append({"phase": ph["key"], "taskId": t.get("id"), "kind": ph["kind"]})
        prev_phase_id = t.get("id")
    # dispatch phase đầu ngay (inject) — chỉ khi có bot gắn; không bot → sẵn sàng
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

