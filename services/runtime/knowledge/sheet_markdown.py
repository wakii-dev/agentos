"""Spreadsheet (.xlsx) → canonical Markdown for the KB (generic, no per-file rules).

HR policy is often published as a workbook: free-text cells (a policy written
inside a sheet) or a header + rows table (allowance grids, Q&A lists). The
KB ingests Markdown, and its splitter keeps a Markdown table in ONE piece — a
900-row table would become one unsearchable chunk. So each row is rendered as
its own small block:

    ## <sheet name>
    ### <sheet> · <key value>         (one block per non-empty data row)
    - <header 1>: <value>
    - <header 2>: <value>

* **R-3 (spec kb-feedback-wave): a row is named by its KEY VALUE, never by a
  cell coordinate.** HR read "cột A, dòng 2" back from the assistant and called
  it máy móc, which it was: ``dòng 12`` tells an employee nothing, while
  "Bảo vệ ca đêm" is the thing they recognise. The key is the row's first
  LABEL cell (:func:`row_key`), i.e. the column a workbook puts the subject in;
  a cell holding only a row number (an ``STT``) is demoted behind the label
  cells, because ``· 18`` is the same banned coordinate in a value's clothes.
  A row with no usable cell at all keeps the old ordinal label — a heading is
  still needed to make the row its own searchable section.
* :func:`row_key` is the **one** label-selection path: it takes the row's
  ``(column, value)`` cells, which is also what the rendered body carries, so
  ``knowledge/sheet_relabel`` can re-label an already-ingested row
  (:func:`parse_row_block` → :func:`row_key`) and provably land on the label
  ingest would have produced.
* The header row is chosen by :func:`_header_index` (short non-date non-numeric
  cells, data below; else the first row with ≥ 2 non-empty cells); a sheet with no
  such row (free text in column A) is rendered as paragraphs, one per row.
* Values are read with ``data_only=True`` (cached formula results, never the
  formula text). Empty cells are skipped; no value is invented or reformatted
  beyond ``str()`` + whitespace collapse (verbatim matters: the verifier and
  the FAQ gate compare numbers against this text).
* Hard caps (rows per sheet, total chars) fail LOUD with a Vietnamese message
  rather than silently truncating a policy.
"""
from __future__ import annotations

import re
import zipfile
from typing import Any, Callable, Iterable, Sequence

from .faq_clean_rules import fold_label  # canonical label folder (§6.4), stdlib-only

MAX_ROWS_PER_SHEET = 5000
MAX_TOTAL_CHARS = 2_000_000
_WS = re.compile(r"\s+")

#: Separator between the sheet name and the row's label in a row heading.
#:
#: Deliberately NOT ``structure.PATH_SEPARATOR`` (" › "), which joins the heading
#: LADDER: a row label built with it would be byte-identical to an ordinary
#: two-level ``section_path`` ("Chương II › Điều 5"), and :func:`is_row_label` —
#: the consumer that keeps a grid row from being offered as a "case" to the
#: employee (``ai/kb_clarify``, R-2) — could no longer tell the two apart. Keeping
#: the middle dot means the producer's signature stays unambiguous while the label
#: reads the same way ("Bảng phụ cấp · Trực cuối tuần").
ROW_SEPARATOR = " · "

#: The row label a spreadsheet row gets when its key cell is unusable: the ONLY
#: place a row ordinal is still emitted (R-3 "không có giá trị khoá ⇒ nhãn cũ").
#: Already-ingested documents carry this shape for EVERY row, which is why
#: :data:`ROW_HEADING_RE` must keep matching it and why
#: ``knowledge/sheet_relabel.py`` exists to re-label them in place.
ROW_ORDINAL_LABEL = "dòng {n}"

#: Key values longer than this are cut (on a word boundary) — a heading is a
#: label, and a Q&A sheet's first column can hold a whole question.
ROW_KEY_CHARS = 90

#: The joiner between a column label and its value in a row block's body, read by
#: :func:`parse_row_block` and written by :func:`_render_sheet` — ONE constant, so
#: the renderer and its inverse cannot drift (§6.4).
ROW_FIELD_SEPARATOR = ": "

