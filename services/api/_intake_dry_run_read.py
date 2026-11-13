"""Capped sample-frame readers for the structured-intake dry-run (R-06).

Extracted from ``_intake_dry_run`` to hold that module under the 500-LOC guardrail
(CLAUDE.md §4.1). These are the pure in-memory readers that turn an uploaded sample's
bytes into a row-capped DataFrame. ``_intake_dry_run`` re-exports ``DRY_RUN_ROW_CAP``
and ``_read_capped_frame`` so every existing importer is UNCHANGED (``_intake_dry_run_exec``
via ``_prep.DRY_RUN_ROW_CAP``, the tests via ``ddr.DRY_RUN_ROW_CAP``, and
``read_sample_frames`` / ``_compute_golden`` which call ``_read_capped_frame``).
"""
from __future__ import annotations

import io
import logging
from pathlib import Path
from typing import Any

from fastapi import HTTPException

from . import intake_sheet_metrics as _sheet_metrics
from ._intake_sampling import SAMPLE_ALLOWED_EXTENSIONS, SAMPLE_ROW_LIMIT

logger = logging.getLogger("agentos.api.intake_dry_run_read")

# Literal constant, not an env read (config guardrail): caps the rows read per sample
# file (== the column-sampler cap) so a big workbook never translates into proportional
# heap on the 2 Gi API pod (cf. the 490MB-export eviction gotcha).
DRY_RUN_ROW_CAP = 5_000  # max rows read per sample file (truncated past this)

# RECONCILIATION row cap (RC — real-UI composable dry-run). A reconciliation's golden
# match is computed over ALL rows: a TRUNCATED side turns every dropped invoice's
# counterpart into a SPURIOUS one-side discrepancy, so the 5k slice cap (a logic-check
# bound) is INVALID for a reconcile — it would fail the golden LOUD on data it should
# match. The per-file 64MB SIZE cap (DRY_RUN_MAX_FILE_SIZE) already bounds heap, so for a
# reconciliation we lift the ROW cap to read the whole (size-capped) sample. 200k rows ×
# the 64MB size cap stays bounded on the 2 Gi pod; the real FAF001 BI export is ~48k rows.
RECONCILE_DRY_RUN_ROW_CAP = 200_000  # full-input read for a reconciliation dry-run


def _read_capped_frame(
    filename: str, content: bytes, row_cap: int | None = None,
    sheet: str | None = None, sheet_pattern: str | None = None,
) -> "Any":
    """Read ``content`` into a DataFrame of at most ``row_cap`` rows (default
    ``DRY_RUN_ROW_CAP``), picking the reader from the (already-sanitized) suffix. A read
    error → a 400 the FE can render, NOT a 500. Pure in-memory (``io.BytesIO``) — no temp
    file to leak. ``row_cap`` lets a reconciliation dry-run read its full (size-capped)
    inputs (``RECONCILE_DRY_RUN_ROW_CAP``) instead of a 5k slice that would false-fail the
    golden. ``None`` reads the module ``DRY_RUN_ROW_CAP`` at CALL time (monkeypatch-aware)."""
    from services.runtime.csv_io import read_excel_robust

    cap = DRY_RUN_ROW_CAP if row_cap is None else row_cap
    suffix = Path(filename).suffix.lower()
    if suffix not in SAMPLE_ALLOWED_EXTENSIONS:  # defence-in-depth (sanitize already gated)
        raise HTTPException(
            400, {"error": "UNSUPPORTED_FORMAT", "detail": f"Định dạng {suffix} không hỗ trợ"}
        )
    buf = io.BytesIO(content)
    try:
        if suffix in {".csv", ".tsv", ".txt"}:
            frame = _read_csv_capped(buf, row_cap=cap)
        else:
            # ONE robust excel reader: calamine + header-row detection, so the dry-run
            # agrees with the join-inference / run on which row is the real header (a
            # CQT/tax export has blank/title rows above it). ``detect_header`` default-on.
            # spec excel-multi-sheet-selection T-6: the configured sheet (a missing one is a
            # 400 with the workbook's sheets), else the historic first sheet.
            from services.runtime.excel_sheets import resolve_workbook_sheet

            sheet_name = resolve_workbook_sheet(
                content, sheet=sheet, pattern=sheet_pattern, label=filename,
            )
            frame = read_excel_robust(content, max_rows=cap, sheet_name=sheet_name)
    except HTTPException:
        raise
    except Exception as exc:  # noqa: BLE001 - an unreadable sample is a 400, not a crash
        raise HTTPException(
            400, {"error": "SAMPLE_UNREADABLE", "detail": f"Không đọc được '{filename}': {exc}"}
        ) from exc
    # Truncate past the row cap (an oversized sample is a logic check on a slice).
    if len(frame) > cap:
        frame = frame.head(cap)
    return frame


def _read_csv_capped(buf: "io.BytesIO", row_cap: int | None = None) -> "Any":
    """Read a CSV/TSV sample (row-capped) via the ONE shared ``read_csv_robust`` so the
    dry-run/run agrees with the column picker and join-inference on encoding+delimiter.

    Keeps NATIVE dtypes (no ``dtype=str``) — the golden compare downstream needs real
    numerics, not stringified cells. MAX-column selection means a UTF-8 comma file no
    longer risks being read as one garbled column. ``row_cap`` (default ``DRY_RUN_ROW_CAP``,
    read at call time) lets a reconciliation read its full sample."""
    from services.runtime.csv_io import read_csv_robust

    cap = DRY_RUN_ROW_CAP if row_cap is None else row_cap
    return read_csv_robust(buf, max_rows=cap)


