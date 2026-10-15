"""Worker catalog — /workers/* routes.

Extracted from app.py: CRUD for workers, skill_types, capabilities.
"""
from __future__ import annotations

import logging
from datetime import datetime
from uuid import uuid4
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from ._worker_skill_type import skill_types_by_worker, with_derived_skill_type
from .auth import Principal, current_principal
from .errors import canonical_errors, workflow_problem

logger = logging.getLogger("agentos.api.routes_workers")

router = APIRouter(tags=["workers"])


def _get_store():
    from .app import get_store
    return get_store()


# ── Models ───────────────────────────────────────────────────────────────────

class WorkerCreateBody(BaseModel):
    display_name: str
    # ``skill_type`` holds the skill_type (the config-schema key + the taxonomy SoT). The
    # vestigial ``type_id`` field is retired — it always shadowed ``skill_type``.
    skill_type: str = "action"
    owner_role: str = ""
    description: str = ""
    config: dict = {}
    risk_level: str = "normal"


class WorkerUpdateBody(BaseModel):
    display_name: str | None = None
    skill_type: str | None = None
    owner_role: str | None = None
    description: str | None = None
    config: dict | None = None
    risk_level: str | None = None


class WorkerConfigBody(BaseModel):
    config: dict


# ── Endpoints ────────────────────────────────────────────────────────────────

@router.get("/skill-types")
async def list_skill_types(_p: Principal = Depends(current_principal)) -> list[dict]:
    """Return all registered worker types with config schemas.

    intake-opchain-ux R-5/R-7: each type is enriched with its CATEGORY ("Phòng")
    display label (``category_label`` vi / ``category_label_en``) resolved from the
    editable category-label SoT, so the FE can render "Tổ <skill_type> · Phòng
    <category>" per op-chain step from EDITABLE labels (never a hardcoded level word /
    raw id) — including BEFORE a dry-run stamps the skill_spec."""
    from ..runtime.skill_types import list_skill_types
    from ..runtime.skill_types.category_labels import get_category_label

    out: list[dict] = []
    for t in list_skill_types():
        cat = t.get("category")
        enriched = dict(t)
        if cat:
            enriched["category_label"] = get_category_label(str(cat), locale="vi")
            enriched["category_label_en"] = get_category_label(str(cat), locale="en")
        out.append(enriched)
    return out


@router.get("/skill-types/{type_id}/config-schema")
async def get_skill_type_config_schema(type_id: str, _p: Principal = Depends(current_principal)) -> dict:
    """Return JSON Schema for a specific worker type's config."""
    from ..runtime.skill_types import get_config_schema
    try:
        return get_config_schema(type_id)
    except KeyError:
        raise HTTPException(404, f"Worker type '{type_id}' not found")


@router.get("/workers")
async def list_workers_catalog(_p: Principal = Depends(current_principal)) -> list[dict]:
    """Return all registered workers from DB."""
    store = _get_store()
    with store._conn() as c:
        rows = store._fetchall(
            c, "SELECT worker_id, display_name, owner_role, version, status, risk_level, "
               "config_json, description FROM workers WHERE status != 'archived' ORDER BY display_name")
    return with_derived_skill_type(store, [store._row(r, json_cols=["config_json"]) or {} for r in rows])


@router.get("/workers/{worker_id}")
async def get_worker_catalog(worker_id: str, _p: Principal = Depends(current_principal)) -> dict:
    """Return a single worker by ID with full config."""
    store = _get_store()
    with store._conn() as c:
        row = store._fetchone(c, "SELECT * FROM workers WHERE worker_id=%s", (worker_id,))
    result = store._row(row, json_cols=["config_json", "retry_policy"])
    if result:
        with_derived_skill_type(store, [result])
    else:
        raise workflow_problem(
            "WORKER_NOT_FOUND",
            detail=f"Worker '{worker_id}' không tìm thấy.",
            detail_en=f"Worker '{worker_id}' was not found.",
            resolution="Kiểm tra lại ID worker hoặc chọn worker khác từ danh sách.",
            resolution_en="Check the worker ID or select a different worker from the catalog.",
            scope="worker_catalog", phase="catalog",
            phase_label="Catalog worker", phase_label_en="Worker catalog",
            step_name="Xem worker", step_name_en="View worker",
            step_task="Tìm worker trong catalog.",
            step_task_en="Look up a worker in the catalog.",
            resource_id=worker_id,
        )
    return result


