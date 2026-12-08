"""Pictures that carry content the text layer does not — "hình chưa đọc được" (#2780).

Why this exists
---------------
HR feedback 3.2: a policy whose section "4.1. Lưu đồ" is a flowchart IMAGE ingested as
``ready`` with only the lead-in line "Các bước thực hiện theo lưu đồ dưới đây:" — the
whole flowchart was dropped and the document screen said nothing. The page-level signal
(:func:`.pdf_pages.image_pages_unread`) cannot see it by design: that page carries plenty
of text, so it is not a "picture page". DOCX had no signal at all (``doc_parser`` keeps
paragraphs and tables, never drawings).

What counts as a figure
-----------------------
Geometry only (rules.md §13 — no guess about what the picture means): a picture is a
FIGURE when it is big enough to carry content of its own. :func:`is_figure` holds the
one rule, shared by PDF and DOCX:

* area ≥ :data:`FIGURE_MIN_AREA_RATIO` of the page and each side ≥
  :data:`FIGURE_MIN_SIDE_RATIO` of the page side — a logo, a signature, a stamp or a
  thin banner/rule never passes (a 4 cm stamp is ~2 % of A4; a full-width 3 cm banner
  is ~10 % but only 10 % tall);
* area < :data:`FIGURE_MAX_AREA_RATIO` — a picture covering the page is the page itself
  (a scan with a text layer, a letterhead background), not a figure inside it; a scan
  without text is already reported page-wise.

PDF additionally drops (:mod:`.pdf_pages`):

* a picture with text-layer text drawn inside its box — that text WAS read: a scan
  behind its own OCR layer (often auto-cropped or banded, so under the ceiling above)
  or a watermark behind body text;
* the SAME picture (same place, size and pixel digest) drawn on more than half the
  pages of a ≥ 3-page file — letterhead / watermark furniture. Distinct screenshots that
  merely share a template layout are still figures.

It is a FLAG, never a status (spec R-29 / D-24): the document keeps answering from what
was read, and the admin screen says which part was not, with a next step.

Where it lands
--------------
:func:`locate` turns each figure into ``{page, section_path, after}`` against the STORED
chunks (``kb_chunk`` — redacted text), and ``doc_quality.record_parse_flags`` merges the
list onto ``kb_document.quality_flags[FIGURES_UNREAD_FLAG]``. ``after`` (the line just
before the picture) is kept ONLY when it appears verbatim in a stored chunk: the parser
saw the original file, and a line the redactor changed must not leak through the flag.
"""
from __future__ import annotations

import io
import logging
import re
import unicodedata
from typing import Any, NamedTuple, Sequence

logger = logging.getLogger("agentos.knowledge.figures_unread")

#: A figure covers at least this share of the page …
FIGURE_MIN_AREA_RATIO = 0.10
#: … and at least this share of the page width AND of the page height.
FIGURE_MIN_SIDE_RATIO = 0.15
#: At or above this share the picture IS the page (scan / background), not a figure.
FIGURE_MAX_AREA_RATIO = 0.85
#: The "after" anchor is a locator, not content — one line, bounded.
AFTER_MAX_CHARS = 160
#: At most this many figures are located and stored per document (a screenshot-heavy
#: user guide can draw hundreds; the count shown is of the stored list).
MAX_FIGURES = 200

#: ``kb_document.quality_flags`` key — list of ``{page, section_path, after}``.
FIGURES_UNREAD_FLAG = "figures_unread"

_W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
_WP = "http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing"
_MC = "{http://schemas.openxmlformats.org/markup-compatibility/2006}"
_MC_FALLBACK = f"{_MC}Fallback"
#: Containers whose text is NOT body text: a drawing / VML shape (and the text boxes of
#: a Word-drawn flowchart inside it), its compatibility copy. ``doc_parser`` reads none
#: of it, so it can be neither an anchor nor the paragraph the anchor comes from.
_NOT_BODY = frozenset({f"{{{_W}}}drawing", f"{{{_W}}}pict", f"{{{_W}}}txbxContent",
                       f"{_MC}AlternateContent"})
_EMU_PER = {"pt": 12700, "in": 914400, "cm": 360000, "mm": 36000, "px": 9525}
_VML_SIZE_RE = re.compile(r"(width|height)\s*:\s*([\d.]+)\s*(pt|in|cm|mm|px)", re.IGNORECASE)
_WS_RE = re.compile(r"\s+")


class UnreadFigure(NamedTuple):
    """One picture the ingest did not read: where it is, as the parser saw it."""

    page: int | None  #: 1-based PDF page; ``None`` for DOCX (no pages without rendering)
    after: str        #: the text line right before the picture ("" = none on record)


def is_figure(width: float, height: float, page_width: float, page_height: float) -> bool:
    """The one size rule (module docstring). Any unit, as long as all four share it."""
    if min(width, height, page_width, page_height) <= 0:
        return False
    area = (width * height) / (page_width * page_height)
    return (FIGURE_MIN_AREA_RATIO <= area < FIGURE_MAX_AREA_RATIO
            and width >= FIGURE_MIN_SIDE_RATIO * page_width
            and height >= FIGURE_MIN_SIDE_RATIO * page_height)


