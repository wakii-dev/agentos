"""Fill a form template at its MARKER row (``template.mode = "marker"``).

Spec ``docs/specs/hr-12-bhxh-decrease-resigned.html`` R-6 / R-7 — the **Output** tier for
official forms whose layout must survive untouched (multi-level merged headers, a column-number
row, a code row, logos, charts, validations, a signature block). The form author marks ONE row
with ``{{field}}`` cells; each frame column fills the marker of the same name, record 1 on the
marker row and record k on the k-th row below it.

Rules (fail-loud — a wrong copy is never written):

* exactly one marker row per target sheet (0 or ≥2 ⇒ ``ValueError``); the marker text may
  be a shared string or an inline string;
* the marker names and the frame columns must be the SAME set (each mismatch is named);
  the one exception is ``optional`` (``template_report_fill@1.4.0`` ``optional_columns``): a
  listed column with no marker in this template leaves the table when every value is empty,
  and stops the fill when one is not (data is never dropped silently);
* the n−1 rows under the marker row, within the table's column span, must already exist as
  blank space: no value, no merged range, no drawing anchored there. Rows are NEVER inserted
  (that would shift a signature block, formulas and anchors) — not enough room ⇒ ``ValueError``
  ``cần N dòng trống …, hiện chỉ có M``;
* numbers and dates are written as numbers (dates as serials of the workbook's 1900/1904
  epoch), text as inline strings (``sharedStrings.xml`` untouched), every written cell reuses
  the marker cell's style index (``styles.xml`` untouched); ``None`` / NaN leaves the cell
  empty but styled; a formula trigger is neutralized (``cell_safety``);
* ``dataValidation`` / ``conditionalFormatting`` ranges containing the marker row grow to the
  written rows; ``<dimension>`` is updated; formulas are left as they are;
* ONLY the target sheet's XML part changes. Every other zip part is copied byte-for-byte in
  the same order, and this is re-checked on the produced bytes before returning.

An empty frame clears the marker cells (style kept) so no ``{{field}}`` text is delivered.
Pure bytes → bytes; the input bytes are never mutated. Generic: no form-specific names here.
"""

from __future__ import annotations

import io
import math
import re
import zipfile
from copy import copy
from datetime import date, datetime
from decimal import Decimal
from typing import Any

from openpyxl.utils.cell import get_column_letter

from services.runtime.excel_sheets import list_sheets, resolve_configured_sheet

from .cell_safety import neutralize_cell
from .template_writer import (
    _DATE_TEXT_FORMATS,
    MACRO_PART,
    TEMPLATE_MAX_BYTES,
    TemplateFill,
    _cell_value,
    _zip_parts,
)
from .xlsx_sheet_xml import (
    attrs,
    build_cell,
    cell_has_content,
    cell_text,
    date_styles,
    decode_part,
    drawing_anchors,
    extend_dimension,
    extend_sqref,
    iter_elements,
    open_tag,
    parse_xml,
    q,
    root_prefix,
    shared_strings,
    split_ref,
    workbook_sheet_part,
    workbook_uses_1904,
)

#: A marker cell holds exactly ``{{name}}`` (surrounding whitespace allowed).
MARKER = re.compile(r"^\s*\{\{([a-z0-9_]+)\}\}\s*$")

_Box = tuple[int, int, int, int]  # row1, col1, row2, col2 — 1-based, inclusive


