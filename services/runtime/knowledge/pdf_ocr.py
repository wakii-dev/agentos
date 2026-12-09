"""Scanned PDF pages → Markdown through the vision tier (spec kb-ocr-scanned-pdf T-3).

A scanned policy ("ảnh chụp") has no text layer, so ingest refuses it with
``scanned_pdf``. This module is the ONE way that refusal can be turned into text:

    PyMuPDF renders page N → JPEG  →  the page image is written under the
    document's OWN tenant prefix ``kb/<tenant>/<hash>/ocr/page-NNNN.jpg``  →  a
    short-lived presigned GET url is handed to ``LLMService.complete(
    feature="kb.ocr", model_tier="vision", images=[url])``  →  the per-page
    Markdown is joined IN PAGE ORDER with the ``<!-- page: N -->`` marker the
    splitter already understands.

The unit is a PAGE, not a document (spec kb-harness-hardening R-3): the caller
passes ``pages`` (no usable text layer) + ``keep_text`` (the text layer of the
others) and the merge interleaves both. ``pages=None`` = every page, the
fully-scanned document this module was written for; the per-page observation the
caller's gate runs on comes from ``source_parse`` through the shared
:func:`open_pdf`.

Deliberately NOT here (reuse, never a second path — rules §13.1): no second LLM
client (the gateway is the only door, so every call is audited + costed +
breaker-guarded, R-2); no second image delivery (``ai/image_fetch.py`` keeps the
SSRF guard and the byte cap; this module only asks it whether the url it minted
can be delivered); no second object-store client (``services.infra.s3_client``
is the shared gateway, keys built + validated by ``knowledge.object_keys``).

Reliability comes from the HARNESS, not from a better prompt (rules §0): OCR text
is NOT trusted on arrival. The caller gates it on a deterministic character
threshold (R-6) and the document is parked for human review before it can answer
anything (R-7). A measured OCR error ("người được tay tuyển dụng dùng nghiên cần
xem xét", 2026-10-14) is exactly why.

Failure contract — loud, never partial. :class:`OcrPageCapExceeded` when more
pages than the cap must be OCR'd (R-5, before any model call).
:class:`OcrUnavailable` for the WHOLE document — so the caller keeps its
``scanned_pdf`` refusal rather than ingest a document with a hole — when PyMuPDF
is missing, the PDF is unreadable/encrypted, the object store or the model fails,
or **the page image cannot be delivered to the model** (host outside the image
allowlist / not https / over the image byte cap): the gateway would have dropped
the image and the model would have invented the page from the prompt (TD-0451).
"""
from __future__ import annotations

import hashlib
import logging
import time
from dataclasses import dataclass
from typing import Any

from .metrics_extra import (  # declared once (T-3); imported, never redeclared
    OCR_DOCUMENT_SECONDS,
    OCR_FAILURES,
    OCR_PAGES,  # noqa: F401 — re-exported: the shared series (test_kb_v2_port_ingest_wiring)
    OCR_SANITIZED,  # noqa: F401 — re-exported, as above
    OCR_STAGE_SECONDS,
    OCR_TOKENS,  # noqa: F401 — re-exported, as above
)
from .object_keys import KB_PREFIX, ObjectKeyError, safe_filename, validate_kb_object_key
# The page call lives in ``ocr_page`` (spec ocr-core-quality T-3); its names stay
# importable from here so every ``pdf_ocr.X`` caller and test keeps working.
from .ocr_page import (
    OCR_FEATURE,
    OCR_MAX_TOKENS_PER_PAGE,
    OCR_PAGE_TIMEOUT_S,
    SYSTEM_PROMPT,
    OcrUnavailable,
    _complete_page,  # noqa: F401 — re-exported
    _ocr_page,  # noqa: F401 — re-exported (tests call pdf_ocr._ocr_page)
    data_uri,
    pixel_size,  # noqa: F401 — re-exported
    read_page_image,
    sanitize_ocr_markdown,
)

logger = logging.getLogger("agentos.knowledge.pdf_ocr")

#: Length of the content-hash segment in the object key (collision-safe for a
#: per-tenant document set, short enough to stay readable in a bucket listing).
OCR_HASH_LEN = 32
#: What :func:`ocr_image_to_markdown` sends as is (``_ref_document.normalize_image`` output:
#: PNG or JPEG bytes; a WEBP arrives already re-saved as PNG).
_IMAGE_MEDIA = frozenset({"image/png", "image/jpeg"})


class OcrPageCapExceeded(Exception):
    """The document has more pages than ``AGENTOS_KB_OCR_MAX_PAGES`` (R-5)."""

    def __init__(self, page_count: int, cap: int) -> None:
        self.page_count = page_count
        self.cap = cap
        super().__init__(f"{page_count} trang vượt cap OCR {cap} trang")


