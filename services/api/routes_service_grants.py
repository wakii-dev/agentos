"""Service-identity licensing API (v3-teach-byot O-6) — grant · revoke · review.

Harness component (rules.md §0): **Governance**. BYOT is the default: a tool call runs
on the requesting person's own token. These endpoints are how an administrator licenses
the single exception — ONE digital worker may call ONE **read** tool under the
platform's service identity, with a named accountable human and an expiry.

  - ``GET    /workers/{worker_id}/service-grants``  — review (live, or all with history)
  - ``POST   /workers/{worker_id}/service-grants``  — issue / re-issue a licence
  - ``DELETE /service-grants/{grant_id}``           — revoke (soft-delete, attributed)

Gated on the admin-class permission ``workers.admin`` (code default
``platform.admin``, with ``platform.admin`` an un-removable floor —
``permissions.PERMISSIONS``). Deny-by-default: there is no unauthenticated or
role-inherited path to issuing a service identity.

What this file deliberately does NOT contain: the rules. Validation (read-only,
accountability, the expiry ceiling), the re-grant/revoke semantics and the run-time
gate all live in :mod:`services.runtime.tools.service_grants`, so the API, the seed
path and the hub share ONE implementation and cannot drift. A write-effect grant is
refused here, by that module, AND by a table CHECK constraint.
"""
from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field

from services.runtime.tools.service_grants import (
    ANY_TOOL,
    MAX_GRANT_DAYS,
    ServiceGrantInvalid,
    grant_service_identity,
    list_service_grants,
    revoke_service_identity,
)

from .auth import Principal, require_permission
from .errors import canonical_errors, workflow_problem

logger = logging.getLogger("agentos.api.routes_service_grants")

router = APIRouter(tags=["service-grants"])

#: Default licence lifetime when the caller does not pick one. Short on purpose: a
#: renewal is one request, while a long default is how an exception becomes permanent.
DEFAULT_GRANT_DAYS = 30


def _get_store():
    from .app import get_store
    return get_store()


#: ``code → (detail_vi, detail_en, resolution_vi, resolution_en)`` — one table, one
#: raiser, the same canonical problem shape as the sibling ``routes_worker_members``.
_ERRORS: dict[str, tuple[str, str, str, str]] = {
    "TENANT_REQUIRED": (
        "Tài khoản không gắn với đơn vị nào nên không thể cấp phép.",
        "Your account is not attached to a tenant, so it cannot issue licences.",
        "Liên hệ quản trị để gắn tài khoản với một đơn vị.",
        "Ask an administrator to attach your account to a tenant."),
    "GRANT_NOT_ALLOWED": (
        "Không cấp phép được: {msg}", "The licence cannot be issued: {msg}",
        "Chỉ cấp phép công cụ ĐỌC, có người chịu trách nhiệm và hạn dùng hợp lệ.",
        "Only read tools can be licensed, with an accountable person and a valid expiry."),
}


def _fail(code: str, *, worker_id: str | None = None, msg: str = ""):
    d_vi, d_en, r_vi, r_en = _ERRORS[code]
    return workflow_problem(
        code, detail=d_vi.format(msg=msg), detail_en=d_en.format(msg=msg),
        resolution=r_vi, resolution_en=r_en,
        scope="service_grant", phase="service_identity",
        phase_label="Cấp phép định danh dịch vụ",
        phase_label_en="Service-identity licensing",
        resource_id=worker_id)


def _tenant(p: Principal) -> str:
    """The licence's tenant — taken from the verified identity, never from the body.

    A grant is tenant-scoped data; letting a caller name the tenant would let an admin
    of one chain license a worker in another.
    """
    tenant = (getattr(p, "tenant_id", None) or "").strip()
    if not tenant:
        raise _fail("TENANT_REQUIRED")
    return tenant


class GrantBody(BaseModel):
    server_key: str
    #: The read tool being licensed, or ``"*"`` for every read tool of that server.
    tool_name: str = ANY_TOOL
    #: The human answerable for what this service identity does.
    accountable_sub: str
    expires_in_days: int = Field(default=DEFAULT_GRANT_DAYS, ge=1, le=MAX_GRANT_DAYS)
    reason: str = ""


@router.get("/workers/{worker_id}/service-grants")
@canonical_errors("TENANT_REQUIRED")
async def list_grants(
    worker_id: str, include_revoked: bool = False,
    p: Principal = Depends(require_permission("workers.admin")),
) -> dict:
    """Licences held by this digital worker. ``is_live`` is computed by the database
    (``revoked_at IS NULL AND expires_at > NOW()``), so a lapsed licence reads as
    not-live without anyone having to sweep it."""
    grants = list_service_grants(
        _get_store(), tenant_id=_tenant(p), worker_id=worker_id,
        include_revoked=include_revoked)
    return {"worker_id": worker_id, "grants": grants, "count": len(grants)}


@router.post("/workers/{worker_id}/service-grants")
@canonical_errors("TENANT_REQUIRED", "GRANT_NOT_ALLOWED")
async def create_grant(
    worker_id: str, body: GrantBody,
    p: Principal = Depends(require_permission("workers.admin")),
) -> dict:
    """Issue (or re-issue) a service-identity licence for ONE read tool.

    Fail-loud on anything ungrantable (a write tool, a missing accountable human, an
    expiry beyond the ceiling): 422 with the reason, never a silently narrowed grant.
    Re-issuing the same (worker, server, tool) revokes the previous row first, so
    "which licence is live" has exactly one answer and the history is kept.
    """
    tenant_id = _tenant(p)
    expires_at = (datetime.now(timezone.utc)
                  + timedelta(days=int(body.expires_in_days)))
    try:
        grant_id = grant_service_identity(
            _get_store(), tenant_id=tenant_id, worker_id=worker_id,
            server_key=body.server_key.strip(), tool_name=body.tool_name.strip(),
            accountable_sub=body.accountable_sub.strip(), granted_by=p.username,
            expires_at=expires_at, reason=body.reason.strip())
    except ServiceGrantInvalid as exc:
        raise _fail("GRANT_NOT_ALLOWED", worker_id=worker_id, msg=str(exc)) from exc
    _get_store().audit(
        actor=p.username, event_type="service_grant.issued", tenant_id=tenant_id,
        payload={"grant_id": grant_id, "worker_id": worker_id,
                 "server_key": body.server_key, "tool_name": body.tool_name,
                 "accountable_sub": body.accountable_sub,
                 "expires_at": expires_at.isoformat(), "reason": body.reason})
    return {"ok": True, "grant_id": grant_id, "worker_id": worker_id,
            "expires_at": expires_at.isoformat()}


@router.delete("/service-grants/{grant_id}")
@canonical_errors("TENANT_REQUIRED")
async def revoke_grant(
    grant_id: str, p: Principal = Depends(require_permission("workers.admin")),
) -> dict:
    """Revoke a licence (soft-delete + who revoked it).

    Idempotent: revoking an already-revoked or unknown licence answers
    ``revoked: false`` rather than 404 — the post-condition the caller wanted ("this
    worker may no longer use the service identity") holds either way, and the run-time
    gate reads only live rows.
    """
    tenant_id = _tenant(p)
    revoked = revoke_service_identity(
        _get_store(), tenant_id=tenant_id, grant_id=grant_id, revoked_by=p.username)
    if revoked:
        _get_store().audit(
            actor=p.username, event_type="service_grant.revoked",
            tenant_id=tenant_id, payload={"grant_id": grant_id})
    return {"ok": True, "grant_id": grant_id, "revoked": revoked}


__all__ = ["DEFAULT_GRANT_DAYS", "router"]
