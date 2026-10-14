"""Read-only Excel-formula RENDERING for a result frame (preview surface).

The COMPANION to ``formula_export`` (which mutates a workbook): this renders a result
frame's live formula columns to Excel ``=...`` strings for a JSON preview — the intake
dry-run's "check the formula" panel — WITHOUT touching any workbook. It reuses the SAME
parity/validation gate (``plan_formula_export``) and row-renderer (``_formula_for_row``)
as the writer, so a preview can never show a formula the export would refuse.

Kept as its own module (not appended to ``formula_export``) to hold that file under the
500-LOC guardrail and to keep the read-only render concern separate from the workbook
mutation concern (same subpackage — the intra-package ``_formula_for_row`` reuse is by
design, both are formula-shape renderers).
"""
from __future__ import annotations

from typing import Any

import pandas as pd

from services.runtime.perf.formula_export import _formula_for_row, plan_formula_export
from services.runtime.specs.formula_lineage import ColumnLineage, FormulaSpec


def render_output_formulas(
    frame: pd.DataFrame, lineage: ColumnLineage | None
) -> dict[str, Any]:
    """Render a RESULT frame's live formula columns to Excel ``=...`` strings (data row 2)
    for a READ-ONLY preview — NO workbook mutation.

    Reuses ``plan_formula_export`` (the SAME parity/validation gate the writer runs) so a
    preview can never surface a formula the export itself would refuse. A formula CANDIDATE
    the gate proved value-only is emitted as ``None`` (never fabricated); its reason is
    carried in ``formula_warnings`` — fail-loud, matching the engine's value-only mechanism.

    Returns ``{"column_formulas_out": {col: "=..."|None}, "formula_warnings": [str, ...]}``.
    A frame without formula lineage yields empty maps (additive, no fabrication).
    """
    plan = plan_formula_export(frame, lineage)
    indexes = {str(column): index + 1 for index, column in enumerate(frame.columns)}
    rendered: dict[str, str | None] = {
        column: _formula_for_row(spec, indexes, 2) for column, spec in plan.formulas.items()
    }
    # A formula CANDIDATE (interpreter marked it a FormulaSpec) that the gate dropped to
    # value-only is surfaced as an explicit null so the FE shows "no proven formula" rather
    # than a missing key — the reason is already in ``plan.warnings``.
    for column, value in (lineage.entries.items() if lineage is not None else ()):
        key = str(column)
        if isinstance(value, FormulaSpec) and key in indexes and key not in rendered:
            rendered[key] = None
    return {"column_formulas_out": rendered, "formula_warnings": list(plan.warnings)}


__all__ = ["render_output_formulas"]
