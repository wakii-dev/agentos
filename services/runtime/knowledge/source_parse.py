"""Uploaded-file → canonical Markdown for KB ingest (spec T-3; ADR-0047 §4, D-18).

This module adds **no parser**. It is a thin, pure adapter onto the canonical
document-ingestion Part A pipeline:

``content_formats.classify_content`` (extension → content-type → sniff) →
``document_content.materialize_document`` (pypdf / python-docx / trafilatura →
Markdown, with the per-format byte + page caps) → ``document_transport``.

PDFs get two extra, local steps on top of Part A: what does each PAGE's text layer
carry (R-3, :mod:`pdf_pages`) — which decides OCR only for a document that cannot
serve from its own text layer, and otherwise only RECORDS the pages it could not
read — and clean the text layer when it is used (R-9, ``pdf_text``).

Two deliberate adaptations, both documented rather than forked:

1. **``.txt`` / ``text/plain``** classify as the ``csv`` *table* descriptor in the
   shared registry (``.txt`` is a CSV extension there), which ``materialize_document``
   refuses. KB accepts plain text (R-01), so such a source is materialized with the
   ``markdown`` descriptor — the same canonical decode + byte cap, no new code path.
2. **No object-store round trip.** ``make_envelope`` spills a document larger than
   ``doc_inline_max_bytes`` to S3, but the ORIGINAL already lives in MinIO, so
   spilling the intermediate Markdown again would be a pointless round trip (and a
   hard S3 dependency in unit tests). A tiny in-memory capture store satisfies the
   envelope contract, and ``resolve_document`` reads the text back through the
   normal (checksum-verified) path.

Errors surface as :class:`SourceParseError` with a **Vietnamese** message and a
stable machine ``code`` — the API layer shows the message and stores the code in
``kb_document.error_code`` (R-01).
"""
from __future__ import annotations

import logging
from pathlib import PurePosixPath
from typing import Any, NamedTuple

from services.api.config import settings
from services.runtime.content_formats import FORMATS, classify_content
from services.runtime.document_content import DocumentHasNoText, materialize_document
from services.runtime.document_transport import resolve_document
from services.runtime.knowledge.figures_unread import (
    UnreadFigure,
    docx_figures_unread,
    note_figures_unread,
)
from services.runtime.knowledge.pdf_pages import (
    MIN_PDF_CHARS_PER_PAGE,
    PdfPage,
    figures_unread,
    image_pages_unread,
    inspect_pdf_pages,
    note_image_pages_unread,
    thin_text_pages,
)
from services.runtime.knowledge.pdf_text import clean_text_layer
from services.runtime.knowledge.structure import find_page_markers
from services.runtime.operation_errors import OperationError

logger = logging.getLogger("agentos.knowledge.source_parse")

# Formats KB accepts. Everything else (spreadsheets, zip, json, binary) is a data
# source, not a policy document — rejected fail-loud instead of silently ingested.
SUPPORTED_FORMATS = ("pdf", "docx", "markdown", "html", "excel", "pptx")
#: Spreadsheets are read as DOCUMENTS (policy grids, Q&A sheets) — .xlsx only;
#: legacy binary .xls has no maintained reader in our stack and is rejected.
SHEET_SUFFIXES = (".xlsx",)
#: Decks are read as DOCUMENTS (one section per slide) — .pptx only; legacy binary
#: .ppt has no pure-python reader (TD-0281).
SLIDE_SUFFIXES = (".pptx",)
#: Legacy binary Office formats we deliberately REFUSE, with the conversion each
#: one needs. There is no pure-python reader for either (python-docx handles only
#: OOXML .docx; antiword / LibreOffice are not in the image and adding a
#: subprocess converter to the ingest path is a separate decision), so refusing
#: with an actionable message beats a half-parsed policy. TD-0281.
LEGACY_OFFICE_SUFFIXES = {
    ".doc": ".docx",
    ".ppt": ".pptx",
    ".xls": ".xlsx",
}
# ``MIN_PDF_CHARS_PER_PAGE`` (imported above) is owned by :mod:`pdf_pages` — one
# threshold for the page rules, the whole-document gate and the post-OCR quality gate
# — and is re-exported from here because callers read it off the parse surface. A
# plain comment, not ``#:``: it documents no assignment in this module, and a ``#:``
# block would be attached by Sphinx to whatever is declared next.
PLAIN_TEXT_SUFFIXES = (".txt", ".text")
PLAIN_TEXT_MIMES = ("text/plain",)


