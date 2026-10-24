"""Owner credentials for ``skill_owner_secret`` MCP servers (mcp-enabler T-7, R-6/R-7/R-11).

Owner surface (``mcp.credential.manage`` — self-service; the row-level control is
ownership + tenant, enforced by the writers in ``runtime/tools/mcp_credentials``):

  - ``GET    /mcp/credentials``                                     my credentials + servers + consent text
  - ``POST   /mcp/credentials``                                     register a PAT (consent required)
  - ``PUT    /mcp/credentials/{credential_id}``                     replace the value (same id, bindings kept)
  - ``DELETE /mcp/credentials/{credential_id}``                     revoke (+ every binding using it)
  - ``GET    /mcp/credentials/workflows/{workflow_id}``             readiness per skill usage
  - ``PUT    /mcp/credentials/workflows/{workflow_id}/usages/{usage_id}``    bind one usage
  - ``DELETE /mcp/credentials/workflows/{workflow_id}/usages/{usage_id}``    unbind (``?server_key=``)
  - ``GET    /mcp/credentials/workers/{worker_id}``                 readiness of every workflow of a worker
  - ``PUT    /mcp/credentials/workers/{worker_id}/servers/{server_key}``     bind every usage of a server

Admin surface (``mcp.credential.admin`` — admin floor; cross-tenant, target tenant from the
request like ``routes_mcp_servers``): ``GET /admin/mcp/credentials`` (metadata) and
``POST /admin/mcp/credentials/{credential_id}/revoke`` (with a reason).

The PAT goes in ONCE, through ``api_credentials.put_api_secret`` (inside the writer), and
NO response, log line or audit row carries it or its vault reference. The register/rotate
body is validated by this module, not by FastAPI, so a 422 never echoes the request (the
framework's validation error carries the offending ``input`` — the PAT). A credential or
workflow outside the caller's reach is a 404, never a 403 that would confirm it exists.
"""
from __future__ import annotations

from datetime import datetime
from typing import Any

from fastapi import APIRouter, Body, Depends, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field

from . import _mcp_credentials_view as view
from ._admin_helpers import normalize_tenant_slug_or_problem
from .auth import Principal, require_permission, tenant_of
from .errors import canonical_errors

router = APIRouter(tags=["mcp-credentials"])

_MANAGE = "mcp.credential.manage"
_ADMIN = "mcp.credential.admin"


def _store():
    from .app import get_store
    return get_store()


def _vault():
    from .routes_sessions import _get_vault
    return _get_vault()


def _scope(p: Principal) -> str | None:
    """The tenant predicate of an owner request: the caller's tenant, ``None`` for a
    platform admin (oversight, same posture as ``_workflows_lifecycle_state._load``)."""
    return None if p.is_admin else tenant_of(p)


def _secret_fields(body: dict, *, need_server: bool) -> dict[str, Any]:
    """Validate the PAT-carrying body by hand (see module docstring)."""
    if not isinstance(body, dict):
        raise view.input_problem("body", "Yêu cầu không hợp lệ.")
    secret = body.get("secret")
    if not isinstance(secret, str) or not secret.strip():
        raise view.input_problem("secret", "Thiếu mã truy cập.")
    raw_expiry = body.get("expires_at")
    try:
        expires_at = datetime.fromisoformat(str(raw_expiry).replace("Z", "+00:00"))
    except ValueError as exc:
        raise view.input_problem("expires_at", "Hạn dùng không hợp lệ.") from exc
    out: dict[str, Any] = {"secret": secret, "expires_at": expires_at}
    if need_server:
        server_key = body.get("server_key")
        if not isinstance(server_key, str) or not server_key.strip():
            raise view.input_problem("server_key", "Chọn hệ thống cần kết nối.")
        if body.get("consent_text_version") != view.CONSENT_TEXT_VERSION:
            raise view.input_problem("consent_required",
                                     "Hãy đọc và đồng ý văn bản ủy quyền đang hiển thị.")
        label = body.get("label") or ""
        out.update(server_key=server_key.strip(),
                   label=label if isinstance(label, str) else "")
    return out


