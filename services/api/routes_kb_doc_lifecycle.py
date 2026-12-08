"""Văn bản — vòng đời (UC5/UC6/UC8/UC11, spec kb-doc-faq-lifecycle T-4).

Mounted under `routes_kb_faq_lifecycle.router` (one KB router tree; `app.py` untouched).
Registered WITHOUT the ``/api`` prefix (rules §5.6). ``kb.admin`` opens the surface;
the department level (Cấp 1 / Cấp 2) and the document state decide the rest
(``knowledge.doc_lifecycle_actions`` / ``knowledge.replacement``).

==============================================  ======================================
``PATCH /kb/documents/{id}/dates``              UC11 sửa ngày (BR-07, BR-13)
``POST  /kb/documents/{id}/reupload``           UC6 tải lại file — preview, then confirm
``POST  /kb/documents/{id}/remove``             UC5 gỡ (Cấp 2) / UC12 người tải lên
``POST  /kb/documents/{id}/replacement/confirm`` UC8 xác nhận thay thế (Cấp 2)
``POST  /kb/documents/{id}/replacement/reject``  UC8 từ chối thay thế (Cấp 2, lý do)
``POST  /kb/documents/duplicate-check``         R-31 kiểm trùng TRƯỚC khi tải (cùng phòng ban)
==============================================  ======================================

Every write carries ``row_version`` (D-12). One error envelope ``{error, message_vi}``:
409 ``STALE_VERSION`` (+ ``edited_by``, ``updated_at``) / ``INVALID_TRANSITION`` /
``DOCUMENT_TERMINAL`` / ``DOCUMENT_SERVING`` / ``NOT_A_REPLACEMENT`` /
``REPLACEMENT_NOT_READY`` / ``ALREADY_CONFIRMED`` / ``REPLACEMENT_RESOLVED`` /
``REPLACEMENT_IN_PROGRESS`` / ``NOT_LIFECYCLE_MANAGED`` · 403 ``LEAD_ONLY`` /
``FORBIDDEN_LEVEL`` / ``FORBIDDEN_DEPARTMENT`` / ``ADMIN_READ_ONLY`` · 422
``VALIDATION_ERROR`` / ``OCR_TEXT_REDACTED`` · 404 ``DOCUMENT_NOT_FOUND``. OCR approve / reject / edit text live
in ``routes_kb_ocr`` and share :func:`doc_errors`.
"""
from __future__ import annotations

import logging
from datetime import date
from typing import Any, Callable

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from pydantic import BaseModel, Field

from . import _kb_db as kbdb
from ._kb_response import KbJSONResponse
from .auth import Principal, require_permission, tenant_of

logger = logging.getLogger("agentos.api.routes_kb_doc_lifecycle")

router = APIRouter(tags=["kb-admin"], default_response_class=KbJSONResponse)
_GATE = require_permission("kb.admin")


async def _get_temporal_client():
    """Monkeypatchable Temporal accessor (same seam as ``routes_kb_admin``)."""
    from .app import _get_temporal_client as app_client

    return await app_client()


def doc_errors(call: Callable[[], Any]) -> Any:
    """Run one document write; map its failures to the envelope above."""
    from services.runtime.knowledge import kb_notify
    from services.runtime.knowledge.doc_lifecycle import InvalidTransition
    from services.runtime.knowledge.faq_lifecycle_store import StaleVersion

    from ._kb_faq_http import chain_forbidden, stale_version

    try:
        result = call()
        kb_notify.flush_emitted()   # R-16: the committed write's BR-15 events, now
        return result
    except StaleVersion as exc:
        raise stale_version(exc)
    except PermissionError as exc:   # DocumentForbidden · DepartmentDenied
        raise chain_forbidden(exc)
    except InvalidTransition as exc:
        raise HTTPException(409, {"error": exc.code, "detail": str(exc),
                                  "message_vi": str(exc)})
    except LookupError:
        raise HTTPException(404, {"error": "DOCUMENT_NOT_FOUND",
                                  "message_vi": "Không tìm thấy văn bản này."})
    except ValueError as exc:   # ``code`` e.g. OCR_TEXT_REDACTED (RedactedText)
        raise HTTPException(422, {"error": getattr(exc, "code", "VALIDATION_ERROR"),
                                  "detail": str(exc), "message_vi": str(exc)})


