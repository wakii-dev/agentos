"""Owner credentials for ``skill_owner_secret`` MCP servers (mcp-enabler T-7, R-6/R-7/R-11).

Owner surface (``mcp.credential.manage`` — self-service; the row-level control is
ownership + tenant, enforced by the writers in ``runtime/tools/mcp_credentials``):

  - ``GET|POST /mcp/credentials`` · ``PUT|DELETE /mcp/credentials/{credential_id}``: list,
    register (consent; ``tenants`` = more tenants, spec cross-tenant-person-pat), replace
    the value, revoke (+ bindings). Replace / revoke act on the whole tenant group
    (``DELETE ?only=true`` = this row alone) — ``_mcp_credentials_group``.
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

HO-shared workers (X1): every owner route takes an optional ``tenant`` (query; ``tenant``
in the register body) naming the tenant of ONE instance of the worker family. Allowed for
``mcp.credential.admin`` and for the owner of that family
(``_acting_tenant.acting_tenant`` → ``mcp_credentials_shared.may_act_in_tenant``); 404 otherwise.
The writers' audit rows then carry ``acting_tenant`` (the caller's home tenant).
"""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Body, Depends, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field

from . import _acting_tenant as x1, _mcp_credentials_group as xt, _mcp_credentials_view as view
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


def _can_admin(p: Principal) -> bool:
    """Cross-tenant oversight: platform admin, or whoever holds ``mcp.credential.admin``."""
    from .authz_evaluator import authorize

    return p.is_admin or authorize(p, _ADMIN).allow


def _tenant(conn, p: Principal, requested: str | None, *, worker_id: str | None = None,
            can_admin: bool | None = None) -> tuple[str, str | None]:
    """``(target tenant, acting_tenant for the audit)`` of an owner request (X1)."""
    home = tenant_of(p)
    admin = _can_admin(p) if can_admin is None else can_admin
    target = x1.acting_tenant(conn, user=p.username, home=home, requested=requested,
                              can_admin=admin, worker_id=worker_id)
    return target, x1.acting_payload(home, target)


_TENANT_Q = Query(None, max_length=63, description="Tenant of an HO-shared worker instance")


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
async def list_my_credentials(
    tenant: str | None = _TENANT_Q, p: Principal = Depends(require_permission(_MANAGE)),
) -> dict:
    from ..runtime.tools.mcp_credentials import MAX_CREDENTIAL_DAYS, list_credentials
    from ..runtime.tools.mcp_credentials_shared import manageable_tenants

    with _store()._conn() as conn:
        tenant_id, _ = _tenant(conn, p, tenant)
        rows = list_credentials(conn, tenant_id=tenant_id, owner_sub=p.username)
        servers = view.registrable_servers(conn, tenant_id)  # one entry per system (R-12)
        tenants = manageable_tenants(conn, owner_sub=p.username, home_tenant=tenant_of(p))
        extras = xt.list_extras(conn, items := [view.credential_out(r) for r in rows])
    return {"tenant_id": tenant_id, "tenants": tenants, "items": items,
            **extras, "servers": list(servers.values()),
            "max_days": MAX_CREDENTIAL_DAYS, "consent": dict(view.OWNER_CONSENT)}


@router.post("/mcp/credentials", status_code=201)
@canonical_errors("VALIDATION_ERROR", "PERMISSION_DENIED", "CONFIGURATION_REQUIRED")
async def register_my_credential(
    body: Any = Body(...), p: Principal = Depends(require_permission(_MANAGE)),
) -> dict:
    from ..runtime.tools.mcp_credentials import CredentialRefused, register_credential
    from ..runtime.tools.mcp_credentials_resolve import CredentialUnavailable

    fields, more = view.secret_fields(body, need_server=True), xt.tenants_field(body)
    with _store()._conn() as conn:
        tenant_id, acting = _tenant(conn, p, fields["tenant"])
        if more is not None:  # one row per ticked tenant (R-1); resume waits in each
            rows = xt.register(conn, _vault(), owner_sub=p.username, home=tenant_id,
                               tenants=more, fields=fields)
            return [await view.registered(r) for r in rows][0]
        try:
            row = register_credential(
                conn, _vault(), tenant_id=tenant_id, owner_sub=p.username,
                server_key=fields["server_key"], secret=fields["secret"],
                expires_at=fields["expires_at"], label=fields["label"],
                consent_text_version=view.check_consent(conn, tenant_id, fields), actor=p.username,
                acting_tenant=acting)
        except CredentialRefused as exc:
            raise view.refusal_problem(exc) from exc
        except CredentialUnavailable as exc:
            raise view.unavailable_problem(exc) from exc
    return await view.registered(row)  # resumes runs waiting for this PAT (R-11)


