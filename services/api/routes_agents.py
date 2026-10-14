"""Agent catalog — /agents/* routes.

Extracted from app.py: CRUD for agents, archetypes, capabilities.
"""
from __future__ import annotations

import logging
from datetime import datetime
from uuid import uuid4
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from .auth import Principal, current_principal
from .errors import canonical_errors, workflow_problem

logger = logging.getLogger("agentops.api.routes_agents")

router = APIRouter(tags=["agents"])


def _get_store():
    from .app import get_store
    return get_store()


# ── Models ───────────────────────────────────────────────────────────────────

class AgentCreateBody(BaseModel):
    display_name: str
    # ``archetype`` holds the archetype (the config-schema key + the taxonomy SoT). The
    # vestigial ``type_id`` field is retired — it always shadowed ``archetype``.
    archetype: str = "action"
    owner_role: str = ""
    description: str = ""
    config: dict = {}
    risk_level: str = "normal"


class AgentUpdateBody(BaseModel):
    display_name: str | None = None
    archetype: str | None = None
    owner_role: str | None = None
    description: str | None = None
    config: dict | None = None
    risk_level: str | None = None


class AgentConfigBody(BaseModel):
    config: dict


# ── Endpoints ────────────────────────────────────────────────────────────────

@router.get("/archetypes")
async def list_agent_types(_p: Principal = Depends(current_principal)) -> list[dict]:
    """Return all registered agent types with config schemas.

    intake-opchain-ux R-5/R-7: each type is enriched with its CATEGORY ("Phòng")
    display label (``category_label`` vi / ``category_label_en``) resolved from the
    editable category-label SoT, so the FE can render "Tổ <archetype> · Phòng
    <category>" per op-chain step from EDITABLE labels (never a hardcoded level word /
    raw id) — including BEFORE a dry-run stamps the agent_spec."""
    from ..runtime.agent_types import list_archetypes
    from ..runtime.agent_types.category_labels import get_category_label

    out: list[dict] = []
    for t in list_archetypes():
        cat = t.get("category")
        enriched = dict(t)
        if cat:
            enriched["category_label"] = get_category_label(str(cat), locale="vi")
            enriched["category_label_en"] = get_category_label(str(cat), locale="en")
        out.append(enriched)
    return out


@router.get("/archetypes/{type_id}/config-schema")
async def get_agent_type_config_schema(type_id: str, _p: Principal = Depends(current_principal)) -> dict:
    """Return JSON Schema for a specific agent type's config."""
    from ..runtime.agent_types import get_config_schema
    try:
        return get_config_schema(type_id)
    except KeyError:
        raise HTTPException(404, f"Agent type '{type_id}' not found")


@router.get("/agents")
async def list_agents_catalog(_p: Principal = Depends(current_principal)) -> list[dict]:
    """Return all registered agents from DB."""
    store = _get_store()
    with store._conn() as c:
        rows = store._fetchall(
            c, "SELECT agent_id, display_name, archetype, owner_role, version, status, "
               "risk_level, config_json, description "
               "FROM agents WHERE status != 'archived' ORDER BY display_name")
    return [store._row(r, json_cols=["config_json"]) or {} for r in rows]


@router.get("/agents/{agent_id}")
async def get_agent_catalog(agent_id: str, _p: Principal = Depends(current_principal)) -> dict:
    """Return a single agent by ID with full config."""
    store = _get_store()
    with store._conn() as c:
        row = store._fetchone(c, "SELECT * FROM agents WHERE agent_id=%s", (agent_id,))
    result = store._row(row, json_cols=["config_json", "retry_policy"])
    if not result:
        raise workflow_problem(
            "AGENT_NOT_FOUND",
            detail=f"Agent '{agent_id}' không tìm thấy.",
            detail_en=f"Agent '{agent_id}' was not found.",
            resolution="Kiểm tra lại ID agent hoặc chọn agent khác từ danh sách.",
            resolution_en="Check the agent ID or select a different agent from the catalog.",
            scope="agent_catalog", phase="catalog",
            phase_label="Catalog agent", phase_label_en="Agent catalog",
            step_name="Xem agent", step_name_en="View agent",
            step_task="Tìm agent trong catalog.",
            step_task_en="Look up an agent in the catalog.",
            resource_id=agent_id,
        )
    return result


