"""Raw, watermark-free table GRIDS for KB ingest — R-1 / T-10 of
``docs/specs/kb-harness-wave-3.html``.

What was broken (measured, not assumed)
---------------------------------------
``pdf_text`` read every table through ``Table.to_markdown()``, whose PyMuPDF default
is ``fill_empty=True``: *"cell content None is replaced by values above/left"*. The
copy runs left→right FIRST, so the annex row of doc 227 written ``|4|…|…|`` reached
the KB as ``|4|4|4|4|4|4|`` — the employee's *level* presented as four rates. The real
rates were never missing from the PDF: they sit in cells that are **merged
vertically** across every level (measured: one cell ``y118-511`` per rate column,
holding ``200.000 / 160.000 / 180.000 / 150.000``).

Switching to the raw grid alone does not fix the document, which T-5 proved on the
real corpus: 286 findings survive the flip and **5 of doc 227's 6 tables still fail**
the substring law. Every one of those 14 cells carries a fragment of the portal's
download stamp — ``600.000 ail``, ``8.000.000 :04``, ``700.000 FP P2 2`` — because a
cell's rect clips the rotated stamp drawn across the page body, and
``extract_cells`` admits any glyph with >50 % of its box inside the cell.

So this module reads a table in three deterministic steps, all geometry, no meaning:

1. **Strip page furniture at the GRID layer.** ``extract_cells`` walks
   ``extractRAWDICT()`` blocks → lines → spans; the ONLY thing added here is one
   filter: skip a line whose repetition key is in :func:`.pdf_text.furniture_keys`.
   That is rule 1 of :mod:`.pdf_text` — the rule that already removes the same stamp
   from body text — applied one layer deeper; no second notion of "watermark" is
   minted. Verified on doc 227: a hand-assembled cell is byte-identical to
   ``extract_cells`` on 109/109 cells when the filter is off, and the filter changes
   exactly the 14 cells that were failing.
2. **Keep ``None`` as ``None``** (:attr:`GridTable.grid`) — an empty cell is DATA, and
   the gate in :mod:`.table_verify` needs the un-filled grid to be able to say the
   table is clean.
3. **Resolve merges by GEOMETRY** (:attr:`GridTable.resolved`): a position with no
   cell of its own takes the text of the cell rect that *covers* it, found with
   PyMuPDF's own containment rule (``x0 <= mid < x1``, ``Table.extract``'s
   ``char_in_bbox``). This is the opposite of ``fill_empty``: a value spreads only
   where the document's own cell boundaries say it spreads, so a level number can
   never leak into a rate column, while the rate merged across all levels is
   readable on every row.

The rendered Markdown (:func:`render_markdown`) is built from the RESOLVED grid, so
the chunk an employee's question retrieves carries the rate on the row it belongs to.
The gate and the row exploder read the RAW grid.
"""
from __future__ import annotations

import logging
import re
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

logger = logging.getLogger("agentos.knowledge.table_grid")

#: PyMuPDF's own rule for "this glyph belongs to this cell", taken from
#: ``Table.extract.char_in_bbox`` — the entry point R-1 names: the glyph's MIDPOINT
#: must lie in the cell. The other rule in the same library, ``extract_cells``'s
#: ">50 % of the glyph box inside", drops a Vietnamese diacritic drawn as its own
#: glyph above the base letter whenever that glyph straddles a horizontal grid line:
#: measured on the corpus, ``Hạng mục xây dựng cơ bản`` reached the cell as
#: ``Hạng mục xy dựng cơ bn``, which then fails the gate's substring law for a
#: defect the document does not have. Midpoint containment took the failing tables of
#: the six worst documents from 47/182 to 17/182 and changed nothing on doc 227.
CHAR_IN_CELL_BY_MIDPOINT = True

#: Glyphs ``extract_cells`` substitutes with a space when they fall outside the cell.
WHITE_SPACES = " \t\n\r\f\v\u00a0"

#: Two grid lines closer than this are ONE column (or row) boundary. Measured on doc
#: 227 page 8, whose table draws its verticals twice 5–6 pt apart, producing three
#: phantom columns that split a label from its own value. Body text at 9 pt needs
#: ~5 pt per digit, so a column this narrow cannot hold a value in the first place.
MIN_BAND_PT = 8.0

#: Cell text joiner inside a rendered Markdown cell — PyMuPDF's own encoding of an
#: in-cell line break, which :func:`.table_verify.fold` already folds like whitespace.
MD_BREAK = "<br>"