@router.put("/mcp/credentials/{credential_id}")
@canonical_errors("VALIDATION_ERROR", "PERMISSION_DENIED", "RESOURCE_CONFLICT")
async def rotate_my_credential(
    credential_id: str, body: Any = Body(...), tenant: str | None = _TENANT_Q,
    p: Principal = Depends(require_permission(_MANAGE)),
) -> dict:
    from ..runtime.tools.mcp_credentials import CredentialRefused
    from ..runtime.tools.mcp_credentials_group import rotate_group

    fields = view.secret_fields(body, need_server=False)
    with _store()._conn() as conn:
        tenant_id, acting = _tenant(conn, p, tenant)
        _owned_credential(conn, p, credential_id, tenant_id)
        try:
            row = rotate_group(  # every tenant of the registration (R-2)
                conn, _vault(), tenant_id=tenant_id, credential_id=credential_id,
                secret=fields["secret"], expires_at=fields["expires_at"], actor=p.username,
                home_tenant=tenant_of(p), acting_tenant=acting)
        except CredentialRefused as exc:
            raise view.refusal_problem(exc) from exc
    return await view.registered(row)


@router.delete("/mcp/credentials/{credential_id}")
@canonical_errors("PERMISSION_DENIED")
async def revoke_my_credential(
    credential_id: str, tenant: str | None = _TENANT_Q, only: bool = False,
    p: Principal = Depends(require_permission(_MANAGE)),
) -> dict:
    store = _store()
    with store._conn() as conn:
        tenant_id, acting = _tenant(conn, p, tenant)
        _owned_credential(conn, p, credential_id, tenant_id)
        flows, unbound = xt.revoke(conn, _vault(), tenant_id=tenant_id, only=only,
                                   credential_id=credential_id, actor=p.username,
                                   home=tenant_of(p), is_admin=p.is_admin, acting=acting)
    view.resync_after_binding(store, flows)  # the whole group unless ``only`` (R-2)
    return {"status": "revoked", "credential_id": credential_id, "bindings_revoked": unbound}


def _workflow_for(conn, p: Principal, workflow_id: str,
                  tenant: str | None) -> tuple[dict, str | None]:
    """The workflow + the audit ``acting_tenant``. No ``tenant``: as before (admin
    oversight unscoped, else the caller's tenant). With ``tenant``: that tenant only, and
    the workflow's worker must be an instance of a family the caller owns (X1)."""
    admin = _can_admin(p)
    if tenant is None:
        scope = None if p.is_admin else tenant_of(p)
        wf, acting = view.workflow_row(conn, tenant_id=scope, workflow_id=workflow_id), None
        if wf is not None and wf["tenant_id"] != tenant_of(p):
            acting = tenant_of(p)
    else:
        target = normalize_tenant_slug_or_problem(tenant)
        wf = view.workflow_row(conn, tenant_id=target, workflow_id=workflow_id)
        if wf is None:
            raise HTTPException(404, "workflow not found")
        _, acting = _tenant(conn, p, target, worker_id=wf.get("worker_id"), can_admin=admin)
    if wf is None or (wf.get("owner") != p.username and not admin):
        raise HTTPException(404, "workflow not found")
    return wf, acting


@router.get("/mcp/credentials/workflows/{workflow_id}")
async def workflow_credential_readiness(
    workflow_id: str, tenant: str | None = _TENANT_Q,
    p: Principal = Depends(require_permission(_MANAGE)),
) -> dict:
    with _store()._conn() as conn:
        wf, _ = _workflow_for(conn, p, workflow_id, tenant)
        servers = view.owner_secret_servers(conn, wf["tenant_id"])
        out = view.workflow_readiness(conn, wf, servers=servers, show_ids=True)
        out["tenant_id"] = wf["tenant_id"]
        out["candidates"] = view.bind_candidates(conn, wf, servers, viewer=p)
    return out


class BindBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    server_key: str = Field(min_length=1, max_length=63)
    credential_id: str = Field(min_length=1, max_length=64)


@router.put("/mcp/credentials/workflows/{workflow_id}/usages/{usage_id}")
@canonical_errors("VALIDATION_ERROR", "PERMISSION_DENIED", "RESOURCE_CONFLICT",
                  "WORKFLOW_NOT_FOUND")
