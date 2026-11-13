"""Low-level OOXML helpers for writing a worksheet IN PLACE (no openpyxl round-trip).

Used by ``template_marker`` (spec ``hr-12-bhxh-decrease-resigned`` R-6/R-7): every XML part is
READ with ``defusedxml`` (XXE / entity-expansion blocked, DTD refused) and the target sheet is
WRITTEN by splicing its original text, so namespace declarations, ``mc:Ignorable`` prefixes
and every element this module does not touch stay byte-for-byte as the template had them.
Generic — nothing here knows any particular form.
"""

from __future__ import annotations

import posixpath
import re
from datetime import date, datetime
from typing import Any, Iterator
from xml.sax.saxutils import escape

from defusedxml import ElementTree as SafeET
from openpyxl.utils.cell import column_index_from_string, get_column_letter

NS_MAIN = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
NS_REL = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
NS_PKG_REL = "http://schemas.openxmlformats.org/package/2006/relationships"
NS_XDR = "http://schemas.openxmlformats.org/drawingml/2006/spreadsheetDrawing"
_DRAWING_REL_SUFFIX = "/drawing"

_REF = re.compile(r"^\$?([A-Za-z]{1,3})\$?(\d+)$")
_REF_END = re.compile(r"^(\$?[A-Za-z]{0,3})(\$?)(\d*)$")
#: XML 1.0 forbids these control characters; Excel stores them as ``_xHHHH_``.
_ILLEGAL_XML = re.compile("[\x00-\x08\x0b\x0c\x0e-\x1f￾￿]")
#: A literal ``_xHHHH_`` in user text would be DECODED by Excel — escape its underscore.
_EXCEL_ESCAPE_LIKE = re.compile(r"_(x[0-9A-Fa-f]{4}_)")
_ENCODING_DECL = re.compile(rb"^\s*<\?xml[^>]*encoding=[\"']([^\"']+)[\"']")


def q(tag: str, ns: str = NS_MAIN) -> str:
    return f"{{{ns}}}{tag}"


def parse_xml(data: bytes, what: str) -> Any:
    """Parse one package part with ``defusedxml`` — a DTD / entity is refused, not resolved."""
    try:
        return SafeET.fromstring(data, forbid_dtd=True)
    except Exception as exc:  # noqa: BLE001 - defusedxml/expat raise several unrelated types
        raise ValueError(f"{what} không đọc được (XML không hợp lệ hoặc bị chặn): {exc}") from exc


def decode_part(data: bytes, what: str) -> str:
    """Text of a part we splice. OOXML parts are UTF-8; anything else is refused (we would
    otherwise re-encode it and change bytes we promised to keep)."""
    declared = _ENCODING_DECL.match(data)
    if declared and declared.group(1).decode("ascii", "replace").lower().replace("_", "-") not in (
        "utf-8", "utf8"
    ):
        raise ValueError(f"{what} dùng bảng mã {declared.group(1).decode()} — chỉ hỗ trợ UTF-8")
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise ValueError(f"{what} không phải UTF-8 hợp lệ") from exc


# ── package navigation ───────────────────────────────────────────────────────────


def _rels_path(part: str) -> str:
    folder, name = posixpath.split(part)
    return posixpath.join(folder, "_rels", f"{name}.rels")


def _resolve_target(part: str, target: str) -> str:
    if target.startswith("/"):
        return target.lstrip("/")
    return posixpath.normpath(posixpath.join(posixpath.dirname(part), target))


def _relationships(parts: dict[str, bytes], part: str) -> list[tuple[str, str, str]]:
    """``[(id, type, resolved target)]`` of ``part`` (empty when it has no rels part)."""
    rels = parts.get(_rels_path(part))
    if rels is None:
        return []
    root = parse_xml(rels, _rels_path(part))
    return [
        (rel.get("Id", ""), rel.get("Type", ""), _resolve_target(part, rel.get("Target", "")))
        for rel in root.findall(q("Relationship", NS_PKG_REL))
        if rel.get("TargetMode") != "External"
    ]