#: Characters stripped from both ENDS of a key value: a workbook writes "not
#: applicable" as ``-``, and a header-style cell carries its own colon
#: (``Số CCCD:``). Interior punctuation is never touched — the label must stay a
#: recognisable prefix of the cell.
_KEY_EDGE = " \t-:;,.*_|"

#: Column labels that hold a ROW NUMBER, not the row's subject (matched on the
#: folded label, so ``Số TT`` / ``STT`` / ``No.`` all land here). A number is
#: DEMOTED, never dropped — see :func:`row_key`.
ORDINAL_COLUMNS = frozenset({
    "stt", "stt.", "tt", "so tt", "so thu tu", "thu tu", "no", "no.", "num",
    "number", "#", "index", "idx", "seq", "order",
})

#: **The sheet-row signature, owned by the producer.** Matched against a FOLDED
#: heading or ``section_path`` (``ai/kb_scope.fold``: lower-case, diacritics
#: stripped, whitespace collapsed — the middle dot survives all three), so the
#: consumer never carries a copy of this module's layout. Pinned from both sides
#: by ``test_kb_sheet_labels.py`` and
#: ``test_kb_clarify_intent.py::test_the_row_marker_is_the_one_sheet_markdown_emits``.
ROW_HEADING_RE = re.compile(r"\s·\s")


def _clean_key(value: Any) -> str:
    """One cell → heading-safe label text, or ``""`` when the cell is not a label.

    Lossy on purpose — the result is a LABEL, not evidence (the cell value itself
    is still rendered verbatim in the block body): the Markdown heading marker and
    both path separators are removed so a label can never forge a heading level or
    a path segment, the edges are cleared of :data:`_KEY_EDGE` punctuation, and the
    value is cut to :data:`ROW_KEY_CHARS` on a word boundary. A cell left with no
    alphanumeric character at all (``-``, ``#``, ``:``) is not a label.
    """
    text = _WS.sub(" ", str(value or "")).strip()
    if not text:
        return ""
    text = text.lstrip("#").replace("·", "-").replace("›", "-")
    text = _WS.sub(" ", text).strip(_KEY_EDGE)
    if not any(ch.isalnum() for ch in text):
        return ""
    if len(text) > ROW_KEY_CHARS:
        cut = text[:ROW_KEY_CHARS]
        text = cut.rsplit(" ", 1)[0].rstrip(_KEY_EDGE) or cut
    return text


def _is_row_number(column: str, text: str) -> bool:
    """Is this cell the row's NUMBER (an ``STT``) rather than its subject?

    Two generic signals, no per-sheet rules: the value carries no letter at all
    (``18``, ``01.``, ``1.500.000``), or its column is named like an ordinal
    (:data:`ORDINAL_COLUMNS` — which also catches Roman ``I``/``II`` numbering).
    """
    if not any(ch.isalpha() for ch in text):
        return True
    return fold_label(column) in ORDINAL_COLUMNS


def row_key(cells: Iterable[tuple[str, str]], *, skip: int = 0) -> str:
    """The row's key value, chosen from its ordered ``(column, value)`` cells.

    **The ONE label-selection path.** ``cells`` is the row's non-empty cells in
    column order — exactly what the rendered body carries as
    ``- <column>: <value>`` lines — so :mod:`sheet_relabel` can re-derive the label
    of an ALREADY-INGESTED row by parsing that body back
    (:func:`parse_row_block`) and calling this function. Parity with ingest is then
    structural, not a second heuristic that could drift.

    Candidates are ranked **label cells first, in column order, then row-number
    cells** (:func:`_is_row_number`). An ``STT`` column therefore never names a
    row: ``Q&A · 18`` is R-3's banned coordinate wearing a value's clothes, and
    HR read exactly that back as máy móc. The number is demoted, not dropped, so a
    grid whose every cell is numeric keeps a label from its own row instead of
    falling back to the ordinal.

    ``skip`` reaches the next-best candidate, which is how
    :func:`unique_row_heading` widens a key to break a tie between two rows.
    """
    labels: list[str] = []
    numbers: list[str] = []
    for column, value in cells:
        text = _clean_key(value)
        if not text:
            continue
        (numbers if _is_row_number(str(column or ""), text) else labels).append(text)
    ranked = labels + numbers
    return ranked[skip] if 0 <= skip < len(ranked) else ""


