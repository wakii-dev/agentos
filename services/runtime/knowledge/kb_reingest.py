"""Re-ingest already-stored KB documents through the REAL ingest path (R-12, R-23).

Why a tool and not a migration
------------------------------
Two wave-2 fixes change what the ingest pipeline PRODUCES rather than what the
database holds: spreadsheet rows are now named by their key value instead of
``dòng N`` (R-5), and a PDF whose text layer split Vietnamese syllables is mended
and measured (R-12). Documents already in the KB keep the old rendering, so the
corpus has to be pushed back through the pipeline — with the CURRENT renderers,
the current quality gate and the current chunker.

    python -m services.runtime.knowledge.kb_reingest                   # dry-run (default)
    python -m services.runtime.knowledge.kb_reingest --apply
    python -m services.runtime.knowledge.kb_reingest --document-id 41 --apply
    python -m services.runtime.knowledge.kb_reingest --tenant fptshop --format pdf
    python -m services.runtime.knowledge.kb_reingest --broken-only --apply

Dry-run is the DEFAULT (as in ``sheet_relabel`` / ``reembed --check``) and reports
the impact before anything is written: per document how many sections and chunks
change, what the broken-text ratio is before and after, which terminal status the
quality gate would write, and — the one that matters — **how many FAQ would lose
their section binding**.

No shortcut: the real path, the same row
----------------------------------------
``--apply`` runs the production activity ``kb_ingest_document`` (S3 fetch →
``source_parse.to_markdown`` → ``KnowledgeIngestor.ingest_document`` → date and
relation passes). There is no second ingest implementation here, so a document
re-ingested by this tool is byte-for-byte what an upload today would produce.

The document is first put back to ``processing`` so the pipeline's own resume path
(``doc_ingest.find_resumable``) recognises it and rewrites THE SAME ROW: the
``kb_document.id`` survives, and with it every ``kb_faq.source_document_id``,
``kb_ingest_job.document_id`` and audit reference. Without that step the pipeline
would see a finished upload (``ready``) or a content duplicate and skip the work.

The FAQ binding, and why it is a separate step
----------------------------------------------
``kb_section.id`` is NOT stable: the resume path deletes the document's sections
and re-inserts them with fresh ids, so all three FKs onto ``kb_section`` are
``ON DELETE SET NULL`` and the pointers go NULL during the rewrite.
:func:`rebind_faq` puts them back — by PROOF, not by position: each FAQ's
gate-verified ``answer_spans`` are re-found in the NEW sections
(:mod:`services.runtime.knowledge.faq_rebind`), because the ord is only durable
while the layout is and R-9's cleanup changes the layout (measured on kind: 2128 →
2353 sections). A published FAQ nothing proves is flagged ``needs_review`` — out of
T1, with a reason code — reported here, and it makes the run exit non-zero. R-23's
acceptance criterion, checked rather than assumed.
"""
from __future__ import annotations

import asyncio
import logging
import sys
from typing import Any, Sequence

from .kb_acl_predicates import row_active

logger = logging.getLogger(__name__)

#: ``--format`` → the object-key suffixes it selects. DATA: a new document format
#: is one entry, not a code change.
FORMATS: dict[str, tuple[str, ...]] = {
    "excel": (".xlsx",),
    "pdf": (".pdf",),
    "docx": (".docx",),
    "pptx": (".pptx",),
}
DEFAULT_FORMATS = ("excel", "pdf")
DEFAULT_LIMIT = 200

#: Statuses a re-ingest may start from. ``superseded`` / ``archived`` are excluded
#: so this can never bring a retired version back into service, and ``ocr_review``
#: because releasing OCR text is a human decision (``doc_ingest.resolve_ocr_review``),
#: not a batch job's.
REINGESTABLE_STATUSES = ("ready", "incomplete", "failed")

_SELECT_SQL = """
SELECT d.id, d.object_key, d.title, d.doc_code, d.mime_type, d.source_uri,
       d.effective_from, d.effective_to, d.owner_contact, d.supersedes_id,
       d.source_id, d.external_id, d.status, d.content, d.broken_space_ratio,
       d.lifecycle_status, c.name AS collection_name, c.tenant_id
  FROM kb_document d
  JOIN kb_collection c ON c.id = d.collection_id
 WHERE d.object_key IS NOT NULL
   AND d.status = ANY(%(statuses)s)
   -- spec kb-doc-faq-lifecycle R-1: an ended document is never re-processed
   AND (d.lifecycle_status IS NULL
        OR d.lifecycle_status IN ('pending_effective', 'effective'))
   AND (%(tenant)s::text IS NULL OR c.tenant_id = %(tenant)s)
   AND (%(document_id)s::bigint IS NULL OR d.id = %(document_id)s)
   AND (%(suffixes)s::text[] IS NULL OR lower(d.object_key) LIKE ANY(%(suffixes)s))
 ORDER BY d.id
 LIMIT %(limit)s
"""

