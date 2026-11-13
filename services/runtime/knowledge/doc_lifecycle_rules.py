"""Field rules every document door applies (spec kb-doc-faq-lifecycle BR-07; v2 R-28).

Validation component of the harness — ONE reading of "which dates / fields a document
must carry", shared by the upload doors (``api._kb_upload.validate_lifecycle_upload``:
file + link), the re-upload (UC6) and the date edit (UC11) in
:mod:`doc_lifecycle_actions`. Each refusal is a ``ValueError`` (422) whose ``code`` the
API surfaces as ``error``.
"""
from __future__ import annotations

from datetime import date
from typing import Any

CODE_EFFECTIVE_FROM_REQUIRED = "EFFECTIVE_FROM_REQUIRED"
CODE_DOC_CODE_REQUIRED = "DOC_CODE_REQUIRED"
#: 409 — an ops tool (``kb_reingest`` / ``faq_regen``) asked to rewrite a lifecycle
#: document (v2 R-34 / D-20): its file changes only through UC6 / UC8.
CODE_LIFECYCLE_DOC_IMMUTABLE = "LIFECYCLE_DOC_IMMUTABLE"


class MissingRequired(ValueError):
    """422 — a required document field is missing (v2 R-28): ``code`` names it."""

    def __init__(self, message: str, *, code: str) -> None:
        super().__init__(message)
        self.code = code


def require_effective_from(value: Any) -> None:
    """BR-07 (v2 R-28): every upload / re-upload / date edit carries an effective date."""
    if not value:
        raise MissingRequired("Ngày hiệu lực là bắt buộc (có thể chọn ngày quá khứ).",
                              code=CODE_EFFECTIVE_FROM_REQUIRED)


def require_doc_code(value: Any) -> None:
    """v2 R-28 (autonomous decision, mockup): the document code / number is required."""
    if not str(value or "").strip():
        raise MissingRequired("Mã / số hiệu văn bản là bắt buộc.", code=CODE_DOC_CODE_REQUIRED)


def is_lifecycle(row: dict[str, Any]) -> bool:
    """A document under the lifecycle (``kb_document.lifecycle_status`` set)."""
    return row.get("lifecycle_status") is not None


def refuse_lifecycle_rewrite(document_id: Any, *, tool: str) -> None:
    """Raise 409 ``LIFECYCLE_DOC_IMMUTABLE`` (``doc_lifecycle.InvalidTransition``)."""
    from .doc_lifecycle import InvalidTransition

    raise InvalidTransition(
        CODE_LIFECYCLE_DOC_IMMUTABLE,
        f"Văn bản #{document_id} theo vòng đời — {tool} không chạy lại trên văn bản này. "
        "Đổi file thì Tải lại file (UC6) hoặc tải văn bản thay thế (UC8).")


def validate_dates(effective_from: date | None, effective_to: date | None, *, today: date,
                   check_expiry: bool = True) -> None:
    """BR-07: expiry (if any) > today and > effective date. ``ValueError`` (422)."""
    if effective_to is None:
        return
    if check_expiry and effective_to <= today:
        raise ValueError("Ngày hết hiệu lực phải sau hôm nay. Cần kết thúc ngay thì "
                         "Trưởng bộ phận gỡ văn bản.")
    if effective_from is not None and effective_to <= effective_from:
        raise ValueError("Ngày hết hiệu lực phải sau ngày hiệu lực.")


__all__ = ["CODE_DOC_CODE_REQUIRED", "CODE_EFFECTIVE_FROM_REQUIRED",
           "CODE_LIFECYCLE_DOC_IMMUTABLE", "MissingRequired", "is_lifecycle",
           "refuse_lifecycle_rewrite", "require_doc_code", "require_effective_from",
           "validate_dates"]
