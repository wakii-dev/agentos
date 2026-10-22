"""Admin worker-roster API (config-sot-migration P2 / bug B2).

Manages the worker roster that P2 moved to Postgres as the source of truth. The
hardcoded persona rosters are now only the SEED SOURCE + fail-safe fallback; the
live registry is loaded FROM the DB at boot. These endpoints let a platform
admin read and edit that DB-backed roster, writing through to the DB AND
refreshing the in-process registry so the change is live without a restart.

  - ``GET  /admin/workers``              — list all worker definitions (DB-backed)
  - ``POST /admin/workers``              — create a worker definition
  - ``PUT  /admin/workers/{worker_id}``   — update a worker definition

All writes are deny-by-default, gated to ``platform.admin``, validate
``owner_role ∈ VALID_ROLES`` + ``display_name`` (naming rules / banned set /
case-insensitive uniqueness), and emit an audit event from the verified
identity. SQL is parameterised; JSONB never appears here (the worker record is
flat columns + a separate capability link table).
"""
from __future__ import annotations

import logging

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from services.runtime.skill_types import list_skill_types
from services.runtime.tenant_stamp import HO_TENANT, inherited_tenant_params, inherited_tenant_sql
from services.runtime.workers.registry import (
    _validate_display_name,
    skill_type_for_worker,
    worker_registry,
)

from .auth import VALID_ROLES, Principal, require_permission

logger = logging.getLogger("agentos.api.routes_workers_admin")

router = APIRouter(tags=["workers-admin"])

# config-sot P4 (§3D): the admin gate moved into the DB-overridable RBAC matrix as
# the admin-class permission ``workers.admin`` (default = platform.admin, with
# platform.admin as an un-removable floor). VALID_ROLES is still imported (it
# validates a worker's owner_role on create/update). Code default lives in
# ``permissions.PERMISSIONS``.

# AgentKind removed: the `skill_type` request field + DB column now hold an SKILL_TYPE
# (skill_types registry type_id, or "" for infra workers). The field name stays `skill_type`
# for client back-compat; its accepted VALUES changed (clients now send a skill_type).
_VALID_SKILL_TYPES = frozenset(t["type_id"] for t in list_skill_types()) | {""}
_VALID_STATUS = frozenset({"active", "disabled", "deprecated"})
_VALID_RISK = frozenset({"normal", "sensitive", "risky_action"})


def _get_store():
    from .app import get_store
    return get_store()


# ── Request bodies ───────────────────────────────────────────────────────────

class CreateWorkerBody(BaseModel):
    worker_id: str
    display_name: str = ""
    skill_type: str
    capabilities: list[str] = []
    owner_role: str = ""
    risk_level: str = "normal"
    status: str = "active"
    version: str = "1.0.0"


class UpdateWorkerBody(BaseModel):
    display_name: str | None = None
    skill_type: str | None = None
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


def _validate_skill_type(skill_type: str) -> str:
    if skill_type not in _VALID_SKILL_TYPES:
        raise HTTPException(422, {
            "error": "INVALID_KIND",
            "message": f"skill_type {skill_type!r} not one of {sorted(_VALID_SKILL_TYPES)}",
        })
    return skill_type


def _validate_skill_type_matches_capabilities(
    skill_type: str, capabilities: list[str]) -> None:
    """Reject a ``skill_type`` that CONTRADICTS what the capabilities derive (TD-0372).

    v3 dropped the ``workers`` skill-type column (OQ-22 / ADR-0058 §6), so this
    carried surface cannot STORE the requested value: ``_fetch_worker`` derives it
    from the capability links through the one canonical derivation
    (``skill_type_for_worker``). A request whose ``skill_type`` disagrees with that
    derivation was therefore accepted and then read back as a DIFFERENT value —
    silent-wrong at the boundary (rules.md §0 invariant 4). Fail loud instead.

    A capability set that derives NOTHING ("" — a custom capability outside the
    prefix table, or no capabilities at all) is still accepted: there is no derived
    value to contradict, and the request is the only signal the caller has. This
    keeps the bridge honest without inventing the T-1/T-2 ``job_role_id`` contract
    that replaces the field (see the TD-0372 ledger row).
    """
    derived = skill_type_for_worker(capabilities)
    if derived and skill_type != derived:
        raise HTTPException(422, {
            "error": "SKILL_TYPE_CAPABILITY_MISMATCH",
            "message": (
                f"skill_type {skill_type!r} contradicts capabilities "
                f"{sorted(capabilities)!r}, which derive {derived!r}. v3 has no "
                f"skill-type column — the value is derived from the capability "
                f"links on read, so a differing skill_type cannot be persisted. "
                f"Send {derived!r}, or change the capabilities."
            ),
        })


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


