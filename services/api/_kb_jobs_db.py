"""Ingest-job row SQL for the KB admin routes (``kb_ingest_job``).

Split out of ``_kb_db.py`` when that module reached its 500-LOC budget: the job row
is one cohesive slice (create → read → reconcile against the document) and nothing
else in ``_kb_db`` depends on it. It is deliberately NOT a second access path —
``_kb_db`` re-exports these three functions, so every caller keeps reaching them as
``kbdb.create_ingest_job`` / ``kbdb.get_ingest_job`` / ``kbdb.sync_ingest_job`` and
no route changed.

Same contracts as the rest of the KB DB layer: every query parameterized, every
query tenant-scoped by the verified ``chain`` claim, never by a body/query field.
"""
from __future__ import annotations

from typing import Any


def create_ingest_job(
    conn: Any,
    tenant_id: str,
    job_id: str,
    *,
    object_key: str,
    filename: str,
    title: str,
    collection_name: str,
    created_by: str,
    uploader: Any = None,
) -> None:
    """``uploader`` = the authenticated ``Principal`` of the upload: its KB levels AT
    UPLOAD time (``kb_claims.level_snapshot`` of the token claims, ADR-0097) are stored
    on the job and copied onto ``kb_document.uploader_levels`` when the ingest creates the
    document (``doc_lifecycle``). ``None`` (system ingest) ⇒ no levels."""
    import json

    from services.runtime.knowledge.kb_claims import claims_of, level_snapshot

    levels = None if uploader is None else level_snapshot(claims_of(uploader))
    with conn.cursor() as cur:
        cur.execute(
            "INSERT INTO kb_ingest_job (id, tenant_id, object_key, filename, title, "
            "collection_name, created_by, created_by_levels) "
            "VALUES (%s, %s, %s, %s, %s, %s, %s, %s::jsonb)",
            (job_id, tenant_id, object_key, filename, title, collection_name, created_by,
             None if levels is None else json.dumps(levels)),
        )
    conn.commit()


def get_ingest_job(conn: Any, tenant_id: str, job_id: str) -> dict[str, Any] | None:
    with conn.cursor() as cur:
        cur.execute(
            "SELECT id, tenant_id, object_key, filename, title, collection_name, "
            "       status, error_code, document_id, created_at, updated_at FROM kb_ingest_job "
            "WHERE id = %s AND tenant_id = %s",
            (job_id, tenant_id),
        )
        row = cur.fetchone()
    return dict(row) if row else None


def _reported(
    job: dict[str, Any], document: dict[str, Any], *, status: str,
    error_code: Any, document_id: Any,
) -> dict[str, Any]:
    """The ``GET /kb/jobs/{id}`` body — ONE projection for both branches below.

    ``document_status`` / ``document_error_code`` / ``document_title`` are the
    document's OWN lifecycle values, passed through verbatim and never folded into
    ``status``: the job vocabulary has four values (``INGEST_JOB_STATUSES``) and none
    of them can say "the document exists but is held out of every answer"
    (``incomplete`` from R-8/R-12, ``link_only`` from R-17 b). The admin screen
    already has a label and a "why + what to do" note for every document status, so it
    renders the hold from these fields instead of a second vocabulary being invented
    here. ``document_title`` is the DUPLICATE's own title (R-29): on a ``duplicate``
    job the row's ``title`` is the re-uploaded file's name, so the thing that already
    holds the content is named by this field, not that one. ``None`` when no document
    row applies (or ever — a plain ``duplicate`` with no resolvable target), which is
    distinguishable from any real value.
    """
    return {
        "job_id": job["id"], "document_id": document_id, "status": status,
        "error_code": error_code, "filename": job.get("filename"),
        "title": job.get("title"), "created_at": job.get("created_at"),
        "document_status": str(document.get("status") or "") or None,
        "document_error_code": document.get("error_code"),
        "document_title": str(document.get("title") or "") or None,
    }


