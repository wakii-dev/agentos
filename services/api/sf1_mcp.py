"""SF1 MCP Server — Single Flow Gateway embedded in Portal API (Option A).

Single-spine architecture:
- Harness DAG + Neon are the ONLY source of truth for tickets, timelines, gates,
  audit events, and Org Brain. All legacy multi-room `team-chat` SQLite tools removed.
- Enforces composite identity (`client_id = org_id`, `project_id`, `bot_id`, `room_id`).
- Exposes chat-only bots (`kind in (None, 'chat')`) — never terminal/automation sessions.
- Zero raw SQL tools; all mutations audited with secret redaction.
"""
from __future__ import annotations

import re
from typing import Any

from fastapi import APIRouter, HTTPException, Request

from services.api.audit_log import log_pipeline_event
from services.api.auth_routes import _require_role
from services.api.nda_policy import nda_draft_only
from services.api.org_brain import read_brain, write_brain
from services.api.orgs import _rows as pg_rows, org_role
from services.api.rai_mcp import public_rai_status
from services.api.tenant import CrossTenantDenied, tenant_scope
from services.api.tenant_filter import filter_tasks_for_org, scoped_ticket_ids

router = APIRouter(prefix="/mcp", tags=["sf1-mcp"])

SF1_SPEC_VERSION = "2026-07-28"
_CLIENT_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")

TOOL_CATALOG: list[dict[str, str]] = [
    # READ (Neon + Live Orca chat bots + RAI status)
    {"name": "health", "group": "read", "description": "Trạng thái SF1 gateway (single-spine Neon + Harness DAG)"},
    {"name": "tickets.list", "group": "read", "description": "Tickets trong Harness DAG thuộc client_id"},
    {"name": "tickets.timeline", "group": "read", "description": "Timeline dọc (phases, gates, audit, RAI events) của 1 ticket"},
    {"name": "gates.list", "group": "read", "description": "Quyết định Gate trên Neon thuộc client_id"},
    {"name": "tasks.list", "group": "read", "description": "Tasks đã lọc DENY-by-default theo client_id"},
    {"name": "bots.list", "group": "read", "description": "Chỉ các bot có thể chat (loại bỏ terminal/automation)"},
    {"name": "events.list", "group": "read", "description": "Audit events đã redact của client_id"},
    {"name": "metrics.ticket", "group": "read", "description": "Tổng hợp số lượng ticket theo trạng thái của client_id"},
    {"name": "org.brain.read", "group": "read", "description": "Đọc bộ nhớ org.brain.<client_id>.* (chặn đọc chéo)"},
    {"name": "rai.status", "group": "read", "description": "Trạng thái lớp nối RAI MCP fail-safe (không lộ token)"},
    # COORDINATION
    {"name": "tenant.context", "group": "coordination", "description": "Trả composite identity + cờ NDA draft-only"},
    {"name": "dag.next", "group": "coordination", "description": "Trả ticket sẵn sàng tiếp theo trong DAG của client_id"},
    # MUTATION (fenced + audited)
    {"name": "org.brain.write", "group": "mutation", "description": "Ghi bộ nhớ org.brain.<client_id>.* (owner/admin)"},
]

_TOOL_NAMES = {t["name"] for t in TOOL_CATALOG}


def validate_client_id(raw: str) -> str:
    cid = (raw or "").strip()
    if not cid or ".." in cid or "/" in cid or "\\" in cid or not _CLIENT_ID_RE.match(cid):
        raise ValueError(f"client_id không hợp lệ: {cid!r}")
    return cid


