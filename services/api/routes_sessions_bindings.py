"""Session ownership + binding routes — transfer-ownership, service-authorize
(grant/revoke), bind-worker, rename and inherit-from.

Split out of ``routes_sessions.py`` (code-health 400-LOC route guardrail, MR394
package 2A.1). Behaviour-preserving move: identical paths (registered WITHOUT the
``/api`` prefix — the ingress strips it), identical permission dependencies
(``sessions.admin`` for transfer, ``sessions.service_authorize`` for the service
door, ``sessions.manage`` for the rest), identical owner-or-403 pre-dispatch
ordering, identical response envelopes and identical ``store.audit`` calls.

Shared accessors (``_get_store`` / ``_get_vault`` / ``_vault_tenant``) are imported
from ``routes_sessions`` so the process-wide vault singleton — and its test reset
via ``routes_sessions._vault_instance = None`` — remains shared.
"""
from __future__ import annotations

import logging

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel

from .auth import Principal, require_permission
from .errors import workflow_problem
from .routes_sessions import _get_store, _get_vault, _vault_tenant
from ..runtime.session_vault_bindings import SupersedeCode, SupersedeOutcome

logger = logging.getLogger("agentos.api.routes_sessions")

router = APIRouter(tags=["sessions"])


# ── Models ───────────────────────────────────────────────────────────────────

class TransferOwnerBody(BaseModel):
    new_owner: str


class ServiceAuthorizeBody(BaseModel):
    worker_id: str


class BindWorkerBody(BaseModel):
    worker_id: str


class RenameSessionBody(BaseModel):
    name: str


class InheritBindingsBody(BaseModel):
    old_session_id: str


# ── Owner gate ───────────────────────────────────────────────────────────────

def _authorize_owner_or_403(vault, session_id: str, p: Principal, tid: str) -> dict:
    """Resolve the session meta (tenant-scoped) and enforce that the caller OWNS it
    (or is admin). MR-O / board F-1: delegating a login session to UNATTENDED service
    reuse is a high-trust act, so beyond the role gate the caller MUST be the session's
    human owner (or platform.admin). Returns the meta on success; raises 404 (unknown /
    wrong tenant) or 403 (not owner) — fail-closed."""
    meta = vault._read_meta(session_id, tenant_id=tid)
    if not meta:
        raise workflow_problem(
            "SESSION_NOT_FOUND",
            detail="Không tìm thấy phiên đăng nhập.",
            detail_en="Login session not found.",
            resolution="Kiểm tra lại hoặc tải lại danh sách phiên đăng nhập.",
            resolution_en="Check again or reload the login session list.",
            scope="session", resource_id=session_id,
        )
    if not p.is_admin and meta.get("actor") != p.username:
        raise workflow_problem(
            "PERMISSION_DENIED",
            detail="Bạn không phải chủ sở hữu phiên đăng nhập này.",
            detail_en="You are not the owner of this login session.",
            resolution="Chỉ chủ sở hữu phiên hoặc quản trị viên mới thực hiện được thao tác này.",
            resolution_en="Only the session owner or an administrator can perform this action.",
            scope="session", resource_id=session_id,
        )
    return meta


_SUPERSEDE_PROBLEM_COPY = {
    SupersedeCode.SESSION_NOT_FOUND: (
        "Không tìm thấy phiên đăng nhập.", "Login session not found.",
        "Kiểm tra lại hoặc tải lại danh sách phiên đăng nhập.",
        "Check again or reload the login session list.",
    ),
    SupersedeCode.PERMISSION_DENIED: (
        "Bạn không phải chủ sở hữu phiên đăng nhập này.",
        "You are not the owner of this login session.",
        "Chỉ chủ sở hữu phiên hoặc quản trị viên mới thực hiện được thao tác này.",
        "Only the session owner or an administrator can perform this action.",
    ),
    SupersedeCode.SOURCE_SYSTEM_MISMATCH: (
        "Không thể kế thừa binding giữa hai cổng khác nhau.",
        "Cannot inherit bindings across different portals.",
        "Đăng nhập lại đúng cổng của phiên cũ rồi thử lại.",
        "Re-login to the same portal as the old session, then retry.",
    ),
    SupersedeCode.SESSION_NOT_READY: (
        "Phiên đăng nhập mới chưa được chụp hoặc đã bị thu hồi.",
        "The new login session is not captured or has been revoked.",
        "Hoàn tất đăng nhập và chụp phiên mới rồi thử lại.",
        "Finish login and capture the new session, then retry.",
    ),
    SupersedeCode.RESOURCE_CONFLICT: (
        "Phiên đăng nhập cũ đã được thay thế trước đó.",
        "The old login session was already superseded.",
        "Tải lại danh sách phiên — phiên mới đã sẵn sàng.",
        "Reload the session list — the fresh session is already active.",
    ),
}