def anchor_text(line: str) -> str:
    """``line`` as an ``after`` anchor: whitespace-collapsed, bounded."""
    return _WS_RE.sub(" ", line or "").strip()[:AFTER_MAX_CHARS]


def _ancestor_tags(element: Any, stop: Any = None) -> set[str]:
    """Tags between ``element`` and ``stop`` (exclusive; ``None`` = the document root)."""
    tags: set[str] = set()
    for ancestor in element.iterancestors():
        if ancestor is stop:
            break
        tags.add(str(ancestor.tag))
    return tags


#: The only containers between a paragraph and a text node that python-docx
#: ``Paragraph.text`` (what ``doc_parser`` stores) reads: its direct runs and hyperlinks.
_RUN_PATH = frozenset({f"{{{_W}}}r", f"{{{_W}}}hyperlink"})
#: Run children ``Paragraph.text`` renders as whitespace (tab, line / carriage break).
_BREAKS = frozenset({f"{{{_W}}}tab", f"{{{_W}}}br", f"{{{_W}}}cr"})


def _body_text(paragraph: Any) -> str:
    """The paragraph text exactly as ``doc_parser`` stores it (direct runs + hyperlinks;
    tab / break = whitespace) — never drawing, text-box, tracked-change or field text,
    which the store does not hold and an anchor could therefore never match."""
    parts: list[str] = []
    for node in paragraph.iter(f"{{{_W}}}t", *_BREAKS):
        if not _ancestor_tags(node, paragraph) <= _RUN_PATH:
            continue
        parts.append(" " if node.tag in _BREAKS else (node.text or ""))
    return anchor_text("".join(parts))


def _drawing_size(element: Any) -> tuple[int, int] | None:
    """EMU size of a ``w:drawing`` (``wp:extent``) or a VML ``w:pict`` (shape style)."""
    if element.tag == f"{{{_W}}}drawing":
        extent = next(element.iter(f"{{{_WP}}}extent"), None)
        if extent is None:
            return None
        try:
            return int(extent.get("cx") or 0), int(extent.get("cy") or 0)
        except ValueError:
            return None
    for node in element.iter():
        found = dict((k.lower(), int(float(v) * _EMU_PER[u.lower()]))
                     for k, v, u in _VML_SIZE_RE.findall(str(node.get("style") or "")))
        if "width" in found and "height" in found:
            return found["width"], found["height"]
    return None


def docx_figures_unread(content: bytes) -> tuple[UnreadFigure, ...]:
    """Figures drawn in a DOCX body, in document order — or ``()``.

    Runs after ``doc_parser`` accepted the same bytes (its zip-bomb guard included), so
    this second read is bounded. Every ``w:drawing`` (DrawingML: pictures, and the
    canvases / grouped shapes a Word-drawn flowchart is made of — their text sits in
    text boxes ``doc_parser`` does not read either) and every VML ``w:pict`` is a
    candidate. Skipped: a drawing nested in another (counted once, as the outer one)
    and the ``mc:Fallback`` copy Word writes beside each modern drawing.

    ``after`` = the body text of the paragraph holding the picture when it has some,
    else of the last body paragraph before it — never text-box text (:data:`_NOT_BODY`),
    which ``doc_parser`` does not store and so could never be located.
    ``()`` on any read error (advisory, never fatal), and — with a warning — on a body
    that declares no page size (no ``w:sectPr`` / ``w:pgSz``): the size rule is a share
    of the page, so without one no drawing can be judged, and that gap is logged
    rather than passed off as "no figures".
    """
    try:
        from docx import Document

        doc = Document(io.BytesIO(content))
        sections = list(doc.sections)
        page_w = int(sections[0].page_width or 0) if sections else 0
        page_h = int(sections[0].page_height or 0) if sections else 0
        if page_w <= 0 or page_h <= 0:
            logger.warning("kb docx declares no page size (sectPr/pgSz missing) — figures "
                           "cannot be measured, no figure flag")
            return ()
        out: list[UnreadFigure] = []
        last = ""
        tags = (f"{{{_W}}}p", f"{{{_W}}}drawing", f"{{{_W}}}pict")
        for element in doc.element.body.iter(*tags):
            above = _ancestor_tags(element)
            if element.tag == tags[0]:
                if not above & _NOT_BODY:   # a text-box paragraph is not body text
                    last = _body_text(element) or last
                continue
            if tags[1] in above or tags[2] in above or _MC_FALLBACK in above:
                continue
            size = _drawing_size(element)
            if size and is_figure(size[0], size[1], page_w, page_h):
                out.append(UnreadFigure(page=None, after=last))
        return tuple(out)
    except Exception as exc:  # noqa: BLE001 — advisory flag: a read error must not fail ingest
        logger.warning("kb docx figure inspection failed (%s: %s) — no figure flag",
                       type(exc).__name__, exc)
        return ()


