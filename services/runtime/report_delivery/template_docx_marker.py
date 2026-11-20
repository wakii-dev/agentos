"""Fill a Word form template at its ``{{field}}`` markers (``template.mode = "marker"``, docx).

Spec ``docs/specs/hr-16-work-assignment-decision.html`` G-1 / G-4 — the Word counterpart of
:mod:`template_marker`: the form author types ``{{name}}`` where a value goes and the layout,
styles, numbering, header/footer and every other part stay untouched.

Marker grammar: ``{{`` + ``[a-z0-9_]+`` + ``}}``. Word may split one marker over several
``<w:r>`` runs; the text of a paragraph's runs is joined before matching, the value lands in
the marker's FIRST run (its formatting is kept) and the rest of the marker text is removed.

* **Scalar markers** (paragraphs, also inside table cells): take the value of the first record;
  every record must carry the same value, else ``ValueError`` naming the field.
* **Repeating row**: at most one table row holds the record-level markers; it is copied once
  per record (formatting kept). Zero records removes the row. The repeating row is the table
  row whose every non-empty cell is exactly one ``{{name}}``; a row mixing markers with prose
  is a scalar row. ≥2 such rows ⇒ ``ValueError``; none ⇒ every marker is a scalar.
* Filled markers lose their ``<w:highlight>``.
* Fail-loud (a wrong copy is never written): marker names ≠ frame columns (each name listed),
  a malformed ``{{…}}`` left in the text, markers in a header/footer (not supported), a macro
  document (``.docm``), an oversized or zip-bomb package, a DTD / entity in the XML (XXE).
* ONLY ``word/document.xml`` changes. Every other zip part is copied byte-for-byte in the same
  order, re-checked on the produced bytes.

Values are plain text (XML-escaped by the serializer, XML-illegal control characters dropped,
a newline written as a Word line break inside the cell);
the spreadsheet formula guard does not apply to Word. Pure bytes → bytes. Generic: no
form-specific names here.
"""

from __future__ import annotations

import io
import math
import re
import zipfile
from copy import copy, deepcopy
from datetime import date, datetime
from decimal import Decimal
from typing import Any

from defusedxml import ElementTree as SafeET
from lxml import etree

from .template_writer import TEMPLATE_MAX_BYTES, TemplateFill, _cell_value, _guard_decompressed_size

DOCX_PART = "word/document.xml"
DOCX_SUFFIX = ".docx"
DOCX_TYPE = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
_W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
_XML = "http://www.w3.org/XML/1998/namespace"
_MARKER = re.compile(r"\{\{([a-z0-9_]+)\}\}")
_ILLEGAL = re.compile("[\x00-\x08\x0b\x0c\x0e-\x1f￾￿]")
_RUNS = "./w:r | ./w:hyperlink/w:r | ./w:ins/w:r | ./w:smartTag/w:r"
_NS = {"w": _W}
_HEADER_FOOTER = re.compile(r"^word/(header|footer)\d*\.xml$")


def _w(tag: str) -> str:
    return f"{{{_W}}}{tag}"


# ── package ──────────────────────────────────────────────────────────────────────

def is_docx(content: bytes) -> bool:
    """True when the zip holds a Word body part (cheap sniff; validation is separate)."""
    try:
        with zipfile.ZipFile(io.BytesIO(content)) as archive:
            return DOCX_PART in archive.namelist()
    except zipfile.BadZipFile:
        return False


def _read_package(template: bytes, label: str) -> tuple[list[zipfile.ZipInfo], dict[str, bytes]]:
    if not template:
        raise ValueError(f"{label} rỗng")
    if len(template) > TEMPLATE_MAX_BYTES:
        raise ValueError(f"{label} vượt giới hạn {TEMPLATE_MAX_BYTES // (1024 * 1024)} MB")
    try:
        with zipfile.ZipFile(io.BytesIO(template)) as archive:
            _guard_decompressed_size(archive, template, label)  # zip-bomb bound first
            infos = archive.infolist()
            names = [info.filename for info in infos]
            if len(set(names)) != len(names):
                raise ValueError(f"{label} có phần zip trùng tên — không phải .docx hợp lệ")
            parts = {name: archive.read(name) for name in names}
    except zipfile.BadZipFile as exc:
        raise ValueError(f"{label} không phải tệp .docx hợp lệ") from exc
    if any(name.lower().endswith("vbaproject.bin") for name in parts) or b"macroEnabled" in parts.get(
            "[Content_Types].xml", b""):
        raise ValueError(f"{label} có macro (.docm) — chỉ hỗ trợ tệp Word mẫu .docx")
    if DOCX_PART not in parts:
        raise ValueError(f"{label} không phải tệp Word .docx hợp lệ (thiếu {DOCX_PART})")
    return infos, parts


