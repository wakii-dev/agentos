"""Feedback files: type check, object keys, MinIO write/read (spec platform-feedback R-5, R-8).

* **Type** (AD-10): extension ∈ :data:`~services.runtime.feedback.ALLOWED_TYPES`,
  the declared content type agrees with it (or is the browser's generic
  ``application/octet-stream`` / empty), and the BYTES agree too — magic bytes for
  images/video, strict UTF-8 for text. The stored ``content_type`` is the
  canonical one derived here, never the client's string.
* **Key**: server-minted ``tenants/<t>/feedback/<feedback_id>/<attachment_id>-<name>``
  (``object_key_scope.tenant_key_prefix``); re-checked with
  ``require_tenant_scoped_key`` against the ROW's tenant before any read.
* **Write**: the ONE upload door ``routes_uploads._store_upload_to_object_store``
  (lazy import — the API module imports this package). Not configured or a failed
  write ⇒ :class:`FeedbackStorageUnavailable` (502) BEFORE any row exists; objects
  already written on that call are counted as orphans (:func:`record_orphans`).

HOW is the generic ``runtime/object_attachments`` package (spec work-intake S0 / AD-1);
this module only declares the feedback area (:data:`AREA`: types, key segment, id
prefix, typed errors, metric) and keeps the function names its callers use.
"""
from __future__ import annotations

from services.runtime.object_attachments import AreaErrors
from services.runtime.object_attachments.files import (
    AttachmentArea, IncomingFile, PreparedFile, content_disposition,
)
from services.runtime.object_attachments.types import TypePolicy

from . import (
    ALLOWED_TYPES, MAX_FILE_NAME, FeedbackNotFound, FeedbackStorageUnavailable,
    FeedbackTooLarge, FeedbackValidationError, count,
)

FILE_TYPE = "FEEDBACK_FILE_TYPE"
ORPHAN_METRIC = "agentos_feedback_orphan_objects_total"


def _kind(ctype: str) -> str:
    """``kind`` follows the type (no extra form field exists): image ⇒ ``screenshot``,
    video ⇒ ``recording``, text/JSON ⇒ ``file``."""
    return ("screenshot" if ctype.startswith("image/")
            else "recording" if ctype.startswith("video/") else "file")


def _count(name: str, documentation: str, **labels: str) -> None:
    # Late-bound: every ``agentos_feedback_*`` metric moves through the package's ONE
    # counter (``feedback.count``), looked up at call time.
    count(name, documentation, **labels)


#: The feedback attachments area — the ONE declaration of what feedback files are.
AREA = AttachmentArea(
    area="feedback", owner_field="feedback_id", id_prefix="fba_",
    types=TypePolicy(types=ALLOWED_TYPES, kind_of=_kind),
    file_type_code=FILE_TYPE, too_large_code="FEEDBACK_TOO_LARGE",
    orphan_metric=ORPHAN_METRIC, orphan_metric_doc="Feedback objects stored without a DB row",
    max_file_name=MAX_FILE_NAME, count=_count,
    errors=AreaErrors(invalid=FeedbackValidationError, not_found=FeedbackNotFound,
                      unavailable=FeedbackStorageUnavailable, too_large=FeedbackTooLarge),
)


def safe_file_name(raw: str | None) -> str:
    """Base name only; ``''`` / ``..`` / dot-prefixed / control chars ⇒ 422."""
    return AREA.safe_file_name(raw)


def classify(name: str, declared_type: str | None, content: bytes) -> tuple[str, str]:
    """``(canonical content_type, kind)`` or :class:`FeedbackValidationError`."""
    return AREA.classify(name, declared_type, content)


def prepare(files: list[IncomingFile]) -> list[PreparedFile]:
    """Validate every file (fail on the first bad one) and mint attachment ids."""
    return AREA.prepare(files)


def key_prefix(tenant_id: str, feedback_id: str) -> str:
    return AREA.key_prefix(tenant_id, feedback_id)


def record_orphans(feedback_id: str, keys: dict[str, str], reason: str) -> None:
    """Log + count objects that were stored but will never get a DB row (R-8)."""
    AREA.record_orphans(feedback_id, keys, reason)


def put_all(tenant_id: str, feedback_id: str, files: list[PreparedFile]) -> dict[str, str]:
    """Write every file; ``attachment_id → object_key``. Any failure ⇒ 502 error,
    with the objects already written on this call recorded as orphans first."""
    return AREA.put_all(tenant_id, feedback_id, files)


def scoped_key(row: dict) -> str:
    """The row's object key, re-checked against the ROW's tenant + report prefix
    (``require_tenant_scoped_key``); out of scope ⇒ ``ObjectKeyScopeError``.
    THE key check of every reader and of the retention sweep (R-16)."""
    return AREA.scoped_key(row)


def presigned_url(row: dict, expires_in: int = 300) -> str:
    """A short-lived GET URL that downloads (never renders) the stored object."""
    return AREA.presigned_url(row, expires_in)


def read_object(row: dict) -> bytes:
    """Stream fallback when presigning is unavailable."""
    return AREA.read_object(row)


__all__ = [
    "AREA", "IncomingFile", "PreparedFile", "classify", "content_disposition", "key_prefix",
    "prepare", "presigned_url", "put_all", "read_object", "record_orphans",
    "safe_file_name", "scoped_key",
]