@router.post("/agents")
@canonical_errors("AGENT_NAME_INVALID", "AGENT_ARCHETYPE_UNKNOWN", "AGENT_CONFIG_INVALID", "AGENT_DUPLICATE")
async def create_agent(body: AgentCreateBody, p: Principal = Depends(current_principal)) -> dict:
    """Create a new agent. Name must start with 'An ' and be unique."""
    store = _get_store()
    if not body.display_name.startswith("An "):
        raise workflow_problem(
            "AGENT_NAME_INVALID",
            detail="Tên agent phải bắt đầu bằng 'An '.",
            detail_en="Agent display name must start with 'An '.",
            resolution="Đặt tên agent theo định dạng 'An <tên>', ví dụ: 'An Kết xuất báo cáo'.",
            resolution_en="Name the agent using the format 'An <name>', for example: 'An Report Export'.",
            scope="agent_catalog", phase="catalog",
            phase_label="Catalog agent", phase_label_en="Agent catalog",
            step_name="Tạo agent", step_name_en="Create agent",
            step_task="Đặt tên và cấu hình agent mới.",
            step_task_en="Name and configure the new agent.",
            field="display_name",
        )
    from ..runtime.agent_types import get_config_schema
    import jsonschema
    try:
        schema = get_config_schema(body.archetype)
        jsonschema.validate(body.config, schema)
    except KeyError:
        raise workflow_problem(
            "AGENT_ARCHETYPE_UNKNOWN",
            detail=f"Loại agent '{body.archetype}' không tồn tại trong registry.",
            detail_en=f"Agent archetype '{body.archetype}' is not registered.",
            resolution="Chọn một loại agent hợp lệ từ danh sách archetype.",
            resolution_en="Select a valid agent archetype from the available list.",
            scope="agent_catalog", phase="catalog",
            phase_label="Catalog agent", phase_label_en="Agent catalog",
            step_name="Tạo agent", step_name_en="Create agent",
            step_task="Chọn loại agent hợp lệ.",
            step_task_en="Select a valid agent type.",
            field="archetype",
        )
    except jsonschema.ValidationError as e:
        raise workflow_problem(
            "AGENT_CONFIG_INVALID",
            detail=f"Cấu hình agent không hợp lệ: {e.message}",
            detail_en=f"Agent configuration is invalid: {e.message}",
            resolution="Kiểm tra lại cấu hình và sửa các trường không hợp lệ.",
            resolution_en="Review the configuration and correct the invalid fields.",
            scope="agent_catalog", phase="catalog",
            phase_label="Catalog agent", phase_label_en="Agent catalog",
            step_name="Tạo agent", step_name_en="Create agent",
            step_task="Nhập cấu hình hợp lệ cho agent.",
            step_task_en="Enter a valid configuration for the agent.",
            field="config",
        )
    with store._conn() as c:
        existing = store._fetchone(
            c, "SELECT agent_id FROM agents WHERE LOWER(display_name)=LOWER(%s) AND status!='archived'",
            (body.display_name,))
    if existing:
        raise workflow_problem(
            "AGENT_DUPLICATE",
            detail=f"Agent với tên '{body.display_name}' đã tồn tại.",
            detail_en=f"An agent named '{body.display_name}' already exists.",
            resolution="Chọn tên khác cho agent.",
            resolution_en="Choose a different name for the agent.",
            scope="agent_catalog", phase="catalog",
            phase_label="Catalog agent", phase_label_en="Agent catalog",
            step_name="Tạo agent", step_name_en="Create agent",
            step_task="Đặt tên duy nhất cho agent.",
            step_task_en="Give the agent a unique name.",
            field="display_name",
        )
    agent_id = f"agent_{uuid4().hex[:12]}"
    now = datetime.now(ZoneInfo("Asia/Ho_Chi_Minh"))
    with store._conn() as c:
        store._exec(c,
            "INSERT INTO agents (agent_id, display_name, archetype, owner_role, version, status, "
            "risk_level, config_json, description, created_at, updated_at) "
            "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
            (agent_id, body.display_name, body.archetype, body.owner_role,
             "1.0.0", "active", body.risk_level, store._json(body.config),
             body.description, now, now))
    return {"agent_id": agent_id, "display_name": body.display_name, "status": "active"}


