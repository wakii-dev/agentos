"""Admin agent-roster API (config-sot-migration P2 / bug B2).

Manages the agent roster that P2 moved to Postgres as the source of truth. The
hardcoded persona rosters are now only the SEED SOURCE + fail-safe fallback; the
live registry is loaded FROM the DB at boot. These endpoints let a platform
admin read and edit that DB-backed roster, writing through to the DB AND
refreshing the in-process registry so the change is live without a restart.

  - ``GET  /admin/agents``              — list all agent definitions (DB-backed)
  - ``POST /admin/agents``              — create an agent definition
  - ``PUT  /admin/agents/{agent_id}``   — update an agent definition

All writes are deny-by-default, gated to ``platform.admin``, validate
``owner_role ∈ VALID_ROLES`` + ``display_name`` (naming rules / banned set /
case-insensitive uniqueness), and emit an audit event from the verified
identity. SQL is parameterised; JSONB never appears here (the agent record is
flat columns + a separate capability link table).
"""
from __future__ import annotations

import logging

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from services.runtime.agent_types import list_archetypes
from services.runtime.agents.registry import (
    _validate_display_name,
    agent_registry,
)

from .auth import VALID_ROLES, Principal, require_permission

logger = logging.getLogger("agentops.api.routes_agents_admin")

router = APIRouter(tags=["agents-admin"])

# config-sot P4 (§3D): the admin gate moved into the DB-overridable RBAC matrix as
# the admin-class permission ``agents.admin`` (default = platform.admin, with
# platform.admin as an un-removable floor). VALID_ROLES is still imported (it
# validates an agent's owner_role on create/update). Code default lives in
# ``permissions.PERMISSIONS``.

# AgentKind removed: the `archetype` request field + DB column now hold an ARCHETYPE
# (agent_types registry type_id, or "" for infra agents). The field name stays `archetype`
# for client back-compat; its accepted VALUES changed (clients now send an archetype).
_VALID_ARCHETYPES = frozenset(t["type_id"] for t in list_archetypes()) | {""}
_VALID_STATUS = frozenset({"active", "disabled", "deprecated"})
_VALID_RISK = frozenset({"normal", "sensitive", "risky_action"})


def _get_store():
    from .app import get_store
    return get_store()


# ── Request bodies ───────────────────────────────────────────────────────────

class CreateAgentBody(BaseModel):
    agent_id: str
    display_name: str = ""
    archetype: str
    capabilities: list[str] = []
    owner_role: str = ""
    risk_level: str = "normal"
    status: str = "active"
    version: str = "1.0.0"


class UpdateAgentBody(BaseModel):
    display_name: str | None = None
    archetype: str | None = None
    capabilities: list[str] | None = None
    owner_role: str | None = None
    risk_level: str | None = None
    status: str | None = None
    version: str | None = None


# ── Validation helpers ───────────────────────────────────────────────────────

def _validate_owner_role(owner_role: str) -> str:
    if owner_role and owner_role not in VALID_ROLES:
        raise HTTPException(422, {
            "error": "INVALID_OWNER_ROLE",
            "message": f"owner_role {owner_role!r} not in VALID_ROLES",
        })
    return owner_role


def _validate_archetype(archetype: str) -> str:
    if archetype not in _VALID_ARCHETYPES:
        raise HTTPException(422, {
            "error": "INVALID_KIND",
            "message": f"archetype {archetype!r} not one of {sorted(_VALID_ARCHETYPES)}",
        })
    return archetype


def _validate_enum(value: str, valid: frozenset[str], field: str) -> str:
    if value not in valid:
        raise HTTPException(422, {
            "error": "INVALID_VALUE",
            "message": f"{field} {value!r} not one of {sorted(valid)}",
        })
    return value


def _validate_name(name: str) -> str:
    """Naming rules + banned set (reuse the registry validator). Empty is OK."""
    if not name:
        return name
    try:
        return _validate_display_name(name)
    except ValueError as exc:
        raise HTTPException(422, {"error": "INVALID_DISPLAY_NAME", "message": str(exc)})


