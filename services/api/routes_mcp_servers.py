"""Admin API for the MCP tool catalog (spec mcp-enablement R-2; backs R-12 UI).

  - ``GET  /admin/mcp/servers?tenant_id=``                        list servers + tools
  - ``POST /admin/mcp/servers``                                   add a server (R-12)
  - ``PATCH /admin/mcp/servers/{server_key}``                     edit / enable / disable (R-12);
                                                                  ``allowed_roles`` (kb-chat-intent-access R-11)
  - ``POST /admin/mcp/refresh``                                   pull gateway tools/list
  - ``PUT  /admin/mcp/servers/{server_key}/tools/{tool_name}/label`` override read/write + level
  - ``PUT  /admin/mcp/servers/{server_key}/allow-tools``          per-tenant allow-list

Gate: ``mcp.admin`` (admin-class, ``platform.admin`` floor). The admin is cross-tenant,
so the TARGET tenant comes from the request — same pattern as ``routes_admin_flags``.
Every write emits an ``admin.mcp.*`` audit event (actor, tenant, what, reason).

Not ``routes_mcp.py``: that file is the authoring-loop R-A1 read surface over the ONE
registry (``POST /mcp`` tools/list, ``GET /tools``) and stays as is. This router only
writes the SOURCE rows (``mcp_catalog_sync``) that the registry projects; it never
serves a second catalog.

Every write goes through ``mcp_server_admin.admin_write`` (one transaction, then the ONE
post-write hook that rewrites the tenant's ``action:mcp:*`` chat intent examples; a hook
miss is metered + logged and never undoes the write).

The refresh runs AS the calling admin: their bearer is forwarded to the gateway,
which validates it and filters ``tools/list`` with its CEL RBAC.
"""
from __future__ import annotations

import asyncio
from typing import Literal

from fastapi import APIRouter, Depends, Query
from fastapi.security import HTTPAuthorizationCredentials
from pydantic import BaseModel, Field

from ._admin_helpers import normalize_tenant_slug_or_problem
from .auth import Principal, bearer, require_permission
from .errors import canonical_errors, workflow_problem

router = APIRouter(tags=["mcp-admin"])

_PHASE = {"scope": "mcp_admin", "phase": "admin",
          "phase_label": "Kết nối hệ thống", "phase_label_en": "System connections"}


def _get_store():
    from .app import get_store
    return get_store()


def _catalog_problem(exc) -> Exception:
    """A refused admin request (``CatalogError``) → canonical 422."""
    return workflow_problem(
        "VALIDATION_ERROR", detail=str(exc), detail_en=f"MCP catalog refused: {exc.code}",
        resolution="Kiểm tra lại công cụ, nhãn và lý do rồi gửi lại.",
        resolution_en="Check the tool, label and reason, then retry.",
        step_name="Sửa danh mục công cụ", step_name_en="Edit tool catalog",
        field=exc.code, **_PHASE)


def _with_roles(conn, tenant_id: str, servers: list[dict]) -> list[dict]:
    """Add each server's ``allowed_roles`` (``mcp_access``) to the admin view."""
    from ..runtime.tools.mcp_access import server_roles

    roles = server_roles(conn, tenant_id)
    return [{**s, "allowed_roles": list(roles.get(s["server_key"]) or []) or None}
            for s in servers]


def _gateway_problem(exc) -> Exception:
    """A refresh that could not reach / was refused by the gateway."""
    code = {"policy": "CONFIGURATION_REQUIRED", "auth": "PERMISSION_DENIED"}.get(
        exc.reason, "DEPENDENCY_UNAVAILABLE")
    return workflow_problem(
        code, detail=str(exc), detail_en=f"MCP gateway refresh failed ({exc.reason}).",
        resolution="Kiểm tra cổng MCP (AGENTOS_MCP_GATEWAY_URL) và quyền của tài khoản.",
        resolution_en="Check the MCP gateway URL and the account's gateway permissions.",
        step_name="Làm mới danh mục", step_name_en="Refresh catalog",
        field="gateway", **_PHASE)


class RefreshBody(BaseModel):
    tenant_id: str
    #: Which gateway's catalog: ``external`` runs in the worker (AD-ORCH-1, R-4).
    zone: Literal["internal", "external"] = "internal"


