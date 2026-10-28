"""The tenant an owner request acts in — HO-shared worker instances (X1).

Harness component (rules.md §0): **Governance**. One API-side door for every owner
surface that takes an optional ``tenant`` naming ONE instance of an HO-shared worker
family: credentials + bindings (``routes_mcp_credentials``, ``routes_vendor_oauth``) and
publishing a workflow of that instance (``_workflows_publish``, TD-2057). Moved here
from ``_mcp_credentials_view`` so the publish route reuses the SAME rule instead of a
copy; the rule itself is ``runtime.tools.mcp_credentials_shared.may_act_in_tenant``.

Default-deny: no ``tenant`` (or the caller's own) ⇒ the home tenant, the ordinary path.
Another tenant ⇒ only for the caller's cross-tenant oversight (``can_admin``, decided by
the route) or the owner of the family acting on an instance of THAT family. Anything
else is refused as "not found" — it never confirms that the tenant or the row exists.
"""
from __future__ import annotations


def resolve_acting_tenant(conn, *, user: str, home: str, requested: str | None,
                          can_admin: bool, worker_id: str | None = None) -> str | None:
    """The target tenant, or ``None`` when the caller may not act there.

    ``requested`` is normalised (a malformed slug is the canonical 422 problem)."""
    from ..runtime.tools.mcp_credentials_shared import may_act_in_tenant
    from ._admin_helpers import normalize_tenant_slug_or_problem

    if not requested or requested == home:
        return home
    target = normalize_tenant_slug_or_problem(requested)
    if can_admin or may_act_in_tenant(conn, owner_sub=user, home_tenant=home,
                                      target_tenant=target, worker_id=worker_id):
        return target
    return None


def acting_tenant(conn, *, user: str, home: str, requested: str | None,
                  can_admin: bool, worker_id: str | None = None) -> str:
    """:func:`resolve_acting_tenant`, refusing with a plain 404."""
    from fastapi import HTTPException

    target = resolve_acting_tenant(conn, user=user, home=home, requested=requested,
                                   can_admin=can_admin, worker_id=worker_id)
    if target is None:
        raise HTTPException(404, "not found")
    return target


def acting_payload(home: str, target: str) -> str | None:
    """``acting_tenant`` for the audit rows: the caller's home tenant when the write
    lands in another tenant, ``None`` (no extra field) on the ordinary path."""
    return home if target != home else None


__all__ = ["acting_payload", "acting_tenant", "resolve_acting_tenant"]
