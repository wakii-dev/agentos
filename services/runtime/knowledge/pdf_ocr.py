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

import base64
import hashlib
import logging
import re
import time
from dataclasses import dataclass
from typing import Any

from .metrics_extra import (  # declared once (T-3); imported, never redeclared
    OCR_DOCUMENT_SECONDS,
    OCR_FAILURES,
    OCR_PAGES,
    OCR_SANITIZED,
    OCR_STAGE_SECONDS,
    OCR_TOKENS,
)
from .object_keys import KB_PREFIX, ObjectKeyError, safe_filename, validate_kb_object_key
from .ocr_degenerate import OCR_RETRY_HINT, resolve_degenerate

logger = logging.getLogger("agentos.knowledge.pdf_ocr")

#: Gateway feature id — the label every ``ai_invocations`` row + cost metric for
#: this path carries (R-10).
OCR_FEATURE = "kb.ocr"
#: Output ceiling for ONE page (R-5). The densest measured page produced 674
#: completion tokens, so 3000 leaves ~4x headroom while bounding a runaway page.
OCR_MAX_TOKENS_PER_PAGE = 3000
#: Read timeout for ONE page call (R-5). Measured 2.5–3.9 s/page; 120 s only
#: trips on a wedged endpoint, and the gateway's own retry sits inside it.
OCR_PAGE_TIMEOUT_S = 120.0
#: Length of the content-hash segment in the object key (collision-safe for a
#: per-tenant document set, short enough to stay readable in a bucket listing).
OCR_HASH_LEN = 32

SYSTEM_PROMPT = (
    "Bạn là công cụ OCR cho văn bản nội bộ tiếng Việt (quy định, quy trình, hợp đồng).\n"
    "Nhiệm vụ: đọc ảnh một TRANG tài liệu và ghi lại nguyên văn nội dung dưới dạng Markdown.\n"
    "Quy tắc bắt buộc:\n"
    "- Giữ NGUYÊN VĂN chữ, số, ngày, mã hiệu trên ảnh. Không diễn giải, không tóm tắt, "
    "không sửa chính tả, không bổ sung thông tin không có trên ảnh.\n"
    "- Giữ cấu trúc: tiêu đề (CHƯƠNG, Mục, Điều, Khoản) thành dòng riêng; danh sách "
    "thành gạch đầu dòng; bảng thành bảng Markdown đúng số cột.\n"
    "- Không thêm lời bình, không thêm tiêu đề 'Trang N', không mô tả ảnh.\n"
    "- Chữ không đọc được: ghi [không đọc được] tại đúng vị trí đó.\n"
    "- Trang trắng hoặc không có chữ: trả về chuỗi rỗng."
)




class OcrUnavailable(Exception):
    """OCR could not run (or could not finish) for this document.

    The caller keeps the pre-existing ``scanned_pdf`` refusal — a document is
    never ingested with a missing page."""

    def __init__(self, message: str, *, reason: str) -> None:
        self.reason = reason
        super().__init__(message)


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


