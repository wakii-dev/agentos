"""Worker roster — ``/workers/{worker_id}/members`` (spec v3-teach-byot O-3).

"Quản lý mở hồ sơ 'An Đối Soát' → thêm thành viên (quản lý · người dùng · người
duyệt) hoặc giao cho cả bộ phận" — this is the write surface behind that screen, and
the data it writes is what every run/approval gate reads
(``runtime/workers/membership``).

    GET    /workers/{worker_id}/members                  → WorkerMemberList
    POST   /workers/{worker_id}/members                  → 201 (or 200 if unchanged)
    DELETE /workers/{worker_id}/members/{member_id}      → soft-delete ack

No ``/api/`` prefix on the decorators: the ingress rewrites ``/api(/|$)(.*)`` →
``/$2`` (rules §5.6), so a prefixed route would register where nothing can reach it.

Gates, in the order they run:

1. **Permission** — ``workers.read`` to look, ``workers.write`` to change. Both are
   ``open_to_all`` by design (``_workforce_permissions``): managing YOUR OWN digital
   worker is self-service, and ownership is the real control.
2. **Visibility** — the worker is fetched through the roster's own scoped read
   (``roster_store.get_worker``), so a worker the caller may not see is a 404, not a
   403 that confirms it exists.
3. **Ownership** — a WRITE additionally needs ``roster_store.may_write`` (owner /
   manager / admin, the rule ``PATCH /workers/{id}`` already uses) **or** an explicit
   ``owner``-role assignment, **or** ``workers.admin``. This is the task's "owner
   hoặc workers.admin mới sửa".

SQL, idempotency and the soft-delete live in ``runtime/workers/membership_store`` —
this router stays thin: auth gate → store call → HTTP status (same shape as
``routes_workers.py``, which is the template it follows).
"""
from __future__ import annotations

import logging

from fastapi import APIRouter, Depends, Query, Response
from pydantic import BaseModel, ConfigDict

from ._workforce_permissions import register_error_codes
from .auth import Principal, require_permission, tenant_of
from .errors import canonical_errors, workflow_problem

logger = logging.getLogger("agentos.api.routes_worker_members")

router = APIRouter(tags=["workers"])

# ``canonical_errors`` resolves a code through ``error_registry`` at DECORATOR
# construction time (= module import), so the interim workforce codes must exist
# before the first decorated endpoint below. Idempotent + additive.
register_error_codes()


def _get_store():
    from .app import get_store
    return get_store()


def _ms():
    from ..runtime.workers import membership_store
    return membership_store


def _rs():
    from ..runtime.workers import roster_store
    return roster_store


# ── Request body ─────────────────────────────────────────────────────────────
# ``extra="forbid"`` mirrors ``additionalProperties: false`` → an unknown field is a
# 422, not a silently dropped assignment.

class MemberCreateBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    member_kind: str
    member_ref: str
    role: str = "user"


# ── Errors (one table, one raiser — same pattern as routes_workers) ──────────

_ERRORS: dict[str, tuple[str, str, str, str]] = {
    "WORKER_NOT_FOUND": (
        "Không tìm thấy nhân viên số '{id}'.", "Worker '{id}' was not found.",
        "Kiểm tra lại mã nhân viên số hoặc chọn từ danh sách.",
        "Check the worker id or pick one from the list."),
    "WORKER_FORBIDDEN": (
        "Chỉ người sở hữu, người quản lý hoặc quản trị viên được sửa danh sách "
        "thành viên của nhân viên số này.",
        "Only the owner, manager or an administrator may change this worker's members.",
        "Liên hệ người sở hữu để được thêm quyền.",
        "Ask the owner to grant you access."),
    "WORKER_INVALID": (
        "Dữ liệu không hợp lệ: {msg}", "Invalid input: {msg}",
        "Sửa lại trường không hợp lệ rồi gửi lại.",
        "Correct the invalid field and retry."),
}