def run_write(p: Principal, action: Callable[..., Any], document_id: int,
              **kwargs: Any) -> dict[str, Any]:
    """One transaction: the action, commit, then the document as it now reads."""
    tenant_id = tenant_of(p)

    def run() -> dict[str, Any]:
        with kbdb.kb_connection() as conn:
            result = action(conn, tenant_id, document_id, actor=p.username, roles=p.kb_claims,
                            **kwargs)
            conn.commit()
            return {"result": result,
                    "document": kbdb.get_document(conn, tenant_id, document_id) or {}}

    out = doc_errors(run)
    logger.info("kb doc %s doc=%s actor=%s", getattr(action, "__name__", "?"),
                document_id, p.username)
    return out


class DatesBody(BaseModel):
    effective_from: date | None = None
    effective_to: date | None = None
    clear_effective_to: bool = False
    row_version: int = Field(..., ge=1)


class ReasonBody(BaseModel):
    reason: str = Field(default="", max_length=500)
    row_version: int = Field(..., ge=1)


class VersionBody(BaseModel):
    row_version: int = Field(..., ge=1)


class DuplicateCheckBody(BaseModel):
    """R-31: what the upload form knows before sending the file — the category (⇒ its
    department), the document code and the file's SHA-256 (browser Web Crypto, hex)."""

    category_id: int = Field(..., ge=1)
    doc_code: str | None = Field(default=None, max_length=120)
    sha256: str | None = Field(default=None, pattern=r"^[0-9a-fA-F]{64}$")


@router.post("/kb/documents/duplicate-check")
async def duplicate_check(body: DuplicateCheckBody, p: Principal = Depends(_GATE)) -> dict:
    """BR-11 layer 1 BEFORE upload, within the category's department only (v2 R-31):
    ``{department, duplicates: [{document_id, display_code, title, doc_code,
    lifecycle_status, match: [same_file|same_code], suggest_replacement, message_vi}],
    count}``. Read-only; the upload re-checks after ingest (``duplicate_warnings``)."""
    from services.runtime.knowledge import department_access, replacement

    tenant_id = tenant_of(p)
    with kbdb.kb_connection() as conn:
        try:
            kbdb.assert_category_assignable(conn, tenant_id, body.category_id)
        except ValueError as exc:
            raise HTTPException(422, {"error": "VALIDATION_ERROR", "message_vi": str(exc),
                                      "fields": {"category_id": str(exc)}})
        department = department_access.owner_department(conn, tenant_id, body.category_id)
        if department is None:
            raise HTTPException(422, {"error": "DEPARTMENT_REQUIRED", "message_vi": (
                "Danh mục chưa có phòng ban sở hữu — Quản trị cần gán trước khi tải.")})
        found = replacement.duplicates(conn, tenant_id, content_hash="",
                                       doc_code=body.doc_code, department=department,
                                       file_sha256=body.sha256)
    return {"department": department, "duplicates": found, "count": len(found)}


@router.patch("/kb/documents/{document_id}/dates")
async def edit_dates(document_id: int, body: DatesBody,
                     p: Principal = Depends(_GATE)) -> dict:
    """UC11: chưa tra cứu ⇒ Cấp 1 hoặc 2; đang tra cứu ⇒ Cấp 2. Dời ngày hiệu lực sang
    tương lai khi đang tra cứu ⇒ Chờ hiệu lực và rời tra cứu."""
    from services.runtime.knowledge.doc_lifecycle_actions import edit_dates as action

    return run_write(p, action, document_id, row_version=body.row_version,
                     effective_from=body.effective_from, effective_to=body.effective_to,
                     clear_effective_to=body.clear_effective_to)


@router.post("/kb/documents/{document_id}/remove")
async def remove_document(document_id: int, body: ReasonBody,
                          p: Principal = Depends(_GATE)) -> dict:
    """UC5 / UC12: → Đã gỡ, mọi FAQ còn hoạt động gỡ với CASCADE_VB_GO."""
    from services.runtime.knowledge.doc_lifecycle_actions import remove

    return run_write(p, remove, document_id, row_version=body.row_version,
                     reason=body.reason)


@router.post("/kb/documents/{document_id}/replacement/confirm")
async def confirm_replacement(document_id: int, body: VersionBody,
                              p: Principal = Depends(_GATE)) -> dict:
    """UC8: ``result.outcome`` = ``cut_over`` | ``deferred`` | ``independent``."""
    from services.runtime.knowledge.replacement import confirm

    return run_write(p, confirm, document_id, row_version=body.row_version)