def frame_union_columns(frames: dict[str, "Any"]) -> list[str]:
    """The order-stable, deduped UNION of every sampled frame's columns (the REAL header
    the op-chain is grounded + column-checked against, RC-1). A frame without ``.columns``
    is skipped. SoT for both the dry-run grounding header and ``unresolved_sample_columns``."""
    seen: set[str] = set()
    out: list[str] = []
    for frame in frames.values():
        try:
            cols = [str(c) for c in frame.columns]
        except AttributeError:
            continue
        for c in cols:
            if c not in seen:
                seen.add(c)
                out.append(c)
    return out


def frame_trimmed_rows(frames: dict[str, "Any"]) -> dict[str, int]:
    """``{frame stem: footer rows the shared excel reader cut}`` for every sampled frame
    whose tidy pass trimmed a trailing footer (TD-0174). The trim is a heuristic, so the
    dry-run SHOWS it — a real data row wrongly read as a ``TỔNG`` footer is then visible to
    the user instead of only in the pod log. Empty when nothing was trimmed."""
    from services.runtime.csv_io import trimmed_rows

    return {str(stem): n for stem, frame in frames.items() if (n := trimmed_rows(frame))}


def frame_row_samples(frames: dict[str, "Any"]) -> dict[str, list[dict[str, "Any"]]]:
    """``{frame stem: [≤ SAMPLE_ROW_LIMIT JSON-safe rows]}`` for the frames a dry-run just read
    (spec trial-sample-grounding T-2b) — the INTERNAL channel the dry-run route uses to heal a
    slot whose ``row_sample`` never made it into the session.

    Keyed by the SAME sanitized filename stem ``read_sample_frames`` uses, so the route can bind
    each frame back to the file entry it actually came from (never positionally — that is the
    TD-0053 cross-assign class). Rows go through the ONE shared ``preview._clean_record`` so a
    date cell is ISO-stringified, not a non-serializable ``Timestamp``. Best-effort per frame: a
    frame that cannot be sampled is skipped, never raising (healing is additive)."""
    from services.runtime.preview import _clean_record

    out: dict[str, list[dict[str, Any]]] = {}
    for stem, frame in frames.items():
        try:
            records = frame.head(SAMPLE_ROW_LIMIT).to_dict(orient="records")
        except AttributeError:
            continue
        rows = [_clean_record(record) for record in records]
        if rows:
            out[str(stem)] = rows
    return out


def unresolved_sample_columns(definition: dict[str, "Any"], frames: dict[str, "Any"]) -> list[str]:
    """P0-A: the column refs across the built definition's ops that are ABSENT from the
    REAL uploaded sample header(s). Reuses the ``intake_column_check`` SoT extractor on the
    lowered run-time ops + the union of the sampled frame columns. Empty when no frame has
    columns (cannot judge). Pure; never raises (a bad frame degrades to no judgement)."""
    from services.api._intake_column_gate import _definition_ops
    from services.runtime.ai.intake_column_check import unresolved_columns

    known = frame_union_columns(frames)
    if not known:
        return []
    return unresolved_columns(_definition_ops(definition), known)


def sample_sheet_headers(spec: dict | None, files: list[tuple[str | None, bytes]]) -> list[str]:
    """Headers of the workbook sheets the intake NAMES (``sources[].sheets``) found in the
    dry-run samples, order-stable + deduped (spec excel-multi-sheet-selection T-6) — so column
    grounding also sees a chosen NON-first sheet's columns, not only the first-sheet frames.
    Unreadable workbooks / sheets are skipped — grounding is best-effort context — but never
    silently (TD-0184): each skip logs a WARNING naming the file/sheet and is counted, since
    the grounding header then lacks that sheet's columns. An unmatched name is not an error
    here (the builder raises its own ``sheet_choice`` for it)."""
    intake = spec.get("intake") if isinstance(spec, dict) else None
    wanted = [
        name for src in (intake or {}).get("sources") or [] if isinstance(src, dict)
        for name in src.get("sheets") or [] if isinstance(name, str) and name.strip()
    ]
    if not wanted:
        return []
    from services.runtime.excel_sheets import find_sheet, is_workbook_name, list_sheets

    out: list[str] = []
    seen: set[str] = set()
    for raw_name, content in files:
        filename = Path(raw_name or "upload").name
        if not is_workbook_name(filename):
            continue
        try:
            sheets = list_sheets(content)
        except ValueError as exc:
            _skip_sheet(filename, None, exc)
            continue
        for name in wanted:
            hit, _ = find_sheet(name, sheets)
            if hit is None:
                continue
            try:
                frame = _read_capped_frame(filename, content, row_cap=5, sheet=hit)
            except HTTPException as exc:
                _skip_sheet(filename, hit, exc)
                continue
            for column in (str(c) for c in frame.columns):
                if column not in seen:
                    seen.add(column)
                    out.append(column)
    return out


def _skip_sheet(filename: str, sheet: "str | None", exc: Exception) -> None:
    """Log + count a workbook / sheet the dry-run grounding could not read (TD-0184)."""
    detail = exc.detail if isinstance(exc, HTTPException) else exc
    logger.warning("dry-run grounding: skipped %s of %r — %s",
                   f"sheet {sheet!r}" if sheet else "workbook", filename, detail)
    _sheet_metrics.record_sheet_inventory_degraded(_sheet_metrics.SHEET_UNREADABLE)