def _fail(code: str, *, worker_id: str = "", msg: str = "",
          field: str | None = None):
    d_vi, d_en, r_vi, r_en = _ERRORS[code]
    fmt = {"id": worker_id, "msg": msg}
    return workflow_problem(
        code, detail=d_vi.format(**fmt), detail_en=d_en.format(**fmt),
        resolution=r_vi, resolution_en=r_en,
        scope="worker_roster", phase="roster",
        phase_label="Nhân viên số", phase_label_en="Digital employees",
        step_name="Giao việc cho người", step_name_en="Assign people",
        step_task="Chọn thành viên cho nhân viên số.",
        step_task_en="Pick the worker's members.",
        resource_id=worker_id or None, field=field)


# ── Shared resolution ────────────────────────────────────────────────────────

def _visible_worker(store, worker_id: str, p: Principal) -> dict:
    """The worker row, through the roster's own scoped read, or 404.

    Using the scoped read (not a raw SELECT) means the members screen obeys exactly
    the same visibility rule as the roster list — a worker the caller cannot see
    does not leak through this endpoint.
    """
    from ..runtime.workers import ho_access

    tenants = ho_access.allowed_read_tenants(store, tenant_of(p))
    row = _rs().get_worker(store, worker_id, tenants=tenants,
                           viewer_sub=p.username, is_admin=p.is_admin)
    if row is None:
        raise _fail("WORKER_NOT_FOUND", worker_id=worker_id)
    return row


def _can_manage(store, worker_row: dict, p: Principal) -> bool:
    """Owner / manager / ``owner``-role assignee / ``workers.admin``."""
    worker_id = str(worker_row.get("worker_id") or "")
    if _rs().may_write(worker_row, p.username, p.is_admin):
        return True
    if _ms().is_worker_owner(store, worker_id, p.username):
        return True
    from .authz_evaluator import authorize

    return bool(authorize(p, "workers.admin").allow)


def _manageable_worker(store, worker_id: str, p: Principal) -> dict:
    """Visible (404) **and** manageable (403) — the gate every write shares."""
    row = _visible_worker(store, worker_id, p)
    if not _can_manage(store, row, p):
        raise _fail("WORKER_FORBIDDEN", worker_id=worker_id)
    return row


def _view(store, row: dict) -> dict:
    """One assignment, in the shape the handoff documents for the portal.

    ``member_label`` is the display string: the org unit's Vietnamese name when the
    assignment targets a unit (the UI must not render ``ou_3f91c2`` at a manager),
    else the reference itself. Resolved here, not in the store, because it is
    presentation.

    The unit lookup is scoped to the ASSIGNMENT's tenant. ``member_ref`` is free text
    from the request body, so an unscoped lookup would echo back the display name of
    a same-named unit in ANOTHER chain — no access is gained (``principal_unit_refs``
    resolves a principal's units tenant-scoped, so a foreign id matches nothing) but
    a cross-tenant name must not leak out of a per-tenant screen either.
    """
    out = {k: v for k, v in row.items() if k != "created"}
    for key in ("granted_at", "revoked_at"):
        value = out.get(key)
        out[key] = value.isoformat() if hasattr(value, "isoformat") else value
    label = str(out.get("member_ref") or "")
    if out.get("member_kind") == "org_unit":
        from ..runtime.workers.membership import fetch_one

        unit = fetch_one(store, "SELECT name, slug FROM org_units "
                                "WHERE (id = %(ref)s OR slug = %(ref)s) "
                                "AND COALESCE(tenant_id, '') = %(tenant)s LIMIT 1",
                         {"ref": label, "tenant": str(out.get("tenant_id") or "")})
        label = str(unit.get("name") or label)
    out["member_label"] = label
    return out


# ── Endpoints ────────────────────────────────────────────────────────────────

