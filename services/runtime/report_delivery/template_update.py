"""Write verified values into the matching rows of a COPY of a workbook (spec
``cowork-sheet-row-enrich`` H7, ``template.mode = "update_by_key"``).

Where ``template_writer.fill_template_sheet`` REPLACES a sheet's data block, this module
UPDATES chosen cells of rows that already exist — the person's own list — so hyperlinks,
styles, column widths, other columns and other sheets stay as they were and only verified
numbers change. Validation tier of the harness: a value is written ONLY when it is
non-null and passes the drop sanity check; anything else keeps the old cell and says why
in the row's note.

Contract::

    key   = {"header": None, "from": "__row_key", "kind": "sheet_row"}   # r<n> ⇒ Excel row n
    set   = [{"header": <column>, "from": <field>, "approx_from"?: <field>__approx,
              "reason_from"?: <field>__reason, "label"?: <text for the note>,
              "kind"?: "number" | "text"}]                     # default "number"
    stamp = {"header": <time column>}            # stamped only when ≥1 value was written
    note  = {"header": <note column>, "create"?: bool}   # created (header style copied)

Rules (from the business decisions validated by the spike):

* a null value never overwrites a cell; its ``reason_from`` (else ``missing``) goes in the note;
* a value that drops more than :data:`MAX_DROP_RATIO` below an old value of at least
  :data:`DROP_CHECK_MIN_BASE` is suspicious (wrong target / hidden counter) — NOT written,
  reason ``drop_suspicious``;
* an approximate value stays NUMERIC with :data:`APPROX_NUMBER_FORMAT` so it shows ``~1,3K``;
* a ``kind: "text"`` item (H11 §6) writes the string as is — no drop check, no approx — with
  a leading :data:`FORMULA_TRIGGERS` character escaped by ``'`` (formula injection), and a
  cell left in :data:`APPROX_NUMBER_FORMAT` by an earlier run reset to ``General``;
* a row whose ``__read_status`` is ``failed`` is left untouched except for a ❌ note.

The frame columns follow H4: ``__row_key``, ``<field>``, ``<field>__approx``,
``<field>__reason``, ``__read_status``, ``__read_reason``. Returns :class:`TemplateUpdate` —
a :class:`TemplateFill` with an extra ``diff`` (one entry per row × field) for the result
card. Fail-loud: macros / drawings, an unknown key kind, a malformed or out-of-table row key,
a missing column — each raises ``ValueError`` rather than writing a wrong copy.
"""

from __future__ import annotations

import io
from dataclasses import dataclass
from datetime import datetime
from typing import Any
from zoneinfo import ZoneInfo

from services.runtime.sheet_profile import check_workbook_supported, parse_row_key
from services.runtime.text_utils import alnum_key_vi

from .template_writer import (
    TemplateFill,
    _apply_style,
    _cell_value,
    _locate_header_row,
    _style_of,
)

#: Approximate values stay numbers (summable/filterable) but display "~1,3K" / "~2,4Tr".
APPROX_NUMBER_FORMAT = '[>=1000000]"~"0.0,,"Tr";[>=1000]"~"0.0,"K";0'
#: A verified value below ``old * (1 - MAX_DROP_RATIO)`` is treated as suspicious …
MAX_DROP_RATIO = 0.2
#: … but only when the old value is at least this large (small counts move a lot).
DROP_CHECK_MIN_BASE = 50
#: The stamp and note times are the person's wall-clock time (Excel has no timezone).
STAMP_TIMEZONE = "Asia/Ho_Chi_Minh"
#: Width given to a note column this module creates.
NOTE_COLUMN_WIDTH = 60
KEY_KIND_SHEET_ROW = "sheet_row"
#: ``set[].kind`` values: a number (default) or a text such as a video title (H11 §6).
SET_KIND_NUMBER, SET_KIND_TEXT = "number", "text"
#: A text starting with one of these would be read as a formula by Excel / openpyxl
#: (rules §8.6 step 5): it is written with a leading ``'`` instead.
FORMULA_TRIGGERS = ("=", "+", "-", "@", "\t", "\r")

