"""Approvals assigned to a person who works in another tenant (spec cross-tenant-person-pat
R-10, #1973).

Harness component (rules.md §0): **Governance**. The approval list and the decide gate are
hard-isolated by the caller's HOME tenant. A person who works across tenants (they ticked
the tenant when registering their PAT — ``mcp_credentials_group.works_in_tenant``, R-8) may
be the NAMED approver of a run in such a tenant (``assigned_sub``, R-9). This module widens
the two gates for exactly that case and nothing else:

* the list adds, from each tenant the caller works in, the PENDING-or-asked rows whose
  ``assigned_sub`` is the caller — never a role-based row, never another person's;
* the decide gate skips the run-tenant check only for a row assigned to the caller in a
  tenant they work in; every later gate (assignment, role, separation of duties) still runs.
"""
from __future__ import annotations

from typing import Any


def _work_tenants(store: Any, sub: str) -> list[str]:
    from ..runtime.tools.mcp_credentials_group import work_tenants

    with store._conn() as conn:  # noqa: SLF001 - runtime store boundary
        return work_tenants(conn, sub=sub)


def assigned_elsewhere(store: Any, p: Any, *, status: str | None,
                       home: str | None) -> list[dict]:
    """Rows of the tenants ``p`` works in (not home) assigned by name to ``p``."""
    if getattr(p, "is_admin", False) or not getattr(p, "username", None):
        return []
    out: list[dict] = []
    for tenant in _work_tenants(store, p.username):
        if tenant == home:
            continue
        out.extend(r for r in store.list_approvals(status=status, tenant_id=tenant)
                   if r.get("assigned_sub") == p.username)
    return out


def merge(rows: list[dict], extra: list[dict]) -> list[dict]:
    """``rows`` + the ``extra`` ones not already there (by ``approval_id``), newest first —
    the order ``store.list_approvals`` gives, so a card from another tenant sits among
    the others by time instead of after all of them (#1976)."""
    seen = {r.get("approval_id") for r in rows}
    out = rows + [r for r in extra if r.get("approval_id") not in seen]
    if len(out) == len(rows):
        return rows
    return sorted(out, key=lambda r: str(r.get("created_at") or ""), reverse=True)


def decides_elsewhere(store: Any, appr: dict, p: Any, *, home: str | None) -> bool:
    """True when ``appr`` is assigned by name to ``p`` and its run lives in a tenant
    ``p`` works in (not home) — the run-tenant gate is then not the right question."""
    if appr.get("assigned_sub") != getattr(p, "username", None) or not appr.get("run_id"):
        return False
    run = store.get_run(appr["run_id"]) or {}
    tenant = str(run.get("tenant_id") or "")
    return bool(tenant) and tenant != home and tenant in _work_tenants(store, p.username)


__all__ = ["assigned_elsewhere", "decides_elsewhere", "merge"]