def _parse(data: bytes, part: str, label: str) -> Any:
    try:
        SafeET.fromstring(data, forbid_dtd=True, forbid_entities=True, forbid_external=True)
        parser = etree.XMLParser(resolve_entities=False, no_network=True, load_dtd=False,
                                 huge_tree=False)
        return etree.fromstring(data, parser)
    except Exception as exc:  # defusedxml errors, syntax errors: one fail-loud message
        raise ValueError(f"{label}: phần {part} không phải XML an toàn/hợp lệ ({exc})") from exc


# ── paragraphs ───────────────────────────────────────────────────────────────────

def _runs(paragraph: Any) -> list[Any]:
    return paragraph.xpath(_RUNS, namespaces=_NS)


def _run_text(run: Any) -> str:
    return "".join(t.text or "" for t in run.findall(_w("t")))


def _paragraph_text(paragraph: Any) -> str:
    return "".join(_run_text(run) for run in _runs(paragraph))


def _names(paragraph: Any) -> list[str]:
    return _MARKER.findall(_paragraph_text(paragraph))


def _set_run_text(run: Any, text: str) -> None:
    """Write ``text`` into the run's first ``<w:t>``. A newline in the value becomes a Word
    line break (``<w:br/>``) inside the same run, so a cell can hold several lines; a literal
    newline in ``<w:t>`` would render as a space."""
    texts = run.findall(_w("t"))
    if not texts:
        if not text:
            return
        texts = [etree.SubElement(run, _w("t"))]
    lines = text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    for extra in texts[1:]:
        run.remove(extra)
    anchor = texts[0]
    anchor.text = lines[0]
    anchor.set(f"{{{_XML}}}space", "preserve")
    for line in lines[1:]:
        brk = etree.Element(_w("br"))
        anchor.addnext(brk)
        anchor = etree.Element(_w("t"))
        brk.addnext(anchor)
        anchor.text = line
        anchor.set(f"{{{_XML}}}space", "preserve")


def _drop_highlight(element: Any) -> None:
    for props in element.findall(_w("rPr")):
        for mark in props.findall(_w("highlight")):
            props.remove(mark)


def _fill_paragraph(paragraph: Any, values: dict[str, str], label: str) -> None:
    runs = _runs(paragraph)
    chars = [(index, ch) for index, run in enumerate(runs) for ch in _run_text(run)]
    joined = "".join(ch for _, ch in chars)
    matches = list(_MARKER.finditer(joined))
    leftover = _MARKER.sub("", joined)
    if "{{" in leftover or "}}" in leftover:
        raise ValueError(f"{label}: có ô đánh dấu sai cú pháp (cần {{{{tên_trường}}}}, chữ thường, "
                         f"số, gạch dưới) trong đoạn: '{joined[:80]}'")
    if not matches:
        return
    out: list[list[str]] = [[] for _ in runs]
    first_runs: set[int] = set()
    touched: set[int] = set()
    cursor = 0
    for match in matches:
        for index, ch in chars[cursor:match.start()]:
            out[index].append(ch)
        first = chars[match.start()][0]
        out[first].append(values[match.group(1)])
        first_runs.add(first)
        touched.update(index for index, _ in chars[match.start():match.end()])
        cursor = match.end()
    for index, ch in chars[cursor:]:
        out[index].append(ch)
    for index, run in enumerate(runs):
        if out[index] or index in first_runs or _run_text(run):
            _set_run_text(run, "".join(out[index]))
        if index in touched:
            _drop_highlight(run)
    for props in paragraph.findall(_w("pPr")):
        _drop_highlight(props)


def _fill_cells(scope: Any, values: dict[str, str], label: str) -> None:
    for paragraph in list(scope.iter(_w("p"))):
        _fill_paragraph(paragraph, values, label)