#: A continuation part must start no further than this from the previous part's left
#: and right edge to be the same table carried onto the next page.
COLUMN_ALIGN_TOLERANCE_PT = 3.0

#: Longest merged cell that is REPEATED into the rows it covers when rendering
#: Markdown. A rate (``150.000``) repeated onto its level's row is the whole fix: the
#: employee's row finally carries the number. A 900-character note merged down the
#: same grid (doc 227 page 5 draws three) carries no extra information on the second
#: row and multiplied the stored chunk 2.1× when measured, so it is rendered ONCE —
#: on the row the document drew it — and left empty below, which is how the page
#: itself reads. The DATA layer is unaffected: :mod:`.table_explode` reads
#: :attr:`GridTable.resolved`, so a row-level lookup still finds the note for every
#: level it covers.
MARKDOWN_SPAN_MAX_CHARS = 120

_WS_RUN_RE = re.compile(r"\s+")


@dataclass(frozen=True)
class GridTable:
    """One table, read off one page, in the three shapes the pipeline needs.

    ``grid`` is what the GATE reads: row-major, ``None`` wherever the document has no
    cell of its own (a merge continuation or a hole), ``""`` for a cell that exists
    and is empty — that distinction is the whole mechanism behind merge resolution.
    ``resolved`` is the same grid with every ``None`` replaced by the text of the cell
    that covers it, and ``origins`` records WHICH cell rect each position came from,
    so a consumer can tell "this row's key, repeated" from "a value of its own".
    """

    page: int
    bbox: tuple[float, float, float, float]
    grid: tuple[tuple[str | None, ...], ...]
    resolved: tuple[tuple[str | None, ...], ...]
    origins: tuple[tuple[tuple[float, float, float, float] | None, ...], ...]
    pymupdf_header_rows: int
    stripped_lines: int = 0
    folded_cells: int = 0

    @property
    def row_count(self) -> int:
        return len(self.grid)

    @property
    def col_count(self) -> int:
        return max((len(row) for row in self.grid), default=0)

    @property
    def empty(self) -> bool:
        """No cell anywhere carries text (a ruled but blank layout box)."""
        return not any(cell for row in self.resolved for cell in row)

    @property
    def display(self) -> tuple[tuple[str | None, ...], ...]:
        """The grid as it is RENDERED: merged values spread, merged prose not.

        See :data:`MARKDOWN_SPAN_MAX_CHARS`. Every cell here is either the document's
        own cell or a short value the document merged over this position — never
        text invented or moved sideways.
        """
        out: list[tuple[str | None, ...]] = []
        for raw_row, resolved_row in zip(self.grid, self.resolved):
            row: list[str | None] = []
            for index, value in enumerate(raw_row):
                filled = resolved_row[index] if index < len(resolved_row) else None
                if value is not None:
                    row.append(value)
                elif filled and len(filled) <= MARKDOWN_SPAN_MAX_CHARS:
                    row.append(filled)
                else:
                    row.append("")
            out.append(tuple(row))
        return tuple(out)

    def markdown(self, *, header_rows: int = 1) -> str:
        """This table as a Markdown block, rendered from :attr:`display`."""
        return render_markdown(self.display, header_rows=header_rows)


# ── cell text: extract_cells + one filter ────────────────────────────────────

def _outside(bbox: Sequence[float], cell: Sequence[float]) -> bool:
    """``extract_cells``'s own rejection test, verbatim."""
    return bool(bbox[0] > cell[2] or bbox[2] < cell[0]
                or bbox[1] > cell[3] or bbox[3] < cell[1])


def _span_text(span: dict[str, Any], cell: Sequence[float]) -> str:
    """The part of one span that lies inside ``cell`` (:data:`CHAR_IN_CELL_BY_MIDPOINT`).

    A glyph outside the cell contributes a SPACE when it is whitespace — the same
    concession ``extract_cells`` makes, so a word broken across a cell border does
    not lose its separator.
    """
    out: list[str] = []
    for char in span.get("chars") or ():
        box = char["bbox"]
        hmid, vmid = (box[0] + box[2]) / 2, (box[1] + box[3]) / 2
        if cell[0] <= hmid < cell[2] and cell[1] <= vmid < cell[3]:
            out.append(char["c"])
        elif char["c"] in WHITE_SPACES:
            out.append(" ")
    return "".join(out)


