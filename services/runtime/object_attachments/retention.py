"""Retention of attachment objects — the row sweep and the orphan sweep of one area.

Extracted from ``feedback/retention.py`` (spec work-intake S0 / AD-1; platform-feedback
R-16, AD-30). The caller owns WHICH rows are due (its own SQL, its own day bounds) and
hands :func:`expire_rows` a keyset ``page`` function; this module owns HOW one row
expires, in this order (a failure in between leaves an ``active`` row whose object is
already gone — retried next day, never an orphan object):

1. re-check the key against the ROW's tenant + owner (``AttachmentArea.scoped_key`` — the
   same check as every reader); out of scope ⇒ nothing deleted, ``skipped``
   (``out_of_scope``), logged for a human;
2. ``delete_object`` on the canonical client (deleting a missing key is a no-op, so a
   re-run is safe); an S3 error ⇒ ``skipped`` (``delete_failed``), row kept;
3. ``UPDATE <table> SET status = 'expired' WHERE attachment_id AND tenant_id AND status =
   ANY(spec.due_statuses)`` (the row stays for audit). ``due_statuses`` defaults to
   ``('active',)``; an area whose people may take a file off (``removed``, object kept until
   the sweep) adds that status so the object goes at the next sweep (work-intake D15);
4. audit ``spec.audit_event`` in the row's tenant (ids + reason, never the key or the
   file name) + ``spec.expired_metric{reason}``.

:func:`expire_orphans` deletes objects under ``tenants/<t>/<area>/`` that have NO row and
were last modified before ``cutoff`` (bounded per run; logged + metric only — no row ⇒ no
tenant audit subject). "No row found" fails OPEN when the lookup is wrong (two
environments sharing a bucket, RLS later), so the caller passes its AGE bound as the
cutoff: a wrong answer can only delete what the age rule would delete anyway.

Scheduling stays with the ONE retention path, ``artifact_retention.expire_all``, through
the caller's module. Harness: **Security** (data minimisation) · **Governance** (audited).
"""
from __future__ import annotations

import logging
import re
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Callable, Iterator

from botocore.exceptions import BotoCoreError, ClientError

from services.infra.object_key_scope import ObjectKeyScopeError, tenant_key_prefix

from .files import AttachmentArea

logger = logging.getLogger("agentos.runtime.object_attachments.retention")

EPOCH = datetime(1970, 1, 1, tzinfo=timezone.utc)
_TABLE = re.compile(r"^[a-z_][a-z0-9_]*$")

#: A keyset page: ``page(after=(created_at, attachment_id), limit=n)`` → due rows (status
#: in ``SweepSpec.due_statuses``; ``attachment_id``, owner column, ``tenant_id``,
#: ``object_key``, ``created_at``, ``reason``) ordered by ``(created_at, attachment_id)``.
PageFn = Callable[..., list[dict]]

#: The status the sweep writes; never a due status (an expired row is done).
EXPIRED = "expired"


@dataclass(frozen=True)
class SweepSpec:
    """One area's sweep: its attachments table (``attachment_id``, ``tenant_id``,
    ``object_key``, ``status``), audit event and metric names, and the row statuses the
    sweep may expire (``due_statuses``; WHICH of those rows are due stays the caller's
    ``page`` SQL)."""

    area: AttachmentArea
    table: str
    audit_event: str
    expired_metric: str
    expired_doc: str
    skipped_metric: str
    skipped_doc: str
    orphan_metric: str
    orphan_doc: str
    due_statuses: tuple[str, ...] = ("active",)

    def __post_init__(self) -> None:
        if not _TABLE.match(self.table):
            raise ValueError(f"SweepSpec: bad table name {self.table!r}")
        if (not self.due_statuses or EXPIRED in self.due_statuses
                or not all(isinstance(s, str) and _TABLE.match(s) for s in self.due_statuses)):
            raise ValueError(f"SweepSpec: bad due_statuses {self.due_statuses!r}")

    @property
    def label(self) -> str:
        return f"{self.area.area} retention"


def resolve_target(client: Any = None, bucket: str | None = None) -> tuple[Any, str]:
    """The canonical S3 client + bucket unless the caller passed them."""
    if client is None:
        from services.infra.s3_client import get_s3_client

        client = get_s3_client()
    if bucket is None:
        from services.api.config import get_s3_bucket

        bucket = get_s3_bucket()
    return client, bucket


def _skip(spec: SweepSpec, tally: dict, reason: str) -> None:
    tally["skipped"][reason] = tally["skipped"].get(reason, 0) + 1
    spec.area.count(spec.skipped_metric, spec.skipped_doc, reason=reason)


