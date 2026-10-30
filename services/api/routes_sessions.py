"""Sessions management — core ``/sessions/*`` lifecycle routes.

Owner module for the session lifecycle: start, capture, list, get, revoke. It also
owns the shared accessors every sibling session module resolves through
(``_get_store`` / ``_get_vault`` / ``_vault_tenant`` / ``_ws_authenticate``), so the
vault singleton stays process-wide and the WS gate keeps reading this module's
``DEV_AUTH``.

Split siblings (MR394 package 2A.1 — code-health 400-LOC route guardrail; no
semantic change, identical paths/dependencies/envelopes):
  • ``routes_sessions_probe``    — POST /sessions/{id}/probe
  • ``routes_sessions_bindings`` — transfer-ownership · service-authorize (POST+DELETE)
                                   · bind-worker · PATCH rename · inherit-from
  • ``routes_sessions_ws``       — WS /sessions/{id}/browser
  • ``_sessions_helpers``        — TTL / bound-workflow / default-name helpers
  • ``routes_tasks`` · ``routes_portal_catalog`` — earlier splits (human tasks, portals)

Re-exports below keep the historical import surface stable — other modules and tests
import ``_jwt_ttl_seconds``, ``_default_session_name``, ``_bound_workflows`` and
``_session_ttl_seconds`` from THIS module.
"""
from __future__ import annotations

import json
import logging
import math
import time
from datetime import datetime
from typing import Any
from uuid import uuid4
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from .auth import Principal, require_permission
from .config import DEV_AUTH
from .errors import workflow_problem
from ..runtime.session_identity import (
    InvalidSessionPolicy,
    SessionLane,
    persist_session_identity,
    resolve_inherited_identity,
    resolve_session_identity,
)
from ._sessions_helpers import (  # noqa: F401 — stable public import surface
    _bound_workflows,
    _captured_session_payload,
    _default_session_name,
    _iso_now,
    _jwt_ttl_seconds,
    _session_ttl_seconds,
)
from ._sessions_owner import resolve_owned_session_meta

logger = logging.getLogger("agentos.api.routes_sessions")

router = APIRouter(tags=["sessions"])


def _resolve_identity(vault, **kwargs):
    """Resolve a session probe identity, mapping a rejected policy write to 422.

    ONE mapper for every creation lane in this module, so an empty/invalid success
    pattern can never be persisted and can never surface as an untyped 500.
    """
    try:
        return resolve_session_identity(vault, **kwargs)
    except InvalidSessionPolicy as exc:
        raise workflow_problem(
            "VALIDATION_ERROR",
            detail=f"Mẫu nhận diện đăng nhập thành công không hợp lệ: {exc}",
            detail_en=f"The login success pattern is invalid: {exc}",
            resolution="Nhập biểu thức chính quy hợp lệ hoặc bỏ trống để dùng cấu hình cổng.",
            resolution_en=(
                "Provide a valid regular expression, or leave it empty to use the "
                "portal catalog entry."
            ),
            scope="session",
        ) from exc

# role-parameterization P1: the WS gate authorizes via the ONE dual-read
# evaluator (authorize(principal, "sessions.manage") at the call site) — same
# set as the HTTP endpoints, no second hardcoded tuple to drift.


def _get_store():
    from .app import get_store
    return get_store()


_vault_instance = None


def _get_vault():
    global _vault_instance
    if _vault_instance is None:
        from ..runtime.session_vault import SessionVault
        _vault_instance = SessionVault()
    return _vault_instance


def _vault_tenant(p: Principal) -> str:
    from .auth import tenant_of
    return tenant_of(p)


def _ws_authenticate(token: str | None, allowed_roles: tuple[str, ...] | None = None) -> Principal:
    if not token:
        raise HTTPException(401, "missing token")
    import jwt as pyjwt
    from .auth import _decode_dev, _decode_keycloak, principal_from_claims
    try:
        claims = _decode_dev(token) if DEV_AUTH else _decode_keycloak(token)
    except pyjwt.PyJWTError:
        raise HTTPException(401, "invalid token")
    # ONE canonical claims→Principal mapping shared with HTTP current_principal —
    # so HTTP and WS authorize identically (shared-realm client roles + tenant).
    principal = principal_from_claims(claims)
    if allowed_roles and not principal.has_any(list(allowed_roles)):
        raise PermissionError("forbidden")
    return principal


# ── Models ───────────────────────────────────────────────────────────────────

class SessionStartRequest(BaseModel):
    name: str | None = None
    source_system: str
    target_url: str | None = None
    success_pattern: str | None = None
    entity: str | None = None


class SessionCaptureRequest(BaseModel):
    cookies: Any


# ── Session Endpoints ────────────────────────────────────────────────────────