class SourceParseError(Exception):
    """A KB source could not be converted to Markdown (user-facing, Vietnamese)."""

    def __init__(self, message: str, *, code: str) -> None:
        self.code = code
        super().__init__(message)


class ParsedSource(NamedTuple):
    """Canonical Markdown plus the provenance the ingestor records."""

    markdown: str
    format_id: str
    page_markers: tuple[int, ...]
    page_count: int
    #: How the Markdown was produced. ``None`` = the file's own text layer (every
    #: path that existed before OCR). ``"ocr"`` = at least one page was read by the
    #: vision tier (spec kb-ocr-scanned-pdf) — that text is NOT verified, so the
    #: ingestor parks the whole document for human review instead of publishing it
    #: (R-7). Defaulted so every existing construction site stays valid.
    provenance: str | None = None
    #: 1-based page numbers that draw an image and carry no readable text, on a PDF
    #: kept on the TEXT-LAYER path (R-3 correction). Not an error and not OCR work:
    #: the document stays in service with the status it has today, and these pages are
    #: recorded on ``kb_document.quality_flags`` + the ``pdf_pages`` counters; the
    #: document screen shows them as "Xử lý một phần" (``processing_warning``).
    #: Always ``()`` on the OCR branch — OCR read those pages.
    image_pages_unread: tuple[int, ...] = ()
    #: Figures (flowchart, diagram, screenshot) on pages / in a body that DO carry text,
    #: which the text layer does not read (#2780) — PDF text-layer branch and DOCX.
    #: Recorded like ``image_pages_unread``; ``()`` on the OCR branch.
    figures_unread: tuple[UnreadFigure, ...] = ()


class _InlineCapture:
    """In-memory stand-in for the object store used by ``make_envelope``.

    Implements only the ``put``/``get`` duck-type that ``document_transport``
    needs, so a large document round-trips through the canonical envelope code
    without touching S3.
    """

    def __init__(self) -> None:
        self._blobs: dict[str, bytes] = {}

    def put(self, key: str, body: bytes) -> None:
        self._blobs[key] = body

    def get(self, key: str) -> bytes:
        return self._blobs[key]


def _descriptor_for(filename: str, content_type: str | None, content: bytes) -> Any:
    """Resolve the Part A descriptor KB should use, or raise in Vietnamese."""
    suffix = PurePosixPath((filename or "").split("?", 1)[0]).suffix.lower()
    mime = (content_type or "").split(";", 1)[0].strip().lower()
    # Legacy binary Office formats FIRST: `.doc` classifies as nothing and `.xls`
    # as the excel descriptor, so without this the user got either a generic
    # "unsupported format" list or (for .xls) a message further down. One guard,
    # one actionable instruction per format (TD-0281).
    if suffix in LEGACY_OFFICE_SUFFIXES:
        modern = LEGACY_OFFICE_SUFFIXES[suffix]
        raise SourceParseError(
            f"Tệp {filename or 'không rõ tên'} là định dạng Office cũ ({suffix}). "
            f"Hãy mở bằng Word/PowerPoint/Excel và lưu lại thành {modern}, "
            "rồi tải lên lại.",
            code="unsupported_format",
        )
    try:
        descriptor = classify_content(
            filename, content_type=content_type,
            prefix=content[: settings.doc_sniff_prefix_bytes],
        )
    except OperationError as exc:
        if suffix in PLAIN_TEXT_SUFFIXES or mime in PLAIN_TEXT_MIMES:
            return _format("markdown")
        raise SourceParseError(
            f"Định dạng tệp không được hỗ trợ: {filename or 'không rõ tên'}. "
            "Chỉ nhận PDF, DOCX, XLSX, PPTX, HTML, Markdown (.md) hoặc "
            "văn bản thuần (.txt).",
            code="unsupported_format",
        ) from exc
    if descriptor.id in SUPPORTED_FORMATS:
        # No per-format suffix re-check here: the ONLY shapes KB must refuse inside
        # these descriptors are the legacy binaries (.xls → excel descriptor,
        # .ppt → pptx descriptor), and LEGACY_OFFICE_SUFFIXES already rejected them
        # above with the conversion to perform. A second check keyed on the suffix
        # also misfired on a correctly MIME-classified upload that carries NO
        # extension (it claimed "Excel cũ" for a real .xlsx body).
        return descriptor
    # `.txt` / text/plain land on the shared `csv` table descriptor — KB reads them
    # as plain text through the canonical markdown materializer (see module docstring).
    if suffix in PLAIN_TEXT_SUFFIXES or mime in PLAIN_TEXT_MIMES:
        return _format("markdown")
    raise SourceParseError(
        f"Tệp {filename or 'không rõ tên'} là dữ liệu dạng {descriptor.id}, "
        "không phải văn bản. Chỉ nhận PDF, DOCX, XLSX, PPTX, HTML, Markdown hoặc .txt.",
        code="unsupported_format",
    )