def _owned_credential(conn, p: Principal, credential_id: str, tenant_id: str) -> dict:
    from ..runtime.tools.mcp_credentials import CredentialRefused, get_credential

    try:
        row = get_credential(conn, tenant_id=tenant_id, credential_id=credential_id)
    except CredentialRefused as exc:
        raise HTTPException(404, "credential not found") from exc
    if row["owner_sub"] != p.username and not p.is_admin:
        raise HTTPException(404, "credential not found")
    return row


@router.get("/mcp/credentials")
async def list_my_credentials(p: Principal = Depends(require_permission(_MANAGE))) -> dict:
    from ..runtime.tools.mcp_credentials import MAX_CREDENTIAL_DAYS, list_credentials

    tenant_id = tenant_of(p)
    with _store()._conn() as conn:
        rows = list_credentials(conn, tenant_id=tenant_id, owner_sub=p.username)
        servers = view.owner_secret_servers(conn, tenant_id)
    return {"items": [view.credential_out(r) for r in rows],
            "servers": list(servers.values()), "max_days": MAX_CREDENTIAL_DAYS,
            "consent": {"version": view.CONSENT_TEXT_VERSION, "text": view.CONSENT_TEXT}}


@router.post("/mcp/credentials", status_code=201)
@canonical_errors("VALIDATION_ERROR", "PERMISSION_DENIED", "CONFIGURATION_REQUIRED")
async def register_my_credential(
    body: Any = Body(...), p: Principal = Depends(require_permission(_MANAGE)),
) -> dict:
    from ..runtime.tools.mcp_credentials import CredentialRefused, register_credential
    from ..runtime.tools.mcp_credentials_resolve import CredentialUnavailable

    fields = _secret_fields(body, need_server=True)
    tenant_id = tenant_of(p)
    with _store()._conn() as conn:
        try:
            row = register_credential(
                conn, _vault(), tenant_id=tenant_id, owner_sub=p.username,
                server_key=fields["server_key"], secret=fields["secret"],
                expires_at=fields["expires_at"], label=fields["label"],
                consent_text_version=view.CONSENT_TEXT_VERSION, actor=p.username)
        except CredentialRefused as exc:
            raise view.refusal_problem(exc) from exc
        except CredentialUnavailable as exc:
            raise view.unavailable_problem(exc) from exc
    return view.credential_out(row)


@router.put("/mcp/credentials/{credential_id}")
@canonical_errors("VALIDATION_ERROR", "PERMISSION_DENIED", "RESOURCE_CONFLICT")
async def rotate_my_credential(
    credential_id: str, body: Any = Body(...),
    p: Principal = Depends(require_permission(_MANAGE)),
) -> dict:
    from ..runtime.tools.mcp_credentials import CredentialRefused, rotate_credential

    fields = _secret_fields(body, need_server=False)
    tenant_id = tenant_of(p)
    with _store()._conn() as conn:
        _owned_credential(conn, p, credential_id, tenant_id)
        try:
            row = rotate_credential(
                conn, _vault(), tenant_id=tenant_id, credential_id=credential_id,
                secret=fields["secret"], expires_at=fields["expires_at"],
                actor=p.username, is_admin=p.is_admin)
        except CredentialRefused as exc:
            raise view.refusal_problem(exc) from exc
    return view.credential_out(row)


@router.delete("/mcp/credentials/{credential_id}")
@canonical_errors("PERMISSION_DENIED")
async def revoke_my_credential(
    credential_id: str, p: Principal = Depends(require_permission(_MANAGE)),
) -> dict:
    from ..runtime.tools.mcp_credentials import CredentialRefused, revoke_credential

    tenant_id = tenant_of(p)
    store = _store()
    with store._conn() as conn:
        _owned_credential(conn, p, credential_id, tenant_id)
        flows = view.credential_workflows(conn, tenant_id=tenant_id, credential_id=credential_id)
        try:
            unbound = revoke_credential(conn, _vault(), tenant_id=tenant_id,
                                        credential_id=credential_id, actor=p.username,
                                        is_admin=p.is_admin)
        except CredentialRefused as exc:
            raise view.refusal_problem(exc) from exc
    view.resync_after_binding(store, flows)
    return {"status": "revoked", "credential_id": credential_id, "bindings_revoked": unbound}


def _workflow_for(conn, p: Principal, workflow_id: str) -> dict:
    wf = view.workflow_row(conn, tenant_id=_scope(p), workflow_id=workflow_id)
    if wf is None or (wf.get("owner") != p.username and not p.is_admin):
        raise HTTPException(404, "workflow not found")
    return wf


