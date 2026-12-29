"""Single-spine Ticket Board, Vertical Timeline & Gate Approval endpoints.

All state derives strictly from Harness DAG + Neon (`tickets`, `ticket_repos`,
`gate_decisions`, `audit_pipeline_events`). Zero multi-room team-chat state.
"""
from __future__ import annotations

import asyncio
import json
import time
from typing import Any

from fastapi import APIRouter, HTTPException, Request

from services.api.audit_log import log_pipeline_event
from services.api.auth_routes import _require_role
from services.api.bot_detail import OrcaRpcError, _fetch_run_tasks, _mutate, _portal_identity
from services.api.harness_watch import (
    PHASE_TEMPLATES,
    _org_run_id,
    _sync_ticket_statuses,
    _ticket,
    _ticket_repos,
    record_gate_decision,
)
from services.api.orgs import _exec, _rows, org_role
from services.api.rai_mcp import PHASE_TO_TOUCHPOINT

router = APIRouter(prefix="/harness", tags=["ticket-timeline"])


def _to_iso_ms(value: Any) -> int:
    if value is None:
        return 0
    if isinstance(value, (int, float)):
        return int(value)
    if hasattr(value, "timestamp"):
        return int(value.timestamp() * 1000)
    try:
        from datetime import datetime

        return int(datetime.fromisoformat(str(value).replace("Z", "+00:00")).timestamp() * 1000)
    except ValueError:
        return 0


def _infer_ticket_phase_info(
    ticket: dict[str, Any],
    decisions: list[dict[str, Any]],
    rai_events: list[dict[str, Any]],
) -> dict[str, Any]:
    route = ticket.get("route") or "fullflow"
    template = PHASE_TEMPLATES.get(route, [])
    approved_phases = {
        str(d.get("gate_id") or "").rsplit("/", 1)[-1]
        for d in decisions
        if str(d.get("action") or "").lower() in ("approved", "approve", "duyệt")
    }
    escalated = any(str(d.get("action") or "").lower() == "escalated" for d in decisions)
    changes_req = any(str(d.get("action") or "").lower() == "changes_requested" for d in decisions)

    status = ticket.get("status") or "open"
    pending_gate: dict[str, Any] | None = None
    current_phase = template[0]["key"] if template else "intake"

    if status in ("running", "open"):
        for ph in template:
            k = ph["key"]
            needs_human = bool(ph.get("checkpoint") or ph.get("kind") == "checkpoint")
            if needs_human and k not in approved_phases:
                current_phase = k
                if status == "running" and ph.get("kind") == "checkpoint":
                    pending_gate = {
                        "gateId": f"{ticket['id']}/{k}",
                        "phase": k,
                        "title": ph.get("title") or k,
                        "kind": "checkpoint",
                    }
                break
            current_phase = k
        if status == "running" and pending_gate is None:
            for ph in template:
                if ph.get("checkpoint") and ph["key"] not in approved_phases:
                    pending_gate = {
                        "gateId": f"{ticket['id']}/{ph['key']}",
                        "phase": ph["key"],
                        "title": ph.get("title") or ph["key"],
                        "kind": "phase_checkpoint",
                    }
                    break
    elif status in ("done", "closed") and template:
        current_phase = template[-1]["key"]

    latest_rai = rai_events[0] if rai_events else None
    rai_status = "none"
    if latest_rai:
        out = str(latest_rai.get("outcome") or "")
        if out == "ok":
            rai_status = "ok"
        elif out.startswith("escalated:"):
            rai_status = "escalated"
            escalated = True
        elif out.startswith("fallback:"):
            rai_status = "fallback"
        elif out.startswith("skipped:"):
            rai_status = "skipped"

    if status in ("done", "closed"):
        board_bucket = "done"
    elif escalated or status == "failed":
        board_bucket = "escalated"
    elif pending_gate is not None or changes_req:
        board_bucket = "waiting_gate"
    else:
        board_bucket = "running"

    return {
        "currentPhase": current_phase,
        "pendingGate": pending_gate,
        "pendingGatesCount": 1 if pending_gate else 0,
        "raiStatus": rai_status,
        "escalated": escalated,
        "boardStatus": board_bucket,
    }


