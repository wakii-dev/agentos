"""Upload column detection and transformed preview helpers for AC3."""
from __future__ import annotations

import logging
import math
from pathlib import Path
from typing import Any

import pandas as pd

from services.runtime.csv_io import read_csv_robust, read_excel_robust
from services.runtime.text_utils import alnum_key_vi

logger = logging.getLogger("agentops.runtime.preview")


CQT_TARGET_COLUMNS = [
    "Ký hiệu mẫu số",
    "Ký hiệu hóa đơn",
    "Số hóa đơn",
    "Ngày lập",
    "Tổng tiền chưa thuế",
    "Tổng tiền thuế",
    "Tổng tiền thanh toán",
]

BI_TARGET_COLUMNS = [
    "Ký hiệu HĐ",
    "Số Hóa Đơn Đỏ",
    "Số Đơn Hàng",
    "Ngày Cập Nhật Doanh Thu",
    "Doanh Số Thực",
    "VAT",
    "Thành Tiền",
]


#: Cap on per-sheet headers read for an un-chosen multi-sheet workbook (bounded picker cost).
_MAX_SHEET_HEADERS = 20

#: Cap on per-sheet sample rows kept alongside those headers (spec trial-sample-grounding
#: R-5: ≤ 20 sheets × 5 rows, no upload bytes retained). Mirrors the api-layer
#: ``_intake_sampling.SAMPLE_ROW_LIMIT`` — restated here because runtime must not import api.
_MAX_SHEET_ROWS = 5


def _sheet_header_and_rows(
    path: Path, sheet: str,
) -> tuple[list[str], list[dict[str, Any]], dict[str, dict[str, Any]]]:
    """ONE sheet's flattened header PLUS up to ``_MAX_SHEET_ROWS`` cleaned data rows
    (spec trial-sample-grounding T-1/R-1).

    TWO reads on purpose, and the split is deliberate:
      * columns keep ``dtype=str`` — the multi-row / dated-header flatten depends on it,
        so dropping it would silently regress the column NAMES this picker exists for;
      * rows are read with NATIVE dtypes — the established ``row_sample`` contract (the
        single-sheet lane, ``_intake_sampling._read_row_sample``) carries real
        numbers/dates, and a downstream ``aggregate sum`` over a stringified numeric
        column would report a FALSE red on data that is actually fine.

    That native read is also what makes the third return value possible: the per-column
    ``{"is_datetime": True}`` flags (TD-0191 / spec derive-date-format R-6) that let the derive
    picker auto-fill — and DISABLE — the date-format input for a column that already arrives as
    a real date. Reading rows as text would erase exactly the evidence that decides it.

    The row read is BEST-EFFORT per sheet: a sheet whose rows cannot be read contributes
    ``[]`` + ``{}`` and never breaks column detection for the workbook (or its sibling
    sheets)."""
    from services.runtime.csv_io import detect_excel_header_row
    from services.runtime.datetime_util import column_datetime_meta

    header_row = detect_excel_header_row(path, sheet_name=sheet)
    frame = read_excel_robust(path, max_rows=5, dtype=str, header=header_row, sheet_name=sheet)
    columns = [str(c) for c in frame.columns]
    try:
        rows = read_excel_robust(
            path, max_rows=_MAX_SHEET_ROWS, header=header_row, sheet_name=sheet
        )
    except Exception:  # noqa: BLE001 - a row sample is additive; columns must still ship
        logger.info("preview: row sample for sheet %r degraded to empty", sheet)
        return columns, [], {}
    return (
        columns,
        [_clean_record(record) for record in rows.to_dict(orient="records")],
        column_datetime_meta(rows),
    )


def _sheet_header(path: Path, sheet: str) -> list[str]:
    """Thin wrapper: ONLY the header of ``sheet`` — kept so any existing caller/test
    importing this name is UNCHANGED (:func:`_sheet_header_and_rows` is the reader)."""
    return _sheet_header_and_rows(path, sheet)[0]


