"""The approvals a principal is notified about (spec portal-notifications R-1).

Harness component: **Governance**. "New approval" goes to the people who may DECIDE the
card — nobody else. Composed ONLY from the existing gates, no second assignment rule:

1. ``routes_approvals._visible_rows`` — the /approvals inbox pipeline (tenant + R-10
   cross-tenant merge + O-4/R-9 decide-twin ``membership.visible_approvals`` + R-21);
2. minus the R-21 read-only carve-out (``can_decide is False``): a role that may only
   VIEW the card is not notified;
3. the decide route's remaining gates, batched: the ``approvals.decide`` permission
   (``membership.has_permission``), the approval's ``approver_role``
   (``routes_approvals.approver_role_required``, with the O-4 ``via`` from
   ``membership.may_decide`` only when the role alone refuses), and separation of duties
   (the run's initiator never decides it — ``_assert_not_initiator``) and the #2111
   run-ended gate (``run_waits.run_has_ended``, as ``refuse_if_run_ended``).

Admin: ``_visible_rows`` gives an admin every tenant; the feed keeps the admin's HOME
tenant only (plus legacy tenant-less rows, as the non-admin read does) — an admin is
notified about the cards they can decide at home, never every tenant's events.
"""
from __future__ import annotations

from datetime import datetime
from typing import Any

from ..runtime import notification_feed as feed

_DECIDE_PERMISSION = "approvals.decide"


def _home_rows(rows: list[dict], p: Any, tenant: str) -> list[dict]:
    from ..runtime.workers.membership import is_admin

    if not is_admin(p):
        return rows
    return [r for r in rows if str(r.get("tenant_id") or "") in ("", tenant)]


def _role_allows(store: Any, row: dict, p: Any) -> bool:
    from ..runtime.workers.membership import may_decide
    from .routes_approvals import approver_role_required

    if not approver_role_required(row, p):
        return True
    via = may_decide(store, p, run_id=str(row.get("run_id") or ""),
                     assigned_sub=row.get("assigned_sub")).via if row.get("run_id") else ""
    return not approver_role_required(row, p, via=via)


def decidable_pending(store: Any, p: Any, *, tenant: str, cutoff: datetime
                      ) -> tuple[list[dict], dict[str, dict]]:
    """``(rows, run_meta)``: pending approvals in the window ``p`` may decide, plus the
    run metadata (initiator, workflow name) the feed items need."""
    from ..runtime.workers.membership import has_permission
    from .routes_approvals import _visible_rows

    if not has_permission(p, _DECIDE_PERMISSION):
        return [], {}
    rows = [r for r in _home_rows(_visible_rows(store, p, "pending"), p, tenant)
            if r.get("can_decide") is not False
            and (feed.as_utc(r.get("created_at")) or cutoff) >= cutoff]
    meta = feed.run_meta(store, (r.get("run_id") for r in rows))
    from ..runtime.approval_step_policy import approval_self_decision
    from ..runtime.run_waits import run_has_ended

    me = str(getattr(p, "username", "") or "").strip()
    out = []
    for row in rows:
        run = meta.get(str(row.get("run_id") or ""), {})
        initiator = str(run.get("initiator") or "").strip()
        if initiator and initiator == me and not approval_self_decision(store, row):
            continue  # separation of duties (TD-0465): never decides their own request
            # (unless the step's policy lets the initiator, #2364)
        if row.get("run_id") and run_has_ended(run):
            continue  # #2111: the decide route answers 409 — nothing left to decide
        if _role_allows(store, row, p):
            out.append(row)
    return out, meta


__all__ = ["decidable_pending"]