def _build_ticket_board_rows(
    org_id: str,
    user_email: str,
    is_owner_or_admin: bool,
    status_filter: str = "all",
    query: str = "",
    route_filter: str = "all",
    bot_filter: str = "all",
) -> list[dict[str, Any]]:
    base_cols = "id, org_id, route, title, status, bot_id, worktree_id, root_task_id, created_by, created_at"
    if is_owner_or_admin:
        tickets = _rows(
            f"SELECT {base_cols} FROM tickets WHERE org_id=%s ORDER BY created_at DESC LIMIT 150",
            (org_id,),
        )
    else:
        tickets = _rows(
            f"SELECT {base_cols} FROM tickets WHERE org_id=%s AND created_by=%s ORDER BY created_at DESC LIMIT 150",
            (org_id, user_email),
        )
    if not tickets:
        return []

    tids = [t["id"] for t in tickets]
    decisions_by_ticket: dict[str, list[dict[str, Any]]] = {}
    for d in _rows(
        "SELECT gate_id, ticket_id, decided_by, action, note, created_at "
        "FROM gate_decisions WHERE ticket_id = ANY(%s) ORDER BY created_at DESC",
        (tids,),
    ):
        decisions_by_ticket.setdefault(d.get("ticket_id") or "", []).append(d)

    audit_by_ticket: dict[str, list[dict[str, Any]]] = {}
    for ev in _rows(
        "SELECT flow_id, payload, outcome, created_at FROM audit_pipeline_events "
        "WHERE client_id=%s ORDER BY created_at DESC LIMIT 400",
        (org_id,),
    ):
        fid = str(ev.get("flow_id") or "")
        base_tid = fid.split(":", 1)[0]
        if base_tid in tids:
            audit_by_ticket.setdefault(base_tid, []).append(ev)

    q_norm = query.strip().lower()
    items: list[dict[str, Any]] = []
    for t in tickets:
        tid = t["id"]
        if q_norm and q_norm not in tid.lower() and q_norm not in (t.get("title") or "").lower():
            continue
        decs = decisions_by_ticket.get(tid, [])
        auds = audit_by_ticket.get(tid, [])
        rai_evs = [
            e for e in auds
            if "rai." in json.dumps(e.get("payload") or {}, ensure_ascii=False)
        ]
        info = _infer_ticket_phase_info(t, decs, rai_evs)
        if route_filter and route_filter != "all" and t.get("route") != route_filter:
            continue
        if bot_filter and bot_filter != "all" and (t.get("bot_id") or "") != bot_filter:
            continue
        if status_filter and status_filter != "all" and info["boardStatus"] != status_filter:
            continue
        latest_ts = max(
            [_to_iso_ms(t.get("created_at"))]
            + [_to_iso_ms(d.get("created_at")) for d in decs]
            + [_to_iso_ms(a.get("created_at")) for a in auds]
        )
        items.append({
            "id": tid,
            "orgId": t["org_id"],
            "route": t["route"],
            "title": t["title"],
            "status": t["status"],
            "boardStatus": info["boardStatus"],
            "currentPhase": info["currentPhase"],
            "pendingGatesCount": info["pendingGatesCount"],
            "botId": t.get("bot_id"),
            "raiStatus": info["raiStatus"],
            "escalated": info["escalated"],
            "createdBy": t["created_by"],
            "createdAt": str(t.get("created_at") or ""),
            "updatedAtMs": latest_ts,
        })

    priority_rank = {"waiting_gate": 0, "escalated": 1, "running": 2, "done": 3}
    items.sort(key=lambda x: (priority_rank.get(x["boardStatus"], 9), -x["updatedAtMs"]))
    return items


@router.get("/board")
async def ticket_board(
    request: Request,
    orgId: str = "",
    status: str = "all",
    q: str = "",
    route: str = "all",
    botId: str = "all",
) -> dict[str, Any]:
    claims = _require_role(request, "map.read")
    oid = orgId.strip()
    if not oid:
        raise HTTPException(422, "orgId bắt buộc")
    is_admin = claims["role"] == "admin"
    role = org_role(oid, claims["sub"], is_admin)
    if role == "":
        raise HTTPException(403, "bạn không thuộc organization này")
    items = _build_ticket_board_rows(
        oid,
        claims["sub"],
        is_owner_or_admin=(role == "owner" or is_admin),
        status_filter=status.strip() or "all",
        query=q,
        route_filter=route.strip() or "all",
        bot_filter=botId.strip() or "all",
    )
    return {"orgId": oid, "tickets": items, "count": len(items)}