def parse_row_block(text: str) -> list[tuple[str, str]]:
    """A rendered row block → its ordered ``(column, value)`` cells.

    The exact inverse of the body :func:`_render_sheet` writes, and the reason it
    lives beside the renderer: the split is on the FIRST
    :data:`ROW_FIELD_SEPARATOR` (colon **+ space**), not on the first colon, because
    a header cell may carry its own (``- Số CCCD:: 012…`` → ``("Số CCCD:", "012…")``,
    where splitting on the colon yielded the label ``: 012…``) and a value may
    contain more (``- Ghi chú: xem mục 2: chi tiết``). Lines that are not a field
    line, and fields with an empty value (which the renderer never emits), are
    skipped.
    """
    cells: list[tuple[str, str]] = []
    for line in (text or "").splitlines():
        line = line.strip()
        if not line.startswith("- "):
            continue
        column, sep, value = line[2:].partition(ROW_FIELD_SEPARATOR)
        if not sep or not value.strip():
            continue
        cells.append((column.strip(), value.strip()))
    return cells


def row_heading(sheet: str, key: str, ordinal: int) -> str:
    """The heading of ONE data row — ``<sheet> · <key value>`` (R-3).

    Falls back to ``<sheet> · dòng <n>`` when ``key`` is empty, which is the only
    remaining producer of a row coordinate (see :data:`ROW_ORDINAL_LABEL`).
    """
    label = key.strip() if key else ROW_ORDINAL_LABEL.format(n=ordinal)
    return f"{_WS.sub(' ', str(sheet or '')).strip()}{ROW_SEPARATOR}{label}"


def is_row_label(folded: str) -> bool:
    """Does ``folded`` (an ALREADY-folded heading / section_path) name a sheet row?

    The one reader of :data:`ROW_HEADING_RE`; folding is the caller's job because
    the fold function lives on the consumer side (``ai/kb_scope``) and this module
    must stay importable by the ingest path alone.
    """
    return bool(ROW_HEADING_RE.search(folded or ""))


class SheetParseError(ValueError):
    """The workbook could not be rendered (message is user-facing Vietnamese)."""

    def __init__(self, message: str, *, code: str) -> None:
        self.code = code
        super().__init__(message)


def _cell(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, float) and value.is_integer():
        value = int(value)
    return _WS.sub(" ", str(value)).strip()


def _rows(ws: Any) -> Iterable[list[str]]:
    for row in ws.iter_rows(values_only=True):
        cells = [_cell(v) for v in row]
        while cells and not cells[-1]:
            cells.pop()
        if any(cells):
            yield cells


#: A header cell is a short column label. A cell longer than this is a sentence
#: (a policy clause, a title), so the row holding it is prose, not the header.
HEADER_CELL_MAX_CHARS = 60

#: Cells a column label never is: a ``dd/mm/yyyy`` date or a pure number. Local on
#: purpose — ``faq_gate`` drags migrations/ACL imports into the ingest path.
_HEADER_DATE = re.compile(r"^\d{1,2}/\d{1,2}/\d{4}$")
_HEADER_NUMBER = re.compile(r"^[+-]?\d+(?:[.,\s]\d+)*$")


def _is_header_candidate(row: list[str], nxt: list[str] | None) -> bool:
    filled = [i for i, c in enumerate(row) if c]
    if len(filled) < 2:
        return False
    if nxt is None:
        return False
    for i in filled:
        cell = row[i]
        if len(cell) > HEADER_CELL_MAX_CHARS:
            return False
        if _HEADER_DATE.match(cell) or _HEADER_NUMBER.match(cell):
            # A numeric label (a year column) is a real header only when the data
            # under it is numeric too; a number/date beside a text row ("Thời gian
            # áp dụng | 01/07/2022") is a statement, not a header.
            below = nxt[i] if i < len(nxt) else ""
            if not (_HEADER_DATE.match(below) or _HEADER_NUMBER.match(below)):
                return False
    return any(i < len(nxt) and nxt[i] for i in filled)


