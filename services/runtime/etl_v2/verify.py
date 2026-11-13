"""Post-pass verification of the KB migration (R-29, ``scripts/etl/verify_kb_migration.py``).

The job's reconciliation proves "v3 holds what the ETL meant to write". This module
asks the questions a cutover approver signs, independently of the job's own report,
and exits non-zero on any failure:

1. **counts** — per entity, v2 rows in scope vs v3 rows the ETL migrated, with the
   content checksum (the same reconciliation code, re-run now, not read back);
2. **objects** — every migrated row's object that exists in v2 also exists in v3
   (``kb_document.object_key`` → ``kb/<tenant>/…``);
3. **vectors** — ``kb_chunk.embedding IS NULL`` = 0 and ``kb_faq`` NULL embeddings =
   its rejected count (rejected FAQs are never embedded, by design);
4. **audience** — every ``ready`` document has a ``kb_document_audience`` row, and
   every ``published`` FAQ's source document is visible (RBAC-in-SQL: without it the
   KB silently answers nothing);
5. **samples** — 20 random migrated rows per entity, re-read from v2, re-translated
   and compared with v3 column by column.

Output names entities, columns, ids and counts — never row contents or credentials.
"""
from __future__ import annotations

import contextlib
import datetime as _dt
from dataclasses import dataclass, field

from services.runtime.etl_v2 import objects as objects_mod
from services.runtime.etl_v2 import schema as sch
from services.runtime.etl_v2 import workflow_scope
from services.runtime.etl_v2.config import SourceObjectStore, get_dest_bucket
from services.runtime.etl_v2.engine import preflight, quote, source_select_sql
from services.runtime.etl_v2.idmap import resolve_rows
from services.runtime.etl_v2.reconcile import check_maps, compared_columns, reconcile_entity
from services.runtime.etl_v2.ref_resolve import DANGLING
from services.runtime.etl_v2.retire import dst_key_expr
from services.runtime.etl_v2.translate import NULL_TOKEN, canonical_value, translate_row

SAMPLE_SIZE = 20


@dataclass
class Check:
    """One verification line."""

    name: str
    ok: bool
    detail: str
    data: dict[str, object] = field(default_factory=dict)

    def as_dict(self) -> dict[str, object]:
        return {"check": self.name, "ok": self.ok, "detail": self.detail, **self.data}


def check_counts(src_conn, dst_conn, specs, *, cutoff, now) -> list[Check]:
    """Re-run the reconciliation for every entity (row count + checksum)."""
    out = []
    for spec in specs:
        recon = reconcile_entity(src_conn, dst_conn, spec, cutoff=cutoff, now=now)
        src_conn.commit()
        dst_conn.rollback()
        out.append(Check(
            f"counts:{spec.entity}", recon.ok,
            f"v2 {recon.expected_keys} · v3 {recon.dst_rows}"
            + (f" · skipped, parent gone from v2: {recon.dangling_in_source}"
               if recon.dangling_in_source else "")
            + ("" if recon.ok else " — " + "; ".join(recon.problems)),
            {"v2": recon.expected_keys, "v3": recon.dst_rows},
        ))
    return out


def check_objects(src_conn, dst_conn, specs, store: SourceObjectStore, *,
                  source_client=None, dest_client=None) -> list[Check]:
    """Objects present in v2 for migrated rows must be present in v3 too."""
    refs = objects_mod.object_refs(specs)
    if not refs:
        return []
    bucket = get_dest_bucket()
    if not store.configured or not bucket:
        return [Check("objects", False, "not checked: AGENTOS_ETL_SOURCE_S3_* or "
                      "AGENTOS_S3_BUCKET is not set — the object check fails closed")]
    from services.infra.s3_client import get_s3_client

    src = source_client or objects_mod.build_source_client(store)
    dst = dest_client or get_s3_client()
    out = []
    for ref in refs:
        pairs = objects_mod.key_pairs(src_conn, dst_conn, ref)
        in_v2 = in_v3 = 0
        absent: list[str] = []
        for row_id, src_key, dst_key in pairs:
            if not _exists(src, store.bucket, src_key):
                continue
            in_v2 += 1
            if _exists(dst, bucket, dst_key):
                in_v3 += 1
            else:
                absent.append(row_id)
        out.append(Check(
            f"objects:{ref.entity}", in_v2 == in_v3,
            f"{len(pairs)} keys · in v2 {in_v2} · in v3 {in_v3}",
            {"missing_in_v3_row_ids": absent[:20]},
        ))
    return out


def _exists(client, bucket, key) -> bool:
    try:
        client.head_object(Bucket=bucket, Key=key)
    except Exception:  # noqa: BLE001 — absent or unreadable both mean "not there"
        return False
    return True


def _count(conn, sql: str) -> int:
    return int(conn.execute(sql).fetchone()[0])


def check_vectors(dst_conn) -> list[Check]:
    """Every SERVED row of every KB vector table carries every vector it needs.

    ONE rule shared with ``reembed --check`` (``reembed.TABLES[*].eligible``): a
    rejected FAQ is NULL on purpose and an ETL-archived row is never served, so neither
    is required to carry a vector; a NULL anywhere else is a FAIL whose remedy is the
    canonical rebuild ``python -m services.runtime.knowledge.reembed --table <t>``."""
    from services.runtime.knowledge.reembed import TABLES

    out = []
    for table in TABLES:
        missing = {pair.vector_col: _count(dst_conn, (
            f"SELECT count(*) FROM {table.name} "
            f"WHERE {table.eligible} AND {pair.vector_col} IS NULL")) for pair in table.pairs}
        detail = " · ".join(f"{col}: {n} NULL" for col, n in missing.items())
        out.append(Check(f"vectors:{table.name}", not any(missing.values()),
                         f"{detail} among served rows (remedy: reembed --table "
                         f"{table.name})"))
    return out


