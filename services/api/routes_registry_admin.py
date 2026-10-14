"""Registry catalog API — builder kinds + tool/archetype/capability metadata
(sot-closeout A1, §3 Part A + §5 aggressive migrate).

Closes the remaining hardcoded BE registries by exposing them via API:

  * ``GET  /builder/kinds``           — op/ac/step kinds READ FROM the agent-spec
    validator's own definitions (SoT = the code validator; NOT a DB table). Any
    authed caller, so the FE builder palette stops hardcoding.
  * ``GET  /admin/tools``             — list built-in tool METADATA (DB-backed)
  * ``PUT  /admin/tools/{name}``      — edit a tool's metadata (admin, audited)
  * ``GET  /admin/archetypes``        — list base-archetype METADATA (DB-backed)
  * ``PUT  /admin/archetypes/{id}``   — edit archetype metadata (admin, audited)
  * ``GET  /admin/capabilities``      — list the capability catalog (data)

KEEP-CODE: only the EDITABLE METADATA is admin-tunable — the tool HANDLERS, the
archetype config_schema / validation semantics, the DelegationLevel enum and the
builder-kind contract stay in code. Writes are deny-by-default, gated to the
``tools.admin`` / ``archetypes.admin`` permission, and emit an audit event from the
verified identity.
"""
from __future__ import annotations

import logging

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from .auth import Principal, current_principal, require_permission

logger = logging.getLogger("agentops.api.routes_registry_admin")

router = APIRouter(tags=["registry-admin"])


def _get_store():
    from .app import get_store
    return get_store()


# ── Builder palette kinds (SoT = the code validator) ─────────────────────────

@router.get("/builder/kinds")
async def builder_kinds(p: Principal = Depends(current_principal)) -> dict:
    """Return ``{op_kinds, ac_kinds, step_types}`` read from the agent-spec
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


# ── Archetype catalog METADATA (validation semantics stay code) ──────────────

class UpdateArchetypeBody(BaseModel):
    label: str | None = None          # VN (Tổ/Team) display label
    label_en: str | None = None       # EN (Tổ/Team) display label (R-7)
    delegation_level: int | None = None
    default_tools: list[str] | None = None
    enabled: bool | None = None


@router.get("/admin/archetypes")
async def admin_list_archetypes(
    p: Principal = Depends(require_permission("archetypes.admin")),
) -> dict:
    """List the base archetypes' editable METADATA (DB-backed). The config_schema /
    validation semantics are code and are NOT returned here."""
    from ..runtime.agent_types import archetype_store
    items = archetype_store.list_archetypes()
    return {"archetypes": items, "count": len(items)}


@router.put("/admin/archetypes/{type_id}")
async def admin_update_archetype(
    type_id: str, body: UpdateArchetypeBody,
    p: Principal = Depends(require_permission("archetypes.admin")),
) -> dict:
    """Edit an archetype's METADATA (label/delegation_level/default_tools/enabled).
    The config_schema / validation semantics are never editable. 404 if unknown,
    422 on bad input. Audited."""
    from ..runtime.agent_types import archetype_store
    from ..runtime.agent_types.archetype_store import (
        ArchetypeNotFoundError, ArchetypeValidationError,
    )
    fields = body.model_dump(exclude_none=True)
    if not fields:
        raise HTTPException(422, {"error": "VALIDATION_ERROR",
                                  "message": "no fields to update"})
    try:
        updated = archetype_store.update_archetype(type_id, updated_by=p.username, **fields)
    except ArchetypeValidationError as exc:
        raise HTTPException(422, {"error": "VALIDATION_ERROR", "message": str(exc)})
    except ArchetypeNotFoundError:
        raise HTTPException(404, {"error": "ARCHETYPE_NOT_FOUND"})
    # Re-overlay the edited metadata onto the live agent_types registry.
    try:
        archetype_store.seed_and_load_registry()
    except Exception as exc:  # noqa: BLE001 - overlay refresh is best-effort
        logger.warning("archetype registry re-overlay after edit failed: %s", exc)
    _get_store().audit(
        event_type="admin.archetype.updated", actor=p.username,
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
    the live agent registry on any DB error (fail-safe — never empty).

    The read logic lives in ``capabilities_catalog.list_capabilities`` so the admin
    and the non-admin (``GET /capabilities``) catalogs share ONE implementation."""
    from .capabilities_catalog import list_capabilities
    items = list_capabilities()
    return {"capabilities": items, "count": len(items)}
