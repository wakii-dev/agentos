"""Column-sampling helpers for the structured-intake door (routes_intake R-05).

Reads an uploaded CSV/XLSX's headers + a few sample rows WITHOUT running a workflow
(reuses ``services.runtime.preview.detect_columns``) so a later phase's join_key /
group_by / column-mapping pickers can list REAL column names.

Kept OUT of ``routes_intake.py`` to hold that endpoint file under the 400-LOC
guardrail — the route is the thin lane, the detection lives here (mirrors how the
intake extract/map/build heavy lifting lives in ``services.runtime.ai.intake_*``).
"""
from __future__ import annotations

import logging
import tempfile
from pathlib import Path
from typing import Any

from fastapi import HTTPException

logger = logging.getLogger("agentos.api.routes_intake")

# Tabular sources only — CSV/XLSX headers are what the pickers need.
SAMPLE_ALLOWED_EXTENSIONS = {".csv", ".tsv", ".txt", ".xlsx", ".xls"}
SAMPLE_MAX_FILE_SIZE = 64 * 1024 * 1024  # 64 MB — real reconcile sources (e.g. the
# ALEPAY "money-in-transit" bravo sheet) run ~40 MB; the heavy reads below use the
# streaming calamine engine + an nrows cap so a big workbook never loads whole.
SAMPLE_ROW_LIMIT = 5  # rows surfaced for the picker preview (headers + a few rows)

# Session blob key for detected sample columns, keyed by input name (R-05). Lives
# UNDER ``intake_spec`` so it survives alongside the mapped proposal (R-09 editable
# SoT) — Phase-6 join_key / group_by / column-mapping pickers read column lists here.
SAMPLE_COLUMNS_KEY = "sample_columns"


def merge_sample_columns(spec: Any, key: str, payload: dict[str, Any]) -> dict[str, Any]:
    """Merge a detected ``payload`` for slot ``key`` into the IntakeSpec's
    ``sample_columns`` map and return the updated spec dict (caller persists it).

    CHANGED: manage files as a list (``files: [{filename, columns}, ...]``) per slot
    to prevent stale-column accumulation. Re-upload with same filename → replace that
    file in-place; different filename → append. The slot's ``columns`` field is rebuilt
    as UNION of all files for backward-compat with consumers reading the flat list.

    Tolerates a missing / non-dict existing spec (intake not run yet) by minting a
    fresh empty IntakeSpec shell so column-sampling works BEFORE extract/map."""
    new_spec: dict[str, Any] = dict(spec) if isinstance(spec, dict) else {
        "intake": None, "mapped": None, "overrides": {}, "definition": None, "readiness": {},
    }
    existing = new_spec.get(SAMPLE_COLUMNS_KEY)
    sample_map: dict[str, Any] = dict(existing) if isinstance(existing, dict) else {}

    # FIXED: slot-based storage with files[] list
    slot_data = sample_map.get(key)
    if not isinstance(slot_data, dict) or "__slot__" not in slot_data:
        # Init new slot or migrate legacy entry
        slot_data = {"__slot__": key, "files": []}

    files: list[dict[str, Any]] = list(slot_data.get("files") or [])
    filename = payload.get("filename", "")

    # FIXED: Dedupe by filename — remove old file with same name (replace in-place)
    files = [f for f in files if isinstance(f, dict) and f.get("filename") != filename]
    files.append(payload)  # append new file

    # FIXED: Rebuild columns = UNION of all files in slot (backward-compat for consumers)
    all_cols: list[str] = []
    seen: set[str] = set()
    # Excel formula readout (xlsx only): lift each file's per-column formula map to slot level
    # — first file that knows a column's formula wins (re-uploading the same layout does not
    # flip it). {} for CSV / no-formula sheets.
    col_formulas: dict[str, Any] = {}
    for f in files:
        for c in f.get("columns") or []:
            cs = str(c)
            if cs and cs not in seen:
                seen.add(cs)
                all_cols.append(cs)
        file_formulas = f.get("column_formulas")
        if isinstance(file_formulas, dict):
            for c, formula in file_formulas.items():
                col_formulas.setdefault(str(c), formula)
    # spec derive-date-format R-6: lift each file's datetime-column flags to slot level so a
    # consumer reads them next to the flat ``columns`` list. TD-0191 moved the merge into ONE
    # helper because the sheet-pick path has to rebuild the same union — two copies let the two
    # paths disagree (columns from the chosen sheet, flags from whichever was sampled first).
    from ._intake_slot_shape import slot_column_meta

    col_meta = slot_column_meta(files)

    sample_map[key] = {
        "__slot__": key,
        "files": files,
        "columns": all_cols,  # flat list for backward-compat
        "column_meta": col_meta,  # R-6: {column: {is_datetime: true}}
        "column_formulas": col_formulas,  # {column: "=..."} — xlsx source formulas
    }
    # spec excel-multi-sheet-selection R-1: the slot's workbook sheet inventory (latest workbook
    # file wins) so the builder binds this source's sheets. Absent for CSV-only slots.
    sheets = next((f["sheets"] for f in reversed(files) if isinstance(f.get("sheets"), list)), None)
    if sheets:
        sample_map[key]["sheets"] = sheets
    new_spec[SAMPLE_COLUMNS_KEY] = sample_map
    return new_spec