class LabelBody(BaseModel):
    tenant_id: str
    effects: Literal["read", "write"] | None = None
    delegation_level: Literal["L0", "L1", "L2", "L3", "L4", "L5"] | None = None
    reason: str = Field(min_length=5, max_length=500)
    clear: bool = False


class ApproveBody(BaseModel):
    tenant_id: str
    definition_hash: str = Field(pattern=r"^[0-9a-f]{64}$")
    reason: str = Field(min_length=5, max_length=500)


class ServerCreateBody(BaseModel):
    tenant_id: str
    server_key: str = Field(min_length=1, max_length=63)
    display_name: str = Field(min_length=1, max_length=120)
    base_url: str = Field(min_length=1, max_length=500)
    token_strategy: Literal["user", "client_credentials", "skill_owner_secret"] = "user"
    timeout_s: int = Field(default=30, ge=1, le=300)
    #: Header NAMES the owner credential goes in (``skill_owner_secret`` needs ≥1).
    credential_headers: list[str] = Field(default_factory=list, max_length=8)
    reason: str = Field(min_length=5, max_length=500)


class ServerUpdateBody(BaseModel):
    tenant_id: str
    display_name: str | None = Field(default=None, min_length=1, max_length=120)
    base_url: str | None = Field(default=None, min_length=1, max_length=500)
    token_strategy: Literal["user", "client_credentials", "skill_owner_secret"] | None = None
    timeout_s: int | None = Field(default=None, ge=1, le=300)
    enabled: bool | None = None
    credential_headers: list[str] | None = Field(default=None, max_length=8)
    #: Who may be offered / run this server's tools (R-11). Absent = unchanged; an
    #: explicit ``null`` (or ``[]``) = open to everyone; roles ⊆ ``auth.VALID_ROLES``.
    allowed_roles: list[str] | None = Field(default=None, max_length=32)
    reason: str = Field(min_length=5, max_length=500)


class AllowToolsBody(BaseModel):
    tenant_id: str
    #: ``null`` = not narrowed (inherit the catalog); ``[]`` = deny all.
    tools: list[str] | None
    reason: str = Field(min_length=5, max_length=500)


@router.get("/admin/mcp/servers")
@canonical_errors("VALIDATION_ERROR")
async def list_mcp_servers(
    tenant_id: str = Query(..., description="Target tenant slug (admin is cross-tenant)"),
    _p: Principal = Depends(require_permission("mcp.admin")),
) -> dict:
    from services.api.config_integrations import get_mcp_gateway_url, get_mcp_transport

    from ..runtime.tools.mcp_catalog_sync import list_servers
    from ..runtime.tools.mcp_credentials_resolve import credential_header_rules

    norm = normalize_tenant_slug_or_problem(tenant_id)
    with _get_store()._conn() as conn:
        servers = _with_roles(conn, norm, list_servers(conn, tenant_id=norm))
    return {"tenant_id": norm,
            "gateway": {"configured": bool(get_mcp_gateway_url()),
                        "transport": get_mcp_transport()},
            "credential_header_rules": credential_header_rules(),
            "servers": servers}


@router.post("/admin/mcp/servers", status_code=201)
@canonical_errors("VALIDATION_ERROR")
async def create_mcp_server(
    body: ServerCreateBody, p: Principal = Depends(require_permission("mcp.admin")),
) -> dict:
    from ..runtime.tools.mcp_catalog_sync import CatalogError
    from ..runtime.tools.mcp_server_admin import admin_write, create_server

    norm = normalize_tenant_slug_or_problem(body.tenant_id)
    store = _get_store()
    try:
        server = await admin_write(store._conn, tenant_id=norm, write=lambda conn: create_server(
            conn, tenant_id=norm, server_key=body.server_key,
            display_name=body.display_name, base_url=body.base_url,
            token_strategy=body.token_strategy, timeout_s=body.timeout_s, actor=p.username,
            credential_headers=body.credential_headers))
    except CatalogError as exc:
        raise _catalog_problem(exc) from exc
    server = {**server, "allowed_roles": None}   # a new row: the column is NULL
    store.audit(event_type="admin.mcp.server_create", actor=p.username,
                payload={"tenant_id": norm, "server_key": body.server_key,
                         "base_url": server["base_url"], "token_strategy": body.token_strategy,
                         "credential_headers": server.get("credential_headers"),
                         "reason": body.reason})
    return server


