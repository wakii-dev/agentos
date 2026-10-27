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

And since R-17, the LINK intake: same three concerns, bytes via ``tools.http_gateway``
(SSRF-pinned, byte-bounded); unreachable content ⇒ a ``status='link_only'`` row.
"""
from __future__ import annotations

import asyncio
import logging
import uuid
from typing import Any
from urllib.parse import quote

from fastapi import HTTPException

from .config import settings

logger = logging.getLogger("agentos.api.kb")

#: Task queue the default worker serves (same constant the run dispatch uses).
TASK_QUEUE = "agentos-default"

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
    """Activity payload (dates as ISO strings — Temporal JSON). Every upload door builds
    it here, so the lifecycle upload rules (spec kb-doc-faq-lifecycle) run here too."""
    validate_lifecycle_upload(tenant_id, job_id, effective_from, effective_to,
                              supersedes_id)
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


def validate_lifecycle_upload(tenant_id: str, job_id: str | None, effective_from: Any,
                              effective_to: Any, supersedes_id: int | None) -> None:
    """BR-07 dates + BR-09 replacement target; a refusal also closes the already-recorded
    ingest job as ``failed`` (no "đang xử lý" row for a file never sent)."""
    from services.runtime.knowledge import doc_lifecycle, replacement
    from services.runtime.knowledge.doc_lifecycle_actions import validate_dates

    from ._kb_db import kb_connection

    with kb_connection() as conn:
        try:
            validate_dates(effective_from, effective_to, today=doc_lifecycle.db_today(conn))
            if supersedes_id:
                replacement.validate_target(conn, tenant_id, int(supersedes_id))
            return
        except ValueError as exc:
            error = HTTPException(422, {"error": "VALIDATION_ERROR", "detail": str(exc),
                                        "message_vi": str(exc)})
        except doc_lifecycle.InvalidTransition as exc:
            error = HTTPException(409, {"error": exc.code, "detail": str(exc),
                                        "message_vi": str(exc)})
        if job_id:
            with conn.cursor() as cur:
                cur.execute("UPDATE kb_ingest_job SET status = 'failed', error_code = %s, "
                            "updated_at = NOW() WHERE id = %s AND tenant_id = %s",
                            (str(error.detail["error"])[:64], job_id, tenant_id))
            conn.commit()
    raise error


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
            # The exception text stays in the log above: it can name internal hosts.
            "detail": "Không gửi được việc nạp tài liệu — vui lòng thử lại sau.",
        })


#: ``mode`` of a link-created document (R-17). ``auto`` tries to fetch the content
#: and falls back to a link when it cannot; ``link_only`` never fetches — the
#: explicit choice for a QMS behind SSO (OQ-1's safe default).
LINK_MODES = ("auto", "link_only")

#: Machine reasons a link ended up as metadata-only. Stored in the existing
#: ``kb_document.error_code`` (no new column) and surfaced to the admin, so "chỉ có
#: liên kết, chưa có nội dung để trả lời" always says WHY.
LINK_REASON_CHOSEN = "link_only_requested"
LINK_REASON_UNREACHABLE = "link_fetch_unreachable"
LINK_REASON_AUTH = "link_fetch_auth_required"
LINK_REASON_REDIRECT = "link_fetch_redirected"
LINK_REASON_OVERSIZE = "link_fetch_oversize"
LINK_REASON_NOT_DOCUMENT = "link_fetch_not_a_document"

#: Vietnamese explanation per reason (the admin screen shows this verbatim).
LINK_REASON_TEXT = {
    LINK_REASON_CHOSEN: "chỉ lưu liên kết theo yêu cầu — chưa có nội dung để trả lời",
    LINK_REASON_UNREACHABLE: "không lấy được nội dung từ liên kết — chỉ lưu liên kết",
    LINK_REASON_AUTH: "liên kết yêu cầu đăng nhập — chỉ lưu liên kết",
    LINK_REASON_REDIRECT: ("liên kết chuyển hướng (thường là trang đăng nhập) — chỉ "
                           "lưu liên kết, không nạp trang chuyển hướng"),
    LINK_REASON_OVERSIZE: "tệp ở liên kết quá lớn — chỉ lưu liên kết",
    LINK_REASON_NOT_DOCUMENT: ("nội dung ở liên kết không phải văn bản đọc được — "
                               "chỉ lưu liên kết"),
}


class LinkNotIngestible(Exception):
    """The link was reached but its content cannot become a KB document.

    Carries the machine ``reason`` so the caller writes the link-only row with an
    honest cause instead of a generic failure.
    """

    def __init__(self, reason: str, detail: str = "") -> None:
        super().__init__(detail or LINK_REASON_TEXT.get(reason, reason))
        self.reason = reason


def validate_link_url(raw_url: str | None) -> str:
    """``http``/``https`` URL, or 422 — the SAME rule as the metadata surface.

    Reuses ``_kb_db._EXTERNAL_URL_RE`` (the API-side restatement of the
    ``kb_document_external_url_chk`` CHECK) rather than a second pattern: one rule
    decides what may land in ``external_url``, whether it arrives through
    ``PATCH /kb/documents/{id}`` or through this endpoint, so a ``javascript:`` URL
    can never reach the clickable-link renderer from either door.
    """
    from ._kb_db import _EXTERNAL_URL_RE

    url = (raw_url or "").strip()
    if not url or not _EXTERNAL_URL_RE.match(url) or any(c <= " " for c in url):
        raise HTTPException(422, {
            "error": "VALIDATION_ERROR",
            "fields": {"url": "liên kết phải bắt đầu bằng http:// hoặc https:// "
                              "và không chứa khoảng trắng"},
        })
    return url


def link_title(url: str) -> str:
    """A human default title from the URL (last path segment, else the host)."""
    from urllib.parse import unquote, urlparse

    parsed = urlparse(url)
    tail = unquote(parsed.path.rstrip("/").rsplit("/", 1)[-1] or "")
    stem = tail.rsplit(".", 1)[0].replace("_", " ").replace("-", " ").strip()
    return (stem or parsed.netloc or url)[:500]


def link_filename(url: str, *, content_type: str | None, prefix: bytes) -> str:
    """The object-key filename for fetched link bytes, or raise LinkNotIngestible.

    Classification order is the documented one (đuôi → content-type → sniff) through
    the shared ``classify_content``; the extension is then forced into the SAME
    allowlist the multipart upload uses (:func:`allowed_extensions`), because a URL
    often has no extension at all ("/qms/doc?id=15") while the server's
    ``Content-Type`` knows exactly what it served.
    """
    from urllib.parse import unquote, urlparse

    from services.runtime.content_formats import classify_content

    raw_name = unquote(urlparse(url).path.rsplit("/", 1)[-1] or "")
    allowed = allowed_extensions()
    suffix = f".{raw_name.rsplit('.', 1)[-1].lower()}" if "." in raw_name else ""
    if suffix not in allowed:
        # ``classify_content`` RAISES on a content type nothing can materialise (an
        # image, an archive), which for a link is not an error but the answer: there
        # is nothing to ingest, so branch (b) takes over with an honest reason.
        try:
            descriptor = classify_content(raw_name, content_type, prefix)
        except Exception as exc:  # noqa: BLE001 — any classification failure ⇒ (b)
            raise LinkNotIngestible(
                LINK_REASON_NOT_DOCUMENT,
                f"liên kết trả về nội dung KB chưa đọc được ({exc})") from exc
        suffix = next((ext for ext in descriptor.extensions if ext in allowed), "")
        if not suffix:
            raise LinkNotIngestible(
                LINK_REASON_NOT_DOCUMENT,
                f"liên kết trả về định dạng {descriptor.id!r} — KB chưa đọc được")
    stem = (raw_name.rsplit(".", 1)[0] if "." in raw_name else raw_name) or "tai-lieu"
    return validate_filename(f"{stem[:80]}{suffix}")


async def fetch_link_document(url: str) -> tuple[bytes, str | None]:
    """``(body, content_type)`` for ``url`` — ALWAYS through the shared HTTP gateway.

    ``tools.http_gateway.fetch`` is the only outbound door (rules.md §13.1 canonical
    path): it re-pins every hop against the SSRF guard, bounds the body by bytes and
    makes the redirect policy explicit. A private/loopback/link-local address raises
    ``ApiFetchError(reason='ssrf')`` HERE, before any byte is read — writing an
    ``httpx`` call in this module instead would quietly drop all three guarantees.

    ``redirect='reject'`` on purpose: a QMS behind SSO answers a 302 to a login page,
    and FOLLOWING it would ingest that login page's HTML as policy text — a
    silent-wrong far worse than "chưa lấy được nội dung". The rejected redirect is
    exactly the signal that branch (b) is the right answer. An operator who really
    does front an on-prem QMS on a private address allowlists its host through the
    existing ``AGENTOS_KB_CONNECTOR_TRUSTED_HOSTS`` (fail-closed: empty by default).
    """
    import httpx

    from services.runtime.tools.http_gateway import HttpFetchPolicy, fetch

    from .config_flags_extra import kb_connector_doc_max_bytes, kb_connector_trusted_hosts

    timeout = max(1, int(settings.doc_fetch_timeout_seconds))
    async with httpx.AsyncClient(timeout=timeout, follow_redirects=False) as client:
        result = await fetch(
            client, "GET", url, cap=kb_connector_doc_max_bytes(),
            policy=HttpFetchPolicy(redirect="reject",
                                   trusted_hosts=kb_connector_trusted_hosts()),
        )
    if result.status_code in (401, 403):
        raise LinkNotIngestible(LINK_REASON_AUTH,
                               f"liên kết trả về HTTP {result.status_code}")
    if result.status_code >= 400:
        raise LinkNotIngestible(LINK_REASON_UNREACHABLE,
                               f"liên kết trả về HTTP {result.status_code}")
    if not result.body:
        raise LinkNotIngestible(LINK_REASON_UNREACHABLE, "liên kết trả về nội dung rỗng")
    return result.body, result.content_type


def fetch_failure(exc: Exception) -> LinkNotIngestible:
    """Map a gateway failure onto an honest link-only reason (no message sniffing).

    The gateway tags every refusal with ``reason`` at the raise site, so the mapping
    reads that tag — never the message text. ``reason='ssrf'`` is deliberately NOT
    here: an address the SSRF guard refused must surface as a REFUSAL, not become a
    stored document (the caller re-raises it).
    """
    reason = {
        "redirect": LINK_REASON_REDIRECT,
        "oversize": LINK_REASON_OVERSIZE,
    }.get(str(getattr(exc, "reason", "") or ""), LINK_REASON_UNREACHABLE)
    return LinkNotIngestible(reason, str(exc))


#: ``Content-Disposition`` values the presigner accepts. ``inline`` is the DEFAULT
#: everywhere (spec ``kb-feedback-wave`` R-4/R-5, AD-1: an employee reads a policy in
#: the browser; taking a copy away is a separate, flagged permission).
DISPOSITIONS = ("inline", "attachment")


def _content_disposition(disposition: str, filename: str | None) -> str:
    """``Content-Disposition`` header value — RFC 6266, injection-safe.

    The value is echoed by the object store into a response header, so the name is
    never interpolated raw: the ``filename`` token is the ASCII-sanitised basename
    (``safe_filename`` keeps only ``[A-Za-z0-9._-]``, so it cannot carry a quote, a
    separator or CR/LF) and the UTF-8 form is percent-encoded, which keeps the
    original Vietnamese wording for modern browsers without letting any byte of a
    document title reach the header unescaped.
    """
    from services.runtime.knowledge.object_keys import safe_filename

    if disposition not in DISPOSITIONS:
        raise ValueError(f"disposition must be one of {list(DISPOSITIONS)}")
    name = (filename or "").strip()
    if not name:
        return disposition
    ascii_name = safe_filename(name, fallback="document")
    return (f"{disposition}; filename=\"{ascii_name}\"; "
            f"filename*=UTF-8''{quote(name, safe='')}")


def presign_source_url(
    object_key: str, *, disposition: str = "inline",
    content_type: str | None = None, filename: str | None = None,
) -> str:
    """Short-lived presigned GET for a document original (citation link, R-01).

    The caller MUST have already proved tenant + audience access: a presigned URL
    is a bearer capability, so handing one out is the authorisation decision.

    ``disposition`` picks what the browser does with the bytes (R-5): ``inline``
    renders the document in a tab, ``attachment`` saves it. Both are response-header
    OVERRIDES signed into the URL, so the stored object needs no copy per mode and a
    view link cannot be edited into a download link — the signature covers the
    override, so changing it invalidates the URL.

    ``content_type`` is passed through as ``ResponseContentType`` because an inline
    view depends on it: MinIO serves an object whose stored content-type is missing
    or ``application/octet-stream`` as a download no matter what the disposition
    says, which is precisely the "phải tải văn bản mới xem được" complaint (#1).
    """
    from services.infra.s3_client import get_s3_presign_client

    params: dict[str, Any] = {"Bucket": settings.s3_bucket, "Key": object_key,
                              "ResponseContentDisposition":
                                  _content_disposition(disposition, filename)}
    if (content_type or "").strip():
        params["ResponseContentType"] = content_type.strip()
    try:
        return get_s3_presign_client().generate_presigned_url(
            "get_object", Params=params, ExpiresIn=SOURCE_URL_TTL_SECONDS,
        )
    except Exception as exc:  # noqa: BLE001 — presign is the whole endpoint; fail loud
        logger.error("kb source presign failed for %s: %s", object_key, exc)
        raise HTTPException(502, {
            "error": "OBJECT_STORE_UNAVAILABLE",
            "detail": "Không tạo được liên kết tải tệp gốc.",
        })


__all__ = [
    "DISPOSITIONS", "FALLBACK_MAX_BYTES", "LINK_MODES", "LINK_REASON_AUTH",
    "LINK_REASON_CHOSEN", "LINK_REASON_NOT_DOCUMENT", "LINK_REASON_OVERSIZE",
    "LINK_REASON_REDIRECT", "LINK_REASON_TEXT", "LINK_REASON_UNREACHABLE",
    "LinkNotIngestible", "SOURCE_URL_TTL_SECONDS", "TASK_QUEUE",
    "allowed_extensions", "build_object_key", "fetch_failure",
    "fetch_link_document", "ingest_payload", "link_filename", "link_title",
    "new_job_id", "presign_source_url", "start_ingest_workflow", "store_object",
    "validate_filename", "validate_lifecycle_upload", "validate_link_url", "validate_size",
]
