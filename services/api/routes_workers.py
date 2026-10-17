"""Digital-employee roster — ``/workers/*`` (T-2, contract-first).

Every path, verb, query parameter and response shape here comes from
``contracts/openapi/agentos-core.yaml`` (``/workers``, ``/workers/{worker_id}``,
``…/transfer``, ``…/archive``), which is the source of truth:

* ``GET  /workers``                 → ``WorkerPage`` (keyset cursor paging)
* ``POST /workers``                 → 201 ``Worker``
* ``GET  /workers/{worker_id}``     → ``Worker``
* ``PATCH /workers/{worker_id}``    → ``Worker``      (PATCH, not the v2 PUT)
* ``POST /workers/{worker_id}/transfer`` → ``Worker``
* ``POST /workers/{worker_id}/archive``  → ``WorkerLifecycleAck`` (soft-delete)

What changed from the carried v2 router (all four were contract breaks): ``GET``
returned a bare ``list[dict]`` of v2 columns with no paging; ``PUT`` stood in for
``PATCH``; ``DELETE`` stood in for ``POST /archive``; ``/transfer`` was missing;
and auth was only "is this a logged-in human" (``current_principal``) with no
permission gate. The derived-``skill_type`` bridge (TD-0372,
``_worker_skill_type``) is gone with them — a worker's skill types come from its
job role (``job_roles.default_skill_types``), the v3 model (OQ-22 / ADR-0058 §6).

This router stays THIN: auth gate → store call → HTTP status. SQL, paging and the
visibility predicate live in ``runtime/workers/roster_store``; the ``Worker``
projection in ``runtime/workers/roster_shape``; the cross-tenant (Head-Office)
read policy in ``runtime/workers/ho_access`` (T-23). The ``/skill-types`` +
``/capabilities`` catalog reads at the bottom are CARRIED unchanged (not part of
the ``/workers`` contract, live FE consumers) and keep their original gate.
"""
from __future__ import annotations

import logging

from fastapi import APIRouter, Depends, Query, Response
from pydantic import BaseModel, ConfigDict

from ._workforce_permissions import WORKFORCE_PERMISSION_KEYS  # noqa: F401 — authz rows
from .auth import Principal, current_principal, require_permission, tenant_of
from .errors import canonical_errors, workflow_problem

logger = logging.getLogger("agentos.api.routes_workers")

router = APIRouter(tags=["workers"])

#: Visibilities that publish a worker beyond its owner — the contract requires
#: "the matching publish permission" for these.
_SHARED = ("department", "tenant", "ho")


def _get_store():
    from .app import get_store
    return get_store()


def _ro():  # ho_access — cross-tenant read policy (T-23)
    from ..runtime.workers import ho_access
    return ho_access


def _rs():  # roster_store — roster SQL, paging, writes
    from ..runtime.workers import roster_store
    return roster_store


def _shape():  # roster_shape — the ``Worker`` projection + facets
    from ..runtime.workers import roster_shape
    return roster_shape


# ── Request bodies (mirror WorkerCreate / WorkerPatch / OwnerTransfer) ───────
# ``extra="forbid"`` is the Pydantic spelling of the schemas'
# ``additionalProperties: false`` → an unknown field is a 422, not a silent drop.

class WorkerCreateBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    display_name: str
    job_role_id: str | None = None
    org_unit_id: str | None = None
    visibility: str = "personal"
    workplace: str = "cluster"
    manager_sub: str | None = None


class WorkerPatchBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    display_name: str | None = None
    job_role_id: str | None = None
    org_unit_id: str | None = None
    visibility: str | None = None
    workplace: str | None = None
    manager_sub: str | None = None
    status: str | None = None


class OwnerTransferBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    to_sub: str


class ReasonBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    reason: str | None = None