def workbook_sheet_part(parts: dict[str, bytes], sheet: str, label: str) -> str:
    """Zip part name of worksheet ``sheet`` (via ``xl/workbook.xml`` + its rels)."""
    workbook = parse_xml(_require(parts, "xl/workbook.xml", label), "xl/workbook.xml")
    targets = {rid: target for rid, _type, target in _relationships(parts, "xl/workbook.xml")}
    for node in workbook.iter(q("sheet")):
        if node.get("name") == sheet:
            part = targets.get(node.get(q("id", NS_REL), ""))
            if part and part in parts:
                return part
    raise ValueError(f"{label}: không tìm thấy phần XML của sheet '{sheet}'")


def workbook_uses_1904(parts: dict[str, bytes], label: str) -> bool:
    workbook = parse_xml(_require(parts, "xl/workbook.xml", label), "xl/workbook.xml")
    props = workbook.find(q("workbookPr"))
    return props is not None and props.get("date1904", "").lower() in ("1", "true")


#: Built-in number formats Excel renders as a date/time (ECMA-376 §18.8.30) → their codes.
_BUILTIN_DATE_FMTS = {
    14: "m/d/yyyy", 15: "d-mmm-yy", 16: "d-mmm", 17: "mmm-yy", 18: "h:mm AM/PM",
    19: "h:mm:ss AM/PM", 20: "h:mm", 21: "h:mm:ss", 22: "m/d/yy h:mm", 45: "mm:ss",
    46: "[h]:mm:ss", 47: "mmss.0",
}
#: Literal text / colours / locales / conditions / padding (``_x``) and fill (``*x``) in a
#: format code — stripped before looking for date tokens.
_FORMAT_NOISE = re.compile(r'"[^"]*"|\[[^\]]*\]|\\.|_.|\*.')


def _date_kind(code: str) -> str | None:
    """``"date"`` (shows a day), ``"month"`` (month / year, no day — ``mm/yyyy``, ``mmm``) or
    ``None`` (not a date format). ``m`` next to ``h``/``s`` is minutes, not a month."""
    bare = _FORMAT_NOISE.sub("", code).lower()
    if "d" in bare:
        return "date"
    if "y" in bare or ("m" in bare and not any(ch in bare for ch in "hs")):
        return "month"
    return None


def date_styles(parts: dict[str, bytes]) -> dict[str, str]:
    """``{s= index: "date" | "month"}`` of every style whose number format shows a date — the
    template's own word on which marker cells hold dates (a cell formatted ``dd/mm/yyyy``
    must receive a date, not the text ``"01/10/2026"``; one formatted ``mm/yyyy`` a month)."""
    data = parts.get("xl/styles.xml")
    if data is None:
        return {}
    root = parse_xml(data, "xl/styles.xml")
    custom: dict[int, str] = {}
    num_fmts = root.find(q("numFmts"))
    for fmt in num_fmts.findall(q("numFmt")) if num_fmts is not None else ():
        try:
            custom[int(fmt.get("numFmtId", ""))] = fmt.get("formatCode", "")
        except ValueError:
            continue
    xfs = root.find(q("cellXfs"))
    out: dict[str, str] = {}
    for index, xf in enumerate(xfs.findall(q("xf")) if xfs is not None else ()):
        try:
            fmt_id = int(xf.get("numFmtId", "0"))
        except ValueError:
            continue
        kind = _date_kind(custom.get(fmt_id, _BUILTIN_DATE_FMTS.get(fmt_id, "")))
        if kind is None and fmt_id in _BUILTIN_DATE_FMTS and fmt_id not in custom:
            kind = "date"  # a built-in time format: a date value is still a serial there
        if kind:
            out[str(index)] = kind
    return out


def shared_strings(parts: dict[str, bytes]) -> list[str]:
    data = parts.get("xl/sharedStrings.xml")
    if data is None:
        return []
    root = parse_xml(data, "xl/sharedStrings.xml")
    return [_rich_text(item) for item in root.findall(q("si"))]