def _line_text(line: dict[str, Any]) -> str:
    """The whole line's text — the form the repetition key is computed on."""
    return "".join(char["c"] for span in line.get("spans") or ()
                   for char in span.get("chars") or ())


def _is_furniture(line: dict[str, Any], furniture: frozenset[tuple[str, int, int]]) -> bool:
    """Is this line one the PAGE prints rather than says (``pdf_text`` rule 1)?

    The key is built by :func:`.pdf_text.line_key`, the one definition of "the same
    line in the same place", so a stamp identified on the text layer is the same
    stamp here. Measured on doc 227: 3/3 lines of the page-5 stamp match by key with
    no position drift between ``get_text("dict")`` and ``extractRAWDICT()``.
    """
    from .pdf_text import line_key

    if not furniture:
        return False
    spans = line.get("spans") or ()
    origin = (spans[0].get("origin") if spans else None) or (0.0, 0.0)
    return line_key(_line_text(line), origin) in furniture


def _cell_text(
    rawdict: dict[str, Any], cell: Sequence[float],
    *, furniture: frozenset[tuple[str, int, int]],
) -> tuple[str, int]:
    """Text of one cell rect, minus any furniture line. Returns ``(text, skipped)``.

    The loop is ``pymupdf.table.extract_cells``'s plain-text branch (1.28.2) with the
    furniture filter inserted at line level — same blocks, same bbox tests, same
    ``"\\n"`` between lines, same >50 % glyph rule. Markdown styling is deliberately
    NOT reproduced: the ``**bold**`` a header cell gets under ``markdown=True`` is the
    library's word, not the document's, and the gate would read it as debris.
    """
    text = ""
    skipped = 0
    for block in rawdict.get("blocks") or ():
        if block.get("type") != 0 or _outside(block["bbox"], cell):
            continue
        for line in block.get("lines") or ():
            if _outside(line["bbox"], cell):
                continue
            if _is_furniture(line, furniture):
                skipped += 1
                continue
            if text:
                text += "\n"
            for span in line.get("spans") or ():
                if _outside(span["bbox"], cell):
                    continue
                piece = _span_text(span, cell)
                if piece:
                    text += piece
    return text.strip(), skipped


# ── grid geometry ────────────────────────────────────────────────────────────

def _bands(starts: Sequence[float], end: float) -> tuple[float, ...]:
    """Grid-line coordinates with doubled lines collapsed (:data:`MIN_BAND_PT`)."""
    bounds: list[float] = []
    for value in sorted(starts):
        if not bounds or value - bounds[-1] >= MIN_BAND_PT:
            bounds.append(float(value))
    if not bounds:
        return ()
    if end - bounds[-1] < MIN_BAND_PT and len(bounds) > 1:
        bounds.pop()
    return tuple(bounds) + (float(end),)


def _at(bounds: tuple[float, ...], index: int) -> float:
    """Midpoint of band ``index`` — where a position is sampled from."""
    return (bounds[index] + bounds[index + 1]) / 2


def _band_of(bounds: tuple[float, ...], value: float) -> int:
    """Index of the band ``value`` falls in, clamped into range."""
    for index in range(len(bounds) - 1):
        if bounds[index] <= value < bounds[index + 1]:
            return index
    return 0 if value < bounds[0] else len(bounds) - 2


def _place_leftovers(
    cells: list[tuple[float, ...]], placed: set[tuple[float, ...]],
    text_of: Any, grid: list[tuple[str | None, ...]],
    resolved: list[tuple[str | None, ...]], xs: tuple[float, ...],
    ys: tuple[float, ...],
) -> int:
    """Fold a cell no sampled position claimed into the position it covers.

    ``find_tables`` can return OVERLAPPING rects on a layout with nested or doubled
    rules; when two of them cover one sampled position only one is read, and the
    other's text would simply be gone — 322 cells across 23 documents of the CI
    corpus, measured. Dropping them is the silent-wrong this spec exists to close, so
    the text is appended to the position containing the cell's own midpoint, with the
    SAME ``"\\n"`` joiner a multi-line cell already uses. The result is loud rather
    than lossy: if the concatenation is not how the page reads, the gate's substring
    law holds the table and a human sees it in the quarantine worklist.
    """
    folded = 0
    for rect in cells:
        if rect in placed:
            continue
        text = text_of(rect)[0]
        if not text:
            continue
        folded += 1
        r = _band_of(ys, (rect[1] + rect[3]) / 2)
        c = _band_of(xs, (rect[0] + rect[2]) / 2)
        for target in (grid, resolved):
            row = list(target[r])
            if c < len(row):
                row[c] = f"{row[c]}\n{text}" if row[c] else text
                target[r] = tuple(row)
    return folded