def heal_missing_row_samples(
    spec: Any, rows_by_stem: "dict[str, list[dict[str, Any]]] | None",
) -> "dict[str, Any] | None":
    """Fill a MISSING ``row_sample`` on each sampled file entry from rows a dry-run just read
    off the user's REAL upload → the updated spec COPY, or ``None`` when nothing changed (the
    caller then skips the persist entirely).

    spec trial-sample-grounding T-2b (OQ-4 = 4-C): a session sampled BEFORE per-sheet rows
    existed has ``columns`` but no ``row_sample`` (the workbook bytes are not kept anywhere),
    so its Mode-A trial would run on a fabricated frame forever. The dry-run is the one place
    that legitimately holds the real bytes again, so it heals the slot in passing — no extra
    upload, no object-storage key, no DB column.

    Binding is by SANITIZED FILENAME STEM — the SAME key ``read_sample_frames`` produces —
    and NEVER positional: handing source #1's rows to source #2 is the TD-0053 cross-assign
    class, which surfaces downstream as a column that "does not exist". An entry that already
    has a non-empty ``row_sample`` is never overwritten, and an entry whose stem matches no
    frame is left exactly as it was. Pure: ``spec`` is never mutated."""
    if not isinstance(spec, dict) or not rows_by_stem:
        return None
    sample_map = spec.get(SAMPLE_COLUMNS_KEY)
    if not isinstance(sample_map, dict):
        return None
    new_map: dict[str, Any] = {}
    healed = False
    for slot_key, slot in sample_map.items():
        if not isinstance(slot, dict):
            new_map[slot_key] = slot
            continue
        files = slot.get("files")
        entries = files if isinstance(files, list) else [slot]
        new_entries: list[Any] = []
        for entry in entries:
            rows = _healable_rows(entry, rows_by_stem)
            new_entries.append({**entry, "row_sample": rows} if rows else entry)
            healed = healed or bool(rows)
        if isinstance(files, list):
            new_map[slot_key] = {**slot, "files": new_entries}
        else:
            new_map[slot_key] = new_entries[0] if new_entries else slot
    return {**spec, SAMPLE_COLUMNS_KEY: new_map} if healed else None


def _healable_rows(
    entry: Any, rows_by_stem: "dict[str, list[dict[str, Any]]]",
) -> "list[dict[str, Any]] | None":
    """The rows to write into ``entry['row_sample']``, or ``None`` to leave the entry alone
    (it already has a sample, has no usable filename, or no frame matches ITS stem)."""
    if not isinstance(entry, dict) or entry.get("row_sample"):
        return None
    stem = Path(Path(str(entry.get("filename") or "")).name).stem.strip()
    rows = rows_by_stem.get(stem) if stem else None
    return rows if isinstance(rows, list) and rows else None