@router.post("/sessions/start")
async def session_start(
    req: SessionStartRequest,
    p: Principal = Depends(require_permission("sessions.manage")),
) -> dict:
    vault = _get_vault()
    session_id = f"sess_{uuid4().hex[:12]}"
    tid = _vault_tenant(p)
    # MR394 package 2B operation 4: every NEW start/capture lane must leave a row that
    # can name its own owner AND its portal — those two columns are the authority the
    # revoke snapshot is written from. ``actor`` is the authenticated principal (never
    # blank); ``source_system`` is client-declared, so a whitespace-only value is
    # rejected here instead of minting a row that is born in the legacy
    # ``REMEDIATION_CONTEXT_MISSING`` state.
    # TD-0078: normalize (strip + lowercase) to the SAME canonical slug the catalog stores,
    # so a mixed-case ``source_system`` resolves the catalog row (target/success_pattern)
    # instead of silently missing it and degrading the session to unknown/UNPROBEABLE.
    from ..runtime.session_vault_catalog import normalize_source_system
    source_system = normalize_source_system(req.source_system)
    if not source_system:
        raise workflow_problem(
            "VALIDATION_ERROR",
            detail="Thiếu cổng (source_system) cho phiên đăng nhập.",
            detail_en="The login session is missing its portal (source_system).",
            resolution="Chọn một cổng trong danh mục rồi tạo lại phiên.",
            resolution_en="Pick a portal from the catalog, then create the session again.",
            scope="session", field="source_system",
        )
    portal_row = vault.get_portal(source_system, tenant_id=tid)
    # MR394 package 2B: the SERVER resolves the probe identity (source system, target,
    # validated non-empty success pattern + its provenance) BEFORE the row is created, so
    # an explicitly supplied blank/uncompilable pattern is rejected with 422 and leaves no
    # half-identified session behind. The typed probe then never infers a policy or
    # trusts an FE hint.
    identity = _resolve_identity(
        vault,
        lane=SessionLane.START,
        tenant_id=tid,
        source_system=source_system,
        target_url=req.target_url,
        success_pattern=req.success_pattern,
        catalog_row=portal_row,
    )
    vault.put(session_id, b"", actor=p.username, source_system=source_system, tenant_id=tid)
    meta = vault._read_meta(session_id) or {}
    # Resolve portal display name for a meaningful auto-name (R-01/T2).
    portal_display_name = (portal_row or {}).get("display_name") or None
    _user_named = bool(req.name and req.name.strip())
    meta["name"] = (req.name.strip() if _user_named
                    else _default_session_name(source_system, req.entity,
                                              portal_display_name=portal_display_name))
    # session-name-continuity R-01: stamp name provenance so re-login can decide whether
    # to carry this name forward — 'user' when the user supplied it, else 'auto'.
    meta["name_source"] = "user" if _user_named else "auto"
    meta["status"] = "active"
    if req.entity:
        meta["entity"] = req.entity
    persist_session_identity(vault, session_id, identity, tenant_id=tid, base_meta=meta)
    # No credential in the URL (TD-0148): the client mints ``POST …/browser-ticket``.
    browser_ws_url = f"ws://localhost:8000/api/sessions/{session_id}/browser"
    return {"session_id": session_id, "name": meta["name"], "entity": req.entity,
            "target_url": req.target_url or source_system, "browser_ws_url": browser_ws_url}