#: Vietnamese text for every reason code a row can carry (H3 page-read codes, the drop
#: rule, link validation, device job failures). An unknown code falls back to
#: :func:`reason_text`'s generic sentence, which still names the code.
REASON_TEXT: dict[str, str] = {
    "login_wall": "trang yêu cầu đăng nhập / chặn truy cập",
    "post_id_not_found": "không xác định được ID của nội dung trong link",
    "id_mismatch": "link chuyển hướng sang nội dung khác",
    "id_ambiguous": "trang chứa nhiều nội dung, không xác định được đúng nội dung của link",
    "post_not_in_page": "không tìm thấy số liệu của đúng nội dung (bị xoá/riêng tư "
                        "hoặc trang đổi cấu trúc)",
    "page_no_data": "trang không có dữ liệu (bị chặn hoặc yêu cầu đăng nhập)",
    "missing": "trang không hiển thị số này",
    "unparsed": "không đọc được định dạng số",
    "comments_restricted": "trang giới hạn bình luận, không xác minh được",
    "drop_suspicious": "giảm bất thường so với lần trước",
    "link_invalid": "link không hợp lệ (không phải http/https)",
    "paused_after_failures": "em tạm dừng vì nhiều dòng lỗi liên tiếp — chưa đọc dòng này",
    "login_required": "trình duyệt chưa đăng nhập trang này",
    "timeout": "trang phản hồi quá lâu",
    "expired": "lượt đọc trang hết hạn trước khi máy nhận việc",
    "cancelled": "lượt đọc trang đã bị huỷ",
    "device_offline": "máy của anh chị đang ngoại tuyến",
    "device_unavailable": "không kết nối được máy của anh chị",
    "device_revoked": "máy đã bị gỡ liên kết",
    "origin_mismatch": "link dẫn sang trang chưa được cho phép đọc",
    "step_failed": "một bước đọc trang bị lỗi",
    "capture_too_large": "trang quá lớn để lưu lại",
    # R-20: the browser landed on its own network error page (extension
    # ``capture_page`` refusal ``step_<n>_page_unreachable``), so nothing was read.
    "page_unreachable": "không mở được trang (mạng/VPN chặn hoặc trang không phản hồi)",
}


@dataclass(frozen=True)
class TemplateUpdate(TemplateFill):
    """:class:`TemplateFill` + ``diff[{row_key, label, field, old, new, approx, note}]``."""

    diff: tuple[dict[str, Any], ...] = ()


#: Field-level reasons whose :data:`REASON_TEXT` sentence says "số" — a text column (a
#: video title) reads them as a value instead (R-15); page-level reasons stay as they are.
TEXT_REASON_TEXT: dict[str, str] = {
    "missing": "trang không hiển thị nội dung này",
    "unparsed": "không đọc được nội dung này",
}


def reason_text(code: Any) -> str:
    """Vietnamese sentence for a reason code (``step_<n>_<code>`` is matched by its tail)."""
    raw = str(code or "").strip()
    if not raw:
        return "không rõ lý do"
    if raw in REASON_TEXT:
        return REASON_TEXT[raw]
    parts = raw.split("_", 2)
    if len(parts) == 3 and parts[0] == "step" and parts[1].isdigit() and parts[2] in REASON_TEXT:
        return REASON_TEXT[parts[2]]
    return f"lỗi khi đọc trang ({raw})"