def sanitize_sample_filename(raw_filename: str | None) -> str:
    """Sanitize an uploaded sample filename the SAME way ``from-requirement`` does:
    strip any directory component (``Path(name).name``) then reject traversal /
    hidden / empty names, then gate the extension to the tabular allowlist.

    Returns the SAFE basename or raises a 400 — never returns a path with a directory
    component, so a downstream ``mkstemp(suffix=...)`` cannot be steered out of the
    temp dir (defence-in-depth: the temp dir is process-controlled anyway)."""
    filename = Path(raw_filename or "upload").name
    if not filename or filename == ".." or filename.startswith("."):
        raise HTTPException(400, {"error": "INVALID_FILENAME", "detail": "invalid filename"})
    ext = Path(filename).suffix.lower()
    if ext not in SAMPLE_ALLOWED_EXTENSIONS:
        raise HTTPException(
            400,
            {
                "error": "UNSUPPORTED_FORMAT",
                "detail": "Chỉ hỗ trợ CSV/XLSX để lấy danh sách cột "
                f"(.csv/.tsv/.txt/.xlsx/.xls), nhận được {ext or 'không có đuôi'}",
            },
        )
    return filename


def detect_columns_from_bytes(
    filename: str, content: bytes, sheet: str | None = None,
) -> dict[str, Any]:
    """Write ``content`` to a SAFE temp file and run ``preview.detect_columns`` on it,
    then read a few sample rows. ALWAYS removes the temp file (finally).

    ``filename`` MUST already be sanitized (``Path(name).name``) by the caller — only
    its suffix is used to pick the temp suffix so ``detect_columns`` dispatches on the
    right reader. The temp file lives in the process-controlled temp dir, never a
    user-controlled path. A read error surfaces as a 400 (unreadable sample), not a
    500. Returns ``{columns, row_sample?}``."""
    from services.runtime.preview import detect_columns

    suffix = Path(filename).suffix.lower()
    fd, tmp_name = tempfile.mkstemp(suffix=suffix, prefix="intake_sample_")
    tmp_path = Path(tmp_name)
    try:
        with open(fd, "wb") as fh:
            fh.write(content)
        try:
            detected = detect_columns(tmp_path, sheet_name=sheet or None)
        except (ValueError, ImportError) as exc:
            # Unsupported/unreadable sample → a 400 the FE can render, NOT a 500.
            raise HTTPException(
                400, {"error": "SAMPLE_UNREADABLE", "detail": str(exc)}
            ) from exc
        columns = [str(c) for c in (detected.get("columns") or [])]
        row_sample, column_meta = _read_row_sample(
            tmp_path, columns, sheet_name=detected.get("sheet_used")
        )
        out: dict[str, Any] = {"columns": columns}
        # spec excel-multi-sheet-selection R-1: the workbook's sheet inventory + which sheet the
        # columns came from (None ⇒ several sheets, none chosen) + per-sheet headers to pick from.
        # spec trial-sample-grounding R-1: ``sheet_row_samples`` rides along with those headers
        # so choosing a sheet later restores that sheet's ``row_sample`` without a re-upload.
        # TD-0191 adds ``sheet_column_meta`` alongside them: same lifetime, same promote-on-pick.
        for key in ("sheets", "sheet_used", "sheet_columns", "sheet_row_samples",
                    "sheet_column_meta"):
            if key in detected:
                out[key] = detected[key]
        if row_sample is not None:
            out["row_sample"] = row_sample
        # Excel source formulas (xlsx ONLY): a column whose first data-row cell is a
        # formula (a string beginning "=") surfaces its raw ``=...`` so the user can verify
        # the computation. .csv/.tsv/.txt/.xls are skipped (no field). Best-effort — degrades
        # to no map on any read error, never 500s (mirrors ``_read_row_sample``).
        if suffix == ".xlsx":
            column_formulas = _read_excel_column_formulas(tmp_path, columns)
            if column_formulas:
                out["column_formulas"] = column_formulas
        # spec derive-date-format R-6: flag columns that arrive as a REAL date (the shared
        # reader preserves Excel dtypes) so the derive picker can auto-fill + DISABLE their
        # date-format input — such a value is unambiguous and needs no parse format. A CSV
        # is always text, so nothing is flagged there.
        if column_meta:
            out["column_meta"] = column_meta
        return out
    finally:
        # Best-effort cleanup: the temp file MUST NOT leak even on a read error.
        try:
            tmp_path.unlink(missing_ok=True)
        except OSError:
            logger.warning(
                "intake: could not remove temp sample file %s", tmp_path, exc_info=True
            )


