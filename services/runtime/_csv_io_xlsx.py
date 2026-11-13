"""xlsx ZIP/XML metadata readers behind ``services.runtime.csv_io`` (split out for the
500-LOC guardrail; ``csv_io`` re-exports every name, so importers are unchanged).

Everything here reads an UNTRUSTED upload's xml parts WITHOUT building a DOM of the sheet
and with a ceiling on INFLATED bytes (TD-0181): a few hundred KB of zip can inflate to GBs,
and the declared size in the zip header is never trusted — the bytes actually inflated are
counted. Over a ceiling a reader stops, logs a WARNING and degrades explicitly (``None`` /
``[]`` — header detection then works on cell values only); it never raises into the caller.
"""
from __future__ import annotations

import io
import logging
import re
from pathlib import Path

logger = logging.getLogger("services.runtime.csv_io")

#: Inflated-byte ceiling for the HEADER-WINDOW scan of a sheet (``read_row_styles`` reads
#: only the first ``HEADER_SCAN_ROWS`` rows — kilobytes in any real sheet). 64 MiB is
#: thousands of times that: only a hostile row (millions of cells) or a sheet with no ``r``
#: references can get near it.
_XLSX_HEADER_SCAN_MAX_BYTES = 64 * 1024 * 1024
#: Inflated-byte ceiling for a WHOLE-SHEET scan (merges, column values, shared strings).
#: Uploads are capped at 64 MB compressed and sheet xml deflates ~10-20×, so 2 GiB is ~32×
#: the largest legitimate upload — headroom, while a 1000:1 bomb (64 GB) is cut at 2 GiB
#: (ledger TD-0181: the ratio is not yet measured on the largest real sources — unverified).
_XLSX_SHEET_SCAN_MAX_BYTES = 2 * 1024 * 1024 * 1024
#: An element still unterminated after this many carried bytes is hostile (Excel caps a
#: cell's text at 32 767 characters) — stops a giant tag from growing the carry buffer.
_XLSX_MAX_ELEMENT_BYTES = 4 * 1024 * 1024


class XlsxPartTooLarge(ValueError):
    """An xlsx part inflated past its ceiling — treated as hostile, never read further."""


class _CappedStream:
    """Read-only wrapper over a zip member that counts the bytes ACTUALLY inflated (the
    declared size in the zip header is never trusted) and raises ``XlsxPartTooLarge`` past
    ``cap``. Every read is bounded, so not even ``read(-1)`` can inflate the whole part."""

    def __init__(self, raw, cap: int, part: str) -> None:
        self._raw, self._cap, self._part, self._seen = raw, cap, part, 0

    def read(self, size: int = -1) -> bytes:
        room = self._cap - self._seen + 1
        data = self._raw.read(room if size is None or size < 0 else min(size, room))
        self._seen += len(data)
        if self._seen > self._cap:
            raise XlsxPartTooLarge(f"xlsx part {self._part} inflates past {self._cap} bytes")
        return data


def _degrade_oversized(reader: str, exc: XlsxPartTooLarge) -> None:
    """The ONE warning every reader logs when it cuts a part — never a silent degrade."""
    logger.warning("xlsx %s: %s — degraded (header detection uses cell values only)",
                   reader, exc)


def _xlsx_opener(source: "str | Path | io.BytesIO | bytes") -> "str | io.BytesIO | None":
    """Something ``zipfile.ZipFile`` can open for an ``.xlsx`` source, or ``None`` when the
    source cannot be one (a non-``.xlsx`` path). Bytes / file-likes are tried as-is."""
    if isinstance(source, (str, Path)):
        return str(source) if Path(source).suffix.lower() == ".xlsx" else None
    if isinstance(source, (bytes, bytearray)):
        return io.BytesIO(bytes(source))
    # A seekable file-like — rewind so the caller can reuse it for pandas afterwards.
    source.seek(0)
    return source