def drawing_anchors(parts: dict[str, bytes], sheet_part: str) -> list[tuple[int, int, int, int]]:
    """``[(row1, col1, row2, col2)]`` (1-based, inclusive) of every picture/chart/shape
    anchored on the sheet. VML (comments, legacy controls) is not a ``/drawing`` rel."""
    anchors: list[tuple[int, int, int, int]] = []
    for _rid, rel_type, target in _relationships(parts, sheet_part):
        if not rel_type.endswith(_DRAWING_REL_SUFFIX) or target not in parts:
            continue
        root = parse_xml(parts[target], target)
        for anchor in list(root):
            start = anchor.find(q("from", NS_XDR))
            if start is None:
                continue  # absoluteAnchor: positioned in EMU, bound to no cell
            end = anchor.find(q("to", NS_XDR))
            end = start if end is None else end
            anchors.append((_marker_int(start, "row") + 1, _marker_int(start, "col") + 1,
                            _marker_int(end, "row") + 1, _marker_int(end, "col") + 1))
    return anchors


def _marker_int(node: Any, tag: str) -> int:
    child = node.find(q(tag, NS_XDR))
    try:
        return int((child.text or "0").strip()) if child is not None else 0
    except ValueError:
        return 0


def _require(parts: dict[str, bytes], name: str, label: str) -> bytes:
    if name not in parts:
        raise ValueError(f"{label} thiếu phần {name} — không phải workbook .xlsx hợp lệ")
    return parts[name]


def _rich_text(node: Any) -> str:
    """Text of an ``<si>`` / ``<is>``: its ``<t>`` plus every run's ``<t>`` (phonetic excluded)."""
    texts = [child.text or "" for child in node.findall(q("t"))]
    texts += [run_t.text or "" for run in node.findall(q("r")) for run_t in run.findall(q("t"))]
    return "".join(texts)


# ── cells ────────────────────────────────────────────────────────────────────────


def split_ref(ref: str) -> tuple[int, int]:
    """``"AB12"`` → ``(12, 28)`` (row, column), 1-based."""
    match = _REF.match(ref or "")
    if not match:
        raise ValueError(f"tham chiếu ô không hợp lệ: {ref!r}")
    return int(match.group(2)), column_index_from_string(match.group(1).upper())


def cell_text(cell: Any, shared: list[str]) -> str | None:
    """Displayed text of a string cell (shared / inline / formula string), else ``None``."""
    kind = cell.get("t")
    if kind == "inlineStr":
        inline = cell.find(q("is"))
        return _rich_text(inline) if inline is not None else ""
    value = cell.find(q("v"))
    if kind == "s" and value is not None:
        try:
            return shared[int((value.text or "").strip())]
        except (ValueError, IndexError):
            return None
    if kind == "str" and value is not None:
        return value.text or ""
    return None


def cell_has_content(cell: Any, shared: list[str]) -> bool:
    if cell.find(q("f")) is not None:
        return True
    text = cell_text(cell, shared)
    if text is not None:
        return bool(text.strip())
    value = cell.find(q("v"))
    return value is not None and bool((value.text or "").strip())


def excel_serial(value: datetime, date1904: bool) -> float:
    """Days since the workbook epoch (1899-12-30 for the 1900 system, 1904-01-01 else).
    The 1900 system's fictitious 1900-02-29 only shifts dates before 1900-03-01."""
    epoch = datetime(1904, 1, 1) if date1904 else datetime(1899, 12, 30)
    delta = value.replace(tzinfo=None) - epoch
    return delta.days + delta.seconds / 86400 + delta.microseconds / 86_400_000_000


def number_text(value: float | int) -> str:
    if isinstance(value, float) and value.is_integer() and abs(value) < 1e15:
        return str(int(value))
    return repr(value) if isinstance(value, float) else str(value)


