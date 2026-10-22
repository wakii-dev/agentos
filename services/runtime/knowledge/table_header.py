"""Multi-tier table headers → axes, measure and unit — R-1 / T-10 of
``docs/specs/kb-harness-wave-3.html``.

The question R-1 exists to answer is ``rate(cấp, kỳ hạn, nhóm)``: three coordinates,
written in doc 227 as three stacked header rows over one stub column. A one-tier
table is the same shape with one coordinate, so there is ONE code path here and no
branch on "simple vs complex table".

How many leading rows are header (measured, not delegated)
----------------------------------------------------------
PyMuPDF answers this with ``Table.header.external``, and on doc 227 it is wrong for
exactly the tables that matter: the two annex grids report ``external=True`` (it took
the caption line above the table for the header), which would make the real header
row — ``STT | Nhóm | Địa bàn`` — a data row. So the count is derived from the grid
itself, from two facts that are both geometry:

* the **row span of the stub cell**: the cell at the top-left corner of a grid with a
  multi-tier header is drawn tall, covering every header row (doc 227 page 5:
  ``Cấp cán bộ`` covers 3 bands, page 4 the same, the annex lists cover 1);
* the **shape of the row**: a header row carries ≥ :data:`HEADER_MIN_LABELS` labels
  and not one cell that :func:`.faq_gate._numeric` can read as a number. That is what
  separates a header tier from the first data row, and what keeps a page-break
  continuation (doc 227 page 7 opens ``'' | '' | '✓ Lâm Đồng: …'``) from being read
  as column names.

Which columns are the coordinate and which are measured
-------------------------------------------------------
A **key column** is one whose header label is the same in every tier (a tall stub
cell) *and* which has a cell of its own on every data row. The second half matters:
on doc 227 page 4 the prose column ``Chi phí từ nơi đi/nơi đến`` also has a header
spanning all three tiers, but its data is one merged cell covering every level — it
is measured, not a coordinate. When no column qualifies (a one-tier table), the keys
are the leading columns up to and including the first one that is not an ordinal
(:data:`.sheet_markdown.ORDINAL_COLUMNS`), so ``STT | Nhóm | Địa bàn`` is keyed by
``Nhóm`` and never by the row number — R-3's rule, read from the module that owns it.

Rule (b) of the gate, and why it is declared conservatively
-----------------------------------------------------------
:mod:`.table_verify` rule (b) flags a cell a *declared* measure column cannot read as
a number. Declaring "every column whose label carries a unit" was measured against
doc 227 and it is wrong: page 5's ``Tiền ở … / Từ 31 ngày trở lên (VNĐ/tháng)``
column legitimately holds a merged prose note (``Áp dụng định mức tính theo ngày …``,
75 chars — inside the rule's own 80-char prose cut-off), so a label-declared column
would quarantine the very table this task exists to publish. A column is therefore
declared measured only when it carries a unit AND every non-empty value in it reads
as a number; the gate then re-checks that claim against the RAW grid. See
``docs/_handoff/kb-harness-wave-3-stage-2-t10-done.md`` for what this leaves open.
"""
from __future__ import annotations

import re
import unicodedata
from collections.abc import Sequence
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from .faq_gate import _numeric as _parse_numeric
from .sheet_markdown import ORDINAL_COLUMNS
from .faq_clean_rules import fold_label

if TYPE_CHECKING:  # pragma: no cover — typing only, keeps this module grid-agnostic
    from .table_grid import GridTable

#: Most leading rows that may be read as header tiers. Three is what doc 227's annex
#: uses (measure › kỳ hạn › nhóm); a fourth is admitted for a titled grid, and
#: anything deeper is a document whose head is data.
MAX_HEADER_ROWS = 4

#: Labels a row needs before it can be a header tier. One label is a caption or a
#: page-break remnant, not a set of column names.
HEADER_MIN_LABELS = 2

#: Axis name for the TOP tier when it varies: its labels say WHAT is measured
#: (``Phụ cấp công tác (VNĐ/ngày)`` vs ``Tiền ở tại nơi Công tác``), so the axis is
#: the choice between measures rather than a dimension of one.
MEASURE_AXIS_NAME = "Mục"
#: Axis name for a deeper tier the document gives no name of its own. The VALUES are
#: what a reader and an ask-back use ("Nhóm 1; Nhóm 2 hay Nhóm 3?"), so a positional
#: name is honest here and never invents a dimension the document does not state.
TIER_AXIS_NAME = "Tầng {n}"
#: Axis name for a key column whose own header cell is empty (doc 227 page 8).
KEY_AXIS_NAME = "Khoá"

