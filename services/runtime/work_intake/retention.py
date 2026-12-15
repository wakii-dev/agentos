"""Retention of work-intake files and idle drafts (spec work-intake R-11, OQ-3, D12; T-11).

Three daily sweeps, all called from the ONE retention path
``artifact_retention.expire_all`` (each independent — one failing never skips another):

* :func:`expire_attachments` — an ``active`` file stored more than
  ``AGENTOS_WORK_INTAKE_ATTACHMENT_RETENTION_DAYS`` (180) days ago is deleted from the
  object store and its row marked ``expired`` (the generic order of
  ``object_attachments.retention``: scoped key re-check → delete → mark → audit
  ``work_intake.attachment_expired`` with ids + reason only, never a file name or key).
  A file the owner removed before submit (row ``removed``) is due at the NEXT sweep,
  whatever its age (D15, reason ``removed``).
  The ticket TEXT is kept (OQ-3: the register stays);
* :func:`expire_orphans` — objects under ``tenants/<t>/work-intake/`` with NO row, past the
  same age bound (a failed DB write after the upload);
* :func:`withdraw_idle_drafts` — a ticket never submitted (``draft`` / ``asking``, no
  ``submitted_at``) untouched for ``AGENTOS_WORK_INTAKE_DRAFT_IDLE_DAYS`` (180, D12) is
  moved to ``withdrawn`` through the one transition table, as a ``system`` event on its
  timeline (revision bumped, so an open editor reloads instead of overwriting).

Platform-wide bounds (one FRT register). Batches keyset over ``(created_at,
attachment_id)`` / ``(updated_at, intake_id)``; at most :data:`MAX_PER_RUN` rows per run.
"""
from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone
from typing import Any

from services.runtime.object_attachments import count
from services.runtime.object_attachments import retention as _sweep

from . import AREA, PRE_SUBMIT

logger = logging.getLogger("agentos.runtime.work_intake.retention")

AUDIT_EVENT = "work_intake.attachment_expired"
DRAFT_AUDIT_EVENT = "work_intake.drafts_withdrawn"
EXPIRED_METRIC = "agentos_work_intake_attachments_expired_total"
SKIPPED_METRIC = "agentos_work_intake_attachments_expire_skipped_total"
ORPHAN_METRIC = "agentos_work_intake_orphan_objects_deleted_total"
DRAFT_METRIC = "agentos_work_intake_drafts_withdrawn_total"
BATCH = 500
MAX_PER_RUN = 10 * BATCH
ORPHAN_MAX_PER_RUN = 1000
#: Timeline text of a draft the sweep withdrew.
IDLE_NOTE = "Nháp không cập nhật {days} ngày — tự rút"

#: Statuses due at the NEXT sweep whatever their age (D15): a file the owner took off
#: (``attachments.remove_attachment``) — its object goes, the row becomes ``expired``.
DUE_NOW = ("removed",)

SPEC = _sweep.SweepSpec(
    area=AREA, table="work_intake_attachments", audit_event=AUDIT_EVENT,
    expired_metric=EXPIRED_METRIC,
    expired_doc="Work-intake files deleted by the retention sweep",
    skipped_metric=SKIPPED_METRIC,
    skipped_doc="Work-intake files the retention sweep left in place",
    orphan_metric=ORPHAN_METRIC,
    orphan_doc="Work-intake objects without a row deleted by the sweep",
    due_statuses=("active", *DUE_NOW),
)

#: ``active`` past the age bound (reason ``age``) or a :data:`DUE_NOW` status (reason = the
#: status) — the reason lands in the audit payload and the metric label.
_CANDIDATES_SQL = (
    "SELECT attachment_id, intake_id, tenant_id, object_key, created_at, "
    "CASE WHEN status = 'active' THEN 'age' ELSE status END AS reason "
    "FROM work_intake_attachments "
    "WHERE ((status = 'active' AND created_at < %s) OR status = ANY(%s)) "
    "AND (created_at, attachment_id) > (%s::timestamptz, %s) "
    "ORDER BY created_at, attachment_id LIMIT %s")
_IDLE_SQL = (
    "SELECT * FROM work_intake WHERE status = ANY(%s) AND submitted_at IS NULL "
    "AND updated_at < %s ORDER BY updated_at, intake_id LIMIT %s FOR UPDATE SKIP LOCKED")


