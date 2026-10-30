"""Which objects the mirrored rows reference — discovered from the DATABASE, not a listing.

The CI application credentials cannot ``ListObjects``, so the object set is driven by
the keys the rows hold. Two discovery rules, both catalog-driven (no per-table code):

1. **Key columns** — a text column whose NAME says it holds a platform-bucket object key
   (:data:`KEY_COLUMN_RE`: ``object_key``, ``source_key``, ``<x>_object_key``,
   ``storage_key``, ``s3_key``, ``file_key``, ``blob_key``, ``artifact_key``) plus the
   explicit :data:`EXPLICIT_KEY_COLUMNS` whose name is too generic for a pattern
   (``artifacts.path`` — ``Store.add_artifact`` stores the object key there).
2. **Embedded refs** — every ``minio://<bucket>/<key>`` / ``s3://<bucket>/<key>`` inside
   any text or JSONB column (run outputs, MCP refs, BinaryRef ``uri`` …), found with one
   server-side regex scan per table.

Every candidate is validated with the platform's ONE ref parser
(``services.runtime.object_refs.parse_ref``: no empty / absolute / ``..`` segment, no
control character). Rejected values and refs to a foreign bucket are COUNTED and
reported per column (never their content — a key can carry an employee id).
Objects reachable only by naming convention, with no row naming them, are NOT found —
the handoff lists that gap.
"""
from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass, field

from psycopg import sql

KEY_COLUMN_RE = re.compile(
    r"^(?:[a-z0-9]+_)*(?:object|storage|s3|blob|artifact|file)_key$|^source_key$")
EXPLICIT_KEY_COLUMNS: dict[tuple[str, str, str], str] = {
    ("public", "artifacts", "path"): "Store.add_artifact writes the object key into path",
}
REF_RE = r"(?:minio|s3)://([A-Za-z0-9._-]+)/([^\"'\s\\<>]+)"

_TEXT_COLUMNS_SQL = """
SELECT c.table_schema, c.table_name, c.column_name, c.data_type
  FROM information_schema.columns c
  JOIN information_schema.tables t
    ON t.table_schema = c.table_schema AND t.table_name = c.table_name
 WHERE t.table_type = 'BASE TABLE'
   AND c.table_schema NOT IN ('pg_catalog', 'information_schema')
   AND c.data_type IN ('text', 'character varying', 'jsonb', 'json')
 ORDER BY 1, 2, c.ordinal_position
"""


@dataclass
class Discovery:
    """Unique ``(bucket, key)`` set + per-source counters."""

    objects: set[tuple[str, str]] = field(default_factory=set)
    per_source: Counter = field(default_factory=Counter)
    rejected: Counter = field(default_factory=Counter)
    foreign_bucket: Counter = field(default_factory=Counter)
    key_columns: list[str] = field(default_factory=list)


def _parse(ref: str):
    from services.runtime.object_refs import RefError, parse_ref

    try:
        return parse_ref(ref, kind="mirror")
    except RefError:
        return None


def text_columns(conn) -> dict[tuple[str, str], list[tuple[str, str]]]:
    """``{(schema, table): [(column, data_type), …]}`` for text/JSON columns."""
    out: dict[tuple[str, str], list[tuple[str, str]]] = {}
    for schema, table, column, dtype in conn.execute(_TEXT_COLUMNS_SQL).fetchall():
        out.setdefault((schema, table), []).append((column, dtype))
    return out


def key_columns(columns) -> list[tuple[str, str, str]]:
    """Every (schema, table, column) holding a bare platform-bucket key."""
    found = []
    for (schema, table), cols in sorted(columns.items()):
        for column, dtype in cols:
            if dtype not in ("text", "character varying"):
                continue
            if KEY_COLUMN_RE.match(column) or (schema, table, column) in EXPLICIT_KEY_COLUMNS:
                found.append((schema, table, column))
    return found