#: R-23 + FIX L — the pointer is re-resolved by PROOF (``faq_rebind``: the gate-verified
#: ``answer_spans`` re-found in the new sections), not by ``section_ord`` alone. No SQL
#: here: one binding rule, one module, used by the dry-run and the apply path alike.


def connection() -> Any:
    """A pooled ``dict_row`` connection — the repo's single door (``db_pool``)."""
    from services.api.config import get_db_url
    from services.runtime._store_base import is_postgres_dsn
    from services.runtime.db_pool import pooled_connection

    dsn = get_db_url()
    if not is_postgres_dsn(dsn):
        raise RuntimeError(f"kb_reingest needs a postgresql:// DSN, got {dsn!r}")
    return pooled_connection(dsn)


def select_documents(
    conn: Any, *, tenant_id: str | None = None, document_id: int | None = None,
    formats: tuple[str, ...] = DEFAULT_FORMATS, limit: int = DEFAULT_LIMIT,
) -> list[dict[str, Any]]:
    """Documents eligible for re-ingest, oldest id first."""
    unknown = [name for name in formats if name not in FORMATS]
    if unknown:
        raise ValueError(f"định dạng không biết: {unknown} (chỉ nhận {sorted(FORMATS)})")
    suffixes = [f"%{suffix}" for name in formats for suffix in FORMATS[name]] or None
    with conn.cursor() as cur:
        cur.execute(_SELECT_SQL, {
            "statuses": list(REINGESTABLE_STATUSES), "tenant": tenant_id,
            "document_id": document_id, "suffixes": suffixes,
            "limit": max(1, int(limit)),
        })
        return [dict(row) for row in cur.fetchall()]


def _has_scope(conn: Any, document_id: int) -> bool:
    with conn.cursor() as cur:
        cur.execute("SELECT 1 FROM kb_applicability WHERE status = 'active' AND subject_kind = 'document' "
                    "AND subject_id = %s LIMIT 1", (int(document_id),))
        return cur.fetchone() is not None


def _counts(conn: Any, document_id: int) -> dict[str, int]:
    with conn.cursor() as cur:
        cur.execute(
            "SELECT (SELECT count(*) FROM kb_section WHERE document_id = %(d)s) AS sections,"
            "       (SELECT count(*) FROM kb_chunk   WHERE document_id = %(d)s) AS chunks,"
            "       (SELECT count(*) FROM kb_faq WHERE source_document_id = %(d)s) AS faq",
            {"d": int(document_id)})
        return {k: int(v) for k, v in dict(cur.fetchone()).items()}


def _faq_rebind_plan(conn: Any, row: dict[str, Any],
                     sections: Sequence[Any]) -> dict[str, int]:
    """Predict what the re-ingest would do to this document's FAQ bindings.

    Runs the REAL decision rule (:func:`faq_rebind.plan`) against the sections the
    re-parse just produced, so the dry-run's ``same`` / ``moved`` / ``needs_review`` /
    ``unverified`` numbers are the ones the apply path will report — not an estimate
    from a second rule (the ord-only ``faq_would_unbind`` count it replaces could not
    see a MOVE at all).
    """
    from . import faq_rebind

    return faq_rebind.counts(faq_rebind.plan(
        conn, str(row.get("tenant_id") or ""), int(row["id"]),
        faq_rebind.candidates_from_sections(sections)))


