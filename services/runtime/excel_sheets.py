"""Workbook sheet inventory + deterministic sheet binding.

Spec ``docs/specs/excel-multi-sheet-selection.html`` (DAA-157) — the **Context** tier of the
harness for multi-sheet workbooks: list the sheets a workbook REALLY has (R-1), bind the sheet
names a user asked for against that inventory without guessing (R-2), propose / apply a
period pattern for a sheet renamed every period (R-7), and resolve the configured sheet on the
run path, failing loud when it is gone (R-6).

Pure + deterministic; the only I/O is reading workbook METADATA (never cell data). Generic —
no use-case sheet names live here (architecture-conformance §2).
"""

from __future__ import annotations

import io
import logging
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable

from services.runtime.text_utils import alnum_key_vi

logger = logging.getLogger("agentos.runtime.excel_sheets")

#: Suffixes whose container can hold several sheets (CSV/TSV never do).
WORKBOOK_SUFFIXES = frozenset({".xlsx", ".xlsm", ".xls", ".xlsb", ".ods"})

#: A pattern wildcard stands for exactly ONE run of digits (a month / year / period number),
#: so ``Tăng ca Tháng *`` matches ``Tăng ca Tháng 9`` but not ``Tăng ca Tháng 9 (nháp)``.
PATTERN_WILDCARD = "*"
_DIGIT_RUN = re.compile(r"\d+")


@dataclass(frozen=True)
class SheetInfo:
    """One sheet of a workbook, in workbook order. ``visible`` is False for a hidden or
    very-hidden sheet — never offered as a pick, but bindable by exact name (OQ-6)."""

    name: str
    index: int
    visible: bool

    def to_dict(self) -> dict[str, object]:
        return {"name": self.name, "index": self.index, "visible": self.visible}


class SheetNotFoundError(ValueError):
    """A configured sheet (name or pattern) does not resolve to exactly one sheet.

    Carries the workbook's sheet names so the caller's message is actionable."""

    def __init__(self, message: str, *, available: Iterable[str]) -> None:
        super().__init__(message)
        self.available = tuple(available)


def is_workbook_name(filename: str | None) -> bool:
    return Path(str(filename or "")).suffix.lower() in WORKBOOK_SUFFIXES


def list_sheets(source: "str | Path | io.BytesIO | bytes") -> list[SheetInfo]:
    """Every WORKSHEET of ``source`` in workbook order with its visibility (R-1).

    Uses calamine's sheet metadata (reads the workbook directory, not the cells); without
    calamine, an ``.xlsx`` falls back to its ``xl/workbook.xml``. Chart sheets are skipped —
    they hold no table. An unreadable workbook raises ``ValueError`` (fail-loud: the caller
    must not silently read "the first sheet" of a file it could not even open)."""
    try:
        from python_calamine import CalamineWorkbook
    except ImportError:  # pragma: no cover - calamine ships in services/requirements.txt
        return _list_sheets_from_xml(source)

    try:
        if isinstance(source, (str, Path)):
            workbook = CalamineWorkbook.from_path(str(source))
        else:
            workbook = CalamineWorkbook.from_filelike(_filelike(source))
        metadata = list(workbook.sheets_metadata)
    except Exception as exc:  # noqa: BLE001 - calamine raises parser-specific types
        raise ValueError(f"không đọc được danh sách sheet: {exc}") from exc
    finally:
        _rewind(source)

    sheets: list[SheetInfo] = []
    for meta in metadata:
        if _enum_member(meta.typ) not in ("WorkSheet", ""):
            continue
        sheets.append(SheetInfo(
            name=str(meta.name), index=len(sheets), visible=_enum_member(meta.visible) == "Visible",
        ))
    return sheets


def visible_sheet_names(sheets: Iterable[SheetInfo]) -> list[str]:
    return [sheet.name for sheet in sheets if sheet.visible]