def update_cells_by_key(
    frame: Any, template: bytes, *, sheet: str | None, key: dict, set: list,  # noqa: A002
    stamp: dict | None = None, note: dict | None = None, label: str = "workbook",
    now: datetime | None = None, max_drop_ratio: float = MAX_DROP_RATIO,
    drop_check_min_base: float = DROP_CHECK_MIN_BASE,
) -> TemplateUpdate:
    """Update the rows of ``template`` named by ``frame[key.from]``; return the new bytes."""
    from openpyxl import load_workbook

    from services.runtime.excel_sheets import list_sheets, resolve_configured_sheet
    from services.runtime.sheet_profile import sheet_header_row

    check_workbook_supported(template, label)
    items = _set_items(set, label)
    key_from = _key_from(key, label)
    if key_from not in frame.columns:
        raise ValueError(f"{label}: dữ liệu kết quả thiếu cột khoá '{key_from}'")
    records = _records(frame, key_from, items, label)

    sheets = list_sheets(template)
    target = resolve_configured_sheet(sheets, sheet=sheet) if sheet else None
    target = target or next((item.name for item in sheets if item.visible), None)
    if target is None:
        raise ValueError(f"{label} không có sheet nào hiển thị")
    workbook = load_workbook(io.BytesIO(template))
    worksheet = workbook[target]
    # Same two-step as the fill writer: the row that holds the columns we write, else the
    # shared detector (the one ``sheet_profile.link_rows`` used to mint the row keys).
    wanted = [item["header"] for item in items] + [
        _text(cfg.get("header")) for cfg in (stamp, note) if isinstance(cfg, dict)]
    header_row = _locate_header_row(worksheet, wanted) or sheet_header_row(template, target)
    positions = _header_positions(worksheet, header_row)
    columns = [_require_column(item["header"], positions, target, label) for item in items]
    stamp_col = _stamp_column(stamp, positions, target, label)
    note_col = _note_column(note, worksheet, header_row, positions, target, label)
    stamp_format = _column_date_format(worksheet, header_row, stamp_col)
    moment = (now or datetime.now(ZoneInfo(STAMP_TIMEZONE))).replace(tzinfo=None, microsecond=0)

    last_row = int(worksheet.max_row or header_row)
    diff: list[dict[str, Any]] = []
    for row, record in records:
        if row <= header_row or row > last_row:
            raise ValueError(
                f"{label}: dòng r{row} không nằm trong bảng của sheet '{target}' "
                f"(dữ liệu từ dòng {header_row + 1} đến {last_row})")
        outcomes = _apply_row(worksheet, row, record, items, columns,
                              max_drop_ratio, drop_check_min_base)
        if outcomes is not None and stamp_col is not None and any(o["written"] for o in outcomes):
            _stamp(worksheet.cell(row=row, column=stamp_col), moment, stamp_format)
        text = _note_text(record, items, outcomes, moment)
        if note_col is not None:
            worksheet.cell(row=row, column=note_col, value=text)
        for index, item in enumerate(items):
            outcome = outcomes[index] if outcomes is not None else None
            old = worksheet.cell(row=row, column=columns[index]).value
            diff.append({
                "row_key": f"r{row}", "label": item["label"], "field": item["from"],
                "old": outcome["old"] if outcome else _diff_old(old),
                "new": outcome["new"] if outcome else None,
                "approx": bool(outcome and outcome["written"] and outcome["approx"]),
                "note": text,
            })

    out = io.BytesIO()
    workbook.save(out)
    return TemplateUpdate(out.getvalue(), target, len(records), (), tuple(diff))


# ── row logic ────────────────────────────────────────────────────────────────────


def _apply_row(
    worksheet: Any, row: int, record: dict[str, Any], items: list[dict[str, Any]],
    columns: list[int], max_drop_ratio: float, drop_check_min_base: float,
) -> list[dict[str, Any]] | None:
    """Write one row's verified values; ``None`` when the whole row failed to read."""
    if str(record.get("__read_status") or "").strip() == "failed":
        return None
    outcomes: list[dict[str, Any]] = []
    for item, col in zip(items, columns):
        cell = worksheet.cell(row=row, column=col)
        old = cell.value
        is_text = item["kind"] == SET_KIND_TEXT
        value = (_safe_text(record.get(item["from"])) if is_text
                 else _number(record.get(item["from"])))
        approx = (not is_text and bool(item.get("approx_from"))
                  and _truthy(record.get(item.get("approx_from"))))
        reason = ""
        if value is None:
            reason = _text(record.get(item.get("reason_from"))) or "missing"
        elif not is_text and _suspicious_drop(old, value, max_drop_ratio, drop_check_min_base):
            reason = "drop_suspicious"
        written = not reason
        if written:
            cell.value = value
            if approx:
                cell.number_format = APPROX_NUMBER_FORMAT
            elif cell.number_format == APPROX_NUMBER_FORMAT:
                cell.number_format = "General"
        outcomes.append({"written": written, "old": _diff_old(old), "new": value if written else None,
                         "approx": approx, "reason": reason})
    return outcomes


def _suspicious_drop(old: Any, value: float, ratio: float, base: float) -> bool:
    if isinstance(old, bool) or not isinstance(old, (int, float)):
        return False
    return old >= base and value < old * (1 - ratio)