@router.patch("/admin/mcp/servers/{server_key}")
@canonical_errors("VALIDATION_ERROR")
async def update_mcp_server(
    server_key: str, body: ServerUpdateBody,
    p: Principal = Depends(require_permission("mcp.admin")),
) -> dict:
    from ..runtime.tools.mcp_access import RoleValidationError, validate_roles
    from ..runtime.tools.mcp_catalog_sync import CatalogError
    from ..runtime.tools.mcp_server_admin import EDITABLE, admin_write

    norm = normalize_tenant_slug_or_problem(body.tenant_id)
    changes = {f: getattr(body, f) for f in EDITABLE if getattr(body, f) is not None}
    set_roles = "allowed_roles" in body.model_fields_set   # explicit null clears
    try:
        roles = validate_roles(body.allowed_roles)
    except RoleValidationError as exc:
        raise _catalog_problem(exc) from exc
    if set_roles:
        changes["allowed_roles"] = roles
    store = _get_store()
    try:
        server = await admin_write(store._conn, tenant_id=norm, write=lambda conn: _update(
            conn, norm, server_key, changes, p.username))
    except CatalogError as exc:
        raise _catalog_problem(exc) from exc
    store.audit(event_type="admin.mcp.server_update", actor=p.username,
                payload={"tenant_id": norm, "server_key": server_key, "changes": changes,
                         "reason": body.reason})
    return server


def _update(conn, tenant_id: str, server_key: str, changes: dict, actor: str) -> dict:
    """ONE transaction: ``allowed_roles`` is written first (uncommitted), then the
    ``update_server`` edit commits both — or rolls both back on a refusal."""
    from ..runtime.tools.mcp_access import set_allowed_roles
    from ..runtime.tools.mcp_catalog_sync import CatalogError, list_servers
    from ..runtime.tools.mcp_server_admin import update_server

    edits = {k: v for k, v in changes.items() if k != "allowed_roles"}
    if "allowed_roles" in changes:
        if not set_allowed_roles(conn, tenant_id=tenant_id, server_key=server_key,
                                 roles=changes["allowed_roles"], actor=actor):
            conn.rollback()
            raise CatalogError("unknown_server", f"Không có máy chủ {server_key!r}.")
        if not edits:
            conn.commit()
    if edits or "allowed_roles" not in changes:
        update_server(conn, tenant_id=tenant_id, server_key=server_key, changes=edits,
                      actor=actor)
    view = [s for s in list_servers(conn, tenant_id=tenant_id) if s["server_key"] == server_key]
    return _with_roles(conn, tenant_id, view)[0]


@router.post("/admin/mcp/refresh")
@canonical_errors("VALIDATION_ERROR", "CONFIGURATION_REQUIRED", "PERMISSION_DENIED",
                  "DEPENDENCY_UNAVAILABLE")
async def refresh_mcp_catalog(
    body: RefreshBody,
    p: Principal = Depends(require_permission("mcp.admin")),
    creds: HTTPAuthorizationCredentials | None = Depends(bearer),
) -> dict:
    from ..runtime.tools.mcp_catalog_sync import refresh_catalog
    from ..runtime.tools.mcp_client_hub import McpCallError
    from ..runtime.tools.mcp_server_admin import admin_write

    norm = normalize_tenant_slug_or_problem(body.tenant_id)
    store = _get_store()
    try:
        if body.zone == "external":
            result = await admin_write(store._conn, tenant_id=norm, write=lambda _conn: _ext_refresh(
                norm, p.username))
        else:
            report = await admin_write(store._conn, tenant_id=norm, write=lambda conn: (
                refresh_catalog(conn, tenant_id=norm, token=creds.credentials if creds else "",
                                actor=p.username)))
            result = report.as_dict()
    except McpCallError as exc:
        raise _gateway_problem(exc) from exc
    result.setdefault("quarantined", [])  # a worker one deploy behind reports none
    store.audit(event_type="admin.mcp.refresh", actor=p.username,
                payload={"tenant_id": norm, "seen": result["seen"],
                         "upserted": len(result["upserted"]), "disabled": result["disabled"],
                         "skipped": result["skipped"],
                         "quarantined": [t["name"] for t in result["quarantined"]]})
    return result


