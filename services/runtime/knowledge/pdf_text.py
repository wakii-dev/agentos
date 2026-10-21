"""Positioned PDF text → clean Markdown for KB ingest (spec kb-harness-hardening R-9).

Why this exists
---------------
The Part A extractor (``onboarding/doc_parser._parse_pdf``, pypdf) concatenates
``page.extract_text()`` with newlines and reports ``tables: []``. Everything a page
*carries* therefore lands in the ingested text as if it were content:

* the running header and footer, once per page ("FPT RETAIL — QUY ĐỊNH NỘI BỘ",
  "Ban hành ngày 01/01/2026");
* the download stamp some portals burn into every page ("FPT Retail <user>
  <timestamp>", drawn diagonally across the body);
* the table of contents, whose entries repeat every heading in the document;
* a table, flattened into a column of loose cell values with no row structure.

Measured consequences on the live corpus: the stamp and the header appear in chunk
after chunk, so retrieval matches them instead of the policy, the verifier ties a
claim to a header line, and a table's "30.000 đồng" loses the row it belonged to.
There was also no page information at all on this path — ``kb_chunk.page_from``
stayed NULL for every text-layer PDF, so a citation could not name a page.

What it does, and why each rule is safe
---------------------------------------
PyMuPDF (1.28.2) is asked for POSITIONED text (``get_text("dict", sort=True)``) —
the same library and the same door (:func:`pdf_ocr.open_pdf`) the OCR branch
already uses — and four deterministic rules run over the geometry. **No rule reads
meaning**: there is no vocabulary of "header-looking" words, no pattern for what a
policy sentence looks like. Repetition and position decide, so the rules hold for a
document in any language and on a template nobody has seen yet:

1. **Page furniture** (:func:`_furniture`) — a line whose text *and* position repeat
   on ≥ :data:`REPEAT_MIN_PAGES` pages and on at least half the document is not
   content; it is printed BY the page. Two extra conditions keep real text safe:
   the line must be short (:data:`FURNITURE_MAX_CHARS`) so a genuinely repeated
   paragraph is never deleted, and it must either sit in the top/bottom band
   (:data:`BAND_RATIO` — a running header/footer) or not be horizontal (a stamp).
   That last disjunct is what protects a multi-page FORM, where every page repeats
   the same labels at the same spots in the body: horizontal body text is only ever
   dropped inside the band.
2. **Table of contents** (:func:`_is_toc_page`) — a line ending in a dot leader plus
   a page number is a TOC entry by SHAPE (``…………… 12``) and is dropped wherever it
   appears; a page carrying :data:`TOC_MIN_ENTRIES` of them also loses its title
   line. A tab-aligned TOC leaves no dots, so it is identified by the literal title
   "MỤC LỤC" *plus* that many lines ending in nothing but a number
   (:func:`_toc_by_title`) — and that weak number shape is the ONLY thing allowed to
   drop a line on *that* reading, never on a dot-leader page, where it would delete
   real text that happens to end in a figure. Only lines are dropped, never the
   whole page, so a page mixing a TOC with real text keeps the text.
3. **Tables** (:func:`_page_markdown`) — ``page.find_tables()`` gives the cell grid,
   and :mod:`.table_grid` turns it into the row structure: ``Table.extract()``
   semantics (``fill_empty`` OFF, so no value is invented), merged cells resolved by
   the geometry the document drew, and any line rule 1 calls furniture dropped from
   the cell as well — the portal stamp crosses the body, so its fragments land inside
   cells (``600.000 ail``, ``8.000.000 :04``) where ``to_markdown()`` kept them. The
   rendered block is still the GitHub-flavoured Markdown the splitter treats as one
   atomic unit (``structure._is_table_line``), and the loose cell lines inside the
   table's bbox are dropped so the values are not stored twice.
   ``Table.to_markdown()`` is NO LONGER on the data path (spec R-1: it may render
   presentation text, never data cells).
4. **Page markers** — every page emits ``<!-- page: N -->``, the convention
   ``structure.find_page_markers`` / ``split_sections`` already turn into
   ``kb_chunk.page_from``, exactly as :mod:`pdf_ocr` does for an OCR'd document.
   The marker is emitted even for a page left empty (TOC, blank), so page numbers
   stay aligned with the original PDF.

Failure contract
----------------
Degrade, never crash and never silently lose a document: anything PyMuPDF cannot
do (missing library, encrypted or corrupt file) returns the caller's ``fallback``
— the pypdf text that is ingested today — with a WARNING, and so does a cleanup
that would leave the document empty. A genuine parse failure is still raised by
Part A *before* this module is reached, so the loud path is unchanged.
Spacing repair (``text_repair``) runs on the result, as it does today.
"""
from __future__ import annotations