def _note_text(
    record: dict[str, Any], items: list[dict[str, Any]],
    outcomes: list[dict[str, Any]] | None, moment: datetime,
) -> str:
    if outcomes is None:
        reason = reason_text(record.get("__read_reason"))
        return f"❌ {moment:%d/%m %H:%M} không lấy được dữ liệu: {reason} — giữ nguyên số cũ"
    parts: list[str] = []
    for item, outcome in zip(items, outcomes):
        if not outcome["written"]:
            reason = outcome["reason"]
            text = (TEXT_REASON_TEXT.get(str(reason or ""))
                    if item["kind"] == SET_KIND_TEXT else None) or reason_text(reason)
            parts.append(f"{item['label']}: {text} — giữ nguyên")
        elif outcome["approx"]:
            parts.append(f"{item['label']}: trang chỉ hiện số làm tròn ({approx_text(outcome['new'])})")
    if not parts:
        return f"✅ Đã cập nhật đủ {len(items)} chỉ số"
    icon = "⚠" if any(not outcome["written"] for outcome in outcomes) else "✅"
    return f"{icon} " + "; ".join(parts)


def approx_text(value: Any) -> str:
    """How :data:`APPROX_NUMBER_FORMAT` shows ``value`` at the vi locale (``~1,3K``)."""
    number = float(value)
    for scale, unit in ((1_000_000, "Tr"), (1_000, "K")):
        if number >= scale:
            return f"~{number / scale:.1f}".replace(".", ",") + unit
    return f"{int(number)}"


def _stamp(cell: Any, moment: datetime, column_format: str | None) -> None:
    original = cell.number_format
    cell.value = moment
    if column_format and not _is_date_format(original):
        cell.number_format = column_format


# ── config + frame parsing ───────────────────────────────────────────────────────


def _key_from(key: Any, label: str) -> str:
    if not isinstance(key, dict) or str(key.get("kind") or "") != KEY_KIND_SHEET_ROW:
        raise ValueError(f"{label}: chỉ hỗ trợ khoá dòng kind='{KEY_KIND_SHEET_ROW}'")
    key_from = str(key.get("from") or "").strip()
    if not key_from:
        raise ValueError(f"{label}: thiếu key.from")
    return key_from


def _set_items(raw: Any, label: str) -> list[dict[str, Any]]:
    if not isinstance(raw, list) or not raw:
        raise ValueError(f"{label}: update_by_key cần danh sách 'set' không rỗng")
    items: list[dict[str, Any]] = []
    for entry in raw:
        if not isinstance(entry, dict):
            raise ValueError(f"{label}: mỗi mục 'set' phải là object")
        header, source = _text(entry.get("header")), _text(entry.get("from"))
        if not header or not source:
            raise ValueError(f"{label}: mỗi mục 'set' cần 'header' và 'from'")
        kind = _text(entry.get("kind")) or SET_KIND_NUMBER
        if kind not in (SET_KIND_NUMBER, SET_KIND_TEXT):
            raise ValueError(f"{label}: 'set[].kind' phải là '{SET_KIND_NUMBER}' hoặc "
                             f"'{SET_KIND_TEXT}', nhận '{kind}'")
        items.append({**entry, "header": header, "from": source, "kind": kind,
                      "label": _text(entry.get("label")) or header})
    return items


def _records(
    frame: Any, key_from: str, items: list[dict[str, Any]], label: str,
) -> list[tuple[int, dict[str, Any]]]:
    rows = [dict(zip(frame.columns, values)) for values in frame.itertuples(index=False, name=None)]
    readable = [r for r in rows if str(r.get("__read_status") or "").strip() != "failed"]
    # A frame where EVERY row failed carries no field columns at all (H6 collect) — fine.
    # Otherwise a configured field the frame lacks is a wiring error, not a null value.
    missing = [item["from"] for item in items if item["from"] not in frame.columns]
    if missing and readable:
        raise ValueError(f"{label}: dữ liệu kết quả thiếu cột: {', '.join(missing)}")
    out: list[tuple[int, dict[str, Any]]] = []
    seen: dict[int, None] = {}
    for record in rows:
        row = parse_row_key(record.get(key_from))
        if row is None:
            raise ValueError(f"{label}: khoá dòng không hợp lệ: {record.get(key_from)!r}")
        if row in seen:
            raise ValueError(f"{label}: khoá dòng r{row} xuất hiện nhiều lần")
        seen[row] = None
        out.append((row, record))
    return out


# ── sheet helpers ────────────────────────────────────────────────────────────────


