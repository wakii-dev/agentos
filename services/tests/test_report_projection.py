"""Report output projection (``column_map``): rename / constant / running number at the report.

The overtime deliverable ("Biểu mẫu") names columns the data does not carry: ``Mã nhân viên``
(← ``Inside Thuốc``), ``Tên Nhân Viên`` (← ``Họ và tên``), a running ``STT`` and a default
``Note lý do``. They are built on the FINAL frame, so the number counts delivered rows.
"""
from __future__ import annotations

import asyncio

import pandas as pd
import pytest

from services.runtime.ai.intake_column_check import unresolved_columns
from services.runtime.operations import report
from services.runtime.operations._report_projection import apply_column_map
from services.runtime.operations.base import OpContext, OperationError
from services.runtime.specs.expr_engine import ExprEngine

_MAP = [
    {"as": "STT", "row_number": 1},
    {"as": "Mã nhân viên", "from": "Inside Thuốc"},
    {"as": "Note lý do", "value": "Phụ cấp giờ công tăng ca"},
]
_COLS = ["STT", "Mail", "Mã nhân viên", "Note lý do"]


def _frame() -> pd.DataFrame:
    return pd.DataFrame({"Mail": ["A1", "B2", "C3"], "Inside Thuốc": ["105001", "105002", "105003"]})


def test_apply_column_map_builds_rename_constant_and_row_number():
    out = apply_column_map(_frame(), _MAP)
    assert list(out["STT"]) == [1, 2, 3]
    assert list(out["Mã nhân viên"]) == ["105001", "105002", "105003"]
    assert set(out["Note lý do"]) == {"Phụ cấp giờ công tăng ca"}
    assert "STT" not in _frame().columns  # input never mutated


def test_row_number_counts_the_rows_actually_delivered():
    kept = _frame().iloc[[0, 2]]  # a filter upstream dropped a row → STT stays contiguous
    assert list(apply_column_map(kept, _MAP)["STT"]) == [1, 2]


@pytest.mark.parametrize("bad", [
    [{"as": "X", "from": "NOPE"}],                      # absent source column
    [{"as": "X"}],                                      # no source
    [{"as": "X", "from": "Mail", "value": "v"}],        # two sources
    [{"as": "X", "row_number": "1"}],                   # not an int
    [{"as": "X", "value": 1}, {"as": "X", "value": 2}],  # duplicate name
    [{"as": "X", "value": "v", "map": {"v": "w"}}],     # wording without a copied column
    [{"as": "X", "from": "Mail", "map": ["A1", "x"]}],  # wording that is not an object
])
def test_malformed_or_unreadable_column_map_fails_loud(bad):
    with pytest.raises(OperationError):
        apply_column_map(_frame(), bad)


def test_a_worded_copy_rewords_listed_values_only_and_leaves_the_source_as_is():
    """``{as, from, map}`` (teach-compose-v2 AD-ORCH-3): a reconcile status worded at the
    report — listed values reworded, others (and non-text cells) kept, the source column and
    a plain copy (no ``map``, the v1 shape) untouched."""
    frame = pd.DataFrame({"_match": ["match", "mismatch", "other", None]})
    out = apply_column_map(frame, [
        {"as": "Kết quả", "from": "_match", "map": {"match": "khớp", "mismatch": "lệch"}},
        {"as": "Thô", "from": "_match"}])
    assert list(out["Kết quả"])[:3] == ["khớp", "lệch", "other"] and out["Kết quả"][3] is None
    assert list(out["Thô"])[:3] == ["match", "mismatch", "other"]
    assert list(frame["_match"])[:2] == ["match", "mismatch"]


def test_the_intake_projection_passes_the_wording_through_to_the_report():
    from services.runtime.ai._intake_build_parts import _output_projection

    names, cmap = _output_projection([
        "Mã", {"name": "Kết quả", "from": "_match", "map": {"match": "khớp"}},
        {"name": "STT", "row_number": 1}])
    assert names == ["Mã", "Kết quả", "STT"]
    assert cmap == [{"as": "Kết quả", "from": "_match", "map": {"match": "khớp"}},
                    {"as": "STT", "row_number": 1}]


@pytest.mark.parametrize("params", [
    {"format": "xlsx", "columns": _COLS, "column_map": _MAP},  # legacy frame path
    {"deliverables": [{"channel": "download", "format": "csv", "filename": "x.csv"}],
     "columns": _COLS, "column_map": _MAP},                   # deliverables path
])
def test_report_op_projects_in_the_requested_order(params):
    art = asyncio.run(report.execute(params, _frame(), OpContext(expr=ExprEngine())))
    assert art.columns == _COLS
    assert list(art.frame["STT"]) == [1, 2, 3]


def test_column_gate_reads_the_source_not_the_built_names():
    chain = [{"kind": "report", "params": {"columns": _COLS, "column_map": _MAP}}]
    assert unresolved_columns(chain, ["Mail", "Inside Thuốc"]) == []
    # The ``from`` column is still a real reference — a phantom source is flagged.
    assert "Inside Thuốc" in unresolved_columns(chain, ["Mail"])


def test_builder_turns_output_column_objects_into_a_report_column_map():
    from services.runtime.ai.intake_builder import build_from_mapped

    intake = {
        "sources": [{"name": "A", "kind": "file", "role": "input"}],
        "transforms": [{"op": "filter", "from_ref": "A", "params": {
            "mode": "keep", "match": "all", "conditions": [{"column": "Mail", "op": "!=", "value": ""}]}}],
        "output": [{"name": "Biểu mẫu", "format": "xlsx", "columns": [
            {"name": "STT", "row_number": 1}, "Mail",
            {"name": "Mã nhân viên", "from": "Inside Thuốc"},
            {"name": "Note lý do", "value": "Phụ cấp giờ công tăng ca"},
        ]}],
    }
    mapped = {"mapped": [{"element_ref": r, "unknown": False} for r in ("sources[0]", "transforms[0]")]}
    res = build_from_mapped(intake, mapped, tenant_id="fptshop", name="Tăng ca")
    assert res.get("ok") is True, res.get("issues")
    steps = res["definition"]["steps"]
    rep = next(op for s in steps
               for op in ((s.get("config") or {}).get("skill_spec") or {}).get("operations") or []
               if op.get("kind") == "report")
    assert rep["params"]["columns"] == _COLS
    assert rep["params"]["column_map"] == _MAP


# ── unpivot ``value_vars`` placeholder ("every remaining column") ───────────────
@pytest.mark.parametrize("vv", ["*", "<tất cả cột ngày từ cột D trở đi>", ["*"], "all", "Tất cả"])
def test_unpivot_wildcard_value_vars_lowers_to_the_op_default(vv):
    from services.runtime.ai._intake_build_transforms import _build_transform_op

    op, issue = _build_transform_op("op_u", "unpivot", {"id_vars": ["Mail"], "value_vars": vv,
                                     "var_name": "Ngày", "value_name": "Khung giờ"}, ["src"])
    assert issue is None
    assert "value_vars" not in op["params"]
    chain = [{"kind": "unpivot", "params": {"id_vars": ["Mail"], "value_vars": vv}}]
    assert unresolved_columns(chain, ["Mail", "T3 01/09/2026"]) == []


def test_unpivot_real_value_vars_are_kept():
    from services.runtime.ai._intake_build_transforms import _build_transform_op

    op, _ = _build_transform_op("op_u", "unpivot", {"id_vars": ["Mail"], "value_vars": ["T3", "*"]}, ["src"])
    assert op["params"]["value_vars"] == ["T3"]