#: Units a header may declare, folded. ``ngày``/``tháng`` appear as denominators
#: (``VNĐ/ngày``) and are kept so the unit is stored as written.
_UNIT_RE = re.compile(
    r"(vnđ|vnd|đồng|dong|usd|%)\s*(?:/\s*(ngày|ngay|tháng|thang|giờ|gio|người|nguoi|km))?",
    re.IGNORECASE)
_DATE_RE = re.compile(r"^\d{1,2}[/-]\d{1,2}[/-]\d{2,4}$")
_SLUG_RE = re.compile(r"[^a-z0-9]+")
_WS_RUN_RE = re.compile(r"\s+")

AXIS_KIND_ENUM = "enum"
AXIS_KIND_RANGE = "range"
AXIS_KIND_DATE = "date"


@dataclass(frozen=True)
class HeaderSpec:
    """What the header of one grid declares. Pure data — no I/O, no model."""

    header_rows: int
    labels: tuple[tuple[str, ...], ...]
    key_columns: tuple[int, ...]
    value_columns: tuple[int, ...]
    tier_rows: tuple[int, ...]
    axes: tuple[dict[str, Any], ...]
    measure: str | None
    unit: str | None
    measure_kind: str | None
    measure_columns: tuple[int, ...]

    def axis_name(self, index: int) -> str:
        return str(self.axes[index]["name"]) if 0 <= index < len(self.axes) else ""

    def key_axis_for(self, column: int) -> dict[str, Any] | None:
        """The axis describing key column ``column``, if it is one."""
        return next((a for a in self.axes if a.get("column") == column), None)

    def column_keys(self, column: int) -> dict[str, str]:
        """``{axis_key: label}`` the tier axes give to one value column."""
        out: dict[str, str] = {}
        for axis, row in zip(self.tier_axes, self.tier_rows):
            label = self.labels[row][column] if column < len(self.labels[row]) else ""
            if label:
                out[str(axis["key"])] = label
        return out

    @property
    def tier_axes(self) -> tuple[dict[str, Any], ...]:
        return tuple(a for a in self.axes if a.get("column") is None)


# ── helpers ──────────────────────────────────────────────────────────────────

def _text(value: str | None) -> str:
    return _WS_RUN_RE.sub(" ", str(value or "").replace("\n", " ")).strip()


def slug(name: str) -> str:
    """ASCII slug for an axis key (``Cấp cán bộ`` → ``cap_can_bo``).

    Accent-folded through the same decomposition :mod:`.pdf_text` uses, then reduced
    to ``[a-z0-9_]`` — the ``keys`` JSON of ``kb_table_row`` is matched by machines
    across re-ingests, so it must not change when a label's diacritics or spacing do.
    The human label travels beside it in ``kb_table.axes[].name``.
    """
    folded = "".join(c for c in unicodedata.normalize("NFD", name or "")
                     if not unicodedata.combining(c))
    folded = folded.replace("đ", "d").replace("Đ", "D")
    return _SLUG_RE.sub("_", folded.lower()).strip("_") or "axis"


def _is_numeric(value: str) -> bool:
    return _parse_numeric(value) is not None


def _row_is_header(row: Sequence[str | None]) -> bool:
    """Header shape: enough labels, and nothing a numeric reader can read."""
    labels = [_text(c) for c in row if _text(c)]
    if len(labels) < HEADER_MIN_LABELS:
        return False
    return not any(_is_numeric(label) for label in labels)


def _stub_span(table: GridTable) -> int:
    """Rows the top-left cell covers — the tier count a multi-tier header draws."""
    if not table.origins or not table.origins[0]:
        return 0
    anchor = table.origins[0][0]
    if anchor is None:
        return 0
    span = 0
    for row in table.origins:
        if not row or row[0] != anchor:
            break
        span += 1
    return span


def header_rows_of(table: GridTable) -> int:
    """How many leading rows of ``table`` are header tiers (see module docstring)."""
    limit = min(max(_stub_span(table), 1), MAX_HEADER_ROWS, max(len(table.resolved) - 1, 0))
    count = 0
    while count < limit and _row_is_header(table.resolved[count]):
        count += 1
    return count


def _unit_of(*labels: str) -> str | None:
    """The unit a header declares, as written (``VNĐ/ngày``), or ``None``."""
    for label in labels:
        match = _UNIT_RE.search(label or "")
        if match:
            return match.group(0).replace(" ", "")
    return None


