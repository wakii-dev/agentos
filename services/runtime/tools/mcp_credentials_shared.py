"""Who may manage owner credentials in ANOTHER tenant — HO-shared worker instances (X1).

Harness component (rules.md §0): **Governance**. A pack deployed ``ho_shared``
(factory R-14) installs one worker instance per tenant (``<worker_id>.<tenant>``), and
its canonical identity is kept in ``workers.config_json.pack_ref = {pack_id, worker_id,
tenant_id}`` (``workforce_seed.pack_v2.instance_view``). Credentials and bindings stay
per tenant (the run-time resolver joins credential and binding on ``tenant_id``), so the
ONE owner of such a family needs to act in every tenant of it — and nobody else may.

THE rule (:func:`may_act_in_tenant`) — a caller acts in ``target`` ≠ home tenant only if

1. the caller owns an instance of a shared family **in their home tenant**, AND
2. the target-tenant instance (the given worker, or — for credential-level calls without
   a worker — any instance) belongs to that SAME family (``pack_id`` + canonical
   ``worker_id``) and is owned by the caller too.

A worker without ``pack_ref`` (every ordinary, single-tenant row) never qualifies, so the
tenant boundary of ordinary rows is unchanged. Admin oversight
(``mcp.credential.admin``) is decided by the caller of this module, not here.
"""
from __future__ import annotations

from typing import Any

#: The JSON path of the canonical identity of a shared instance (pack_v2.instance_view).
_FAMILY_SQL = ("config_json -> 'pack_ref' ->> 'pack_id' AS pack_id, "
               "config_json -> 'pack_ref' ->> 'worker_id' AS family_worker")


def _rows(conn, sql: str, params: tuple) -> list[dict]:
    with conn.cursor() as cur:
        cur.execute(sql, params)
        return [dict(r) for r in cur.fetchall()]


def owned_families(conn, *, owner_sub: str, home_tenant: str) -> set[tuple[str, str]]:
    """``{(pack_id, canonical worker_id)}`` of the shared instances the caller owns at home."""
    if not (owner_sub or "").strip() or not home_tenant:
        return set()
    rows = _rows(conn, f"SELECT {_FAMILY_SQL} FROM workers WHERE tenant_id = %s "
                 "AND owner_sub = %s AND config_json -> 'pack_ref' ->> 'pack_id' IS NOT NULL",
                 (home_tenant, owner_sub))
    return {(r["pack_id"], r["family_worker"]) for r in rows if r["family_worker"]}


def worker_family(conn, *, tenant_id: str, worker_id: str) -> dict[str, Any] | None:
    """The family of one worker row, ``None`` for an ordinary (non-shared) worker."""
    rows = _rows(conn, f"SELECT worker_id, tenant_id, owner_sub, {_FAMILY_SQL} FROM workers "
                 "WHERE tenant_id = %s AND worker_id = %s", (tenant_id, worker_id))
    if not rows or not rows[0]["pack_id"] or not rows[0]["family_worker"]:
        return None
    return rows[0]


def may_act_in_tenant(conn, *, owner_sub: str, home_tenant: str, target_tenant: str,
                      worker_id: str | None = None) -> bool:
    """THE cross-tenant rule (module docstring). Home tenant ⇒ ``True`` (ordinary path)."""
    if target_tenant == home_tenant:
        return True
    families = owned_families(conn, owner_sub=owner_sub, home_tenant=home_tenant)
    if not families:
        return False
    if worker_id is not None:
        row = worker_family(conn, tenant_id=target_tenant, worker_id=worker_id)
        return (row is not None and row["owner_sub"] == owner_sub
                and (row["pack_id"], row["family_worker"]) in families)
    rows = _rows(conn, f"SELECT {_FAMILY_SQL} FROM workers WHERE tenant_id = %s "
                 "AND owner_sub = %s AND config_json -> 'pack_ref' ->> 'pack_id' IS NOT NULL",
                 (target_tenant, owner_sub))
    return any((r["pack_id"], r["family_worker"]) in families for r in rows)


def manageable_tenants(conn, *, owner_sub: str, home_tenant: str) -> list[str]:
    """Home first, then every other tenant where :func:`may_act_in_tenant` holds."""
    families = owned_families(conn, owner_sub=owner_sub, home_tenant=home_tenant)
    out = [home_tenant]
    if not families:
        return out
    rows = _rows(conn, f"SELECT DISTINCT tenant_id, {_FAMILY_SQL} FROM workers "
                 "WHERE owner_sub = %s AND tenant_id <> %s "
                 "AND config_json -> 'pack_ref' ->> 'pack_id' IS NOT NULL ORDER BY tenant_id",
                 (owner_sub, home_tenant))
    for r in rows:
        if (r["pack_id"], r["family_worker"]) in families and r["tenant_id"] not in out:
            out.append(r["tenant_id"])
    return out


def family_instances(conn, *, tenant_id: str, worker_id: str,
                     owner_sub: str | None) -> list[dict[str, str]]:
    """Every instance of the worker's shared family (``[]`` for an ordinary worker),
    ordered by tenant. ``owner_sub`` set ⇒ only the instances that person owns (an
    instance re-assigned to someone else is not theirs to manage); ``None`` = admin."""
    row = worker_family(conn, tenant_id=tenant_id, worker_id=worker_id)
    if row is None:
        return []
    sql = ("SELECT worker_id, tenant_id FROM workers WHERE config_json -> 'pack_ref' ->> "
           "'pack_id' = %s AND config_json -> 'pack_ref' ->> 'worker_id' = %s")
    params: tuple = (row["pack_id"], row["family_worker"])
    if owner_sub is not None:
        sql += " AND owner_sub = %s"
        params += (owner_sub,)
    return _rows(conn, sql + " ORDER BY tenant_id", params)


__all__ = [
    "family_instances",
    "manageable_tenants",
    "may_act_in_tenant",
    "owned_families",
    "worker_family",
]
