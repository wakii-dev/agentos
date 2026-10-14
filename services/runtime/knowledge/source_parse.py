"""Uploaded-file → canonical Markdown for KB ingest (spec T-3; ADR-0047 §4, D-18).

This module adds **no parser**. It is a thin, pure adapter onto the canonical
document-ingestion Part A pipeline:

``content_formats.classify_content`` (extension → content-type → sniff) →
``document_content.materialize_document`` (pypdf / python-docx / trafilatura →
Markdown, with the per-format byte + page caps) → ``document_transport``.

Two deliberate adaptations, both documented rather than forked:

1. **``.txt`` / ``text/plain``** classify as the ``csv`` *table* descriptor in the
   shared registry (``.txt`` is a CSV extension there), which ``materialize_document``
   refuses. KB accepts plain text (R-01), so a ``.txt``/``text/plain`` source is
   materialized with the ``markdown`` descriptor — i.e. it reuses the same canonical
   decode + byte cap, no new code path.
2. **No object-store round trip.** ``make_envelope`` spills a document larger than
   ``doc_inline_max_bytes`` to S3. The ORIGINAL file already lives in MinIO, so
   spilling the intermediate Markdown again would be a pointless round trip (and a
   hard S3 dependency in unit tests). A tiny in-memory capture store satisfies the
   envelope contract, and ``resolve_document`` reads the text back through the
   normal (checksum-verified) path.

Errors surface as :class:`SourceParseError` with a **Vietnamese** message and a
stable machine ``code`` — the API layer shows the message and stores the code in
``kb_document.error_code`` (R-01).
"""
from __future__ import annotations

from pathlib import PurePosixPath
from typing import Any, NamedTuple

from services.api.config import settings
from services.runtime.content_formats import FORMATS, classify_content
from services.runtime.document_content import materialize_document
from services.runtime.document_transport import resolve_document
from services.runtime.knowledge.structure import find_page_markers
from services.runtime.operation_errors import OperationError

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
#: Below this many extracted characters per page a PDF is treated as a scan.
MIN_PDF_CHARS_PER_PAGE = 80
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
) -> ParsedSource:
    """Convert uploaded bytes to canonical Markdown via document-ingestion Part A.

    Raises :class:`SourceParseError` (Vietnamese message + ``code`` in
    ``unsupported_format`` | ``empty`` | ``oversize`` | ``parse_failed``).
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
    except OperationError as exc:
        # Part A already distinguishes oversize/page-cap/no-text; the byte cap is
        # pre-checked above, so anything left is a genuine parse failure.
        raise SourceParseError(
            f"Không đọc được nội dung tệp {filename or 'không rõ tên'} "
            f"({descriptor.id}): {exc}",
            code="parse_failed",
        ) from exc

    markdown = markdown.replace("\r\n", "\n").replace("\r", "\n").strip()
    if not markdown:
        raise SourceParseError(
            f"Tệp {filename or 'không rõ tên'} không có nội dung văn bản đọc được.",
            code="parse_failed",
        )
    meta = envelope.get("metadata") or {}
    page_count = int(meta.get("pages") or 1)
    if descriptor.id == "pdf" and len(markdown) < MIN_PDF_CHARS_PER_PAGE * page_count:
        # A scanned PDF parses "successfully" into a few stray characters per page.
        # Ingesting that would make the document look searchable while answering
        # nothing — fail loud and say what the admin must do instead.
        raise SourceParseError(
            f"Tệp {filename or 'không rõ tên'} có vẻ là bản scan (ảnh chụp, gần như không "
            f"có chữ: {len(markdown)} ký tự / {page_count} trang). Hãy tải bản PDF có chữ "
            "(xuất từ Word) hoặc bản Word gốc.",
            code="scanned_pdf",
        )
    return ParsedSource(
        markdown=markdown, format_id=descriptor.id,
        page_markers=find_page_markers(markdown), page_count=page_count,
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
