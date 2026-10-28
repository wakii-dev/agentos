"""The lifecycle rules every KB upload door runs before dispatch (spec
kb-doc-faq-lifecycle BR-07, BR-09; v2 R-28, R-31) — split out of :mod:`_kb_upload` for
the 500-LOC budget and re-exported there (``kbup.validate_lifecycle_upload``): ONE door,
called by :func:`_kb_upload.ingest_payload` (file upload, QMS link, connector sync).
"""
from __future__ import annotations

from typing import Any

from fastapi import HTTPException


def file_sha256(data: bytes) -> str:
    """SHA-256 of the uploaded bytes (hex) — what the browser computes for R-31."""
    import hashlib

    return hashlib.sha256(data).hexdigest()


def record_file_sha256(conn: Any, tenant_id: str, job_id: str | None,
                       sha: str | None) -> None:
    """Store the uploaded file's hash on its ingest job (R-31; caller's transaction)."""
    if job_id and sha:
        with conn.cursor() as cur:
            cur.execute("UPDATE kb_ingest_job SET file_sha256 = %s WHERE id = %s "
                        "AND tenant_id = %s", (sha, job_id, tenant_id))


def record_job_category(conn: Any, tenant_id: str, job_id: str | None,
                        category_id: int | None) -> None:
    """Store the category chosen at upload on its ingest job, so the NEW row is created
    in that category (``doc_lifecycle.classify_after_ingest``). Applying it afterwards is
    impossible in v2: a row without a category has no department and nobody may act on
    it (D-17) — not even to set the category (caller's transaction)."""
    if job_id and category_id:
        with conn.cursor() as cur:
            cur.execute("UPDATE kb_ingest_job SET category_id = %s WHERE id = %s "
                        "AND tenant_id = %s", (int(category_id), job_id, tenant_id))


def assert_upload_department(conn: Any, tenant_id: str, category_id: int | None,
                             uploader: Any) -> str:
    """R-4 / D-15 / D-17: adding a document is acting as Cấp 1 of the category's
    department, so the upload doors (file + QMS link) ask the ONE gate
    (``department_access.scope_roles``) BEFORE anything is stored or fetched:

    * no category / a category without owner department ⇒ 403 ``DEPARTMENT_REQUIRED``
      (a row nobody may act on is never created — fail-closed);
    * a department where the token holds no level ⇒ 403 ``FORBIDDEN_DEPARTMENT``;
      ``platform.admin`` without a level there ⇒ 403 ``ADMIN_READ_ONLY`` (views and
      configures only); ``eval`` ⇒ refused for everyone.

    ``uploader`` is the request's ``Principal`` (its token claims, ADR-0097). Returns the
    owner department. Raises :class:`HTTPException` 403 in the FAQ / document envelope."""
    from services.runtime.knowledge import department_access

    if uploader is None:   # a door that forgot the caller is a bug, not "no check"
        raise TypeError("assert_upload_department needs the uploading principal")
    department = department_access.owner_department(conn, tenant_id, category_id)
    try:
        department_access.scope_roles(conn, tenant_id, actor=uploader.username,
                                      roles=uploader.kb_claims, department=department)
    except department_access.DepartmentDenied as exc:
        raise HTTPException(403, {"error": exc.code, "department": exc.department,
                                  "detail": str(exc), "message_vi": str(exc)})
    return str(department)


def validate_lifecycle_upload(tenant_id: str, job_id: str | None, effective_from: Any,
                              effective_to: Any, supersedes_id: int | None, *,
                              doc_code: str | None = None, category_id: int | None = None,
                              file_sha256: str | None = None) -> None:
    """BR-07 dates (effective date + document code REQUIRED, v2 R-28) + BR-09 replacement
    target in the new document's department (v2 R-31, 403); records the job's file hash
    (R-31). A refusal also closes the already-recorded ingest job as ``failed``."""
    from services.runtime.knowledge import department_access, doc_lifecycle, replacement
    from services.runtime.knowledge.doc_lifecycle_actions import (
        require_doc_code, require_effective_from, validate_dates,
    )

    from ._kb_db import kb_connection

    with kb_connection() as conn:
        try:
            require_effective_from(effective_from)
            require_doc_code(doc_code)
            validate_dates(effective_from, effective_to, today=doc_lifecycle.db_today(conn))
            if supersedes_id:
                replacement.validate_target(conn, tenant_id, int(supersedes_id), department=(
                    department_access.owner_department(conn, tenant_id, category_id)
                    if category_id else None))
            record_file_sha256(conn, tenant_id, job_id, file_sha256)
            record_job_category(conn, tenant_id, job_id, category_id)
            return
        except ValueError as exc:   # ``code`` e.g. EFFECTIVE_FROM_REQUIRED
            error = HTTPException(422, {"error": getattr(exc, "code", "VALIDATION_ERROR"),
                                        "detail": str(exc), "message_vi": str(exc)})
        except doc_lifecycle.InvalidTransition as exc:
            error = HTTPException(409, {"error": exc.code, "detail": str(exc),
                                        "message_vi": str(exc)})
        except PermissionError as exc:   # department_access.DepartmentDenied
            error = HTTPException(403, {"error": exc.code, "detail": str(exc),  # type: ignore
                                        "message_vi": str(exc)})
        if job_id:
            with conn.cursor() as cur:
                cur.execute("UPDATE kb_ingest_job SET status = 'failed', error_code = %s, "
                            "updated_at = NOW() WHERE id = %s AND tenant_id = %s",
                            (str(error.detail["error"])[:64], job_id, tenant_id))
            conn.commit()
    raise error


__all__ = ["assert_upload_department", "file_sha256", "record_file_sha256", "record_job_category",
           "validate_lifecycle_upload"]
