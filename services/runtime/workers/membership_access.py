"""Who may SEE a workflow (R-7) and who may START one (R-9) — spec ``kb-chat-intent-access`` Rev 2.

Split out of :mod:`.membership` (500-LOC budget); the roster atoms, the principal
resolution (``assignment_params``) and the RBAC resolver (``has_permission``) stay
THERE and are reused, never re-derived here.

See (R-7)
---------
::

    visible = admin
            ∨ owner        (owner_sub = me, or created_by = me when owner_sub is empty)
            ∨ assignment_predicate   (no worker / worker without roster / member)

ONE statement over ``workflows`` (:func:`visible_workflow_ids` for a set,
:func:`workflow_visible` for one row), both built from :func:`_visible_sql`, so the
list page and the detail page cannot disagree. Admin ⇒ ``None`` = "no filter".

Start (R-9)
-----------
::

    may_trigger = runs.trigger ∧ assignment         (the old rule, unchanged)
                ∨ explicit runner row of the worker  (role ∈ owner|user, NOT approver — AD-8)

An explicit roster row is an assignment made by a person on purpose, so it carries the
right to start that worker's workflows by itself (B 2026-12-10, AD-6: rather than open
``runs.trigger`` to ``tenant.member``). Without ``runs.trigger`` every implicit branch
— no worker, no roster (``legacy_no_roster``), ephemeral plan — stays CLOSED.
"""
from __future__ import annotations

from typing import Any

from . import membership as mb

#: ``worker_members.role`` values that carry "run" (AD-8: ``approver`` only decides).
RUNNER_MEMBER_ROLES: tuple[str, ...] = ("owner", "user")

_RUNNER_ATOMS = ("user_member", "unit_member", "role_member")
_VIA = {"user_member": "explicit_user", "unit_member": "explicit_org_unit",
        "role_member": "explicit_role"}


def owner_predicate(alias: str = "w") -> str:
    """SQL boolean: the principal (``%(wm_sub)s``) owns workflow row ``alias``.

    Same rule as ``intent/context._WORKFLOW_SQL_TEMPLATE`` and
    ``_workflows_lifecycle_state.owner_of``: ``owner_sub``, else the legacy
    ``created_by`` when no owner is stamped. An empty subject owns nothing (a blank
    ``created_by`` must not make every blank-sub caller an owner)."""
    return (f"(%(wm_sub)s <> '' AND ({alias}.owner_sub = %(wm_sub)s"
            f" OR (coalesce({alias}.owner_sub, '') = '' AND {alias}.created_by = %(wm_sub)s)))")


def _runner_fragments(wid: str) -> dict[str, str]:
    """``membership._fragments`` narrowed to runner rows (role ∈ RUNNER_MEMBER_ROLES).

    The extra condition rides in on the worker-id expression, so the atoms are the
    SAME strings ``assignment_predicate`` / ``may_run`` use plus one AND — no second
    copy of the roster rule to drift. ``RUNNER_MEMBER_ROLES`` is a code constant
    (never user input)."""
    roles = ", ".join(f"'{r}'" for r in RUNNER_MEMBER_ROLES)
    return mb._fragments(f"{wid} AND m.role IN ({roles})")  # noqa: SLF001 — same module family


def explicit_member_predicate(alias: str = "w") -> str:
    """SQL boolean: the principal matches an explicit RUNNER row (user / org unit /
    role, ``role`` ∈ owner|user) of workflow ``alias``'s worker. Binds
    ``wm_sub`` / ``wm_units`` / ``wm_roles`` (use ``membership.assignment_params``).
    A NULL worker matches nothing (``m.worker_id = NULL`` is never true)."""
    frag = _runner_fragments(f"{alias}.worker_id")
    return "(" + " OR ".join(frag[k] for k in _RUNNER_ATOMS) + ")"


def _visible_sql(*, one: bool) -> str:
    return ("SELECT w.id FROM workflows w WHERE w.tenant_id = %(wm_tenant)s"
            + (" AND w.id = %(wm_wf)s" if one else "")
            + f" AND ({owner_predicate('w')} OR {mb.assignment_predicate('w')})"
            + ("" if one else " ORDER BY w.id"))


def _visible_params(target: Any, principal: Any, tenant_id: str) -> dict[str, Any]:
    return {"wm_tenant": str(tenant_id or ""),
            **mb.assignment_params(target, principal, tenant_id=str(tenant_id or ""))}


def visible_workflow_ids(target: Any, principal: Any, *, tenant_id: str) -> list[str] | None:
    """Ids of ``tenant_id``'s workflows ``principal`` may see (R-7); ``None`` = admin, no filter.

    ``target`` is a ``Store`` or a psycopg connection (``membership.cursor_of``)."""
    if mb.is_admin(principal):
        return None
    rows = mb.fetch_rows(target, _visible_sql(one=False),
                         _visible_params(target, principal, tenant_id))
    return [str(r["id"]) for r in rows]


def workflow_visible(target: Any, principal: Any, workflow_id: str, *, tenant_id: str) -> bool:
    """Single-row twin of :func:`visible_workflow_ids` (same SQL, one id) for detail doors."""
    if mb.is_admin(principal):
        return True
    params = {**_visible_params(target, principal, tenant_id), "wm_wf": str(workflow_id)}
    return bool(mb.fetch_one(target, _visible_sql(one=True), params))


def _explicit_probe(target: Any, principal: Any, *, worker_id: str,
                    tenant_id: str) -> str:
    """The first runner atom the principal matches for ``worker_id`` ('' = none)."""
    frag = _runner_fragments("%(wm_worker_id)s")
    sql = "SELECT " + ", ".join(f"{frag[k]} AS {k}" for k in _RUNNER_ATOMS)
    params = {**mb.assignment_params(target, principal, tenant_id=tenant_id),
              "wm_worker_id": worker_id}
    row = mb.fetch_one(target, sql, params)
    return next((k for k in _RUNNER_ATOMS if row.get(k)), "")


def may_trigger(target: Any, principal: Any, workflow_row: Any) -> mb.Decision:
    """May ``principal`` START a run of ``workflow_row``? The R-9 rule (see module doc).

    ``workflow_row`` carries ``worker_id``, ``tenant_id`` and (optionally)
    ``ephemeral``. With ``runs.trigger`` the decision is exactly the existing
    assignment half (``membership._assignment_decision``) — NOT ``may_run``, so
    ``may_run`` may delegate here without recursion."""
    row = dict(workflow_row or {})
    worker_id = str(row.get("worker_id") or "")
    if mb.has_permission(principal, mb.PERMISSION_RUN_TRIGGER):
        return mb._assignment_decision(target, principal, row)  # noqa: SLF001
    deny = mb.Decision(False, "no_permission", "thiếu quyền khởi chạy (runs.trigger)", worker_id)
    if not worker_id or row.get("ephemeral"):
        return deny
    tenant_id = str(row.get("tenant_id") or getattr(principal, "tenant_id", "") or "")
    atom = _explicit_probe(target, principal, worker_id=worker_id, tenant_id=tenant_id)
    return mb.Decision(True, _VIA[atom], worker_id=worker_id) if atom else deny


__all__ = [
    "RUNNER_MEMBER_ROLES", "explicit_member_predicate", "may_trigger", "owner_predicate",
    "visible_workflow_ids", "workflow_visible",
]