def plan_for(conn: Any, row: dict[str, Any]) -> dict[str, Any]:
    """What a re-ingest of ``row`` would change. Reads only — never writes.

    Re-parses the ORIGINAL object with today's renderers and splits it with today's
    chunker, so the predicted numbers come from the same code the apply path runs
    (no second estimate). A document the current parser would now REFUSE (e.g. a
    PDF over the broken-text threshold) is reported as ``refused`` with its machine
    code instead of raising — the point of a dry-run is to see that before writing.
    """
    from services.runtime.activities._s3 import download_bytes_from_s3

    from .doc_quality import assess
    from .source_parse import SourceParseError, to_markdown
    from .structure import split_document
    from .text_repair import broken_ratio

    document_id = int(row["id"])
    current = _counts(conn, document_id)
    plan: dict[str, Any] = {
        "document_id": document_id, "title": row.get("title") or "",
        "tenant_id": row.get("tenant_id"), "status": row.get("status"),
        "object_key": row.get("object_key"), "current": current,
        "broken_ratio_before": round(broken_ratio(str(row.get("content") or "")), 4),
    }
    if not _has_scope(conn, document_id):
        # The ingest activity refuses content with no applicability (ADR-0054 §1)
        # AFTER `reingest_one` has parked the row on `processing`, which strands it.
        # Flag it here; the apply loop skips flagged rows (admin sets a scope first).
        plan["no_scope"] = True
    try:
        original = download_bytes_from_s3(str(row["object_key"]))
    except Exception as exc:  # noqa: BLE001 — see below
        # Deliberately broad, and NOT swallowed: boto3 raises a family of errors
        # (endpoint unreachable, missing object, credentials) and a survey of 200
        # documents must report the one it cannot read and carry on rather than
        # abort on the first. The reason lands in the report and is printed.
        plan["unreadable"] = type(exc).__name__
        plan["message"] = str(exc)
        return plan
    try:
        parsed = to_markdown(
            original, str(row["object_key"]).rsplit("/", 1)[-1],
            str(row.get("mime_type") or "") or None,
            tenant_id=str(row.get("tenant_id") or "") or None,
        )
    except SourceParseError as exc:
        plan["refused"] = getattr(exc, "code", "parse_failed")
        plan["message"] = str(exc)
        return plan
    sections, chunks = split_document(parsed.markdown)
    quality = assess(parsed.markdown)
    plan.update({
        # Underscored and popped before the report is printed: the whole document
        # text has no business in an ops report (or in `--json` output).
        "_markdown": parsed.markdown,
        "planned": {"sections": len(sections), "chunks": len(chunks),
                    "faq": current["faq"]},
        "broken_ratio_after": round(broken_ratio(parsed.markdown), 4),
        "planned_status": quality.status, "planned_error_code": quality.error_code,
        "faq_rebind": _faq_rebind_plan(conn, row, sections),
        "changes": (len(sections) != current["sections"]
                    or len(chunks) != current["chunks"]
                    or quality.status != row.get("status")
                    or plan["broken_ratio_before"] != round(
                        broken_ratio(parsed.markdown), 4)),
    })
    return plan


def rebind_faq(conn: Any, document_id: int) -> dict[str, Any]:
    """Re-bind this document's FAQ to the sections that PROVE their answers (FIX L).

    Delegates to :mod:`faq_rebind`: each row's gate-verified ``answer_spans`` are
    re-found in the NEW sections, the old ``section_ord`` serves only as a tie-breaker
    between exact matches, and a row nothing proves is flagged ``needs_review`` (out of
    T1) instead of being pointed at whatever now sits on its old ord.

    Returns ``{"counts": {same, moved, needs_review, unverified}, "rebound": n,
    "unbound": [...]}``; ``unbound`` is the PUBLISHED rows that left T1 — R-23's
    acceptance check, reported, never swallowed.
    """
    from . import faq_rebind

    return faq_rebind.rebind(conn, int(document_id))


def _payload(conn: Any, row: dict[str, Any]) -> dict[str, Any]:
    """The activity payload that re-creates this document's original upload."""
    document_id = int(row["id"])
    with conn.cursor() as cur:
        cur.execute("SELECT kind, value FROM kb_document_audience "
                    f"WHERE document_id = %s AND {row_active('kb_document_audience')} "
                    "ORDER BY kind, value", (document_id,))
        audience = [{"kind": r["kind"], "value": r["value"]} for r in cur.fetchall()]
        cur.execute("SELECT scope_id FROM kb_applicability "
                    "WHERE status = 'active' AND subject_kind = 'document' "
                    "AND subject_id = %s ORDER BY scope_id", (document_id,))
        scope_ids = [int(r["scope_id"]) for r in cur.fetchall()]
    return {
        "tenant_id": row["tenant_id"], "object_key": row["object_key"],
        "collection_name": row["collection_name"], "title": row.get("title") or "",
        "doc_code": row.get("doc_code"), "mime_type": row.get("mime_type"),
        "effective_from": row.get("effective_from"),
        "effective_to": row.get("effective_to"),
        "owner_contact": row.get("owner_contact"),
        "supersedes_id": row.get("supersedes_id"), "source_id": row.get("source_id"),
        "external_id": row.get("external_id"),
        "source_uri": row.get("source_uri") or f"s3://{row['object_key']}",
        "audience": audience, "scope_ids": scope_ids,
    }