import logging
import re
import unicodedata
from collections import defaultdict
from typing import Any, NamedTuple

logger = logging.getLogger("agentos.knowledge.pdf_text")

#: Fraction of the page height at the top and at the bottom that counts as the
#: header/footer band. 0.08 of A4 ≈ 67 pt: a running header sits at ~30 pt and a
#: footer at ~811 pt (measured), while body text under a normal 2 cm margin starts
#: at ~108 pt — outside the band, so a repeated body line is never taken for a
#: header.
BAND_RATIO = 0.08
#: Grid (PDF points) on which a position is considered "the same" across pages. A
#: stamp and a running header are placed by the producer at identical coordinates;
#: 3 pt only absorbs float noise, it does not merge two different positions.
POSITION_TOLERANCE_PT = 3.0
#: How many pages must repeat a line before it is page furniture (R-9: "≥3 pages").
#: Below this a repetition is a coincidence, not a template.
REPEAT_MIN_PAGES = 3
#: Longest line that may be dropped as furniture. A header, footer or stamp is one
#: short line; a repeated PARAGRAPH is content (a standard clause, a definition) and
#: is kept whatever its position.
FURNITURE_MAX_CHARS = 120
#: ``line["dir"]`` is the writing direction: ``(1, 0)`` is horizontal. Anything else
#: is rotated text — on a repeated line, a stamp.
DIRECTION_TOLERANCE = 0.01
#: Dot-leader / numbered entries needed before a page is read as a table of contents.
TOC_MIN_ENTRIES = 3
#: Literal TOC titles (accent-folded, upper-cased). A literal title set, NOT a
#: meaning rule: it only decides whether the TITLE LINE itself is dropped on a page
#: already identified as a TOC by the shape of its entries.
TOC_TITLES = frozenset({"MUC LUC", "TABLE OF CONTENTS"})

#: A TOC entry by shape: "Điều 3. Hiệu lực …………… 12".
_DOT_LEADER_RE = re.compile(r"\.{4,}\s*\d{1,4}\s*$")
#: A tab-aligned TOC entry: a word, whitespace, then only a page number.
_NUMBER_TAIL_RE = re.compile(r"[^\W\d_]\s+\d{1,4}\s*$")
_WS_RUN_RE = re.compile(r"\s+")
_BLANK_RUN_RE = re.compile(r"\n{3,}")


class _Run(NamedTuple):
    """One positioned line of a page — the unit every rule in this module reads."""

    text: str                                  #: visible text, whitespace-normalised
    key: tuple[str, int, int]                  #: text + quantised origin (repetition key)
    bbox: tuple[float, ...]                    #: (x0, y0, x1, y1), PDF points
    furniture_eligible: bool                   #: in the band, or not horizontal


class _Table(NamedTuple):
    """One table found on a page: where it sits, and PyMuPDF's own Markdown for it."""

    bbox: tuple[float, ...]                    #: (x0, y0, x1, y1), PDF points
    markdown: str


class _Page(NamedTuple):
    """One page: its text in reading order plus the tables found on it."""

    number: int                                #: 1-based, matches the page marker
    blocks: tuple[tuple[_Run, ...], ...]       #: PyMuPDF blocks, reading order
    tables: tuple[_Table, ...]                 #: top-to-bottom


def _normalize(text: str) -> str:
    """Collapse whitespace — the form repetition is compared on."""
    return _WS_RUN_RE.sub(" ", (text or "").replace("\u00a0", " ")).strip()