def _store_page_image(key: str, data: bytes) -> str:
    """Write the page image (provenance) and return the image FOR THE MODEL as a
    ``data:image/jpeg;base64`` URI built from the very bytes just rendered.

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
        _s3_client().put_object(Bucket=bucket, Key=key, Body=data,
                                ContentType="image/jpeg")
        url = f"data:image/jpeg;base64,{base64.b64encode(data).decode('ascii')}"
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


# ── The model call (the gateway, one door) ───────────────────────────────────


def _ocr_page(service: Any, image_url: str, *, page_no: int, total: int,
              tenant_id: str, image_bytes: int | None = None) -> tuple[str, int]:
    """One page → ``(markdown, tokens)`` via the vision tier.

    The image is proven DELIVERABLE first (TD-0451): ``images=[url]`` is best-effort
    inside the gateway, so a url its SSRF guard refuses — or a render over
    ``AGENTOS_IMAGE_MAX_BYTES`` — was dropped there and the model answered from the
    prompt alone, fabricating a page nobody read (measured ``tokens_in=242``,
    ``tokens_out=3000``). Asking before calling makes that a loud failure with no
    model call for this page at all.

    Any other failure also raises :class:`OcrUnavailable`: the gateway already
    retried, so a hard failure here means this page has no text — and a document
    with a silently missing page is worse than a refused one."""
    from services.runtime.ai.image_fetch import can_deliver_image

    if not can_deliver_image(image_url, size_bytes=image_bytes):
        OCR_FAILURES.labels(reason="image_undelivered").inc()
        raise OcrUnavailable(
            f"Ảnh trang {page_no}/{total} không giao được cho model (URL không phải "
            "https, host ngoài AGENTOS_IMAGE_HOST_ALLOWLIST, hoặc ảnh vượt "
            f"AGENTOS_IMAGE_MAX_BYTES: {image_bytes} byte) ⇒ gateway sẽ bỏ ảnh và "
            "model sẽ 'đọc' trang bằng suy diễn.",
            reason="image_undelivered")
    text, tokens = _complete_page(service, image_url, page_no=page_no, total=total,
                                  tenant_id=tenant_id)

    def _retry() -> tuple[str, int] | None:
        try:
            return _complete_page(service, image_url, page_no=page_no, total=total,
                                  tenant_id=tenant_id, hint=OCR_RETRY_HINT)
        except OcrUnavailable as exc:  # the first read is still there to be cut
            logger.warning("kb ocr page %d/%d: degenerate-retry failed (%s)", page_no,
                           total, exc.reason)
            return None

    # R-8 (#2354): a looping read is retried ONCE, then cut — never kept whole.
    text, tokens = resolve_degenerate(text, tokens, _retry, page_no=page_no, total=total)
    OCR_PAGES.labels(outcome="ok" if text else "empty").inc()
    return text, tokens


def _complete_page(service: Any, image_url: str, *, page_no: int, total: int,
                   tenant_id: str, hint: str = "") -> tuple[str, int]:
    """ONE gateway call for one page → ``(sanitized markdown, tokens)``. ``hint`` extends
    the user prompt (the degenerate retry); every other parameter is identical."""
    started = time.perf_counter()
    try:
        resp = service.complete(
            feature=OCR_FEATURE,
            system_prompt=SYSTEM_PROMPT,
            user_prompt=(
                f"Đây là ảnh trang {page_no}/{total} của một văn bản nội bộ. "
                "Ghi lại nguyên văn nội dung trang này dưới dạng Markdown."
                + (f" {hint}" if hint else "")
            ),
            model_tier="vision",
            images=[image_url],
            temperature=0,
            max_tokens=OCR_MAX_TOKENS_PER_PAGE,
            cache_static=False,
            timeout=OCR_PAGE_TIMEOUT_S,
            metadata={"tenant_id": tenant_id, "dataset_kind": "synthetic",
                      "page_no": page_no},
        )
    except Exception as exc:  # noqa: BLE001 — re-raised as our own loud type
        OCR_FAILURES.labels(reason="model_failed").inc()
        raise OcrUnavailable(
            f"OCR trang {page_no}/{total} thất bại: {type(exc).__name__}: {exc}",
            reason="model_failed",
        ) from exc
    finally:
        OCR_STAGE_SECONDS.labels(stage="model").observe(time.perf_counter() - started)

    usage = getattr(resp, "usage", None) or {}
    tokens_in = int(usage.get("input_tokens") or 0)
    tokens_out = int(usage.get("output_tokens") or 0)
    if tokens_in:
        OCR_TOKENS.labels(direction="input").inc(tokens_in)
    if tokens_out:
        OCR_TOKENS.labels(direction="output").inc(tokens_out)
    if tokens_out >= OCR_MAX_TOKENS_PER_PAGE:
        # Measured 2026-10-15: 5/8 pages of a real scan stopped exactly at the cap
        # while the transcription itself was complete (trailing runaway, TD-0350
        # class). The page text is kept — the human OCR review (R-8) reads it — but
        # the event is counted and logged so a genuinely cut-off page is visible.
        OCR_SANITIZED.labels(kind="token_cap_hit").inc()
        logger.warning("kb ocr page %d/%d hit max_tokens=%d — review this page for "
                       "truncation", page_no, total, OCR_MAX_TOKENS_PER_PAGE)
    raw = (getattr(resp, "text", "") or "").replace("\r\n", "\n").replace("\r", "\n")
    text, dropped = sanitize_ocr_markdown(raw)
    if dropped:
        OCR_SANITIZED.labels(kind="fabricated_image").inc(dropped)
        logger.warning("kb ocr page %d/%d: dropped %d markdown image embed(s) the model "
                       "produced — a scan carries no image URLs", page_no, total, dropped)
    return text, tokens_in + tokens_out


# A markdown image embed ``![alt](target)``. A scanned page is pixels: it cannot
# carry an image URL, so ANY embed in OCR output is model-invented (measured
# 2026-10-15 on a real scan: a signature stamp came back as
# ``![con dấu](https://files.catbox.moe/…png)`` — a host that is not in the
# document). Kept as the bracketed alt text so the reader still sees "[con dấu]".
_MD_IMAGE = re.compile(r"!\[([^\]\n]*)\]\([^)\n]*\)")
# Runs of horizontal whitespace the model pads lines with (seen: 130 chars).
_WS_RUN = re.compile(r"[ \t]{4,}")


def sanitize_ocr_markdown(text: str) -> tuple[str, int]:
    """Deterministic clean-up of one OCR page → ``(text, image_embeds_dropped)``.

    Validation, not prompting: the model is told to transcribe only what is on the
    page, but that is a request, not a guarantee — so the two failure shapes seen on
    a real scan are removed here, where the rule holds for every model:

    * markdown image embeds are replaced by their alt text in brackets (a scan has
      no URLs to embed; a fabricated one would make the UI fetch a foreign host and
      put invented content behind a citation);
    * horizontal whitespace runs collapse to one space.

    Plain-text URLs are KEPT: real policy documents print them (e.g. an SSC portal
    address), and the human OCR review (R-8) is where a wrong one is caught.
    """
    dropped = 0

    def _alt(m: re.Match[str]) -> str:
        nonlocal dropped
        dropped += 1
        alt = m.group(1).strip()
        return f"[{alt}]" if alt else ""

    text = _MD_IMAGE.sub(_alt, text)
    text = _WS_RUN.sub(" ", text)
    return text.strip(), dropped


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
            text, page_tokens = _ocr_page(service, url, page_no=page_no, total=total,
                                          tenant_id=tenant_id, image_bytes=len(image))
            tokens += page_tokens
            if text:
                blocks.append(text)
                chars += len(text)
                with_text += 1
    finally:
        doc.close()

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
            filename or "?", len(targets), total, tenant_id, digest)
    else:
        logger.info(
            "kb ocr %s: %d/%d OCR'd pages with text (%d total), %d chars, %d tokens, "
            "%.1fs (dpi=%d q=%d tenant=%s)", filename or "?", with_text, len(targets),
            total, chars, tokens, elapsed, dpi, quality, tenant_id)
    return OcrResult(
        markdown="\n\n".join(blocks).strip(), page_count=total,
        pages_with_text=with_text, characters=chars, tokens=tokens, elapsed_s=elapsed,
        ocr_page_count=len(targets),
    )


__all__ = [
    "OCR_FEATURE", "OCR_MAX_TOKENS_PER_PAGE", "OCR_PAGE_TIMEOUT_S", "OcrPageCapExceeded",
    "OcrResult", "OcrUnavailable", "SYSTEM_PROMPT", "ocr_pdf_to_markdown",
    "open_pdf", "page_object_key", "sanitize_ocr_markdown",
]
