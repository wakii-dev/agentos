"""Fill a sheet of an existing workbook with a report frame.

Spec ``docs/specs/excel-multi-sheet-selection.html`` (DAA-157) R-9 / R-13 / OQ-7 / OQ-8 — the
**Output** tier: instead of a new workbook, write the report rows INTO the target sheet of a
COPY of an input workbook (e.g. an import template sheet), keeping every other sheet.

* The target sheet is resolved like the run readers (exact name, else confirmed pattern) —
  missing ⇒ ``ValueError`` listing the workbook's sheets, never another sheet.
* The header is located with the shared detector (a document-style title above it is fine);
  report columns map to header cells by name (exact, else ignoring case/accents/spacing). A
  report column absent from the header fails loud; a header column with no data stays empty.
* Old data rows under the header are removed; new rows copy the style of the first data row.
* ``.xlsm`` (macros) is refused; drawings / images / charts — which openpyxl drops when it
  re-saves a workbook — are reported as warnings, never silently lost.

The caller neutralizes formula-injection cells first (``cell_safety.neutralize_formula_cells``).
Pure bytes → bytes; the input bytes are never mutated.
"""

from __future__ import annotations

import io
import math
import zipfile
import zlib
from copy import copy
from dataclasses import dataclass
from typing import Any

from services.runtime.excel_sheets import list_sheets, resolve_configured_sheet
from services.runtime.text_utils import alnum_key_vi

MACRO_PART = "xl/vbaProject.bin"
_DROPPED_PART_PREFIXES = ("xl/drawings/", "xl/media/", "xl/charts/")
_STYLE_ATTRS = ("font", "fill", "border", "alignment", "protection")

# ── zip-bomb bound (the template is an UNTRUSTED upload / portal download) ────────
# ``openpyxl.load_workbook`` builds a FULL element tree of EVERY sheet, so a small,
# highly compressed workbook can expand to GBs and OOM the pod before a single row is
# written. A real .xlsx inflates ~10-20× (shared strings + xml); a bomb inflates 1000×+,
# so the ceiling is a RATIO of the compressed bytes with a floor for tiny templates.
# The DECLARED sizes are never trusted (a bomb lies in its header): the ACTUAL inflated
# bytes are streamed in chunks and the read aborts at the ceiling, so transient memory
# stays ~one chunk regardless of the bomb's true size.
_TEMPLATE_DECOMPRESS_RATIO = 25
_TEMPLATE_DECOMPRESS_FLOOR = 32 * 1024 * 1024
_TEMPLATE_SCAN_CHUNK = 1 << 20
#: Ceiling on the COMPRESSED template bytes read at all (TD-0186): the loader reads
#: ``cap + 1`` and refuses, so an oversized upload never lands whole in memory. Same order
#: as the intake sample cap (64 MB) — a real import template is KBs to a few MBs.
TEMPLATE_MAX_BYTES = 64 * 1024 * 1024


@dataclass(frozen=True)
class TemplateFill:
    content: bytes
    sheet: str
    rows: int
    warnings: tuple[str, ...] = ()