def _name_conflict(store, name: str, *, exclude_worker_id: str | None = None) -> bool:
    """Return True if another worker already uses ``name`` (case-insensitive)."""
    if not name:
        return False
    with store._conn() as c:
        row = store._fetchone(
            c,
            "SELECT worker_id FROM workers "
            "WHERE LOWER(display_name) = LOWER(?) AND display_name != ''",
            (name,),
        )
    if not row:
        return False
    found_id = dict(row).get("worker_id")
    return found_id != exclude_worker_id


# ── DB access ────────────────────────────────────────────────────────────────

def _fetch_worker(store, worker_id: str) -> dict | None:
    with store._conn() as c:
        row = store._fetchone(
            c,
            "SELECT worker_id, display_name, owner_role, version, status, "
            "risk_level FROM workers WHERE worker_id = ?",
            (worker_id,),
        )
    if not row:
        return None
    out = dict(row)
    with store._conn() as c:
        caps = store._fetchall(
            c,
            "SELECT capability FROM worker_capabilities "
            "WHERE worker_id = ? ORDER BY priority",
            (worker_id,),
        )
    out["capabilities"] = [dict(r)["capability"] for r in caps]
    # ``workers`` has NO skill-type column in v3 (OQ-22 / ADR-0058 §6): derive it from
    # the persisted capability list via the ONE canonical derivation.
    out["skill_type"] = skill_type_for_worker(out["capabilities"])
    return out


def _list_workers(store) -> list[dict]:
    with store._conn() as c:
        rows = store._fetchall(
            c,
            "SELECT worker_id, display_name, owner_role, version, status, "
            "risk_level FROM workers ORDER BY display_name, worker_id",
        )
    workers = [dict(r) for r in rows]
    for a in workers:
        with store._conn() as c:
            caps = store._fetchall(
                c,
                "SELECT capability FROM worker_capabilities "
                "WHERE worker_id = ? ORDER BY priority",
                (a["worker_id"],),
            )
        a["capabilities"] = [dict(r)["capability"] for r in caps]
        a["skill_type"] = skill_type_for_worker(a["capabilities"])
    return workers


def _upsert_worker(store, *, worker_id: str, display_name: str, skill_type: str,
                  owner_role: str, version: str, status: str, risk_level: str,
                  capabilities: list[str]) -> None:
    """Write the worker row + its capability links (parameterised, idempotent)."""
    with store._conn() as c:
        store._exec(
            c,
            # No skill-type column (same writer shape as
            # ``migrations_run._WORKER_UPSERT_PG``). The requested ``skill_type`` is
            # validated above and expressed by the capability links written below.
            # Platform registry entry → head-office tenant on INSERT only (TD-1207).
            "INSERT INTO workers "
            "(worker_id, display_name, owner_role, version, status, risk_level, tenant_id) "
            "VALUES (?, ?, ?, ?, ?, ?, ?) "
            "ON CONFLICT (worker_id) DO UPDATE SET "
            "display_name=?, owner_role=?, version=?, status=?, risk_level=?",
            (worker_id, display_name, owner_role, version, status, risk_level, HO_TENANT,
             display_name, owner_role, version, status, risk_level),
        )
        # Rebuild the capability links so the set matches the request exactly.
        store._exec(c, "DELETE FROM worker_capabilities WHERE worker_id=?", (worker_id,))
        for i, cap in enumerate(capabilities):
            store._exec(
                c,
                "INSERT INTO capabilities (name, description) VALUES (?, '') "
                "ON CONFLICT (name) DO NOTHING",
                (cap,),
            )
            store._exec(
                c,
                "INSERT INTO worker_capabilities (worker_id, capability, priority, tenant_id) "
                "VALUES (?, ?, ?, " + inherited_tenant_sql("workers", "worker_id") + ")",
                (worker_id, cap, i, *inherited_tenant_params(None, worker_id)),
            )