def _name_conflict(store, name: str, *, exclude_agent_id: str | None = None) -> bool:
    """Return True if another agent already uses ``name`` (case-insensitive)."""
    if not name:
        return False
    with store._conn() as c:
        row = store._fetchone(
            c,
            "SELECT agent_id FROM agents "
            "WHERE LOWER(display_name) = LOWER(?) AND display_name != ''",
            (name,),
        )
    if not row:
        return False
    found_id = dict(row).get("agent_id")
    return found_id != exclude_agent_id


# ── DB access ────────────────────────────────────────────────────────────────

def _fetch_agent(store, agent_id: str) -> dict | None:
    with store._conn() as c:
        row = store._fetchone(
            c,
            "SELECT agent_id, display_name, archetype, owner_role, version, status, "
            "risk_level FROM agents WHERE agent_id = ?",
            (agent_id,),
        )
    if not row:
        return None
    out = dict(row)
    with store._conn() as c:
        caps = store._fetchall(
            c,
            "SELECT capability_name FROM agent_capabilities "
            "WHERE agent_id = ? ORDER BY priority",
            (agent_id,),
        )
    out["capabilities"] = [dict(r)["capability_name"] for r in caps]
    return out


def _list_agents(store) -> list[dict]:
    with store._conn() as c:
        rows = store._fetchall(
            c,
            "SELECT agent_id, display_name, archetype, owner_role, version, status, "
            "risk_level FROM agents ORDER BY display_name, agent_id",
        )
    agents = [dict(r) for r in rows]
    for a in agents:
        with store._conn() as c:
            caps = store._fetchall(
                c,
                "SELECT capability_name FROM agent_capabilities "
                "WHERE agent_id = ? ORDER BY priority",
                (a["agent_id"],),
            )
        a["capabilities"] = [dict(r)["capability_name"] for r in caps]
    return agents


def _upsert_agent(store, *, agent_id: str, display_name: str, archetype: str,
                  owner_role: str, version: str, status: str, risk_level: str,
                  capabilities: list[str]) -> None:
    """Write the agent row + its capability links (parameterised, idempotent)."""
    with store._conn() as c:
        store._exec(
            c,
            "INSERT INTO agents "
            "(agent_id, display_name, archetype, owner_role, version, status, risk_level) "
            "VALUES (?, ?, ?, ?, ?, ?, ?) "
            "ON CONFLICT (agent_id) DO UPDATE SET "
            "display_name=?, archetype=?, owner_role=?, version=?, status=?, risk_level=?",
            (agent_id, display_name, archetype, owner_role, version, status, risk_level,
             display_name, archetype, owner_role, version, status, risk_level),
        )
        # Rebuild the capability links so the set matches the request exactly.
        store._exec(c, "DELETE FROM agent_capabilities WHERE agent_id=?", (agent_id,))
        for i, cap in enumerate(capabilities):
            store._exec(
                c,
                "INSERT INTO capabilities (name, description) VALUES (?, '') "
                "ON CONFLICT (name) DO NOTHING",
                (cap,),
            )
            store._exec(
                c,
                "INSERT INTO agent_capabilities (agent_id, capability_name, priority) "
                "VALUES (?, ?, ?)",
                (agent_id, cap, i),
            )


def _reload_registry(store) -> None:
    """Refresh the in-process registry FROM the DB so the change is live."""
    agent_registry.set_store(store)
    agent_registry.load_from_db()


# ── Endpoints ────────────────────────────────────────────────────────────────

@router.get("/admin/agents")
async def admin_list_agents(
    p: Principal = Depends(require_permission("agents.admin")),
) -> dict:
    """List ALL agent definitions from the DB (platform admin only)."""
    items = _list_agents(_get_store())
    return {"agents": items, "count": len(items)}


