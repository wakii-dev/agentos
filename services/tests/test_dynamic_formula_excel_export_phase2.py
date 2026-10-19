"""Phase-2 row-wise function contracts for dynamic-formula xlsx export."""

from __future__ import annotations

import asyncio
import io

import pandas as pd
from openpyxl import load_workbook

from services.runtime.perf.formula_export import apply_formula_plan, plan_formula_export
from services.runtime.specs.formula_lineage import (
    ColumnLineage,
    FormulaSpec,
    ValueOnly,
    formula_spec_from_expr,
    lineage_from_dict,
    lineage_to_dict,
    transfer_lineage,
)


def test_translates_nested_whitelist_and_writes_every_row():
    frame = pd.DataFrame(
        {
            "A": [10, 2],
            "B": [3, 4],
            "Rounded": [30, 8],
            "Maximum": [10, 4],
            "Minimum": [3, 2],
            "Total": [13, 6],
            "Absolute": [10, 2],
            "Label": ['He said "OK"', "No"],
        }
    )
    lineage = transfer_lineage(
        "derive_column",
        {
            "derivations": [
                {"as": "Rounded", "expr": "round(A * B, 2)"},
                {"as": "Maximum", "expr": "max(A, B)"},
                {"as": "Minimum", "expr": "min(A, B)"},
                {"as": "Total", "expr": "sum([A, B])"},
                {"as": "Absolute", "expr": "abs(col['A'])"},
                {"as": "Label", "expr": """'He said "OK"' if A > B else 'No'"""},
            ]
        },
        [ColumnLineage()],
        frame,
    )
    plan = plan_formula_export(frame, lineage)
    assert plan.enabled and set(plan.formulas) == {
        "Rounded",
        "Maximum",
        "Minimum",
        "Total",
        "Absolute",
        "Label",
    }
    buffer = io.BytesIO()
    frame.to_excel(buffer, index=False, engine="openpyxl")
    buffer.seek(0)
    workbook = load_workbook(buffer)
    apply_formula_plan(workbook, frame, plan)
    sheet = workbook.active
    assert sheet["C2"].value == "=ROUND((A2*B2),2)"
    assert sheet["C3"].value == "=ROUND((A3*B3),2)"
    assert sheet["D2"].value == "=MAX(A2,B2)"
    assert sheet["E2"].value == "=MIN(A2,B2)"
    assert sheet["F2"].value == "=SUM(A2,B2)"
    assert sheet["G2"].value == "=ABS(A2)"
    assert sheet["H2"].value == '=IF((A2>B2),"He said ""OK""","No")'
    assert workbook.calculation.calcMode == "auto"
    assert workbook.calculation.fullCalcOnLoad is True
    persisted = io.BytesIO()
    workbook.save(persisted)
    persisted.seek(0)
    reopened = load_workbook(persisted, data_only=False)
    assert reopened.active["H3"].value == '=IF((A3>B3),"He said ""OK""","No")'


def test_nested_args_survive_json_boundary():
    spec = formula_spec_from_expr("round(col['Gross Amount'] * Rate, 2)")
    assert spec is not None
    encoded = lineage_to_dict(ColumnLineage({"Rounded": spec}))
    assert lineage_from_dict(encoded).entries["Rounded"] == spec


def test_func_lineage_crosses_one_op_skill_boundary():
    from services.runtime.perf import table_transport
    from services.runtime.specs.interpreter import Interpreter
    from services.runtime.specs.run_skill_spec_exec import jsonsafe_outputs

    frame = pd.DataFrame({"A": [2.5], "B": [4]})
    derive_spec = {
        "operations": [
            {
                "id": "derive",
                "kind": "derive_column",
                "input_ref": "src",
                "params": {"derivations": [{"as": "Rounded", "expr": "round(A * B, 2)"}]},
            }
        ],
        "outputs": [{"name": "derived"}],
    }
    derived = asyncio.run(
        Interpreter().run_skill_spec(derive_spec, {"src": frame}, validate=False)
    ).outputs["derived"]
    wire = jsonsafe_outputs({"derived": derived})["derived"]
    assert table_transport.is_frame_envelope(wire)
    assert wire["_column_lineage"]["Rounded"]["func"] == "ROUND"
    report_spec = {
        "inputs": [{"name": "upstream", "type": "table"}],
        "operations": [
            {
                "id": "report",
                "kind": "report",
                "input_ref": "upstream",
                "params": {"format": "xlsx"},
            }
        ],
        "outputs": [{"name": "report"}],
    }
    artifact = asyncio.run(
        Interpreter().run_skill_spec(report_spec, {"upstream": wire}, validate=False)
    ).outputs["report"]
    plan = plan_formula_export(artifact.frame, artifact.column_lineage)
    assert plan.enabled and plan.formulas["Rounded"].func == "ROUND"