def note_figures_unread(filename: str, figures: Sequence[UnreadFigure]) -> None:
    """Log the figures a document kept in service could not read. No-op for ``()``.

    Pages and a count only: ``after`` is the parser's text BEFORE redaction, so it never
    goes to a log (the stored flag keeps it only when the redacted store holds it)."""
    if figures:
        logger.info("kb %s: %d figure(s) not read (kept in service, recorded as a quality "
                    "flag) pages=%s", filename or "?", len(figures),
                    sorted({f.page for f in figures if f.page is not None})[:10])


def _norm(text: str) -> str:
    return _WS_RE.sub(" ", unicodedata.normalize("NFC", text or "")).strip().casefold()


class _Row(NamedTuple):
    text: str
    page_from: int | None
    section_path: str
    toc: bool  #: a table-of-contents chunk — repeats every heading, places nothing


#: A table-of-contents line: a dot leader / tab, then the page number at the line end.
_TOC_LINE_RE = re.compile(r"(?:\.{4,}|…{2,}|\t)\s*\d{1,3}\s*$")
#: This many TOC-shaped lines make a chunk a table of contents.
_TOC_MIN_LINES = 3


def _is_toc(text: str) -> bool:
    return sum(1 for line in text.splitlines() if _TOC_LINE_RE.search(line)) >= _TOC_MIN_LINES


def _find(rows: list[_Row], key: str, start: int, page: int | None) -> int | None:
    """Index of the stored chunk holding ``key`` — nearest before ``page`` for a PDF,
    first from ``start`` for DOCX (figures come in document order). A table of contents
    holds every heading, so it is only used when nothing else holds the anchor."""
    def before(row: _Row) -> bool:
        return page is None or row.page_from is None or row.page_from <= page

    hits = [i for i in range(start, len(rows)) if key in rows[i].text and before(rows[i])]
    hits = [i for i in hits if not rows[i].toc] or hits
    if not hits:
        return None
    return hits[0] if page is None else hits[-1]


def _anchor_keys(after: str) -> list[tuple[str, str]]:
    """``(key, stored after)`` candidates: the line as parsed, then as the PDF text-layer
    repair (R-12) stores it — split syllables rejoined — when that differs."""
    from .text_repair import repair_spacing

    repaired = anchor_text(repair_spacing(after).text)
    keys = [(_norm(after), after)]
    if repaired and _norm(repaired) != keys[0][0]:
        keys.append((_norm(repaired), repaired))
    return [(key, text) for key, text in keys if key]


def _by_page(rows: list[_Row], page: int) -> int | None:
    """The chunk open at the top of ``page``: last one started before it (else on it)."""
    for limit in (page - 1, page):
        hits = [i for i, r in enumerate(rows) if r.page_from is not None and r.page_from <= limit]
        if hits:
            return hits[-1]
    return None


def locate(conn: Any, document_id: int,
           figures: Sequence[UnreadFigure]) -> list[dict[str, Any]]:
    """``[{page, section_path, after}]`` for ``figures`` against the stored chunks.

    Must run after the chunks are written (it is called from ``record_parse_flags``,
    which the ingest activity runs after ``ingest_document``). ``section_path`` is
    ``None`` when nothing places the figure (DOCX whose anchor was redacted, preamble).
    """
    from .kb_acl_predicates import row_active

    with conn.cursor() as cur:
        cur.execute(
            f"SELECT c.text, c.page_from, c.section_path FROM kb_chunk c "
            f"WHERE c.document_id = %s AND {row_active('c')} ORDER BY c.ord",
            (int(document_id),))
        rows = [_Row(_norm(str(r["text"] or "")), r["page_from"], str(r["section_path"] or ""),
                     _is_toc(str(r["text"] or "")))
                for r in cur.fetchall()]
    out: list[dict[str, Any]] = []
    cursor = 0
    for fig in list(figures)[:MAX_FIGURES]:
        hit, after = None, None
        for key, text in _anchor_keys(fig.after):
            hit = _find(rows, key, cursor, fig.page)
            if hit is not None:
                cursor, after = hit, text
                break
        placed = hit if hit is not None else (
            _by_page(rows, fig.page) if fig.page is not None else None)
        out.append({
            "page": fig.page,
            "section_path": (rows[placed].section_path or None) if placed is not None else None,
            "after": after,
        })
    return out


def unplaced(figures: Sequence[UnreadFigure]) -> list[dict[str, Any]]:
    """The flag entries when :func:`locate` could not run: the count and the page survive."""
    return [{"page": f.page, "section_path": None, "after": None}
            for f in list(figures)[:MAX_FIGURES]]


__all__ = [
    "AFTER_MAX_CHARS", "FIGURES_UNREAD_FLAG", "FIGURE_MAX_AREA_RATIO",
    "FIGURE_MIN_AREA_RATIO", "FIGURE_MIN_SIDE_RATIO", "MAX_FIGURES", "UnreadFigure",
    "anchor_text", "docx_figures_unread", "is_figure", "locate", "note_figures_unread",
    "unplaced",
]