def _bind_candidates(conn, wf: dict, servers: dict) -> list[dict]:
    """The workflow owner's ACTIVE credentials — the only ones a binding may use."""
    from ..runtime.tools.mcp_credentials import list_credentials

    rows = list_credentials(conn, tenant_id=wf["tenant_id"], owner_sub=wf.get("owner"))
    return [view.credential_out(r) for r in rows
            if r["status"] == "active" and r["server_key"] in servers]


@router.get("/mcp/credentials/workflows/{workflow_id}")
async def workflow_credential_readiness(
    workflow_id: str, p: Principal = Depends(require_permission(_MANAGE)),
) -> dict:
    with _store()._conn() as conn:
        wf = _workflow_for(conn, p, workflow_id)
        servers = view.owner_secret_servers(conn, wf["tenant_id"])
        out = view.workflow_readiness(conn, wf, servers=servers, show_ids=True)
        out["candidates"] = _bind_candidates(conn, wf, servers)
    return out


class BindBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    server_key: str = Field(min_length=1, max_length=63)
    credential_id: str = Field(min_length=1, max_length=64)


@router.put("/mcp/credentials/workflows/{workflow_id}/usages/{usage_id}")
@canonical_errors("VALIDATION_ERROR", "PERMISSION_DENIED", "RESOURCE_CONFLICT",
                  "WORKFLOW_NOT_FOUND")
async def bind_usage_credential(
    workflow_id: str, usage_id: str, body: BindBody,
    p: Principal = Depends(require_permission(_MANAGE)),
) -> dict:
    from ..runtime.tools.mcp_credentials import CredentialRefused, bind_credential

    store = _store()
    with store._conn() as conn:
        wf = _workflow_for(conn, p, workflow_id)
        try:
            bind_credential(conn, _vault(), tenant_id=wf["tenant_id"],
                            workflow_id=workflow_id, usage_id=usage_id,
                            server_key=body.server_key, credential_id=body.credential_id,
                            actor=p.username, is_admin=p.is_admin)
        except CredentialRefused as exc:
            raise view.refusal_problem(exc) from exc
    view.resync_after_binding(store, [workflow_id])
    with store._conn() as conn:
        servers = view.owner_secret_servers(conn, wf["tenant_id"])
        return view.workflow_readiness(conn, wf, servers=servers, show_ids=True)


@router.delete("/mcp/credentials/workflows/{workflow_id}/usages/{usage_id}")
@canonical_errors("PERMISSION_DENIED", "WORKFLOW_NOT_FOUND")
async def unbind_usage_credential(
    workflow_id: str, usage_id: str, server_key: str = Query(..., min_length=1),
    p: Principal = Depends(require_permission(_MANAGE)),
) -> dict:
    from ..runtime.tools.mcp_credentials import CredentialRefused, unbind_credential

    store = _store()
    with store._conn() as conn:
        wf = _workflow_for(conn, p, workflow_id)
        try:
            unbind_credential(conn, tenant_id=wf["tenant_id"], workflow_id=workflow_id,
                              usage_id=usage_id, server_key=server_key, actor=p.username,
                              is_admin=p.is_admin)
        except CredentialRefused as exc:
            raise view.refusal_problem(exc) from exc
    view.resync_after_binding(store, [workflow_id])
    with store._conn() as conn:
        servers = view.owner_secret_servers(conn, wf["tenant_id"])
        return view.workflow_readiness(conn, wf, servers=servers, show_ids=True)


def _worker_for(conn, p: Principal, worker_id: str) -> dict:
    wk = view.worker_row(conn, tenant_id=_scope(p), worker_id=worker_id)
    if wk is None or (wk.get("owner_sub") != p.username and not p.is_admin):
        raise HTTPException(404, "worker not found")
    return wk


def _worker_readiness(conn, wk: dict) -> dict[str, Any]:
    servers = view.owner_secret_servers(conn, wk["tenant_id"])
    flows = [view.workflow_readiness(conn, wf, servers=servers, show_ids=True)
             for wf in view.worker_workflows(conn, tenant_id=wk["tenant_id"],
                                             worker_id=wk["worker_id"])]
    flows = [f for f in flows if f["usages"]]
    used = sorted({u["server_key"] for f in flows for u in f["usages"]})
    return {"worker_id": wk["worker_id"], "worker_name": wk.get("display_name"),
            "ready": all(f["ready"] for f in flows), "workflows": flows,
            "servers": [servers[k] for k in used]}


