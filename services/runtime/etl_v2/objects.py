"""Recording artifacts: copy the objects the migrated recordings point at.

ADR-0069 §4 scopes "thao tác đã ghi" as the recording rows **plus** their artifact on
the S3-compatible store. The rows move in the plan like everything else; the bytes
move here, keyed by ``skill_recordings.source_key`` — the only link v2 stores between
a recording and its object.

Two stores, never one client
============================
The destination client is the canonical gateway (``services.infra.s3_client``, which
reads the v3 settings and carries the non-AWS checksum portability config). The
source client is built from the ETL's **own** keys (``AGENTOS_ETL_SOURCE_S3_*``,
ADR-0069 §4.4) so a long-lived v3 process can never pick up v2 credentials, and so
"copy" can never silently degenerate into "copy onto itself".

Unconfigured source ⇒ ``skipped``, loudly
-----------------------------------------
When the source store is not configured the job reports ``skipped`` with the key
count it did not move. It does not report success: a cutover whose recordings replay
against missing artifacts must be visible in the report, and the runbook carries the
artifact backfill as its own numbered step.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from services.runtime.etl_v2.config import SourceObjectStore, get_dest_bucket
from services.runtime.etl_v2.metrics import ETL_ERRORS, ETL_OBJECTS


@dataclass
class ObjectCopyResult:
    """What happened to the recording artifacts."""

    status: str = "skipped"  # skipped | ok | failed
    keys: int = 0
    copied: int = 0
    already_present: int = 0
    missing_at_source: int = 0
    reason: str = ""
    missing_keys: list[str] = field(default_factory=list)

    def as_dict(self) -> dict[str, object]:
        return {
            "status": self.status,
            "keys": self.keys,
            "copied": self.copied,
            "already_present": self.already_present,
            "missing_at_source": self.missing_at_source,
            "reason": self.reason,
            # Bounded: a report is evidence, not a dump.
            "missing_keys_sample": self.missing_keys[:20],
        }


def source_keys(dst_conn, limit: int | None = None) -> list[str]:
    """Distinct non-empty ``source_key`` values on migrated recordings.

    Read from the DESTINATION: those are precisely the recordings that crossed over,
    so the artifact set follows the row set instead of being guessed from v2.
    """
    sql = (
        "SELECT DISTINCT r.source_key FROM skill_recordings r "
        "JOIN (SELECT DISTINCT dst_id FROM etl_id_map WHERE entity = 'skill_recordings') m "
        "  ON m.dst_id = r.id "
        "WHERE r.source_key IS NOT NULL AND r.source_key <> '' "
        "ORDER BY r.source_key"
    )
    if limit is not None:
        sql += " LIMIT %s"
        rows = dst_conn.execute(sql, (limit,)).fetchall()
    else:
        rows = dst_conn.execute(sql).fetchall()
    return [r[0] for r in rows]


def build_source_client(store: SourceObjectStore):
    """Client for the v2 store, built through the canonical S3 gateway.

    Uses ``services.infra.s3_client.get_s3_client_for`` — the explicit-credentials
    factory added for this exact case (ETL integration request #2) — so there is ONE
    place that knows the non-AWS checksum portability config and ONE metering proxy,
    instead of a second boto3 call living here.

    Still deliberately NOT ``get_s3_client()``: that factory is bound to the v3
    settings. The source coordinates come from ``AGENTOS_ETL_SOURCE_S3_*`` only, so a
    long-lived v3 process cannot pick up v2 credentials and a copy cannot silently
    become a copy-onto-itself.
    """
    from services.infra.s3_client import get_s3_client_for

    return get_s3_client_for(
        store.endpoint or "", store.access_key, store.secret_key, store.region
    )


def copy_recording_artifacts(
    dst_conn,
    store: SourceObjectStore,
    *,
    dry_run: bool = False,
    source_client=None,
    dest_client=None,
) -> ObjectCopyResult:
    """Copy every migrated recording's artifact from the v2 store to the v3 bucket.

    Idempotent: an object already present at the destination with the same size is
    counted as ``already_present`` and not re-uploaded, so a second pass transfers
    nothing. Clients are injectable so the behaviour is testable without a live store.
    """
    result = ObjectCopyResult()
    if dry_run:
        # Nothing was written, so ``etl_id_map`` does not even exist yet: there is no
        # migrated recording set to derive an artifact set from. Say that, rather
        # than reporting a count the run did not establish.
        result.reason = (
            "dry run — no recording rows were written, so the artifact set is not "
            "known yet. Re-run the artifact step after the first write pass."
        )
        return result
    keys = source_keys(dst_conn)
    result.keys = len(keys)
    if not store.configured:
        result.reason = (
            "AGENTOS_ETL_SOURCE_S3_ENDPOINT / _BUCKET not set — recording rows "
            "migrated but their artifacts did NOT. Run the runbook's artifact "
            "backfill step before the department goes live."
        )
        ETL_OBJECTS.labels("skipped").inc(result.keys)
        return result
    dest_bucket = get_dest_bucket()
    if not dest_bucket:
        result.reason = "AGENTOS_S3_BUCKET (destination) is not set"
        ETL_OBJECTS.labels("skipped").inc(result.keys)
        return result

    from services.infra.s3_client import get_s3_client

    src = source_client or build_source_client(store)
    dst = dest_client or get_s3_client()
    for key in keys:
        try:
            head = src.head_object(Bucket=store.bucket, Key=key)
        except Exception:  # noqa: BLE001 — any source-side failure is "missing here"
            result.missing_at_source += 1
            result.missing_keys.append(key)
            ETL_OBJECTS.labels("missing").inc()
            continue
        try:
            existing = dst.head_object(Bucket=dest_bucket, Key=key)
            if existing.get("ContentLength") == head.get("ContentLength"):
                result.already_present += 1
                ETL_OBJECTS.labels("present").inc()
                continue
        except Exception:  # noqa: BLE001 — absent (or unreadable) ⇒ copy it
            pass
        try:
            body = src.get_object(Bucket=store.bucket, Key=key)["Body"].read()
            dst.put_object(Bucket=dest_bucket, Key=key, Body=body)
        except Exception as exc:
            ETL_ERRORS.labels("skill_recordings", "object_store").inc()
            result.status = "failed"
            result.reason = f"copy failed for key {key!r}: {type(exc).__name__}: {exc}"
            return result
        result.copied += 1
        ETL_OBJECTS.labels("copied").inc()
    result.status = "ok"
    if result.missing_at_source:
        result.reason = (
            f"{result.missing_at_source} artifact(s) referenced by a migrated "
            f"recording do not exist in the v2 bucket (replay would fail for those)"
        )
    return result


__all__ = ["ObjectCopyResult", "build_source_client", "copy_recording_artifacts", "source_keys"]
