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
  an observable number rather than something discovered from a bad answer; the
  document screen shows it as "Xử lý một phần" (``processing_warning``).
* :func:`figures_unread` — "which pages that DO carry text also draw a figure (a
  flowchart, a diagram, a screenshot) the text layer does not carry?" (#2780). Same
  treatment as the previous question — a flag, never OCR — for the gap it cannot see.

No question is a guess about meaning: each is syntax/geometry on what the file
declares (character count, presence and size of a raster image), per rules.md §13.
"""
from __future__ import annotations

import logging
from collections import Counter
from typing import Any, NamedTuple

from .figures_unread import UnreadFigure, anchor_text, is_figure
from .metrics_extra import DOCS_WITH_IMAGE_PAGES_UNREAD, IMAGE_PAGES_UNREAD  # declared once (T-3)

logger = logging.getLogger("agentos.knowledge.pdf_pages")

#: Below this many extracted characters a page's own text layer is not usable. Same
#: constant the whole-document gate and the post-OCR quality gate (R-6) multiply by
#: the page count, so "enough text" means one thing everywhere.
MIN_PDF_CHARS_PER_PAGE = 80



class PdfFigure(NamedTuple):
    """One picture on a page big enough to carry content (:func:`.figures_unread.is_figure`)."""

    #: where it is drawn (rounded) + its pixel size, and — only when that repeats on most
    #: pages — its pixel digest (:func:`_confirm_furniture`): the same picture repeated
    #: as page furniture has the same key on every page, however the producer embedded it
    key: tuple[Any, ...]
    above: tuple[str, ...]  #: text lines drawn above it on the page, nearest first


class PdfPage(NamedTuple):
    """One page as the text layer sees it — the input to every rule in this module."""

    number: int      #: 1-based (matches the ``<!-- page: N -->`` marker)
    text: str        #: the page's own text layer, newline-normalised + stripped
    has_image: bool  #: draws ≥1 raster image — what a scanned or picture page is
    #: pictures on the page that pass the figure size rule (#2780), in drawing order
    figures: tuple[PdfFigure, ...] = ()


#: Rounding (points) of a figure's box in its furniture key — absorbs float noise only.
_KEY_GRID_PT = 6.0
#: How many lines above a figure are kept as anchor candidates.
_ABOVE_LINES = 3


def _page_figures(page: Any, infos: list[dict[str, Any]]) -> tuple[PdfFigure, ...]:
    """The figures among the images ``page`` displays, each with the lines above it.

    A picture with text-layer text drawn INSIDE its box is not a figure: that text was
    read, so the picture is a scan behind an OCR layer (often auto-cropped or split into
    bands — under the "is the page" ceiling) or a watermark behind body text.
    """
    rect = page.rect
    x0, y0, x1, y1 = float(rect.x0), float(rect.y0), float(rect.x1), float(rect.y1)
    boxes: list[tuple[float, float, float, float, tuple[int, ...]]] = []
    for info in infos:
        bbox = info.get("bbox") or (0, 0, 0, 0)
        bx0, by0, bx1, by1 = (float(v) for v in bbox)
        bx0, by0, bx1, by1 = max(bx0, x0), max(by0, y0), min(bx1, x1), min(by1, y1)
        if is_figure(bx1 - bx0, by1 - by0, x1 - x0, y1 - y0):
            boxes.append((bx0, by0, bx1, by1, _box_key(
                bbox, int(info.get("width") or 0), int(info.get("height") or 0), rect)))
    if not boxes:
        return ()
    blocks = [(float(b[0]), float(b[1]), float(b[2]), float(b[3]), str(b[4]).strip())
              for b in page.get_text("blocks") if int(b[6]) == 0 and str(b[4]).strip()]
    figures = []
    for bx0, by0, bx1, by1, key in boxes:
        if any(bx0 <= (b[0] + b[2]) / 2 <= bx1 and by0 <= (b[1] + b[3]) / 2 <= by1
               for b in blocks):
            continue   # its text is in the text layer — read, not lost
        above = sorted((b for b in blocks if b[3] <= by0 + 2.0), key=lambda b: -b[3])
        figures.append(PdfFigure(
            key=key,
            above=tuple(anchor_text(b[4].splitlines()[-1]) for b in above[:_ABOVE_LINES])))
    return tuple(figures)


def _box_key(bbox: Any, px_w: int, px_h: int, rect: Any) -> tuple[int, ...]:
    bx0, by0, bx1, by1 = (float(v) for v in bbox)
    clipped = (max(bx0, float(rect.x0)), max(by0, float(rect.y0)),
               min(bx1, float(rect.x1)), min(by1, float(rect.y1)))
    return (*(round(v / _KEY_GRID_PT) for v in clipped), px_w, px_h)


def _repeated(pages: tuple[PdfPage, ...]) -> set[tuple[Any, ...]]:
    """Figure keys drawn on more than half the pages of a ≥ 3-page file."""
    if len(pages) < 3:
        return set()
    drawn_on = Counter(key for page in pages for key in {f.key for f in page.figures})
    return {key for key, n in drawn_on.items() if n * 2 > len(pages)}


def _confirm_furniture(doc: Any, pages: tuple[PdfPage, ...], filename: str
                       ) -> tuple[PdfPage, ...]:
    """Add the pixel digest to every figure whose place + size repeats on most pages.

    Geometry alone cannot tell a letterhead from a guide with one same-size screenshot
    per page at the same spot — dropping those as furniture would be the silent loss
    #2780 removes. The digest (``get_image_info(hashes=True)``, which decodes) is only
    asked on pages holding such a key, so an ordinary file pays nothing. A digest that
    cannot be read makes the figure unique to its page: reported, never hidden.
    """
    repeated = _repeated(pages)
    if not repeated:
        return pages
    out: list[PdfPage] = []
    for page in pages:
        if not any(f.key in repeated for f in page.figures):
            out.append(page)
            continue
        digests: dict[tuple[int, ...], str] = {}
        try:
            mupdf_page = doc.load_page(page.number - 1)
            for info in mupdf_page.get_image_info(hashes=True) or ():
                key = _box_key(info.get("bbox") or (0, 0, 0, 0), int(info.get("width") or 0),
                               int(info.get("height") or 0), mupdf_page.rect)
                digests[key] = bytes(info.get("digest") or b"").hex()
        except Exception as exc:  # noqa: BLE001 — advisory: unconfirmed ⇒ reported
            logger.warning("kb pdf furniture digest failed on %s page %s (%s: %s)",
                           filename or "?", page.number, type(exc).__name__, exc)
        out.append(page._replace(figures=tuple(
            f._replace(key=(*f.key, digests.get(f.key) or f"page-{page.number}"))
            if f.key in repeated else f
            for f in page.figures)))
    return tuple(out)


def _figures_or_none(page: Any, infos: list[dict[str, Any]], filename: str
                     ) -> tuple[PdfFigure, ...]:
    """:func:`_page_figures`, isolated: an advisory probe must never cost the page its
    text / image observation, which the scan routing depends on."""
    try:
        return _page_figures(page, infos)
    except Exception as exc:  # noqa: BLE001 — advisory: no figures, the page is kept
        logger.warning("kb pdf figure probe failed on %s page %s (%s: %s) — no figure flag",
                       filename or "?", getattr(page, "number", "?"), type(exc).__name__, exc)
        return ()


def inspect_pdf_pages(content: bytes, filename: str) -> tuple[PdfPage, ...]:
    """Per-page text layer + raster-image presence, in page order — or ``()``.

    PyMuPDF (1.28.2, API verified via Context7 2026-10-17) because pypdf — the Part A
    extractor — has no per-page image probe; opened through the shared
    ``pdf_ocr.open_pdf`` so page-level PDF work keeps ONE door and one
    encrypted/corrupt guard. ``get_images`` lists images REFERENCED by the page
    resources, ``get_image_info`` what the stream actually DISPLAYS, with where; either
    one means the page shows a picture. The displayed boxes also give the page's
    figures (#2780) — asked on every page for that reason (one stream parse, no image
    decoding); a failure there only drops that page's figures.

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
            # Plain `get_image_info()`: boxes + pixel sizes, no hashing / decoding (the
            # `xrefs=True` form decodes every image — ~50x slower on scan-sized pages).
            infos = list(page.get_image_info() or ())
            pages.append(PdfPage(
                number=index + 1, text=text.strip(),
                has_image=bool(page.get_images(full=False)) or bool(infos),
                figures=_figures_or_none(page, infos, filename),
            ))
        return _confirm_furniture(doc, tuple(pages), filename)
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


