"""Source side of the FAQ golden build (T-1): READ-ONLY extraction + eval-bucket IO.

Two boundaries, both fail-loud:

* **the v3 CI database** — the documents, their content and the v2 reference FAQ that
  the ETL carried over (``kb_document`` / ``kb_faq`` / ``etl_id_map``). Every
  connection is opened with ``SET TRANSACTION READ ONLY`` first; a server that
  refuses it aborts the build instead of running unguarded. Only ``SELECT`` is ever
  issued, always parameterized.
* **object storage** — GET of the original files from the source bucket, and
  PUT/GET of the golden bundle in the access-controlled ``eval`` bucket (OQ-3). One
  boto3 factory (:func:`s3_client`) serves both, path-style addressing, TLS verify
  on unless the endpoint is the local plain-HTTP port-forward.

Credentials never appear on ``argv``: the CLI reads them from named environment
variables through an INJECTED mapping (the same pattern as ``kb_eval_auth``), and no
function here logs a DSN, key or secret.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Iterable, Mapping, Sequence

#: Environment variable names (read through an injected mapping, never the process env).
SOURCE_DSN_ENV = "KB_FAQ_GOLDEN_SOURCE_DSN"
SOURCE_S3_ENDPOINT_ENV = "KB_FAQ_GOLDEN_SOURCE_S3_ENDPOINT"
SOURCE_S3_BUCKET_ENV = "KB_FAQ_GOLDEN_SOURCE_S3_BUCKET"
SOURCE_S3_ACCESS_ENV = "KB_FAQ_GOLDEN_SOURCE_S3_ACCESS_KEY"
SOURCE_S3_SECRET_ENV = "KB_FAQ_GOLDEN_SOURCE_S3_SECRET_KEY"  # noqa: S105 - env var NAME
EVAL_S3_ENDPOINT_ENV = "KB_FAQ_GOLDEN_EVAL_S3_ENDPOINT"
EVAL_S3_ACCESS_ENV = "KB_FAQ_GOLDEN_EVAL_S3_ACCESS_KEY"
EVAL_S3_SECRET_ENV = "KB_FAQ_GOLDEN_EVAL_S3_SECRET_KEY"  # noqa: S105 - env var NAME

_DOC_SQL = (
    "SELECT d.id, d.title, d.mime_type, d.content, d.object_key, d.status "
    "FROM kb_document d WHERE d.id = ANY(%(ids)s::bigint[]) ORDER BY d.id")
_IDMAP_SQL = (
    "SELECT src_id, dst_id FROM etl_id_map "
    "WHERE entity = 'kb_document' AND dst_id = ANY(%(ids)s::text[])")
_FAQ_SQL = (
    "SELECT f.id, f.source_document_id, f.question, f.answer, f.answer_spans, "
    "       f.section_ord, f.section_path, f.status, (f.edited_by IS NOT NULL) AS edited, "
    "       f.created_at "
    "FROM kb_faq f WHERE f.source_document_id = ANY(%(ids)s::bigint[]) "
    "  AND f.origin = 'generated' ORDER BY f.source_document_id, f.id")


class SourceError(RuntimeError):
    """The source cannot be read safely (missing credential, not read-only, …)."""


def require(env: Mapping[str, str], name: str) -> str:
    value = (env.get(name) or "").strip()
    if not value:
        raise SourceError(f"environment variable {name} is not set")
    return value


# ── database (read-only) ─────────────────────────────────────────────────────


def connect_read_only(dsn: str) -> Any:
    """A psycopg connection whose transaction is READ ONLY — or a loud failure."""
    import psycopg
    from psycopg.rows import dict_row

    conn = psycopg.connect(dsn, row_factory=dict_row, autocommit=False, connect_timeout=15)
    conn.execute("SET TRANSACTION READ ONLY")
    row = conn.execute("SELECT current_setting('transaction_read_only') AS ro").fetchone()
    if not row or row["ro"] != "on":
        conn.close()
        raise SourceError("source transaction is not read-only — refusing to continue")
    return conn


@dataclass(frozen=True)
class SourceRows:
    documents: list[dict[str, Any]]
    idmap: dict[int, int]            # v3 id → v2 id
    faqs: list[dict[str, Any]]


def read_source(conn: Any, ids: Sequence[int]) -> SourceRows:
    """The three SELECTs the build needs, nothing else."""
    wanted = [int(i) for i in ids]
    docs = [dict(r) for r in conn.execute(_DOC_SQL, {"ids": wanted}).fetchall()]
    idmap = {int(r["dst_id"]): int(r["src_id"])
             for r in conn.execute(_IDMAP_SQL, {"ids": [str(i) for i in wanted]}).fetchall()
             if str(r["src_id"]).isdigit() and str(r["dst_id"]).isdigit()}
    faqs = [dict(r) for r in conn.execute(_FAQ_SQL, {"ids": wanted}).fetchall()]
    conn.rollback()
    missing = sorted(set(wanted) - {int(d["id"]) for d in docs})
    if missing:
        raise SourceError(f"documents not found in the source: {missing}")
    return SourceRows(documents=docs, idmap=idmap, faqs=faqs)


def reference_set(created_at: Any, periods: Mapping[str, Mapping[str, Any]]) -> str | None:
    """Which reference set a generated FAQ belongs to, by creation time (UTC ISO)."""
    from datetime import datetime

    if created_at is None:
        return None
    stamp = created_at if isinstance(created_at, datetime) else datetime.fromisoformat(
        str(created_at))
    for name in sorted(periods):
        window = periods[name] or {}
        start = datetime.fromisoformat(window["from"]) if window.get("from") else None
        end = datetime.fromisoformat(window["to"]) if window.get("to") else None
        if (start is None or stamp >= start) and (end is None or stamp < end):
            return name
    return None


# ── object storage ───────────────────────────────────────────────────────────


def s3_client(endpoint: str, access_key: str, secret_key: str) -> Any:
    """One boto3 factory for both buckets. TLS verify stays on for https endpoints."""
    import boto3
    from botocore.config import Config

    return boto3.client(
        "s3", endpoint_url=endpoint, aws_access_key_id=access_key,
        aws_secret_access_key=secret_key, region_name="us-east-1",
        config=Config(s3={"addressing_style": "path"}, retries={"max_attempts": 4,
                                                                "mode": "standard"},
                      connect_timeout=15, read_timeout=120))


def get_object(client: Any, bucket: str, key: str) -> bytes:
    response = client.get_object(Bucket=bucket, Key=key)
    return response["Body"].read()


def ensure_bucket(client: Any, bucket: str) -> None:
    from botocore.exceptions import ClientError

    try:
        client.head_bucket(Bucket=bucket)
    except ClientError as exc:
        code = str((exc.response.get("Error") or {}).get("Code") or "")
        if code not in ("404", "NoSuchBucket", "NotFound"):
            raise
        client.create_bucket(Bucket=bucket)


def put_files(client: Any, bucket: str, prefix: str,
              files: Iterable[tuple[str, bytes]]) -> list[str]:
    """PUT each ``(relative path, bytes)`` under ``prefix``; returns the keys written."""
    keys: list[str] = []
    for rel, data in files:
        key = f"{prefix}{rel}"
        client.put_object(Bucket=bucket, Key=key, Body=data)
        keys.append(key)
    return keys


def list_keys(client: Any, bucket: str, prefix: str) -> list[str]:
    keys: list[str] = []
    paginator = client.get_paginator("list_objects_v2")
    for page in paginator.paginate(Bucket=bucket, Prefix=prefix):
        keys += [str(obj["Key"]) for obj in page.get("Contents") or []]
    return sorted(keys)