def _format(format_id: str) -> Any:
    return next(f for f in FORMATS if f.id == format_id)


def to_markdown(
    content: bytes, filename: str, content_type: str | None = None,
    *, tenant_id: str | None = None,
) -> ParsedSource:
    """Convert uploaded bytes to canonical Markdown via document-ingestion Part A.

    ``tenant_id`` is only consulted on the SCANNED-PDF branch: OCR writes one page
    image per page under the document's own ``kb/<tenant>/…`` prefix, so without a
    tenant that branch keeps its pre-existing refusal (fail-closed, R-4). Every
    other path ignores it and is unchanged.

    Raises :class:`SourceParseError` (Vietnamese message + ``code`` in
    ``unsupported_format`` | ``empty`` | ``oversize`` | ``parse_failed`` |
    ``scanned_pdf`` | ``scanned_pdf_too_long`` | ``broken_text``).
    """
    if not isinstance(content, (bytes, bytearray)):
        raise SourceParseError("Nội dung tệp phải là dữ liệu nhị phân.", code="parse_failed")
    content = bytes(content)
    if not content:
        raise SourceParseError("Tệp rỗng — không có nội dung để nạp.", code="empty")

    descriptor = _descriptor_for(filename, content_type, content)
    cap = descriptor.limits.max_bytes if descriptor.limits else settings.doc_limit_md_bytes
    if len(content) > cap:
        raise SourceParseError(
            f"Tệp {len(content)} byte vượt giới hạn {cap} byte cho định dạng "
            f"{descriptor.id}. Hãy tách thành nhiều tệp nhỏ hơn.",
            code="oversize",
        )

    if descriptor.id == "excel":
        return _sheet_source(content, filename)
    if descriptor.id == "pptx":
        return _slides_source(content, filename)

    capture = _InlineCapture()
    try:
        envelope = materialize_document(
            content, format_id=descriptor.id, filename=filename or f"document.{descriptor.id}",
            store=capture, run_id="kb", step_id="ingest",
        )
        markdown = resolve_document(envelope, capture)
    except DocumentHasNoText as exc:
        # A PDF whose text layer is EMPTY is the clearest scan there is, so it goes
        # to the OCR branch; the generic arm below used to refuse it as
        # ``parse_failed``, blaming the file and holding back exactly the documents
        # OCR exists for (TD-0450: 15 AF Long Châu files, 13 photos wrapped as
        # one-page PDFs). Another format with no text — or a PDF we cannot even
        # inspect — keeps the old refusal.
        pages = inspect_pdf_pages(content, filename) if descriptor.id == "pdf" else ()
        if not pages:
            raise SourceParseError(_unreadable(filename, descriptor.id, exc),
                                   code="parse_failed") from exc
        return _scanned_pdf_source(
            content, filename=filename, page_count=len(pages), text_chars=0,
            tenant_id=tenant_id, pages=pages,
            ocr_pages=thin_text_pages(pages),
        )
    except OperationError as exc:
        # Part A already distinguishes oversize/page-cap/no-text; the byte cap is
        # pre-checked above, so anything left is a genuine parse failure.
        raise SourceParseError(_unreadable(filename, descriptor.id, exc),
                               code="parse_failed") from exc

    markdown = markdown.replace("\r\n", "\n").replace("\r", "\n").strip()
    if not markdown:
        raise SourceParseError(
            f"Tệp {filename or 'không rõ tên'} không có nội dung văn bản đọc được.",
            code="parse_failed",
        )
    meta = envelope.get("metadata") or {}
    page_count = int(meta.get("pages") or 1)
    if descriptor.id == "pdf":
        return _pdf_source(content, markdown, filename=filename,
                           page_count=page_count, tenant_id=tenant_id)
    figures = docx_figures_unread(content) if descriptor.id == "docx" else ()
    note_figures_unread(filename, figures)
    return ParsedSource(markdown=markdown, format_id=descriptor.id,
                        page_markers=find_page_markers(markdown), page_count=page_count,
                        figures_unread=figures)