async def _ext_refresh(tenant_id: str, actor: str) -> dict:
    """The external catalog refresh runs in the worker (only it reaches that gateway)."""
    from ..runtime.tools.mcp_client_hub import McpCallError
    from ..runtime.tools.vendor_oauth import VendorOAuthRefused
    from ._vendor_oauth_dispatch import run_op

    try:
        return await run_op("catalog_refresh", {"tenant_id": tenant_id, "actor": actor})
    except VendorOAuthRefused as exc:  # Temporal down / timed out ⇒ dependency unavailable
        raise McpCallError(str(exc).split(": ", 1)[-1], reason="http") from exc


@router.put("/admin/mcp/servers/{server_key}/tools/{tool_name}/label")
@canonical_errors("VALIDATION_ERROR")
async def set_mcp_tool_label(
    server_key: str, tool_name: str, body: LabelBody,
    p: Principal = Depends(require_permission("mcp.admin")),
) -> dict:
    from ..runtime.tools.mcp_catalog_sync import CatalogError, set_tool_override
    from ..runtime.tools.mcp_server_admin import admin_write

    norm = normalize_tenant_slug_or_problem(body.tenant_id)
    store = _get_store()
    try:
        tool = await admin_write(store._conn, tenant_id=norm, write=lambda conn: set_tool_override(
            conn, tenant_id=norm, server_key=server_key, tool_name=tool_name,
            effects=body.effects, delegation_level=body.delegation_level,
            reason=body.reason, actor=p.username, clear=body.clear))
    except CatalogError as exc:
        raise _catalog_problem(exc) from exc
    store.audit(event_type="admin.mcp.tool_label", actor=p.username,
                payload={"tenant_id": norm, "tool": tool["name"], "effects": tool["effects"],
                         "delegation_level": tool["delegation_level"], "clear": body.clear,
                         "reason": body.reason})
    return tool


@router.post("/admin/mcp/servers/{server_key}/tools/{tool_name}/approve")
@canonical_errors("VALIDATION_ERROR")
async def approve_mcp_tool(
    server_key: str, tool_name: str, body: ApproveBody,
    p: Principal = Depends(require_permission("mcp.admin")),
) -> dict:
    from ..runtime.ai.guard import guard_plane_catalog
    from ..runtime.tools.mcp_catalog_sync import CatalogError
    from ..runtime.tools.mcp_server_admin import admin_write

    norm = normalize_tenant_slug_or_problem(body.tenant_id)
    store = _get_store()
    try:
        tool = await admin_write(store._conn, tenant_id=norm, write=lambda conn: (
            asyncio.to_thread(
                guard_plane_catalog.approve,
                conn, tenant_id=norm, server_key=server_key, tool_name=tool_name,
                actor=p.username, reviewed_hash=body.definition_hash)))
    except CatalogError as exc:
        raise _catalog_problem(exc) from exc
    store.audit(event_type="admin.mcp.tool_approve", actor=p.username,
                payload={"tenant_id": norm, "tool": tool["name"], "reason": body.reason,
                         "definition_hash": body.definition_hash})
    return tool


@router.put("/admin/mcp/servers/{server_key}/allow-tools")
@canonical_errors("VALIDATION_ERROR")
async def set_mcp_allow_tools(
    server_key: str, body: AllowToolsBody,
    p: Principal = Depends(require_permission("mcp.admin")),
) -> dict:
    from ..runtime.tools.mcp_catalog_sync import CatalogError, set_allow_tools
    from ..runtime.tools.mcp_server_admin import admin_write

    norm = normalize_tenant_slug_or_problem(body.tenant_id)
    store = _get_store()
    try:
        result = await admin_write(store._conn, tenant_id=norm, write=lambda conn: set_allow_tools(
            conn, tenant_id=norm, server_key=server_key, tools=body.tools, actor=p.username))
    except CatalogError as exc:
        raise _catalog_problem(exc) from exc
    store.audit(event_type="admin.mcp.allow_tools", actor=p.username,
                payload={"tenant_id": norm, "server_key": server_key,
                         "allow_tools": result["allow_tools"], "reason": body.reason})
    return {"tenant_id": norm, **result}