def figures_unread(pages: tuple[PdfPage, ...]) -> tuple[UnreadFigure, ...]:
    """Figures on pages that DO carry text — the content :func:`image_pages_unread` misses.

    A page already reported by :func:`image_pages_unread` is skipped (one report per
    gap). On a file of ≥ 3 pages the same picture (same place, size and — confirmed by
    :func:`_confirm_furniture` — pixel digest) on more than half of them is page
    furniture (letterhead, watermark), not content.

    The anchor (``after``) is the nearest line above the figure that is not running
    page furniture — a line that recurs on several pages (header, "Trang x/y" footer
    title) is stripped from the stored text and would place the figure nowhere, or in
    the wrong section.
    """
    skip = set(image_pages_unread(pages))
    furniture = _repeated(pages)
    line_on = Counter(line for page in pages
                      for line in {anchor_text(x) for x in page.text.splitlines()} if line)
    running = {line for line, n in line_on.items() if n > 1} if len(pages) > 1 else set()
    return tuple(
        UnreadFigure(page=page.number,
                     after=next((line for line in figure.above if line not in running), ""))
        for page in pages if page.number not in skip
        for figure in page.figures if figure.key not in furniture)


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
    "PdfFigure", "PdfPage", "figures_unread", "image_pages_unread", "inspect_pdf_pages",
    "note_image_pages_unread", "thin_text_pages",
]