# ── Errors: one table, one raiser (every code is registered — see
# ``_workforce_permissions.WORKFORCE_ERROR_ROWS`` + ``error_registry``) ───────
#: ``code → (detail_vi, detail_en, resolution_vi, resolution_en, step_vi, step_en)``
_ERRORS: dict[str, tuple[str, str, str, str, str, str]] = {
    "WORKER_NOT_FOUND": (
        "Không tìm thấy nhân viên số '{id}'.", "Worker '{id}' was not found.",
        "Kiểm tra lại mã nhân viên số hoặc chọn từ danh sách.",
        "Check the worker id or pick one from the list.",
        "Xem nhân viên số", "View worker"),
    "WORKER_FORBIDDEN": (
        "Chỉ người sở hữu, người quản lý hoặc quản trị viên được sửa nhân viên số này.",
        "Only the owner, manager or an administrator may change this worker.",
        "Liên hệ người sở hữu để được chuyển quyền.",
        "Ask the owner to transfer ownership to you.",
        "Sửa nhân viên số", "Update worker"),
    "WORKER_INVALID": (
        "Dữ liệu không hợp lệ: {msg}", "Invalid input: {msg}",
        "Sửa lại trường không hợp lệ rồi gửi lại.",
        "Correct the invalid field and retry.",
        "Nhập thông tin nhân viên số", "Fill in worker details"),
    "WORKER_DUPLICATE": (
        "Tên '{msg}' đã được dùng cho một nhân viên số khác.",
        "The name '{msg}' is already taken by another worker.",
        "Chọn một tên khác.", "Choose a different name.",
        "Đặt tên nhân viên số", "Name the worker"),
    "WORKER_PUBLISH_FORBIDDEN": (
        "Bạn không có quyền chia sẻ nhân viên số ở phạm vi '{msg}'.",
        "You may not share a worker at '{msg}' scope.",
        "Giữ phạm vi 'personal' hoặc xin quyền chia sẻ.",
        "Keep the scope 'personal' or request the publish permission.",
        "Chọn phạm vi chia sẻ", "Choose the sharing scope"),
    "WORKER_SKILL_TYPE_UNKNOWN": (
        "Loại kỹ năng '{msg}' không tồn tại.",
        "Skill type '{msg}' is not registered.",
        "Chọn một loại kỹ năng hợp lệ.", "Pick a registered skill type.",
        "Chọn loại kỹ năng", "Pick a skill type"),
}


def _fail(code: str, *, worker_id: str | None = None, msg: str = "",
          field: str | None = None):
    """Build the canonical problem for ``code`` — the ONE error shape here."""
    d_vi, d_en, r_vi, r_en, s_vi, s_en = _ERRORS[code]
    fmt = {"id": worker_id or "", "msg": msg}
    return workflow_problem(
        code, detail=d_vi.format(**fmt), detail_en=d_en.format(**fmt),
        resolution=r_vi, resolution_en=r_en,
        scope="worker_roster", phase="roster",
        phase_label="Nhân viên số", phase_label_en="Digital employees",
        step_name=s_vi, step_name_en=s_en, step_task=s_vi, step_task_en=s_en,
        resource_id=worker_id, field=field,
    )


def _guard_publish(p: Principal, visibility: str | None) -> None:
    """A shared visibility needs ``workers.publish`` on top of ``workers.write``."""
    if visibility in _SHARED:
        from .authz_evaluator import authorize

        if not authorize(p, "workers.publish").allow:
            raise _fail("WORKER_PUBLISH_FORBIDDEN", msg=str(visibility),
                        field="visibility")


def _read_scope(p: Principal, store) -> tuple[str, tuple[str, ...]]:
    """``(home_tenant, tenants readable)`` — own tenant + policy-granted sources."""
    tenant = tenant_of(p)
    return tenant, _ro().allowed_read_tenants(store, tenant)


def _one(store, worker_id: str, p: Principal) -> dict:
    """Fetch + project one worker in the caller's scope, or raise 404."""
    tenant, tenants = _read_scope(p, store)
    row = _rs().get_worker(store, worker_id, tenants=tenants,
                           viewer_sub=p.username, is_admin=p.is_admin)
    if row is None:
        raise _fail("WORKER_NOT_FOUND", worker_id=worker_id)
    _ro().audit_cross_tenant_read(
        store, tenant=tenant, source_tenants=[str(row.get("tenant_id") or "")],
        actor=p.username, resource=f"worker:{worker_id}",
        org_unit=row.get("org_unit_slug"))
    return _shape().hydrate(store, [row], with_path=True)[0]


def _written(store, worker_id: str) -> dict:
    """Project a worker the caller JUST wrote (write gate already passed). Not a
    scoped read: ``POST …/transfer`` hands a ``personal`` worker away, so the
    caller loses visibility the moment the write lands and a scoped re-read would
    404 a request that succeeded."""
    row = _rs().read_after_write(store, worker_id)
    if row is None:
        raise _fail("WORKER_NOT_FOUND", worker_id=worker_id)
    return _shape().hydrate(store, [row], with_path=True)[0]