def _expire_one(store: Any, spec: SweepSpec, client: Any, bucket: str, row: dict,
                tally: dict) -> None:
    try:
        key = spec.area.scoped_key(row)
    except ObjectKeyScopeError:
        logger.error("%s: attachment %s (tenant %s) has an out-of-scope key — not deleted",
                     spec.label, row["attachment_id"], row["tenant_id"])
        _skip(spec, tally, "out_of_scope")
        return
    try:
        client.delete_object(Bucket=bucket, Key=key)
    except (ClientError, BotoCoreError) as exc:
        logger.error("%s: delete of attachment %s failed: %s", spec.label,
                     row["attachment_id"], exc)
        _skip(spec, tally, "delete_failed")
        return
    with store._conn() as c:
        cur = store._exec(
            c, f"UPDATE {spec.table} SET status = 'expired' "  # noqa: S608 — validated name
               "WHERE attachment_id = %s AND tenant_id = %s AND status = ANY(%s)",
            (row["attachment_id"], row["tenant_id"], list(spec.due_statuses)))
    if not getattr(cur, "rowcount", 1):
        return  # changed under us (no longer a due status): object gone, nothing to record
    owner = spec.area.owner_field
    store.audit(event_type=spec.audit_event, tenant_id=row["tenant_id"], actor="system",
                payload={owner: row[owner], "attachment_id": row["attachment_id"],
                         "reason": row["reason"]})
    spec.area.count(spec.expired_metric, spec.expired_doc, reason=row["reason"])
    tally["expired"][row["reason"]] = tally["expired"].get(row["reason"], 0) + 1


def expire_rows(store: Any, spec: SweepSpec, *, page: PageFn, client: Any, bucket: str,
                batch: int, max_rows: int) -> dict[str, Any]:
    """Expire every due row ``page`` yields (bounded by ``max_rows``, ``batch`` per page).
    Idempotent: an expired row is no longer a due status. ``more`` = rows really remain
    (one row past the bound is peeked, never processed)."""
    tally: dict[str, Any] = {"expired": {}, "skipped": {}, "more": False}
    after, seen = (EPOCH, ""), 0
    while seen < max_rows:
        want = min(batch, max_rows - seen)
        rows_page = page(after=after, limit=want + 1)  # +1 = peek: is anything left?
        rows = rows_page[:want]
        for row in rows:
            _expire_one(store, spec, client, bucket, row, tally)
        seen += len(rows)
        if len(rows_page) <= want:
            break  # nothing past this page
        tally["more"] = seen >= max_rows  # the peeked row is left for the next run
        after = (rows[-1]["created_at"], rows[-1]["attachment_id"])
    logger.info("%s: expired %s, skipped %s%s", spec.label, tally["expired"],
                tally["skipped"], " (more left for the next run)" if tally["more"] else "")
    return tally


def known_keys(store: Any, spec: SweepSpec, keys: list[str]) -> set[str]:
    """The keys among ``keys`` that have an attachment row (any status)."""
    if not keys:
        return set()
    with store._conn() as c:
        rows = store._fetchall(
            c, f"SELECT object_key FROM {spec.table} "  # noqa: S608 — validated name
               "WHERE object_key = ANY(%s)", (keys,))
    return {str(r["object_key"] if isinstance(r, dict) else r[0]) for r in rows}


def _orphan_pages(spec: SweepSpec, client: Any, bucket: str
                  ) -> Iterator[tuple[str, list[dict]]]:
    """``(tenant, objects)`` per listing page under every ``tenants/<t>/<area>/``."""
    from ..artifact_retention import TENANT_ROOT, child_names, list_pages

    for tenant in child_names(client, bucket, f"{TENANT_ROOT}/"):
        try:
            prefix = tenant_key_prefix(tenant, spec.area.area)
        except ObjectKeyScopeError:
            continue  # not a tenant folder name we could have minted
        for listing in list_pages(client, bucket, prefix):
            yield tenant, list(listing.get("Contents") or [])


def expire_orphans(store: Any, spec: SweepSpec, *, cutoff: datetime, client: Any,
                   bucket: str, max_deletes: int) -> dict[str, Any]:
    """Delete objects of the area with NO row, last modified before ``cutoff``. At most
    ``max_deletes`` per run (``more`` = some left); an S3 delete error is logged,
    counted ``failed`` and left for the next day."""
    out: dict[str, Any] = {"deleted": 0, "failed": 0, "more": False}
    for tenant, objs in _orphan_pages(spec, client, bucket):
        old = [o["Key"] for o in objs
               if isinstance(o.get("LastModified"), datetime) and o["LastModified"] < cutoff]
        known = known_keys(store, spec, old)
        for key in (k for k in old if k not in known):
            if out["deleted"] >= max_deletes:
                out["more"] = True
                return out
            try:
                client.delete_object(Bucket=bucket, Key=key)
            except (ClientError, BotoCoreError) as exc:
                logger.error("%s: orphan delete failed (tenant %s): %s", spec.label,
                             tenant, exc)
                out["failed"] += 1
                continue
            logger.warning("%s: deleted orphan object %s (tenant %s)", spec.label, key,
                           tenant)
            spec.area.count(spec.orphan_metric, spec.orphan_doc)
            out["deleted"] += 1
    return out


__all__ = ["EPOCH", "EXPIRED", "PageFn", "SweepSpec", "expire_orphans", "expire_rows", "known_keys",
           "resolve_target"]