def _fold(text: str) -> str:
    """Accent-folded upper case, for the literal TOC title comparison only."""
    decomposed = unicodedata.normalize("NFD", text or "")
    return "".join(c for c in decomposed if not unicodedata.combining(c)).upper()


def line_key(text: str, origin: Any) -> tuple[str, int, int]:
    """The repetition key rule 1 compares lines on: text + quantised origin.

    ONE definition, because :mod:`.table_grid` has to ask the same question one layer
    deeper — "is this line the stamp?" — while walking ``extractRAWDICT()`` instead of
    ``get_text("dict")``. Verified on doc 227: the two readings produce identical keys
    for all three furniture lines of the annex page, so a stamp identified on the text
    layer is the same stamp inside a table cell.
    """
    point = origin or (0.0, 0.0)
    return (_normalize(text),
            round(float(point[0]) / POSITION_TOLERANCE_PT),
            round(float(point[1]) / POSITION_TOLERANCE_PT))


def _page_runs(page: Any, number: int) -> _Page:
    """One page's positioned lines (rule 1's input). Tables are read in pass 2."""
    data = page.get_text("dict", sort=True)
    height = float(data.get("height") or 0.0)
    band_top, band_bottom = height * BAND_RATIO, height * (1.0 - BAND_RATIO)
    blocks: list[tuple[_Run, ...]] = []
    for block in data.get("blocks") or ():
        if block.get("type") != 0:        # an image block: the OCR branch's business
            continue
        runs: list[_Run] = []
        for line in block.get("lines") or ():
            spans = line.get("spans") or ()
            text = _normalize("".join(str(span.get("text") or "") for span in spans))
            if not text or not spans:
                continue
            origin = spans[0].get("origin") or (0.0, 0.0)
            bbox = tuple(float(v) for v in line.get("bbox") or (0.0, 0.0, 0.0, 0.0))
            direction = line.get("dir") or (1.0, 0.0)
            horizontal = (abs(float(direction[1])) <= DIRECTION_TOLERANCE
                          and float(direction[0]) > 0)
            in_band = height > 0 and (bbox[3] <= band_top or bbox[1] >= band_bottom)
            runs.append(_Run(
                text=text,
                key=line_key(text, origin),
                bbox=bbox,
                furniture_eligible=bool(in_band or not horizontal),
            ))
        if runs:
            blocks.append(tuple(runs))
    return _Page(number=number, blocks=tuple(blocks), tables=())


def _page_content(
    page: Any, number: int, furniture: frozenset[tuple[str, int, int]] = frozenset(),
) -> _Page:
    """One page's lines AND its tables, with page furniture already known (rule 3).

    Table DATA is read by :mod:`.table_grid` (``fill_empty`` gone, ``None`` kept,
    watermark fragments dropped at the grid layer) and rendered from the resolved
    grid; ``Table.to_markdown()`` is no longer on the data path at all. The furniture
    set has to be passed IN because it is a document-level fact — which is why
    :func:`_read` reads lines for every page before it reads a single cell.
    """
    from . import table_grid, table_header

    read = _page_runs(page, number)
    tables: list[_Table] = []
    for built in table_grid.page_tables(page, number=number, furniture=furniture):
        markdown = built.markdown(header_rows=table_header.header_rows_of(built)).strip()
        if markdown:
            tables.append(_Table(bbox=built.bbox, markdown=markdown))
    tables.sort(key=lambda item: item.bbox[1])
    return read._replace(tables=tuple(tables))


def _read(content: bytes, filename: str) -> tuple[_Page, ...]:
    """Every page of the PDF as :class:`_Page`, through the shared PyMuPDF door.

    TWO passes over the same open document: pass 1 reads positioned lines only, so
    :func:`_furniture` can decide what the pages PRINT; pass 2 reads the tables, which
    needs that answer because a cell has to be assembled without the stamp crossing
    it. One pass cannot do both — furniture is a property of the whole document.
    """
    from .pdf_ocr import open_pdf

    doc = open_pdf(content, filename)
    try:
        count = int(getattr(doc, "page_count", 0) or 0)
        runs = tuple(_page_runs(doc.load_page(index), index + 1) for index in range(count))
        furniture = _furniture(runs)
        return tuple(_page_content(doc.load_page(index), index + 1, furniture)
                     for index in range(count))
    finally:
        doc.close()


