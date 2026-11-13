"""``/session-remediations/*`` — load and apply a session repair descriptor.

Harness component: **Governance**.

Two routes, both auth-default-deny (coarse ``sessions.manage``) plus the fine-grained
owner/tenant gate the service enforces against the snapshot's OWN immutable
``tenant_id``/``owner_subject`` — never against the caller's bindings, the Host header or a
UI hint:

* ``GET  /session-remediations/{remediation_id}``       → ``200 {ok:true,data:SessionRemediation}``
* ``POST /session-remediations/{remediation_id}/apply`` → ``200 {ok:true,data:{remediation_id,
  state:"applied",destination_session_key,updated:{recordings,workflow_bindings,
  worker_bindings},return_to}}``

The CTA transports ONLY the opaque id. ``action``, ``return_to``, the owner and the target
set are read from the server snapshot, so a caller cannot smuggle a target list, choose an
action or redirect the browser off-origin. The request body is ``extra="forbid"``, so an
attempt to pass any of them is a ``422 VALIDATION_ERROR``.
"""
from __future__ import annotations

import logging

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, ConfigDict, ValidationError

from .auth import Principal, require_permission
from .errors import canonical_errors, workflow_problem

logger = logging.getLogger("agentos.api.routes_session_remediations")

router = APIRouter(tags=["sessions"])


class RemediationApplyRequest(BaseModel):
    """The ONLY accepted body. Everything else about the repair is server state."""

    model_config = ConfigDict(extra="forbid")

    destination_session_key: str


async def _parse_apply_body(request: Request, remediation_id: str) -> RemediationApplyRequest:
    """Validate the body OURSELVES so a malformed one is the canonical
    ``422 VALIDATION_ERROR`` instead of the app-wide legacy ``{"detail": [...]}``.

    The frozen error matrix requires the ``code`` for this case (the typed UI switches on
    it), and FastAPI's ``RequestValidationError`` handler is app-wide legacy shape.
    """
    try:
        raw = await request.json()
    except (ValueError, UnicodeDecodeError) as exc:
        raise _invalid_body(remediation_id, "body is not valid JSON") from exc
    if not isinstance(raw, dict):
        raise _invalid_body(remediation_id, "body must be a JSON object")
    try:
        return RemediationApplyRequest.model_validate(raw)
    except ValidationError as exc:
        raise _invalid_body(remediation_id, str(exc.errors())) from exc


def _invalid_body(remediation_id: str, reason: str):
    logger.info("remediation %s apply body rejected: %s", remediation_id, reason)
    return workflow_problem(
        "VALIDATION_ERROR",
        detail="Yêu cầu áp dụng khôi phục phiên chưa hợp lệ.",
        detail_en="The session repair request body is invalid.",
        resolution="Chỉ gửi trường destination_session_key với khoá phiên đăng nhập mới.",
        resolution_en="Send only destination_session_key with the new login session key.",
        scope="session", phase="remediation", resource_id=remediation_id,
        field="destination_session_key",
    )


def _get_store():
    from .app import get_store
    return get_store()


def _get_vault():
    # ONE vault singleton for the whole process — resolved through the session route
    # owner so this module never constructs a second one.
    from .routes_sessions import _get_vault as resolve_vault
    return resolve_vault()


@router.get("/session-remediations/{remediation_id}")
@canonical_errors("REMEDIATION_NOT_FOUND", "REMEDIATION_FORBIDDEN", "REMEDIATION_STALE")
async def get_session_remediation(
    remediation_id: str,
    p: Principal = Depends(require_permission("sessions.manage")),
) -> dict:
    """The owner-authorized snapshot: ``200 {ok:true,data:SessionRemediation}``.

    Unknown and cross-tenant ids answer the same ``404 REMEDIATION_NOT_FOUND``; a
    same-tenant non-owner gets ``403 REMEDIATION_FORBIDDEN``. Reading is side-effect free:
    TTL no longer gates a repair (spec session-rebind-ttl-decouple), so a pending
    descriptor is returned as-is regardless of age — the state the caller sees is the state
    the apply will enforce.
    """
    from ._session_remediation_apply import load_authorized
    from .auth import tenant_of

    tenant_id = tenant_of(p)
    store = _get_store()
    with store._conn() as conn:
        descriptor, _applied_at, _destination = load_authorized(
            conn, remediation_id, tenant_id=tenant_id, principal=p
        )
    return {"ok": True, "data": descriptor.wire()}


@router.post("/session-remediations/{remediation_id}/apply")
@canonical_errors(
    "VALIDATION_ERROR", "REMEDIATION_NOT_FOUND", "REMEDIATION_FORBIDDEN",
    "REMEDIATION_EXPIRED", "REMEDIATION_ALREADY_APPLIED", "REMEDIATION_STALE",
    "REMEDIATION_CONTEXT_MISSING", "REMEDIATION_APPLY_FAILED", "SOURCE_SYSTEM_MISMATCH",
    "SESSION_NOT_READY",
)
async def apply_session_remediation(
    remediation_id: str,
    request: Request,
    p: Principal = Depends(require_permission("sessions.manage")),
) -> dict:
    """Re-point every snapshot target onto a live destination session, once.

    Body: ``{"destination_session_key": "<key>"}`` — nothing else is accepted. See
    ``_session_remediation_apply`` for the ordered proof and the frozen error matrix.
    """
    from ._session_remediation_apply import apply_remediation

    body = await _parse_apply_body(request, remediation_id)
    data = await apply_remediation(
        remediation_id=remediation_id,
        destination_session_key=body.destination_session_key,
        principal=p,
        vault=_get_vault(),
        store=_get_store(),
    )
    return {"ok": True, "data": data}