def _reload_registry(store) -> None:
    """Refresh the in-process registry FROM the DB so the change is live."""
    worker_registry.set_store(store)
    worker_registry.load_from_db()


# ── Endpoints ────────────────────────────────────────────────────────────────

@router.get("/admin/workers")
async def admin_list_workers(
    p: Principal = Depends(require_permission("workers.admin")),
) -> dict:
    """List ALL worker definitions from the DB (platform admin only)."""
    items = _list_workers(_get_store())
    return {"workers": items, "count": len(items)}


@router.post("/admin/workers", status_code=201)
async def admin_create_worker(
    body: CreateWorkerBody, p: Principal = Depends(require_permission("workers.admin")),
) -> dict:
    """Create a worker definition (platform admin only). 409 on duplicate
    worker_id / display_name, 422 on validation failure."""
    store = _get_store()
    worker_id = (body.worker_id or "").strip()
    if not worker_id:
        raise HTTPException(422, {"error": "VALIDATION_ERROR",
                                  "message": "worker_id is required"})
    if _fetch_worker(store, worker_id) is not None:
        raise HTTPException(409, {"error": "WORKER_EXISTS",
                                  "message": f"worker {worker_id!r} already exists"})
    name = _validate_name((body.display_name or "").strip())
    skill_type = _validate_skill_type(body.skill_type)
    _validate_skill_type_matches_capabilities(skill_type, list(body.capabilities))
    owner_role = _validate_owner_role((body.owner_role or "").strip())
    risk_level = _validate_enum(body.risk_level, _VALID_RISK, "risk_level")
    status = _validate_enum(body.status, _VALID_STATUS, "status")
    if _name_conflict(store, name):
        raise HTTPException(409, {
            "error": "DISPLAY_NAME_EXISTS",
            "message": f"display_name {name!r} already in use",
        })
    _upsert_worker(
        store, worker_id=worker_id, display_name=name, skill_type=skill_type,
        owner_role=owner_role, version=(body.version or "1.0.0").strip(),
        status=status, risk_level=risk_level, capabilities=list(body.capabilities),
    )
    _reload_registry(store)
    store.audit(
        event_type="admin.worker.created", actor=p.username,
        payload={"worker_id": worker_id, "display_name": name, "skill_type": skill_type,
                 "owner_role": owner_role, "risk_level": risk_level},
    )
    return _fetch_worker(store, worker_id) or {"worker_id": worker_id}


@router.put("/admin/workers/{worker_id}")
async def admin_update_worker(
    worker_id: str, body: UpdateWorkerBody,
    p: Principal = Depends(require_permission("workers.admin")),
) -> dict:
    """Update a worker definition (platform admin only). 404 if missing, 422 on
    validation failure, 409 on a display_name collision."""
    store = _get_store()
    existing = _fetch_worker(store, worker_id)
    if existing is None:
        raise HTTPException(404, {"error": "WORKER_NOT_FOUND"})

    name = existing["display_name"]
    if body.display_name is not None:
        name = _validate_name((body.display_name or "").strip())
        if _name_conflict(store, name, exclude_worker_id=worker_id):
            raise HTTPException(409, {
                "error": "DISPLAY_NAME_EXISTS",
                "message": f"display_name {name!r} already in use",
            })

    skill_type = existing["skill_type"]
    if body.skill_type is not None:
        skill_type = _validate_skill_type(body.skill_type)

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
    # Only an EXPLICIT skill_type can contradict the derivation; an omitted field
    # carries the already-derived value of the row (TD-0372). Checked against the
    # RESULTING capability set, so changing both at once is validated as one state.
    if body.skill_type is not None:
        _validate_skill_type_matches_capabilities(skill_type, capabilities)

    _upsert_worker(
        store, worker_id=worker_id, display_name=name, skill_type=skill_type,
        owner_role=owner_role, version=version, status=status,
        risk_level=risk_level, capabilities=capabilities,
    )
    _reload_registry(store)
    changed = sorted(body.model_dump(exclude_none=True).keys())
    store.audit(
        event_type="admin.worker.updated", actor=p.username,
        payload={"worker_id": worker_id, "fields": changed},
    )
    return _fetch_worker(store, worker_id) or {"worker_id": worker_id}