def _read_csv_full(path: Path, max_rows: int):
    """Read a CSV/TSV into a FULL string DataFrame for join-key inference — the inference
    needs the column VALUES as strings (to find a non-obvious key by overlap), so this
    forces ``dtype=str`` and tolerates messy exports (``on_bad_lines="skip"``).

    Delegates to the ONE shared ``read_csv_robust`` (MAX-column selection over the widest
    encoding/sep grid) — the SAME path the column picker and dry-run/run use, so all three
    agree on encoding+delimiter (validated: BI exports are UTF-16-LE tab-delimited)."""
    from services.runtime.csv_io import read_csv_robust

    return read_csv_robust(path, max_rows=max_rows, dtype=str, on_bad_lines="skip")


def _detect_excel_header_row(path: Path, max_scan: "int | None" = None) -> "int | list[int]":
    """The header row(s) of an xlsx whose data may NOT start at row 0 — delegates to the
    ONE shared ``services.runtime.csv_io.detect_excel_header_row`` so the join-inference,
    the dry-run, and the Mode-B/portal RUN reader all agree on which row(s) form the real
    header (CQT/tax exports carry blank/title rows above it; multi-row headers via
    vertical-merged identifier cols are surfaced as a ``list[int]``). Kept as a thin
    wrapper so existing callers/tests importing this name are UNCHANGED.

    ``max_scan=None`` defers to ``csv_io.HEADER_SCAN_ROWS`` — the ONE constant. Repeating
    its literal here would let the two drift on the next bump, and a picker scanning fewer
    rows than the run reader picks a DIFFERENT header row (the TD-0026 failure class)."""
    from services.runtime.csv_io import HEADER_SCAN_ROWS, detect_excel_header_row

    return detect_excel_header_row(
        path, max_scan=HEADER_SCAN_ROWS if max_scan is None else max_scan
    )


def _read_excel_column_formulas(path: Path, columns: list[str]) -> dict[str, str]:
    """Best-effort ``{header: "=formula"}`` for each column whose FIRST data-row cell is an
    Excel formula (a string beginning ``"="``), read from an .xlsx with formulas PRESERVED
    (``openpyxl load_workbook(data_only=False, read_only=True)``).

    Uses the ONE shared header-row detector (``_detect_excel_header_row``) so the "first
    data row" is the row directly BELOW the real header — the same header the column picker /
    dry-run / run resolve (CQT/tax exports carry blank/title rows above it; a multi-row
    header block returns a ``list[int]`` whose LAST index is the bottom header line).

    Columns without a formula are ABSENT from the map (mirrors ``column_meta``: a column
    appears only when it carries the flagged trait). ``columns`` is accepted for signature
    parity with the other readers but the header names come from the sheet itself. Degrades
    to ``{}`` on ANY openpyxl read error — a formula readout must never 500 the
    sample-columns response (columns + row sample already suffice)."""
    try:
        from openpyxl import load_workbook

        header = _detect_excel_header_row(path)
        header_row0 = max(header) if isinstance(header, list) else int(header)
        data_row0 = header_row0 + 1  # 0-indexed sheet row of the first data row
        workbook = load_workbook(path, data_only=False, read_only=True)
        try:
            sheet = workbook.active
            if sheet is None:
                return {}
            header_vals: tuple | None = None
            data_vals: tuple | None = None
            # iter_rows(min_row=1) is 1-indexed; enumerate index i == 0-indexed sheet row.
            # ``data_only=False`` makes a formula cell's value the raw ``=...`` string.
            for i, row in enumerate(
                sheet.iter_rows(min_row=1, max_row=data_row0 + 1, values_only=True)
            ):
                if i == header_row0:
                    header_vals = row
                elif i == data_row0:
                    data_vals = row
                    break
        finally:
            workbook.close()
        if not header_vals or not data_vals:
            return {}
        formulas: dict[str, str] = {}
        for idx, raw_header in enumerate(header_vals):
            if idx >= len(data_vals):
                break
            name = str(raw_header).strip() if raw_header is not None else ""
            value = data_vals[idx]
            if name and isinstance(value, str) and value.startswith("="):
                formulas[name] = value
        return formulas
    except Exception:  # noqa: BLE001 - formula readout is best-effort; degrade to none
        logger.info("intake: excel formula readout degraded to none for %s", path.name)
        return {}