def fill_template_sheet(
    frame: Any, template: bytes, *, sheet: str | None, sheet_pattern: str | None = None,
    label: str = "workbook mẫu",
) -> TemplateFill:
    """Write ``frame`` into ``sheet`` of a copy of ``template`` and return the new bytes."""
    from openpyxl import load_workbook

    from services.runtime.csv_io import detect_excel_header_row

    parts = _zip_parts(template, label)
    if MACRO_PART in parts:
        raise ValueError(f"{label} có macro (.xlsm) — chỉ hỗ trợ workbook mẫu .xlsx")
    warnings: list[str] = []
    if any(part.startswith(_DROPPED_PART_PREFIXES) for part in parts):
        warnings.append(
            f"{label} có hình ảnh/biểu đồ/shape — các thành phần này không được giữ trong file "
            f"kết quả (giới hạn khi ghi lại workbook)."
        )

    target = resolve_configured_sheet(list_sheets(template), sheet=sheet, pattern=sheet_pattern)
    if target is None:
        raise ValueError(f"{label}: chưa chỉ định sheet đích để ghi kết quả")

    workbook = load_workbook(io.BytesIO(template))
    worksheet = workbook[target]
    wanted = [str(c) for c in frame.columns]
    # Find the header by MATCHING the columns we are about to write, and only fall back to the
    # generic detector when no row matches any of them. On a form template the blind detector
    # is not reliable: a ``Người lập biểu | Kế toán trưởng`` signature block scores higher than
    # the real header (measured: it returned the signature row on a template shaped like the
    # BRD form), and the write then refused a perfectly valid template with "cột kết quả không
    # có trong header: … header hiện có: Người lập biểu, Kế toán trưởng". Here the answer is
    # deterministic — and the read lane's detector is left untouched.
    header_row = _locate_header_row(worksheet, wanted)
    if header_row is None:
        header = detect_excel_header_row(template, sheet_name=target)
        header_row = (max(header) if isinstance(header, list) else int(header)) + 1  # 1-based
    positions = _header_positions(worksheet, header_row)
    column_indexes = _map_columns(wanted, positions, target)

    data_row = header_row + 1
    styles = {col: _style_of(worksheet.cell(row=data_row, column=col)) for col in positions.values()}
    # TD-0241: the sample row also says what TYPE each column holds (a real date under
    # ``Ngày``, text under a code column). Read it before the old block is deleted — but
    # only when that row IS a data row (TD-0249): an empty template puts its footer there.
    kinds = _sample_row_kinds(worksheet, data_row, positions)
    # Replace ONLY the old data block, then make room for the new rows, so anything the
    # template keeps BELOW the table (a ``TỔNG CỘNG`` line, a ``Người lập biểu / Kế toán
    # trưởng`` signature block, a note) survives instead of being deleted — see
    # ``_data_block_len`` for why the boundary is a blank row and not a fill-rate heuristic.
    old_rows = _data_block_len(worksheet, data_row, positions)
    if old_rows:
        worksheet.delete_rows(data_row, old_rows)
    if len(frame):
        # Without this the write would land ON the footer that just shifted up into the
        # vacated block.
        worksheet.insert_rows(data_row, int(len(frame)))
    unparsed: dict[int, int] = {}
    for offset, record in enumerate(frame.itertuples(index=False, name=None)):
        for value, col in zip(record, column_indexes):
            typed, ok = _typed_value(_cell_value(value), kinds.get(col))
            if not ok:
                unparsed[col] = unparsed.get(col, 0) + 1
            cell = worksheet.cell(row=data_row + offset, column=col, value=typed)
            _apply_style(cell, styles.get(col))
    names = {col: name for name, col in positions.items()}
    for col, count in unparsed.items():
        warnings.append(
            f"cột '{names.get(col, col)}' của sheet '{target}' là kiểu ngày trong {label} nhưng "
            f"{count} giá trị không đọc được thành ngày — đã giữ nguyên dạng chữ."
        )

    out = io.BytesIO()
    workbook.save(out)
    return TemplateFill(out.getvalue(), target, int(len(frame)), tuple(warnings))


# ── internals ────────────────────────────────────────────────────────────────────


def _zip_parts(template: bytes, label: str) -> set[str]:
    """Part names of the template zip — and the zip-bomb bound, checked HERE because this is
    the first thing that touches the untrusted bytes (before ``load_workbook`` inflates
    every sheet into memory)."""
    try:
        with zipfile.ZipFile(io.BytesIO(template)) as archive:
            _guard_decompressed_size(archive, template, label)
            return set(archive.namelist())
    except zipfile.BadZipFile as exc:
        raise ValueError(f"{label} không phải tệp .xlsx hợp lệ") from exc


def _guard_decompressed_size(archive: zipfile.ZipFile, template: bytes, label: str) -> None:
    """Refuse a workbook whose ACTUAL inflated size exceeds the ratio ceiling (zip bomb).

    Streams every member in ~1 MiB chunks and aborts at the ceiling, so the bytes are never
    materialized the way ``load_workbook`` would. A ``zlib`` error on a corrupt member is
    reported as an invalid workbook, not a crash."""
    ceiling = max(_TEMPLATE_DECOMPRESS_FLOOR, _TEMPLATE_DECOMPRESS_RATIO * len(template))
    total = 0
    try:
        for info in archive.infolist():
            with archive.open(info) as member:
                while chunk := member.read(_TEMPLATE_SCAN_CHUNK):
                    total += len(chunk)
                    if total > ceiling:
                        raise ValueError(
                            f"{label} giải nén vượt giới hạn {ceiling} bytes — có thể là tệp "
                            f"nén độc hại (zip-bomb) hoặc workbook quá lớn; hãy tách tệp."
                        )
    except (zlib.error, EOFError, OSError, NotImplementedError, RuntimeError) as exc:
        raise ValueError(f"{label} không đọc được (nội dung nén không hợp lệ): {exc}") from exc