@router.post("/kb/documents/{document_id}/replacement/reject")
async def reject_replacement(document_id: int, body: ReasonBody,
                             p: Principal = Depends(_GATE)) -> dict:
    """UC8: bản mới → Từ chối thay thế (FAQ: CASCADE_TU_CHOI_THAY_THE); bản cũ giữ nguyên."""
    from services.runtime.knowledge.replacement import reject

    return run_write(p, reject, document_id, row_version=body.row_version,
                     reason=body.reason)


@router.post("/kb/documents/{document_id}/reupload")
async def reupload_document(
    document_id: int, row_version: int = Form(..., ge=1), confirm: bool = Form(False),
    file: UploadFile | None = File(None), p: Principal = Depends(_GATE),
) -> dict:
    """UC6, two steps on one route. ``confirm=false``: the preconditions + "Sẽ gỡ N FAQ,
    trong đó M FAQ thêm thủ công" (nothing written, no file needed). ``confirm=true`` +
    ``file``: active FAQ → Đã gỡ CLEAR_TAI_LAI_FILE, the caller becomes the uploader,
    ``file_revision`` + 1, and the new file is processed on the SAME document (text ⇒ new
    FAQ, origin LEAD; image ⇒ Chờ duyệt OCR). Returns ``job_id`` to poll."""
    from services.runtime.knowledge import doc_lifecycle_actions as actions
    from services.runtime.knowledge import media_type

    from . import _kb_upload as kbup
    from ._kb_db import create_ingest_job
    from ._kb_upload_rules import record_file_sha256
    from ._upload_read import read_bounded

    tenant_id = tenant_of(p)
    if not confirm:
        def preview() -> dict:
            with kbdb.kb_connection() as conn:
                out = actions.reupload_check(conn, tenant_id, document_id, actor=p.username,
                                             roles=p.kb_claims, row_version=row_version)
                conn.rollback()
                return {k: v for k, v in out.items() if k != "document"}
        return {"confirm_required": True, **doc_errors(preview)}
    if file is None:
        raise HTTPException(422, {"error": "VALIDATION_ERROR", "fields": {"file": "bắt buộc"},
                                  "message_vi": "Hãy chọn tệp mới để tải lại."})
    filename = kbup.validate_filename(file.filename)  # sanitized: safe_filename + allowlist
    data = await read_bounded(file, kbup.FALLBACK_MAX_BYTES)
    kbup.validate_size(data, filename, file.content_type)
    mime = media_type.detect(filename, data[:512])  # #2777: never the client header

    def precheck() -> dict:
        with kbdb.kb_connection() as conn:
            out = actions.reupload_check(conn, tenant_id, document_id, actor=p.username,
                                         roles=p.kb_claims, row_version=row_version)
            conn.rollback()
            return out["document"]
    doc_errors(precheck)
    client = await _get_temporal_client()
    if client is None:  # refuse BEFORE clearing anything: nothing could process the file
        await kbup.start_ingest_workflow(None, "", {})
    object_key, _uid = kbup.build_object_key(tenant_id, filename)
    await kbup.store_object(object_key, data)
    job_id = kbup.new_job_id()

    def apply() -> dict:
        from services.runtime.knowledge.kb_reingest import _payload

        with kbdb.kb_connection() as conn:
            result = actions.reupload_apply(
                conn, tenant_id, document_id, actor=p.username, roles=p.kb_claims,
                row_version=row_version, object_key=object_key,
                mime_type=mime)
            row = kbdb.get_document(conn, tenant_id, document_id) or {}
            payload = _payload(conn, {**row, "tenant_id": tenant_id,
                                      "object_key": object_key, "source_id": None,
                                      "external_id": None, "source_uri": None})
            # ONE commit (create_ingest_job's): the FAQ clear never lands without its job.
            create_ingest_job(conn, tenant_id, job_id, object_key=object_key,
                              filename=filename, title=str(row.get("title") or filename),
                              collection_name=str(row.get("collection_name") or ""),
                              created_by=p.username, uploader=p)
            record_file_sha256(conn, tenant_id, job_id, kbup.file_sha256(data))  # R-31
            return {"result": result, "payload": payload}
    applied = doc_errors(apply)
    payload = {**applied["payload"], "job_id": job_id, "filename": filename,
               "content_type": mime, "mime_type": mime}
    for key in ("effective_from", "effective_to"):
        value = payload.get(key)
        payload[key] = value.isoformat() if hasattr(value, "isoformat") else value
    await kbup.start_ingest_workflow(client, job_id, payload)
    logger.info("kb doc reupload doc=%s actor=%s job=%s", document_id, p.username, job_id)
    return {"confirm_required": False, "job_id": job_id, "result": applied["result"]}


__all__ = ["doc_errors", "router", "run_write"]