def _join_sheet(path: Path, sheet: str | None, filename: str) -> "int | str":
    """The ONE sheet a join-inference workbook is read from (TD-0195) — never a guess.

    A named ``sheet`` must bind to exactly one sheet (``SHEET_NOT_FOUND`` otherwise); no
    name ⇒ the only visible sheet, and several visible sheets ⇒ ``SHEET_REQUIRED`` listing
    them so the caller asks the user (excel-multi-sheet-selection R-3)."""
    from services.runtime.excel_sheets import (
        SheetNotFoundError, list_sheets, resolve_configured_sheet, visible_sheet_names,
    )

    sheets = list_sheets(path)
    visible = visible_sheet_names(sheets)
    if sheet:
        try:
            return resolve_configured_sheet(sheets, sheet=sheet)
        except SheetNotFoundError as exc:
            raise HTTPException(400, {
                "error": "SHEET_NOT_FOUND", "detail": str(exc), "filename": filename,
                "sheets": visible,
            }) from exc
    if len(visible) > 1:
        raise HTTPException(400, {
            "error": "SHEET_REQUIRED", "filename": filename, "sheets": visible,
            "detail": f"tệp {filename} có {len(visible)} sheet — hãy chọn sheet cần ghép",
        })
    return visible[0] if visible else 0


def read_frame_from_bytes(
    filename: str, content: bytes, *, max_rows: int = 200_000, sheet: str | None = None,
):
    """Read an uploaded sample file into a FULL string DataFrame for join-key inference —
    the inference needs the column VALUES (not just headers) to find a non-obvious key by
    overlap. Capped at ``max_rows`` for memory safety. ALWAYS removes the temp file. Raises
    HTTP 400 (SAMPLE_UNREADABLE) on an unreadable file, never a 500. A workbook is read from
    ONE resolved sheet (``_join_sheet``): fail loud instead of reading the first (TD-0195)."""
    suffix = Path(filename).suffix.lower()
    fd, tmp_name = tempfile.mkstemp(suffix=suffix, prefix="intake_join_")
    tmp_path = Path(tmp_name)
    try:
        with open(fd, "wb") as fh:
            fh.write(content)
        try:
            if suffix in {".csv", ".tsv", ".txt"}:
                df = _read_csv_full(tmp_path, max_rows)
            else:
                # ONE shared excel reader: calamine + header-row detection + ``dtype=str``
                # (join-inference compares string values), consistent with dry-run/run.
                from services.runtime.csv_io import read_excel_robust

                sheet_name = _join_sheet(tmp_path, sheet, filename)
                df = read_excel_robust(
                    tmp_path, max_rows=max_rows, dtype=str, sheet_name=sheet_name,
                )
        except (ValueError, ImportError, OSError) as exc:
            raise HTTPException(
                400, {"error": "SAMPLE_UNREADABLE", "detail": str(exc)}
            ) from exc
        return df.head(max_rows).astype(str)
    finally:
        try:
            tmp_path.unlink(missing_ok=True)
        except OSError:
            logger.warning("intake: could not remove temp join file %s", tmp_path, exc_info=True)