@dataclass(frozen=True)
class OcrResult:
    """What OCR produced for one document (the caller's quality-gate input)."""

    markdown: str
    page_count: int
    #: Pages that returned at least one character (``<= ocr_page_count``).
    pages_with_text: int
    #: Characters of OCR TEXT only — page markers and the kept text layer of pages
    #: that were NOT OCR'd are excluded, so the R-6 threshold is satisfied neither
    #: by markup this module added nor by text the model never read.
    characters: int
    tokens: int
    elapsed_s: float
    #: Pages actually sent to the model (``== page_count`` for a full scan, fewer
    #: when only some pages lacked text, R-3) — the per-page gate's divisor.
    ocr_page_count: int = 0


# ── Object store (the shared gateway — no second client) ─────────────────────


def _s3_client():
    """The shared, metered S3 client (write path)."""
    from services.infra.s3_client import get_s3_client

    return get_s3_client()


def page_object_key(tenant_id: str, content_hash: str, page_no: int) -> str:
    """``kb/<tenant>/<hash>/ocr/page-NNNN.jpg`` — validated, tenant-scoped (R-4).

    Built from the same primitives as the upload path (``object_keys``) and run
    through ``validate_kb_object_key`` so a malformed tenant/hash fails closed
    here instead of writing outside the document's own prefix.
    """
    if not tenant_id:
        raise ObjectKeyError("Thiếu tenant khi tạo khoá ảnh trang OCR (fail-closed).")
    tenant = safe_filename(tenant_id, fallback="")
    digest = safe_filename(content_hash, fallback="")
    if tenant != tenant_id or not digest:
        raise ObjectKeyError(f"Tenant/hash không hợp lệ cho khoá ảnh OCR: {tenant_id!r}")
    key = f"{KB_PREFIX}/{tenant}/{digest}/ocr/page-{int(page_no):04d}.jpg"
    return validate_kb_object_key(key, tenant_id)


def _store_page_image(key: str, data: bytes, *, media_type: str = "image/jpeg") -> str:
    """Write the page image (provenance) and return the image FOR THE MODEL as a
    ``data:<media_type>;base64`` URI built from the very bytes just stored (a rendered
    JPEG page, or an image attachment's own PNG / JPEG bytes, R-3).

    Why not a presigned url (#1120): signed against the EXTERNAL endpoint, it made the
    VL server (or, inline mode, the worker) fetch the page back through the public
    object-store host — a backend→backend call over the Internet that breaks as soon as
    that host sits behind an access gate. The server already holds the bytes.

    FAIL LOUD (unlike the best-effort ``activities/_s3.upload_to_s3``): a page whose
    image could not be stored is a page without provenance."""
    from services.api.config import get_s3_bucket

    bucket = get_s3_bucket()
    started = time.perf_counter()
    try:
        _s3_client().put_object(Bucket=bucket, Key=key, Body=data, ContentType=media_type)
        url = data_uri(media_type, data)
    except Exception as exc:  # noqa: BLE001 — one reason, re-raised as our own type
        OCR_FAILURES.labels(reason="store_failed").inc()
        raise OcrUnavailable(
            f"Không ghi được ảnh trang OCR {key}: {type(exc).__name__}: {exc}",
            reason="store_failed",
        ) from exc
    finally:
        OCR_STAGE_SECONDS.labels(stage="store").observe(time.perf_counter() - started)
    if not url:
        OCR_FAILURES.labels(reason="store_failed").inc()
        raise OcrUnavailable(f"Không dựng được ảnh trang OCR cho model {key}.",
                             reason="store_failed")
    return str(url)


# ── Rendering ────────────────────────────────────────────────────────────────


def open_pdf(content: bytes, filename: str) -> Any:
    """Open ``content`` as a PDF with PyMuPDF — the ONE door for this repo's
    page-level PDF work (render here, per-page inspection in ``source_parse``).

    Lazy import: the Temporal workflow sandbox must stay able to import this module.
    A missing library, a malformed file or a password-protected one raises
    :class:`OcrUnavailable`, never a bare PyMuPDF error."""
    try:
        import pymupdf
    except ImportError as exc:  # pragma: no cover — pymupdf is a pinned dependency
        OCR_FAILURES.labels(reason="pymupdf_missing").inc()
        raise OcrUnavailable("Thiếu thư viện render PDF (pymupdf).",
                             reason="pymupdf_missing") from exc
    try:
        doc = pymupdf.open(stream=content, filetype="pdf")
    except Exception as exc:  # noqa: BLE001 — any malformed input lands here
        OCR_FAILURES.labels(reason="open_failed").inc()
        raise OcrUnavailable(
            f"Không mở được tệp PDF {filename or 'không rõ tên'} để OCR: "
            f"{type(exc).__name__}: {exc}",
            reason="open_failed",
        ) from exc
    if getattr(doc, "needs_pass", False) or getattr(doc, "is_encrypted", False):
        doc.close()
        OCR_FAILURES.labels(reason="open_failed").inc()
        raise OcrUnavailable(
            f"Tệp PDF {filename or 'không rõ tên'} được bảo vệ bằng mật khẩu — "
            "không OCR được.",
            reason="open_failed",
        )
    return doc


