"""Per-page view of a PDF's text layer — the observation R-3 routes and flags on.

Why a module of its own
-----------------------
``source_parse`` is the ADAPTER that routes an upload; this is the OBSERVATION it
routes on (harness component **Context**: ground the decision in what the file
actually carries per page, instead of a whole-document average). Splitting it out
also keeps ``source_parse`` inside its 500-line budget (rules.md §6.2) — it was at
exactly 500 when this correction landed.

Two questions, and why they must NOT share one answer
-----------------------------------------------------
The first version of R-3 asked ONE question — "which pages lack a usable text
layer?" — and sent every answer to OCR. Measured on the kind corpus
(``reembed --rechunk`` dry-run, 2026-10-17) that took **27 documents that are
``ready`` today** down a branch that removes them from service: user guides that are
mostly screenshots ("Demo-RSA-LAB-30.10 - HDSD", "HDSD-Tư-vấn-đơn-nhóm-Gia-Đình")
have a readable text layer AND many picture pages, so with OCR available the whole
document parks on ``ocr_review`` (nobody can be answered from it until a human
releases it) and without OCR it is refused outright. That is an availability
regression, which is as much a harness failure as the silent loss R-3 set out to fix.

So the two questions are split, and only ONE of them may route to OCR:

* :func:`thin_text_pages` — "which pages carry no usable text?" Used **only** when
  the document as a whole has already failed the whole-document text gate, i.e. it
  was never serviceable by its own text layer. Those pages are the OCR work.
* :func:`image_pages_unread` — "which pages draw an image a reader can see while the
  text layer carries nothing?" Used when the document **passes** that gate: it keeps
  its text-layer path and its status, and these page numbers are recorded as a
  quality flag (``kb_document.quality_flags``) plus the counters below, so the gap is
  an observable number rather than something discovered from a bad answer. (Those two
  are the whole surface today — no API/UI route reads ``quality_flags`` yet.)

Neither question is a guess about meaning: both are syntax/geometry on what the
file declares (character count, presence of a raster image), per rules.md §13.
"""
from __future__ import annotations

import logging
from typing import NamedTuple

from .metrics_extra import DOCS_WITH_IMAGE_PAGES_UNREAD, IMAGE_PAGES_UNREAD  # declared once (T-3)

logger = logging.getLogger("agentos.knowledge.pdf_pages")

#: Below this many extracted characters a page's own text layer is not usable. Same
#: constant the whole-document gate and the post-OCR quality gate (R-6) multiply by
#: the page count, so "enough text" means one thing everywhere.
MIN_PDF_CHARS_PER_PAGE = 80



class PdfPage(NamedTuple):
    """One page as the text layer sees it — the input to every rule in this module."""

    number: int      #: 1-based (matches the ``<!-- page: N -->`` marker)
    text: str        #: the page's own text layer, newline-normalised + stripped
    has_image: bool  #: draws ≥1 raster image — what a scanned or picture page is


def inspect_pdf_pages(content: bytes, filename: str) -> tuple[PdfPage, ...]:
    """Per-page text layer + raster-image presence, in page order — or ``()``.

    PyMuPDF (1.28.2, API verified via Context7 2026-10-17) because pypdf — the Part A
    extractor — has no per-page image probe; opened through the shared
    ``pdf_ocr.open_pdf`` so page-level PDF work keeps ONE door and one
    encrypted/corrupt guard. ``get_images`` lists images REFERENCED by the page
    resources, ``get_image_info`` what the stream actually DISPLAYS (it parses the
    stream, so it is only asked when the first list is empty); either one means the
    page shows a picture.

    ``()`` = could not inspect — degrade, not crash: the caller falls back to the
    pre-existing whole-document gate, so this module never ingests what it refused.
    """
    from .pdf_ocr import open_pdf

    doc = None
    try:
        doc = open_pdf(content, filename)
        pages: list[PdfPage] = []
        for index in range(int(getattr(doc, "page_count", 0) or 0)):
            page = doc.load_page(index)
            text = str(page.get_text() or "").replace("\r\n", "\n").replace("\r", "\n")
            pages.append(PdfPage(
                number=index + 1, text=text.strip(),
                has_image=bool(page.get_images(full=False)) or bool(page.get_image_info()),
            ))
        return tuple(pages)
    except Exception as exc:  # noqa: BLE001 — missing lib / encrypted / corrupt page
        logger.warning("kb pdf page inspection failed for %s (%s: %s) — keeping the "
                       "whole-document scan gate", filename or "?",
                       type(exc).__name__, exc)
        return ()
    finally:
        if doc is not None:
            doc.close()


def _thin(page: PdfPage) -> bool:
    return len(page.text) < MIN_PDF_CHARS_PER_PAGE


def thin_text_pages(pages: tuple[PdfPage, ...]) -> tuple[int, ...]:
    """Page numbers whose own text layer is under :data:`MIN_PDF_CHARS_PER_PAGE`.

    The OCR work list, and **only** consulted for a document that already failed the
    whole-document text gate (see the module docstring). Image presence is not part
    of it on purpose: a fully scanned file must behave exactly as it did before R-3,
    including a scan whose page image we fail to detect.
    """
    return tuple(page.number for page in pages if _thin(page))


def image_pages_unread(pages: tuple[PdfPage, ...]) -> tuple[int, ...]:
    """Page numbers that draw an image and carry no usable text of their own.

    The quality-flag signal for a document that PASSES the whole-document text gate:
    it keeps its text-layer path and status, and these pages are what the ingest
    could not read. Both halves are required — without ``has_image`` a cover,
    separator or "Phụ lục A" heading page would be reported as lost content, which is
    the "đánh dấu oan" the quality gate forbids (R-8).
    """
    return tuple(page.number for page in pages if _thin(page) and page.has_image)


def note_image_pages_unread(filename: str, pages: tuple[int, ...]) -> None:
    """Count + log unread image pages on a document kept in service. No-op for ``()``."""
    if not pages:
        return
    IMAGE_PAGES_UNREAD.inc(len(pages))
    DOCS_WITH_IMAGE_PAGES_UNREAD.inc()
    logger.info("kb pdf %s: %d page(s) draw an image with no readable text %s — kept on "
                "the text-layer path, recorded as a quality flag",
                filename or "?", len(pages), list(pages[:10]))


__all__ = [
    "DOCS_WITH_IMAGE_PAGES_UNREAD", "IMAGE_PAGES_UNREAD", "MIN_PDF_CHARS_PER_PAGE",
    "PdfPage", "image_pages_unread", "inspect_pdf_pages", "note_image_pages_unread",
    "thin_text_pages",
]
