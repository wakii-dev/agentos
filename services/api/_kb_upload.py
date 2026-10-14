"""KB original-file handling: upload validation, MinIO I/O, ingest dispatch (T-6).

Three object-store concerns that must not live in the route file:

1. **Validation** — filename is reduced to a basename and sanitised through the
   shared ``knowledge.object_keys.safe_filename`` (traversal, separators,
   dot-prefix, control chars), the extension must be in the allowlist derived
   from the document-ingestion format registry, and the byte size must be within
   that format's own cap. No second allowlist is invented here: an extension KB
   accepts is exactly one the Part A pipeline can materialise.
2. **Upload** — write to ``kb/<tenant>/<uid>/<file>`` (TD-0198: the tenant comes
   from the verified principal and the key is validated before any object-store
   call) and VERIFY the object landed. ``_s3.upload_to_s3`` is best-effort by
   contract, so a head_object probe decides whether the job may be dispatched —
   dispatching an ingest for an object that is not there would produce a
   ``failed`` document and a confusing error for the admin.
3. **Dispatch + read-back** — start :class:`KbIngestWorkflow` (workflow id = KB
   ingest job id) and presign short-lived download URLs for citation links.
"""
from __future__ import annotations

import asyncio
import logging
import uuid
from typing import Any

from fastapi import HTTPException

from .config import settings

logger = logging.getLogger("agentops.api.kb")

#: Task queue the default worker serves (same constant the run dispatch uses).
TASK_QUEUE = "agentops-default"

#: Presigned source URL lifetime. Short on purpose: the link is handed to a
#: browser for an immediate citation click, not stored.
SOURCE_URL_TTL_SECONDS = 300

#: Hard ceiling applied when a format declares no cap of its own (e.g. a ``.txt``
#: classified through the table registry). 25 MiB comfortably covers a scanned
#: policy PDF while bounding the API pod's memory per request.
FALLBACK_MAX_BYTES = 25 * 1024 * 1024


def allowed_extensions() -> tuple[str, ...]:
    """Extensions KB accepts, derived from the shared format registry (DRY)."""
    from services.runtime.content_formats import FORMATS
    from services.runtime.knowledge.source_parse import (
        PLAIN_TEXT_SUFFIXES,
        SHEET_SUFFIXES,
        SLIDE_SUFFIXES,
        SUPPORTED_FORMATS,
    )

    # Spreadsheets/decks: only the suffixes KB can actually read (.xlsx not .xls,
    # .pptx not .ppt) — the legacy binary formats have no reader (TD-0281).
    narrowed = {"excel": SHEET_SUFFIXES, "pptx": SLIDE_SUFFIXES}
    exts = {
        ext for fmt in FORMATS if fmt.id in SUPPORTED_FORMATS
        for ext in narrowed.get(fmt.id, fmt.extensions)
    }
    return tuple(sorted(exts | set(PLAIN_TEXT_SUFFIXES)))


def validate_filename(raw_name: str | None) -> str:
    """Sanitised basename, or 422.

    A traversal/hidden/control-character name (``../../etc/passwd``, ``.env``) is
    REFUSED as a visible client error. Any other name is accepted and sanitised by
    ``safe_filename`` for the object key (diacritics/spaces → ``_``).
    """
    from services.runtime.knowledge.object_keys import safe_filename

    raw = (raw_name or "").strip()
    if not raw:
        raise HTTPException(422, {
            "error": "VALIDATION_ERROR", "fields": {"file": "thiếu tên tệp"},
        })
    # Refuse only what is an ATTACK shape — a path (separator), a hidden/dot name,
    # or control characters. Ordinary Vietnamese names ("Quy định (đã ký).pdf",
    # spaces, diacritics, parentheses) are legitimate: they are sanitised for the
    # object key only; the human title keeps the original wording.
    from services.runtime.knowledge.object_keys import has_control_chars

    attack = ("/" in raw or "\\" in raw or raw.startswith(".")
              or has_control_chars(raw))
    safe = safe_filename(raw, fallback="")
    if attack or not safe:
        raise HTTPException(422, {
            "error": "VALIDATION_ERROR",
            "fields": {"file": f"tên tệp không hợp lệ: {raw!r}"},
        })
    suffix = safe.rsplit(".", 1)[-1].lower() if "." in safe else ""
    if f".{suffix}" not in allowed_extensions():
        raise HTTPException(422, {
            "error": "VALIDATION_ERROR",
            "fields": {"file": f"định dạng không được hỗ trợ (chỉ nhận "
                               f"{', '.join(allowed_extensions())})"},
        })
    return safe


def validate_size(data: bytes, filename: str, content_type: str | None) -> str:
    """Enforce the format's byte cap; returns the resolved format id."""
    from services.runtime.content_formats import classify_content

    descriptor = classify_content(filename, content_type, data[:512])
    limit = descriptor.limits.max_bytes if descriptor.limits else FALLBACK_MAX_BYTES
    limit = min(int(limit or FALLBACK_MAX_BYTES), FALLBACK_MAX_BYTES)
    if not data:
        raise HTTPException(422, {
            "error": "VALIDATION_ERROR", "fields": {"file": "tệp rỗng"},
        })
    if len(data) > limit:
        raise HTTPException(413, {
            "error": "FILE_TOO_LARGE",
            "detail": f"tệp {len(data)} byte vượt giới hạn {limit} byte cho định "
                      f"dạng {descriptor.id}",
        })
    return descriptor.id