def _render_page_jpeg(doc: Any, index: int, *, dpi: int, quality: int) -> bytes:
    """Page ``index`` (0-based) → JPEG bytes at ``dpi`` / ``quality``."""
    started = time.perf_counter()
    try:
        pixmap = doc.load_page(index).get_pixmap(dpi=dpi)
        return bytes(pixmap.tobytes("jpeg", jpg_quality=quality))
    except Exception as exc:  # noqa: BLE001 — a page we cannot raster fails the doc
        OCR_FAILURES.labels(reason="open_failed").inc()
        raise OcrUnavailable(
            f"Không render được trang {index + 1} để OCR: {type(exc).__name__}: {exc}",
            reason="open_failed",
        ) from exc
    finally:
        OCR_STAGE_SECONDS.labels(stage="render").observe(time.perf_counter() - started)


# ── Entry point ──────────────────────────────────────────────────────────────


def ocr_pdf_to_markdown(
    content: bytes, *, filename: str, tenant_id: str, page_count: int | None = None,
    pages: tuple[int, ...] | None = None, keep_text: dict[int, str] | None = None,
    service: Any = None, page_key: Any = None,
) -> OcrResult:
    """OCR the pages of a PDF that have no usable text layer into one Markdown document.

    ``pages`` (1-based, page order) selects what to OCR; ``None`` = every page, the
    fully-scanned document. ``keep_text`` carries the text layer of the pages NOT in
    ``pages`` (R-3): they are merged in page order under the same
    ``<!-- page: N -->`` markers, so a scan bound into a text document costs one
    model call instead of making the whole document unreadable.

    ``page_count`` is how many pages the caller intends to OCR: it lets the page cap
    (R-5) refuse the document BEFORE PyMuPDF opens it and before any model call. The
    authoritative count — ``len(pages)``, or PyMuPDF's own count when ``pages`` is
    ``None`` — is re-checked against the cap once the document is open. ``service``
    injects the gateway (tests pass a double); the default is the real
    :class:`~services.runtime.ai.llm_service.LLMService` — no other client exists.
    ``page_key(digest, page_no) -> key`` places the page images outside the KB prefix
    (a workflow attachment: ``workflow_ocr.page_key``, factory S2b); default = KB.
    """
    from ..kb_settings_store import effective  # DB override → env seed (R-23)

    cap = int(effective("kb.ocr.max_pages"))
    if page_count is not None and int(page_count) > cap:
        OCR_FAILURES.labels(reason="page_cap").inc()
        raise OcrPageCapExceeded(int(page_count), cap)

    digest = hashlib.sha256(content).hexdigest()[:OCR_HASH_LEN]
    dpi, quality = int(effective("kb.ocr.dpi")), int(effective("kb.ocr.jpeg_quality"))
    started = time.perf_counter()
    doc = open_pdf(content, filename)
    try:
        total = int(getattr(doc, "page_count", 0) or 0)
        if total <= 0:
            OCR_FAILURES.labels(reason="open_failed").inc()
            raise OcrUnavailable(
                f"Tệp PDF {filename or 'không rõ tên'} không có trang nào để OCR.",
                reason="open_failed")
        targets = tuple(pages) if pages is not None else tuple(range(1, total + 1))
        if len(targets) > cap:
            OCR_FAILURES.labels(reason="page_cap").inc()
            raise OcrPageCapExceeded(len(targets), cap)

        if service is None:
            from services.runtime.ai.llm_service import LLMService

            service = LLMService()

        blocks: list[str] = []
        chars = tokens = with_text = 0
        for page_no in range(1, total + 1):
            # The marker is what the splitter turns into kb_chunk.page_from, so it is
            # emitted for EVERY page — including a blank one, which keeps the page
            # numbering of the merged document aligned with the original PDF.
            blocks.append(f"<!-- page: {page_no} -->")
            if page_no not in targets:
                kept = (keep_text or {}).get(page_no) or ""
                if kept:
                    blocks.append(kept)
                continue
            image = _render_page_jpeg(doc, page_no - 1, dpi=dpi, quality=quality)
            key = (page_key(digest, page_no) if page_key is not None
                   else page_object_key(tenant_id, digest, page_no))
            url = _store_page_image(key, image)
            text, page_tokens = read_page_image(service, image, "image/jpeg", url,
                                                page_no=page_no, total=total,
                                                tenant_id=tenant_id)
            tokens += page_tokens
            if text:
                blocks.append(text)
                chars += len(text)
                with_text += 1
    finally:
        doc.close()

    return _finish(blocks, filename=filename, tenant_id=tenant_id, digest=digest,
                   total=total, sent=len(targets), with_text=with_text, chars=chars,
                   tokens=tokens, started=started, settings=f"dpi={dpi} q={quality}")