async def bind_usage_credential(
    workflow_id: str, usage_id: str, body: BindBody, tenant: str | None = _TENANT_Q,
    p: Principal = Depends(require_permission(_MANAGE)),
) -> dict:
    from ..runtime.tools.mcp_credentials import CredentialRefused, bind_credential

    store = _store()
    with store._conn() as conn:
        wf, acting = _workflow_for(conn, p, workflow_id, tenant)
        try:
            bind_credential(conn, _vault(), tenant_id=wf["tenant_id"],
                            workflow_id=workflow_id, usage_id=usage_id,
                            server_key=body.server_key, credential_id=body.credential_id,
                            actor=p.username, is_admin=p.is_admin, acting_tenant=acting)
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
    tenant: str | None = _TENANT_Q, p: Principal = Depends(require_permission(_MANAGE)),
) -> dict:
    from ..runtime.tools.mcp_credentials import CredentialRefused, unbind_credential

    store = _store()
    with store._conn() as conn:
        wf, acting = _workflow_for(conn, p, workflow_id, tenant)
        try:
            unbind_credential(conn, tenant_id=wf["tenant_id"], workflow_id=workflow_id,
                              usage_id=usage_id, server_key=server_key, actor=p.username,
                              is_admin=p.is_admin, acting_tenant=acting)
        except CredentialRefused as exc:
            raise view.refusal_problem(exc) from exc
    view.resync_after_binding(store, [workflow_id])
    with store._conn() as conn:
        servers = view.owner_secret_servers(conn, wf["tenant_id"])
        return view.workflow_readiness(conn, wf, servers=servers, show_ids=True)


def _worker_for(conn, p: Principal, worker_id: str,
                tenant: str | None) -> tuple[dict, str | None]:
    """Same rule as :func:`_workflow_for`, for the worker row itself."""
    admin = _can_admin(p)
    if tenant is None:
        scope = None if p.is_admin else tenant_of(p)
        wk, acting = view.worker_row(conn, tenant_id=scope, worker_id=worker_id), None
        if wk is not None and wk["tenant_id"] != tenant_of(p):
            acting = tenant_of(p)
    else:
        target, acting = _tenant(conn, p, tenant, worker_id=worker_id, can_admin=admin)
        wk = view.worker_row(conn, tenant_id=target, worker_id=worker_id)
    if wk is None or (wk.get("owner_sub") != p.username and not admin):
        raise HTTPException(404, "worker not found")
    wk["_admin"] = admin
    return wk, acting


def _worker_readiness(conn, wk: dict, user: str) -> dict[str, Any]:
    from ..runtime.tools.mcp_credentials_shared import family_instances

    servers = view.owner_secret_servers(conn, wk["tenant_id"])
    flows = [view.workflow_readiness(conn, wf, servers=servers, show_ids=True)
             for wf in view.worker_workflows(conn, tenant_id=wk["tenant_id"],
                                             worker_id=wk["worker_id"])]
    flows = [f for f in flows if f["usages"]]
    used = sorted({u["server_key"] for f in flows for u in f["usages"]})
    instances = family_instances(conn, tenant_id=wk["tenant_id"], worker_id=wk["worker_id"],
                                 owner_sub=None if wk.get("_admin") else user)
    return {"worker_id": wk["worker_id"], "worker_name": wk.get("display_name"),
            "tenant_id": wk["tenant_id"], "instances": instances,
            "ready": all(f["ready"] for f in flows), "workflows": flows,
            "servers": [servers[k] for k in used]}


@router.get("/mcp/credentials/workers/{worker_id}")
async def worker_credential_readiness(
    worker_id: str, tenant: str | None = _TENANT_Q,
    p: Principal = Depends(require_permission(_MANAGE)),
) -> dict:
    with _store()._conn() as conn:
        return _worker_readiness(conn, _worker_for(conn, p, worker_id, tenant)[0], p.username)


class BulkBindBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    credential_id: str = Field(min_length=1, max_length=64)


@router.put("/mcp/credentials/workers/{worker_id}/servers/{server_key}")
@canonical_errors("VALIDATION_ERROR", "PERMISSION_DENIED", "RESOURCE_CONFLICT",
                  "WORKFLOW_NOT_FOUND")
async def bind_worker_server_credential(
    worker_id: str, server_key: str, body: BulkBindBody, tenant: str | None = _TENANT_Q,
    p: Principal = Depends(require_permission(_MANAGE)),
) -> dict:
    """"Gắn credential này cho mọi lượt dùng server X trong worker" — still one binding
    row per usage, all-or-nothing (the writer rolls back on the first refusal)."""
    from ..runtime.tools.mcp_credentials import CredentialRefused, bind_credential_for_server

    store = _store()
    with store._conn() as conn:
        wk, acting = _worker_for(conn, p, worker_id, tenant)
        try:
            bound = bind_credential_for_server(
                conn, _vault(), tenant_id=wk["tenant_id"], worker_id=worker_id,
                server_key=server_key, credential_id=body.credential_id,
                actor=p.username, is_admin=p.is_admin, acting_tenant=acting)
        except CredentialRefused as exc:
            raise view.refusal_problem(exc) from exc
        if not bound:
            raise view.input_problem(
                "server_key", "Nhân viên số không có bước nào gọi hệ thống này.")
    view.resync_after_binding(store, [b["workflow_id"] for b in bound])
    with store._conn() as conn:
        out = _worker_readiness(conn, wk, p.username)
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