def build_object_key(tenant_id: str, filename: str) -> tuple[str, str]:
    """``(object_key, document_uid)`` under ``kb/<tenant>/<uid>/`` (TD-0198)."""
    from services.runtime.knowledge.object_keys import ObjectKeyError, kb_object_key

    uid = uuid.uuid4().hex[:16]
    try:
        return kb_object_key(tenant_id, uid, filename), uid
    except ObjectKeyError as exc:
        raise HTTPException(422, {"error": "VALIDATION_ERROR", "detail": str(exc)})


def _store_object(object_key: str, data: bytes) -> None:
    """Upload + verify. Raises on an object that did not land (fail-loud)."""
    from services.runtime.activities._s3 import _s3_object_exists, upload_to_s3

    upload_to_s3(object_key, data)
    if not _s3_object_exists(object_key):
        raise HTTPException(502, {
            "error": "OBJECT_STORE_UNAVAILABLE",
            "detail": "Không lưu được tệp gốc vào kho đối tượng — vui lòng thử lại.",
        })


async def store_object(object_key: str, data: bytes) -> None:
    """Off-loop upload (boto3 is blocking)."""
    await asyncio.to_thread(_store_object, object_key, data)


def ingest_payload(
    *,
    tenant_id: str,
    object_key: str,
    filename: str,
    title: str,
    collection_name: str,
    doc_code: str | None,
    content_type: str | None,
    effective_from: Any,
    effective_to: Any,
    audience: list[dict[str, Any]],
    scope_ids: list[int],
    owner_contact: str | None,
    supersedes_id: int | None,
    job_id: str | None = None,
) -> dict[str, Any]:
    """Activity payload. Dates are ISO strings because the workflow argument is
    JSON-serialised by Temporal; the activity re-parses them (``_as_date``)."""
    return {
        "job_id": job_id,
        "tenant_id": tenant_id,
        "object_key": object_key,
        "filename": filename,
        "title": title,
        "collection_name": collection_name,
        "doc_code": doc_code or None,
        "content_type": content_type or None,
        "mime_type": content_type or None,
        "effective_from": effective_from.isoformat() if effective_from else None,
        "effective_to": effective_to.isoformat() if effective_to else None,
        "audience": audience,
        "scope_ids": scope_ids,
        "owner_contact": owner_contact or None,
        "supersedes_id": int(supersedes_id) if supersedes_id else None,
    }


def new_job_id() -> str:
    """Temporal workflow id == KB ingest job id (one identifier, two systems)."""
    return f"kb-ingest-{uuid.uuid4().hex[:16]}"


async def start_ingest_workflow(client: Any, job_id: str, payload: dict[str, Any]) -> None:
    """Start :class:`KbIngestWorkflow`.

    ``client is None`` means Temporal is unavailable. Unlike a run (which has a
    dev-only in-process fallback) there is no non-durable KB ingest path, so this
    refuses with 503 rather than accepting an upload that would never be
    processed — the admin screen must never show a job that cannot progress.
    """
    from services.runtime.kb_ingest_workflow import KB_INGEST_WORKFLOW

    if client is None:
        raise HTTPException(503, {
            "error": "TEMPORAL_UNAVAILABLE",
            "detail": "Hàng đợi xử lý tài liệu không khả dụng — chưa thể nạp tệp.",
        })
    try:
        await client.start_workflow(
            KB_INGEST_WORKFLOW, payload, id=job_id, task_queue=TASK_QUEUE,
        )
    except Exception as exc:  # noqa: BLE001 — surface as a canonical API error
        logger.error("kb ingest dispatch failed (job=%s): %s", job_id, exc)
        raise HTTPException(502, {
            "error": "INGEST_DISPATCH_FAILED",
            "detail": f"Không gửi được việc nạp tài liệu: {exc}",
        })


def presign_source_url(object_key: str) -> str:
    """Short-lived presigned GET for a document original (citation link, R-01).

    The caller MUST have already proved tenant + audience access: a presigned URL
    is a bearer capability, so handing one out is the authorisation decision.
    """
    from services.infra.s3_client import get_s3_presign_client

    try:
        return get_s3_presign_client().generate_presigned_url(
            "get_object",
            Params={"Bucket": settings.s3_bucket, "Key": object_key},
            ExpiresIn=SOURCE_URL_TTL_SECONDS,
        )
    except Exception as exc:  # noqa: BLE001 — presign is the whole endpoint; fail loud
        logger.error("kb source presign failed for %s: %s", object_key, exc)
        raise HTTPException(502, {
            "error": "OBJECT_STORE_UNAVAILABLE",
            "detail": "Không tạo được liên kết tải tệp gốc.",
        })


__all__ = [
    "FALLBACK_MAX_BYTES", "SOURCE_URL_TTL_SECONDS", "TASK_QUEUE",
    "allowed_extensions", "build_object_key", "ingest_payload", "new_job_id",
    "presign_source_url", "start_ingest_workflow", "store_object",
    "validate_filename", "validate_size",
]