def reingest_one(conn: Any, store: Any, row: dict[str, Any],
                 markdown: str | None = None) -> dict[str, Any]:
    """Re-ingest ONE document through the production activity, then rebind its FAQ.

    Writes. Idempotent: a second run re-parses the same object, the resume path
    rewrites the same row, and nothing else moves (V-19).

    ``markdown`` is the text :func:`plan_for` already produced; passing it avoids a
    second parse and is what makes ``kb_document.content`` agree with the chunks
    (see :func:`_prepare_row`).
    """
    from services.runtime.activities.kb_ingest import kb_ingest_document

    from .doc_lifecycle_rules import is_lifecycle, refuse_lifecycle_rewrite

    document_id = int(row["id"])
    if is_lifecycle(row):   # v2 R-34 / D-20: file changes go through UC6 / UC8 only
        refuse_lifecycle_rewrite(document_id, tool="kb_reingest")
    payload = _payload(conn, row)
    _prepare_row(conn, document_id, markdown)
    result = asyncio.run(kb_ingest_document(ctx={"store": store}, params=payload))
    binding = rebind_faq(conn, document_id)
    conn.commit()
    # R-22: record that this document was re-ingested (text/chunks rebuilt in place).
    # ``actor=""`` — re-ingest is an operator tool / scheduled action, not a per-user
    # verdict; the journal captures the EVENT and when, through the one writer.
    # doc_lifecycle_journal.journal() → faq_store.log_gate() (the sole gate writer).
    tenant_id = str(row.get("tenant_id") or "")
    if tenant_id:
        from .doc_lifecycle_journal import journal

        journal(conn, tenant_id, verb="reingested", document_id=document_id,
                detail=f"status:{result.get('status') or ''}")
        conn.commit()
    counts = _counts(conn, document_id)
    logger.info("kb_reingest doc=%s status=%s sections=%s chunks=%s faq=%s "
                "faq_unbound=%s", document_id, result.get("status"), counts["sections"],
                counts["chunks"], binding["counts"], len(binding["unbound"]))
    return {
        "document_id": document_id, "title": row.get("title") or "",
        "status": result.get("status"), "skipped": bool(result.get("skipped")),
        "current": counts, "faq_rebound": binding["rebound"],
        "faq_rebind": binding["counts"],
        "faq_unbound": [int(f["id"]) for f in binding["unbound"]],
    }


def _prepare_row(conn: Any, document_id: int, markdown: str | None) -> None:
    """Hand the row back to the pipeline's resume path, with fresh text.

    Two writes, one statement, because they are one decision:

    * ``status='processing'`` is what makes ``doc_ingest.find_resumable`` recognise
      the row and rewrite THE SAME id (see the module docstring). Without it the
      pipeline sees a finished upload and skips.
    * ``content`` (and its ``hash``) must move WITH the chunks. The resume path
      deliberately does not rewrite them — for a retry of one upload the text is
      identical — but a re-ingest with a changed renderer would otherwise leave
      ``content`` holding the old rendering while the chunks hold the new one, and
      ``content`` is what the quality gate, the date extractor and the relation
      scan all read. Refreshed BEFORE the run so the gate judges the new text.

    Safe because this tool re-ingests under the DEFAULT namespace, where
    ``KnowledgeIngestor`` applies no redaction policy and therefore stores the
    parsed Markdown verbatim — pinned by a test that compares the two. (Namespace
    is not recorded on ``kb_document``, so it cannot be recovered per document; a
    namespace that DOES redact needs the refresh to move into
    ``knowledge/ingest.py`` beside the redaction step — see the stage handoff.)
    """
    from .ingest import _compute_hash      # the ONE hash rule dedupe also uses
    from .faq_lifecycle import sync_for_document

    with conn.cursor() as cur:
        if markdown is None:
            cur.execute("UPDATE kb_document SET status = 'processing', "
                        "updated_at = NOW() WHERE id = %s", (document_id,))
        else:
            cur.execute(
                "UPDATE kb_document SET status = 'processing', content = %s, "
                "hash = %s, updated_at = NOW() WHERE id = %s",
                (markdown, _compute_hash(markdown), document_id))
    # R-1: leaving `ready` retracts the derived FAQ in the same transaction — they
    # are unservable from this moment (FAQ_SQL joins `d.status='ready'`). The ingest
    # terminal-status writer restores them when the run lands `ready` again.
    sync_for_document(conn, int(document_id))
    conn.commit()