def grid_table(
    table: Any, *, page: int, furniture: frozenset[tuple[str, int, int]] = frozenset(),
) -> GridTable | None:
    """One PyMuPDF ``Table`` → :class:`GridTable`, or ``None`` when it has no cells.

    The grid is built from the CELL RECTS rather than from ``Table.rows``: doubled
    grid lines (:data:`MIN_BAND_PT`) have to collapse before a position can be
    sampled, and the raw/resolved/origins triple needs the rect anyway. A position
    belongs to the rect that contains its band midpoint — PyMuPDF's own containment
    rule — and is RAW only when that rect starts in this band and column, which is
    exactly "the document drew a cell here".
    """
    cells = [tuple(float(v) for v in c) for c in (table.cells or ()) if c is not None]
    if not cells:
        return None
    xs = _bands([c[0] for c in cells], max(c[2] for c in cells))
    ys = _bands([c[1] for c in cells], max(c[3] for c in cells))
    if len(xs) < 2 or len(ys) < 2:
        return None
    rawdict = table.textpage.extractRAWDICT()
    cache: dict[tuple[float, ...], tuple[str, int]] = {}

    def text_of(rect: tuple[float, ...]) -> tuple[str, int]:
        if rect not in cache:
            cache[rect] = _cell_text(rawdict, rect, furniture=furniture)
        return cache[rect]

    grid: list[tuple[str | None, ...]] = []
    resolved: list[tuple[str | None, ...]] = []
    origins: list[tuple[tuple[float, float, float, float] | None, ...]] = []
    placed: set[tuple[float, ...]] = set()
    stripped = 0
    for r in range(len(ys) - 1):
        ymid = _at(ys, r)
        raw_row: list[str | None] = []
        res_row: list[str | None] = []
        org_row: list[tuple[float, float, float, float] | None] = []
        for c in range(len(xs) - 1):
            xmid = _at(xs, c)
            rect = next((cell for cell in cells
                         if cell[0] <= xmid < cell[2] and cell[1] <= ymid < cell[3]), None)
            if rect is None:
                raw_row.append(None)
                res_row.append(None)
                org_row.append(None)
                continue
            text, skipped = text_of(rect)
            stripped += skipped
            placed.add(rect)
            # The rect already contains this band's midpoint, so it cannot start
            # after the band; "own" is therefore decided by its TOP-LEFT not lying
            # in an earlier band. The tolerance is one collapsed grid line, so a
            # cell drawn against a doubled border still owns its own position.
            own = (rect[0] >= xs[c] - MIN_BAND_PT
                   and rect[1] >= ys[r] - MIN_BAND_PT)
            raw_row.append(text if own else None)
            res_row.append(text)
            org_row.append(rect)  # type: ignore[arg-type]
        grid.append(tuple(raw_row))
        resolved.append(tuple(res_row))
        origins.append(tuple(org_row))
    unplaced = _place_leftovers(cells, placed, text_of, grid, resolved, xs, ys)
    if unplaced:
        logger.warning("kb table grid on page %d folded %d overlapping cell(s) into "
                       "the position they cover (%d×%d bands) — the text is kept and "
                       "the gate decides, nothing is dropped",
                       page, unplaced, len(ys) - 1, len(xs) - 1)
    header = getattr(table, "header", None)
    return GridTable(
        page=page, bbox=tuple(float(v) for v in table.bbox),  # type: ignore[arg-type]
        grid=tuple(grid), resolved=tuple(resolved), origins=tuple(origins),
        pymupdf_header_rows=(
            0 if header is None or getattr(header, "external", False) else 1),
        stripped_lines=stripped, folded_cells=unplaced,
    )


def page_tables(
    page: Any, *, number: int, furniture: frozenset[tuple[str, int, int]] = frozenset(),
) -> tuple[GridTable, ...]:
    """Every non-empty table on one page, top to bottom."""
    found = []
    for table in page.find_tables().tables:
        built = grid_table(table, page=number, furniture=furniture)
        if built is not None and not built.empty:
            found.append(built)
    return tuple(sorted(found, key=lambda t: t.bbox[1]))