@router.post("/admin/agents", status_code=201)
async def admin_create_agent(
    body: CreateAgentBody, p: Principal = Depends(require_permission("agents.admin")),
) -> dict:
    """Create an agent definition (platform admin only). 409 on duplicate
    agent_id / display_name, 422 on validation failure."""
    store = _get_store()
    agent_id = (body.agent_id or "").strip()
    if not agent_id:
        raise HTTPException(422, {"error": "VALIDATION_ERROR",
                                  "message": "agent_id is required"})
    if _fetch_agent(store, agent_id) is not None:
        raise HTTPException(409, {"error": "AGENT_EXISTS",
                                  "message": f"agent {agent_id!r} already exists"})
    name = _validate_name((body.display_name or "").strip())
    archetype = _validate_archetype(body.archetype)
    owner_role = _validate_owner_role((body.owner_role or "").strip())
    risk_level = _validate_enum(body.risk_level, _VALID_RISK, "risk_level")
    status = _validate_enum(body.status, _VALID_STATUS, "status")
    if _name_conflict(store, name):
        raise HTTPException(409, {
            "error": "DISPLAY_NAME_EXISTS",
            "message": f"display_name {name!r} already in use",
        })
    _upsert_agent(
        store, agent_id=agent_id, display_name=name, archetype=archetype,
        owner_role=owner_role, version=(body.version or "1.0.0").strip(),
        status=status, risk_level=risk_level, capabilities=list(body.capabilities),
    )
    _reload_registry(store)
    store.audit(
        event_type="admin.agent.created", actor=p.username,
        payload={"agent_id": agent_id, "display_name": name, "archetype": archetype,
                 "owner_role": owner_role, "risk_level": risk_level},
    )
    return _fetch_agent(store, agent_id) or {"agent_id": agent_id}


@router.put("/admin/agents/{agent_id}")
async def admin_update_agent(
    agent_id: str, body: UpdateAgentBody,
    p: Principal = Depends(require_permission("agents.admin")),
) -> dict:
    """Update an agent definition (platform admin only). 404 if missing, 422 on
    validation failure, 409 on a display_name collision."""
    store = _get_store()
    existing = _fetch_agent(store, agent_id)
    if existing is None:
        raise HTTPException(404, {"error": "AGENT_NOT_FOUND"})

    name = existing["display_name"]
    if body.display_name is not None:
        name = _validate_name((body.display_name or "").strip())
        if _name_conflict(store, name, exclude_agent_id=agent_id):
            raise HTTPException(409, {
                "error": "DISPLAY_NAME_EXISTS",
                "message": f"display_name {name!r} already in use",
            })

    archetype = existing["archetype"]
    if body.archetype is not None:
        archetype = _validate_archetype(body.archetype)

    owner_role = existing["owner_role"]
    if body.owner_role is not None:
        owner_role = _validate_owner_role((body.owner_role or "").strip())

    risk_level = existing["risk_level"]
    if body.risk_level is not None:
        risk_level = _validate_enum(body.risk_level, _VALID_RISK, "risk_level")

    status = existing["status"]
    if body.status is not None:
        status = _validate_enum(body.status, _VALID_STATUS, "status")

    version = existing["version"]
    if body.version is not None:
        version = (body.version or "1.0.0").strip()

    capabilities = (
        list(body.capabilities) if body.capabilities is not None
        else existing["capabilities"]
    )

    _upsert_agent(
        store, agent_id=agent_id, display_name=name, archetype=archetype,
        owner_role=owner_role, version=version, status=status,
        risk_level=risk_level, capabilities=capabilities,
    )
    _reload_registry(store)
    changed = sorted(body.model_dump(exclude_none=True).keys())
    store.audit(
        event_type="admin.agent.updated", actor=p.username,
        payload={"agent_id": agent_id, "fields": changed},
    )
    return _fetch_agent(store, agent_id) or {"agent_id": agent_id}