def read_row_styles(
    source: "str | Path | io.BytesIO | bytes", max_rows: int, *, sheet_name: "int | str" = 0
) -> "dict[tuple[int, int], tuple[bool, bool]] | None":
    """``(row, col) → (bordered, bold_or_filled)`` for styled cells in the first ``max_rows``
    rows, ZERO-BASED like ``pandas.read_excel(header=None)``.

    STREAMS the sheet xml and stops past ``max_rows`` — never loads sharedStrings or the
    rest of the sheet, so a 40 MB workbook costs only its style table. Cells without an
    ``r`` reference are skipped. Best-effort: ``.xls`` / non-xlsx / any parse failure →
    ``None`` (header detection then scores on values only)."""
    import xml.etree.ElementTree as ET
    import zipfile

    opener = _xlsx_opener(source)
    if opener is None:
        return None
    main = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
    out: "dict[tuple[int, int], tuple[bool, bool]]" = {}
    try:
        with zipfile.ZipFile(opener) as zf:
            sheet_path = _resolve_sheet_xml_path(zf, sheet_name)
            if sheet_path is None:
                return None
            xf_flags = _cell_xf_flags(zf)
            with zf.open(sheet_path) as raw:
                sf = _CappedStream(raw, _XLSX_HEADER_SCAN_MAX_BYTES, sheet_path)
                for _event, el in ET.iterparse(sf, events=("end",)):
                    if el.tag == f"{main}c":
                        m = _A1_CELL_RE.match(el.get("r") or "")
                        if m:
                            row = int(m.group(2)) - 1
                            if row >= max_rows:
                                break
                            flags = xf_flags.get(int(el.get("s") or 0))
                            if flags is not None and any(flags):
                                out[(row, _col_letters_to_index(m.group(1)))] = flags
                        el.clear()
                    elif el.tag == f"{main}row":
                        if int(el.get("r") or 0) >= max_rows:
                            break
                        el.clear()
    except XlsxPartTooLarge as exc:
        _degrade_oversized("row styles", exc)
        return None
    except (zipfile.BadZipFile, ET.ParseError, KeyError, OSError, ValueError):
        return None
    finally:
        if hasattr(opener, "seek"):
            try:
                opener.seek(0)  # type: ignore[union-attr]
            except (OSError, ValueError):
                pass
    return out


#: Decompressed-byte ceiling for an xlsx METADATA part parsed into a full element tree
#: (``styles.xml``, ``workbook.xml``, its rels). Real ones are kilobytes; the ceiling is
#: what stops an untrusted upload from being a zip bomb — a few hundred KB of zip can
#: inflate to GBs and a DOM parse of it OOMs the pod. The DECLARED size is never trusted
#: (a bomb lies in the header): the ACTUAL inflated bytes are counted, capped at cap+1.
_XLSX_META_MAX_BYTES = 32 * 1024 * 1024


def _parse_meta_xml(zf, name: str):
    """Element-tree ROOT of a small xlsx metadata part in an open workbook zip.

    Raises ``KeyError`` (part absent), ``ET.ParseError`` (malformed) or ``ValueError``
    (over ``_XLSX_META_MAX_BYTES`` — treated as hostile, NOT parsed) so every caller
    degrades instead of inflating an unbounded part into memory."""
    import xml.etree.ElementTree as ET

    with zf.open(name) as f:
        blob = f.read(_XLSX_META_MAX_BYTES + 1)
    if len(blob) > _XLSX_META_MAX_BYTES:
        raise XlsxPartTooLarge(f"xlsx part {name} exceeds {_XLSX_META_MAX_BYTES} bytes")
    return ET.fromstring(blob)


def _cell_xf_flags(zf) -> "dict[int, tuple[bool, bool]]":
    """``cellXfs`` index → ``(has a border side, bold font or pattern/gradient fill)`` from
    ``xl/styles.xml`` of an open workbook zip (missing styles part → ``{}``)."""
    ns = {"a": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}
    try:
        root = _parse_meta_xml(zf, "xl/styles.xml")
    except KeyError:
        return {}

    def items(parent: str, child: str) -> list:
        node = root.find(f"a:{parent}", ns)
        return [] if node is None else node.findall(f"a:{child}", ns)

    def is_bold(font) -> bool:
        b = font.find("a:b", ns)
        return b is not None and b.get("val", "1") not in ("0", "false")

    def is_filled(fill) -> bool:
        if fill.find("a:gradientFill", ns) is not None:
            return True
        p = fill.find("a:patternFill", ns)
        return p is not None and p.get("patternType") not in (None, "none", "gray125")

    def is_bordered(border) -> bool:
        return any(
            (side := border.find(f"a:{s}", ns)) is not None and side.get("style")
            for s in ("left", "right", "top", "bottom")
        )

    bold = [is_bold(f) for f in items("fonts", "font")]
    filled = [is_filled(f) for f in items("fills", "fill")]
    bordered = [is_bordered(b) for b in items("borders", "border")]

    def pick(flags: "list[bool]", xf, attr: str) -> bool:
        i = int(xf.get(attr) or 0)
        return flags[i] if i < len(flags) else False

    return {
        idx: (
            pick(bordered, xf, "borderId"),
            pick(bold, xf, "fontId") or pick(filled, xf, "fillId"),
        )
        for idx, xf in enumerate(items("cellXfs", "xf"))
    }


_MERGE_BLOCK_RE = re.compile(rb"<(?:[\w.-]+:)?mergeCells[\s>/]")
#: Either quote style — xml allows ``ref='A1:B2'`` and a single-quote-only writer would
#: otherwise yield NO ranges at all, silently losing multi-row-header detection.
_MERGE_REF_RE = re.compile(
    rb"<(?:[\w.-]+:)?mergeCell\b[^>]*?\bref=[\"']([A-Z]+[0-9]+(?::[A-Z]+[0-9]+)?)[\"']"
)
_MERGE_CHUNK = 1 << 20


