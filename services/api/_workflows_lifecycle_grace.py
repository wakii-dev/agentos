"""Workflow lifecycle — the grace window and the archive blockers (T-28, R-25).

Split out of :mod:`services.api._workflows_lifecycle_state` (TD-1960: that module sat
at its size budget) with no behaviour change except one rule (TD-1961): a schedule a
pack trigger owns (``workflow_schedules.id`` prefix ``trg_``,
``triggers.arming.SCHEDULE_ROW_PREFIX``) does not block an archive — the archive
itself disarms it (``_workflow_lifecycle.archive_workflow`` deletes the schedule and
re-syncs the triggers), and unarchive → publish re-arms it. Only a schedule a PERSON
created (``sched_…``) is a reference somebody has to move first.
"""
from __future__ import annotations

from datetime import timedelta
from typing import Any

#: Grace window between "deprecated" and "may be archived" (spec R-25: 30 days).
#: Same constant as the skill surface (``runtime/skills/lifecycle.GRACE_DAYS``);
#: both are the ONE number the spec gives, kept beside the rule that reads it.
GRACE_DAYS = 30


# ── Grace window (read from the audit log, not from a column) ────────────────

def deprecated_at(store, tenant_id: str, wf_id: str) -> Any:
    """When this workflow was last deprecated, read from ``audit_events``.

    The audit row is the durable record of *when the decision was made*;
    ``workflows.updated_at`` is not (any later metadata edit moves it, which would
    silently extend or shorten the grace window). No new column, no second
    timestamp to keep in sync — identical to the skill surface.
    """
    with store._conn() as c:
        row = store._fetchone(
            c,
            "SELECT MAX(created_at) AS at FROM audit_events "
            "WHERE event_type='workflow.deprecated' AND tenant_id=%s "
            "AND payload_json->>'workflow_id'=%s",
            (tenant_id, wf_id))
    return dict(row).get("at") if row else None


def grace_deadline(store, tenant_id: str, wf_id: str) -> Any:
    """End of the grace window as an AWARE ``datetime`` (``None`` if never
    deprecated). Kept a datetime on purpose: comparing ISO STRINGS whose UTC
    offsets differ (PG returns +00, the app clock is +07) orders them wrongly,
    which would let an archive through mid-grace."""
    at = deprecated_at(store, tenant_id, wf_id)
    return None if at is None else at + timedelta(days=GRACE_DAYS)


def _grace_until(store, tenant_id: str, wf_id: str) -> str | None:
    deadline = grace_deadline(store, tenant_id, wf_id)
    return None if deadline is None else deadline.isoformat()


def active_blockers(store, wf_id: str) -> dict:
    """What still depends on this workflow and blocks an archive.

    * ``schedules`` — ENABLED auto schedules a person made (the same predicate
      ``routes_workflows`` uses for the ``is_scheduled`` badge), NOT the ones a pack
      trigger owns (``trg_`` rows: the archive disarms them itself, TD-1961);
    * ``runs`` — shifts still in flight, which would otherwise finish against a
      workflow that no longer resolves.
    """
    from services.runtime.triggers.arming import SCHEDULE_ROW_PREFIX

    with store._conn() as c:
        sched = store._fetchall(
            c,
            "SELECT id FROM workflow_schedules WHERE workflow_id=%s "
            "AND enabled=TRUE AND schedule_mode='auto' AND NOT starts_with(id, %s)",
            (wf_id, SCHEDULE_ROW_PREFIX))
        runs = store._fetchall(
            c,
            "SELECT run_id FROM runs WHERE workflow_id=%s "
            "AND status IN ('pending','running','awaiting_approval')",
            (wf_id,))
    return {
        "schedules": [(store._row(r) or {}).get("id") for r in sched],
        "runs": [(store._row(r) or {}).get("run_id") for r in runs],
    }
