"""One-shot: put the OCR documents an old ETL pass parked in ``processing`` back in review.

Why (spec ``kb-faq-admin-restore`` R-8 / OQ-2, RCA U-2)
=======================================================
Until R-8 the plan translated v2 ``kb_document.status = 'ocr_review'`` ("Chờ duyệt
OCR") into ``processing``. ``processing`` has no admin action, so those scanned
documents were stuck: no review button, never retrievable, never derived. The plan
no longer translates the status (see :mod:`.value_map_check`); this command repairs
the rows the earlier passes already wrote.

Keyed on the v2 SOURCE state, never on a v3-only heuristic
----------------------------------------------------------
A v3 row is repaired only when ALL of these hold:

* v3 ``status = 'processing'`` and ``provenance = 'ocr'``;
* the row is in ``etl_id_map`` (this ETL wrote it — a document ingested natively in
  v3 that is legitimately mid-pipeline is never touched);
* its v2 source row (same ``etl_id_map.src_id``) has ``status = 'ocr_review'``.

Anything else in ``processing`` is listed as *skipped* with the reason.

Behaviour
---------
* ``--dry-run`` (default): prints the table and the counts; the destination
  transaction is rolled back and the source is opened ``read_only``.
* ``--apply``: one destination transaction — each document goes to ``ocr_review``
  (guarded ``WHERE status = 'processing'``) and gets one ``kb_gate_log`` row
  (``subject_kind='document'``, ``decision='restored'``, actor :data:`ACTOR`) through
  the canonical journal writer ``faq_store.log_gate``. All or nothing.
* idempotent: a repaired row is no longer ``processing``, so a second run selects
  nothing and writes nothing.

From there the existing gate (``POST /kb/documents/{id}/ocr-review``) takes over.

Connections come from the ETL's own config (``etl_v2/config.py``):
``AGENTOS_ETL_SOURCE_DB_URL`` (v2, read-only) and ``AGENTOS_DB_URL`` (v3)::

    python -m services.runtime.etl_v2.repair_ocr_status --dry-run
    python -m services.runtime.etl_v2.repair_ocr_status --apply
"""
from __future__ import annotations

import argparse
import logging
import sys
from dataclasses import dataclass, field
from typing import Any

from psycopg.rows import dict_row, tuple_row

from services.runtime.etl_v2 import config
from services.runtime.etl_v2 import schema as sch
from services.runtime.etl_v2.engine import quote
from services.runtime.etl_v2.plan import spec_by_entity
from services.runtime.etl_v2.reconcile import KEY_SEP
from services.runtime.etl_v2.retire import dst_key_expr
from services.runtime.etl_v2.translate import canonical_value
from services.runtime.knowledge.doc_ingest import OCR_PROVENANCE, OCR_REVIEW_STATUS

logger = logging.getLogger("agentos.etl_v2.repair_ocr_status")

ENTITY = "kb_document"
#: The v3 state the old map wrote. Not a vocabulary of its own: the value the
#: removed ``value_maps`` entry produced.
STUCK_STATUS = "processing"
#: ``kb_gate_log.actor`` / ``reason_code`` for every row this command restores, so the
#: journal says why the status changed and these entries are told apart from a human's.
ACTOR = "etl-ocr-status-repair"
REASON_CODE = "etl_ocr_status_repair"
DECISION = "restored"
SUBJECT_KIND = "document"


@dataclass
class RepairRow:
    v3_id: int
    v2_id: str
    title: str
    tenant_id: str
    status: str
    target: str | None  # None = skipped
    reason: str = ""


@dataclass
class RepairReport:
    applied: bool
    rows: list[RepairRow] = field(default_factory=list)
    changed: int = 0

    @property
    def targets(self) -> list[RepairRow]:
        return [r for r in self.rows if r.target]

    @property
    def skipped(self) -> list[RepairRow]:
        return [r for r in self.rows if not r.target]


def _candidates(dst_conn) -> list[dict[str, Any]]:
    """v3 OCR documents in ``processing`` that THIS ETL wrote, with their v2 key."""
    spec = spec_by_entity(ENTITY)
    sql = (
        f"SELECT d.id, m.src_id, COALESCE(d.title, '') AS title, d.status, c.tenant_id "
        f"FROM {quote(spec.dst_table)} d "
        f"JOIN kb_collection c ON c.id = d.collection_id "
        f"JOIN etl_id_map m ON m.entity = %s AND m.dst_id = {dst_key_expr(spec, 'd')} "
        f"WHERE d.status = %s AND d.provenance = %s ORDER BY d.id"
    )
    with dst_conn.cursor(row_factory=dict_row) as cur:
        cur.execute(sql, (ENTITY, STUCK_STATUS, OCR_PROVENANCE))
        return list(cur.fetchall())