def _authorize_composite(
    claims: dict[str, Any],
    params: dict[str, Any],
    *,
    require_write: bool = False,
) -> dict[str, Any]:
    raw_client = str(
        params.get("clientId")
        or params.get("client_id")
        or params.get("orgId")
        or params.get("org_id")
        or ""
    ).strip()
    if not raw_client:
        raise HTTPException(422, "SF1 yêu cầu client_id / orgId")
    try:
        cid = validate_client_id(raw_client)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc

    is_admin = claims.get("role") == "admin"
    role = "owner" if (cid == "default" and is_admin) else org_role(cid, claims["sub"], is_admin)
    if role == "":
        raise HTTPException(403, f"cross-tenant DENY: requester không thuộc client '{cid}'")
    if require_write and role not in ("owner", "admin"):
        raise HTTPException(403, "yêu cầu quyền owner/admin để ghi qua SF1")

    project_id = params.get("projectId") or params.get("project_id") or None
    bot_id = params.get("botId") or params.get("bot_id") or None
    room_id = params.get("roomId") or params.get("room_id") or None

    try:
        claims_org = params.get("requesterOrg") or params.get("requester_org")
        return tenant_scope(
            cid,
            claims_org=str(claims_org) if claims_org else None,
            project_id=str(project_id) if project_id else None,
            bot_id=str(bot_id) if bot_id else None,
            room_id=str(room_id) if room_id else None,
        )
    except CrossTenantDenied as exc:
        raise HTTPException(403, str(exc)) from exc