def fill_marker_template(
    frame: Any, template: bytes, *, sheet: str | None, sheet_pattern: str | None = None,
    label: str = "workbook mẫu", optional: tuple[str, ...] | list[str] = (),
) -> TemplateFill:
    """Write ``frame`` at the marker row of ``sheet`` in a copy of ``template``; ``optional``
    = the ``optional_columns`` of the deliverable (see the module rules)."""
    if len(template) > TEMPLATE_MAX_BYTES:
        raise ValueError(f"{label} vượt giới hạn {TEMPLATE_MAX_BYTES // (1024 * 1024)} MB")
    if MACRO_PART in _zip_parts(template, label):  # zip-bomb bound runs here first
        raise ValueError(f"{label} có macro (.xlsm) — chỉ hỗ trợ workbook mẫu .xlsx")
    infos, parts = _read_parts(template, label)
    target = resolve_configured_sheet(list_sheets(template), sheet=sheet, pattern=sheet_pattern)
    if target is None:
        raise ValueError(f"{label}: chưa chỉ định sheet đích để ghi kết quả")
    part = workbook_sheet_part(parts, target, label)
    shared = shared_strings(parts)
    root = parse_xml(parts[part], part)
    if root.tag != q("worksheet"):
        raise ValueError(f"{label}: sheet '{target}' không phải worksheet dạng OOXML chuẩn")
    rows = _row_cells(root, target, label)

    marker_row, markers = _find_marker_row(rows, shared, target, label)
    _check_fields(frame, markers, target, label, exact=False)  # duplicate names first
    frame = _drop_optional(frame, markers, optional, target, label)
    columns = _check_fields(frame, markers, target, label)
    count = int(len(frame))
    first_col, last_col = min(markers.values()), max(markers.values())
    _check_room(rows, shared, _merges(root), drawing_anchors(parts, part),
                marker_row, count, (first_col, last_col), target, label)

    styles = {col: rows[marker_row][col].get("s") for col in markers.values()}
    kinds = date_styles(parts)
    date_cols = {col: kinds[style] for col, style in styles.items() if style in kinds}
    unparsed: dict[str, int] = {}
    undated: dict[str, int] = {}
    date1904 = workbook_uses_1904(parts, label)
    xml = decode_part(parts[part], part)
    prefix = root_prefix(xml)
    records = list(frame.itertuples(index=False, name=None)) or [(None,) * len(columns)]
    written: dict[int, dict[int, str]] = {}
    for offset, record in enumerate(records):
        row = marker_row + offset
        written[row] = {
            markers[name]: build_cell(
                prefix, f"{get_column_letter(markers[name])}{row}", styles[markers[name]],
                _dated(_plain(value, name, label), date_cols.get(markers[name]), name,
                       unparsed, undated),
                date1904,
            )
            for name, value in zip(columns, record)
        }
    last_row = marker_row + len(records) - 1
    warnings = tuple(
        f"cột '{name}' của sheet '{target}' là kiểu ngày trong {label} nhưng {n} giá trị "
        f"không đọc được thành ngày — đã giữ nguyên dạng chữ."
        for name, n in unparsed.items()
    ) + tuple(
        f"cột '{name}' của sheet '{target}' nhận {n} giá trị ngày nhưng ô đánh dấu trong "
        f"{label} không định dạng ngày — Excel sẽ hiện số sê-ri; hãy định dạng ô đánh dấu là ngày."
        for name, n in undated.items()
    )

    xml = _splice_rows(xml, prefix, written, label)
    xml = _extend_ranges(xml, prefix, marker_row, last_row, first_col, last_col)
    content = _write_parts(infos, parts, part, xml.encode("utf-8"))
    _assert_fidelity(template, content, part, label)
    return TemplateFill(content, target, count, warnings)


def xlsx_marker_names(
    template: bytes, *, sheet: str | None, sheet_pattern: str | None = None,
    label: str = "workbook mẫu",
) -> list[str]:
    """Sorted marker names of the target sheet's marker row (same checks as the fill)."""
    if len(template) > TEMPLATE_MAX_BYTES:
        raise ValueError(f"{label} vượt giới hạn {TEMPLATE_MAX_BYTES // (1024 * 1024)} MB")
    if MACRO_PART in _zip_parts(template, label):
        raise ValueError(f"{label} có macro (.xlsm) — chỉ hỗ trợ workbook mẫu .xlsx")
    _, parts = _read_parts(template, label)
    target = resolve_configured_sheet(list_sheets(template), sheet=sheet, pattern=sheet_pattern)
    if target is None:
        raise ValueError(f"{label}: chưa chỉ định sheet đích để ghi kết quả")
    part = workbook_sheet_part(parts, target, label)
    root = parse_xml(parts[part], part)
    rows = _row_cells(root, target, label)
    return sorted(_find_marker_row(rows, shared_strings(parts), target, label)[1])


# ── scan ─────────────────────────────────────────────────────────────────────────


def _read_parts(template: bytes, label: str) -> tuple[list[zipfile.ZipInfo], dict[str, bytes]]:
    with zipfile.ZipFile(io.BytesIO(template)) as archive:
        infos = archive.infolist()
        names = [info.filename for info in infos]
        if len(set(names)) != len(names):
            raise ValueError(f"{label} có phần zip trùng tên — không phải .xlsx hợp lệ")
        return infos, {name: archive.read(name) for name in names}


