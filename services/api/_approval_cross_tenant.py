"""Approvals assigned to a person who works in another tenant (spec cross-tenant-person-pat
R-10, #1973).

Harness component (rules.md §0): **Governance**. The approval list and the decide gate are
hard-isolated by the caller's HOME tenant. A person who works across tenants (they ticked
the tenant when registering their PAT — ``mcp_credentials_group.works_in_tenant``, R-8) may
be the NAMED approver of a run in such a tenant (``assigned_sub``, R-9). This module widens
the two gates for exactly that case and nothing else:

* the list adds, from each tenant the caller works in, the PENDING-or-asked rows whose
  ``assigned_sub`` is the caller, or (no ``assigned_sub``) whose run's owning digital worker
  names the caller BY USER as an assigned approver (O-4, #1982) — never a role-based row,
  never another person's;
* the decide gate skips the run-tenant check only for such a row in a tenant they work
  in; every later gate (assignment, role, separation of duties) still runs.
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
        rows = store.list_approvals(status=status, tenant_id=tenant)
        named = _named_runs(store, p, [r for r in rows if not r.get("assigned_sub")])
        out.extend(r for r in rows if _is_for(r, p, named))
    return out


def _named_runs(store: Any, p: Any, rows: list[dict]) -> set[str]:
    """Runs (of ``rows``) whose owning worker names ``p`` by user as an approver (O-4)."""
    ids = [str(r.get("run_id") or "") for r in rows]
    return named_approver_run_ids(store, p, ids) if any(ids) else set()


def named_approver_run_ids(store: Any, p: Any, run_ids: list[str]) -> set[str]:
    """Subset of ``run_ids`` whose owning worker names ``p`` BY USER as an ``approver``.

    Strict on purpose: a worker with no approvers, an org-unit match or the role alone
    never counts here — the widening must not admit role-based rows of a tenant the
    caller merely works in. Reuses the O-4 reads of ``workers.membership``."""
    from ..runtime.workers import membership as m

    ids = [str(r) for r in dict.fromkeys(run_ids) if str(r or "").strip()]
    sub = m.subject_of(p)
    if not ids or not sub:
        return set()
    rows = m.fetch_rows(store, m._RUN_WORKER_SQL, {"run_ids": ids})  # noqa: SLF001
    verdict: dict[str, bool] = {}
    out: set[str] = set()
    for row in rows:
        wid = str(row.get("worker_id") or "")
        if not wid:
            continue
        if wid not in verdict:
            verdict[wid] = m._matches_approver(  # noqa: SLF001 - the one O-4 matcher
                m.approvers_for(store, wid), sub=sub, units=())
        if verdict[wid]:
            out.add(str(row["run_id"]))
    return out


def _is_for(appr: dict, p: Any, named: set[str]) -> bool:
    """Assigned to ``p`` by name on the ticket (R-9), or — no ticket assignee — its run's
    worker names ``p`` as approver (O-4)."""
    who = appr.get("assigned_sub")
    if who:
        return who == p.username
    return str(appr.get("run_id") or "") in named


def _shown_at(row: dict) -> str:
    """The time a row sorts by — ``COALESCE(surfaced_at, created_at)``, the key
    ``store.list_approvals`` orders by (#2259 D-2: a kept card that was bumped is new)."""
    return str(row.get("surfaced_at") or row.get("created_at") or "")


def merge(rows: list[dict], extra: list[dict]) -> list[dict]:
    """``rows`` + the ``extra`` ones not already there (by ``approval_id``), newest first —
    the order ``store.list_approvals`` gives (``surfaced_at`` else ``created_at``, DESC), so
    a card from another tenant sits among the others by time instead of after all of them
    (#1976)."""
    seen = {r.get("approval_id") for r in rows}
    out = rows + [r for r in extra if r.get("approval_id") not in seen]
    if len(out) == len(rows):
        return rows
    return sorted(out, key=_shown_at, reverse=True)


def decides_elsewhere(store: Any, appr: dict, p: Any, *, home: str | None) -> bool:
    """True when ``appr`` is for ``p`` (ticket assignee, or named worker approver) and its run lives in a tenant
    ``p`` works in (not home) — the run-tenant gate is then not the right question."""
    if not getattr(p, "username", None) or not appr.get("run_id"):
        return False
    named = set() if appr.get("assigned_sub") else _named_runs(store, p, [appr])
    if not _is_for(appr, p, named):
        return False
    run = store.get_run(appr["run_id"]) or {}
    tenant = str(run.get("tenant_id") or "")
    return bool(tenant) and tenant != home and tenant in _work_tenants(store, p.username)


__all__ = ["assigned_elsewhere", "decides_elsewhere", "merge", "named_approver_run_ids"]