def _duplicate_target(conn: Any, tenant_id: str, document_id: Any) -> dict[str, Any]:
    """The status + title of the document a ``duplicate`` job points AT (R-29).

    A duplicate upload creates NO document for its own object key, so reconciling by
    ``object_key`` (:func:`sync_ingest_job`) leaves ``document_status``/title empty and
    the admin screen can only guess. The job row DOES carry the duplicate's
    ``document_id`` (``find_duplicate`` → the ingest activity writes it), so this reads
    that row directly, tenant-scoped through ``kb_collection`` like every other KB-DB
    read — ``kb_document`` has no ``tenant_id`` column. ``{}`` when the id is missing or
    points outside this tenant, so a forged id is indistinguishable from "no detail".
    """
    if not document_id:
        return {}
    with conn.cursor() as cur:
        cur.execute(
            "SELECT d.status, d.title FROM kb_document d "
            "JOIN kb_collection c ON c.id = d.collection_id "
            "WHERE d.id = %s AND c.tenant_id = %s",
            (int(document_id), tenant_id),
        )
        row = cur.fetchone()
    return dict(row) if row else {}


def sync_ingest_job(
    conn: Any, tenant_id: str, job: dict[str, Any],
) -> dict[str, Any]:
    """Reconcile the job row against the authoritative ``kb_document`` status.

    The ingest activity owns the document lifecycle (``processing`` → ``ready`` /
    ``ocr_review`` / ``incomplete`` / ``failed``), so the job row is a pointer, not
    a second source of truth: this reads the document the job's object key produced
    and mirrors its state. While no document row exists yet the job stays
    ``processing`` — the upload was accepted and the workflow is durable, so there
    is nothing else to report.

    A ``duplicate`` job is the exception: its own object key produced NO document, so
    the detail (status + title) comes from the document it is a DUPLICATE OF, read by
    ``document_id`` via :func:`_duplicate_target` (R-29 — "lỗi trùng phải có đường ra:
    trả trạng thái + tiêu đề của bản trùng", not a bare id).

    The mapping is the SHARED rule
    (:func:`~services.runtime.knowledge.ingest_job_status.job_status_for`, also used
    by the activity that writes the row), so "which document statuses count as
    finished" is answered in exactly one place. ``ocr_review`` keeps the job on
    ``processing`` — the upload is NOT finished until a human releases the OCR text
    (R-7) — and a HELD document reports ``failed``, never ``ready``: telling the
    admin "nạp xong" about content the assistant will never answer from was the
    silent-wrong of TD-0402. No new job status is minted; ``INGEST_JOB_STATUSES``
    and its CHECK are unchanged.
    """
    # Imported in-function, not at module scope: ``_kb_db`` re-exports the three
    # functions here, so a module-level import back into it would be a cycle that
    # breaks whenever this module is imported first.
    from services.runtime.knowledge.ingest_job_status import job_status_for

    from ._kb_db import document_by_object_key

    document = document_by_object_key(conn, tenant_id, job["object_key"]) or {}
    doc_status = str(document.get("status") or "")
    job_status = str(job.get("status") or "")
    # A job the activity already closed is authoritative — EXCEPT a ``ready`` row
    # whose document turns out to be held: those rows were written while the write
    # side still mapped "everything that is not ocr_review" to ``ready`` (TD-0402),
    # and they must stop reporting a finished upload. Unknown/missing document ⇒
    # the job row stands, so a terminal outcome never flips back to processing.
    stale_ready = job_status == "ready" and bool(doc_status) and doc_status != "ready"
    if job_status in ("ready", "failed", "duplicate") and not stale_ready:
        # For a duplicate, report the status/title of the document it duplicates
        # (its own object key produced none), so the screen names the real blocker.
        dup = _duplicate_target(conn, tenant_id, job.get("document_id")) \
            if job_status == "duplicate" else {}
        return _reported(job, dup or document, status=job_status,
                         error_code=job.get("error_code"),
                         document_id=job.get("document_id"))
    status = job_status_for(doc_status) if document else "processing"
    error_code = document.get("error_code") if document else None
    document_id = int(document["id"]) if document else None
    if status != job_status or error_code != job.get("error_code"):
        with conn.cursor() as cur:
            cur.execute(
                "UPDATE kb_ingest_job SET status = %s, error_code = %s, updated_at = NOW() "
                "WHERE id = %s AND tenant_id = %s",
                (status, error_code, job["id"], tenant_id),
            )
        conn.commit()
    return _reported(job, document, status=status, error_code=error_code,
                     document_id=document_id)


__all__ = ["create_ingest_job", "get_ingest_job", "sync_ingest_job"]