def detect_columns(path: str | Path, sheet_name: str | None = None) -> dict[str, Any]:
    """Return source columns for a CSV/XLSX upload without running the workflow."""
    p = Path(path)
    suffix = p.suffix.lower()
    if suffix in {".csv", ".tsv", ".txt"}:
        df = _read_csv_sample(p)
        return {
            "filename": p.name,
            "kind": "bi",
            "columns": [str(c) for c in df.columns],
            "row_count_sampled": int(len(df)),
        }
    if suffix in {".xlsx", ".xls"}:
        # D-1 one-reader: the column picker MUST see the SAME columns the dry-run/run will,
        # or a value_vars/column pick can never match at run time (the schedule E2E bug:
        # picker showed single-row "Thứ 2".."CN" while the run flattened the 2-row header to
        # "Thứ 2 06/07/2026"..). Route through ``read_excel_robust`` (multi-row header detect
        # + flatten, incl. dd/MM/yyyy date headers) — identical to the intake dry-run/run —
        # instead of the CQT-only single-row ``_detect_excel_header`` (which stays for the
        # tax upload-mapping picker via build_upload_preview).
        from services.runtime.csv_io import detect_excel_header_row
        from services.runtime.excel_sheets import find_sheet, list_sheets, visible_sheet_names

        # spec excel-multi-sheet-selection R-1/R-3/R-4: inventory first, then read ONE chosen
        # sheet — an explicit ``sheet_name`` (must exist), else the only visible sheet. Several
        # visible sheets with none chosen ⇒ NO columns (never "the first sheet"), plus each
        # visible sheet's header so the user can pick without re-uploading.
        sheets = list_sheets(p)
        visible = visible_sheet_names(sheets)
        if sheet_name:
            chosen, _ = find_sheet(sheet_name, sheets)
            if chosen is None:
                raise ValueError(f"sheet '{sheet_name}' không có trong tệp {p.name}")
        elif len(visible) > 1:
            per_sheet = {
                name: _sheet_header_and_rows(p, name)
                for name in visible[:_MAX_SHEET_HEADERS]
            }
            return {
                "filename": p.name,
                "kind": "cqt",
                "sheets": [s.to_dict() for s in sheets],
                "sheet_used": None,
                "header_row": None,
                "columns": [],
                "row_count_sampled": 0,
                "sheet_columns": {n: cols for n, (cols, _r, _m) in per_sheet.items()},
                # spec trial-sample-grounding R-1: the ROWS of every offered sheet ride along
                # with its header, so picking a sheet later can restore THAT sheet's
                # ``row_sample`` from the session — the upload bytes are gone by then, and
                # without this the trial silently ran on a fabricated frame.
                "sheet_row_samples": {n: rows for n, (_c, rows, _m) in per_sheet.items()},
                # TD-0191: the same applies to the real-date flags. Without them a workbook
                # that needed a sheet pick lost ``is_datetime`` for good, so the derive picker
                # demanded a date format for columns that already arrive as real dates.
                "sheet_column_meta": {n: meta for n, (_c, _r, meta) in per_sheet.items()},
            }
        else:
            chosen = visible[0] if visible else (sheets[0].name if sheets else None)

        read_sheet = chosen if chosen is not None else 0
        header_row = detect_excel_header_row(p, sheet_name=read_sheet)
        df = read_excel_robust(p, max_rows=50, dtype=str, header=header_row, sheet_name=read_sheet)
        return {
            "filename": p.name,
            "kind": "cqt",
            "sheets": [s.to_dict() for s in sheets],
            "sheet_used": chosen,
            "header_row": header_row,
            "columns": [str(c) for c in df.columns],
            "row_count_sampled": int(len(df)),
        }
    raise ValueError(f"unsupported upload type: {p.suffix}")


