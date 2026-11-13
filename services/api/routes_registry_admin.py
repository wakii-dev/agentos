"""Registry catalog API — builder kinds + tool/skill_type/capability metadata
(sot-closeout A1, §3 Part A + §5 aggressive migrate).

Closes the remaining hardcoded BE registries by exposing them via API:

  * ``GET  /builder/kinds``           — op/ac/step kinds READ FROM the worker-spec
    validator's own definitions (SoT = the code validator; NOT a DB table). Any
    authed caller, so the FE builder palette stops hardcoding.
  * ``GET  /admin/tools``             — list built-in tool METADATA (DB-backed)
  * ``PUT  /admin/tools/{name}``      — edit a tool's metadata (admin, audited)
  * ``GET  /admin/skill-types``        — list base-skill_type METADATA (DB-backed)
  * ``PUT  /admin/skill-types/{id}``   — edit skill_type metadata (admin, audited)
  * ``GET  /admin/capabilities``      — list the capability catalog (data)

KEEP-CODE: only the EDITABLE METADATA is admin-tunable — the tool HANDLERS, the
skill_type config_schema / validation semantics, the DelegationLevel enum and the
builder-kind contract stay in code. Writes are deny-by-default, gated to the
``tools.admin`` / ``skill_types.admin`` permission, and emit an audit event from the
verified identity.
"""
from __future__ import annotations

import logging

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from .auth import Principal, current_principal, require_permission

logger = logging.getLogger("agentos.api.routes_registry_admin")

router = APIRouter(tags=["registry-admin"])


def _get_store():
    from .app import get_store
    return get_store()


# ── Builder palette kinds (SoT = the code validator) ─────────────────────────

@router.get("/builder/kinds")
async def builder_kinds(p: Principal = Depends(current_principal)) -> dict:
    """Return ``{op_kinds, ac_kinds, step_types}`` read from the worker-spec
    validator's own schema/code definitions. Any authenticated caller — the FE
    builder palette consumes this instead of hardcoding the lists."""
    from ..runtime.specs.kinds import builder_kinds as _builder_kinds
    return _builder_kinds()


# ── Tool catalog METADATA (handlers stay code) ───────────────────────────────

class UpdateToolBody(BaseModel):
    description: str | None = None
    risk_level: str | None = None
    delegation_level: str | None = None
    enabled: bool | None = None


@router.get("/admin/tools")
async def admin_list_tools(
    p: Principal = Depends(require_permission("tools.admin")),
) -> dict:
    """List the built-in tools' editable METADATA (DB-backed). The handlers + JSON
    schemas are code and are NOT returned here."""
    from ..runtime.tools import tool_catalog_store
    items = tool_catalog_store.list_tools()
    return {"tools": items, "count": len(items)}


@router.put("/admin/tools/{name}")
async def admin_update_tool(
    name: str, body: UpdateToolBody,
    p: Principal = Depends(require_permission("tools.admin")),
) -> dict:
    """Edit a tool's METADATA (description/risk_level/delegation_level/enabled).
    The HANDLER is never editable. 404 if the tool is not in the catalog, 422 on
    bad input. Audited."""
    from ..runtime.tools import tool_catalog_store
    from ..runtime.tools.tool_catalog_store import (
        ToolCatalogNotFoundError, ToolCatalogValidationError,
    )
    fields = body.model_dump(exclude_none=True)
    if not fields:
        raise HTTPException(422, {"error": "VALIDATION_ERROR",
                                  "message": "no fields to update"})
    try:
        updated = tool_catalog_store.update_tool(name, updated_by=p.username, **fields)
    except ToolCatalogValidationError as exc:
        raise HTTPException(422, {"error": "VALIDATION_ERROR", "message": str(exc)})
    except ToolCatalogNotFoundError:
        raise HTTPException(404, {"error": "TOOL_NOT_FOUND"})
    # Re-overlay the edited metadata onto the live registry so the change is live.
    try:
        tool_catalog_store.seed_and_load_registry(_get_store())
    except Exception as exc:  # noqa: BLE001 - overlay refresh is best-effort
        logger.warning("tool registry re-overlay after edit failed: %s", exc)
    _get_store().audit(
        event_type="admin.tool.updated", actor=p.username,
        payload={"name": updated["name"], "fields": sorted(fields.keys())},
    )
    return updated


# ── SkillType catalog METADATA (validation semantics stay code) ──────────────

class UpdateSkillTypeBody(BaseModel):
    label: str | None = None          # VN (Tổ/Team) display label
    label_en: str | None = None       # EN (Tổ/Team) display label (R-7)
    delegation_level: int | None = None
    default_tools: list[str] | None = None
    enabled: bool | None = None


@router.get("/admin/skill-types")
async def admin_list_skill_types(
    p: Principal = Depends(require_permission("skill_types.admin")),
) -> dict:
    """List the base skill_types' editable METADATA (DB-backed). The config_schema /
    validation semantics are code and are NOT returned here."""
    from ..runtime.skill_types import skill_type_store
    items = skill_type_store.list_skill_types()
    return {"skill_types": items, "count": len(items)}


@router.put("/admin/skill-types/{type_id}")
async def admin_update_skill_type(
    type_id: str, body: UpdateSkillTypeBody,
    p: Principal = Depends(require_permission("skill_types.admin")),
) -> dict:
    """Edit a skill_type's METADATA (label/delegation_level/default_tools/enabled).
    The config_schema / validation semantics are never editable. 404 if unknown,
    422 on bad input. Audited."""
    from ..runtime.skill_types import skill_type_store
    from ..runtime.skill_types.skill_type_store import (
        SkillTypeNotFoundError, SkillTypeValidationError,
    )
    fields = body.model_dump(exclude_none=True)
    if not fields:
        raise HTTPException(422, {"error": "VALIDATION_ERROR",
                                  "message": "no fields to update"})
    try:
        updated = skill_type_store.update_skill_type(type_id, updated_by=p.username, **fields)
    except SkillTypeValidationError as exc:
        raise HTTPException(422, {"error": "VALIDATION_ERROR", "message": str(exc)})
    except SkillTypeNotFoundError:
        raise HTTPException(404, {"error": "SKILL_TYPE_NOT_FOUND"})
    # Re-overlay the edited metadata onto the live skill_types registry.
    try:
        skill_type_store.seed_and_load_registry()
    except Exception as exc:  # noqa: BLE001 - overlay refresh is best-effort
        logger.warning("skill_type registry re-overlay after edit failed: %s", exc)
    _get_store().audit(
        event_type="admin.skill_type.updated", actor=p.username,
        payload={"type_id": updated["type_id"], "fields": sorted(fields.keys())},
    )
    return updated


# ── Capability catalog (data) ────────────────────────────────────────────────

@router.get("/admin/capabilities")
async def admin_list_capabilities(
    p: Principal = Depends(require_permission("capabilities.admin")),
) -> dict:
    """List the capability catalog (DB-backed, populated from personas in P2).
    Reads the ``capabilities`` table; falls back to deriving the distinct set from
    the live worker registry on any DB error (fail-safe — never empty).

    The read logic lives in ``capabilities_catalog.list_capabilities`` so the admin
    and the non-admin (``GET /capabilities``) catalogs share ONE implementation."""
    from .capabilities_catalog import list_capabilities
    items = list_capabilities()
    return {"capabilities": items, "count": len(items)}
