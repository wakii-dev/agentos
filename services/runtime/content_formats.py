"""Canonical registry for content classification at ingestion boundaries."""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import PurePosixPath

from services.runtime.operation_errors import OperationError
from services.api.config import settings


@dataclass(frozen=True)
class ContentLimits:
    max_bytes: int
    max_pages: int | None = None


@dataclass(frozen=True)
class ContentFormat:
    id: str
    shape: str
    extensions: tuple[str, ...]
    content_types: tuple[str, ...]
    limits: ContentLimits | None = None


FORMATS = (
    ContentFormat("csv", "table", (".csv", ".txt"), ("text/csv", "text/plain")),
    ContentFormat("tsv", "table", (".tsv",), ("text/tab-separated-values",)),
    ContentFormat("excel", "table", (".xlsx", ".xls"), ("application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", "application/vnd.ms-excel")),
    ContentFormat("json", "table", (".json",), ("application/json",)),
    ContentFormat("zip", "table", (".zip",), ("application/zip",)),
    ContentFormat("html", "document", (".html", ".htm"), ("text/html", "application/xhtml+xml"), ContentLimits(settings.doc_limit_html_bytes)),
    ContentFormat("pdf", "document", (".pdf",), ("application/pdf",), ContentLimits(settings.doc_limit_pdf_bytes, settings.doc_pdf_max_pages)),
    ContentFormat("docx", "document", (".docx",), ("application/vnd.openxmlformats-officedocument.wordprocessingml.document",), ContentLimits(settings.doc_limit_docx_bytes, settings.doc_docx_max_pages)),
    ContentFormat("markdown", "document", (".md", ".markdown"), ("text/markdown",), ContentLimits(settings.doc_limit_md_bytes)),
    # TD-0281: PowerPoint decks are a real shape of published HR/finance policy.
    # shape="slides" (NOT "document") on purpose: there is no Part A materializer
    # for them, so every generic document consumer (document_content.
    # materialize_document, activities/document_fetch, _source_sample_resolver)
    # keeps its `shape != "document"` guard and fails LOUD instead of silently
    # parsing a deck as flowing text. The KB owns the renderer
    # (knowledge/slides_markdown.py), reached via knowledge/source_parse.py —
    # the same adaptation already used for `excel` workbooks. Byte cap reuses the
    # docx one: both are zipped OOXML office documents of comparable size.
    ContentFormat("pptx", "slides", (".pptx",), ("application/vnd.openxmlformats-officedocument.presentationml.presentation",), ContentLimits(settings.doc_limit_docx_bytes)),
)

BINARY_FORMAT = ContentFormat(
    "binary",
    "binary",
    (),
    (),
    ContentLimits(settings.doc_limit_binary_bytes),
)

#: Shapes that no tabular or document parser in this repo can read, so a
#: passthrough consumer must hand them over as an OPAQUE blob rather than attempt
#: a parse. ``slides`` is here because only the KB renders decks
#: (``knowledge/slides_markdown``), reached explicitly via
#: ``knowledge/source_parse`` — before ``pptx`` was registered, a ``.pptx``
#: download fell through to ``BINARY_FORMAT`` and was served as a blob; this keeps
#: that behaviour (TD-0281).
OPAQUE_SHAPES: tuple[str, ...] = ("binary", "slides")


def classify_content(filename: str = "", content_type: str | None = None, prefix: bytes = b"") -> ContentFormat:
    suffix = PurePosixPath((filename or "").split("?", 1)[0]).suffix.lower()
    for descriptor in FORMATS:
        if suffix and suffix in descriptor.extensions:
            return descriptor
    mime = (content_type or "").split(";", 1)[0].strip().lower()
    for descriptor in FORMATS:
        if mime and mime in descriptor.content_types:
            return descriptor
    sample = prefix.lstrip().lower()
    if prefix.startswith(b"%PDF-"):
        return next(f for f in FORMATS if f.id == "pdf")
    if sample.startswith((b"<!doctype html", b"<html")):
        return next(f for f in FORMATS if f.id == "html")
    raise OperationError(
        f"unsupported content type for {filename or '<unnamed>'!r}; "
        "supported: csv, tsv, xls/xlsx, json, zip, html, pdf, docx, pptx, markdown",
        kind="fetch",
    )


def classify_or_binary(
    filename: str = "", content_type: str | None = None, prefix: bytes = b""
) -> ContentFormat:
    """Classify a passthrough download, treating only unsupported content as binary.

    This deliberately does not weaken :func:`classify_content`; ingestion callers
    keep its fail-loud contract while recording-download passthrough gets a generic
    complement for formats that should remain opaque.
    """
    try:
        return classify_content(filename, content_type, prefix)
    except OperationError:
        return BINARY_FORMAT


def supported_extensions(*, shape: str | None = None) -> tuple[str, ...]:
    return tuple(ext for f in FORMATS if shape is None or f.shape == shape for ext in f.extensions)