def furniture_keys(content: bytes, filename: str = "") -> frozenset[tuple[str, int, int]]:
    """Repetition keys the pages of this PDF PRINT rather than say (rule 1).

    The door :mod:`.table_grid` reads furniture through, so the watermark filter at
    the grid layer is this module's rule and not a second one. Degrades to an empty
    set — i.e. strips nothing — when PyMuPDF cannot read the document, exactly as
    :func:`clean_text_layer` degrades to the extractor's text.
    """
    from .pdf_ocr import open_pdf

    try:
        doc = open_pdf(content, filename)
    except Exception as exc:  # noqa: BLE001 — missing lib / encrypted / corrupt
        logger.warning("kb pdf furniture scan failed for %s (%s: %s) — nothing is "
                       "treated as page furniture", filename or "?",
                       type(exc).__name__, exc)
        return frozenset()
    try:
        return _furniture(tuple(
            _page_runs(doc.load_page(index), index + 1)
            for index in range(int(getattr(doc, "page_count", 0) or 0))))
    finally:
        doc.close()


def _furniture(pages: tuple[_Page, ...]) -> frozenset[tuple[str, int, int]]:
    """Repetition keys that the page prints rather than says (rule 1).

    A key qualifies when it is eligible (band or rotated), short, and present on
    ≥ :data:`REPEAT_MIN_PAGES` pages AND on at least half of them — "half" is what
    separates a template from a line that happens to recur in a long document.
    """
    seen: dict[tuple[str, int, int], set[int]] = defaultdict(set)
    for page in pages:
        for run in (run for block in page.blocks for run in block):
            if run.furniture_eligible and len(run.text) <= FURNITURE_MAX_CHARS:
                seen[run.key].add(page.number)
    total = len(pages)
    return frozenset(
        key for key, numbers in seen.items()
        if len(numbers) >= REPEAT_MIN_PAGES and len(numbers) * 2 >= total
    )


def _in_table(bbox: tuple[float, ...], tables: tuple[_Table, ...]) -> bool:
    """Does this line's centre fall inside one of the page's table bboxes?

    Centre, not overlap: a cell's text box may stick a point past a grid line, and
    dropping a line that is merely adjacent to the table would lose a caption.
    """
    x = (bbox[0] + bbox[2]) / 2
    y = (bbox[1] + bbox[3]) / 2
    return any(table.bbox[0] - 1 <= x <= table.bbox[2] + 1
               and table.bbox[1] - 1 <= y <= table.bbox[3] + 1 for table in tables)


def _toc_by_title(runs: list[_Run]) -> bool:
    """Is this a TAB-ALIGNED table of contents — literal title + numbered entries?

    Such a TOC leaves no dots in the text layer, so the only shape available is
    "line ends in nothing but a page number". That shape is weak on its own (half
    the clauses in a policy end in a figure), which is why the literal title has to
    be on the page too, and why :func:`_drop` applies the number-tail rule ONLY when
    this is what identified the page.
    """
    if not any(_fold(run.text) in TOC_TITLES for run in runs):
        return False
    return sum(1 for run in runs if _NUMBER_TAIL_RE.search(run.text)) >= TOC_MIN_ENTRIES


def _is_toc_page(runs: list[_Run]) -> bool:
    """Is this page a table of contents (rule 2)?

    Either enough dot-leader entries, or :func:`_toc_by_title`.
    """
    leaders = sum(1 for run in runs if _DOT_LEADER_RE.search(run.text))
    return leaders >= TOC_MIN_ENTRIES or _toc_by_title(runs)


