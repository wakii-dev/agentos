"""Bulk FAQ import into one document from an .xlsx / .csv file (spec kb-faq-excel-import
R-2…R-8, issue #2736).

Mounted on :mod:`routes_kb_faq_lifecycle`'s router (ONE KB-admin router tree, ``app.py``
untouched), registered WITHOUT the ``/api`` prefix (rules §5.6). Both routes need
``kb.faq.edit`` (``require_faq_edit``); the chain stage, the department and the admin
read-only rule are then decided exactly as for ``POST /kb/faq`` — the import IS that add,
once per line (``_kb_faq_db.create_manual(hold_for_review=True)``).

===================================  ===========  ===================================
``POST /kb/faq/import``              kb.faq.edit  multipart ``file`` + ``document_id`` +
                                                  ``dry_run`` (default true): preview, or
                                                  apply in ONE transaction
``GET  /kb/faq/import-template``     kb.faq.edit  the .xlsx template
===================================  ===========  ===================================

Every imported FAQ lands in Chờ duyệt — never published (OQ-1). Errors:

* the FAQ envelope of ``_kb_faq_http`` for the DOCUMENT: 403 ``FORBIDDEN_FAQ_EDIT`` /
  ``ADMIN_READ_ONLY`` / ``FORBIDDEN_DEPARTMENT``, 409 ``DOCUMENT_NOT_ELIGIBLE`` /
  ``STAGE_AMBIGUOUS``, 422 ``VALIDATION_ERROR`` (unknown document, document without scope);
* 422 ``FAQ_IMPORT_FILE_INVALID`` — extension / columns / no rows / > 300 rows / size
  (the bounded read's 413 is mapped here) / unreadable;
* 422 ``FAQ_IMPORT_NOTHING_TO_APPLY`` — apply with no ``new`` line;
* 422 ``FAQ_IMPORT_ROW_REFUSED`` (``line``, ``reason``, ``detail``) — a line was refused
  while writing; the whole file is rolled back.
"""
from __future__ import annotations

import asyncio
import logging

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from fastapi.responses import Response

from . import _kb_db as kbdb
from . import _kb_faq_import as importer
from ._kb_shorthand_import import ImportFileError
from ._kb_faq_http import faq_errors, require_faq_edit
from ._kb_response import KbJSONResponse
from ._upload_read import read_bounded
from .auth import Principal, tenant_of

logger = logging.getLogger("agentos.api.routes_kb_faq_import")

router = APIRouter(tags=["kb-faq-import"], default_response_class=KbJSONResponse)

XLSX_MEDIA_TYPE = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
TEMPLATE_FILENAME = "faq-import-template.xlsx"


def _file_invalid(exc: Exception) -> HTTPException:
    return HTTPException(422, {
        "error": "FAQ_IMPORT_FILE_INVALID", "detail": str(exc),
        "message_vi": f"Tệp nhập FAQ không hợp lệ: {exc}."})


def _nothing_to_apply() -> HTTPException:
    return HTTPException(422, {
        "error": "FAQ_IMPORT_NOTHING_TO_APPLY",
        "message_vi": "Không có dòng nào để nhập — mọi dòng đều bị bỏ qua hoặc có lỗi. "
                      "Hãy xem lại bản xem trước."})


def _row_refused(exc: importer.RowRefusedError) -> HTTPException:
    return HTTPException(422, {
        "error": "FAQ_IMPORT_ROW_REFUSED", "line": exc.line, "reason": exc.reason,
        "detail": exc.detail,
        "message_vi": f"Dòng {exc.line} bị từ chối khi lưu: {exc.detail} Không FAQ nào "
                      "được nhập."})


@router.post("/kb/faq/import")
async def import_faq(
    file: UploadFile = File(...), document_id: int = Form(..., gt=0),
    dry_run: bool = Form(default=True), p: Principal = Depends(require_faq_edit),
) -> dict:
    """Import FAQ for ONE document. ``dry_run=true`` (default) = preview only (a pure
    read): each line ``new`` / ``skip`` / ``error`` + ``reason`` + ``detail``.
    ``dry_run=false`` re-validates the FILE and writes its ``new`` lines in one
    transaction as Chờ duyệt FAQ; ``applied`` = ``{created, faq_ids}``."""
    tenant_id = tenant_of(p)
    try:
        data = await read_bounded(file, importer.MAX_IMPORT_BYTES)
    except HTTPException as exc:   # 413 FILE_TOO_LARGE ⇒ the import's ONE file error
        if exc.status_code != 413:
            raise
        # The bounded read stops at the limit: the file's own size is unknown here.
        raise _file_invalid(ImportFileError(importer.too_large_text())) from exc
    try:
        name = importer.safe_name(file.filename)  # sanitized: basename only (§6.5)
    except ImportFileError as exc:
        raise _file_invalid(exc) from exc
    action = importer.build_plan if dry_run else importer.apply_plan

    def run() -> dict:
        # The custom errors are HTTPExceptions raised HERE, inside ``faq_errors``, which
        # maps only the FAQ engine's own errors: ``ImportFileError`` is a ValueError and
        # would otherwise be flattened into a generic VALIDATION_ERROR.
        try:
            with kbdb.kb_connection() as conn:
                return action(conn, tenant_id, document_id, data, name,
                              actor=p.username, roles=p.kb_claims)
        except importer.ImportFileError as exc:
            raise _file_invalid(exc)
        except importer.NothingToApplyError:
            raise _nothing_to_apply()
        except importer.RowRefusedError as exc:
            raise _row_refused(exc)

    # Sync DB work + one embedding call per question / paraphrase: off the event loop,
    # so a 300-line apply does not stall the pod's other requests (as #2711 does).
    result = await asyncio.to_thread(faq_errors, run)
    logger.info("kb faq import %s tenant=%s document=%s total=%s new=%s actor=%s",
                "preview" if dry_run else "apply", tenant_id, document_id,
                result["summary"]["total"], result["summary"]["new"], p.username)
    return result


@router.get("/kb/faq/import-template")
async def import_template(p: Principal = Depends(require_faq_edit)) -> Response:
    """The .xlsx template: header ``Câu hỏi*`` · ``Đáp án*`` · ``Mục nguồn`` ·
    ``Cách hỏi khác`` + one example row, and a ``Huong dan`` sheet with the rules."""
    return Response(
        content=importer.template_xlsx(), media_type=XLSX_MEDIA_TYPE,
        headers={"Content-Disposition": f'attachment; filename="{TEMPLATE_FILENAME}"'})


__all__ = ["router"]