def find_sheet(requested: str, sheets: Iterable[SheetInfo]) -> tuple[str | None, tuple[str, ...]]:
    """Bind ONE user-named sheet to the inventory without guessing (R-2).

    Returns ``(name, ())`` on a unique match — an exact name first, then a match ignoring
    case, accents, spacing and punctuation — or ``(None, candidates)`` when nothing or more
    than one sheet matches (``candidates`` lists the ambiguous sheets, empty when none).
    Hidden sheets are bindable here because the user named them explicitly (OQ-6)."""
    wanted = str(requested or "").strip()
    pool = list(sheets)
    if not wanted:
        return None, ()
    exact = [sheet.name for sheet in pool if sheet.name == wanted]
    if len(exact) == 1:
        return exact[0], ()
    key = alnum_key_vi(wanted)
    loose = [sheet.name for sheet in pool if key and alnum_key_vi(sheet.name) == key]
    if len(loose) == 1:
        return loose[0], ()
    return None, tuple(loose)


def suggest_sheet_pattern(name: str) -> str | None:
    """A period pattern for ``name`` (each digit run → ``*``), or ``None`` when the name has
    no number to vary (R-7 / OQ-2 — the user confirms it before it is stored)."""
    if not _DIGIT_RUN.search(str(name or "")):
        return None
    return _DIGIT_RUN.sub(PATTERN_WILDCARD, str(name))


def match_sheet_pattern(pattern: str, sheets: Iterable[SheetInfo]) -> list[str]:
    """Sheet names matching ``pattern`` where ``*`` is one digit run; the literal parts are
    compared ignoring case, accents and spacing (same key as :func:`find_sheet`)."""
    parts = [alnum_key_vi(part) for part in str(pattern or "").split(PATTERN_WILDCARD)]
    if len(parts) < 2:
        return []
    regex = re.compile(r"\d+".join(re.escape(part) for part in parts))
    return [sheet.name for sheet in sheets if regex.fullmatch(alnum_key_vi(sheet.name))]


def resolve_configured_sheet(
    sheets: Iterable[SheetInfo], *, sheet: str | None = None, pattern: str | None = None,
) -> str | None:
    """The sheet a configured op reads at RUN time (R-6 / R-7).

    Precedence: the stored exact ``sheet`` name → the confirmed period ``pattern`` (the name
    changed this period) → a unique loose match of ``sheet``. Returns ``None`` only when
    neither is configured (a flow built before sheet selection — caller applies OQ-4).
    Anything configured that does not resolve to exactly one sheet raises
    :class:`SheetNotFoundError` — never a fallback to the first sheet."""
    pool = list(sheets)
    names = [item.name for item in pool]
    if not sheet and not pattern:
        return None
    if sheet and sheet in names:
        return sheet
    if pattern:
        matches = match_sheet_pattern(pattern, pool)
        if len(matches) == 1:
            return matches[0]
        detail = "không có sheet nào" if not matches else f"{len(matches)} sheet ({', '.join(matches)})"
        raise SheetNotFoundError(
            f"mẫu tên sheet '{pattern}' khớp {detail}; sheet hiện có: {', '.join(names)}",
            available=names,
        )
    bound, candidates = find_sheet(str(sheet), pool)
    if bound is not None:
        return bound
    reason = f"khớp nhiều sheet ({', '.join(candidates)})" if candidates else "không tồn tại"
    raise SheetNotFoundError(
        f"sheet '{sheet}' {reason}; sheet hiện có: {', '.join(names)}", available=names,
    )


def resolve_workbook_sheet(
    source: "str | Path | io.BytesIO | bytes", *, sheet: str | None = None,
    pattern: str | None = None, label: str = "",
) -> "int | str":
    """The ``sheet_name`` a RUN-path reader passes to ``read_excel_robust`` (R-6/R-7/OQ-4).

    A configured ``sheet``/``pattern`` resolves to an exact name or raises
    :class:`SheetNotFoundError`. Nothing configured (a flow built before sheet selection)
    keeps the historic first-sheet read, with a WARNING naming the sheet used when the
    workbook has several visible sheets — so an ambiguous legacy read is visible in the pod
    log instead of silent. ``label`` is a file name for the log (never cell content)."""
    sheets = list_sheets(source)
    resolved = resolve_configured_sheet(sheets, sheet=sheet, pattern=pattern)
    if resolved is not None:
        return resolved
    visible = visible_sheet_names(sheets)
    if len(visible) > 1:
        logger.warning(
            "workbook %s has %d visible sheets and no sheet configured — reading the first "
            "sheet %r (flow built before sheet selection)", label or "<upload>", len(visible),
            sheets[0].name,
        )
    return 0


