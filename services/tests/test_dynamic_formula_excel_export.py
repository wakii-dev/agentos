"""Contracts for branch-safe dynamic-formula xlsx export."""

from __future__ import annotations

import asyncio
import io
import json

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


def _arith(op="-", left="A", right="B") -> FormulaSpec:
    return FormulaSpec(kind="arith", op=op, operands=(left, right))


def test_branch_lineages_with_same_column_do_not_cross_talk():
    frame = pd.DataFrame({"A": [10], "B": [3], "CL": [7]})
    left = transfer_lineage(
        "derive_column",
        {
            "derivations": [
                {"as": "CL", "expr": "A-B", "_vec": {"op": "-", "left": "A", "right": "B"}}
            ]
        },
        [ColumnLineage()],
        frame,
    )
    right = transfer_lineage(
        "derive_column",
        {
            "derivations": [
                {"as": "CL", "expr": "A+B", "_vec": {"op": "+", "left": "A", "right": "B"}}
            ]
        },
        [ColumnLineage()],
        frame,
    )
    assert left.entries["CL"] == _arith("-")
    assert right.entries["CL"] == _arith("+")
    assert left.entries["CL"] != right.entries["CL"]


def test_rename_remaps_lineage_and_aggregate_tombstones_it():
    source = ColumnLineage({"CL": _arith()})
    renamed_frame = pd.DataFrame({"Chênh lệch": [7]})
    renamed = transfer_lineage(
        "transform",
        {"rules": [{"type": "rename", "map": {"CL": "Chênh lệch"}}]},
        [source],
        renamed_frame,
    )
    assert renamed.entries["Chênh lệch"] == _arith()
    aggregate = transfer_lineage(
        "aggregate",
        {"group_by": [], "aggregations": []},
        [renamed],
        renamed_frame,
    )
    assert isinstance(aggregate.entries["Chênh lệch"], ValueOnly)

    report = transfer_lineage(
        "report",
        {"columns": ["A"]},
        [renamed],
        pd.DataFrame({"A": [10]}),
    )
    assert "Chênh lệch" not in report.entries


def test_r10_trap_b1_aggregate_output_reusing_its_source_field_name_is_value_only():
    """B-1: ``aggregate`` ALLOWS ``as == field`` (verified in ``_plan_aggregate``), so the
    R-2 "all operands present" gate PASSES on the summary table and would emit a formula
    that re-sums already-summed numbers. R-10 is a hard rule, not a consequence of R-2."""
    detail = ColumnLineage({"Tien": _arith()})
    summary = pd.DataFrame({"Shop": ["s1"], "Tien": [900.0]})
    lineage = transfer_lineage(
        "aggregate",
        {"group_by": ["Shop"], "aggregations": [{"field": "Tien", "func": "sum", "as": "Tien"}]},
        [detail],
        summary,
    )
    assert isinstance(lineage.entries["Tien"], ValueOnly)
    assert not plan_formula_export(summary, lineage).enabled


def test_r10_trap_b2_aggregate_merged_back_onto_detail_rows_is_value_only():
    """B-2: the real repo pattern — a summary merged BACK onto the detail table, so the
    file holds the detail column AND the per-group total repeated per row. The total side
    must stay a value (a whole-column ``=SUM`` would be the table total, not the group's)."""
    detail = ColumnLineage({"Tien": _arith()})
    summary = transfer_lineage(
        "aggregate",
        {"group_by": ["Shop"], "aggregations": [{"field": "Tien", "func": "sum", "as": "Tien"}]},
        [detail],
        pd.DataFrame({"Shop": ["s1"], "Tien": [900.0]}),
    )
    merged = pd.DataFrame(
        {"Shop": ["s1", "s1"], "Tien_x": [500.0, 400.0], "Tien_y": [900.0, 900.0]}
    )
    lineage = transfer_lineage(
        "merge", {"mode": "join", "join_key": "Shop"}, [detail, summary], merged
    )
    assert isinstance(lineage.entries["Tien_y"], ValueOnly)
    plan = plan_formula_export(merged, lineage)
    assert not plan.enabled
    assert not any(str(spec).startswith("SUM") for spec in plan.formulas.values())