def _supersede_problem(outcome: SupersedeOutcome):
    detail, detail_en, resolution, resolution_en = _SUPERSEDE_PROBLEM_COPY[outcome.code]
    return workflow_problem(
        outcome.code.value,
        detail=detail,
        detail_en=detail_en,
        resolution=resolution,
        resolution_en=resolution_en,
        scope="session",
        resource_id=outcome.resource_id,
    )


# ── Endpoints ────────────────────────────────────────────────────────────────

@router.post("/sessions/{session_id}/transfer-ownership")
async def transfer_session_ownership(
    session_id: str, body: TransferOwnerBody,
    p: Principal = Depends(require_permission("sessions.admin")),
) -> dict:
    """Reassign a session's owner (R-10, admin only) — e.g. when the original
    owner leaves. Worker bindings are kept so runtime replay keeps working; the
    new owner becomes responsible for re-login."""
    new_owner = body.new_owner.strip()
    if not new_owner:
        raise workflow_problem(
            "VALIDATION_ERROR",
            detail="Thiếu tên chủ sở hữu mới.",
            detail_en="The new owner is required.",
            resolution="Nhập tên chủ sở hữu mới rồi thử lại.",
            resolution_en="Enter the new owner and try again.",
            scope="session", field="new_owner",
        )
    vault = _get_vault()
    tid = _vault_tenant(p)
    # Read first (tenant-scoped) so the 404 path matches get/revoke and so we can
    # record the previous owner in the audit trail — this is a compliance event
    # ("owner left the company"), so who the session moved FROM matters.
    meta = vault._read_meta(session_id, tenant_id=tid)
    if not meta:
        raise workflow_problem(
            "SESSION_NOT_FOUND",
            detail="Không tìm thấy phiên đăng nhập.",
            detail_en="Login session not found.",
            resolution="Kiểm tra lại hoặc tải lại danh sách phiên đăng nhập.",
            resolution_en="Check again or reload the login session list.",
            scope="session", resource_id=session_id,
        )
    previous_owner = meta.get("actor")
    if not vault.transfer_owner(session_id, new_owner, tenant_id=tid):
        raise workflow_problem(
            "SESSION_NOT_FOUND",
            detail="Không tìm thấy phiên đăng nhập.",
            detail_en="Login session not found.",
            resolution="Kiểm tra lại hoặc tải lại danh sách phiên đăng nhập.",
            resolution_en="Check again or reload the login session list.",
            scope="session", resource_id=session_id,
        )
    _get_store().audit(actor=p.username, event_type="session.owner_transferred",
                       payload={"session_id": session_id,
                                "previous_owner": previous_owner, "new_owner": new_owner})
    return {"status": "transferred", "session_id": session_id, "new_owner": new_owner}