def _locate_header_row(worksheet: Any, wanted: list[str]) -> int | None:
    """1-based row whose cells best cover ``wanted`` (the report's columns), or ``None`` when
    no row holds a single one of them.

    Matching is the same two-step as :func:`_map_columns` — exact text, else the accent/case/
    spacing-folded key — so the row this picks is a row ``_map_columns`` can actually map.
    Best coverage wins; the TOPMOST row wins a tie (a form repeats its column titles in a
    note far below often enough). Bounded by ``HEADER_SCAN_ROWS``, the SAME constant the read
    lane scans with, so the two never disagree about how far down a header may sit."""
    from services.runtime.csv_io import HEADER_SCAN_ROWS

    keys = {alnum_key_vi(name) for name in wanted if alnum_key_vi(name)}
    if not keys:
        return None
    best_row, best_hits = None, 0
    for row in range(1, min(int(worksheet.max_row or 0), HEADER_SCAN_ROWS) + 1):
        seen: set[str] = set()
        for cell in worksheet[row]:
            text = "" if cell.value is None else str(cell.value).strip()
            key = alnum_key_vi(text) if text else ""
            if key in keys:
                seen.add(key)
        if len(seen) > best_hits:
            best_row, best_hits = row, len(seen)
    return best_row


def _data_block_len(worksheet: Any, data_row: int, positions: dict[str, int]) -> int:
    """How many rows under the header belong to the OLD DATA BLOCK (OQ-7), i.e. how many to
    replace — counted as the contiguous non-blank rows from ``data_row`` up to the first row
    that is blank across the table's own columns.

    A blank row is the boundary ON PURPOSE. The alternative, the read-side footer detector
    (``csv_io._table_end``), is tuned for the opposite shape: it refuses to cut more than half
    the rows, which is right for a data export with a small trailing footer and WRONG for a
    form template, whose data area is one sample row while its signature block is several —
    it would classify the block as data and delete it. A blank separator is deterministic and
    needs no guess, which is the lesson of TD-0174 (a fill-rate guess cutting real data).

    LIMIT, deliberately: a footer with NO blank row between it and the last data row is still
    counted as data and replaced (the historic behaviour — nothing regresses, a stale ``TỔNG``
    recomputed from new data arguably should not survive anyway). Scanning stops at the
    table's column span, so a note parked outside the header columns never keeps a separator
    row alive."""
    if worksheet.max_row < data_row or not positions:
        return 0
    first_col, last_col = min(positions.values()), max(positions.values())
    row = data_row
    while row <= worksheet.max_row:
        values = (worksheet.cell(row=row, column=col).value for col in range(first_col, last_col + 1))
        if all(value is None or str(value).strip() == "" for value in values):
            break
        row += 1
    return row - data_row


def _header_positions(worksheet: Any, header_row: int) -> dict[str, int]:
    positions: dict[str, int] = {}
    for cell in worksheet[header_row]:
        text = "" if cell.value is None else str(cell.value).strip()
        if text and text not in positions:
            positions[text] = cell.column
    return positions


def _map_columns(columns: list[str], positions: dict[str, int], sheet: str) -> list[int]:
    loose: dict[str, list[int]] = {}
    for name, col in positions.items():
        loose.setdefault(alnum_key_vi(name), []).append(col)
    mapped, missing = [], []
    for column in columns:
        if column in positions:
            mapped.append(positions[column])
            continue
        candidates = loose.get(alnum_key_vi(column), [])
        if len(candidates) == 1:
            mapped.append(candidates[0])
        else:
            missing.append(column)
    if missing:
        raise ValueError(
            f"cột kết quả không có trong header của sheet '{sheet}': {', '.join(missing)}; "
            f"header hiện có: {', '.join(positions)}"
        )
    return mapped