def test_union_requires_both_sides_to_agree_before_reusing_a_formula():
    """``union``/``concat`` STACK rows, so one side's formula must not be attached to the
    other side's rows. Guarded in the transfer rule — NOT left to the parity gate, which
    only happens to catch it when the stacked values disagree numerically."""
    stacked = pd.DataFrame({"A": [10.0, 1.0], "B": [3.0, 1.0], "CL": [7.0, 0.0]})
    lineage = transfer_lineage(
        "merge", {"mode": "union"}, [ColumnLineage({"CL": _arith()}), ColumnLineage()], stacked
    )
    assert isinstance(lineage.entries["CL"], ValueOnly)
    assert not plan_formula_export(stacked, lineage).enabled

    agreed = transfer_lineage(
        "merge",
        {"mode": "union"},
        [ColumnLineage({"CL": _arith()}), ColumnLineage({"CL": _arith()})],
        stacked,
    )
    assert agreed.entries["CL"] == _arith()


def test_a_lineage_free_run_keeps_the_exact_legacy_records_wire_shape():
    """R-6 backward-safety at the TRANSPORT boundary: a workflow with no formula
    provenance must serialize byte-identically to before the feature. An empty snapshot
    is NOT a sidecar — writing ``{}`` would turn every frame output into an envelope."""
    from services.runtime.perf import table_transport
    from services.runtime.specs.interpreter import Interpreter
    from services.runtime.specs.run_skill_spec_exec import jsonsafe_outputs

    spec = {
        "operations": [
            {
                "id": "t",
                "kind": "transform",
                "input_ref": "src",
                "params": {"rules": [{"type": "dedupe"}]},
            }
        ],
        "outputs": [{"name": "out"}],
    }
    out = asyncio.run(
        Interpreter().run_skill_spec(
            spec, {"src": pd.DataFrame({"A": [1, 2], "B": [3, 4]})}, validate=False
        )
    ).outputs["out"]
    assert out.attrs.get("agentos_column_lineage") is None

    wire = jsonsafe_outputs({"out": out})["out"]
    assert isinstance(wire, list) and not table_transport.is_frame_envelope(wire)
    assert wire == [{"A": 1, "B": 3}, {"A": 2, "B": 4}]


def test_empty_lineage_does_not_resurrect_inherited_stale_provenance():
    """pandas propagates ``attrs`` across copy/selection, so an op whose own snapshot is
    empty must CLEAR the inherited carrier — not leave upstream formulas attached to a
    table whose values no longer come from them (R-13 tombstone intent)."""
    from services.runtime.specs.formula_lineage import FRAME_ATTR, attach_lineage

    frame = pd.DataFrame({"A": [1], "B": [2], "CL": [-1]})
    attach_lineage(frame, ColumnLineage({"CL": _arith()}))
    assert frame.attrs[FRAME_ATTR]["CL"]["op"] == "-"

    attach_lineage(frame, ColumnLineage())
    assert FRAME_ATTR not in frame.attrs

    ref = {"__kind__": "agentos.table_ref/v1", "uri": "runs/r/spill/x.parquet"}
    attach_lineage(ref, ColumnLineage({"CL": _arith()}))
    assert "_column_lineage" in ref
    attach_lineage(ref, ColumnLineage())
    assert "_column_lineage" not in ref


def test_merge_suffix_maps_formula_to_the_correct_side():
    output = pd.DataFrame({"id": [1], "CL_x": [7], "CL_y": [13]})
    merged = transfer_lineage(
        "merge",
        {"mode": "join"},
        [ColumnLineage({"CL": _arith("-")}), ColumnLineage({"CL": _arith("+")})],
        output,
    )
    assert merged.entries["CL_x"] == _arith("-")
    assert merged.entries["CL_y"] == _arith("+")


def test_planner_missing_operand_and_direct_cycle_are_value_only():
    frame = pd.DataFrame({"A": [10], "CL": [7]})
    missing = plan_formula_export(frame, ColumnLineage({"CL": _arith()}))
    assert not missing.enabled and "missing operands" in missing.warnings[0]

    cycle = plan_formula_export(
        frame, ColumnLineage({"A": FormulaSpec(kind="arith", op="*", operands=("A", "CL"))})
    )
    assert not cycle.enabled and "circular dependency" in cycle.warnings[0]