def _row_cells(root: Any, sheet: str, label: str) -> dict[int, dict[int, Any]]:
    data = root.find(q("sheetData"))
    rows: dict[int, dict[int, Any]] = {}
    for row in [] if data is None else data.findall(q("row")):
        if not row.get("r"):
            raise ValueError(f"{label}: sheet '{sheet}' có dòng thiếu số thứ tự (r) — không hỗ trợ")
        cells = rows.setdefault(int(row.get("r")), {})
        for cell in row.findall(q("c")):
            if not cell.get("r"):
                raise ValueError(f"{label}: sheet '{sheet}' có ô thiếu địa chỉ (r) — không hỗ trợ")
            cells[split_ref(cell.get("r"))[1]] = cell
    return rows


def _find_marker_row(
    rows: dict[int, dict[int, Any]], shared: list[str], sheet: str, label: str,
) -> tuple[int, dict[str, int]]:
    found: dict[int, dict[str, int]] = {}
    for row_no in sorted(rows):
        for col in sorted(rows[row_no]):
            match = MARKER.match(cell_text(rows[row_no][col], shared) or "")
            if not match:
                continue
            names = found.setdefault(row_no, {})
            if match.group(1) in names:
                raise ValueError(
                    f"{label}: trường đánh dấu '{{{{{match.group(1)}}}}}' xuất hiện hai lần ở dòng "
                    f"{row_no} của sheet '{sheet}'"
                )
            names[match.group(1)] = col
    if len(found) != 1:
        detail = ("không có dòng nào" if not found
                  else f"có {len(found)} dòng ({', '.join(map(str, found))})")
        raise ValueError(
            f"{label}: sheet '{sheet}' cần đúng MỘT dòng đánh dấu có các ô dạng {{{{tên_trường}}}}, "
            f"hiện {detail}"
        )
    ((row_no, names),) = found.items()
    return row_no, names


def _drop_optional(frame: Any, markers: dict[str, int], optional: Any, sheet: str,
                   label: str) -> Any:
    """The ``optional`` columns this template has no marker for leave the table — only when
    every value is empty; a value with nowhere to go stops the fill (fail-loud)."""
    absent = [name for name in dict.fromkeys(optional or ()) if name in frame.columns
              and name not in markers]
    holding = [name for name in absent if any(not _empty(v) for v in frame[name].tolist())]
    if holding:
        raise ValueError(
            f"{label}: cột {', '.join(holding)} có dữ liệu nhưng sheet '{sheet}' không có ô "
            f"đánh dấu {', '.join('{{' + n + '}}' for n in holding)} — hãy thêm ô vào mẫu"
        )
    return frame.drop(columns=absent) if absent else frame


def _empty(value: Any) -> bool:
    import pandas as pd

    value = _cell_value(value)  # NaT → None, the same reading as a written cell
    if value is None or value is pd.NA:
        return True
    if isinstance(value, float) and math.isnan(value):
        return True
    return isinstance(value, str) and not value.strip()


def _check_fields(frame: Any, markers: dict[str, int], sheet: str, label: str,
                 exact: bool = True) -> list[str]:
    columns = [str(column) for column in frame.columns]
    if len(set(columns)) != len(columns):
        raise ValueError(f"{label}: bảng dữ liệu có cột trùng tên — không ghi được theo đánh dấu")
    if not exact:
        return columns
    no_column = [name for name in markers if name not in columns]
    no_marker = [name for name in columns if name not in markers]
    if no_column or no_marker:
        parts = []
        if no_column:
            parts.append(f"ô đánh dấu không có cột dữ liệu: {', '.join(no_column)}")
        if no_marker:
            parts.append(f"cột dữ liệu không có ô đánh dấu: {', '.join(no_marker)}")
        raise ValueError(
            f"{label}: trường đánh dấu của sheet '{sheet}' không khớp cột dữ liệu — {'; '.join(parts)}"
        )
    return columns


def _merges(root: Any) -> list[_Box]:
    boxes: list[_Box] = []
    container = root.find(q("mergeCells"))
    for merge in [] if container is None else container.findall(q("mergeCell")):
        ends = (merge.get("ref") or "").split(":")
        try:
            (row1, col1), (row2, col2) = split_ref(ends[0]), split_ref(ends[-1])
        except ValueError:
            continue
        boxes.append((min(row1, row2), min(col1, col2), max(row1, row2), max(col1, col2)))
    return boxes