# ── structure ────────────────────────────────────────────────────────────────────

def _in_row(element: Any) -> bool:
    return any(a.tag == _w("tr") for a in element.iterancestors())


def _pure_marker_row(row: Any) -> set[str]:
    """Marker names of a row whose every non-empty cell is exactly one ``{{name}}``, else
    an empty set (a layout row that mixes markers with prose is a scalar row)."""
    names: set[str] = set()
    cells = row.findall(_w("tc"))
    for cell in cells:
        text = "".join(_paragraph_text(p) for p in cell.findall(_w("p"))).strip()
        if not text:
            continue
        match = _MARKER.fullmatch(text)
        if not match:
            return set()
        names.add(match.group(1))
    return names if cells else set()


def _repeating_row(root: Any, label: str) -> tuple[Any, set[str]] | None:
    rows = [(row, names) for row in root.iter(_w("tr")) if (names := _pure_marker_row(row))]
    if len(rows) > 1:
        listing = "; ".join(", ".join(sorted(names)) for _, names in rows)
        raise ValueError(f"{label}: cần đúng MỘT hàng bảng lặp theo bản ghi (hàng mà mọi ô "
                         f"chỉ gồm một {{{{tên}}}}), hiện có {len(rows)} hàng ({listing})")
    return rows[0] if rows else None


def marker_names(root: Any) -> set[str]:
    return {n for p in root.iter(_w("p")) for n in _names(p)}


def _check_unsupported(parts: dict[str, bytes], label: str) -> None:
    for name in sorted(parts):
        if _HEADER_FOOTER.match(name) and _MARKER.search(
                "".join(_paragraph_text(p) for p in _parse(parts[name], name, label).iter(_w("p")))):
            raise ValueError(f"{label}: ô đánh dấu {{{{…}}}} nằm trong đầu/chân trang ({name}) — "
                             "chưa hỗ trợ, hãy đặt ô vào thân văn bản")


def docx_marker_names(content: bytes, label: str = "tệp mẫu") -> list[str]:
    """Sorted marker names of the document body — the stored-template fingerprint (G-4)."""
    _, parts = _read_package(content, label)
    _check_unsupported(parts, label)
    return sorted(marker_names(_parse(parts[DOCX_PART], DOCX_PART, label)))


# ── values ───────────────────────────────────────────────────────────────────────

def _text(value: Any, column: str, label: str) -> str:
    value = _cell_value(value)
    if value is None:
        return ""
    if isinstance(value, datetime):
        value = value.date() if value.time() == datetime.min.time() else value
    if isinstance(value, datetime):
        text = value.strftime("%d/%m/%Y %H:%M:%S")
    elif isinstance(value, date):
        text = value.strftime("%d/%m/%Y")
    elif isinstance(value, bool):
        text = "Có" if value else "Không"
    elif isinstance(value, (int, float, Decimal)):
        if isinstance(value, float) and not math.isfinite(value):
            raise ValueError(f"{label}: cột '{column}' có giá trị vô cực — không ghi được")
        text = format(value, "f") if isinstance(value, Decimal) else (
            str(int(value)) if float(value).is_integer() else str(value))
    else:
        text = str(value)
    return _ILLEGAL.sub("", text)


# ── fill ─────────────────────────────────────────────────────────────────────────