def document_tables(content: bytes, filename: str = "") -> tuple[GridTable, ...]:
    """Every table of a PDF, with the document's page furniture already stripped.

    Furniture is a DOCUMENT-level fact (a line repeated on ≥3 pages and on at least
    half of them), so it must be known before any cell is read — which is why the
    text path in :mod:`.pdf_text` reads lines first and tables second, and why this
    convenience entry does the same two passes.
    """
    from .pdf_ocr import open_pdf
    from .pdf_text import furniture_keys

    furniture = furniture_keys(content, filename)
    doc = open_pdf(content, filename)
    try:
        out: list[GridTable] = []
        for index in range(int(getattr(doc, "page_count", 0) or 0)):
            out.extend(page_tables(doc.load_page(index), number=index + 1,
                                   furniture=furniture))
        return tuple(out)
    finally:
        doc.close()


def continuation_parts(tables: Sequence[GridTable]) -> tuple[tuple[GridTable, ...], ...]:
    """Group tables into parts of the SAME table carried across a page break.

    A part continues the previous one when it is on a later page, has the same column
    count, its left and right edges align within
    :data:`COLUMN_ALIGN_TOLERANCE_PT`, and its first row's first cell is **empty** —
    the signature of a key cell that stayed behind on the previous page (measured:
    doc 227 page 7 opens ``'' | '' | '✓ Lâm Đồng: …'``, continuing the page-6 grid).
    A continuation row is where :func:`.table_explode.explode`'s key inheritance
    applies, so getting this grouping wrong loses the row's coordinate, never
    invents one.
    """
    groups: list[list[GridTable] ] = []
    for table in tables:
        if groups and _continues(groups[-1][-1], table):
            groups[-1].append(table)
        else:
            groups.append([table])
    return tuple(tuple(group) for group in groups)


def _continues(previous: GridTable, table: GridTable) -> bool:
    first = table.resolved[0] if table.resolved else ()
    return bool(
        table.page > previous.page
        and table.col_count == previous.col_count
        and abs(table.bbox[0] - previous.bbox[0]) <= COLUMN_ALIGN_TOLERANCE_PT
        and abs(table.bbox[2] - previous.bbox[2]) <= COLUMN_ALIGN_TOLERANCE_PT
        and first and not (first[0] or "").strip())


# ── rendering ────────────────────────────────────────────────────────────────

def _md_cell(value: str | None) -> str:
    """One cell for a Markdown row: in-cell breaks as ``<br>``, pipes escaped.

    Byte-compatible with ``Table.to_markdown()``'s cell rendering (``"\\n"`` →
    ``MD_BREAK``, no padding around the pipes), so replacing the renderer does not
    move a single character of an already-ingested table's text — only the VALUES
    change, and only where ``fill_empty`` had invented them.
    """
    text = _WS_RUN_RE.sub(" ", (value or "").replace("\n", MD_BREAK)).strip()
    return text.replace("|", r"\|")


def render_markdown(
    rows: Sequence[Sequence[str | None]], *, header_rows: int = 1,
) -> str:
    """GitHub-flavoured Markdown for a grid — NO cell invented, none filled sideways.

    Rendered from the resolved grid, so a merged value appears on every row it covers
    and an empty cell stays empty. The alignment row is emitted after the FIRST row
    (GFM allows exactly one header row); further header tiers are ordinary rows, which
    keeps the block valid Markdown while leaving every label where the document put
    it. ``header_rows`` only decides whether the first row is treated as a header at
    all — a continuation part (0) gets no alignment row, so its rows cannot be read
    as column names. An empty header cell stays EMPTY: ``to_markdown()`` fills it with
    ``Col3``, a name the document does not contain and the gate would read as debris.
    """
    width = max((len(row) for row in rows), default=0)
    if not width:
        return ""
    lines: list[str] = []
    for index, row in enumerate(rows):
        cells = [_md_cell(row[i] if i < len(row) else None) for i in range(width)]
        lines.append("|" + "|".join(cells) + "|")
        if index == 0 and header_rows > 0:
            lines.append("|" + "|".join(["---"] * width) + "|")
    return "\n".join(lines)


__all__ = [
    "CHAR_IN_CELL_BY_MIDPOINT", "COLUMN_ALIGN_TOLERANCE_PT", "MARKDOWN_SPAN_MAX_CHARS",
    "MD_BREAK", "MIN_BAND_PT",
    "WHITE_SPACES", "GridTable", "continuation_parts", "document_tables",
    "grid_table", "page_tables", "render_markdown",
]
