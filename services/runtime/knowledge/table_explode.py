"""Typed ROWS out of a table grid — R-1 / T-10 of ``docs/specs/kb-harness-wave-3.html``.

A table reached the KB as one ~4 KB text chunk, so answering *"phụ cấp của cấp 4,
nhóm 3, đi trên 31 ngày là bao nhiêu"* needed the model to join three passages and
read a grid out of Markdown. This module turns the grid into the row layer
``kb_table_row`` was created for: one row per (coordinate → value), the coordinate
taken from the header axes (:mod:`.table_header`), the value **verbatim**.

Three mechanisms, all deterministic (no LLM, no clock, no I/O):

1. **Merged cells are inherited along the axis the document drew, never sideways.**
   The value of a position with no cell of its own comes from
   :attr:`.table_grid.GridTable.resolved`, i.e. from the cell rect that covers it. A
   rate merged down every level is therefore readable on the level the employee asks
   about, while a level number can never leak into a rate column the way
   ``fill_empty`` made it.
2. **A list cell explodes into one row per item** — by bullet shape only
   (:data:`_BULLET_RE`: ``✓ • ▪ ●``, ``;``, a line-initial dash). An in-cell line
   break is *wrapping*, not structure (T-5 measured that ``<br>`` stands exactly where
   the source wraps), so it never splits a row. A comma list is split only when no
   piece carries a digit, so ``5,000,000`` is never shredded into three rows.
3. **A page-break row inherits the previous row's coordinate.** When a table carries
   onto the next page its key cell stays behind (doc 227 page 7 opens
   ``'' | '' | '✓ Lâm Đồng: …'``), so a data row whose key cells are all empty keeps
   the last coordinate seen — within the same stitched table, never across tables.

This module is also **where the grid provenance is declared** (:func:`payload`):
``grid_source=GRID_SOURCE_RAW``. T-5 made quarantine reachable only from that value,
so this one line is the "arm the gate" half of the ordering constraint — and it is
only correct because the grid handed over is :mod:`.table_grid`'s (``fill_empty``
gone, watermark stripped). Nothing else in the ingest path may pass ``raw_grid``.
"""
from __future__ import annotations

import logging
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any

from . import table_header, table_verify
from .table_header import HeaderSpec

if TYPE_CHECKING:  # pragma: no cover — typing only
    from .table_grid import GridTable

logger = logging.getLogger("agentos.knowledge.table_explode")

#: List structure INSIDE a cell: a tick/bullet glyph, a semicolon, or a line-initial
#: dash. Deliberately NOT ``<br>``/newline — those are wrapping.
_BULLET_RE = re.compile(r"[✓•▪●]|;|(?:\A|\n)[ \t]*[-–—]\s+")
#: Markers a cell needs before it is read as a list. One tick inside a sentence is
#: punctuation; two are a list.
MIN_LIST_MARKERS = 2
#: Shortest item worth a row of its own.
MIN_ITEM_CHARS = 2
#: Stripped from both ends of an item — never from inside it (the value is evidence).
ITEM_EDGE = " \t\n\r-–—•▪●✓;:,.“”\"'()"
#: Longest ``evidence_span`` stored per row: enough context for a citation, bounded so
#: one list cell cannot put a whole annex into every row.
EVIDENCE_MAX_CHARS = 400
#: Rows one table may produce. A ward list explodes into hundreds of rows legitimately;
#: beyond this the grid is not a table and the result is truncated LOUDLY.
MAX_ROWS_PER_TABLE = 2000

_KEY_SLUG_RE = re.compile(r"^[a-z0-9]+([._-][a-z0-9]+)*$")


@dataclass(frozen=True)
class TableRow:
    """One ``kb_table_row``: a coordinate, a verbatim value, its evidence."""

    keys: dict[str, str]
    value_text: str
    evidence_span: str
    row_ord: int
    page: int = 0

    def as_row(self) -> dict[str, Any]:
        """The payload shape :func:`.table_verify.upsert_table` takes."""
        return {"keys": dict(self.keys), "value_text": self.value_text,
                "evidence_span": self.evidence_span, "row_ord": self.row_ord}


