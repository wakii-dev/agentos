"""Object-store copy: the bytes behind every migrated row that names an object key.

ADR-0069 §4 moves recording rows *and* their artifact; kb-v2-port R-27 adds the
original KB files (``kb_document.object_key``). Before R-27 only
``skill_recordings.source_key`` was copied, so ~279 of 288 migrated documents on v3
local pointed at objects that did not exist (diff report §c). Now the set of key
columns is DATA — every plan entry declaring ``EntitySpec.object_keys`` — and this is
the one copier for all of them.

Which objects
=============
For each declared ``(entity, column)``: the rows the ETL migrated (``etl_id_map``),
their key read from the SOURCE row (the v2 truth), and the destination key computed
with :func:`~services.runtime.etl_v2.spec.translate_object_key` — the same function
the plan used to write the row, so row and object can never disagree (``kb/frt/…``
becomes ``kb/ho/…`` in both places).

Idempotent, verified, never silent
----------------------------------
* already present = same size AND (when the source reports an ETag) the destination
  carries that ETag in its ``etl-source-etag`` metadata ⇒ not re-uploaded;
* every upload is read back and its SHA-256 compared with the source bytes; a
  mismatch fails the copy (``status = failed``) — nothing is reported copied that
  was not verified;
* a key missing in v2 is counted and its ROW ID listed (never the key or content).

Two stores, never one client: the destination is the canonical gateway
(``services.infra.s3_client.get_s3_client``); the source is built from the ETL's own
``AGENTOS_ETL_SOURCE_S3_*`` keys through ``get_s3_client_for`` (ADR-0069 §4.4).
"""
from __future__ import annotations

import hashlib
from dataclasses import dataclass, field

from services.runtime.etl_v2 import schema as sch
from services.runtime.etl_v2.config import SourceObjectStore, get_dest_bucket
from services.runtime.etl_v2.metrics import ETL_ERRORS, ETL_OBJECTS
from services.runtime.etl_v2.spec import translate_object_key

#: Destination object metadata written by the copy (S3 lower-cases user metadata).
META_SHA256 = "etl-sha256"
META_SOURCE_ETAG = "etl-source-etag"


@dataclass(frozen=True)
class ObjectRef:
    """One plan column that holds an object key."""

    entity: str
    src_table: str
    src_column: str
    tenant_segment: int | None


@dataclass
class ObjectCopyResult:
    """What happened to the objects behind the migrated rows."""

    status: str = "skipped"  # skipped | ok | failed
    keys: int = 0
    copied: int = 0
    already_present: int = 0
    missing_at_source: int = 0
    reason: str = ""
    per_entity: dict[str, int] = field(default_factory=dict)
    missing_keys: list[str] = field(default_factory=list)  # in memory only
    missing_ids: list[str] = field(default_factory=list)

    def as_dict(self) -> dict[str, object]:
        return {
            "status": self.status,
            "keys": self.keys,
            "per_entity": dict(self.per_entity),
            "copied": self.copied,
            "already_present": self.already_present,
            "missing_at_source": self.missing_at_source,
            "reason": self.reason,
            # Bounded, and row ids only: an object key is row content (a file name).
            "missing_row_ids_sample": self.missing_ids[:20],
        }


def object_refs(specs) -> list[ObjectRef]:
    """Every object-key column the selected plan declares."""
    refs = []
    for spec in specs:
        reverse = {dst: src for src, dst in {**spec.column_map,
                                             **spec.optional_column_map}.items()}
        for dst_col, segment in spec.object_keys.items():
            refs.append(ObjectRef(spec.entity, spec.src_table, reverse[dst_col], segment))
    return refs


def key_pairs(src_conn, dst_conn, ref: ObjectRef) -> list[tuple[str, str, str]]:
    """``(row id, source key, destination key)`` for every migrated row of ``ref``."""
    pk = sch.primary_key_columns(src_conn, ref.src_table)
    if len(pk) != 1:
        raise ValueError(f"{ref.entity}: object copy needs a single-column source PK")
    src_ids = [r[0] for r in dst_conn.execute(
        "SELECT DISTINCT src_id FROM etl_id_map WHERE entity = %s", (ref.entity,)
    ).fetchall()]
    if not src_ids:
        return []
    rows = src_conn.execute(
        f'SELECT "{pk[0]}"::text, "{ref.src_column}" FROM "{ref.src_table}" '
        f'WHERE "{pk[0]}"::text = ANY(%s) AND COALESCE("{ref.src_column}", \'\') <> \'\' '
        f'ORDER BY 1',
        (src_ids,),
    ).fetchall()
    src_conn.rollback()
    return [
        (row_id, key, str(translate_object_key(key, ref.tenant_segment)))
        for row_id, key in rows
    ]