def reingest(
    conn: Any, *, tenant_id: str | None = None, document_id: int | None = None,
    formats: tuple[str, ...] = DEFAULT_FORMATS, limit: int = DEFAULT_LIMIT,
    broken_only: bool = False, dry_run: bool = True, store: Any = None,
) -> dict[str, Any]:
    """Plan (and with ``dry_run=False`` perform) a re-ingest. Returns a report.

    ``broken_only`` keeps the documents whose STORED text still measures broken
    (``text_repair.broken_ratio`` > 0) — i.e. the ones ingested before the repair
    existed. That is a property of the content, re-derived here rather than trusted
    from ``broken_space_ratio``, so the filter works on rows the gate never touched.
    """
    from .doc_lifecycle_rules import is_lifecycle, refuse_lifecycle_rewrite
    from .text_repair import broken_ratio

    rows = select_documents(conn, tenant_id=tenant_id, document_id=document_id,
                            formats=formats, limit=limit)
    # v2 R-34 / D-20: lifecycle documents are never re-ingested — asked by id ⇒ 409,
    # met in a sweep ⇒ reported, untouched.
    lifecycle = [int(r["id"]) for r in rows if is_lifecycle(r)]
    if document_id is not None and lifecycle:
        refuse_lifecycle_rewrite(document_id, tool="kb_reingest")
    rows = [r for r in rows if not is_lifecycle(r)]
    if broken_only:
        rows = [r for r in rows if broken_ratio(str(r.get("content") or "")) > 0]
    plans = [plan_for(conn, row) for row in rows]
    parsed = [plan.pop("_markdown", None) for plan in plans]
    report: dict[str, Any] = {
        "scanned": len(rows), "dry_run": bool(dry_run), "plans": plans,
        "refused": [p for p in plans if p.get("refused")],
        "no_scope": [p for p in plans if p.get("no_scope")],
        "unreadable": [p for p in plans if p.get("unreadable")],
        "would_change": [p for p in plans if p.get("changes")],
        "faq_rebind": _rebind_totals(plans),
        "applied": [], "lifecycle_refused": lifecycle,
    }
    # Kept as the name the exit codes read: "published FAQ whose binding this run puts
    # at risk" is now exactly the rows nothing proves, i.e. the needs_review bucket.
    report["faq_at_risk"] = report["faq_rebind"]["needs_review"]
    if dry_run:
        conn.rollback()
        return report
    if store is None:
        from services.runtime.store_boot import store_with_retry
        store = store_with_retry()
    for row, plan, markdown in zip(rows, plans, parsed):
        if plan.get("refused") or plan.get("unreadable") or plan.get("no_scope"):
            # The current parser rejects this original, or it cannot be read at
            # all; re-ingesting would only move the document to `failed`. Report,
            # do not touch it.
            continue
        report["applied"].append(reingest_one(conn, store, row, markdown))
    report["faq_rebind"] = _rebind_totals(report["applied"])
    report["faq_at_risk"] = report["faq_rebind"]["needs_review"]
    report["faq_unbound"] = sorted(
        faq for item in report["applied"] for faq in item["faq_unbound"])
    return report


def _rebind_totals(items: Sequence[dict[str, Any]]) -> dict[str, int]:
    """Sum the per-document ``faq_rebind`` counts into one report line.

    Same shape for a dry-run (predicted, from ``plan_for``) and an apply (measured,
    from ``reingest_one``), which is what makes the two comparable. Documents the
    parser refused or could not read carry no counts and contribute zero.
    """
    from . import faq_rebind

    totals = {name: 0 for name in faq_rebind.OUTCOMES}
    for item in items:
        for name, value in (item.get("faq_rebind") or {}).items():
            totals[name] = totals.get(name, 0) + int(value)
    return totals


# CLI + human report live in `kb_reingest_cli` (file size budget, rules §6.2); `main`
# is kept importable here as `kb_reingest.main` so the module invocation and existing
# callers/tests are unchanged.
from .kb_reingest_cli import main  # noqa: E402  (re-export after defs)


__all__ = [
    "DEFAULT_FORMATS", "DEFAULT_LIMIT", "FORMATS", "REINGESTABLE_STATUSES",
    "connection", "main", "plan_for", "rebind_faq", "reingest", "reingest_one",
    "select_documents",
]


if __name__ == "__main__":  # pragma: no cover — CLI entry point
    sys.exit(main())