def _header_index(rows: list[list[str]]) -> int | None:
    """Index of the real header row, or ``None`` when no row has ≥ 2 filled cells.

    The first row that is a plausible header: ≥ 2 non-empty cells, none longer than
    :data:`HEADER_CELL_MAX_CHARS`, none a date or a pure number, and the next row
    has a value under one of its columns. Title / "effective date" / policy rows
    fail this and stay paragraphs. No row qualifying falls back to the first row
    with ≥ 2 non-empty cells (the former rule).
    """
    for i, row in enumerate(rows):
        if _is_header_candidate(row, rows[i + 1] if i + 1 < len(rows) else None):
            return i
    return next((i for i, r in enumerate(rows) if sum(1 for c in r if c) >= 2), None)


def _render_sheet(name: str, rows: list[list[str]]) -> list[str]:
    out = [f"## {name}"]
    header_idx = _header_index(rows)
    if header_idx is None:
        out.extend(" ".join(c for c in r if c) for r in rows)
        return out
    # Rows above the header (titles, "Ban hành kèm theo …") stay as paragraphs —
    # they usually carry the decision number and the effective date.
    out.extend(" ".join(c for c in r if c) for r in rows[:header_idx])
    header = rows[header_idx]
    labels = [h or f"Cột {i + 1}" for i, h in enumerate(header)]
    # Two rows must never share a heading: ``kb_section`` rows are matched BY PATH
    # downstream (``faq_promote._section_for_path`` takes the FIRST match), so a
    # duplicate label would silently attach a FAQ to the wrong row. Resolved
    # deterministically by ``unique_row_heading`` — the SAME ladder
    # ``sheet_relabel`` runs over already-ingested rows.
    taken: set[str] = set()
    for n, row in enumerate(rows[header_idx + 1:], start=1):
        cells = [(labels[i] if i < len(labels) else f"Cột {i + 1}", value)
                 for i, value in enumerate(row) if value]
        if not cells:
            continue
        heading = unique_row_heading(name, cells, n, lambda h: h.casefold() in taken)
        taken.add(heading.casefold())
        out.append(f"### {heading}")
        out.extend(f"- {column}{ROW_FIELD_SEPARATOR}{value}" for column, value in cells)
    return out


def sheet_grid(rows: Sequence[Sequence[str]]) -> tuple[tuple[str | None, ...], ...]:
    """Sheet rows → the GRID shape the table layer reads (R-1, T-10).

    One pipeline for both lanes: :mod:`.table_verify` / :mod:`.table_header` /
    :mod:`.table_explode` take a row-major grid where **an empty cell is ``None``**,
    and a workbook already carries exactly that information — this function only
    changes the representation, from the ``""`` :func:`_rows` renders to the ``None``
    the gate needs, padded to the sheet's widest row so every row has every column.

    ``None`` vs ``""`` is not cosmetic: it is what lets a merged value be inherited
    along the axis the sheet merged (``table_grid``'s resolution) instead of copied
    sideways the way ``fill_empty`` did. openpyxl reports a merged region's value on
    its anchor cell and ``None`` on the rest, so the shape lines up with the PDF lane
    without a second rule.
    """
    width = max((len(row) for row in rows), default=0)
    return tuple(
        tuple((row[index] or None) if index < len(row) else None for index in range(width))
        for row in rows
    )



def _open_workbook(content: bytes, filename: str) -> Any:
    """The workbook through the ONE Excel door (``csv_io.open_workbook``, rules §6.4).

    That door proves the archive does not inflate past its ceiling before openpyxl
    reads it (zip-bomb guard); an oversized workbook is ``oversize``, anything else
    unreadable is ``parse_failed`` — both raised, never a half-read sheet.
    """
    from openpyxl.utils.exceptions import InvalidFileException

    from services.runtime.csv_io import XlsxPartTooLarge, open_workbook

    try:
        return open_workbook(content)
    except XlsxPartTooLarge as exc:
        raise SheetParseError("Tệp Excel quá lớn để nạp — hãy tách tệp.",
                              code="oversize") from exc
    except (InvalidFileException, zipfile.BadZipFile, KeyError, OSError, ValueError) as exc:
        raise SheetParseError(
            f"Không đọc được tệp Excel {filename or ''}: {type(exc).__name__}.",
            code="parse_failed") from exc