def test_planner_indirect_cycle_is_value_only():
    frame = pd.DataFrame({"A": [1], "B": [2], "C": [3]})
    lineage = ColumnLineage(
        {
            "A": FormulaSpec(kind="arith", op="+", operands=("B", "C")),
            "B": FormulaSpec(kind="arith", op="+", operands=("A", "C")),
        }
    )
    plan = plan_formula_export(frame, lineage)
    assert not plan.enabled
    assert sum("circular dependency" in warning for warning in plan.warnings) == 2


def test_numeric_parity_converts_locale_number_but_rejects_leading_zero():
    safe = pd.DataFrame({"A": ["1,000"], "B": ["20"], "CL": [980.0]})
    safe_plan = plan_formula_export(safe, ColumnLineage({"CL": _arith()}))
    assert safe_plan.enabled and set(safe_plan.numeric_columns) == {"A", "B"}

    unsafe = pd.DataFrame({"A": ["00123"], "B": ["20"], "CL": [103.0]})
    unsafe_plan = plan_formula_export(unsafe, ColumnLineage({"CL": _arith()}))
    assert not unsafe_plan.enabled
    assert "numeric parity not proven" in unsafe_plan.warnings[0]


def test_budget_falls_back_whole_file_not_partial_rows():
    frame = pd.DataFrame({"A": [1, 2], "B": [3, 4], "CL": [-2, -2]})
    plan = plan_formula_export(frame, ColumnLineage({"CL": _arith()}), max_formula_cells=1)
    assert not plan.enabled and plan.formulas == {}
    assert "whole file is value-only" in plan.warnings[-1]


def test_apply_plan_writes_every_row_and_calc_properties():
    frame = pd.DataFrame({"A": [10, 8], "B": [3, 2], "CL": [7, 6]})
    plan = plan_formula_export(frame, ColumnLineage({"CL": _arith()}))
    buffer = io.BytesIO()
    frame.to_excel(buffer, index=False, engine="openpyxl")
    buffer.seek(0)
    workbook = load_workbook(buffer)
    apply_formula_plan(workbook, frame, plan)
    sheet = workbook.active
    assert sheet["C2"].value == "=A2-B2"
    assert sheet["C3"].value == "=A3-B3"
    assert workbook.calculation.calcMode == "auto"
    assert workbook.calculation.fullCalcOnLoad is True
    assert workbook.calculation.calcOnSave is True


def test_interpreter_report_snapshots_lineage_from_its_exact_branch():
    frame = pd.DataFrame({"A": [10], "B": [3]})
    spec = {
        "operations": [
            {
                "id": "minus",
                "kind": "derive_column",
                "input_ref": "src",
                "params": {
                    "derivations": [
                        {
                            "as": "CL",
                            "expr": "A-B",
                            "_vec": {
                                "op": "-",
                                "left": "A",
                                "right": "B",
                            },
                        }
                    ],
                },
            },
            {
                "id": "plus",
                "kind": "derive_column",
                "input_ref": "src",
                "params": {
                    "derivations": [
                        {
                            "as": "CL",
                            "expr": "A+B",
                            "_vec": {
                                "op": "+",
                                "left": "A",
                                "right": "B",
                            },
                        }
                    ],
                },
            },
            {
                "id": "report_minus",
                "kind": "report",
                "input_ref": "minus.output",
                "params": {"columns": ["A", "B", "CL"], "format": "xlsx"},
            },
        ],
        "outputs": [{"name": "report"}],
    }
    result = asyncio.run(
        __import__("services.runtime.specs.interpreter", fromlist=["Interpreter"])
        .Interpreter()
        .run_skill_spec(spec, {"src": frame}, validate=False)
    )
    artifact = result.outputs["report"]
    assert artifact.column_lineage.entries["CL"] == _arith("-")