def read_merged_ranges(
    source: "str | Path | io.BytesIO | bytes",
    *,
    sheet_name: "int | str" = 0,
    max_row: "int | None" = None,
) -> "list[tuple[int, int, int, int]]":
    """Return the merged-cell ranges on the given sheet as ``(row0, col0, row1, col1)``,
    ZERO-BASED, INCLUSIVE — the same indexing ``pandas.read_excel(header=None)`` uses.

    Only the ``.xlsx`` (zip + xml) format carries first-class merged-range metadata; the
    legacy ``.xls`` binary and any non-workbook input degrade to an empty list so the
    single-row-header path (the normal case) is untouched. Best-effort: ANY read/parse
    failure returns ``[]``; header detection must never be the thing that raises.

    ``sheet_name`` selects the sheet (position or literal name), matching the default
    ``pandas.read_excel(sheet_name=0)`` used by ``read_excel_robust``. ``max_row`` keeps
    only ranges STARTING above that zero-based row — header detection needs its scan
    window, not the 300k+ data-row merges a bank statement carries.

    STREAMED: ``<mergeCells>`` sits AFTER ``<sheetData>``, so the part is inflated chunk by
    chunk and only the ``ref`` attributes are regex-matched — no element tree is built for
    the whole sheet (a 64k-row statement took ~3.8 s through a full DOM parse)."""
    import zipfile
    import zlib

    # Only .xlsx (the zip container) carries mergeCell xml — an .xls (BIFF binary) or a
    # non-zip payload never opens as a zip. A path with a non-.xlsx suffix short-circuits
    # so an ``.xls`` never triggers a zipfile error.
    opener = _xlsx_opener(source)
    if opener is None:
        return []

    out: "list[tuple[int, int, int, int]]" = []
    try:
        with zipfile.ZipFile(opener) as zf:
            sheet_path = _resolve_sheet_xml_path(zf, sheet_name)
            if sheet_path is None:
                return []
            with zf.open(sheet_path) as raw:
                sf = _CappedStream(raw, _XLSX_SHEET_SCAN_MAX_BYTES, sheet_path)
                for ref in _iter_merge_refs(sf):
                    rng = _parse_a1_range(ref)
                    if rng is not None and (max_row is None or rng[0] < max_row):
                        out.append(rng)
    except XlsxPartTooLarge as exc:
        _degrade_oversized("merged ranges", exc)
        return []
    except (zipfile.BadZipFile, zlib.error, KeyError, OSError, ValueError):
        return []
    finally:
        # A BytesIO-backed opener has an internal cursor pandas will re-read from — rewind
        # so the caller's next ``_rewound(source)`` sees position 0. Path/bytes: no-op.
        if hasattr(opener, "seek"):
            try:
                opener.seek(0)  # type: ignore[union-attr]
            except (OSError, ValueError):
                pass
    return out


def _iter_merge_refs(stream, chunk_size: int = _MERGE_CHUNK):
    """Yield each ``<mergeCell ref="…">`` ref (``str``) from a sheet-xml byte stream read in
    ``chunk_size`` pieces. Skips ahead to ``<mergeCells`` (cell text is xml-escaped, so the
    tag cannot occur inside data) and carries an element cut by a chunk boundary over to
    the next piece. Namespace-prefixed tags (``x:mergeCell``) match too."""
    buf = b""
    started = False
    while True:
        data = stream.read(chunk_size)
        buf += data
        if not started:
            m = _MERGE_BLOCK_RE.search(buf)
            if m is None:
                if not data:
                    return
                buf = buf[-64:]
                continue
            started = True
            buf = buf[m.start():]
        if data:
            cut = buf.rfind(b"<")
            head, buf = (buf[:cut], buf[cut:]) if cut > 0 else (b"", buf)
            if len(buf) > _XLSX_MAX_ELEMENT_BYTES:
                raise XlsxPartTooLarge(
                    f"unterminated element over {_XLSX_MAX_ELEMENT_BYTES} bytes"
                )
        else:
            head, buf = buf, b""
        for m in _MERGE_REF_RE.finditer(head):
            yield m.group(1).decode("ascii")
        if not data:
            return