@router.get("/tickets/{ticket_id}/timeline")
async def ticket_timeline(ticket_id: str, request: Request) -> dict[str, Any]:
    claims = _require_role(request, "map.read")
    ticket = _ticket(ticket_id)
    if ticket is None:
        raise HTTPException(404, "ticket không tồn tại")
    is_admin = claims["role"] == "admin"
    role = org_role(ticket["org_id"], claims["sub"], is_admin)
    if role == "":
        raise HTTPException(403, "bạn không thuộc organization này")
    if role != "owner" and not is_admin and ticket.get("created_by") != claims["sub"]:
        raise HTTPException(403, "bạn không có quyền xem ticket này")

    repos = _ticket_repos(ticket_id)
    route = ticket.get("route") or "fullflow"
    template = PHASE_TEMPLATES.get(route, [])

    decisions = _rows(
        "SELECT gate_id, decided_by, action, note, created_at FROM gate_decisions "
        "WHERE ticket_id=%s ORDER BY created_at DESC",
        (ticket_id,),
    )
    audit_rows = _rows(
        "SELECT flow_id, actor_hash, payload, outcome, created_at "
        "FROM audit_pipeline_events WHERE client_id=%s AND (flow_id=%s OR flow_id LIKE %s) "
        "ORDER BY created_at DESC LIMIT 100",
        (ticket["org_id"], ticket_id, f"{ticket_id}:%"),
    )

    # Fetch live Orca DAG phases (fail-soft if daemon unreachable)
    dag_by_phase: dict[str, dict[str, Any]] = {}
    root = ticket.get("root_task_id") or ""
    if root:
        run_id = _org_run_id(ticket["org_id"])
        if run_id:
            try:
                for t in await _fetch_run_tasks(run_id):
                    if t.get("parent_id") != root:
                        continue
                    title = str(t.get("task_title") or "")
                    for ph in template:
                        if title.startswith(f"{ticket_id}/{ph['key']}"):
                            dag_by_phase[ph["key"]] = t
                            break
            except (OrcaRpcError, asyncio.TimeoutError):
                pass

    phases: list[dict[str, Any]] = []
    pending_gate: dict[str, Any] | None = None
    approved_keys = {
        str(d.get("gate_id") or "").rsplit("/", 1)[-1]
        for d in decisions
        if str(d.get("action") or "").lower() in ("approved", "approve", "duyệt")
    }
    for ph in template:
        k = ph["key"]
        dag_task = dag_by_phase.get(k)
        p_status = (dag_task.get("status") if dag_task else None) or (
            "completed" if ticket.get("status") in ("done", "closed") else "pending"
        )
        is_checkpoint = bool(ph.get("checkpoint") or ph.get("kind") == "checkpoint")
        approved = k in approved_keys
        if (
            pending_gate is None
            and is_checkpoint
            and not approved
            and ticket.get("status") == "running"
            and (
                (ph.get("kind") == "checkpoint" and p_status == "ready")
                or (ph.get("checkpoint") and p_status == "completed")
                or not dag_by_phase
            )
        ):
            pending_gate = {
                "gateId": f"{ticket_id}/{k}",
                "phase": k,
                "title": ph.get("title") or k,
                "kind": ph.get("kind") or "checkpoint",
                "taskId": dag_task.get("id") if dag_task else None,
            }
        phases.append({
            "key": k,
            "title": ph.get("title") or k,
            "kind": ph.get("kind") or "bot",
            "checkpoint": is_checkpoint,
            "approved": approved,
            "status": p_status,
            "taskId": dag_task.get("id") if dag_task else None,
            "botId": ticket.get("bot_id"),
            "raiTouchpoint": PHASE_TO_TOUCHPOINT.get(k),
            "result": (dag_task.get("result") if dag_task else None),
        })

    # Compose unified vertical timeline
    timeline: list[dict[str, Any]] = []
    timeline.append({
        "id": f"created-{ticket_id}",
        "kind": "ticket",
        "title": f"Khởi tạo ticket ({route})",
        "detail": ticket.get("title") or "",
        "actor": ticket.get("created_by") or "",
        "status": "ok",
        "tsMs": _to_iso_ms(ticket.get("created_at")),
    })
    for d in decisions:
        act = str(d.get("action") or "")
        st = (
            "ok" if act.lower() in ("approved", "approve", "duyệt", "closed")
            else "warn" if act.lower() in ("changes_requested", "cancelled")
            else "err" if act.lower() == "escalated"
            else "info"
        )
        timeline.append({
            "id": f"gate-{d.get('gate_id')}-{_to_iso_ms(d.get('created_at'))}",
            "kind": "gate",
            "title": f"Gate {d.get('gate_id')} — {act}",
            "detail": d.get("note") or "",
            "actor": d.get("decided_by") or "",
            "status": st,
            "tsMs": _to_iso_ms(d.get("created_at")),
        })
    for ev in audit_rows:
        payload = ev.get("payload")
        if isinstance(payload, str):
            try:
                payload = json.loads(payload)
            except ValueError:
                payload = {}
        tools = (payload or {}).get("mcp_tools_called") or []
        outcome = str(ev.get("outcome") or "ok")
        is_rai = any(str(t).startswith("rai.") for t in tools)
        if is_rai:
            st = (
                "ok" if outcome == "ok"
                else "err" if outcome.startswith("escalated:")
                else "warn"
            )
            title = (
                f"RAI guidance ({', '.join(tools)})"
                if outcome == "ok"
                else f"RAI tạm bỏ qua — fail-safe ({outcome})"
            )
        else:
            st = "ok" if outcome == "ok" else "warn"
            title = f"Audit: {', '.join(tools) or ev.get('flow_id')}"
        timeline.append({
            "id": f"audit-{ev.get('flow_id')}-{_to_iso_ms(ev.get('created_at'))}",
            "kind": "rai" if is_rai else "audit",
            "title": title,
            "detail": outcome,
            "actor": "harness",
            "status": st,
            "tsMs": _to_iso_ms(ev.get("created_at")),
        })

    timeline.sort(key=lambda e: e["tsMs"], reverse=True)
    return {
        "ticket": {**ticket, "repos": repos},
        "phases": phases,
        "pendingGate": pending_gate,
        "timeline": timeline,
    }