def _finish(blocks: list[str], *, filename: str, tenant_id: str, digest: str, total: int,
            sent: int, with_text: int, chars: int, tokens: int, started: float,
            settings: str) -> OcrResult:
    """Observe + log one OCR'd document and build its :class:`OcrResult` (PDF and image)."""
    elapsed = time.perf_counter() - started
    OCR_DOCUMENT_SECONDS.observe(elapsed)
    if not chars:
        # Not an exception: the caller's quality gate (R-6) is the single place that
        # decides "not good enough". The document itself is now the likeliest cause —
        # an undeliverable page image fails loud above.
        OCR_FAILURES.labels(reason="no_text").inc()
        logger.warning(
            "kb ocr produced NO text for %s (%d/%d pages sent, tenant=%s, hash=%s) — "
            "check that the vision tier really is a VL model",
            filename or "?", sent, total, tenant_id, digest)
    else:
        logger.info(
            "kb ocr %s: %d/%d OCR'd pages with text (%d total), %d chars, %d tokens, "
            "%.1fs (%s tenant=%s)", filename or "?", with_text, sent, total, chars, tokens,
            elapsed, settings, tenant_id)
    return OcrResult(
        markdown="\n\n".join(blocks).strip(), page_count=total, pages_with_text=with_text,
        characters=chars, tokens=tokens, elapsed_s=elapsed, ocr_page_count=sent,
    )


def ocr_image_to_markdown(
    image: bytes, *, media_type: str, filename: str, tenant_id: str, service: Any = None,
    page_key: Any = None,
) -> OcrResult:
    """OCR ONE image straight from its own bytes — no PDF wrapper, no render (R-3).

    ``image`` is what ``_ref_document.normalize_image`` returned (type read from the
    bytes; a WEBP already re-saved as PNG) and ``media_type`` its byte type
    (``image/png`` | ``image/jpeg``). The bytes are stored as the page image (provenance,
    ``page_key(digest, 1)``; default = KB key) and the model receives exactly them as a
    data URI, through the same page-image read as a PDF page (:func:`read_page_image`:
    a dense landscape image as a grid of tiles when ``kb.ocr.tile_layout`` says so, R-10;
    each read via ``_ocr_page``: deliverability check, vision budget, sanitiser,
    degenerate guard), framed as an ``image`` (a screenshot or a photo, #2896), not as a
    document page. The result has the
    shape of a one-page :func:`ocr_pdf_to_markdown` (``<!-- page: 1 -->``)."""
    if media_type not in _IMAGE_MEDIA:
        raise ValueError(f"ocr_image_to_markdown: media_type must be one of "
                         f"{sorted(_IMAGE_MEDIA)}, got {media_type!r}")
    digest = hashlib.sha256(image).hexdigest()[:OCR_HASH_LEN]
    started = time.perf_counter()
    if service is None:
        from services.runtime.ai.llm_service import LLMService

        service = LLMService()
    key = page_key(digest, 1) if page_key is not None else page_object_key(tenant_id, digest, 1)
    url = _store_page_image(key, image, media_type=media_type)
    text, tokens = read_page_image(service, image, media_type, url, page_no=1, total=1,
                                   tenant_id=tenant_id, source="image")
    return _finish(["<!-- page: 1 -->", text] if text else ["<!-- page: 1 -->"],
                   filename=filename, tenant_id=tenant_id, digest=digest, total=1,
                   sent=1, with_text=int(bool(text)), chars=len(text), tokens=tokens,
                   started=started, settings="image")


__all__ = [
    "OCR_FEATURE", "OCR_MAX_TOKENS_PER_PAGE", "OCR_PAGE_TIMEOUT_S", "OcrPageCapExceeded",
    "OcrResult", "OcrUnavailable", "SYSTEM_PROMPT", "ocr_image_to_markdown",
    "ocr_pdf_to_markdown", "open_pdf", "page_object_key", "sanitize_ocr_markdown",
]