def _drop(run: _Run, *, furniture: frozenset[tuple[str, int, int]], is_toc: bool,
          toc_numbers: bool = False) -> bool:
    """Is this line page furniture, a TOC entry, or a TOC title (rules 1 + 2)?

    ``toc_numbers`` gates the WEAK shape (a line ending in nothing but a number) on
    the page having been identified as a TOC *by its title* — the only reading where
    that shape is the entry. On a dot-leader TOC the entries are already removed by
    their own shape, so applying the number rule there as well would delete any real
    line that happens to end in a figure ("Mức phụ cấp tối đa là 450") whenever a
    short TOC shares a page with body text: silent content loss, which is the defect
    class this whole spec is closing.
    """
    if run.key in furniture or _DOT_LEADER_RE.search(run.text):
        return True
    if not is_toc:
        return False
    if toc_numbers and _NUMBER_TAIL_RE.search(run.text):
        return True
    return _fold(run.text) in TOC_TITLES


def _page_markdown(page: _Page, furniture: frozenset[tuple[str, int, int]]) -> str:
    """One page's kept text and tables, in reading order (rules 2 + 3).

    Tables are emitted at the vertical position they occupy, between the text
    blocks, each surrounded by a blank line so the Markdown table stands alone.
    """
    kept: list[tuple[_Run, ...]] = []
    for block in page.blocks:
        runs = tuple(run for run in block if not _in_table(run.bbox, page.tables))
        if runs:
            kept.append(runs)
    is_toc = _is_toc_page([run for block in kept for run in block])
    toc_numbers = is_toc and _toc_by_title([run for block in kept for run in block])
    parts: list[str] = []
    pending = list(page.tables)
    for block in kept:
        top = min(run.bbox[1] for run in block)
        while pending and pending[0].bbox[1] <= top:
            parts.append(f"\n{pending.pop(0).markdown}\n")
        lines = [run.text for run in block
                 if not _drop(run, furniture=furniture, is_toc=is_toc,
                              toc_numbers=toc_numbers)]
        if lines:
            parts.append("\n".join(lines))
    parts.extend(f"\n{table.markdown}\n" for table in pending)
    return _BLANK_RUN_RE.sub("\n\n", "\n".join(parts)).strip()


def clean_text_layer(content: bytes, filename: str, fallback: str) -> str:
    """A text-layer PDF → Markdown with page markers, furniture and TOC removed (R-9).

    ``fallback`` is the text the caller already has from Part A (pypdf): it is
    returned unchanged when PyMuPDF cannot read the document, when the cleanup is
    not possible, or when it would leave nothing behind — losing a document to a
    clean-up rule would be exactly the silent-wrong this spec is closing. Pure:
    no I/O beyond reading ``content``, no model, no config.
    """
    try:
        pages = _read(content, filename)
        furniture = _furniture(pages)
        bodies = [(page.number, _page_markdown(page, furniture)) for page in pages]
    except Exception as exc:  # noqa: BLE001 — missing lib / encrypted / corrupt page
        logger.warning("kb pdf text cleanup failed for %s (%s: %s) — keeping the "
                       "extractor's text", filename or "?", type(exc).__name__, exc)
        return fallback
    if not any(body for _, body in bodies):
        logger.warning("kb pdf text cleanup left no text for %s (%d pages, %d furniture "
                       "lines) — keeping the extractor's text", filename or "?",
                       len(bodies), len(furniture))
        return fallback
    blocks: list[str] = []
    for number, body in bodies:
        # The marker is emitted for EVERY page, including one left empty, so the
        # numbering of the merged document stays aligned with the original PDF —
        # the same contract :mod:`pdf_ocr` keeps for an OCR'd document.
        blocks.append(f"<!-- page: {number} -->")
        if body:
            blocks.append(body)
    markdown = "\n\n".join(blocks).strip()
    logger.info("kb pdf text cleanup %s: %d pages, %d furniture lines removed, "
                "%d chars (extractor gave %d)", filename or "?", len(bodies),
                len(furniture), len(markdown), len(fallback))
    return markdown


__all__ = [
    "BAND_RATIO", "DIRECTION_TOLERANCE", "FURNITURE_MAX_CHARS", "POSITION_TOLERANCE_PT",
    "REPEAT_MIN_PAGES", "TOC_MIN_ENTRIES", "TOC_TITLES", "clean_text_layer",
    "furniture_keys", "line_key",
]