@router.post("/tickets/{ticket_id}/gates/decide")
async def decide_ticket_gate(ticket_id: str, request: Request) -> dict[str, Any]:
    claims = _require_role(request, "gate.approve")
    ticket = _ticket(ticket_id)
    if ticket is None:
        raise HTTPException(404, "ticket không tồn tại")
    is_admin = claims["role"] == "admin"
    role = org_role(ticket["org_id"], claims["sub"], is_admin)
    if role == "":
        raise HTTPException(403, "bạn không thuộc organization này")

    body = await request.json()
    action = str(body.get("action") or "").strip().lower()
    note = str(body.get("note") or "").strip()
    phase = str(body.get("phase") or "").strip() or "checkpoint"

    if action not in ("approve", "request_changes", "escalate"):
        raise HTTPException(422, "action phải là approve, request_changes hoặc escalate")
    if action in ("request_changes", "escalate") and not note:
        raise HTTPException(422, "Bắt buộc nhập lý do khi yêu cầu làm lại hoặc leo thang")

    gate_id = f"{ticket_id}/{phase}"
    db_action = (
        "approved" if action == "approve"
        else "changes_requested" if action == "request_changes"
        else "escalated"
    )
    record_gate_decision(gate_id, ticket_id, claims["sub"], db_action, note or f"Gate {phase} {db_action}")

    try:
        log_pipeline_event(
            flow_id=ticket_id,
            client_id=ticket["org_id"],
            actor=claims["sub"],
            mcp_tools_called=[f"gate.{action}"],
            outcome=db_action,
        )
    except Exception:  # noqa: BLE001
        pass

    if action == "approve":
        # Complete matching Orca checkpoint task if daemon is reachable (fail-soft)
        root = ticket.get("root_task_id") or ""
        run_id = _org_run_id(ticket["org_id"])
        if root and run_id:
            try:
                tasks = await _fetch_run_tasks(run_id)
                cur = next(
                    (
                        t for t in tasks
                        if t.get("parent_id") == root
                        and (t.get("status") or "") == "ready"
                        and str(t.get("task_title") or "").startswith(f"{ticket_id}/{phase}")
                    ),
                    None,
                )
                if cur:
                    identity = await _portal_identity()
                    await _mutate("orchestration.runUse", {"id": run_id, "from": identity})
                    await _mutate(
                        "orchestration.taskUpdate",
                        {"id": cur["id"], "status": "completed", "callerTerminalHandle": identity},
                    )
            except (OrcaRpcError, asyncio.TimeoutError):
                pass
        try:
            await _sync_ticket_statuses()
        except Exception:  # noqa: BLE001
            pass
    elif action == "escalate":
        _exec("UPDATE tickets SET status='failed' WHERE id=%s", (ticket_id,))

    return {
        "ok": True,
        "ticketId": ticket_id,
        "gateId": gate_id,
        "action": db_action,
        "decidedBy": claims["sub"],
        "decidedAtMs": int(time.time() * 1000),
    }