@dataclass(frozen=True)
class ExplodedTable:
    """One stitched table: its header, its rows, its verdict and its Markdown."""

    header: HeaderSpec
    rows: tuple[TableRow, ...]
    verdict: table_verify.TableVerdict
    markdown: str
    pages: tuple[int, ...] = ()
    truncated: bool = False
    stripped_lines: int = 0
    axes: tuple[dict[str, Any], ...] = field(default_factory=tuple)

    @property
    def status(self) -> str:
        return self.verdict.status()


def _text(value: str | None) -> str:
    """One folding rule for the whole layer: :func:`.table_verify.fold`.

    Whitespace and PyMuPDF's in-cell ``<br>`` collapse, nothing else — the value is
    evidence, so case and accents must survive (the gate compares a cell with the
    source on exactly these terms).
    """
    return table_verify.fold(value)


def split_items(text: str) -> tuple[str, ...]:
    """A cell → its list items, each a VERBATIM slice (see mechanism 2)."""
    raw = str(text or "")
    if len(_BULLET_RE.findall(raw)) < MIN_LIST_MARKERS:
        return (_text(raw),) if _text(raw) else ()
    items: list[str] = []
    for piece in _BULLET_RE.split(raw):
        item = _text(piece).strip(ITEM_EDGE)
        if len(item) < MIN_ITEM_CHARS:
            continue
        parts = [p.strip(ITEM_EDGE) for p in item.split(", ")]
        if len(parts) > 1 and not any(ch.isdigit() for p in parts for ch in p):
            items.extend(p for p in parts if len(p) >= MIN_ITEM_CHARS)
        else:
            items.append(item)
    return tuple(items) or ((_text(raw),) if _text(raw) else ())


def _evidence(cell: str) -> str:
    """A bounded, verbatim prefix of the cell the row was read from."""
    text = _text(cell)
    if len(text) <= EVIDENCE_MAX_CHARS:
        return text
    cut = text[:EVIDENCE_MAX_CHARS]
    return cut.rsplit(" ", 1)[0] if " " in cut else cut


def make_table_key(reference: str, *, page: int, index: int) -> str:
    """A ``kb_table.table_key``: ``tbl-<reference>-p<page>-<index>``.

    Built here so every producer (ingest, and the manual entry surface of T-16) uses
    one convention and satisfies the column's own CHECK
    (``^[a-z0-9]+([._-][a-z0-9]+)*$``) — §3.2: a production identifier carries no use
    case, so the reference is the document's id, never its title.
    """
    key = f"tbl-{table_header.slug(str(reference))}-p{int(page)}-{int(index)}"
    if not _KEY_SLUG_RE.match(key):  # pragma: no cover — slug() guarantees the shape
        raise ValueError(f"table_key {key!r} does not satisfy kb_table's CHECK")
    return key


def _key_values(
    part: GridTable, row: int, header: HeaderSpec, carry: dict[str, str],
) -> tuple[dict[str, str], bool]:
    """This row's coordinate, inheriting the previous one when it is a page-break."""
    values: dict[str, str] = {}
    for axis in header.axes:
        column = axis.get("column")
        if column is None:
            continue
        cells = part.resolved[row]
        value = _text(cells[column] if column < len(cells) else "")
        if value:
            values[str(axis["key"])] = value
    if values:
        return values, False
    return dict(carry), bool(carry)


def explode(
    parts: Sequence[GridTable], header: HeaderSpec | None = None,
) -> tuple[tuple[TableRow, ...], bool]:
    """Every (coordinate → value) row of one stitched table. Returns ``(rows, truncated)``.

    ``parts`` is one table's pages, in order (:func:`.table_grid.continuation_parts`);
    ``header`` defaults to the first part's. A value column whose cell IS the row's
    key cell (the same rect, a key merged sideways — doc 227 page 8 draws its labels
    that way) is skipped rather than emitted as a value of itself.
    """
    if not parts:
        return (), False
    spec = header or table_header.describe(parts[0])
    rows: list[TableRow] = []
    carry: dict[str, str] = {}
    truncated = False
    for index, part in enumerate(parts):
        start = spec.header_rows if index == 0 else table_header.header_rows_of(part)
        for r in range(start, len(part.resolved)):
            keys, inherited = _key_values(part, r, spec, carry)
            if keys and not inherited:
                carry = dict(keys)
            key_rects = {part.origins[r][c] for c in spec.key_columns
                         if c < len(part.origins[r]) and part.origins[r][c] is not None}
            for column in spec.value_columns:
                if column >= len(part.resolved[r]):
                    continue
                rect = part.origins[r][column] if column < len(part.origins[r]) else None
                if rect is not None and rect in key_rects:
                    continue        # the coordinate itself, merged across columns
                cell = part.resolved[r][column]
                if not _text(cell):
                    continue
                coordinate = {**keys, **spec.column_keys(column)}
                for item in split_items(str(cell)):
                    if len(rows) >= MAX_ROWS_PER_TABLE:
                        truncated = True
                        logger.warning(
                            "kb table explode hit the %d row cap on page %d — the "
                            "remaining cells are NOT stored", MAX_ROWS_PER_TABLE,
                            part.page)
                        return tuple(rows), truncated
                    rows.append(TableRow(
                        keys=coordinate, value_text=item,
                        evidence_span=_evidence(str(cell)), row_ord=len(rows),
                        page=part.page))
    return tuple(rows), truncated