def read_sheet_table(
    source: "str | Path | io.BytesIO | bytes", *, sheet_name: "int | str", dtype=None,
    max_rows: int | None = None, header_names: "Iterable[str] | None" = None,
):
    """Read one sheet into a table — ``csv_io.read_excel_robust`` with one addition: when
    the reading op declares the columns it requires (``header_names``), the header is the
    FIRST row that carries every one of them, not the heuristic guess. A one-row header
    whose next row is text-heavy (an HR mapping sheet: row 2 is all words) is otherwise
    read as a two-row header and every name gets the first data cell appended
    ("Mã kho 80303"), so no required column matches. No row has them all ⇒ the heuristic
    read, unchanged; the op's required-column check then names what is missing."""
    from services.runtime.csv_io import read_excel_robust

    header = _row_with_columns(source, sheet_name, header_names) if header_names else None
    if header is None:
        return read_excel_robust(source, max_rows=max_rows, sheet_name=sheet_name, dtype=dtype)
    return read_excel_robust(source, max_rows=max_rows, sheet_name=sheet_name, dtype=dtype,
                             header=header)


# ── internals ────────────────────────────────────────────────────────────────────


#: Rows scanned for a declared header (an HR sheet with a title block stays well inside).
_HEADER_SCAN_ROWS = 30


def _row_with_columns(source, sheet_name: "int | str", names: Iterable[str]) -> int | None:
    from services.runtime.csv_io import read_excel_robust

    wanted = {str(n).strip() for n in names if str(n).strip()}
    if not wanted:
        return None
    _rewind(source)
    grid = read_excel_robust(source, header=None, max_rows=_HEADER_SCAN_ROWS, dtype=str,
                             sheet_name=sheet_name)
    _rewind(source)
    for idx in range(len(grid)):
        cells = {str(v).strip() for v in grid.iloc[idx].tolist()
                 if isinstance(v, str) and v.strip()}
        if wanted <= cells:
            return idx
    return None


def _enum_member(value: object) -> str:
    """``SheetVisibleEnum.Visible`` → ``"Visible"`` (calamine exposes Rust enums as objects)."""
    return str(value).rsplit(".", 1)[-1] if value is not None else ""


def _filelike(source: "io.BytesIO | bytes") -> io.BytesIO:
    if isinstance(source, (bytes, bytearray)):
        return io.BytesIO(bytes(source))
    source.seek(0)
    return source


def _rewind(source: object) -> None:
    if hasattr(source, "seek"):
        try:
            source.seek(0)  # type: ignore[union-attr]
        except (OSError, ValueError):
            pass


def _list_sheets_from_xml(source: "str | Path | io.BytesIO | bytes") -> list[SheetInfo]:
    """``xl/workbook.xml`` sheet list — read through the ONE bounded metadata reader
    (``csv_io._parse_meta_xml``: at most ``_XLSX_META_MAX_BYTES`` inflated, TD-0200), so an
    untrusted upload's oversized workbook part is refused (``ValueError``), never inflated."""
    import xml.etree.ElementTree as ET
    import zipfile

    from services.runtime.csv_io import _parse_meta_xml

    opener = str(source) if isinstance(source, (str, Path)) else _filelike(source)
    ns = {"a": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}
    try:
        with zipfile.ZipFile(opener) as zf:
            root = _parse_meta_xml(zf, "xl/workbook.xml")
    except (zipfile.BadZipFile, KeyError, ET.ParseError, OSError, ValueError) as exc:
        raise ValueError(f"không đọc được danh sách sheet: {exc}") from exc
    finally:
        _rewind(source)
    container = root.find("a:sheets", ns)
    entries = container.findall("a:sheet", ns) if container is not None else []
    return [
        SheetInfo(name=str(el.get("name")), index=i, visible=(el.get("state") or "visible") == "visible")
        for i, el in enumerate(entries)
    ]


__all__ = [
    "PATTERN_WILDCARD",
    "SheetInfo",
    "SheetNotFoundError",
    "WORKBOOK_SUFFIXES",
    "find_sheet",
    "is_workbook_name",
    "list_sheets",
    "match_sheet_pattern",
    "resolve_configured_sheet",
    "resolve_workbook_sheet",
    "suggest_sheet_pattern",
    "visible_sheet_names",
]