def _filter_chattable_agents(agents: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [a for a in agents if a.get("kind") in (None, "chat")]


def _safe_audit(flow_id: str, client_id: str, actor: str, tool: str, outcome: str = "ok") -> None:
    try:
        log_pipeline_event(
            flow_id=flow_id,
            client_id=client_id,
            actor=actor,
            mcp_tools_called=[f"sf1.{tool}"],
            outcome=outcome,
        )
    except Exception:  # noqa: BLE001
        pass


async def dispatch_sf1_tool(
    tool: str,
    params: dict[str, Any],
    claims: dict[str, Any],
) -> dict[str, Any]:
    """Single-entry dispatcher enforcing composite identity + no raw SQL."""
    if tool not in _TOOL_NAMES:
        raise HTTPException(404, f"SF1 tool không tồn tại hoặc đã bị gỡ: {tool}")

    if tool == "health":
        return {
            "status": "ok",
            "mode": "single-spine",
            "specVersion": SF1_SPEC_VERSION,
            "toolsCount": len(TOOL_CATALOG),
        }

    is_mutation = tool == "org.brain.write"
    identity = _authorize_composite(claims, params, require_write=is_mutation)
    cid = identity["clientId"]

    if tool == "tenant.context":
        return {
            "identity": identity,
            "ndaDraftOnly": nda_draft_only(cid),
            "spine": "harness-dag+neon",
        }

    if tool == "rai.status":
        return {"identity": identity, "rai": public_rai_status(cid)}

    if tool == "tickets.list":
        rows = pg_rows(
            "SELECT id, org_id, route, title, status, worktree_id, root_task_id, created_by, created_at "
            "FROM tickets WHERE org_id=%s ORDER BY created_at DESC LIMIT 200",
            (cid,),
        )
        return {"identity": identity, "tickets": rows}

    if tool == "tickets.timeline":
        ticket_id = str(params.get("ticketId") or params.get("ticket_id") or "").strip()
        if not ticket_id:
            raise HTTPException(422, "ticketId bắt buộc cho tickets.timeline")
        trows = pg_rows(
            "SELECT id, org_id, route, title, status, created_by, created_at "
            "FROM tickets WHERE id=%s AND org_id=%s LIMIT 1",
            (ticket_id, cid),
        )
        if not trows:
            raise HTTPException(404, "ticket không tồn tại trong client_id này")
        gates = pg_rows(
            "SELECT gate_id, decided_by, action, note, created_at "
            "FROM gate_decisions WHERE ticket_id=%s ORDER BY created_at DESC",
            (ticket_id,),
        )
        events = pg_rows(
            "SELECT flow_id, payload, outcome, created_at FROM audit_pipeline_events "
            "WHERE client_id=%s AND (flow_id=%s OR flow_id LIKE %s) "
            "ORDER BY created_at DESC LIMIT 100",
            (cid, ticket_id, f"{ticket_id}:%"),
        )
        return {"identity": identity, "ticket": trows[0], "gates": gates, "events": events}

    if tool == "gates.list":
        rows = pg_rows(
            "SELECT g.gate_id, g.ticket_id, g.decided_by, g.action, g.note, g.created_at "
            "FROM gate_decisions g JOIN tickets t ON t.id = g.ticket_id "
            "WHERE t.org_id=%s ORDER BY g.created_at DESC LIMIT 100",
            (cid,),
        )
        return {"identity": identity, "gates": rows}

    if tool == "tasks.list":
        raw_tasks = params.get("tasks") if isinstance(params.get("tasks"), list) else []
        scoped = filter_tasks_for_org(raw_tasks, cid)
        return {"identity": identity, "ticketIds": sorted(scoped_ticket_ids(cid)), "tasks": scoped}

    if tool == "bots.list":
        from services.api.company_live import _fetch_agents_cached, _group_bots, _known_sessions
        from services.api.orca_rpc import OrcaRpcError

        try:
            agents = await _fetch_agents_cached()
        except (OrcaRpcError, RuntimeError):
            agents = []
        bots = _group_bots(_filter_chattable_agents(agents), _known_sessions())
        return {"identity": identity, "bots": bots}

    if tool == "events.list":
        limit = max(1, min(int(params.get("limit") or 50), 200))
        rows = pg_rows(
            "SELECT flow_id, client_id, actor_hash, payload, outcome, created_at "
            "FROM audit_pipeline_events WHERE client_id=%s ORDER BY created_at DESC LIMIT %s",
            (cid, limit),
        )
        return {"identity": identity, "events": rows}

    if tool == "metrics.ticket":
        rows = pg_rows(
            "SELECT status, COUNT(*) AS cnt FROM tickets WHERE org_id=%s GROUP BY status",
            (cid,),
        )
        counts = {r["status"]: int(r["cnt"]) for r in rows}
        return {"identity": identity, "counts": counts, "total": sum(counts.values())}

    if tool == "org.brain.read":
        path = str(params.get("path") or "").strip()
        if not path:
            raise HTTPException(422, "path bắt buộc cho org.brain.read")
        requester_org = str(params.get("requesterOrg") or cid)
        val = read_brain(cid, path, requester_org=requester_org)
        return {"identity": identity, "path": path, "value": val}

    if tool == "dag.next":
        rows = pg_rows(
            "SELECT id, route, title, status, created_at FROM tickets "
            "WHERE org_id=%s AND status IN ('open', 'queued', 'running') "
            "ORDER BY created_at ASC LIMIT 10",
            (cid,),
        )
        return {"identity": identity, "nextTickets": rows}

    if tool == "org.brain.write":
        path = str(params.get("path") or "").strip()
        if not path:
            raise HTTPException(422, "path bắt buộc cho org.brain.write")
        write_brain(cid, path, params.get("value"))
        _safe_audit(f"brain:{cid}:{path}", cid, claims["sub"], tool)
        return {"identity": identity, "written": True, "path": path}

    raise HTTPException(404, f"SF1 tool chưa hỗ trợ: {tool}")


@router.get("/tools")
async def list_tools(request: Request) -> dict[str, Any]:
    _require_role(request, "map.read")
    return {"specVersion": SF1_SPEC_VERSION, "mode": "single-spine", "tools": TOOL_CATALOG}


@router.post("/call")
async def call_tool(request: Request) -> dict[str, Any]:
    claims = _require_role(request, "map.read")
    body = await request.json()
    tool = str(body.get("tool") or body.get("name") or "").strip()
    params = body.get("params") if isinstance(body.get("params"), dict) else {}
    result = await dispatch_sf1_tool(tool, params, claims)
    return {"ok": True, "tool": tool, "specVersion": SF1_SPEC_VERSION, "result": result}


@router.post("")
async def jsonrpc_endpoint(request: Request) -> dict[str, Any]:
    """MCP JSON-RPC 2.0 endpoint (tools/list, tools/call)."""
    claims = _require_role(request, "map.read")
    body = await request.json()
    req_id = body.get("id")
    method = str(body.get("method") or "").strip()
    params = body.get("params") if isinstance(body.get("params"), dict) else {}
    if method == "tools/list":
        return {"jsonrpc": "2.0", "id": req_id, "result": {"tools": TOOL_CATALOG}}
    if method == "tools/call":
        name = str(params.get("name") or "").strip()
        args = params.get("arguments") if isinstance(params.get("arguments"), dict) else {}
        res = await dispatch_sf1_tool(name, args, claims)
        return {"jsonrpc": "2.0", "id": req_id, "result": res}
    raise HTTPException(400, f"MCP JSON-RPC method không hỗ trợ: {method}")