def _check_room(
    rows: dict[int, dict[int, Any]], shared: list[str], merges: list[_Box], anchors: list[_Box],
    marker_row: int, count: int, span: tuple[int, int], sheet: str, label: str,
) -> None:
    """The n−1 rows under the marker row must be blank space inside the table's columns."""
    need = max(count - 1, 0)
    first_col, last_col = span
    for available in range(need):
        row = marker_row + 1 + available
        reason = _blocked(row, rows.get(row, {}), shared, merges, anchors, first_col, last_col)
        if reason:
            raise ValueError(
                f"{label}: sheet '{sheet}' cần {need} dòng trống dưới dòng đánh dấu (dòng "
                f"{marker_row}), hiện chỉ có {available} — dòng {row} {reason}. Hãy thêm dòng "
                f"trống vào file mẫu (hệ thống không tự chèn dòng)."
            )


def _blocked(
    row: int, cells: dict[int, Any], shared: list[str], merges: list[_Box], anchors: list[_Box],
    first_col: int, last_col: int,
) -> str | None:
    for col in sorted(cells):
        if first_col <= col <= last_col and cell_has_content(cells[col], shared):
            return f"ô {get_column_letter(col)}{row} đã có nội dung"
    for row1, col1, row2, col2 in merges:
        if row1 <= row <= row2 and col1 <= last_col and col2 >= first_col:
            return (f"thuộc vùng gộp ô {get_column_letter(col1)}{row1}:"
                    f"{get_column_letter(col2)}{row2}")
    for row1, col1, row2, col2 in anchors:
        if row1 <= row <= row2 and col1 <= last_col and col2 >= first_col:
            return "có hình ảnh/biểu đồ neo vào"
    return None


def _plain(value: Any, column: str, label: str) -> Any:
    """Frame value → ``None`` / bool / number / date / str, formula triggers neutralized."""
    value = _cell_value(value)
    if value is None or isinstance(value, (bool, datetime, date)):
        return value
    if isinstance(value, Decimal):
        value = float(value)
    if isinstance(value, (int, float)):
        if isinstance(value, float) and not math.isfinite(value):
            if math.isnan(value):
                return None
            raise ValueError(f"{label}: cột '{column}' có giá trị vô cực — không ghi được vào Excel")
        return value
    text = str(value)
    return neutralize_cell(text) if text.strip() else None


#: Month-year text (``"09/2026"``) — read ONLY under a marker whose format shows no day
#: (``mm/yyyy``), as the 1st of that month (what Excel stores when a month is typed there).
_MONTH_TEXT_FORMATS = ("%m/%Y", "%Y-%m")


def _dated(value: Any, kind: str | None, column: str, unparsed: dict[str, int],
           undated: dict[str, int]) -> Any:
    """Date TEXT under a date-formatted marker becomes a real date (tables travel between
    steps as JSON, so a date arrives as ``"01/10/2026"``). Day-first, exact formats — the
    same ones the fill mode reads (``_DATE_TEXT_FORMATS``), plus month-year text under a
    month-only marker (``kind == "month"``); an unreadable text is kept and counted for a
    warning, never guessed. A date VALUE under a non-date marker is counted for a warning
    (it would show as a serial number)."""
    if kind is None:
        if isinstance(value, (datetime, date)):
            undated[column] = undated.get(column, 0) + 1
        return value
    if not isinstance(value, str):
        return value
    for fmt in _DATE_TEXT_FORMATS + (_MONTH_TEXT_FORMATS if kind == "month" else ()):
        try:
            return datetime.strptime(value.strip(), fmt)
        except ValueError:
            continue
    unparsed[column] = unparsed.get(column, 0) + 1
    return value


# ── write ────────────────────────────────────────────────────────────────────────