def test_lineage_crosses_canonical_one_op_skill_json_boundary():
    from services.runtime.specs.interpreter import Interpreter
    from services.runtime.specs.run_skill_spec_exec import jsonsafe_outputs

    frame = pd.DataFrame({"A": [10], "B": [3]})
    derive_spec = {
        "operations": [
            {
                "id": "derive",
                "kind": "derive_column",
                "input_ref": "src",
                "params": {
                    "derivations": [
                        {
                            "as": "CL",
                            "expr": "A-B",
                            "_vec": {
                                "op": "-",
                                "left": "A",
                                "right": "B",
                            },
                        }
                    ],
                },
            }
        ],
        "outputs": [{"name": "derived"}],
    }
    derived = asyncio.run(
        Interpreter().run_skill_spec(derive_spec, {"src": frame}, validate=False)
    ).outputs["derived"]
    wire = jsonsafe_outputs({"derived": derived})["derived"]
    from services.runtime.perf import table_transport

    assert table_transport.is_frame_envelope(wire)
    assert wire["_column_lineage"]["CL"]["op"] == "-"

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
    assert artifact.column_lineage.entries["CL"] == _arith("-")


def test_jsonsafe_output_omits_internal_lineage_sidecar():
    from services.runtime.operations.base import ReportArtifact
    from services.runtime.specs.run_skill_spec_exec import jsonsafe_outputs

    frame = pd.DataFrame({"A": [1], "B": [2], "CL": [-1]})
    artifact = ReportArtifact(
        format="xlsx",
        filename="r.xlsx",
        columns=list(frame.columns),
        row_count=1,
        frame=frame,
        column_lineage=ColumnLineage({"CL": _arith()}),
    )
    safe = jsonsafe_outputs({"report": artifact})
    assert "column_lineage" not in safe["report"]
    assert safe["report"]["frame"] == [{"A": 1, "B": 2, "CL": -1}]


# ReportArtifact.public_dict() — the ONE public projection (format/filename/columns/
# row_count/frame + the delivery lane's inline ``text`` and ``deliverables``). Pinned
# literally so a NEW field (e.g. the ``column_lineage`` sidecar) can never reach JSON
# unnoticed. TD-0193: was the pre-delivery 5-key set.
_PUBLIC_REPORT_KEYS = {
    "format", "filename", "columns", "row_count", "frame", "text", "deliverables",
}


def test_jsonsafe_omits_lineage_on_the_REAL_activity_path_with_spill_enabled(monkeypatch):
    """The activity always passes ``run_id``/``step_id``, so ``spill_if_large`` mirrors the
    ReportArtifact to a dict BEFORE ``_coerce`` sees it — the ``isinstance(ReportArtifact)``
    branch never fires there. Omitting run_id/step_id (or running without an object store)
    skips that mirror entirely, which is why the sidecar leaked into persisted
    ``outputs_json`` as a Python ``repr`` string while the unit test stayed green."""
    from services.runtime.operations.base import ReportArtifact
    from services.runtime.perf import table_transport
    from services.runtime.specs.run_skill_spec_exec import jsonsafe_outputs

    # The activity path only spills when an object store is configured; a pure-unit run
    # has none, so force the branch ON instead of asserting a path we never take.
    monkeypatch.setattr(table_transport, "_s3_available", lambda: True)

    frame = pd.DataFrame({"A": [1], "B": [2], "CL": [-1]})
    artifact = ReportArtifact(
        format="xlsx",
        filename="r.xlsx",
        columns=list(frame.columns),
        row_count=1,
        frame=frame,
        column_lineage=ColumnLineage({"CL": _arith()}),
    )
    assert table_transport.spill_if_large(
        {"report": artifact}, run_id="r", step_id="s", name="out"
    )["report"].keys() == _PUBLIC_REPORT_KEYS

    safe = jsonsafe_outputs({"report": artifact}, run_id="r", step_id="s")["report"]
    assert set(safe) == _PUBLIC_REPORT_KEYS
    assert "column_lineage" not in safe
    assert "FormulaSpec" not in json.dumps(safe)  # no repr()-stringified object leaks
    assert safe["frame"] == [{"A": 1, "B": 2, "CL": -1}]