def _days() -> tuple[int, int]:
    from services.api.config_run_limits import (
        get_work_intake_attachment_retention_days, get_work_intake_draft_idle_days,
    )
    return get_work_intake_attachment_retention_days(), get_work_intake_draft_idle_days()


def candidates(store: Any, *, age_cutoff: datetime,
               after: tuple[datetime, str] = (_sweep.EPOCH, ""), limit: int = BATCH
               ) -> list[dict]:
    """One keyset page of due files (platform-wide): ``active`` ones older than
    ``age_cutoff`` and every :data:`DUE_NOW` one."""
    with store._conn() as c:
        rows = store._fetchall(c, _CANDIDATES_SQL,
                               (age_cutoff, list(DUE_NOW), after[0], after[1], limit))
    return [dict(r) for r in rows]


def expire_attachments(store: Any, *, now: datetime | None = None, client: Any = None,
                       bucket: str | None = None, attachment_days: int | None = None,
                       max_rows: int = MAX_PER_RUN) -> dict[str, Any]:
    """Expire every due file (bounded). Idempotent: an expired row is no longer due."""
    client, bucket = _sweep.resolve_target(client, bucket)
    now = now or datetime.now(timezone.utc)
    age_cutoff = now - timedelta(days=attachment_days or _days()[0])

    def page(*, after: tuple[datetime, str], limit: int) -> list[dict]:
        return candidates(store, age_cutoff=age_cutoff, after=after, limit=limit)

    return _sweep.expire_rows(store, SPEC, page=page, client=client, bucket=bucket,
                              batch=BATCH, max_rows=max_rows)


def expire_orphans(store: Any, *, now: datetime | None = None, client: Any = None,
                   bucket: str | None = None, attachment_days: int | None = None,
                   max_deletes: int = ORPHAN_MAX_PER_RUN) -> dict[str, Any]:
    """Delete work-intake objects with NO row older than the file retention bound."""
    client, bucket = _sweep.resolve_target(client, bucket)
    now = now or datetime.now(timezone.utc)
    cutoff = now - timedelta(days=attachment_days or _days()[0])
    return _sweep.expire_orphans(store, SPEC, cutoff=cutoff, client=client, bucket=bucket,
                                 max_deletes=max_deletes)


def withdraw_idle_drafts(store: Any, *, now: datetime | None = None, idle_days: int | None = None,
                         max_rows: int = MAX_PER_RUN, **_ignored: Any) -> dict[str, Any]:
    """Withdraw never-submitted tickets idle past the D12 bound. ``**_ignored`` takes the
    ``client`` / ``bucket`` every ``expire_all`` sweep is called with."""
    from .store import _move, _update

    now = now or datetime.now(timezone.utc)
    days = idle_days or _days()[1]
    cutoff = now - timedelta(days=days)
    by_tenant: dict[str, int] = {}
    done = 0
    while done < max_rows:
        with store._conn() as c:
            rows = [dict(r) for r in store._fetchall(
                c, _IDLE_SQL, (list(PRE_SUBMIT), cutoff, min(BATCH, max_rows - done)))]
            for row in rows:
                _move(store, c, row, "withdrawn", actor_sub="system", actor_kind="system",
                      now=now, body=IDLE_NOTE.format(days=days))
                _update(store, c, row, now, status="withdrawn")
                by_tenant[row["tenant_id"]] = by_tenant.get(row["tenant_id"], 0) + 1
        done += len(rows)
        if len(rows) < BATCH:
            break
    for tenant, n in sorted(by_tenant.items()):
        store.audit(event_type=DRAFT_AUDIT_EVENT, tenant_id=tenant, actor="system",
                    payload={"count": n, "idle_days": days})
        for _ in range(n):
            count(DRAFT_METRIC, "Idle work-intake drafts withdrawn by the sweep")
    logger.info("work-intake drafts: %d withdrawn (idle > %d days)", done, days)
    return {"withdrawn": by_tenant, "more": done >= max_rows}


__all__ = ["AUDIT_EVENT", "BATCH", "DRAFT_AUDIT_EVENT", "DRAFT_METRIC", "DUE_NOW",
           "EXPIRED_METRIC",
           "IDLE_NOTE", "MAX_PER_RUN", "ORPHAN_MAX_PER_RUN", "ORPHAN_METRIC", "SKIPPED_METRIC",
           "SPEC", "candidates", "expire_attachments", "expire_orphans", "withdraw_idle_drafts"]