def _unreadable(filename: str, format_id: str, exc: Exception) -> str:
    """The one wording for "Part A could not turn this file into text"."""
    return f"Không đọc được nội dung tệp {filename or 'không rõ tên'} ({format_id}): {exc}"


def _pdf_source(content: bytes, markdown: str, *, filename: str, page_count: int,
                tenant_id: str | None) -> ParsedSource:
    """Route a PDF on what its text layer carries (R-3), then clean it (R-9).

    Exactly two branches, and the whole-document gate — the PRE-EXISTING signal,
    read off Part A's own extraction — decides which:

    (a) the document does NOT pass the gate (including the zero-character case
        handled in :func:`to_markdown`): it was never serviceable by its own text
        layer, so it goes to the OCR branch as it does today, per page.
    (b) the document PASSES the gate: it keeps the text-layer path and the status it
        has today, and the pages that draw an image without carrying text are
        RECORDED (:func:`~.pdf_pages.image_pages_unread`) instead of OCR'd.

    Branch (b) is the correction to the first version of R-3, which sent (b) to OCR
    too: measured on the kind corpus that would have taken 27 documents that are
    ``ready`` today out of service (whole document to ``ocr_review`` with OCR on,
    refused with it off) because screenshot-heavy user guides have both a real text
    layer and many picture pages. No silent loss — the page numbers are on the
    document — and no availability regression.

    Cleaning runs after the decision and cannot move it: the gate reads Part A's
    extraction, not the cleaned text.
    """
    pages = inspect_pdf_pages(content, filename)
    if len(markdown) < MIN_PDF_CHARS_PER_PAGE * page_count:
        # (a) Below the gate. `thin_text_pages` empty ⇒ OCR every page, which is what
        # this branch did before the per-page rule existed.
        return _scanned_pdf_source(
            content, filename=filename, page_count=page_count, text_chars=len(markdown),
            tenant_id=tenant_id, pages=pages,
            ocr_pages=thin_text_pages(pages) or tuple(page.number for page in pages),
        )
    unread = image_pages_unread(pages)
    note_image_pages_unread(filename, unread)
    figures = figures_unread(pages)
    note_figures_unread(filename, figures)
    markdown = _repaired_pdf_text(clean_text_layer(content, filename, markdown), filename)
    return ParsedSource(markdown=markdown, format_id="pdf",
                        page_markers=find_page_markers(markdown),
                        page_count=page_count, image_pages_unread=unread,
                        figures_unread=figures)