def _header_positions(worksheet: Any, header_row: int) -> dict[str, int]:
    positions: dict[str, int] = {}
    for cell in worksheet[header_row]:
        text = _text(cell.value)
        if text and text not in positions:
            positions[text] = cell.column
    return positions


def _match_column(header: str, positions: dict[str, int]) -> int | None:
    if header in positions:
        return positions[header]
    folded = [col for name, col in positions.items() if alnum_key_vi(name) == alnum_key_vi(header)]
    return folded[0] if len(folded) == 1 and alnum_key_vi(header) else None


def _require_column(header: str, positions: dict[str, int], sheet: str, label: str) -> int:
    col = _match_column(header, positions)
    if col is None:
        raise ValueError(f"{label}: sheet '{sheet}' không có cột '{header}'; "
                         f"cột hiện có: {', '.join(positions)}")
    return col


def _stamp_column(stamp: Any, positions: dict[str, int], sheet: str, label: str) -> int | None:
    header = _text(stamp.get("header")) if isinstance(stamp, dict) else ""
    return _require_column(header, positions, sheet, label) if header else None


def _note_column(
    note: Any, worksheet: Any, header_row: int, positions: dict[str, int], sheet: str, label: str,
) -> int | None:
    header = _text(note.get("header")) if isinstance(note, dict) else ""
    if not header:
        return None
    col = _match_column(header, positions)
    if col is not None:
        return col
    if not note.get("create"):
        raise ValueError(f"{label}: sheet '{sheet}' không có cột ghi chú '{header}'")
    last = max(positions.values()) if positions else 0
    cell = worksheet.cell(row=header_row, column=last + 1, value=header)
    if last:
        _apply_style(cell, _style_of(worksheet.cell(row=header_row, column=last)))
    worksheet.column_dimensions[cell.column_letter].width = NOTE_COLUMN_WIDTH
    positions[header] = cell.column
    return cell.column


def _column_date_format(worksheet: Any, header_row: int, col: int | None) -> str | None:
    """The date number_format the stamp column already uses (first data cell that has one)."""
    if col is None:
        return None
    for row in range(header_row + 1, int(worksheet.max_row or header_row) + 1):
        fmt = worksheet.cell(row=row, column=col).number_format
        if _is_date_format(fmt):
            return fmt
    return None


def _is_date_format(fmt: Any) -> bool:
    from openpyxl.styles.numbers import is_date_format

    return bool(fmt) and fmt != "General" and is_date_format(fmt)


# ── value helpers ────────────────────────────────────────────────────────────────


def _number(value: Any) -> int | float | None:
    value = _cell_value(_null_to_none(value))
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, float):
        return int(value) if value.is_integer() else value
    return value if isinstance(value, int) else None


def _safe_text(value: Any) -> str | None:
    """A text field's value to write: ``None`` unless a non-empty ``str`` (the reader already
    normalised it, H11 §3); characters a worksheet cannot hold are dropped (openpyxl would
    raise and lose the whole copy); a formula-looking text gets a leading ``'``."""
    from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE

    value = _null_to_none(value)
    if not isinstance(value, str):
        return None
    value = ILLEGAL_CHARACTERS_RE.sub("", value)
    if not value:
        return None
    return "'" + value if value.startswith(FORMULA_TRIGGERS) else value


def _diff_old(value: Any) -> Any:
    if value is None or isinstance(value, (int, float, str)) and not isinstance(value, bool):
        return value
    return str(value)


def _truthy(value: Any) -> bool:
    value = _null_to_none(value)
    if isinstance(value, str):
        return value.strip().lower() in ("true", "1", "yes")
    return bool(value) if value is not None else False


def _text(value: Any) -> str:
    value = _null_to_none(value)
    return "" if value is None else str(value).strip()


def _null_to_none(value: Any) -> Any:
    if value is None:
        return None
    try:
        import pandas as pd

        if value is pd.NA or value is pd.NaT:
            return None
    except ImportError:  # pragma: no cover - pandas ships with the runtime
        pass
    if isinstance(value, float) and value != value:  # NaN
        return None
    return value


__all__ = [
    "APPROX_NUMBER_FORMAT",
    "DROP_CHECK_MIN_BASE",
    "FORMULA_TRIGGERS",
    "MAX_DROP_RATIO",
    "REASON_TEXT",
    "TemplateUpdate",
    "approx_text",
    "reason_text",
    "update_cells_by_key",
]