def _merge_verdicts(
    verdicts: Sequence[table_verify.TableVerdict], offsets: Sequence[int],
) -> table_verify.TableVerdict:
    """One verdict for a stitched table, finding rows renumbered onto the whole grid."""
    findings: list[table_verify.Finding] = []
    for verdict, offset in zip(verdicts, offsets):
        findings.extend(
            f._replace(row=f.row + offset) if f.row >= 0 else f for f in verdict.findings)
    return table_verify.TableVerdict(
        grid_source=table_verify.GRID_SOURCE_RAW, findings=tuple(findings),
        cells=sum(v.cells for v in verdicts), rows=sum(v.rows for v in verdicts),
        truncated=any(v.truncated for v in verdicts),
    )


def payload(
    parts: Sequence[GridTable], *, sources: Mapping[int, str],
) -> ExplodedTable:
    """Read one stitched table end to end: header → rows → **armed** verdict.

    ``sources`` maps a page number to that page's text; each part is verified against
    its OWN page, because the substring law compares a cell with the text it was read
    from. This is the single call site that declares
    ``grid_source=GRID_SOURCE_RAW`` — see the module docstring.
    """
    if not parts:
        raise ValueError("payload() needs at least one grid part")
    spec = table_header.describe(parts[0])
    rows, truncated = explode(parts, spec)
    verdicts: list[table_verify.TableVerdict] = []
    offsets: list[int] = []
    offset = 0
    for index, part in enumerate(parts):
        verdicts.append(table_verify.verify_grid(
            part.grid, source_text=sources.get(part.page, ""),
            grid_source=table_verify.GRID_SOURCE_RAW,
            measure_columns=spec.measure_columns, measure_kind=spec.measure_kind,
            header_rows=spec.header_rows if index == 0 else 0))
        offsets.append(offset)
        offset += part.row_count
    markdown = "\n\n".join(
        part.markdown(header_rows=spec.header_rows if index == 0 else 0)
        for index, part in enumerate(parts))
    return ExplodedTable(
        header=spec, rows=rows, verdict=_merge_verdicts(verdicts, offsets),
        markdown=markdown, pages=tuple(part.page for part in parts),
        truncated=truncated,
        stripped_lines=sum(part.stripped_lines for part in parts),
        axes=_completed_axes(spec, rows),
    )


def _completed_axes(
    spec: HeaderSpec, rows: Sequence[TableRow],
) -> tuple[dict[str, Any], ...]:
    """``spec.axes`` with each key axis's values completed from the rows produced.

    :func:`.table_header.describe` reads ONE grid, so a table carried across a page
    break would otherwise declare only the coordinates printed on its first page
    (measured: doc 227's group list declared ``Nhóm 1, Nhóm 2`` and dropped
    ``Nhóm 3``, which lives on page 7). The axis a consumer reads must list every
    coordinate the table actually has.
    """
    axes: list[dict[str, Any]] = []
    for axis in spec.axes:
        if axis.get("column") is None:
            axes.append(dict(axis))
            continue
        values = list(axis.get("values") or ())
        for row in rows:
            value = row.keys.get(str(axis["key"]), "")
            if value and value not in values:
                values.append(value)
        axes.append({**axis, "values": values})
    return tuple(axes)


__all__ = [
    "EVIDENCE_MAX_CHARS", "ITEM_EDGE", "MAX_ROWS_PER_TABLE", "MIN_ITEM_CHARS",
    "MIN_LIST_MARKERS", "ExplodedTable", "TableRow", "explode", "make_table_key",
    "payload", "split_items",
]