@router.get("/workers/{worker_id}/members")
@canonical_errors("WORKER_NOT_FOUND")
async def list_worker_members(
    worker_id: str,
    include_revoked: bool = Query(False, description="kèm cả dòng đã thu hồi"),
    p: Principal = Depends(require_permission("workers.read")),
) -> dict:
    """The worker's assignments + whether the caller may change them.

    ``has_roster`` is reported explicitly: with NO live assignment the worker's
    workflows keep the pre-O-3 behaviour (``membership.may_run`` →
    ``legacy_no_roster``), and the manager has to be able to see that, otherwise the
    gate looks broken when it is simply not configured yet.
    """
    store = _get_store()
    row = _visible_worker(store, worker_id, p)
    members = _ms().list_members(store, worker_id,
                                 include_revoked=bool(include_revoked))
    live = [m for m in members if not m.get("revoked_at")]
    return {"worker_id": worker_id,
            "members": [_view(store, m) for m in members],
            "count": len(members),
            "has_roster": bool(live),
            "can_manage": _can_manage(store, row, p)}


@router.post("/workers/{worker_id}/members", status_code=201)
@canonical_errors("WORKER_NOT_FOUND", "WORKER_FORBIDDEN", "WORKER_INVALID")
async def add_worker_member(
    worker_id: str, body: MemberCreateBody, response: Response,
    p: Principal = Depends(require_permission("workers.write")),
) -> dict:
    """Assign a person or an org unit to this worker.

    Idempotent by design: re-posting a live assignment returns the EXISTING row with
    ``200`` instead of ``201`` (the declared status is the created case; the handler
    lowers it for the no-op), so a double-click is neither an error nor a duplicate
    row — the partial unique index would reject the second insert anyway.
    """
    store = _get_store()
    row = _manageable_worker(store, worker_id, p)
    try:
        created = _ms().add_member(
            store, worker_id=worker_id, member_kind=body.member_kind,
            member_ref=body.member_ref, role=body.role, granted_by=p.username,
            tenant_id=str(row.get("tenant_id") or ""))
    except _ms().MemberValidationError as exc:
        raise _fail("WORKER_INVALID", worker_id=worker_id, msg=str(exc),
                    field="member_kind")
    store.audit(
        actor=p.username, event_type="worker.member.granted",
        payload={"worker_id": worker_id, "member_kind": created["member_kind"],
                 "member_ref": created["member_ref"], "role": created["role"],
                 "member_id": created["id"], "created": created["created"]})
    if not created["created"]:
        response.status_code = 200
    return _view(store, created)


@router.delete("/workers/{worker_id}/members/{member_id}")
@canonical_errors("WORKER_NOT_FOUND", "WORKER_FORBIDDEN", "WORKER_INVALID")
async def revoke_worker_member(
    worker_id: str, member_id: str,
    p: Principal = Depends(require_permission("workers.write")),
) -> dict:
    """Revoke one assignment — SOFT delete (``revoked_at``), never a row removal.

    A ``member_id`` that belongs to another worker is a 422, not a silent success:
    the store scopes the update by ``worker_id`` so the row is untouched, and
    answering "done" would tell the caller access was removed when it was not.
    """
    store = _get_store()
    _manageable_worker(store, worker_id, p)
    revoked = _ms().revoke_member(store, worker_id=worker_id, member_id=member_id)
    if revoked is None:
        raise _fail("WORKER_INVALID", worker_id=worker_id,
                    msg=f"không có thành viên '{member_id}' của nhân viên số này",
                    field="member_id")
    store.audit(
        actor=p.username, event_type="worker.member.revoked",
        payload={"worker_id": worker_id, "member_id": member_id,
                 "member_kind": revoked["member_kind"],
                 "member_ref": revoked["member_ref"], "role": revoked["role"]})
    revoked_at = revoked.get("revoked_at")
    return {"id": revoked["id"], "worker_id": worker_id, "revoked": True,
            "revoked_at": (revoked_at.isoformat()
                           if hasattr(revoked_at, "isoformat") else revoked_at)}


__all__ = ["router"]