def _column_datetime_meta(frame: Any) -> dict[str, dict[str, Any]]:
    """``{column: {"is_datetime": True}}`` for every column that is a REAL date.

    spec derive-date-format R-6. Thin wrapper over the ONE shared classifier in
    ``runtime.datetime_util`` — TD-0191 moved the per-frame loop there because a SECOND lane
    now needs it (the per-sheet sampler behind post-upload sheet selection), and two copies
    would let the picker and the runtime disagree about whether a column needs a format.
    Kept as a named function so existing callers/tests importing it are unchanged."""
    from services.runtime.datetime_util import column_datetime_meta

    return column_datetime_meta(frame)


def _read_row_sample(
    path: Path, columns: list[str], sheet_name: str | None = None,
) -> "tuple[list[dict[str, Any]] | None, dict[str, dict[str, Any]]]":
    """Read up to ``SAMPLE_ROW_LIMIT`` data rows as a list of ``{column: value}`` dicts
    so a picker can preview real values (R-05 "headers + a few sample rows"), PLUS the
    per-column datetime metadata (spec derive-date-format R-6).

    Best-effort: a read error (NaN, encoding, engine) degrades to ``(None, {})`` — the
    columns alone are enough for the pickers; row values are a nicety. NaN/NaT are
    coerced to ``None`` (JSON-safe) so the response never carries a non-serializable
    value."""
    if not columns:
        return None, {}
    try:
        suffix = path.suffix.lower()
        if suffix in {".csv", ".tsv", ".txt"}:
            from services.runtime.preview import _read_csv_sample

            df = _read_csv_sample(path).head(SAMPLE_ROW_LIMIT)
        else:
            # ONE shared excel reader: calamine + header-row detection, so the row preview
            # surfaces the SAME real header row as the join-inference / dry-run / run (a
            # CQT/tax export has blank/title rows above the header).
            from services.runtime.csv_io import read_excel_robust

            df = read_excel_robust(
                path, max_rows=SAMPLE_ROW_LIMIT, sheet_name=sheet_name if sheet_name else 0
            )
    except Exception:  # noqa: BLE001 - row preview is best-effort; columns suffice
        logger.info("intake: row-sample read degraded to columns-only for %s", path.name)
        return None, {}

    rows = [_clean_row(record) for record in df.to_dict(orient="records")]
    return rows, _column_datetime_meta(df)


def _clean_row(record: dict[Any, Any]) -> dict[str, Any]:
    """JSON-safe one row: stringify keys, coerce NaN/NaT, datetimes and numpy scalars to
    plain Python so the response is serializable. Real customer sheets carry date
    columns → ``pandas.Timestamp`` cells, which are NOT JSON-serializable and are
    neither NaN nor a numpy scalar with ``.item()`` — they must be ISO-stringified or
    the whole sample-columns response 500s (found on the real ALEPAY đối-soát data)."""
    clean: dict[str, Any] = {}
    for raw_key, value in record.items():
        key = str(raw_key)
        if value is None:
            clean[key] = None
        # NaN and NaT are the only values not equal to themselves — one guard covers
        # float('nan'), numpy NaN and pandas NaT without importing pandas here.
        elif value != value:  # noqa: PLR0124 - intentional NaN/NaT sentinel check
            clean[key] = None
        elif hasattr(value, "isoformat"):
            # pandas Timestamp / datetime / date / time → ISO 8601 string (JSON-safe).
            clean[key] = value.isoformat()
        elif hasattr(value, "item"):
            # numpy scalar (int64/float64/bool_) → native Python. A datetime64 .item()
            # yields a datetime → ISO-stringify that too.
            try:
                native = value.item()
            except (ValueError, AttributeError):
                native = None
            clean[key] = native.isoformat() if hasattr(native, "isoformat") else native
        else:
            clean[key] = value
    return clean