@router.post("/sessions/{session_id}/capture")
async def session_capture(
    session_id: str, req: SessionCaptureRequest,
    p: Principal = Depends(require_permission("sessions.manage")),
) -> dict:
    vault = _get_vault()
    tid = _vault_tenant(p)
    # O-4 (board finding B-1, red on HEAD): a capture OVERWRITES the stored credential
    # blob, so it is owner-or-admin like every sibling write — same shared gate, same
    # 404-before-403 ordering, hence a non-owner cannot read the refusal codes below as an
    # oracle for someone else's session state.
    meta = resolve_owned_session_meta(vault, session_id, p, tid)
    if meta.get("revoked"):
        raise workflow_problem(
            "RESOURCE_CONFLICT",
            detail="Phiên đăng nhập đã bị thu hồi.",
            detail_en="The login session has already been revoked.",
            resolution="Tạo phiên đăng nhập mới rồi thử lại.",
            resolution_en="Create a new login session and try again.",
            scope="session", resource_id=session_id,
        )
    # #1615: only a body every session reader can decode is stored (else 422, fail loud).
    cookies = _captured_session_payload(req.cookies, session_id)
    blob = json.dumps(cookies).encode()
    # R-09/Q4: derive the session TTL from the captured token's real exp so the
    # pre-flight liveness check reflects when the portal session actually dies.
    ttl_seconds = _jwt_ttl_seconds(cookies)
    vault.put(session_id, blob, actor=meta.get("actor"), source_system=meta.get("source_system"),
              tenant_id=tid, ttl_seconds=ttl_seconds)
    new_meta = vault._read_meta(session_id, tenant_id=tid) or {}
    # Preserve name + its provenance (session-name-continuity R-01) across capture —
    # a capture must never demote a user/inherited name back to 'auto'.
    for k in ("name", "entity", "target_url", "success_pattern", "name_source"):
        if meta.get(k):
            new_meta[k] = meta[k]
    # MR394 package 2B: a capture re-resolves the probe identity from the persisted
    # source system — a valid stored pattern is kept, a missing/invalid one is repaired
    # from the portal catalog, and the target's provenance is preserved.
    identity = resolve_inherited_identity(
        vault, new_meta, tenant_id=tid, lane=SessionLane.CAPTURE
    )
    persist_session_identity(
        vault, session_id, identity, tenant_id=tid, base_meta=new_meta, status="captured"
    )
    # O-4: the audit names the CALLER (``p.username``), never the row's owner, so an admin
    # capture on somebody's behalf stays reconstructable; ``session.captured`` is the event
    # the portal's audit view already labels (ui-v2/src/lib/auditApi.ts), unemitted till now.
    # Best-effort for the same reason as the resume hook below — the login succeeded and the
    # blob is stored, so raising would discard it (convention: workers/ho_access audit).
    try:
        _get_store().audit(actor=p.username, event_type="session.captured",
                           payload={"session_id": session_id, "session_owner": meta.get("actor")},
                           tenant_id=tid)
    except Exception as exc:  # noqa: BLE001 — audit must not undo a successful capture
        logger.warning("sessions: capture audit write failed (%s)", exc)
    resumed = await _resume_shifts_awaiting_login(
        tenant_id=tid, actor=p.username,
        source_system=meta.get("source_system") or "", session_key=session_id,
        session_owner=meta.get("actor"),
    )
    return {"status": "captured", "session_id": session_id, "resumed_runs": resumed}


async def _resume_shifts_awaiting_login(
    *, tenant_id: str, actor: str, source_system: str, session_key: str,
    session_owner: str | None = None,
) -> list[str]:
    """O-5: a capture is "đăng nhập xong" — un-park the shifts waiting for THIS
    person on THIS portal. ``actor`` is the AUTHENTICATED caller, never the session row's
    ``actor``: after O-4 the two still differ when an ADMIN captures on someone's behalf,
    and resuming the OWNER's parked shifts off an admin's login is the unsafe reading (see
    that module's docstring). Logic lives in ``routes_sessions_resume`` (§6.2); never fatal."""
    from .routes_sessions_resume import resume_shifts_awaiting_login
    return await resume_shifts_awaiting_login(
        _get_store(), tenant_id=tenant_id, actor=actor,
        source_system=source_system, session_key=session_key, session_owner=session_owner)


@router.get("/sessions")
async def list_sessions(
    include_revoked: bool = False,
    p: Principal = Depends(require_permission("sessions.manage")),
) -> list[dict]:
    vault = _get_vault()
    _tz = ZoneInfo("Asia/Ho_Chi_Minh")
    tid = _vault_tenant(p)
    # R-01: human callers see only their OWN sessions; admin (platform.admin) sees ALL —
    # across EVERY tenant (test/debug). vault.list_sessions: tenant_id=None → all tenants,
    # is_admin=True → bypass the per-owner (actor) filter.
    sessions = vault.list_sessions(tenant_id=(None if p.is_admin else tid),
                                   actor=p.username, is_admin=p.is_admin)
    # Revoked sessions stay in the vault for audit (vault.revoke is a soft-delete),
    # but the studio's session list shows ACTIVE inventory by default — after a
    # revoke click, the row should disappear, not linger. Audit trail still lives
    # in audit_events. Pass ?include_revoked=true to see the full history.
    if not include_revoked:
        sessions = [s for s in sessions if not s.get("revoked")]
    now = time.time()
    for s in sessions:
        exp = s.get("expires_at")
        s["ttl_remaining"] = max(0, int(exp - now)) if exp else None
        # TD-0016: emit expires_in_days computed from the EPOCH here (canonical UTC
        # math, ceil to match the FE's prior computeDaysUntil semantics). Previously
        # the FE fell back to parsing the tz-less "%Y-%m-%d %H:%M" display string below
        # with new Date() → interpreted in the BROWSER's tz, drifting ±1 day off
        # Asia/Ho_Chi_Minh (UTC+7). Providing the day-count server-side removes the
        # ambiguity; the FE consumes this field directly.
        s["expires_in_days"] = math.ceil((exp - now) / 86400.0) if exp else None
        s["status"] = "revoked" if s.get("revoked") else ("expired" if (exp and now > exp) else s.get("status", "active"))
        # Bug 2.2: a captured session with NO known expiry is "unknown" liveness, NOT
        # implicitly alive — surface it so the picker can warn (the login-probe is the
        # definitive check). Layer 1 sets expires_at from the cookie when possible, so
        # this flags only truly expiry-less captures.
        s["expiry_unknown"] = bool(not exp and not s.get("revoked") and s["status"] != "expired")
        if s.get("created_at"):
            s["created_at"] = datetime.fromtimestamp(s["created_at"], tz=_tz).strftime("%Y-%m-%d %H:%M")
        if exp:
            s["expires_at"] = datetime.fromtimestamp(exp, tz=_tz).strftime("%Y-%m-%d %H:%M")
        # R-10: surface bound workers so the UI can show session reuse.
        skey = s.get("key") or s.get("session_id")
        if skey:
            s["bound_workers"] = vault.bound_workers(skey)
            # T6/R-05: workflow-level binding display (published scope, tenant-scoped).
            s["bound_workflows"] = _bound_workflows(_get_store(), skey, tid)
            s["bound_workflow_count"] = len(s["bound_workflows"])
    return sessions