@router.post("/sessions/{session_id}/service-authorize")
async def authorize_service_session(
    session_id: str, body: ServiceAuthorizeBody,
    p: Principal = Depends(require_permission("sessions.service_authorize")),
) -> dict:
    """Pre-authorize a session as a TENANT-LEVEL SERVICE SESSION (board F-1): the
    human OWNER delegates this login session to a fetch worker for UNATTENDED reuse by
    a SCHEDULED/Autopilot run within the session's tenant.

    Gate (fail-closed): the role gate above PLUS the caller must OWN the session
    (``_read_meta`` actor == caller) or be platform.admin. On success: bind the worker
    (owner-authorized — the runtime never self-binds) and flip ``service_eligible=TRUE``
    + record ``authorized_by`` on that binding row. Audited as
    ``session.service_authorized``."""
    worker_id = body.worker_id.strip()
    if not worker_id:
        raise workflow_problem(
            "VALIDATION_ERROR",
            detail="Thiếu mã tác nhân (worker).",
            detail_en="The worker id is required.",
            resolution="Cung cấp mã tác nhân rồi thử lại.",
            resolution_en="Provide the worker id and try again.",
            scope="session", field="worker_id",
        )
    vault = _get_vault()
    tid = _vault_tenant(p)
    _authorize_owner_or_403(vault, session_id, p, tid)
    # Owner-authorized binding first (idempotent), then mark it service-eligible.
    vault.bind_worker(session_id, worker_id, bound_by=p.username)
    if not vault.mark_service_eligible(session_id, worker_id, by=p.username, eligible=True):
        # Binding row vanished between bind + mark (should not happen) — fail loud.
        raise HTTPException(500, "failed to mark session service-eligible")
    _get_store().audit(actor=p.username, event_type="session.service_authorized",
                       payload={"session_id": session_id, "worker_id": worker_id},
                       tenant_id=tid)
    return {"status": "service_authorized", "session_id": session_id, "worker_id": worker_id}


@router.post("/sessions/{session_id}/bind-worker")
async def bind_session_worker(
    session_id: str, body: BindWorkerBody,
    p: Principal = Depends(require_permission("sessions.manage")),
) -> dict:
    """Bind an EXISTING login session to a fetch worker (ATTENDED). The missing primitive
    behind the failed-run "re-authenticate this step" flow: a browser-recording fetch
    worker's session→worker binding is otherwise created ONLY at teach/capture time, so a
    freshly created session is orphaned and the run keeps failing "no bound login session"
    with no user path to fix it. This lets the session OWNER bind a session they just
    captured to the failing worker — generic (any worker id), owner-authorized, idempotent,
    audited as ``session.bound``. (UNATTENDED/service reuse stays the separate
    ``service-authorize`` door, which additionally flips ``service_eligible``.)"""
    worker_id = body.worker_id.strip()
    if not worker_id:
        raise workflow_problem(
            "VALIDATION_ERROR",
            detail="Thiếu mã tác nhân (worker).",
            detail_en="The worker id is required.",
            resolution="Cung cấp mã tác nhân rồi thử lại.",
            resolution_en="Provide the worker id and try again.",
            scope="session", field="worker_id",
        )
    vault = _get_vault()
    tid = _vault_tenant(p)
    _authorize_owner_or_403(vault, session_id, p, tid)
    vault.bind_worker(session_id, worker_id, bound_by=p.username)
    _get_store().audit(actor=p.username, event_type="session.bound",
                       payload={"session_id": session_id, "worker_id": worker_id},
                       tenant_id=tid)
    return {"status": "bound", "session_id": session_id, "worker_id": worker_id}


@router.patch("/sessions/{session_id}")
async def rename_session(
    session_id: str, body: RenameSessionBody,
    p: Principal = Depends(require_permission("sessions.manage")),
) -> dict:
    """Rename a session (T5/R-03). Owner-authorized; blank name → 422. Audited as
    ``session.renamed`` with old + new name for forensics."""
    name = body.name.strip() if body.name else ""
    if not name:
        raise workflow_problem(
            "VALIDATION_ERROR",
            detail="Tên phiên không được để trống.",
            detail_en="Session name must not be blank.",
            resolution="Nhập tên có nghĩa cho phiên đăng nhập.",
            resolution_en="Enter a meaningful name for this session.",
            scope="session", resource_id=session_id, field="name",
        )
    vault = _get_vault()
    tid = _vault_tenant(p)
    meta = _authorize_owner_or_403(vault, session_id, p, tid)
    old_name = meta.get("name") or ""
    if not vault.rename(session_id, name, tenant_id=tid):
        raise workflow_problem(
            "SESSION_NOT_FOUND",
            detail="Không tìm thấy phiên đăng nhập.",
            detail_en="Session not found.",
            scope="session", resource_id=session_id,
        )
    _get_store().audit(actor=p.username, event_type="session.renamed",
                       payload={"session_id": session_id, "old_name": old_name, "new_name": name},
                       tenant_id=tid)
    return {"status": "renamed", "session_id": session_id, "name": name}