def _resolve_sheet_xml_path(zf, sheet_name: "int | str") -> "str | None":
    """Map a ``sheet_name`` (position ``int`` or literal ``str``) to the corresponding
    ``xl/worksheets/sheetN.xml`` entry inside an already-open workbook zip.

    Honors the declared sheet ORDER in ``xl/workbook.xml`` and the r:id → file mapping
    in ``xl/_rels/workbook.xml.rels`` — a sheet's file name is NOT guaranteed to match
    its position (a workbook edited across many sessions may have ``sheet3.xml`` be the
    FIRST sheet). Returns ``None`` when the sheet is absent or the workbook xml is
    malformed."""
    import xml.etree.ElementTree as ET

    ns = {
        "a": "http://schemas.openxmlformats.org/spreadsheetml/2006/main",
        "r": "http://schemas.openxmlformats.org/officeDocument/2006/relationships",
    }
    try:
        # Bounded parse: both parts are metadata (kilobytes in any real workbook), so an
        # oversized one is a zip bomb, not a spreadsheet — degrade instead of inflating it.
        wb_root = _parse_meta_xml(zf, "xl/workbook.xml")
        rels_root = _parse_meta_xml(zf, "xl/_rels/workbook.xml.rels")
    except (KeyError, ET.ParseError, ValueError):
        return None

    rid_to_target: "dict[str, str]" = {}
    for rel in rels_root:
        rid = rel.get("Id")
        target = rel.get("Target")
        if rid and target:
            rid_to_target[rid] = target

    sheets_container = wb_root.find("a:sheets", ns)
    if sheets_container is None:
        return None
    sheets = sheets_container.findall("a:sheet", ns)

    target: "str | None" = None
    r_ns = ns["r"]
    if isinstance(sheet_name, int):
        if 0 <= sheet_name < len(sheets):
            rid = sheets[sheet_name].get(f"{{{r_ns}}}id")
            target = rid_to_target.get(rid or "")
    else:
        for sh in sheets:
            if sh.get("name") == sheet_name:
                rid = sh.get(f"{{{r_ns}}}id")
                target = rid_to_target.get(rid or "")
                break
    if not target:
        return None
    # Normalise: a rels target ``worksheets/sheetN.xml`` lives at ``xl/worksheets/sheetN.xml``
    # (relative to ``xl/``); an absolute ``/xl/...`` is used as-is (Excel-generated files use
    # both conventions).
    return target.lstrip("/") if target.startswith("/") else f"xl/{target}"


#: A1-style cell reference — one or more column letters followed by a 1-based row number.
_A1_CELL_RE = re.compile(r"^([A-Z]+)(\d+)$")


def _parse_a1_range(ref: str) -> "tuple[int, int, int, int] | None":
    """Parse an A1-style range (``"A1:E2"`` or a single-cell ``"A1"``) to
    ``(row0, col0, row1, col1)`` zero-based inclusive. Returns ``None`` on a malformed
    ref — the caller drops it silently so one bad merge doesn't disqualify the whole
    sheet."""
    parts = ref.split(":")
    m0 = _A1_CELL_RE.match(parts[0])
    if not m0:
        return None
    c0 = _col_letters_to_index(m0.group(1))
    r0 = int(m0.group(2)) - 1
    if len(parts) == 1:
        return (r0, c0, r0, c0)
    m1 = _A1_CELL_RE.match(parts[1])
    if not m1:
        return None
    c1 = _col_letters_to_index(m1.group(1))
    r1 = int(m1.group(2)) - 1
    return (r0, c0, r1, c1)


def _col_letters_to_index(letters: str) -> int:
    """``"A"`` → 0, ``"B"`` → 1, …, ``"Z"`` → 25, ``"AA"`` → 26. Base-26 with no zero."""
    idx = 0
    for ch in letters:
        idx = idx * 26 + (ord(ch) - ord("A") + 1)
    return idx - 1



def open_workbook(content: bytes, *, max_inflated: int = _XLSX_SHEET_SCAN_MAX_BYTES):
    """An openpyxl workbook (``read_only``, ``data_only``) over an UNTRUSTED ``.xlsx``.

    The ONE door for a caller that needs the raw cell grid rather than
    :func:`csv_io.read_excel_robust`'s DataFrame (the KB sheet renderer, kb-v2-port T-7).
    openpyxl inflates ``sharedStrings.xml`` whole, so the whole archive is first streamed
    through :class:`_CappedStream`: the bytes ACTUALLY inflated (never the declared size)
    are counted against ``max_inflated`` and a bomb raises :class:`XlsxPartTooLarge`
    before openpyxl touches it. Fail-loud — this caller has no cell-values-only fallback.
    Raises ``zipfile.BadZipFile`` / ``KeyError`` / ``OSError`` / ``ValueError`` exactly as
    ``load_workbook`` would for a malformed file. The caller closes the workbook.
    """
    import zipfile

    from openpyxl import load_workbook

    buf = io.BytesIO(content)
    seen = 0
    with zipfile.ZipFile(buf) as zf:
        for info in zf.infolist():
            with zf.open(info) as raw:
                stream = _CappedStream(raw, max(max_inflated - seen, 0), info.filename)
                while chunk := stream.read(1 << 20):
                    seen += len(chunk)
    buf.seek(0)
    return load_workbook(buf, read_only=True, data_only=True)