def suggest_mapping(columns: list[str], targets: list[str]) -> dict[str, str]:
    """Suggest target -> source mapping using normalized exact matches."""
    normalized_sources = {_norm(c): c for c in columns if c}
    out: dict[str, str] = {}
    for target in targets:
        match = normalized_sources.get(_norm(target))
        if match:
            out[target] = match
    return out


def transform_cqt_files(files: list[str | Path], column_map: dict | None = None) -> pd.DataFrame:
    from services.domain.tax_reconciliation.transformers.tax_transformer import TaxTransformer

    transformer = TaxTransformer()
    paths = [Path(p) for p in files]
    target_to_source = _extract_map(column_map, "cqt")
    if target_to_source:
        raw = transformer._merge_files(paths)  # noqa: SLF001 - transformer owns CQT merge semantics
        raw = _rename_by_target_source(raw, target_to_source)
        df = transformer.transform(raw)
        transformer._validate_output(df)  # noqa: SLF001
        return df
    return transformer.run(paths)


def transform_bi_file(file: str | Path, column_map: dict | None = None) -> pd.DataFrame:
    from services.domain.tax_reconciliation.transformers.bi_transformer import BiTransformer

    # Preview / upload-mapping context: caller has no workflow step config available,
    # so pass an explicit empty config dict — BiTransformer's `_DEFAULT_*` columns
    # will fill in. Workflow runtime path always passes step.config explicitly.
    transformer = BiTransformer(config={})
    target_to_source = _extract_map(column_map, "bi")
    if target_to_source:
        raw = transformer._load_file(Path(file))  # noqa: SLF001
        raw = _rename_by_target_source(raw, target_to_source)
        df = transformer.transform(raw)
        transformer._validate_output(df)  # noqa: SLF001
        return df
    return transformer.run(Path(file))


def build_upload_preview(
    *,
    cqt_files: list[str],
    bi_file: str,
    column_map: dict | None = None,
    row_limit: int = 50,
) -> dict[str, Any]:
    cqt_detected = [detect_columns(p) for p in cqt_files]
    bi_detected = detect_columns(bi_file)
    df_cqt = transform_cqt_files(cqt_files, column_map=column_map)
    df_bi = transform_bi_file(bi_file, column_map=column_map)
    return {
        "detected": {
            "cqt_files": cqt_detected,
            "bi_file": bi_detected,
        },
        "targets": {
            "cqt": CQT_TARGET_COLUMNS,
            "bi": BI_TARGET_COLUMNS,
        },
        "suggested_mapping": {
            "cqt": _merge_suggestions(cqt_detected, CQT_TARGET_COLUMNS),
            "bi": suggest_mapping(bi_detected["columns"], BI_TARGET_COLUMNS),
        },
        "transformed": {
            "cqt": _frame_preview(df_cqt, row_limit),
            "bi": _frame_preview(df_bi, row_limit),
        },
    }


def _read_csv_sample(path: Path) -> pd.DataFrame:
    """Read up to 50 rows of a CSV/TSV upload for column detection + a row preview.

    Delegates to the ONE shared ``read_csv_robust`` (MAX-column selection) so the picker
    agrees with join-inference and the dry-run/run on encoding+delimiter — a UTF-8 comma
    file no longer garbles to a single column just because a tab-sep read "succeeded"
    first. Keeps native dtypes (the row preview shows real values) and the 50-row cap."""
    try:
        return read_csv_robust(path, max_rows=50)
    except ValueError as exc:
        raise ValueError(f"cannot read CSV upload {path.name}: {exc}") from exc