@router.put("/agents/{agent_id}")
@canonical_errors("AGENT_NOT_FOUND", "AGENT_NAME_INVALID", "AGENT_ARCHETYPE_UNKNOWN", "AGENT_CONFIG_INVALID")
async def update_agent(agent_id: str, body: AgentUpdateBody, p: Principal = Depends(current_principal)) -> dict:
    """Update an agent."""
    store = _get_store()
    with store._conn() as c:
        row = store._fetchone(c, "SELECT agent_id, archetype FROM agents WHERE agent_id=%s", (agent_id,))
    if not row:
        raise workflow_problem(
            "AGENT_NOT_FOUND",
            detail=f"Agent '{agent_id}' không tìm thấy.",
            detail_en=f"Agent '{agent_id}' was not found.",
            resolution="Kiểm tra lại ID agent.",
            resolution_en="Check the agent ID.",
            scope="agent_catalog", phase="catalog",
            phase_label="Catalog agent", phase_label_en="Agent catalog",
            step_name="Cập nhật agent", step_name_en="Update agent",
            step_task="Tìm agent cần cập nhật.",
            step_task_en="Find the agent to update.",
            resource_id=agent_id,
        )
    existing = dict(row)
    if body.display_name is not None and not body.display_name.startswith("An "):
        raise workflow_problem(
            "AGENT_NAME_INVALID",
            detail="Tên agent phải bắt đầu bằng 'An '.",
            detail_en="Agent display name must start with 'An '.",
            resolution="Đặt tên agent theo định dạng 'An <tên>'.",
            resolution_en="Name the agent using the format 'An <name>'.",
            scope="agent_catalog", phase="catalog",
            phase_label="Catalog agent", phase_label_en="Agent catalog",
            step_name="Cập nhật agent", step_name_en="Update agent",
            step_task="Đặt tên hợp lệ cho agent.",
            step_task_en="Set a valid name for the agent.",
            resource_id=agent_id, field="display_name",
        )
    archetype = body.archetype or existing.get("archetype", "action")
    if body.config is not None:
        from ..runtime.agent_types import get_config_schema
        import jsonschema
        try:
            schema = get_config_schema(archetype)
            jsonschema.validate(body.config, schema)
        except KeyError:
            raise workflow_problem(
                "AGENT_ARCHETYPE_UNKNOWN",
                detail=f"Loại agent '{archetype}' không tồn tại.",
                detail_en=f"Agent archetype '{archetype}' is not registered.",
                resolution="Chọn một loại agent hợp lệ.",
                resolution_en="Select a valid agent archetype.",
                scope="agent_catalog", phase="catalog",
                phase_label="Catalog agent", phase_label_en="Agent catalog",
                step_name="Cập nhật agent", step_name_en="Update agent",
                step_task="Chọn loại agent hợp lệ.",
                step_task_en="Select a valid agent type.",
                resource_id=agent_id, field="archetype",
            )
        except jsonschema.ValidationError as e:
            raise workflow_problem(
                "AGENT_CONFIG_INVALID",
                detail=f"Cấu hình agent không hợp lệ: {e.message}",
                detail_en=f"Agent configuration is invalid: {e.message}",
                resolution="Kiểm tra lại cấu hình.",
                resolution_en="Review the configuration.",
                scope="agent_catalog", phase="catalog",
                phase_label="Catalog agent", phase_label_en="Agent catalog",
                step_name="Cập nhật agent", step_name_en="Update agent",
                step_task="Nhập cấu hình hợp lệ.",
                step_task_en="Enter a valid configuration.",
                resource_id=agent_id, field="config",
            )
    sets, params = [], []
    if body.display_name is not None:
        sets.append("display_name=%s")
        params.append(body.display_name)
    if body.archetype is not None:
        sets.append("archetype=%s")
        params.append(body.archetype)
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
    params.append(agent_id)
    sql = f"UPDATE agents SET {', '.join(sets)} WHERE agent_id=%s"
    with store._conn() as c:
        store._exec(c, sql, tuple(params))
    return {"agent_id": agent_id, "updated": True}