def _style_of(cell: Any) -> dict[str, Any] | None:
    if not cell.has_style:
        return None
    style = {attr: copy(getattr(cell, attr)) for attr in _STYLE_ATTRS}
    style["number_format"] = cell.number_format
    return style


def _apply_style(cell: Any, style: dict[str, Any] | None) -> None:
    if not style:
        return
    for attr, value in style.items():
        setattr(cell, attr, copy(value) if attr != "number_format" else value)


#: Date texts a report frame carries (``normalize date`` emits ``dd/MM/yyyy``). Day-first
#: and exact: an ambiguous or partial text is never guessed into a date.
_DATE_TEXT_FORMATS = ("%d/%m/%Y", "%d/%m/%Y %H:%M:%S", "%Y-%m-%d", "%Y-%m-%d %H:%M:%S")


def _cell_kind(cell: Any) -> str | None:
    """``"date"`` / ``"text"`` when the template's sample cell pins its column's type."""
    if cell.value is None:
        return None
    if cell.is_date:
        return "date"
    return "text" if cell.data_type == "s" else None


def _sample_row_kinds(worksheet: Any, data_row: int, positions: dict[str, int]) -> dict[int, str | None]:
    """Column kinds pinned by the row under the header, or ``{}`` when that row is not a
    sample DATA row (TD-0249). On a template with no sample data the row under the header is
    the footer (``TỔNG CỘNG | | | 1000``) or a blank/note line; reading its cell types would
    pin a text kind on the first column and drive every value into the wrong coercion.

    A data row fills at least HALF of the header's columns and does not open with a footer
    label — the SAME normalized footer prefixes the read lane trims with
    (``csv_io._FOOTER_MARKERS``), so the two lanes agree on what a footer is. Not a data
    row ⇒ no kinds ⇒ values are written as-is (the pre-TD-0241 behaviour), never guessed."""
    from services.runtime.csv_io import _FOOTER_MARKERS

    cells = [worksheet.cell(row=data_row, column=col) for col in sorted(set(positions.values()))]
    filled = [cell for cell in cells if cell.value is not None and str(cell.value).strip()]
    if not cells or 2 * len(filled) < len(cells):
        return {}
    first = filled[0].value
    if isinstance(first, str) and alnum_key_vi(first).startswith(_FOOTER_MARKERS):
        return {}
    return {cell.column: _cell_kind(cell) for cell in cells}


def _typed_value(value: Any, kind: str | None) -> tuple[Any, bool]:
    """Coerce ``value`` to the template column's type; ``(value, False)`` = date text unread.

    A date column receives a real ``datetime`` (so the import sees a date, not text — V6 of
    the overtime process); a text column keeps a whole-number code as text (``105001`` — or
    ``105001.0`` once pandas upcast the column around a missing value — stays the same text
    the directory holds). Only NON-NEGATIVE numbers become text: the caller neutralized
    formula triggers BEFORE this write, so a new ``"-5"`` string would slip past that guard.
    Anything else is written as-is."""
    if kind == "date" and isinstance(value, str) and value.strip():
        from datetime import datetime

        for fmt in _DATE_TEXT_FORMATS:
            try:
                return datetime.strptime(value.strip(), fmt), True
            except ValueError:
                continue
        return value, False
    if kind == "text" and _is_code_number(value):
        return str(int(value)), True
    return value, True


def _is_code_number(value: Any) -> bool:
    """A non-negative whole number (``int`` or integral ``float``) — the shape of a code."""
    if isinstance(value, bool):
        return False
    if isinstance(value, int):
        return value >= 0
    return isinstance(value, float) and value.is_integer() and value >= 0


def _cell_value(value: Any) -> Any:
    if value is None:
        return None
    if isinstance(value, float) and math.isnan(value):
        return None
    try:
        import pandas as pd

        if value is pd.NaT:
            return None
        if isinstance(value, pd.Timestamp):
            return value.to_pydatetime()
    except ImportError:  # pragma: no cover - pandas ships with the runtime
        pass
    item = getattr(value, "item", None)
    return item() if callable(item) and not isinstance(value, (str, bytes)) else value


__all__ = ["MACRO_PART", "TEMPLATE_MAX_BYTES", "TemplateFill", "fill_template_sheet"]