@router.get("/sessions/{session_id}")
async def get_session(
    session_id: str,
    p: Principal = Depends(require_permission("sessions.manage")),
) -> dict:
    vault = _get_vault()
    tid = _vault_tenant(p)
    # Owner-gate parity (session-name-continuity R-04): GET /sessions/{id} was the ONE
    # session route resolving meta tenant-scoped WITHOUT the owner check every other
    # session endpoint enforces. The R-04 resolver made this route the first FE caller for
    # ARBITRARY outcome keys, so a tenant peer's session NAME could leak — undoing the
    # MR394 2B redaction. A non-owned key now falls back to the bare key at the resolver
    # (exactly the redaction intent); the owner's OWN revoked session still resolves (KB2).
    meta = resolve_owned_session_meta(vault, session_id, p, tid)
    now = time.time()
    exp = meta.get("expires_at")
    # ``_read_meta`` yields ``expires_at`` as a Decimal (Postgres ``extract(epoch ...)``),
    # so the TTL/expiry arithmetic below would raise ``Decimal - float``. ``list_sessions``
    # already coerces to float; do the same here. This path is now hit by the R-04 targeted
    # name-resolve (``useSessionNameResolver`` fetches GET /sessions/{id} for a key not in
    # the list cache — e.g. a REVOKED session WITH an expiry), which previously never
    # reached this route and so never tripped the bug.
    if exp is not None:
        exp = float(exp)
        meta["expires_at"] = exp
    meta["key"] = session_id
    meta["ttl_remaining"] = max(0, int(exp - now)) if exp else None
    meta["status"] = "revoked" if meta.get("revoked") else ("expired" if (exp and now > exp) else meta.get("status", "active"))
    # R-10: surface which workers this session is bound to (runtime reuse).
    meta["bound_workers"] = vault.bound_workers(session_id)
    # T6/R-05: workflow-level binding display (published scope, tenant-scoped).
    meta["bound_workflows"] = _bound_workflows(_get_store(), session_id, tid)
    meta["bound_workflow_count"] = len(meta["bound_workflows"])
    # Session-name provenance drives backend supersede decisions only; it is not part
    # of the public SessionRow contract (R-05).
    meta.pop("name_source", None)
    return meta


@router.post("/sessions/{session_id}/revoke")
async def revoke_session(
    session_id: str,
    p: Principal = Depends(require_permission("sessions.manage")),
) -> dict:
    """Revoke a session and (when it still owns bindings) capture the repair snapshot.

    MR394 package 2B operation 4: coarse ``sessions.manage`` PLUS source-owner-or-admin
    inside the SAME transaction that writes the immutable pending descriptor, marks the
    session revoked and removes the bindings. Frozen envelope:
    ``200 {ok:true,data:{status:"revoked",session_key,remediation_id:string|null}}`` —
    ``remediation_id`` is ``null`` for a proven zero-owner session.

    Refusals: tenant-scoped missing/cross-tenant → ``404 SESSION_NOT_FOUND``; same-tenant
    non-owner → ``403 PERMISSION_DENIED``; blank legacy actor/source with owners present →
    ``409 REMEDIATION_CONTEXT_MISSING`` (before any mutation); snapshot/revoke/unbind
    failure → full rollback + ``500 SESSION_REVOKE_FAILED``.
    """
    from ._session_revoke_service import revoke_session_with_snapshot

    data = revoke_session_with_snapshot(
        session_id=session_id, principal=p, vault=_get_vault(), store=_get_store(),
    )
    return {"ok": True, "data": data}