def test_outside_whitelist_and_unsafe_types_are_value_only():
    frame = pd.DataFrame(
        {
            "A": [1],
            "Status": ["OK"],
            "Unsupported": [1],
            "TextCompare": [True],
            "BadMax": ["x"],
        }
    )
    lineage = transfer_lineage(
        "derive_column",
        {
            "derivations": [
                {"as": "Unsupported", "expr": "len(Status)"},
                {"as": "TextCompare", "expr": "Status == 'OK'"},
                {"as": "BadMax", "expr": "max(A, 'x')"},
            ]
        },
        [ColumnLineage()],
        frame,
    )
    assert isinstance(lineage.entries["Unsupported"], ValueOnly)
    plan = plan_formula_export(frame, lineage)
    assert not plan.enabled
    assert any("arguments must be numeric" in warning for warning in plan.warnings)


def test_rejects_integer_literal_beyond_excel_exact_precision():
    frame = pd.DataFrame({"A": [1], "TooPrecise": [1_234_567_890_123_457]})
    lineage = transfer_lineage(
        "derive_column",
        {
            "derivations": [
                {"as": "TooPrecise", "expr": "A + 1234567890123456"},
            ]
        },
        [ColumnLineage()],
        frame,
    )
    plan = plan_formula_export(frame, lineage)
    assert not plan.enabled and "exact 15-digit range" in plan.warnings[0]


def test_num_uses_numeric_parity_conversion():
    frame = pd.DataFrame({"Raw": ["1,234", "20"], "Rounded": [1234, 20]})
    lineage = transfer_lineage(
        "derive_column",
        {"derivations": [{"as": "Rounded", "expr": "round(num(Raw))"}]},
        [ColumnLineage()],
        frame,
    )
    plan = plan_formula_export(frame, lineage)
    assert plan.enabled and plan.numeric_columns == ("Raw",)


def test_bare_text_comparison_does_not_silently_change_python_semantics():
    frame = pd.DataFrame({"A": ["10"], "B": ["2"], "IsGreater": [False]})
    lineage = transfer_lineage(
        "derive_column",
        {"derivations": [{"as": "IsGreater", "expr": "A > B"}]},
        [ColumnLineage()],
        frame,
    )
    plan = plan_formula_export(frame, lineage)
    assert not plan.enabled and "numeric parity not proven" in plan.warnings[0]


def test_direct_numeric_comparison_is_a_live_formula():
    frame = pd.DataFrame({"A": [10, 1], "B": [2, 3], "IsGreater": [True, False]})
    lineage = transfer_lineage(
        "derive_column",
        {"derivations": [{"as": "IsGreater", "expr": "A > B"}]},
        [ColumnLineage()],
        frame,
    )
    plan = plan_formula_export(frame, lineage)
    assert plan.enabled
    buffer = io.BytesIO()
    frame.to_excel(buffer, index=False, engine="openpyxl")
    buffer.seek(0)
    workbook = load_workbook(buffer)
    apply_formula_plan(workbook, frame, plan)
    assert workbook.active["C2"].value == "=(A2>B2)"
    assert workbook.active["C3"].value == "=(A3>B3)"


def test_round_tie_falls_back_when_runtime_and_excel_results_differ():
    frame = pd.DataFrame({"A": [2.5], "Rounded": [2]})
    lineage = transfer_lineage(
        "derive_column",
        {"derivations": [{"as": "Rounded", "expr": "round(A)"}]},
        [ColumnLineage()],
        frame,
    )
    plan = plan_formula_export(frame, lineage)
    assert not plan.enabled and "Excel result parity not proven" in plan.warnings[0]


def test_downstream_freezes_when_derived_dependency_is_ineligible():
    frame = pd.DataFrame({"A": [1], "Frozen": [1], "Downstream": [2]})
    lineage = ColumnLineage(
        {
            "Frozen": FormulaSpec(kind="func", func="UNSUPPORTED", args=()),
            "Downstream": formula_spec_from_expr("Frozen + A"),
        }
    )
    plan = plan_formula_export(frame, lineage)
    assert not plan.enabled
    assert any("derived dependencies ['Frozen'] are value-only" in w for w in plan.warnings)
