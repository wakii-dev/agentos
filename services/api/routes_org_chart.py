"""Org chart — ``GET /workforce/org-chart`` (T-1, spec R-1/R-3).

The REAL organisation tree: ``Khối → Phòng → Bộ phận → Chức danh → Nhân viên số``,
read from ``org_units`` / ``job_roles`` / ``workers`` (seeded by
``runtime/workers/org_seed``) and scoped to the caller's tenant.

What this replaces: the v2 chart invented a 3-level hierarchy out of the SKILL-TYPE
registry — "Phòng" = a skill-type CATEGORY (7 of them), "Tổ" = a skill type,
"Nhân viên" = a persona. That was a taxonomy of *skills*, not an organisation: it
had no tenant, no parent link, no chức danh, and a department could not be edited
because it did not exist as data. The 7 categories keep their real job — grouping
the skill CATALOG (``GET /skill-types``) — and are gone from here (spec T-1:
"bỏ 7 category khỏi org chart, category chỉ nhóm catalog kỹ năng").

Read-only and permission-gated (``workers.read``, deny-by-default). Tenant-scoped
through the same cross-tenant policy as the roster (``ho_access``, T-23): a
Head-Office reader sees the chains it is granted, a chain reader sees only itself,
and any boundary crossing is audited.

FAIL-SAFE: a unit whose parent is missing is re-attached at the root (``_orphans``)
rather than silently dropped — an incomplete tree is visible and fixable, an
invisible subtree is not.
"""
from __future__ import annotations

import logging
from typing import Any

from fastapi import APIRouter, Depends, Query

from ._workforce_permissions import WORKFORCE_PERMISSION_KEYS  # noqa: F401 — authz rows
from .auth import Principal, require_permission, tenant_of

logger = logging.getLogger("agentos.api.routes_org_chart")

router = APIRouter(tags=["org-chart"])

#: Column list for the tree read — explicit, never ``SELECT *``.
_UNIT_COLS = ("id, tenant_id, slug, name, parent_id, kind, head_sub, "
              "display_order, enabled")


def _get_store():
    from .app import get_store
    return get_store()


def _fetch_units(store: Any, tenants: tuple[str, ...]) -> list[dict]:
    placeholders = ",".join(["%s"] * len(tenants))
    with store._conn() as c:  # noqa: SLF001 — canonical store connection helper
        rows = store._fetchall(  # noqa: SLF001
            c,
            f"SELECT {_UNIT_COLS} FROM org_units "
            f"WHERE tenant_id IN ({placeholders}) AND enabled = TRUE "
            "ORDER BY display_order, name",
            tuple(tenants))
    return [dict(r) for r in rows]


def _fetch_roles(store: Any, tenants: tuple[str, ...]) -> dict[str, list[dict]]:
    """``{org_unit_id: [{id, name, default_skill_types, delegation_level}, …]}``."""
    placeholders = ",".join(["%s"] * len(tenants))
    with store._conn() as c:  # noqa: SLF001
        rows = store._fetchall(  # noqa: SLF001
            c,
            "SELECT id, tenant_id, org_unit_id, name, default_skill_types, "
            "       default_delegation_level FROM job_roles "
            f"WHERE tenant_id IN ({placeholders}) ORDER BY name",
            tuple(tenants))
    out: dict[str, list[dict]] = {}
    for row in rows:
        r = dict(row)
        skill_types = r.get("default_skill_types") or []
        out.setdefault(str(r.get("org_unit_id") or ""), []).append({
            "job_role_id": r["id"],
            "name": r["name"],
            "default_skill_types": list(skill_types),
            "delegation_level": int(r.get("default_delegation_level") or 0),
            "workers": [],
        })
    return out


def _fetch_workers(store: Any, tenants: tuple[str, ...]) -> list[dict]:
    placeholders = ",".join(["%s"] * len(tenants))
    with store._conn() as c:  # noqa: SLF001
        rows = store._fetchall(  # noqa: SLF001
            c,
            "SELECT worker_id, tenant_id, display_name, org_unit_id, job_role_id, "
            "       visibility, workplace, delegation_level, status "
            f"FROM workers WHERE tenant_id IN ({placeholders}) "
            "  AND status <> 'archived' ORDER BY display_name",
            tuple(tenants))
    return [dict(r) for r in rows]