def _repaired_pdf_text(markdown: str, filename: str) -> str:
    """Rejoin syllables the PDF text layer split — or refuse text beyond repair (R-12).

    Applied HERE, to the text-layer PDF branch, because that is the single point
    every such document passes through (``knowledge/ingest`` splits and embeds what
    this returns), so no ingest path can store broken text by skipping a step.
    Scoped to PDFs on purpose: the split is an artefact of positioned text runs in
    a PDF producer, and ``.xlsx`` / ``.pptx`` / Markdown sources carry cell and
    author text that must stay byte-for-byte.

    Over :data:`~.text_repair.BROKEN_RATIO_MAX` the extraction is refused rather
    than half-mended: the leftover splits are the ones no deterministic rule can
    resolve (see ``text_repair``), so ingesting would make the document look
    searchable while retrieval misses its terms and the verifier cannot tie a claim
    to the passage. Same shape as the scanned-PDF refusal above — Vietnamese
    message, stable machine ``code``, terminal (``SourceParseError`` is in
    ``kb_ingest_workflow.INGEST_RETRY.non_retryable_error_types``).
    """
    from .text_repair import BROKEN_RATIO_MAX, repair_spacing

    result = repair_spacing(markdown)
    ratio = (result.joins / result.word_tokens) if result.word_tokens else 0.0
    if ratio > BROKEN_RATIO_MAX:
        raise SourceParseError(
            f"Tệp {filename or 'không rõ tên'} có chữ bị vỡ khoảng trắng ở "
            f"{ratio:.0%} số từ (ví dụ “th ức” thay vì “thức”), vượt ngưỡng "
            f"{BROKEN_RATIO_MAX:.0%}. Nạp vào thì tìm kiếm sẽ không thấy từ khoá và "
            "phần căn cứ sẽ không đối chiếu được. Hãy xuất lại PDF từ bản Word gốc "
            "(hoặc tải chính bản Word) rồi tải lên lại.",
            code="broken_text",
        )
    if result.joins:
        logger.info("kb text_repair %s: rejoined %d syllables (%.2f%% of %d tokens)",
                    filename or "?", result.joins, ratio * 100, result.word_tokens)
    return result.text


def _scanned_pdf_error(filename: str, *, chars: int, page_count: int,
                       after_ocr: bool = False) -> SourceParseError:
    """The user-facing refusal for a PDF with no usable text (code ``scanned_pdf``).

    ``after_ocr`` only changes the WORDING (OCR ran and still found nothing, so
    "tải bản có chữ" is still the action) — the machine code stays the same, so
    nothing downstream has to learn a new state for "scan we could not read".
    """
    how = ("đã thử đọc bằng OCR nhưng không ra chữ dùng được"
           if after_ocr else "ảnh chụp, gần như không có chữ")
    return SourceParseError(
        f"Tệp {filename or 'không rõ tên'} có vẻ là bản scan ({how}: "
        f"{chars} ký tự / {page_count} trang). Hãy tải bản PDF có chữ "
        "(xuất từ Word) hoặc bản Word gốc.",
        code="scanned_pdf",
    )