# ── Endpoints ────────────────────────────────────────────────────────────────

@router.get("/workers")
async def list_workers(
    org_unit: str | None = Query(None),
    visibility: str | None = Query(None),
    status: str | None = Query(None),
    q: str | None = Query(None, max_length=256),
    cursor: str | None = Query(None),
    limit: int = Query(50, ge=1, le=200),
    p: Principal = Depends(require_permission("workers.read")),
) -> dict:
    """``WorkerPage`` — the digital employees visible to the caller."""
    store = _get_store()
    tenant, tenants = _read_scope(p, store)
    try:
        rows, next_cursor, has_more = _rs().list_workers(
            store, tenants=tenants, viewer_sub=p.username, is_admin=p.is_admin,
            org_unit=org_unit, visibility=visibility, status=status, q=q,
            cursor=cursor, limit=limit)
    except _rs().RosterValidationError as exc:
        raise _fail("WORKER_INVALID", msg=str(exc))
    _ro().audit_cross_tenant_read(
        store, tenant=tenant,
        source_tenants=sorted({str(r.get("tenant_id") or "") for r in rows}),
        actor=p.username, resource="worker:list", org_unit=org_unit)
    return {"items": _shape().hydrate(store, rows), "next_cursor": next_cursor,
            "has_more": has_more}


@router.post("/workers", status_code=201)
@canonical_errors("WORKER_INVALID", "WORKER_DUPLICATE", "WORKER_PUBLISH_FORBIDDEN")
async def create_worker(
    body: WorkerCreateBody, response: Response,
    p: Principal = Depends(require_permission("workers.write")),
) -> dict:
    """Create a digital employee. ``personal`` is owned by the caller.

    The worker is always created in the caller's OWN tenant: a cross-tenant grant
    is read-only (T-23), so ``ho_access.writable_tenant`` — not the read scope —
    decides where the row lands.
    """
    store = _get_store()
    tenant = _ro().writable_tenant(tenant_of(p))
    _guard_publish(p, body.visibility)
    try:
        worker_id = _rs().create_worker(
            store, tenant_id=tenant, owner_sub=p.username,
            display_name=body.display_name, job_role_id=body.job_role_id,
            org_unit_id=body.org_unit_id, visibility=body.visibility,
            workplace=body.workplace, manager_sub=body.manager_sub)
    except _rs().RosterConflictError:
        raise _fail("WORKER_DUPLICATE", msg=body.display_name, field="display_name")
    except _rs().RosterValidationError as exc:
        raise _fail("WORKER_INVALID", msg=str(exc))
    logger.info("worker created %s by %s (tenant=%s)", worker_id, p.username, tenant)
    response.status_code = 201
    return _written(store, worker_id)


@router.get("/workers/{worker_id}")
@canonical_errors("WORKER_NOT_FOUND")
async def get_worker(
    worker_id: str, p: Principal = Depends(require_permission("workers.read")),
) -> dict:
    """``Worker`` — one digital employee, with its workflows, usage and issues."""
    return _one(_get_store(), worker_id, p)


@router.patch("/workers/{worker_id}")
@canonical_errors("WORKER_NOT_FOUND", "WORKER_FORBIDDEN", "WORKER_INVALID",
                  "WORKER_DUPLICATE", "WORKER_PUBLISH_FORBIDDEN")
async def update_worker(
    worker_id: str, body: WorkerPatchBody,
    p: Principal = Depends(require_permission("workers.write")),
) -> dict:
    """Update a digital employee (owner, manager or admin).

    Only supplied fields change; an empty body is a no-op, not an error (contract).
    ``delegation_level`` is NOT patchable — it is derived from the job role.
    """
    store = _get_store()
    _authorize_write(store, worker_id, p)
    patch = body.model_dump(exclude_unset=True)
    _guard_publish(p, patch.get("visibility"))
    try:
        _rs().patch_worker(store, worker_id, patch)
    except _rs().RosterConflictError:
        raise _fail("WORKER_DUPLICATE", msg=str(patch.get("display_name")), field="display_name")
    except _rs().RosterValidationError as exc:
        raise _fail("WORKER_INVALID", worker_id=worker_id, msg=str(exc))
    logger.info("worker %s patched by %s: %s", worker_id, p.username, sorted(patch))
    return _written(store, worker_id)