@router.post("/workers")
@canonical_errors("WORKER_NAME_INVALID", "WORKER_SKILL_TYPE_UNKNOWN", "WORKER_CONFIG_INVALID", "WORKER_DUPLICATE")
async def create_worker(body: WorkerCreateBody, p: Principal = Depends(current_principal)) -> dict:
    """Create a new worker. Name must start with 'An ' and be unique."""
    store = _get_store()
    if not body.display_name.startswith("An "):
        raise workflow_problem(
            "WORKER_NAME_INVALID",
            detail="Tên worker phải bắt đầu bằng 'An '.",
            detail_en="Worker display name must start with 'An '.",
            resolution="Đặt tên worker theo định dạng 'An <tên>', ví dụ: 'An Kết xuất báo cáo'.",
            resolution_en="Name the worker using the format 'An <name>', for example: 'An Report Export'.",
            scope="worker_catalog", phase="catalog",
            phase_label="Catalog worker", phase_label_en="Worker catalog",
            step_name="Tạo worker", step_name_en="Create worker",
            step_task="Đặt tên và cấu hình worker mới.",
            step_task_en="Name and configure the new worker.",
            field="display_name",
        )
    from ..runtime.skill_types import get_config_schema
    import jsonschema
    try:
        schema = get_config_schema(body.skill_type)
        jsonschema.validate(body.config, schema)
    except KeyError:
        raise workflow_problem(
            "WORKER_SKILL_TYPE_UNKNOWN",
            detail=f"Loại worker '{body.skill_type}' không tồn tại trong registry.",
            detail_en=f"Worker skill_type '{body.skill_type}' is not registered.",
            resolution="Chọn một loại worker hợp lệ từ danh sách skill_type.",
            resolution_en="Select a valid worker skill_type from the available list.",
            scope="worker_catalog", phase="catalog",
            phase_label="Catalog worker", phase_label_en="Worker catalog",
            step_name="Tạo worker", step_name_en="Create worker",
            step_task="Chọn loại worker hợp lệ.",
            step_task_en="Select a valid worker type.",
            field="skill_type",
        )
    except jsonschema.ValidationError as e:
        raise workflow_problem(
            "WORKER_CONFIG_INVALID",
            detail=f"Cấu hình worker không hợp lệ: {e.message}",
            detail_en=f"Worker configuration is invalid: {e.message}",
            resolution="Kiểm tra lại cấu hình và sửa các trường không hợp lệ.",
            resolution_en="Review the configuration and correct the invalid fields.",
            scope="worker_catalog", phase="catalog",
            phase_label="Catalog worker", phase_label_en="Worker catalog",
            step_name="Tạo worker", step_name_en="Create worker",
            step_task="Nhập cấu hình hợp lệ cho worker.",
            step_task_en="Enter a valid configuration for the worker.",
            field="config",
        )
    with store._conn() as c:
        existing = store._fetchone(
            c, "SELECT worker_id FROM workers WHERE LOWER(display_name)=LOWER(%s) AND status!='archived'",
            (body.display_name,))
    if existing:
        raise workflow_problem(
            "WORKER_DUPLICATE",
            detail=f"Worker với tên '{body.display_name}' đã tồn tại.",
            detail_en=f"A worker named '{body.display_name}' already exists.",
            resolution="Chọn tên khác cho worker.",
            resolution_en="Choose a different name for the worker.",
            scope="worker_catalog", phase="catalog",
            phase_label="Catalog worker", phase_label_en="Worker catalog",
            step_name="Tạo worker", step_name_en="Create worker",
            step_task="Đặt tên duy nhất cho worker.",
            step_task_en="Give the worker a unique name.",
            field="display_name",
        )
    worker_id = f"worker_{uuid4().hex[:12]}"
    now = datetime.now(ZoneInfo("Asia/Ho_Chi_Minh"))
    with store._conn() as c:
        store._exec(c,
            "INSERT INTO workers (worker_id, display_name, owner_role, version, status, "
            "risk_level, config_json, description, created_at, updated_at) "
            "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
            (worker_id, body.display_name, body.owner_role,
             "1.0.0", "active", body.risk_level, store._json(body.config),
             body.description, now, now))
    return {"worker_id": worker_id, "display_name": body.display_name, "status": "active"}