def _worker_node(row: dict) -> dict:
    return {
        "worker_id": row["worker_id"],
        "display_name": row.get("display_name") or row["worker_id"],
        "visibility": row.get("visibility") or "personal",
        "workplace": row.get("workplace") or "cluster",
        "delegation_level": int(row.get("delegation_level") or 0),
        "status": row.get("status") or "active",
    }


def _assemble(units: list[dict], roles: dict[str, list[dict]],
              workers: list[dict]) -> list[dict]:
    """Nest units into a tree and hang chức danh + nhân viên số off each unit."""
    nodes: dict[str, dict] = {}
    for u in units:
        nodes[u["id"]] = {
            "org_unit_id": u["id"],
            "tenant_id": u["tenant_id"],
            "slug": u["slug"],
            "name": u["name"],
            "kind": u["kind"],
            "head_sub": u.get("head_sub"),
            "job_roles": [dict(r) for r in roles.get(u["id"], [])],
            "workers": [],
            "children": [],
        }
    # Workers land on their unit, and additionally under their chức danh when the
    # role is one of that unit's roles (a worker whose role was deleted still shows).
    unplaced: list[dict] = []
    for w in workers:
        node = nodes.get(str(w.get("org_unit_id") or ""))
        if node is None:
            unplaced.append(w)
            continue
        wn = _worker_node(w)
        node["workers"].append(wn)
        for role in node["job_roles"]:
            if role["job_role_id"] == w.get("job_role_id"):
                role["workers"].append(wn)
                break
    roots: list[dict] = []
    for u in units:
        parent = nodes.get(str(u.get("parent_id") or ""))
        if u.get("parent_id") and parent is None:
            logger.warning(
                "org-chart: unit %s/%s has a missing parent %r — re-attached at the "
                "root so the subtree stays visible", u["tenant_id"], u["slug"],
                u.get("parent_id"))
        if parent is not None:
            parent["children"].append(nodes[u["id"]])
        else:
            roots.append(nodes[u["id"]])
    for node in nodes.values():
        node["worker_count"] = _count_workers(node)
    if unplaced:
        roots.append(_orphans(unplaced))
    return roots


def _count_workers(node: dict) -> int:
    """Workers in this unit plus every descendant (computed bottom-up by caller
    order — ``children`` are already nested when this runs)."""
    return len(node["workers"]) + sum(
        len(c["workers"]) for c in _descendants(node))


def _descendants(node: dict) -> list[dict]:
    out: list[dict] = []
    for child in node["children"]:
        out.append(child)
        out.extend(_descendants(child))
    return out


def _orphans(workers: list[dict]) -> dict:
    """A visible bucket for workers with no org unit (platform/infra personas and
    anything the identity ETL has not placed yet) — never silently hidden."""
    return {
        "org_unit_id": None,
        "tenant_id": workers[0].get("tenant_id") if workers else None,
        "slug": "unassigned",
        "name": "Chưa thuộc bộ phận",
        "kind": "unit",
        "head_sub": None,
        "job_roles": [],
        "workers": [_worker_node(w) for w in workers],
        "children": [],
        "worker_count": len(workers),
    }


@router.get("/workforce/org-chart")
async def get_org_chart(
    tenant: str | None = Query(None, description="Only for a cross-tenant reader."),
    p: Principal = Depends(require_permission("workers.read")),
) -> list[dict]:
    """The organisation tree the caller may see.

    Shape (per root unit, recursive through ``children``)::

        {org_unit_id, tenant_id, slug, name, kind, head_sub, worker_count,
         job_roles: [{job_role_id, name, default_skill_types, delegation_level,
                      workers: [...]}],
         workers:   [{worker_id, display_name, visibility, workplace,
                      delegation_level, status}],
         children:  [ …same shape… ]}
    """
    from ..runtime.workers import ho_access

    store = _get_store()
    home = tenant_of(p)
    readable = ho_access.allowed_read_tenants(store, home)
    if tenant:
        if tenant not in readable:
            # Indistinguishable from "no such tenant": no cross-tenant probing.
            return []
        readable = (tenant,)
    units = _fetch_units(store, readable)
    roles = _fetch_roles(store, readable)
    workers = _fetch_workers(store, readable)
    ho_access.audit_cross_tenant_read(
        store, tenant=home, source_tenants=readable, actor=p.username,
        resource="workforce:org-chart")
    return _assemble(units, roles, workers)