@router.post("/workers/{worker_id}/transfer")
@canonical_errors("WORKER_NOT_FOUND", "WORKER_FORBIDDEN", "WORKER_INVALID")
async def transfer_worker(
    worker_id: str, body: OwnerTransferBody,
    p: Principal = Depends(require_permission("workers.write")),
) -> dict:
    """Hand ownership to another person (``to_sub`` is a Keycloak ``sub``)."""
    store = _get_store()
    _authorize_write(store, worker_id, p)
    try:
        _rs().transfer_worker(store, worker_id, body.to_sub)
    except _rs().RosterValidationError as exc:
        raise _fail("WORKER_INVALID", worker_id=worker_id, msg=str(exc), field="to_sub")
    store.audit(event_type="worker.transferred", actor=p.username,
                tenant_id=tenant_of(p),
                payload={"worker_id": worker_id, "to_sub": body.to_sub})
    return _written(store, worker_id)


@router.post("/workers/{worker_id}/archive")
@canonical_errors("WORKER_NOT_FOUND", "WORKER_FORBIDDEN")
async def archive_worker(
    worker_id: str, body: ReasonBody | None = None,
    p: Principal = Depends(require_permission("workers.write")),
) -> dict:
    """Archive a digital employee — soft-delete by ``status``, never a row DELETE."""
    store = _get_store()
    _authorize_write(store, worker_id, p)
    _rs().archive_worker(store, worker_id)
    store.audit(event_type="worker.archived", actor=p.username, tenant_id=tenant_of(p),
                payload={"worker_id": worker_id,
                         "reason": (body.reason if body else None)})
    return {"status": "archived", "worker_id": worker_id}


def _authorize_write(store, worker_id: str, p: Principal) -> dict:
    """404 unless visible, 403 unless owner/manager/admin, read-only across tenants.

    Ownership is checked on the RAW row (not the read-scoped projection) so a
    Head-Office reader that may SEE a chain's worker still cannot mutate it: the
    row's tenant must equal the caller's home tenant (``assert_read_only``).
    """
    tenant, tenants = _read_scope(p, store)
    visible = _rs().get_worker(store, worker_id, tenants=tenants,
                               viewer_sub=p.username, is_admin=p.is_admin)
    if visible is None:
        raise _fail("WORKER_NOT_FOUND", worker_id=worker_id)
    row_tenant = str(visible.get("tenant_id") or "")
    if row_tenant and row_tenant != tenant:
        try:
            _ro().assert_read_only(tenant, row_tenant)
        except _ro().CrossTenantWriteDenied:
            raise _fail("WORKER_FORBIDDEN", worker_id=worker_id)
    if not _rs().may_write(visible, p.username, p.is_admin):
        raise _fail("WORKER_FORBIDDEN", worker_id=worker_id)
    return visible


# ── Carried catalog reads (NOT part of the /workers contract) ────────────────

@router.get("/skill-types")
async def list_skill_types(_p: Principal = Depends(current_principal)) -> list[dict]:
    """Registered skill types + their config schemas, each enriched with its
    editable CATEGORY label (the skill CATALOG grouping — note that the worker
    ORG CHART no longer uses these categories; T-1 replaced it with the real
    organisation tree)."""
    from ..runtime.skill_types import list_skill_types as _list
    from ..runtime.skill_types.category_labels import get_category_label

    out: list[dict] = []
    for t in _list():
        cat = t.get("category")
        enriched = dict(t)
        if cat:
            enriched["category_label"] = get_category_label(str(cat), locale="vi")
            enriched["category_label_en"] = get_category_label(str(cat), locale="en")
        out.append(enriched)
    return out


@router.get("/skill-types/{type_id}/config-schema")
async def get_skill_type_config_schema(
    type_id: str, _p: Principal = Depends(current_principal)) -> dict:
    """JSON Schema for one skill type's config."""
    from ..runtime.skill_types import get_config_schema

    try:
        return get_config_schema(type_id)
    except KeyError:
        raise _fail("WORKER_SKILL_TYPE_UNKNOWN", msg=type_id)


@router.get("/capabilities")
async def list_capabilities_catalog(_p: Principal = Depends(current_principal)) -> list[dict]:
    """The read-only GLOBAL capability catalog (``{name, description, risk_level}``).

    Shared with the admin catalog via ``capabilities_catalog.list_capabilities`` —
    not duplicated here. Read-only metadata, no PII, not tenant-scoped.
    """
    from .capabilities_catalog import list_capabilities

    return list_capabilities()