def _detect_excel_header(path: Path) -> tuple[int | None, list[str]]:
    """Header-row detection for the TAX upload-mapping picker (``build_upload_preview``).

    Deliberately NOT the generic ``csv_io.detect_excel_header_row`` used by the
    intake join/dry-run/run readers: this one is CQT-aware — it weights a row by how many
    of its cells match ``CQT_TARGET_COLUMNS`` (``* 10``) and falls back to the widest row
    (``+ len(values)``) when no target matches. On a non-CQT file the score is dominated
    by the width term, so it picks the SAME first-full row the generic detector does (the
    two agree on a plain offset-header file); on a CQT export the target match disambiguates
    a tie. So this stays a superset of the generic rule — consistent where it overlaps,
    smarter on the tax mapping path it exists for."""
    # Raw grid (``header=None``) — this CQT-aware detector places the header itself, so it
    # reads the unnamed grid via the ONE shared robust Excel reader (D-1): same
    # calamine→default fallback as everywhere else, no duplicated ``pd.read_excel`` call.
    raw = read_excel_robust(path, header=None, max_rows=20)
    best_idx = None
    best_score = -1
    best_values: list[str] = []
    expected = {_norm(c) for c in CQT_TARGET_COLUMNS}
    for idx, row in raw.iterrows():
        values = [str(v).strip() for v in row.tolist() if pd.notna(v) and str(v).strip()]
        score = len({_norm(v) for v in values} & expected) * 10 + len(values)
        if score > best_score:
            best_idx = int(idx)
            best_score = score
            best_values = values
    return best_idx, best_values


def _merge_suggestions(detected: list[dict[str, Any]], targets: list[str]) -> dict[str, str]:
    columns: list[str] = []
    for item in detected:
        columns.extend(item.get("columns", []))
    return suggest_mapping(columns, targets)


def _extract_map(column_map: dict | None, kind: str) -> dict[str, str]:
    if not column_map:
        return {}
    nested = column_map.get(kind)
    if isinstance(nested, dict):
        return {str(target): str(source) for target, source in nested.items() if source}
    return {}


def _rename_by_target_source(df: pd.DataFrame, target_to_source: dict[str, str]) -> pd.DataFrame:
    source_to_target = {source: target for target, source in target_to_source.items()}
    return df.rename(columns=source_to_target)


def _frame_preview(df: pd.DataFrame, limit: int) -> dict[str, Any]:
    sample = df.head(limit)
    return {
        "columns": [str(c) for c in sample.columns],
        "row_count": int(len(df)),
        "sample": [_clean_record(row) for row in sample.to_dict(orient="records")],
    }


def _clean_record(row: dict[str, Any]) -> dict[str, Any]:
    """JSON-safe one row: NaN/NaT → ``None``, numpy scalars → native Python, datetime-likes
    (``pandas.Timestamp`` / ``datetime`` / ``date`` / ``time``) → ISO 8601.

    The ISO branch is load-bearing: a real date cell arrives as a ``Timestamp``, which is
    NOT JSON-serializable and is neither NaN nor a numpy scalar with ``.item()`` — without
    it, every payload carrying such a row 500s (the ALEPAY đối-soát class of bug). Same
    coercion as the api-layer ``_intake_sampling._clean_row``, kept as the ONE cleaner for
    every ``preview``-produced sample (per-sheet rows, transformed preview, per-op tables)."""
    out: dict[str, Any] = {}
    for key, value in row.items():
        if pd.isna(value):
            out[str(key)] = None
        elif hasattr(value, "isoformat"):
            out[str(key)] = value.isoformat()
        elif hasattr(value, "item"):
            # A numpy scalar → native Python; a datetime64 ``.item()`` yields a datetime,
            # which must ALSO be ISO-stringified to stay serializable.
            native = value.item()
            out[str(key)] = native.isoformat() if hasattr(native, "isoformat") else native
        elif isinstance(value, float) and math.isnan(value):
            out[str(key)] = None
        else:
            out[str(key)] = value
    return out


def _norm(value: str) -> str:
    # Accent-folded alnum-only key. Delegates to the shared helper so ``đ``/``Đ``
    # (which NFKD does NOT decompose) fold to ``d``/``D`` — column names like
    # "Mã số thuế" must match "ma so thue" (BUG #1).
    return alnum_key_vi(value)
