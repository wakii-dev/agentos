"""MCP tool-catalog endpoints (authoring-loop R-A1).

Surfaces the orphaned :class:`ToolRegistry` over HTTP so the Workflow Builder can
discover bindable tools:

  - ``POST /v1/mcp`` — JSON-RPC 2.0 ``tools/list`` in MCP shape (spec 2025-11-25):
    camelCase ``inputSchema``/``outputSchema``, optional ``title``, AgentOps-specific
    ``risk_level``/``delegation_level``/``version`` carried under ``_meta``, and
    cursor pagination via ``nextCursor``.
  - ``GET /v1/tools`` — REST mirror returning the same catalog (the raw snake_case
    descriptors) for simple FE consumption.

Both are read-only and role-gated to authoring roles. The built-in tools are
seeded lazily on first access so the catalog is never empty due to startup order.
"""
from __future__ import annotations

import base64

from fastapi import APIRouter, Depends
from pydantic import BaseModel

from .auth import Principal, require_permission
from ..runtime.tools.binding import tool_catalog

router = APIRouter(tags=["mcp"])

# config-sot P4 (§3D): the MCP role tuple moved into the DB-overridable RBAC matrix.
# ``mcp.invoke`` defaults to the authoring group (builders + tax lead + operator +
# admin; NOT finance.auditor / finance.approver). Code default (= the old tuple)
# lives in ``permissions.PERMISSIONS``.

# MCP pagination page size. Small fixed page keeps responses bounded; the FE
# follows nextCursor until absent.
_PAGE_SIZE = 50


def _to_mcp_tool(d: dict) -> dict:
    """Map an internal snake_case descriptor to an MCP Tool object.

    Required MCP fields: ``name``, ``inputSchema``. Optional: ``title``,
    ``description``, ``outputSchema``, ``_meta``. AgentOps governance facets
    (risk/delegation/version) ride in ``_meta`` so we stay MCP-compatible
    without polluting the standard shape."""
    return {
        "name": d["name"],
        "title": d["name"].replace("_", " ").title(),
        "description": d.get("description", ""),
        "inputSchema": d.get("input_schema", {"type": "object"}),
        "outputSchema": d.get("output_schema", {"type": "object"}),
        "_meta": {
            "agentops/risk_level": d.get("risk_level"),
            "agentops/delegation_level": d.get("delegation_level"),
            "agentops/version": d.get("version"),
        },
    }


def _decode_cursor(cursor: str | None) -> int:
    """Opaque cursor → offset. Invalid/absent cursor starts at 0 (fail-safe)."""
    if not cursor:
        return 0
    try:
        return max(0, int(base64.urlsafe_b64decode(cursor.encode()).decode()))
    except Exception:
        return 0


def _encode_cursor(offset: int) -> str:
    return base64.urlsafe_b64encode(str(offset).encode()).decode()


def _jsonrpc_error(req_id, code: int, message: str) -> dict:
    return {"jsonrpc": "2.0", "id": req_id, "error": {"code": code, "message": message}}


class JsonRpcRequest(BaseModel):
    jsonrpc: str = "2.0"
    id: int | str | None = None
    method: str
    params: dict | None = None


@router.post("/v1/mcp")
async def mcp_rpc(req: JsonRpcRequest, _p: Principal = Depends(require_permission("mcp.invoke"))) -> dict:
    """MCP JSON-RPC 2.0 endpoint. Currently implements ``tools/list``."""
    if req.jsonrpc != "2.0":
        return _jsonrpc_error(req.id, -32600, "Invalid Request: jsonrpc must be '2.0'")
    if req.method != "tools/list":
        return _jsonrpc_error(req.id, -32601, f"Method not found: {req.method}")

    params = req.params or {}
    offset = _decode_cursor(params.get("cursor"))
    all_tools = tool_catalog()
    page = all_tools[offset:offset + _PAGE_SIZE]
    result: dict = {"tools": [_to_mcp_tool(t) for t in page]}
    next_offset = offset + _PAGE_SIZE
    if next_offset < len(all_tools):
        result["nextCursor"] = _encode_cursor(next_offset)
    return {"jsonrpc": "2.0", "id": req.id, "result": result}


@router.get("/v1/tools")
async def list_tools_rest(_p: Principal = Depends(require_permission("mcp.invoke"))) -> dict:
    """REST mirror of the tool catalog — raw descriptors for simple FE use."""
    tools = tool_catalog()
    return {"tools": tools, "count": len(tools)}