def fill_docx_marker(frame: Any, template: bytes, *, label: str = "tệp Word mẫu") -> TemplateFill:
    """Write ``frame`` into a copy of the Word ``template`` at its ``{{field}}`` markers."""
    infos, parts = _read_package(template, label)
    _check_unsupported(parts, label)
    root = _parse(parts[DOCX_PART], DOCX_PART, label)
    columns = [str(c) for c in frame.columns]
    if len(set(columns)) != len(columns):
        raise ValueError(f"{label}: bảng dữ liệu có cột trùng tên — không ghi được theo đánh dấu")
    names = marker_names(root)
    no_column = sorted(names - set(columns))
    no_marker = [c for c in columns if c not in names]
    if no_column or no_marker:
        detail = []
        if no_column:
            detail.append(f"ô đánh dấu không có cột dữ liệu: {', '.join(no_column)}")
        if no_marker:
            detail.append(f"cột dữ liệu không có ô đánh dấu: {', '.join(no_marker)}")
        raise ValueError(f"{label}: ô đánh dấu không khớp cột dữ liệu — {'; '.join(detail)}")

    records = [{c: _text(v, c, label) for c, v in zip(columns, rec)}
               for rec in frame.itertuples(index=False, name=None)]
    repeating = _repeating_row(root, label)
    row_names = repeating[1] if repeating else set()
    scalar: dict[str, str] = {}
    for name in sorted(names - row_names):
        distinct = {rec[name] for rec in records}
        if len(distinct) > 1:
            raise ValueError(f"{label}: ô '{{{{{name}}}}}' là ô đơn nhưng các dòng dữ liệu có "
                             f"{len(distinct)} giá trị khác nhau — mỗi nhóm phải cùng một giá trị")
        scalar[name] = next(iter(distinct), "")

    if repeating:
        row = repeating[0]
        parent = row.getparent()
        position = parent.index(row)
        for offset, rec in enumerate(records):
            clone = deepcopy(row)
            _fill_cells(clone, {**scalar, **rec}, label)
            parent.insert(position + 1 + offset, clone)
        parent.remove(row)
    _fill_cells(root, scalar | {n: "" for n in row_names}, label)
    body = etree.tostring(root, xml_declaration=True, encoding="UTF-8", standalone=True)
    content = _write_parts(infos, parts, body)
    _assert_fidelity(template, content, label)
    empty = (f"{label}: bảng dữ liệu không có dòng nào — file Word được tạo nhưng các ô để trống",)
    return TemplateFill(content, "", len(records), empty if not records else ())


def _write_parts(infos: list[zipfile.ZipInfo], parts: dict[str, bytes], body: bytes) -> bytes:
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as archive:
        for info in infos:
            archive.writestr(copy(info), body if info.filename == DOCX_PART else parts[info.filename])
    return out.getvalue()


def _assert_fidelity(template: bytes, content: bytes, label: str) -> None:
    """Checked on the produced bytes: same parts in the same order, only the body changed,
    and the body is well-formed with no marker text left."""
    with zipfile.ZipFile(io.BytesIO(template)) as before, zipfile.ZipFile(io.BytesIO(content)) as after:
        if before.namelist() != after.namelist():
            raise ValueError(f"{label}: file kết quả lệch danh sách phần so với file mẫu")
        changed = [n for n in before.namelist() if n != DOCX_PART and before.read(n) != after.read(n)]
        if changed:
            raise ValueError(f"{label}: file kết quả đổi phần ngoài thân văn bản: {', '.join(changed)}")
        root = _parse(after.read(DOCX_PART), DOCX_PART, label)
        if marker_names(root):
            raise ValueError(f"{label}: file kết quả còn ô đánh dấu chưa điền")


# ── stored-template helpers (G-4) ────────────────────────────────────────────────

def object_name_of(filename: str, default: str) -> str:
    return "template.docx" if filename.lower().endswith(DOCX_SUFFIX) else default


def content_type_of(name: str, default: str) -> str:
    return DOCX_TYPE if name.lower().endswith(DOCX_SUFFIX) else default


def docx_fingerprint(content: bytes, label: str = "tệp mẫu") -> dict[str, dict]:
    """Fingerprint of a stored Word template: the sorted marker-name set."""
    return {"document": {"marker_names": docx_marker_names(content, label)}}


def docx_difference(saved: dict, current: dict | None) -> str | None:
    """Vietnamese sentence naming the marker names added / removed since save, else ``None``."""
    before = set((saved or {}).get("marker_names") or [])
    after = set((current or {}).get("marker_names") or [])
    if before == after:
        return None
    gone, new = sorted(before - after), sorted(after - before)
    parts = ([f"mất ô {', '.join(gone)}"] if gone else []) + ([f"thêm ô {', '.join(new)}"] if new else [])
    return f"tập ô đánh dấu của tệp Word đã đổi ({'; '.join(parts)})"


__all__ = ["content_type_of", "object_name_of", "DOCX_PART", "DOCX_SUFFIX", "DOCX_TYPE", "docx_difference", "docx_fingerprint",
           "docx_marker_names", "fill_docx_marker", "is_docx"]