def _scanned_pdf_source(
    content: bytes, *, filename: str, page_count: int, text_chars: int,
    tenant_id: str | None, pages: tuple[PdfPage, ...] = (),
    ocr_pages: tuple[int, ...] = (),
) -> ParsedSource:
    """The ONE OCR branch: OCR ``ocr_pages``, or raise the existing refusal.

    ``ocr_pages`` (1-based) are the pages without a usable text layer and ``pages``
    the inspection they came from, so the text layer of every OTHER page is kept and
    handed to the merge (R-3). Raises :class:`SourceParseError` with code
    ``scanned_pdf`` (OCR off / impossible / text below the quality threshold) or
    ``scanned_pdf_too_long`` (more pages to OCR than ``AGENTOS_KB_OCR_MAX_PAGES``,
    R-5 — a partial OCR is never passed off as a complete document).
    """
    from ..kb_settings_store import effective  # DB override → env seed (R-23)

    if not effective("kb.ocr.enabled"):
        raise _scanned_pdf_error(filename, chars=text_chars, page_count=page_count)
    if not tenant_id:
        # Fail-closed: page images must land under the document's OWN tenant prefix
        # (R-4 / TD-0198). A caller that did not pass a tenant gets today's
        # behaviour rather than an object written outside any tenant.
        logger.warning(
            "kb ocr skipped for %s: caller passed no tenant_id (page images need the "
            "tenant prefix) — keeping the scanned_pdf refusal", filename or "?")
        raise _scanned_pdf_error(filename, chars=text_chars, page_count=page_count)

    from .pdf_ocr import OcrPageCapExceeded, OcrUnavailable, ocr_pdf_to_markdown

    targets = ocr_pages or None
    keep_text = {page.number: page.text for page in pages
                 if page.number not in ocr_pages and page.text}
    try:
        result = ocr_pdf_to_markdown(
            content, filename=filename, tenant_id=tenant_id,
            page_count=len(ocr_pages) or page_count, pages=targets,
            keep_text=keep_text)
    except OcrPageCapExceeded as exc:
        raise SourceParseError(
            f"Tệp {filename or 'không rõ tên'} có {exc.page_count} trang cần OCR, "
            f"vượt giới hạn {exc.cap} trang cho một lần OCR. Hãy tách tệp thành "
            "nhiều phần nhỏ hơn rồi tải lại.",
            code="scanned_pdf_too_long",
        ) from exc
    except OcrUnavailable as exc:
        logger.warning("kb ocr unavailable for %s (%s): %s", filename or "?",
                       exc.reason, exc)
        raise _scanned_pdf_error(
            filename, chars=text_chars, page_count=page_count) from exc

    # R-6 quality gate — the SAME threshold the text path uses, over the OCR'd pages
    # only (markers + kept text layer excluded). Below it the OCR is noise, and
    # ingesting noise makes a document look answerable while it is not.
    if result.characters < MIN_PDF_CHARS_PER_PAGE * result.ocr_page_count:
        logger.warning(
            "kb ocr below quality threshold for %s: %d chars / %d OCR'd pages "
            "(< %d/page)", filename or "?", result.characters, result.ocr_page_count,
            MIN_PDF_CHARS_PER_PAGE)
        raise _scanned_pdf_error(filename, chars=result.characters,
                                 page_count=result.ocr_page_count, after_ocr=True)
    return ParsedSource(
        markdown=result.markdown, format_id="pdf",
        page_markers=find_page_markers(result.markdown),
        page_count=result.page_count, provenance="ocr",
    )


def _sheet_source(content: bytes, filename: str) -> ParsedSource:
    """.xlsx → Markdown through :mod:`sheet_markdown` (Part A has no document
    materializer for spreadsheets — they are a *table* shape there)."""
    from .sheet_markdown import SheetParseError, xlsx_to_markdown

    try:
        markdown = xlsx_to_markdown(content, filename)
    except SheetParseError as exc:
        raise SourceParseError(str(exc), code=exc.code) from exc
    if not markdown:
        raise SourceParseError(
            f"Tệp {filename or 'không rõ tên'} không có ô nào có nội dung.", code="parse_failed")
    return ParsedSource(markdown=markdown, format_id="excel",
                        page_markers=(), page_count=1)


def _slides_source(content: bytes, filename: str) -> ParsedSource:
    """.pptx → Markdown through :mod:`slides_markdown` (Part A has no document
    materializer for decks — they are a *slides* shape there, TD-0281).

    ``page_count`` is the slide count, so ``kb_document.metadata.pages`` keeps
    meaning "how many addressable units" for a deck as it does for a PDF.
    """
    from .slides_markdown import SlideParseError, pptx_to_markdown, slide_count

    try:
        markdown = pptx_to_markdown(content, filename)
    except SlideParseError as exc:
        raise SourceParseError(str(exc), code=exc.code) from exc
    if not markdown:
        raise SourceParseError(
            f"Tệp {filename or 'không rõ tên'} không có slide nào chứa chữ "
            "(có thể toàn ảnh) — hãy tải bản có nội dung văn bản.",
            code="parse_failed")
    return ParsedSource(markdown=markdown, format_id="pptx",
                        page_markers=(), page_count=max(1, slide_count(content)))


__all__ = [
    "LEGACY_OFFICE_SUFFIXES", "ParsedSource", "SLIDE_SUFFIXES", "SourceParseError",
    "SUPPORTED_FORMATS", "to_markdown",
]
