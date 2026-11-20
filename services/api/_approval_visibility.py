"""Role-based VISIBILITY of an approval card (spec ams-w1-auto-access-monitor R-21).

Harness component: **Governance**. O-4 / R-9 (``workers.membership.visible_approvals``)
decides who may DECIDE a card and, being the read twin of the decide gate, also who SEES
it — a card nobody-but-the-assignee can decide is, by default, shown to nobody else. R-21
adds a strictly-widening, read-only carve-out: an approval STEP may declare, as DATA,

    "visible_to_roles": ["ams.lead", ...]

and a PENDING row that the decide-twin dropped is then RE-ADMITTED to a principal (same
tenant — the list reaching here is already tenant-filtered) who holds one of those roles,
marked ``"can_decide": false`` with a Vietnamese ``"decide_blocked_reason"``. The decide
and options gates are UNCHANGED: a re-admitted viewer still gets 403 when they try to
decide (``routes_approvals._decidable``). Rows already visible are untouched (the FE
treats an absent ``can_decide`` as decidable). Admin is unaffected (it sees everything
upstream of this).

Batched: one pinned-definition load per DISTINCT run, so a long inbox stays cheap.
Generic for every workflow; knows no use case (rules G0 / P1.2).
"""
from __future__ import annotations

from typing import Any, Mapping, Sequence

#: The approval STEP key listing the roles a card is also VISIBLE to (read-only, R-21).
VISIBLE_TO_ROLES_KEY = "visible_to_roles"
#: Shown on a row admitted by role alone — it is read-only for this viewer.
DECIDE_BLOCKED_REASON = ("Anh chị xem được phiếu này nhưng không phải người duyệt được "
                         "giao.")


def _principal_roles(p: Any) -> set[str]:
    return {str(r).strip() for r in (getattr(p, "roles", None) or [])
            if isinstance(r, str) and r.strip()}


def _step_visible_roles(definition: Mapping[str, Any] | None, step_id: str) -> set[str]:
    """The roles the approval step declares in ``visible_to_roles`` (empty = none/data
    malformed — nothing is re-admitted, so a typo can only ever hide, never widen)."""
    from services.runtime.approval_amendments import find_step

    step = find_step(definition, step_id)
    raw = step.get(VISIBLE_TO_ROLES_KEY) if isinstance(step, Mapping) else None
    if not isinstance(raw, (list, tuple)):
        return set()
    return {str(r).strip() for r in raw if isinstance(r, str) and r.strip()}


def readmit_by_role(store: Any, p: Any, rows: Sequence[dict], visible: Sequence[dict]
                    ) -> list[dict]:
    """``rows`` in original order with role-visible PENDING rows re-admitted.

    ``visible`` is what the decide-twin (``membership.visible_approvals``) kept. A dropped
    PENDING row whose step (from the run's pinned definition) names a role this principal
    holds is added back, annotated read-only. A row already in ``visible`` is returned
    unchanged. One definition load per distinct run (cached here)."""
    roles = _principal_roles(p)
    if not roles or not rows:
        return list(visible)
    kept = {id(r) for r in visible}
    defs: dict[str, dict] = {}
    out: list[dict] = []
    for row in rows:
        if id(row) in kept:
            out.append(row)
            continue
        if row.get("status") != "pending" or not row.get("step_id"):
            continue
        run_id = str(row.get("run_id") or "")
        if not run_id:
            continue
        if run_id not in defs:
            defs[run_id] = _definition_for(store, run_id)
        step_roles = _step_visible_roles(defs[run_id], str(row["step_id"]))
        if step_roles & roles:
            out.append({**row, "can_decide": False,
                        "decide_blocked_reason": DECIDE_BLOCKED_REASON})
    return out


def only_assigned(store: Any, rows: list[dict], p: Any) -> list[dict]:
    """Drop approvals whose owning digital worker has OTHER assigned approvers.

    Spec O-4: "phiếu chỉ hiện ở hộp của người duyệt được giao". The filter is the
    read-side twin of the ``decide`` gate (``routes_approvals``) and shares its rule
    (``workers/membership.visible_approvals``) — if the two disagreed, a user would
    see a card that 403s when clicked, which is worse than not seeing it.

    Batched: one query resolves every run's owning worker, then the rule is applied
    once per distinct worker. A row with no ``run_id``, a run with no owning worker,
    or a worker with no assigned approvers keeps the pre-O-4 role-based behaviour.
    """
    if p.is_admin or not rows:
        return rows
    # ams-w1 R-9: a row stamped ``assigned_sub`` shows ONLY to that subject — same
    # rule as the decide gate (``membership.visible_approvals`` ⇄ ``may_decide``).
    from services.runtime.workers.membership import visible_approvals

    visible = visible_approvals(store, p, rows)
    # ams-w1 R-21: a PENDING card dropped above is still SHOWN (read-only) to a
    # principal holding one of the step's ``visible_to_roles`` — the decide/options
    # gates stay unchanged (still 403 for them).
    return readmit_by_role(store, p, rows, visible)


def _definition_for(store: Any, run_id: str) -> dict:
    """The pinned definition THIS run executes (reused from ``_approval_options``)."""
    run = store.get_run(run_id) or {}
    if not run:
        return {}
    from ._approval_options import _definition

    return _definition(store, run)

def scoped_inbox(store: Any, p: Any, rows: Sequence[dict], pending_rule: Any) -> list[dict]:
    """approvals-rejected-block-failed-runs R-6 (#2352): pending rows keep ``pending_rule``
    (the assignee/role rule above); decided rows follow ``_approval_scope.scope_rows``."""
    from ._approval_scope import scope_rows
    return scope_rows(store, p, rows, pending_rule)


def with_scan_labels(store: Any, p: Any, rows: Sequence[dict]) -> list[dict]:
    """R-2 (#2352): a rejected row of a blocked ticket carries ``scan_block``."""
    from ._approval_scan_block import with_scan_blocks
    return with_scan_blocks(store, p, rows)


__all__ = ["DECIDE_BLOCKED_REASON", "VISIBLE_TO_ROLES_KEY", "only_assigned", "readmit_by_role",
           "scoped_inbox", "with_scan_labels"]