def _source_status(src_conn, src_ids: list[str]) -> dict[str, str]:
    """v2 status per ``etl_id_map.src_id`` (same key rendering as the writer)."""
    if not src_ids:
        return {}
    spec = spec_by_entity(ENTITY)
    pk = sch.primary_key_columns(src_conn, spec.src_table) or tuple(spec.column_map)
    sql = (f"SELECT {', '.join(quote(c) for c in pk)}, status "
           f"FROM {quote(spec.src_table)}")
    wanted = set(src_ids)
    out: dict[str, str] = {}
    with src_conn.cursor(row_factory=tuple_row) as cur:
        raws = cur.execute(sql).fetchall()
    for raw in raws:
        key = KEY_SEP.join(canonical_value(v) for v in raw[: len(pk)])
        if key in wanted:
            out[key] = str(raw[len(pk)])
    return out


def repair(src_conn, dst_conn, *, apply: bool = False) -> RepairReport:
    """Select (and with ``apply`` write) the repair. The caller commits/rolls back."""
    from services.runtime.knowledge import faq_store

    report = RepairReport(applied=apply)
    found = _candidates(dst_conn)
    v2 = _source_status(src_conn, [str(r["src_id"]) for r in found])
    for row in found:
        src_id = str(row["src_id"])
        v2_status = v2.get(src_id)
        ok = v2_status == OCR_REVIEW_STATUS
        reason = "" if ok else (
            "v2 source row missing" if v2_status is None else f"v2 status is {v2_status!r}")
        report.rows.append(RepairRow(
            v3_id=int(row["id"]), v2_id=src_id, title=str(row["title"]),
            tenant_id=str(row["tenant_id"]), status=str(row["status"]),
            target=OCR_REVIEW_STATUS if ok else None, reason=reason))
    if not apply:
        return report
    for item in report.targets:
        cur = dst_conn.execute(
            "UPDATE kb_document SET status = %s, updated_at = NOW() "
            "WHERE id = %s AND status = %s RETURNING id",
            (OCR_REVIEW_STATUS, item.v3_id, STUCK_STATUS))
        if cur.fetchone() is None:
            raise RuntimeError(
                f"repair_ocr_status: kb_document {item.v3_id} left {STUCK_STATUS!r} "
                f"during the run — rolled back, re-run to see the current state")
        faq_store.log_gate(
            dst_conn, item.tenant_id, subject_kind=SUBJECT_KIND, decision=DECISION,
            document_id=item.v3_id, reason_code=REASON_CODE, actor=ACTOR,
            detail=(f"ETL v2→v3: {STUCK_STATUS} → {OCR_REVIEW_STATUS} "
                    f"(v2 id {item.v2_id} là {OCR_REVIEW_STATUS}; spec kb-faq-admin-restore R-8)"))
        report.changed += 1
    logger.info("repair_ocr_status applied=%s changed=%d skipped=%d",
                apply, report.changed, len(report.skipped))
    return report


def render(report: RepairReport) -> str:
    """Plain-text table + counts (what B reviews before saying "go")."""
    head = f"{'v3 id':>6}  {'v2 id':>6}  {'tenant':<12} {'title':<42} {'status':<11} target"
    lines = ["mode: " + ("APPLY" if report.applied else "DRY-RUN (nothing written)"), head,
             "-" * len(head)]
    for r in report.rows:
        title = (r.title[:39] + "...") if len(r.title) > 42 else r.title
        target = r.target or f"(skip: {r.reason})"
        lines.append(f"{r.v3_id:>6}  {r.v2_id:>6}  {r.tenant_id:<12} {title:<42} "
                     f"{r.status:<11} {target}")
    lines.append(f"candidates (processing+ocr, ETL-migrated): {len(report.rows)} · "
                 f"to repair: {len(report.targets)} · skipped: {len(report.skipped)} · "
                 f"changed: {report.changed}")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="repair_ocr_status", description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--dry-run", action="store_true", help="report only (default)")
    mode.add_argument("--apply", action="store_true", help="write + journal, one transaction")
    args = parser.parse_args(argv)
    config.assert_distinct_endpoints()
    from services.runtime.db_pool import pooled_connection  # the one door (db_pool)

    with pooled_connection(config.get_source_db_url()) as src_conn, pooled_connection(
        config.get_dest_db_url()
    ) as dst_conn:
        # one-way, enforced by the server (ADR-0069 §4.3); transaction-scoped so a
        # pooled connection is never handed back read-only.
        src_conn.execute("SET TRANSACTION READ ONLY")
        # the ETL's schema helpers index rows by position (as job.py's connections do)
        src_conn.row_factory = tuple_row
        try:
            report = repair(src_conn, dst_conn, apply=bool(args.apply))
            if args.apply:
                dst_conn.commit()
            else:
                dst_conn.rollback()
        except Exception:
            dst_conn.rollback()
            raise
        finally:
            src_conn.rollback()
            src_conn.row_factory = dict_row  # hand it back as db_pool built it
    sys.stdout.write(render(report) + "\n")
    return 0


__all__ = ["ACTOR", "REASON_CODE", "RepairReport", "RepairRow", "main", "render", "repair"]


if __name__ == "__main__":
    raise SystemExit(main())