@router.put("/workers/{worker_id}")
@canonical_errors("WORKER_NOT_FOUND", "WORKER_NAME_INVALID", "WORKER_SKILL_TYPE_UNKNOWN", "WORKER_CONFIG_INVALID")
async def update_worker(worker_id: str, body: WorkerUpdateBody, p: Principal = Depends(current_principal)) -> dict:
    """Update a worker."""
    store = _get_store()
    with store._conn() as c:
        row = store._fetchone(c, "SELECT worker_id FROM workers WHERE worker_id=%s", (worker_id,))
    if not row:
        raise workflow_problem(
            "WORKER_NOT_FOUND",
            detail=f"Worker '{worker_id}' không tìm thấy.",
            detail_en=f"Worker '{worker_id}' was not found.",
            resolution="Kiểm tra lại ID worker.",
            resolution_en="Check the worker ID.",
            scope="worker_catalog", phase="catalog",
            phase_label="Catalog worker", phase_label_en="Worker catalog",
            step_name="Cập nhật worker", step_name_en="Update worker",
            step_task="Tìm worker cần cập nhật.",
            step_task_en="Find the worker to update.",
            resource_id=worker_id,
        )
    existing = dict(row) | {"skill_type": skill_types_by_worker(store, [worker_id]).get(worker_id, "")}
    if body.display_name is not None and not body.display_name.startswith("An "):
        raise workflow_problem(
            "WORKER_NAME_INVALID",
            detail="Tên worker phải bắt đầu bằng 'An '.",
            detail_en="Worker display name must start with 'An '.",
            resolution="Đặt tên worker theo định dạng 'An <tên>'.",
            resolution_en="Name the worker using the format 'An <name>'.",
            scope="worker_catalog", phase="catalog",
            phase_label="Catalog worker", phase_label_en="Worker catalog",
            step_name="Cập nhật worker", step_name_en="Update worker",
            step_task="Đặt tên hợp lệ cho worker.",
            step_task_en="Set a valid name for the worker.",
            resource_id=worker_id, field="display_name",
        )
    skill_type = body.skill_type or existing.get("skill_type", "action")
    if body.config is not None:
        from ..runtime.skill_types import get_config_schema
        import jsonschema
        try:
            schema = get_config_schema(skill_type)
            jsonschema.validate(body.config, schema)
        except KeyError:
            raise workflow_problem(
                "WORKER_SKILL_TYPE_UNKNOWN",
                detail=f"Loại worker '{skill_type}' không tồn tại.",
                detail_en=f"Worker skill_type '{skill_type}' is not registered.",
                resolution="Chọn một loại worker hợp lệ.",
                resolution_en="Select a valid worker skill_type.",
                scope="worker_catalog", phase="catalog",
                phase_label="Catalog worker", phase_label_en="Worker catalog",
                step_name="Cập nhật worker", step_name_en="Update worker",
                step_task="Chọn loại worker hợp lệ.",
                step_task_en="Select a valid worker type.",
                resource_id=worker_id, field="skill_type",
            )
        except jsonschema.ValidationError as e:
            raise workflow_problem(
                "WORKER_CONFIG_INVALID",
                detail=f"Cấu hình worker không hợp lệ: {e.message}",
                detail_en=f"Worker configuration is invalid: {e.message}",
                resolution="Kiểm tra lại cấu hình.",
                resolution_en="Review the configuration.",
                scope="worker_catalog", phase="catalog",
                phase_label="Catalog worker", phase_label_en="Worker catalog",
                step_name="Cập nhật worker", step_name_en="Update worker",
                step_task="Nhập cấu hình hợp lệ.",
                step_task_en="Enter a valid configuration.",
                resource_id=worker_id, field="config",
            )
    sets, params = [], []
    if body.display_name is not None:
        sets.append("display_name=%s")
        params.append(body.display_name)
    # ``skill_type`` is NOT a column — see ``_worker_skill_type`` (derived on read).
    if body.owner_role is not None:
        sets.append("owner_role=%s")
        params.append(body.owner_role)
    if body.description is not None:
        sets.append("description=%s")
        params.append(body.description)
    if body.config is not None:
        sets.append("config_json=%s")
        params.append(store._json(body.config))
    if body.risk_level is not None:
        sets.append("risk_level=%s")
        params.append(body.risk_level)
    if not sets:
        raise HTTPException(400, "nothing to update")
    now = datetime.now(ZoneInfo("Asia/Ho_Chi_Minh"))
    sets.append("updated_at=%s")
    params.append(now)
    params.append(worker_id)
    sql = f"UPDATE workers SET {', '.join(sets)} WHERE worker_id=%s"
    with store._conn() as c:
        store._exec(c, sql, tuple(params))
    return {"worker_id": worker_id, "updated": True}