def build_source_client(store: SourceObjectStore):
    """Client for the v2 store, through the canonical explicit-credentials factory."""
    from services.infra.s3_client import get_s3_client_for

    return get_s3_client_for(
        store.endpoint or "", store.access_key, store.secret_key, store.region
    )


def _present(dst, bucket: str, key: str, head: dict) -> bool:
    try:
        existing = dst.head_object(Bucket=bucket, Key=key)
    except Exception:  # noqa: BLE001 — absent (or unreadable) ⇒ copy it
        return False
    if existing.get("ContentLength") != head.get("ContentLength"):
        return False
    etag = head.get("ETag")
    return not etag or (existing.get("Metadata") or {}).get(META_SOURCE_ETAG) == etag


def _copy_one(src, dst, store, bucket: str, src_key: str, dst_key: str, head: dict) -> None:
    body = src.get_object(Bucket=store.bucket, Key=src_key)["Body"].read()
    digest = hashlib.sha256(body).hexdigest()
    dst.put_object(
        Bucket=bucket, Key=dst_key, Body=body,
        Metadata={META_SHA256: digest, META_SOURCE_ETAG: head.get("ETag") or ""},
    )
    back = dst.get_object(Bucket=bucket, Key=dst_key)["Body"].read()
    if hashlib.sha256(back).hexdigest() != digest:
        raise ValueError("checksum mismatch after upload")


def copy_objects(
    src_conn,
    dst_conn,
    store: SourceObjectStore,
    refs: list[ObjectRef],
    *,
    dry_run: bool = False,
    source_client=None,
    dest_client=None,
) -> ObjectCopyResult:
    """Copy (and verify) every object behind the migrated rows of ``refs``."""
    result = ObjectCopyResult()
    if dry_run:
        result.reason = (
            "dry run — no rows were written, so the migrated object set is not known "
            "yet. The object copy runs with the first write pass."
        )
        return result
    pairs = []
    for ref in refs:
        found = key_pairs(src_conn, dst_conn, ref)
        result.per_entity[ref.entity] = len(found)
        pairs += [(ref.entity, *p) for p in found]
    result.keys = len(pairs)
    if not store.configured:
        result.reason = (
            "AGENTOS_ETL_SOURCE_S3_ENDPOINT / _BUCKET not set — rows migrated but their "
            "objects did NOT. Run the runbook's object step before go-live."
        )
        ETL_OBJECTS.labels("skipped").inc(result.keys)
        return result
    bucket = get_dest_bucket()
    if not bucket:
        result.reason = "AGENTOS_S3_BUCKET (destination) is not set"
        ETL_OBJECTS.labels("skipped").inc(result.keys)
        return result

    from services.infra.s3_client import get_s3_client

    src = source_client or build_source_client(store)
    dst = dest_client or get_s3_client()
    for entity, row_id, src_key, dst_key in pairs:
        try:
            head = src.head_object(Bucket=store.bucket, Key=src_key)
        except Exception:  # noqa: BLE001 — any source-side failure is "missing here"
            result.missing_at_source += 1
            result.missing_keys.append(src_key)
            result.missing_ids.append(f"{entity}:{row_id}")
            ETL_OBJECTS.labels("missing").inc()
            continue
        if _present(dst, bucket, dst_key, head):
            result.already_present += 1
            ETL_OBJECTS.labels("present").inc()
            continue
        try:
            _copy_one(src, dst, store, bucket, src_key, dst_key, head)
        except Exception as exc:
            ETL_ERRORS.labels(entity, "object_store").inc()
            result.status = "failed"
            result.reason = f"copy failed for {entity} row {row_id}: {type(exc).__name__}"
            return result
        result.copied += 1
        ETL_OBJECTS.labels("copied").inc()
    result.status = "ok"
    if result.missing_at_source:
        result.reason = (
            f"{result.missing_at_source} object(s) referenced by a migrated row do not "
            f"exist in the v2 bucket (download / re-ingest would fail for those rows)"
        )
    return result


__all__ = [
    "META_SHA256",
    "META_SOURCE_ETAG",
    "ObjectCopyResult",
    "ObjectRef",
    "build_source_client",
    "copy_objects",
    "key_pairs",
    "object_refs",
]