@router.get("/mcp/credentials/workers/{worker_id}")
async def worker_credential_readiness(
    worker_id: str, p: Principal = Depends(require_permission(_MANAGE)),
) -> dict:
    with _store()._conn() as conn:
        return _worker_readiness(conn, _worker_for(conn, p, worker_id))


class BulkBindBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    credential_id: str = Field(min_length=1, max_length=64)


@router.put("/mcp/credentials/workers/{worker_id}/servers/{server_key}")
@canonical_errors("VALIDATION_ERROR", "PERMISSION_DENIED", "RESOURCE_CONFLICT",
                  "WORKFLOW_NOT_FOUND")
async def bind_worker_server_credential(
    worker_id: str, server_key: str, body: BulkBindBody,
    p: Principal = Depends(require_permission(_MANAGE)),
) -> dict:
    """"Gắn credential này cho mọi lượt dùng server X trong worker" — still one binding
    row per usage, all-or-nothing (the writer rolls back on the first refusal)."""
    from ..runtime.tools.mcp_credentials import CredentialRefused, bind_credential_for_server

    store = _store()
    with store._conn() as conn:
        wk = _worker_for(conn, p, worker_id)
        try:
            bound = bind_credential_for_server(
                conn, _vault(), tenant_id=wk["tenant_id"], worker_id=worker_id,
                server_key=server_key, credential_id=body.credential_id,
                actor=p.username, is_admin=p.is_admin)
        except CredentialRefused as exc:
            raise view.refusal_problem(exc) from exc
        if not bound:
            raise view.input_problem(
                "server_key", "Nhân viên số không có bước nào gọi hệ thống này.")
    view.resync_after_binding(store, [b["workflow_id"] for b in bound])
    with store._conn() as conn:
        out = _worker_readiness(conn, wk)
    out["bound"] = len(bound)
    return out


@router.get("/admin/mcp/credentials")
@canonical_errors("VALIDATION_ERROR")
async def admin_list_credentials(
    tenant_id: str = Query(..., description="Target tenant slug (admin is cross-tenant)"),
    _p: Principal = Depends(require_permission(_ADMIN)),
) -> dict:
    from ..runtime.tools.mcp_credentials import list_credentials

    norm = normalize_tenant_slug_or_problem(tenant_id)
    with _store()._conn() as conn:
        rows = list_credentials(conn, tenant_id=norm)
    return {"tenant_id": norm, "items": [view.credential_out(r) for r in rows]}


class AdminRevokeBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    tenant_id: str
    reason: str = Field(min_length=5, max_length=500)


@router.post("/admin/mcp/credentials/{credential_id}/revoke")
@canonical_errors("VALIDATION_ERROR")
async def admin_revoke_credential(
    credential_id: str, body: AdminRevokeBody,
    p: Principal = Depends(require_permission(_ADMIN)),
) -> dict:
    from ..runtime.tools.mcp_credentials import (
        CredentialRefused, get_credential, revoke_credential,
    )

    norm = normalize_tenant_slug_or_problem(body.tenant_id)
    store = _store()
    with store._conn() as conn:
        try:
            get_credential(conn, tenant_id=norm, credential_id=credential_id)
            flows = view.credential_workflows(conn, tenant_id=norm, credential_id=credential_id)
            unbound = revoke_credential(conn, _vault(), tenant_id=norm,
                                        credential_id=credential_id, actor=p.username,
                                        is_admin=True)
        except CredentialRefused as exc:
            if exc.code == "unknown_credential":
                raise HTTPException(404, "credential not found") from exc
            raise view.refusal_problem(exc) from exc
    view.resync_after_binding(store, flows)
    store.audit(event_type="admin.mcp.credential_revoke", actor=p.username,
                payload={"tenant_id": norm, "credential_id": credential_id,
                         "bindings_revoked": unbound, "reason": body.reason})
    return {"status": "revoked", "credential_id": credential_id, "bindings_revoked": unbound}
