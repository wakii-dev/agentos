"""Unit contracts for the Excel-formula intake fields (engine tier).

Covers the two additive fields wired for Portal v2's "Tạo quy trình" formula-check panel:

  A. ``detect_columns_from_bytes`` surfaces ``column_formulas`` for an .xlsx whose data
     cells are Excel formulas — and does NOT add the field for a .csv (source-formula
     readout is xlsx-only, best-effort).
  B. ``render_output_formulas`` renders a RESULT frame's live formula columns to Excel
     ``=...`` strings from the interpreter's ColumnLineage, surfacing a value-only
     formula candidate as an explicit ``None`` (fail-loud, never fabricated) + a warning.

Both are pure/unit (no DB); they exercise the SAME parity gate the xlsx writer uses.
"""
from __future__ import annotations

import io

import pandas as pd
from openpyxl import Workbook

from services.api._intake_sampling import detect_columns_from_bytes
from services.runtime.perf.formula_preview import render_output_formulas
from services.runtime.specs.formula_lineage import ColumnLineage, FormulaSpec


# ── A. Source-formula readout from an uploaded .xlsx (sample-columns) ──────────


def _xlsx_with_formula() -> bytes:
    """A minimal .xlsx: header row 1 = [sl, dg, tt]; data row 2 has a REAL formula cell
    ``tt = =A2*B2`` (openpyxl writes ``<f>`` — no cached value, like a live sheet)."""
    wb = Workbook()
    ws = wb.active
    ws.append(["sl", "dg", "tt"])
    ws["A2"] = 3
    ws["B2"] = 1000
    ws["C2"] = "=A2*B2"
    buffer = io.BytesIO()
    wb.save(buffer)
    return buffer.getvalue()


def test_xlsx_formula_cell_surfaces_column_formulas():
    out = detect_columns_from_bytes("bang_tinh.xlsx", _xlsx_with_formula())
    # Only the computed column carries a formula; value columns are ABSENT (mirrors column_meta).
    assert out["column_formulas"] == {"tt": "=A2*B2"}
    assert "sl" not in out["column_formulas"] and "dg" not in out["column_formulas"]


def test_csv_upload_has_no_column_formulas_field():
    out = detect_columns_from_bytes("bang_tinh.csv", b"sl,dg,tt\n3,1000,3000\n")
    # Source-formula readout is xlsx-only — a .csv never carries the field.
    assert "column_formulas" not in out


# ── B. Output-formula render for the dry-run result frame ──────────────────────


def test_render_output_formulas_renders_arith_and_nulls_value_only():
    # ``CL`` is a provable row-wise arith (A-B, parity holds) → rendered live at row 2.
    # ``TyLe`` is a formula CANDIDATE whose operand is missing → the gate proves it
    # value-only, so it is surfaced as an explicit null (never fabricated) + a warning.
    frame = pd.DataFrame({"A": [10, 8], "B": [3, 2], "CL": [7, 6], "TyLe": [3.3, 4.0]})
    lineage = ColumnLineage(
        {
            "CL": FormulaSpec(kind="arith", op="-", operands=("A", "B")),
            "TyLe": FormulaSpec(kind="arith", op="+", operands=("A", "MISSING_OPERAND")),
        }
    )

    out = render_output_formulas(frame, lineage)

    assert out["column_formulas_out"]["CL"] == "=A2-B2"
    assert out["column_formulas_out"]["TyLe"] is None
    assert any("TyLe" in warning for warning in out["formula_warnings"])


def test_render_output_formulas_empty_without_lineage():
    frame = pd.DataFrame({"A": [1], "B": [2]})
    out = render_output_formulas(frame, None)
    assert out == {"column_formulas_out": {}, "formula_warnings": []}
