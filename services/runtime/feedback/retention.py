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
"""
from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone
from typing import Any, Iterator

from botocore.exceptions import BotoCoreError, ClientError

from services.infra.object_key_scope import ObjectKeyScopeError, tenant_key_prefix

from . import count
from .attachments import scoped_key

logger = logging.getLogger("agentos.runtime.feedback.retention")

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
_EPOCH = datetime(1970, 1, 1, tzinfo=timezone.utc)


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


def _skip(tally: dict, row: dict, reason: str) -> None:
    tally["skipped"][reason] = tally["skipped"].get(reason, 0) + 1
    count(SKIPPED_METRIC, "Feedback attachments the retention sweep left in place",
          reason=reason)


def _expire_one(store: Any, client: Any, bucket: str, row: dict, tally: dict) -> None:
    try:
        key = scoped_key(row)
    except ObjectKeyScopeError:
        logger.error("feedback retention: attachment %s (tenant %s) has an out-of-scope "
                     "key — not deleted", row["attachment_id"], row["tenant_id"])
        _skip(tally, row, "out_of_scope")
        return
    try:
        client.delete_object(Bucket=bucket, Key=key)
    except (ClientError, BotoCoreError) as exc:
        logger.error("feedback retention: delete of attachment %s failed: %s",
                     row["attachment_id"], exc)
        _skip(tally, row, "delete_failed")
        return
    with store._conn() as c:
        cur = store._exec(
            c, "UPDATE platform_feedback_attachments SET status = 'expired' "
               "WHERE attachment_id = %s AND tenant_id = %s AND status = 'active'",
            (row["attachment_id"], row["tenant_id"]))
    if not getattr(cur, "rowcount", 1):
        return  # changed under us (already expired/removed): object gone, nothing to record
    store.audit(event_type=AUDIT_EVENT, tenant_id=row["tenant_id"], actor="system",
                payload={"feedback_id": row["feedback_id"],
                         "attachment_id": row["attachment_id"], "reason": row["reason"]})
    count(EXPIRED_METRIC, "Feedback attachments deleted by the retention sweep",
          reason=row["reason"])
    tally["expired"][row["reason"]] = tally["expired"].get(row["reason"], 0) + 1


def expire_attachments(store: Any, *, now: datetime | None = None, client: Any = None,
                       bucket: str | None = None, attachment_days: int | None = None,
                       closed_days: int | None = None,
                       max_rows: int = MAX_PER_RUN) -> dict[str, Any]:
    """Expire every due attachment (bounded by ``max_rows``). Idempotent: an expired row
    is no longer ``active``; a second run the same day finds nothing new."""
    if client is None:
        from services.infra.s3_client import get_s3_client

        client = get_s3_client()
    if bucket is None:
        from services.api.config import get_s3_bucket

        bucket = get_s3_bucket()
    default_age, default_closed = _days()
    now = now or datetime.now(timezone.utc)
    age_cutoff = now - timedelta(days=attachment_days or default_age)
    closed_cutoff = now - timedelta(days=closed_days or default_closed)
    tally: dict[str, Any] = {"expired": {}, "skipped": {}, "more": False}
    after, seen = (_EPOCH, ""), 0
    while seen < max_rows:
        want = min(BATCH, max_rows - seen)
        page = candidates(store, age_cutoff=age_cutoff, closed_cutoff=closed_cutoff,
                          after=after, limit=want + 1)  # +1 = peek: is anything left?
        rows = page[:want]
        for row in rows:
            _expire_one(store, client, bucket, row, tally)
        seen += len(rows)
        if len(page) <= want:
            break  # nothing past this page
        tally["more"] = seen >= max_rows  # the peeked row is left for the next run
        after = (rows[-1]["created_at"], rows[-1]["attachment_id"])
    logger.info("feedback retention: expired %s, skipped %s%s", tally["expired"],
                tally["skipped"], " (more left for the next run)" if tally["more"] else "")
    return tally


def _known_keys(store: Any, keys: list[str]) -> set[str]:
    """The keys among ``keys`` that have an attachment row (any status)."""
    if not keys:
        return set()
    with store._conn() as c:
        rows = store._fetchall(c, "SELECT object_key FROM platform_feedback_attachments "
                                  "WHERE object_key = ANY(%s)", (keys,))
    return {str(r["object_key"] if isinstance(r, dict) else r[0]) for r in rows}


def _orphan_pages(client: Any, bucket: str) -> Iterator[tuple[str, list[dict]]]:
    """``(tenant, objects)`` per listing page under every ``tenants/<t>/feedback/``."""
    from ..artifact_retention import TENANT_ROOT, child_names, list_pages

    for tenant in child_names(client, bucket, f"{TENANT_ROOT}/"):
        try:
            prefix = tenant_key_prefix(tenant, "feedback")
        except ObjectKeyScopeError:
            continue  # not a tenant folder name we could have minted
        for page in list_pages(client, bucket, prefix):
            yield tenant, list(page.get("Contents") or [])


def expire_orphans(store: Any, *, now: datetime | None = None, client: Any = None,
                   bucket: str | None = None, attachment_days: int | None = None,
                   max_deletes: int = ORPHAN_MAX_PER_RUN) -> dict[str, Any]:
    """Delete feedback objects that have NO attachment row and were last modified more
    than the R-16 attachment retention bound ago (90 d — a failed DB write after the
    upload, R-8 ``record_orphans``). Its OWN daily sweep in ``expire_all`` (a listing
    failure never hides the row sweep's tally). At most ``max_deletes`` per run;
    logged + metric only (no row ⇒ no tenant audit subject). An S3 delete error is
    logged and left for the next day."""
    if client is None:
        from services.infra.s3_client import get_s3_client

        client = get_s3_client()
    if bucket is None:
        from services.api.config import get_s3_bucket

        bucket = get_s3_bucket()
    now = now or datetime.now(timezone.utc)
    cutoff = now - timedelta(days=attachment_days or _days()[0])
    out: dict[str, Any] = {"deleted": 0, "failed": 0, "more": False}
    for tenant, objs in _orphan_pages(client, bucket):
        old = [o["Key"] for o in objs
               if isinstance(o.get("LastModified"), datetime) and o["LastModified"] < cutoff]
        known = _known_keys(store, old)
        for key in (k for k in old if k not in known):
            if out["deleted"] >= max_deletes:
                out["more"] = True
                return out
            try:
                client.delete_object(Bucket=bucket, Key=key)
            except (ClientError, BotoCoreError) as exc:
                logger.error("feedback retention: orphan delete failed (tenant %s): %s",
                             tenant, exc)
                out["failed"] += 1
                continue
            logger.warning("feedback retention: deleted orphan object %s (tenant %s)",
                           key, tenant)
            count(ORPHAN_METRIC, "Feedback objects without a row deleted by the sweep")
            out["deleted"] += 1
    return out


__all__ = ["AUDIT_EVENT", "BATCH", "EXPIRED_METRIC", "MAX_PER_RUN",
           "ORPHAN_MAX_PER_RUN", "ORPHAN_METRIC", "SKIPPED_METRIC", "candidates",
           "expire_attachments", "expire_orphans"]