def add_candidate(found: Discovery, source: str, bucket: str, key: str,
                  platform_bucket: str) -> None:
    parsed = _parse(f"s3://{bucket}/{key}")
    if parsed is None:
        found.rejected[source] += 1
    elif parsed[0] != platform_bucket:
        found.foreign_bucket[source] += 1
    else:
        found.objects.add(parsed)
        found.per_source[source] += 1


def discover(conn, platform_bucket: str, *, scan_refs: bool = True) -> Discovery:
    """Run both rules against ``conn`` (any role that can SELECT every table)."""
    found = Discovery()
    columns = text_columns(conn)
    for schema, table, column in key_columns(columns):
        source = f"{schema}.{table}.{column}"
        found.key_columns.append(source)
        rows = conn.execute(sql.SQL(
            "SELECT DISTINCT {c} FROM {s}.{t} WHERE COALESCE({c}, '') <> ''").format(
                c=sql.Identifier(column), s=sql.Identifier(schema), t=sql.Identifier(table)
        )).fetchall()
        for (value,) in rows:
            value = str(value).strip()
            if "://" in value:  # a full ref stored in a key column
                m = re.fullmatch(REF_RE, value)
                if m:
                    add_candidate(found, source, m.group(1), m.group(2), platform_bucket)
                else:
                    found.rejected[source] += 1
            else:
                add_candidate(found, source, platform_bucket, value, platform_bucket)
    if scan_refs:
        for (schema, table), cols in sorted(columns.items()):
            blob = sql.SQL("concat_ws(' ', {})").format(sql.SQL(", ").join(
                sql.SQL("{}::text").format(sql.Identifier(c)) for c, _ in cols))
            rows = conn.execute(sql.SQL(
                "SELECT DISTINCT m[1], m[2] FROM {s}.{t}, "
                "LATERAL regexp_matches({b}, %s, 'g') AS m "
                "WHERE {b} ~ '(minio|s3)://'").format(
                    s=sql.Identifier(schema), t=sql.Identifier(table), b=blob),
                (REF_RE,)).fetchall()
            for bucket, key in rows:
                add_candidate(found, f"{schema}.{table} (refs)", bucket, key, platform_bucket)
    return found


@dataclass
class ObjectPlan:
    copy: list[tuple[str, int]] = field(default_factory=list)  # (key, size)
    present: int = 0
    missing_at_source: int = 0
    bytes_to_copy: int = 0


def _head(client, bucket: str, key: str):
    try:
        return client.head_object(Bucket=bucket, Key=key)
    except Exception as exc:  # noqa: BLE001 — classified below; never swallowed blindly
        code = str(getattr(exc, "response", {}).get("Error", {}).get("Code", ""))
        if code in ("404", "NoSuchKey", "NotFound"):
            return None
        raise


META_SOURCE_ETAG = "mirror-source-etag"


def same_object(src_head: dict, dst_head: dict | None) -> bool:
    """Idempotency: same size AND the destination remembers the source ETag (an ETag of
    a different store is not comparable to a fresh upload's, hence the metadata)."""
    if dst_head is None or dst_head.get("ContentLength") != src_head.get("ContentLength"):
        return False
    etag = src_head.get("ETag") or ""
    if not etag:
        return True
    meta = dst_head.get("Metadata") or {}
    return meta.get(META_SOURCE_ETAG) == etag or dst_head.get("ETag") == etag


def plan_objects(keys, src, src_bucket: str, dst, dst_bucket: str) -> ObjectPlan:
    plan = ObjectPlan()
    for key in sorted(keys):
        head = _head(src, src_bucket, key)
        if head is None:
            plan.missing_at_source += 1
            continue
        if same_object(head, _head(dst, dst_bucket, key)):
            plan.present += 1
            continue
        size = int(head.get("ContentLength") or 0)
        plan.copy.append((key, size))
        plan.bytes_to_copy += size
    return plan