def _splice_rows(xml: str, prefix: str, written: dict[int, dict[int, str]], label: str) -> str:
    """Replace / add the written cells inside ``<sheetData>``; every other byte is kept."""
    start = re.search(rf"<{re.escape(prefix)}sheetData(?=[\s/>])[^>]*?>", xml)
    end = xml.find(f"</{prefix}sheetData>")
    if start is None or start.group().endswith("/>") or end < 0:
        raise ValueError(f"{label}: không tìm thấy vùng dữ liệu (sheetData) của sheet")
    body = xml[start.end():end]
    pending = sorted(written)
    out: list[str] = []
    pos = 0
    for match in iter_elements(body, prefix, "row"):
        row_no = int(attrs(open_tag(match.group()))["r"])
        out.append(body[pos:match.start()])
        while pending and pending[0] < row_no:
            out.append(_new_row(prefix, pending[0], written[pending.pop(0)]))
        if pending and pending[0] == row_no:
            out.append(_patch_row(match.group(), prefix, written[pending.pop(0)], label))
        else:
            out.append(match.group())
        pos = match.end()
    out.extend(_new_row(prefix, row, written[row]) for row in pending)
    out.append(body[pos:])
    return xml[:start.end()] + "".join(out) + xml[end:]


def _new_row(prefix: str, row: int, cells: dict[int, str]) -> str:
    return f'<{prefix}row r="{row}">' + "".join(cells[c] for c in sorted(cells)) + f"</{prefix}row>"


def _patch_row(element: str, prefix: str, cells: dict[int, str], label: str) -> str:
    head = open_tag(element)
    if head.endswith("/>"):
        head, body = head[:-2].rstrip() + ">", ""
    else:
        body = element[len(head):-len(f"</{prefix}row>")]
    merged: dict[int, str] = {}
    leftover = body
    for match in iter_elements(body, prefix, "c"):
        merged[split_ref(attrs(open_tag(match.group()))["r"])[1]] = match.group()
        leftover = leftover.replace(match.group(), "", 1)
    if leftover.strip():
        raise ValueError(f"{label}: dòng {attrs(head).get('r')} có cấu trúc XML không hỗ trợ")
    merged.update(cells)
    if "spans" in attrs(head):
        head = re.sub(r"""\bspans=(["']).*?\1""", f'spans="{min(merged)}:{max(merged)}"', head, count=1)
    return head + "".join(merged[c] for c in sorted(merged)) + f"</{prefix}row>"


def _extend_ranges(
    xml: str, prefix: str, marker_row: int, last_row: int, first_col: int, last_col: int,
) -> str:
    def dimension(match: re.Match[str]) -> str:
        ref = extend_dimension(match.group(3), last_row, first_col, last_col)
        return f"{match.group(1)}{match.group(2)}{ref}{match.group(2)}"

    xml = re.sub(rf"""(<{re.escape(prefix)}dimension\b[^>]*?\bref=)(["'])(.*?)\2""", dimension,
                 xml, count=1)
    if last_row <= marker_row:
        return xml

    def sqref_attr(match: re.Match[str]) -> str:
        grown = extend_sqref(match.group(3), marker_row, last_row)
        return f"{match.group(1)}{match.group(2)}{grown}{match.group(2)}"

    xml = re.sub(r"""(<(?:\w+:)?(?:dataValidation|conditionalFormatting)\b[^>]*?\bsqref=)(["'])(.*?)\2""",
                 sqref_attr, xml)
    # x14 extensions (cross-sheet list validations, newer rule types) keep the range in an
    # ``<xm:sqref>`` element instead of an attribute.
    return re.sub(r"(<((?:\w+:)?)sqref>)([^<]*)(</\2sqref>)",
                  lambda m: m.group(1) + extend_sqref(m.group(3), marker_row, last_row) + m.group(4),
                  xml)


def _write_parts(
    infos: list[zipfile.ZipInfo], parts: dict[str, bytes], target: str, sheet_xml: bytes,
) -> bytes:
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as archive:
        for info in infos:
            archive.writestr(copy(info), sheet_xml if info.filename == target else parts[info.filename])
    return out.getvalue()


def _assert_fidelity(template: bytes, content: bytes, target: str, label: str) -> None:
    """R-6(a), checked on the produced bytes: same parts in the same order, all but the
    target sheet byte-identical, and the target sheet still well-formed."""
    with zipfile.ZipFile(io.BytesIO(template)) as before, zipfile.ZipFile(io.BytesIO(content)) as after:
        if before.namelist() != after.namelist():
            raise ValueError(f"{label}: file kết quả lệch danh sách phần so với file mẫu")
        changed = [name for name in before.namelist()
                   if name != target and before.read(name) != after.read(name)]
        if changed:
            raise ValueError(f"{label}: file kết quả đổi phần ngoài sheet đích: {', '.join(changed)}")
        parse_xml(after.read(target), target)


__all__ = ["MARKER", "fill_marker_template", "xlsx_marker_names"]