def test_terminal_report_publishes_no_lineage_while_upstream_still_carries_it(monkeypatch):
    """End-to-end persisted shape: the report step's JSON must be free of provenance —
    both the artifact field AND the frame's transport carrier — while an upstream derive
    step still carries it (that is what feeds the report's own lineage). Runs the REAL
    activity path (run_id/step_id + spill enabled)."""
    from services.runtime.perf import table_transport
    from services.runtime.specs.interpreter import Interpreter
    from services.runtime.specs.run_skill_spec_exec import jsonsafe_outputs

    monkeypatch.setattr(table_transport, "_s3_available", lambda: True)
    frame = pd.DataFrame({"A": [10.0, 8.0], "B": [3.0, 2.0]})

    derived = asyncio.run(
        Interpreter().run_skill_spec(
            {
                "operations": [{
                    "id": "d", "kind": "derive_column", "input_ref": "src",
                    "params": {"derivations": [{"as": "CL", "expr": "round(A - B, 2)"}]},
                }],
                "outputs": [{"name": "derived"}],
            },
            {"src": frame}, validate=False,
        )
    ).outputs["derived"]
    upstream_wire = jsonsafe_outputs({"derived": derived}, run_id="r", step_id="s0")["derived"]
    assert upstream_wire["_column_lineage"]["CL"]["func"] == "ROUND"

    artifact = asyncio.run(
        Interpreter().run_skill_spec(
            {
                "operations": [
                    {"id": "d", "kind": "derive_column", "input_ref": "src",
                     "params": {"derivations": [{"as": "CL", "expr": "round(A - B, 2)"}]}},
                    {"id": "rep", "kind": "report", "input_ref": "d.output",
                     "params": {"format": "xlsx", "filename": "r.xlsx"}},
                ],
                "outputs": [{"name": "report_file"}],
            },
            {"src": frame}, validate=False,
        )
    ).outputs["report_file"]
    # The materializer's own input is untouched — only the transport carrier is dropped.
    assert sorted(artifact.column_lineage.entries) == ["CL"]

    wire = jsonsafe_outputs({"report_file": artifact}, run_id="r", step_id="s1")["report_file"]
    blob = json.dumps(wire)
    assert "column_lineage" not in blob and "FormulaSpec" not in blob
    assert set(wire) == _PUBLIC_REPORT_KEYS
    assert wire["frame"] == [{"A": 10.0, "B": 3.0, "CL": 7.0}, {"A": 8.0, "B": 2.0, "CL": 6.0}]


def test_materializer_formula_failure_falls_back_and_normalizes_xls(monkeypatch):
    from services.runtime.operations.base import ReportArtifact
    from services.runtime.perf.artifact_streamer import XlsxWriteResult
    from services.runtime.specs.run_skill_spec_exec import _materialize_report_artifacts

    calls = []

    def fake_write(frame, *, key, column_lineage=None, **_kw):
        calls.append(column_lineage)
        if column_lineage is not None:
            raise ValueError("formula writer boom")
        return XlsxWriteResult(size=123, formula_mode=False)

    monkeypatch.setattr(
        "services.runtime.perf.artifact_streamer.stream_frame_to_xlsx_result", fake_write
    )

    class Store:
        artifacts = []

        def add_artifact(self, run_id, filename, key, **kwargs):
            self.artifacts.append((run_id, filename, key, kwargs))

    frame = pd.DataFrame({"A": [1], "B": [2], "CL": [-1]})
    lineage = ColumnLineage({"CL": _arith()})
    artifact = ReportArtifact(
        format="xls",
        filename="legacy.xls",
        columns=list(frame.columns),
        row_count=1,
        frame=frame,
        column_lineage=lineage,
    )
    warnings = []
    store = Store()
    written = _materialize_report_artifacts(
        {"report": artifact},
        run_id="r",
        step_id="s",
        store=store,
        warnings_out=warnings,
    )
    assert calls == [lineage, None]
    assert written == ["legacy.xlsx"]
    assert store.artifacts[0][1] == "legacy.xlsx"
    assert any("normalized" in warning for warning in warnings)
    assert any("fell back to value-only" in warning for warning in warnings)