@router.put("/agents/{agent_id}/config")
@canonical_errors("AGENT_NOT_FOUND", "AGENT_ARCHETYPE_UNKNOWN", "AGENT_CONFIG_INVALID")
async def update_agent_config(agent_id: str, body: AgentConfigBody, p: Principal = Depends(current_principal)) -> dict:
    """Update only the config_json of an agent."""
    store = _get_store()
    with store._conn() as c:
        row = store._fetchone(c, "SELECT agent_id, archetype FROM agents WHERE agent_id=%s", (agent_id,))
    if not row:
        raise workflow_problem(
            "AGENT_NOT_FOUND",
            detail=f"Agent '{agent_id}' không tìm thấy.",
            detail_en=f"Agent '{agent_id}' was not found.",
            resolution="Kiểm tra lại ID agent.",
            resolution_en="Check the agent ID.",
            scope="agent_catalog", phase="catalog",
            phase_label="Catalog agent", phase_label_en="Agent catalog",
            step_name="Cập nhật cấu hình", step_name_en="Update config",
            step_task="Tìm agent cần cập nhật cấu hình.",
            step_task_en="Find the agent to update.",
            resource_id=agent_id,
        )
    archetype = dict(row).get("archetype", "action")
    from ..runtime.agent_types import get_config_schema
    import jsonschema
    try:
        schema = get_config_schema(archetype)
        jsonschema.validate(body.config, schema)
    except KeyError:
        raise workflow_problem(
            "AGENT_ARCHETYPE_UNKNOWN",
            detail=f"Loại agent '{archetype}' không tồn tại.",
            detail_en=f"Agent archetype '{archetype}' is not registered.",
            resolution="Liên hệ quản trị viên để kiểm tra registry archetype.",
            resolution_en="Contact an administrator to check the archetype registry.",
            scope="agent_catalog", phase="catalog",
            phase_label="Catalog agent", phase_label_en="Agent catalog",
            step_name="Cập nhật cấu hình", step_name_en="Update config",
            step_task="Xác minh loại agent hợp lệ.",
            step_task_en="Verify the agent type is valid.",
            resource_id=agent_id,
        )
    except jsonschema.ValidationError as e:
        raise workflow_problem(
            "AGENT_CONFIG_INVALID",
            detail=f"Cấu hình agent không hợp lệ: {e.message}",
            detail_en=f"Agent configuration is invalid: {e.message}",
            resolution="Kiểm tra lại cấu hình theo schema của loại agent này.",
            resolution_en="Review the configuration against this agent type's schema.",
            scope="agent_catalog", phase="catalog",
            phase_label="Catalog agent", phase_label_en="Agent catalog",
            step_name="Cập nhật cấu hình", step_name_en="Update config",
            step_task="Nhập cấu hình hợp lệ.",
            step_task_en="Enter a valid configuration.",
            resource_id=agent_id, field="config",
        )
    now = datetime.now(ZoneInfo("Asia/Ho_Chi_Minh"))
    with store._conn() as c:
        store._exec(c, "UPDATE agents SET config_json=%s, updated_at=%s WHERE agent_id=%s",
                     (store._json(body.config), now, agent_id))
    return {"agent_id": agent_id, "config_updated": True}


@router.delete("/agents/{agent_id}")
@canonical_errors("AGENT_NOT_FOUND")
async def delete_agent(agent_id: str, p: Principal = Depends(current_principal)) -> dict:
    """Soft-delete: set status=archived."""
    store = _get_store()
    with store._conn() as c:
        row = store._fetchone(c, "SELECT agent_id FROM agents WHERE agent_id=%s", (agent_id,))
    if not row:
        raise workflow_problem(
            "AGENT_NOT_FOUND",
            detail=f"Agent '{agent_id}' không tìm thấy.",
            detail_en=f"Agent '{agent_id}' was not found.",
            resolution="Kiểm tra lại ID agent.",
            resolution_en="Check the agent ID.",
            scope="agent_catalog", phase="catalog",
            phase_label="Catalog agent", phase_label_en="Agent catalog",
            step_name="Xóa agent", step_name_en="Delete agent",
            step_task="Tìm agent cần xóa.",
            step_task_en="Find the agent to delete.",
            resource_id=agent_id,
        )
    now = datetime.now(ZoneInfo("Asia/Ho_Chi_Minh"))
    with store._conn() as c:
        store._exec(c, "UPDATE agents SET status='archived', updated_at=%s WHERE agent_id=%s", (now, agent_id))
    return {"agent_id": agent_id, "status": "archived"}


@router.get("/capabilities")
async def list_capabilities_catalog(_p: Principal = Depends(current_principal)) -> list[dict]:
    """Return the read-only GLOBAL capability catalog (``{name, description,
    risk_level}`` rows) to ANY authenticated caller — so a non-admin proposing a
    new agent type can see the existing capability vocabulary (no PII, not
    tenant-scoped). The read logic is shared with the admin catalog
    (``GET /admin/capabilities``) via ``capabilities_catalog.list_capabilities``;
    it is NOT duplicated here. This widens no write surface — read-only metadata.
    """
    from .capabilities_catalog import list_capabilities
    return list_capabilities()
