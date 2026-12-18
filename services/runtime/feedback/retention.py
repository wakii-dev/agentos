"""Retention of feedback attachments (spec platform-feedback R-16, AD-30, GitLab #1819).

An ``active`` attachment expires when (a) it was stored more than
``AGENTOS_FEEDBACK_ATTACHMENT_RETENTION_DAYS`` (90) days ago, OR (b) its report is
``closed`` NOW and the latest ``status_changed → closed`` event is older than
``AGENTOS_FEEDBACK_CLOSED_RETENTION_DAYS`` (30) days (a reopened report is not closed,
so (b) does not hold for it). Platform-wide — the bounds are not per tenant.

Expiring one attachment, in this order (a failure in between leaves an ``active`` row
whose object is already gone — retried next day, never an orphan object):

1. re-check the key against the ROW's tenant + report (``attachments.scoped_key`` —
   the same check as every reader); out of scope ⇒ nothing deleted, counted ``skipped``
   (``out_of_scope``), logged for a human;
2. ``delete_object`` on the canonical client (deleting a missing key is a no-op, so a
   re-run is safe); an S3 error ⇒ counted ``skipped`` (``delete_failed``), row kept;
3. ``UPDATE … SET status = 'expired' WHERE attachment_id AND tenant_id AND status =
   'active'`` (the row stays for audit; downloads/detail read ``active`` only);
4. audit ``feedback.attachment_expired`` in the row's tenant (ids + reason, never the
   key or the file name) + ``agentos_feedback_attachments_expired_total{reason}``.

Scheduling: the ONE retention path — ``artifact_retention.expire_all`` (daily job
``job:workflow-ocr-expiry``, ``claim_day`` once per day) calls :func:`expire_attachments`.
Batches of :data:`BATCH` rows, keyset over ``(created_at, attachment_id)`` so a skipped
row cannot starve the rest; at most :data:`MAX_PER_RUN` rows per run (the rest the next
day). :func:`expire_orphans` — its OWN daily sweep in ``expire_all`` — deletes objects
under ``tenants/<t>/feedback/`` that have NO row and are older than the attachment
retention bound (90 d; bounded per run). Harness: **Security** (data minimisation) ·
**Governance** (audited).

The order of operations and the orphan listing are the generic
``object_attachments.retention`` (spec work-intake S0 / AD-1); this module owns WHICH rows
are due (:data:`_CANDIDATES_SQL`, the two day bounds) and the feedback names.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any

from services.runtime.object_attachments import retention as _sweep

from .attachments import AREA

AUDIT_EVENT = "feedback.attachment_expired"
EXPIRED_METRIC = "agentos_feedback_attachments_expired_total"
SKIPPED_METRIC = "agentos_feedback_attachments_expire_skipped_total"
ORPHAN_METRIC = "agentos_feedback_orphan_objects_deleted_total"
BATCH = 500
MAX_PER_RUN = 10 * BATCH
# Orphan objects (no row) are deleted only past the R-16 AGE bound, never sooner
# (review 1b pass 2 #1): "no row found" fails OPEN when the lookup is wrong (two
# environments sharing a bucket, RLS FORCE later), so a wrong answer can only delete
# what the age rule would delete anyway. Also covers an upload whose row is in flight.
#: At most this many orphan objects deleted per run (the rest the next day).
ORPHAN_MAX_PER_RUN = 1000

#: The feedback sweep — table, audit event and metric names.
SPEC = _sweep.SweepSpec(
    area=AREA, table="platform_feedback_attachments", audit_event=AUDIT_EVENT,
    expired_metric=EXPIRED_METRIC,
    expired_doc="Feedback attachments deleted by the retention sweep",
    skipped_metric=SKIPPED_METRIC,
    skipped_doc="Feedback attachments the retention sweep left in place",
    orphan_metric=ORPHAN_METRIC,
    orphan_doc="Feedback objects without a row deleted by the sweep",
)

#: Candidates in keyset order. ``reason`` = which rule matched (age wins when both do).
_CANDIDATES_SQL = (
    "SELECT a.attachment_id, a.feedback_id, a.tenant_id, a.object_key, a.created_at, "
    "CASE WHEN a.created_at < %s THEN 'age' ELSE 'closed' END AS reason "
    "FROM platform_feedback_attachments a "
    "JOIN platform_feedback f ON f.feedback_id = a.feedback_id AND f.tenant_id = a.tenant_id "
    "WHERE a.status = 'active' AND (a.created_at, a.attachment_id) > (%s::timestamptz, %s) "
    "AND (a.created_at < %s OR (f.status = 'closed' AND ("
    "  SELECT max(e.created_at) FROM platform_feedback_events e "
    "  WHERE e.feedback_id = f.feedback_id AND e.kind = 'status_changed' "
    "  AND e.to_status = 'closed') < %s)) "
    "ORDER BY a.created_at, a.attachment_id LIMIT %s")
_EPOCH = _sweep.EPOCH


def _days() -> tuple[int, int]:
    from services.api.config_run_limits import (
        get_feedback_attachment_retention_days, get_feedback_closed_retention_days,
    )
    return get_feedback_attachment_retention_days(), get_feedback_closed_retention_days()


def candidates(store: Any, *, age_cutoff: datetime, closed_cutoff: datetime,
               after: tuple[datetime, str] = (_EPOCH, ""), limit: int = BATCH) -> list[dict]:
    """One keyset page of expirable ``active`` attachments (platform-wide)."""
    with store._conn() as c:
        rows = store._fetchall(c, _CANDIDATES_SQL, (age_cutoff, after[0], after[1],
                                                    age_cutoff, closed_cutoff, limit))
    return [dict(r) for r in rows]


def expire_attachments(store: Any, *, now: datetime | None = None, client: Any = None,
                       bucket: str | None = None, attachment_days: int | None = None,
                       closed_days: int | None = None,
                       max_rows: int = MAX_PER_RUN) -> dict[str, Any]:
    """Expire every due attachment (bounded by ``max_rows``). Idempotent: an expired row
    is no longer ``active``; a second run the same day finds nothing new."""
    client, bucket = _sweep.resolve_target(client, bucket)
    default_age, default_closed = _days()
    now = now or datetime.now(timezone.utc)
    age_cutoff = now - timedelta(days=attachment_days or default_age)
    closed_cutoff = now - timedelta(days=closed_days or default_closed)

    def page(*, after: tuple[datetime, str], limit: int) -> list[dict]:
        return candidates(store, age_cutoff=age_cutoff, closed_cutoff=closed_cutoff,
                          after=after, limit=limit)

    return _sweep.expire_rows(store, SPEC, page=page, client=client, bucket=bucket,
                              batch=BATCH, max_rows=max_rows)


def expire_orphans(store: Any, *, now: datetime | None = None, client: Any = None,
                   bucket: str | None = None, attachment_days: int | None = None,
                   max_deletes: int = ORPHAN_MAX_PER_RUN) -> dict[str, Any]:
    """Delete feedback objects that have NO attachment row and were last modified more
    than the R-16 attachment retention bound ago (90 d — a failed DB write after the
    upload, R-8 ``record_orphans``). Its OWN daily sweep in ``expire_all`` (a listing
    failure never hides the row sweep's tally). At most ``max_deletes`` per run;
    logged + metric only (no row ⇒ no tenant audit subject). An S3 delete error is
    logged and left for the next day."""
    client, bucket = _sweep.resolve_target(client, bucket)
    now = now or datetime.now(timezone.utc)
    cutoff = now - timedelta(days=attachment_days or _days()[0])
    return _sweep.expire_orphans(store, SPEC, cutoff=cutoff, client=client, bucket=bucket,
                                 max_deletes=max_deletes)


__all__ = ["AUDIT_EVENT", "BATCH", "EXPIRED_METRIC", "MAX_PER_RUN",
           "ORPHAN_MAX_PER_RUN", "ORPHAN_METRIC", "SKIPPED_METRIC", "SPEC", "candidates",
           "expire_attachments", "expire_orphans"]