@router.put("/workers/{worker_id}/config")
@canonical_errors("WORKER_NOT_FOUND", "WORKER_SKILL_TYPE_UNKNOWN", "WORKER_CONFIG_INVALID")
async def update_worker_config(worker_id: str, body: WorkerConfigBody, p: Principal = Depends(current_principal)) -> dict:
    """Update only the config_json of a worker."""
    store = _get_store()
    with store._conn() as c:
        row = store._fetchone(c, "SELECT worker_id FROM workers WHERE worker_id=%s", (worker_id,))
    if not row:
        raise workflow_problem(
            "WORKER_NOT_FOUND",
            detail=f"Worker '{worker_id}' không tìm thấy.",
            detail_en=f"Worker '{worker_id}' was not found.",
            resolution="Kiểm tra lại ID worker.",
            resolution_en="Check the worker ID.",
            scope="worker_catalog", phase="catalog",
            phase_label="Catalog worker", phase_label_en="Worker catalog",
            step_name="Cập nhật cấu hình", step_name_en="Update config",
            step_task="Tìm worker cần cập nhật cấu hình.",
            step_task_en="Find the worker to update.",
            resource_id=worker_id,
        )
    skill_type = skill_types_by_worker(store, [worker_id]).get(worker_id) or "action"
    from ..runtime.skill_types import get_config_schema
    import jsonschema
    try:
        schema = get_config_schema(skill_type)
        jsonschema.validate(body.config, schema)
    except KeyError:
        raise workflow_problem(
            "WORKER_SKILL_TYPE_UNKNOWN",
            detail=f"Loại worker '{skill_type}' không tồn tại.",
            detail_en=f"Worker skill_type '{skill_type}' is not registered.",
            resolution="Liên hệ quản trị viên để kiểm tra registry skill_type.",
            resolution_en="Contact an administrator to check the skill_type registry.",
            scope="worker_catalog", phase="catalog",
            phase_label="Catalog worker", phase_label_en="Worker catalog",
            step_name="Cập nhật cấu hình", step_name_en="Update config",
            step_task="Xác minh loại worker hợp lệ.",
            step_task_en="Verify the worker type is valid.",
            resource_id=worker_id,
        )
    except jsonschema.ValidationError as e:
        raise workflow_problem(
            "WORKER_CONFIG_INVALID",
            detail=f"Cấu hình worker không hợp lệ: {e.message}",
            detail_en=f"Worker configuration is invalid: {e.message}",
            resolution="Kiểm tra lại cấu hình theo schema của loại worker này.",
            resolution_en="Review the configuration against this worker type's schema.",
            scope="worker_catalog", phase="catalog",
            phase_label="Catalog worker", phase_label_en="Worker catalog",
            step_name="Cập nhật cấu hình", step_name_en="Update config",
            step_task="Nhập cấu hình hợp lệ.",
            step_task_en="Enter a valid configuration.",
            resource_id=worker_id, field="config",
        )
    now = datetime.now(ZoneInfo("Asia/Ho_Chi_Minh"))
    with store._conn() as c:
        store._exec(c, "UPDATE workers SET config_json=%s, updated_at=%s WHERE worker_id=%s",
                     (store._json(body.config), now, worker_id))
    return {"worker_id": worker_id, "config_updated": True}


@router.delete("/workers/{worker_id}")
@canonical_errors("WORKER_NOT_FOUND")
async def delete_worker(worker_id: str, p: Principal = Depends(current_principal)) -> dict:
    """Soft-delete: set status=archived."""
    store = _get_store()
    with store._conn() as c:
        row = store._fetchone(c, "SELECT worker_id FROM workers WHERE worker_id=%s", (worker_id,))
    if not row:
        raise workflow_problem(
            "WORKER_NOT_FOUND",
            detail=f"Worker '{worker_id}' không tìm thấy.",
            detail_en=f"Worker '{worker_id}' was not found.",
            resolution="Kiểm tra lại ID worker.",
            resolution_en="Check the worker ID.",
            scope="worker_catalog", phase="catalog",
            phase_label="Catalog worker", phase_label_en="Worker catalog",
            step_name="Xóa worker", step_name_en="Delete worker",
            step_task="Tìm worker cần xóa.",
            step_task_en="Find the worker to delete.",
            resource_id=worker_id,
        )
    now = datetime.now(ZoneInfo("Asia/Ho_Chi_Minh"))
    with store._conn() as c:
        store._exec(c, "UPDATE workers SET status='archived', updated_at=%s WHERE worker_id=%s", (now, worker_id))
    return {"worker_id": worker_id, "status": "archived"}


@router.get("/capabilities")
async def list_capabilities_catalog(_p: Principal = Depends(current_principal)) -> list[dict]:
    """Return the read-only GLOBAL capability catalog (``{name, description,
    risk_level}`` rows) to ANY authenticated caller — so a non-admin proposing a
    new worker type can see the existing capability vocabulary (no PII, not
    tenant-scoped). The read logic is shared with the admin catalog
    (``GET /admin/capabilities``) via ``capabilities_catalog.list_capabilities``;
    it is NOT duplicated here. This widens no write surface — read-only metadata.
    """
    from .capabilities_catalog import list_capabilities
    return list_capabilities()