@router.post("/sessions/{session_id}/inherit-from")
async def inherit_session_bindings(
    session_id: str, body: InheritBindingsBody,
    p: Principal = Depends(require_permission("sessions.manage")),
) -> dict:
    """Carry an EXPIRED session's bindings onto the freshly re-logged-in session
    (``session_id`` = the NEW capture; ``old_session_id`` = the row it replaces).

    Closes the re-login gap: re-login mints a NEW session id, so the three surfaces
    the runtime resolves a portal login through — ``skill_recordings.session_ref``
    (recording-first), ``workflow_session_bindings`` (scoped), and
    ``session_worker_binding`` (legacy global) — keep pointing at the dead session and
    the run keeps failing "no bound login session" even though the user just logged
    back in. Owner-authorized on BOTH sessions, same tenant, same portal
    (``source_system``); audited as ``session.bindings_inherited``."""
    old_id = body.old_session_id.strip()
    if not old_id:
        raise workflow_problem(
            "VALIDATION_ERROR",
            detail="Thiếu phiên đăng nhập cũ để kế thừa.",
            detail_en="The old session id is required.",
            resolution="Cung cấp phiên đăng nhập cũ rồi thử lại.",
            resolution_en="Provide the old session id and try again.",
            scope="session", field="old_session_id",
        )
    if old_id == session_id:
        raise workflow_problem(
            "VALIDATION_ERROR",
            detail="Phiên đăng nhập cũ phải khác phiên mới.",
            detail_en="The old session must differ from the new session.",
            resolution="Chọn đúng phiên đăng nhập cũ (khác phiên vừa tạo).",
            resolution_en="Choose the correct old session (different from the new one).",
            scope="session", field="old_session_id",
        )
    vault = _get_vault()
    tid = _vault_tenant(p)
    outcome = vault.supersede(
        old_id,
        session_id,
        tenant_id=tid,
        actor=p.username,
        is_admin=p.is_admin,
    )
    if outcome.code is SupersedeCode.RESOURCE_CONFLICT:
        if outcome.loser_retired:
            _get_store().audit(
                actor=p.username,
                event_type="session.supersede_loser_retired",
                payload={"new_session_id": session_id, "old_session_id": old_id},
                tenant_id=tid,
            )
        raise _supersede_problem(outcome)
    if outcome.code is not SupersedeCode.SUCCESS:
        raise _supersede_problem(outcome)

    counts = dict(outcome.counts)
    _get_store().audit(actor=p.username, event_type="session.bindings_inherited",
                       payload={"new_session_id": session_id, "old_session_id": old_id,
                                **counts}, tenant_id=tid)
    if outcome.name_inherited:
        _get_store().audit(actor=p.username, event_type="session.name_inherited",
                           payload={"new_session_id": session_id, "old_session_id": old_id,
                                    "name": outcome.inherited_name}, tenant_id=tid)
    return {"status": "inherited", "session_id": session_id, "old_session_id": old_id,
            "name_inherited": outcome.name_inherited, **counts}


@router.delete("/sessions/{session_id}/service-authorize")
async def revoke_service_session(
    session_id: str, worker_id: str = Query(...),
    p: Principal = Depends(require_permission("sessions.service_authorize")),
) -> dict:
    """Revoke a session's service-eligibility (board F-1): flip ``service_eligible``
    back to FALSE so a scheduled run can no longer resolve it unattended. Same
    owner/admin gate as authorize. The worker binding itself is LEFT in place (a manual
    run by the owner can still use it); only the unattended-reuse delegation is
    withdrawn. Audited as ``session.service_revoked``."""
    worker_id = (worker_id or "").strip()
    if not worker_id:
        raise workflow_problem(
            "VALIDATION_ERROR",
            detail="Thiếu mã tác nhân (worker).",
            detail_en="The worker id is required.",
            resolution="Cung cấp mã tác nhân rồi thử lại.",
            resolution_en="Provide the worker id and try again.",
            scope="session", field="worker_id",
        )
    vault = _get_vault()
    tid = _vault_tenant(p)
    _authorize_owner_or_403(vault, session_id, p, tid)
    vault.mark_service_eligible(session_id, worker_id, by=p.username, eligible=False)
    _get_store().audit(actor=p.username, event_type="session.service_revoked",
                       payload={"session_id": session_id, "worker_id": worker_id},
                       tenant_id=tid)
    return {"status": "service_revoked", "session_id": session_id, "worker_id": worker_id}
