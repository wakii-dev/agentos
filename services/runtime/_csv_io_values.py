"""Whole-sheet column-value scan for ``services.runtime.csv_io`` (TD-0173; split out of
``_csv_io_xlsx`` for the 500-LOC guardrail — ``csv_io`` re-exports ``columns_with_values``).

Streams the sheet xml (regex over inflated chunks, no element tree) under the SAME
inflated-byte ceiling as the other xlsx readers (``_CappedStream``, TD-0181).
"""
from __future__ import annotations

import io
import re
from pathlib import Path

from services.runtime import _csv_io_xlsx as _ceilings  # read at call time (one knob)
from services.runtime._csv_io_xlsx import (
    _MERGE_CHUNK,
    _XLSX_MAX_ELEMENT_BYTES,
    XlsxPartTooLarge,
    _CappedStream,
    _col_letters_to_index,
    _degrade_oversized,
    _resolve_sheet_xml_path,
    _xlsx_opener,
)


#: One ``<c …>…</c>`` / ``<c …/>`` cell of sheet xml (namespace prefix allowed). Group 1 =
#: attributes, group 2 = body (``None`` for a self-closing — i.e. EMPTY — cell). ``\\b`` keeps
#: ``<col>`` / ``<cfRule>`` out. A cell cannot nest another, so a chunk cut at the last cell
#: start always leaves whole cells in the head.
_CELL_RE = re.compile(rb"<(?:[\w.-]+:)?c\b([^>]*?)(?:/>|>(.*?)</(?:[\w.-]+:)?c>)", re.S)
_CELL_START_RE = re.compile(rb"<(?:[\w.-]+:)?c[\s>/]")
_CELL_REF_RE = re.compile(rb"\br=[\"']([A-Z]+)([0-9]+)[\"']")
_CELL_SHARED_RE = re.compile(rb"\bt=[\"']s[\"']")
_CELL_TEXT_RE = re.compile(rb"<(?:[\w.-]+:)?(?:v|t)\b[^>]*>([^<]*)<", re.S)
_SST_ITEM_RE = re.compile(rb"<(?:[\w.-]+:)?si\b[^>]*?(?:/>|>(.*?)</(?:[\w.-]+:)?si>)", re.S)
_SST_ITEM_START_RE = re.compile(rb"<(?:[\w.-]+:)?si[\s>/]")
#: Shared-string indices held to resolve blankness; past this the column counts as filled.
_MAX_PENDING_SST = 100_000


def _iter_chunked(stream, start_re: "re.Pattern[bytes]", item_re: "re.Pattern[bytes]"):
    """Yield every ``item_re`` match of a byte stream read in ``_MERGE_CHUNK`` pieces,
    carrying the trailing (possibly cut) item over to the next piece."""
    buf = b""
    while True:
        data = stream.read(_MERGE_CHUNK)
        buf += data
        if data:
            starts = list(start_re.finditer(buf))
            cut = starts[-1].start() if starts else len(buf)
            head, buf = buf[:cut], buf[cut:]
            if len(buf) > _XLSX_MAX_ELEMENT_BYTES:
                raise XlsxPartTooLarge(
                    f"unterminated element over {_XLSX_MAX_ELEMENT_BYTES} bytes"
                )
        else:
            head, buf = buf, b""
        yield from item_re.finditer(head)
        if not data:
            return


def columns_with_values(
    source: "str | Path | io.BytesIO | bytes",
    *,
    sheet_name: "int | str" = 0,
    first_row: int,
    columns: "set[int]",
) -> "set[int] | None":
    """Which of ``columns`` (zero-based) hold a value in ANY sheet row ``>= first_row``
    (zero-based) — the WHOLE sheet, not just the rows a capped read returned (TD-0173).

    A row-capped read cannot see a column that is blank in its first N rows but filled
    further down, so the picker (capped) and the run (full read) disagreed on which
    ``Unnamed: N`` columns survive. Both now consult this one whole-sheet answer.

    STREAMED like :func:`read_merged_ranges` (regex over inflated chunks, no element tree)
    and stops as soon as every asked column is found. A value is a ``<v>`` / inline ``<t>``
    with non-blank text, matching ``csv_io._filled_mask``; a shared-string cell is resolved
    against ``sharedStrings.xml`` so a whitespace-only string stays blank. ``None`` = cannot
    tell (not an ``.xlsx``, unreadable, a cell without an ``r`` reference, or over the
    inflated-byte ceiling — the last one logged): the caller must keep its old behaviour."""
    import zipfile
    import zlib

    want = set(columns)
    if not want:
        return set()
    opener = _xlsx_opener(source)
    if opener is None:
        return None
    found: "set[int]" = set()
    pending: "dict[int, set[int]]" = {}  # shared-string index → columns waiting on it
    try:
        with zipfile.ZipFile(opener) as zf:
            sheet_path = _resolve_sheet_xml_path(zf, sheet_name)
            if sheet_path is None:
                return None
            with zf.open(sheet_path) as raw:
                stream = _CappedStream(raw, _ceilings._XLSX_SHEET_SCAN_MAX_BYTES, sheet_path)
                for m in _iter_chunked(stream, _CELL_START_RE, _CELL_RE):
                    body = m.group(2)
                    if not body:
                        continue  # self-closing / empty cell: styled blank, no value
                    ref = _CELL_REF_RE.search(m.group(1))
                    if ref is None:
                        return None  # positional cell: cannot place it — do not guess
                    col = _col_letters_to_index(ref.group(1).decode("ascii"))
                    if col not in want or col in found or int(ref.group(2)) - 1 < first_row:
                        continue
                    texts = [t.strip() for t in _CELL_TEXT_RE.findall(body)]
                    text = next((t for t in texts if t), b"")
                    if not text:
                        continue
                    if _CELL_SHARED_RE.search(m.group(1)) and text.isdigit():
                        pending.setdefault(int(text), set()).add(col)
                        if len(pending) > _MAX_PENDING_SST:
                            found |= set().union(*pending.values())
                            pending.clear()
                    else:
                        found.add(col)
                    if found >= want:
                        return found & want
            if pending:
                found |= _shared_string_columns(zf, pending)
    except XlsxPartTooLarge as exc:
        _degrade_oversized("column values", exc)
        return None
    except (zipfile.BadZipFile, zlib.error, KeyError, OSError, ValueError):
        return None
    finally:
        if hasattr(opener, "seek"):
            try:
                opener.seek(0)  # type: ignore[union-attr]
            except (OSError, ValueError):
                pass
    return found & want


def _shared_string_columns(zf, pending: "dict[int, set[int]]") -> "set[int]":
    """Columns whose pending shared-string index resolves to NON-blank text."""
    out: "set[int]" = set()
    with zf.open("xl/sharedStrings.xml") as raw:
        stream = _CappedStream(raw, _ceilings._XLSX_SHEET_SCAN_MAX_BYTES, "xl/sharedStrings.xml")
        last = max(pending)
        for index, m in enumerate(_iter_chunked(stream, _SST_ITEM_START_RE, _SST_ITEM_RE)):
            if index in pending and any(
                t.strip() for t in _CELL_TEXT_RE.findall(m.group(1) or b"")
            ):
                out |= pending[index]
            if index >= last:
                break
    return out