def check_audience(dst_conn) -> list[Check]:
    docs = _count(dst_conn, (
        "SELECT count(*) FROM kb_document d WHERE d.status = 'ready' AND NOT EXISTS "
        "(SELECT 1 FROM kb_document_audience a WHERE a.document_id = d.id)"
    ))
    faqs = _count(dst_conn, (
        "SELECT count(*) FROM kb_faq f WHERE f.status = 'published' "
        "AND f.source_document_id IS NOT NULL AND NOT EXISTS "
        "(SELECT 1 FROM kb_document_audience a WHERE a.document_id = f.source_document_id "
        " AND a.tenant_id = f.tenant_id)"
    ))
    return [
        Check("audience:documents", docs == 0, f"{docs} ready document(s) with no audience"),
        Check("audience:faqs", faqs == 0,
              f"{faqs} published FAQ(s) whose source document is invisible to its tenant"),
    ]


def _pk_expr(columns: tuple[str, ...]) -> str:
    token = NULL_TOKEN.replace("'", "''")
    parts = [f"COALESCE(q.{quote(c)}::text, '{token}')" for c in columns]
    return parts[0] if len(parts) == 1 else f"concat_ws(E'\\x1f', {', '.join(parts)})"


def check_samples(src_conn, dst_conn, spec, *, cutoff, now, size: int = SAMPLE_SIZE) -> Check:
    """Field-by-field comparison of ``size`` random migrated rows."""
    pairs = dst_conn.execute(
        "SELECT src_id, dst_id FROM etl_id_map WHERE entity = %s ORDER BY random() LIMIT %s",
        (spec.entity, size),
    ).fetchall()
    if not pairs:
        return Check(f"samples:{spec.entity}", True, "no migrated rows")
    present, dst_cols, _ = preflight(src_conn, dst_conn, spec)
    pk = sch.primary_key_columns(src_conn, spec.src_table) or tuple(spec.column_map)
    inner = source_select_sql(spec, present, pk, watermark=None)
    sql = f"SELECT * FROM ({inner}) q WHERE {_pk_expr(pk)} = ANY(%(ids)s)"
    cur = src_conn.execute(sql, {"cutoff": cutoff, "watermark": None, **workflow_scope.params_for(spec),
                                 "ids": [p[0] for p in pairs]})
    names = [d.name for d in cur.description or []]
    source = {}
    for raw in cur.fetchall():
        row = dict(zip(names, raw))
        source["\x1f".join(canonical_value(row.get(c)) for c in pk)] = row
    src_conn.commit()
    columns = compared_columns(spec)  # vectors: reembed --check owns their content
    maps = check_maps(dst_conn, src_conn)
    references = sch.foreign_keys(dst_conn, spec.dst_table)
    col_sql = ", ".join(f"t.{quote(c)}" for c in columns)
    diffs: dict[str, int] = {}
    absent = 0
    for src_id, dst_id in pairs:
        raw = source.get(src_id)
        found = dst_conn.execute(
            f"SELECT {col_sql} FROM {quote(spec.dst_table)} t WHERE {dst_key_expr(spec)} = %s",
            (dst_id,),
        ).fetchone()
        if raw is None or found is None:
            absent += 1  # out of window / retired / gone: the counts check judges these
            continue
        want = translate_row(spec, raw, present_src_columns=present, dst_columns=dst_cols,
                             now=now)
        resolve_rows(spec, [want], maps, dst_cols=dst_cols, references=references)
        if want.get(DANGLING):  # its parent is gone from v2: skipped by the writer too
            absent += 1
            continue
        got = dict(zip(columns, found))
        for col in columns:
            if canonical_value(want.get(col)) != canonical_value(got.get(col)):
                diffs[col] = diffs.get(col, 0) + 1
    dst_conn.rollback()
    compared = len(pairs) - absent
    detail = f"{compared} row(s) compared"
    if diffs:
        detail += f"; differing column(s) (rows): {dict(sorted(diffs.items()))}"
    return Check(f"samples:{spec.entity}", not diffs, detail, {"compared": compared})


def run_checks(src_conn, dst_conn, specs, store: SourceObjectStore, *, window_days: int,
               source_client=None, dest_client=None) -> list[Check]:
    """Every check, in the order the approver reads them."""
    now = sch.utc_now()
    cutoff = now - _dt.timedelta(days=window_days)
    with workflow_scope.bound(src_conn, dst_conn) if workflow_scope.needed(specs) \
            else contextlib.nullcontext():
        return _run_checks(src_conn, dst_conn, specs, store, now=now, cutoff=cutoff,
                           source_client=source_client, dest_client=dest_client)


def _run_checks(src_conn, dst_conn, specs, store, *, now, cutoff, source_client,
                dest_client) -> list[Check]:
    checks = check_counts(src_conn, dst_conn, specs, cutoff=cutoff, now=now)
    checks += check_objects(src_conn, dst_conn, specs, store,
                            source_client=source_client, dest_client=dest_client)
    if any(s.dst_table == "kb_chunk" for s in specs):
        checks += check_vectors(dst_conn) + check_audience(dst_conn)
    checks += [check_samples(src_conn, dst_conn, s, cutoff=cutoff, now=now) for s in specs]
    return checks


__all__ = [
    "Check",
    "check_audience",
    "check_counts",
    "check_objects",
    "check_samples",
    "check_vectors",
    "run_checks",
]