def _axis_kind(values: Sequence[str]) -> str:
    if values and all(_DATE_RE.match(v) for v in values):
        return AXIS_KIND_DATE
    if values and all(_is_numeric(v) for v in values):
        return AXIS_KIND_RANGE
    return AXIS_KIND_ENUM


def _ordered_unique(values: Sequence[str]) -> tuple[str, ...]:
    seen: dict[str, None] = {}
    for value in values:
        if value:
            seen.setdefault(value, None)
    return tuple(seen)


def _key_columns(
    labels: tuple[tuple[str, ...], ...], table: GridTable, header_rows: int, width: int,
) -> tuple[int, ...]:
    """Coordinate columns — see "Which columns are the coordinate" above."""
    data = range(header_rows, len(table.grid))
    if header_rows >= 2:
        stub = tuple(
            c for c in range(width)
            if labels[0][c]
            and all(labels[r][c] == labels[0][c] for r in range(header_rows))
            and all(c < len(table.grid[r]) and table.grid[r][c] is not None for r in data)
        )
        if stub:
            return stub
    keys: list[int] = []
    for c in range(width):
        keys.append(c)
        if fold_label(labels[0][c] if header_rows else "") not in ORDINAL_COLUMNS:
            break
    return tuple(keys)


def describe(table: GridTable) -> HeaderSpec:
    """Read one grid's header into its axes, measure and unit.

    ``axes`` is the ``kb_table.axes`` payload: one entry per coordinate, each
    ``{name, key, values, kind}`` plus ``column`` for a key column (the grid column it
    reads) and ``row`` for a tier (the header row it reads). A consumer therefore
    never has to re-derive which column means what.
    """
    width = table.col_count
    header_rows = header_rows_of(table)
    labels = tuple(
        tuple(_text(table.resolved[r][c] if c < len(table.resolved[r]) else "")
              for c in range(width))
        for r in range(header_rows)
    )
    key_columns = _key_columns(labels, table, header_rows, width) if width else ()
    value_columns = tuple(c for c in range(width) if c not in key_columns)
    tier_rows = tuple(
        r for r in range(header_rows)
        if len({labels[r][c] for c in value_columns if labels[r][c]}) >= 2
    )
    axes: list[dict[str, Any]] = []
    for column in key_columns:
        name = next((labels[r][column] for r in range(header_rows) if labels[r][column]),
                    "") or KEY_AXIS_NAME
        values = _ordered_unique([
            _text(table.resolved[r][column] if column < len(table.resolved[r]) else "")
            for r in range(header_rows, len(table.resolved))])
        axes.append({"name": name, "key": slug(name), "values": list(values),
                     "kind": _axis_kind(values), "column": column})
    for row in tier_rows:
        name = (MEASURE_AXIS_NAME if row == 0 else TIER_AXIS_NAME.format(n=row + 1))
        values = _ordered_unique([labels[row][c] for c in value_columns])
        axes.append({"name": name, "key": slug(name), "values": list(values),
                     "kind": AXIS_KIND_ENUM, "row": row})
    measure = None
    if header_rows and 0 not in tier_rows:
        measure = next(iter(_ordered_unique([labels[0][c] for c in value_columns])), None)
    unit = _unit_of(*([measure] if measure else []),
                    *[labels[r][c] for r in range(header_rows) for c in value_columns])
    measured = tuple(
        c for c in value_columns
        if _unit_of(*[labels[r][c] for r in range(header_rows)])
        and _column_is_numeric(table, c, header_rows))
    return HeaderSpec(
        header_rows=header_rows, labels=labels, key_columns=tuple(key_columns),
        value_columns=value_columns, tier_rows=tier_rows, axes=tuple(axes),
        measure=measure, unit=unit,
        measure_kind="money" if measured else None, measure_columns=measured,
    )


def _column_is_numeric(table: GridTable, column: int, header_rows: int) -> bool:
    """Does every value in this column read as a number? (rule (b) declaration)"""
    values = [_text(row[column]) for row in table.resolved[header_rows:]
              if column < len(row) and _text(row[column])]
    return bool(values) and all(_is_numeric(value) for value in values)


__all__ = [
    "AXIS_KIND_DATE", "AXIS_KIND_ENUM", "AXIS_KIND_RANGE", "HEADER_MIN_LABELS",
    "KEY_AXIS_NAME", "MAX_HEADER_ROWS", "MEASURE_AXIS_NAME", "TIER_AXIS_NAME",
    "HeaderSpec", "describe", "header_rows_of", "slug",
]