def build_cell(prefix: str, ref: str, style: str | None, value: Any, date1904: bool) -> str:
    """XML of one written cell. ``value`` is already plain Python (``None`` / bool / number /
    ``date``/``datetime`` / str). Text is an inline string so ``sharedStrings.xml`` is never
    touched; the template's style index is reused so ``styles.xml`` is never touched."""
    style_attr = f' s="{style}"' if style is not None else ""
    head = f'<{prefix}c r="{ref}"{style_attr}'
    if value is None:
        return head + "/>"
    if isinstance(value, bool):
        return f'{head} t="b"><{prefix}v>{int(value)}</{prefix}v></{prefix}c>'
    if isinstance(value, (datetime, date)):
        moment = value if isinstance(value, datetime) else datetime(value.year, value.month, value.day)
        value = excel_serial(moment, date1904)
    if isinstance(value, (int, float)):
        return f"{head}><{prefix}v>{number_text(value)}</{prefix}v></{prefix}c>"
    text = _EXCEL_ESCAPE_LIKE.sub(r"_x005F_\1", str(value))
    text = _ILLEGAL_XML.sub(lambda m: f"_x{ord(m.group()):04X}_", text)
    return (f'{head} t="inlineStr"><{prefix}is><{prefix}t xml:space="preserve">'
            f"{escape(text)}</{prefix}t></{prefix}is></{prefix}c>")


# ── text splicing ────────────────────────────────────────────────────────────────

_ATTR = re.compile(r"""([\w:.-]+)\s*=\s*(["'])(.*?)\2""", re.S)


def attrs(tag_text: str) -> dict[str, str]:
    return {name: value for name, _quote, value in _ATTR.findall(tag_text)}


def root_prefix(xml: str) -> str:
    """``"x:"`` when the sheet's main namespace is bound to a prefix, else ``""``."""
    match = re.search(r"<(?:(\w+):)?worksheet\b", xml)
    if not match:
        raise ValueError("phần XML của sheet không có thẻ worksheet")
    return f"{match.group(1)}:" if match.group(1) else ""


def iter_elements(text: str, prefix: str, tag: str) -> Iterator[re.Match[str]]:
    """Non-nested ``<prefix:tag …/>`` or ``<prefix:tag …>…</prefix:tag>`` occurrences."""
    name = re.escape(prefix + tag)
    pattern = re.compile(rf"<{name}(?=[\s/>])[^>]*?(?:/>|>.*?</{name}>)", re.S)
    return pattern.finditer(text)


def open_tag(element: str) -> str:
    return element[: element.index(">") + 1]


def extend_sqref(sqref: str, marker_row: int, last_row: int) -> str:
    """Grow every range of ``sqref`` that includes ``marker_row`` down to ``last_row``.
    Whole-column ranges (no row) already cover it and are left as they are."""
    out = []
    for ref in sqref.split():
        ends = ref.split(":")
        parsed = [_REF_END.match(end) for end in ends]
        if len(ends) > 2 or not all(parsed) or not all(m.group(3) for m in parsed):
            out.append(ref)
            continue
        rows = [int(m.group(3)) for m in parsed]
        if not (min(rows) <= marker_row <= max(rows)) or max(rows) >= last_row:
            out.append(ref)
            continue
        first, last = parsed[0], parsed[-1]
        out.append(f"{first.group(0)}:{last.group(1)}{last.group(2)}{last_row}")
    return " ".join(out)


def extend_dimension(ref: str, last_row: int, first_col: int, last_col: int) -> str:
    ends = ref.split(":")
    try:
        (row1, col1), (row2, col2) = split_ref(ends[0]), split_ref(ends[-1])
    except ValueError:
        return ref
    row1, row2 = min(row1, row2), max(row1, row2, last_row)
    col1, col2 = min(col1, first_col), max(col2, last_col)
    return f"{get_column_letter(col1)}{row1}:{get_column_letter(col2)}{row2}"


__all__ = [
    "attrs", "build_cell", "cell_has_content", "cell_text", "date_styles", "decode_part",
    "drawing_anchors",
    "extend_dimension", "extend_sqref", "iter_elements", "open_tag", "parse_xml", "q",
    "root_prefix", "shared_strings", "split_ref", "workbook_sheet_part", "workbook_uses_1904",
]