def sheet_grids(content: bytes, filename: str = "") -> tuple[tuple[str, tuple[tuple[str | None, ...], ...]], ...]:
    """``(sheet name, grid)`` for every visible sheet — the door for the table layer.

    Reads through the SAME :func:`_open_workbook` (``csv_io.open_workbook``) + :func:`_rows` path
    :func:`xlsx_to_markdown` uses, so a value cannot differ between what is ingested
    as text and what is verified as a grid. Raises :class:`SheetParseError` on the
    same failures, with the same user-facing message.
    """
    wb = _open_workbook(content, filename)
    out: list[tuple[str, tuple[tuple[str | None, ...], ...]]] = []
    try:
        for ws in wb.worksheets:
            if getattr(ws, "sheet_state", "visible") != "visible":
                continue
            rows = list(_rows(ws))
            if len(rows) > MAX_ROWS_PER_SHEET:
                raise SheetParseError(
                    f"Sheet «{ws.title}» có hơn {MAX_ROWS_PER_SHEET} dòng — hãy tách tệp.",
                    code="oversize")
            if rows:
                out.append((str(ws.title), sheet_grid(rows)))
    finally:
        wb.close()
    return tuple(out)


def unique_row_heading(
    name: str, cells: list[tuple[str, str]], ordinal: int,
    is_taken: Callable[[str], bool],
) -> str:
    """``cells``'s row heading, guaranteed free of ``is_taken``.

    The ladder, in one place for both callers (the renderer at ingest and
    :mod:`sheet_relabel` over already-ingested rows, which is why ``is_taken`` is a
    predicate — the renderer compares folded HEADINGS it has emitted, the CLI
    compares ``section_path``\\ s already present in the document or planned in the
    same run): key value → key widened with the next-best candidate → the ordinal
    label, which is unique by construction.
    """
    key = row_key(cells)
    heading = row_heading(name, key, ordinal)
    if key and is_taken(heading):
        extra = row_key(cells, skip=1)
        if extra:
            heading = row_heading(name, f"{key} - {extra}", ordinal)
    if is_taken(heading):
        heading = row_heading(name, "", ordinal)
    return heading


def xlsx_to_markdown(content: bytes, filename: str = "") -> str:
    """Render every visible sheet; raise :class:`SheetParseError` on failure."""
    wb = _open_workbook(content, filename)
    blocks: list[str] = []
    total = 0
    try:
        for ws in wb.worksheets:
            if getattr(ws, "sheet_state", "visible") != "visible":
                continue
            rows = []
            for row in _rows(ws):
                rows.append(row)
                if len(rows) > MAX_ROWS_PER_SHEET:
                    raise SheetParseError(
                        f"Sheet «{ws.title}» có hơn {MAX_ROWS_PER_SHEET} dòng — hãy tách tệp.",
                        code="oversize")
            if not rows:
                continue
            text = "\n\n".join(_render_sheet(ws.title, rows))
            total += len(text)
            if total > MAX_TOTAL_CHARS:
                raise SheetParseError("Tệp Excel quá lớn để nạp — hãy tách tệp.", code="oversize")
            blocks.append(text)
    finally:
        wb.close()
    return "\n\n".join(blocks).strip()


__all__ = [
    "MAX_ROWS_PER_SHEET", "MAX_TOTAL_CHARS", "ORDINAL_COLUMNS", "ROW_FIELD_SEPARATOR",
    "ROW_HEADING_RE", "ROW_KEY_CHARS", "ROW_ORDINAL_LABEL", "ROW_SEPARATOR",
    "SheetParseError", "is_row_label", "parse_row_block", "row_heading", "row_key",
    "sheet_grid", "sheet_grids", "unique_row_heading", "xlsx_to_markdown",
]
