"""Tests for the ``unpivot`` operation — wide-to-long reshape (pandas ``melt``),
the inverse of ``pivot``.

Covers: a basic wide-to-long melt with the ``value_vars`` default; explicit
``value_vars`` (order-preserving); ``dropna`` behavior (NaN vs empty-string); custom
``var_name`` / ``value_name``; the schedule fixture the generic op unlocks (Mã NV +
7 day columns → long with header retained); determinism (repeat runs identical, order
preserved); validator acceptance + rejection; an interpreter end-to-end run; and the
fail-closed paths (missing column, role overlap, name collision, non-DataFrame,
non-list params, empty value_vars).
"""

import asyncio

import numpy as np
import pandas as pd
import pytest

from services.runtime.operations import OperationError, known_kinds, unpivot
from services.runtime.operations.base import OpContext
from services.runtime.specs.expr_engine import ExprEngine
from services.runtime.specs.interpreter import Interpreter
from services.runtime.specs.validator import validate_skill_spec


def _ctx() -> OpContext:
    return OpContext(expr=ExprEngine())


def _run(params, data):
    return asyncio.run(unpivot.execute(params, data, _ctx()))


def _wide_schedule() -> pd.DataFrame:
    """The canonical wide schedule shape — the fixture that motivated this op."""
    return pd.DataFrame(
        {
            "Mã NV": ["E1", "E2", "E3"],
            "Thứ 2 06/07/2026": ["Ca 1", "Ca 2", np.nan],
            "Thứ 3 07/07/2026": ["Ca 3", "Off", "HC"],
            "Thứ 4 08/07/2026": ["Ca 1", np.nan, "Ca 2"],
        }
    )


# ── Registry ──────────────────────────────────────────────────────────────────

def test_unpivot_is_registered():
    assert "unpivot" in set(known_kinds())


# ── Basic melt ────────────────────────────────────────────────────────────────

def test_default_value_vars_uses_remaining_columns_in_order():
    # value_vars omitted → every column NOT in id_vars, IN THE FRAME'S DECLARED ORDER
    # (Thứ 2 → Thứ 3 → Thứ 4). The order is authoring intent, not sorted.
    df = _wide_schedule()
    out = _run(
        {
            "id_vars": ["Mã NV"],
            "var_name": "Ngày",
            "value_name": "Ca",
        },
        df,
    )
    assert list(out.columns) == ["Mã NV", "Ngày", "Ca"]
    # 3 employees × 3 day columns = 9 wide cells; 2 are NaN, dropna default true → 7 rows.
    assert len(out) == 7
    # Employee 1 has all three shifts, in day-column order.
    e1 = out[out["Mã NV"] == "E1"].reset_index(drop=True)
    assert e1["Ngày"].tolist() == [
        "Thứ 2 06/07/2026",
        "Thứ 3 07/07/2026",
        "Thứ 4 08/07/2026",
    ]
    assert e1["Ca"].tolist() == ["Ca 1", "Ca 3", "Ca 1"]


def test_explicit_value_vars_preserves_declared_order():
    # Author reorders the value_vars (Thứ 4 BEFORE Thứ 2) — the op must preserve that
    # exact order (NOT sort alphabetically, NOT fall back to frame order).
    df = _wide_schedule()
    out = _run(
        {
            "id_vars": ["Mã NV"],
            "value_vars": ["Thứ 4 08/07/2026", "Thứ 2 06/07/2026"],
            "var_name": "Ngày",
            "value_name": "Ca",
        },
        df,
    )
    e1 = out[out["Mã NV"] == "E1"].reset_index(drop=True)
    assert e1["Ngày"].tolist() == ["Thứ 4 08/07/2026", "Thứ 2 06/07/2026"]
    # Only the two selected day-columns are unpivoted (Thứ 3 dropped from output).
    assert set(out["Ngày"].unique()) == {"Thứ 4 08/07/2026", "Thứ 2 06/07/2026"}


def test_default_var_and_value_name_when_absent():
    df = pd.DataFrame({"k": [1, 2], "a": [10, 20], "b": [30, 40]})
    out = _run({"id_vars": ["k"]}, df)
    # Defaults: "variable" and "value".
    assert list(out.columns) == ["k", "variable", "value"]
    assert len(out) == 4


# ── dropna semantics ──────────────────────────────────────────────────────────

def test_dropna_true_drops_nan_only_not_empty_string():
    # dropna targets NaN; explicit empty-string cells ("Off", "") are domain filters —
    # a follow-up transform.drop_rows handles them so unpivot stays generic.
    df = pd.DataFrame(
        {
            "id": ["A", "B", "C"],
            "d1": [np.nan, "", "x"],
        }
    )
    out = _run({"id_vars": ["id"], "var_name": "col", "value_name": "v"}, df)
    # A's NaN dropped; B's empty-string KEPT (a legitimate value in some domains).
    assert out["id"].tolist() == ["B", "C"]
    assert out["v"].tolist() == ["", "x"]


def test_dropna_false_keeps_nan_rows():
    df = pd.DataFrame({"id": ["A"], "d1": [np.nan]})
    out = _run(
        {"id_vars": ["id"], "var_name": "col", "value_name": "v", "dropna": False}, df
    )
    assert len(out) == 1
    assert out["id"].tolist() == ["A"]
    assert pd.isna(out["v"].iloc[0])


# ── Row index reset (determinism) ────────────────────────────────────────────

def test_output_row_index_is_reset_range_index():
    df = _wide_schedule()
    out = _run({"id_vars": ["Mã NV"], "var_name": "d", "value_name": "s"}, df)
    # A stable RangeIndex 0..n-1 — no residual index leaked from the dropna filter.
    assert list(out.index) == list(range(len(out)))


# ── Determinism ────────────────────────────────────────────────────────────────

def test_deterministic_repeated_runs():
    df = _wide_schedule()
    params = {"id_vars": ["Mã NV"], "var_name": "Ngày", "value_name": "Ca"}
    a = _run(params, df)
    b = _run(params, df)
    pd.testing.assert_frame_equal(a, b)


# ── Fail-closed ────────────────────────────────────────────────────────────────

def test_missing_id_vars_column_raises():
    with pytest.raises(OperationError) as exc:
        _run({"id_vars": ["nope"]}, _wide_schedule())
    assert "nope" in str(exc.value)


def test_missing_value_vars_column_raises():
    with pytest.raises(OperationError) as exc:
        _run({"id_vars": ["Mã NV"], "value_vars": ["nope"]}, _wide_schedule())
    assert "nope" in str(exc.value)


def test_id_var_and_value_var_overlap_raises():
    with pytest.raises(OperationError) as exc:
        _run(
            {
                "id_vars": ["Mã NV", "Thứ 2 06/07/2026"],
                "value_vars": ["Thứ 2 06/07/2026", "Thứ 3 07/07/2026"],
            },
            _wide_schedule(),
        )
    assert "Thứ 2 06/07/2026" in str(exc.value)


def test_var_name_collides_with_id_var_raises():
    with pytest.raises(OperationError) as exc:
        _run(
            {"id_vars": ["Mã NV"], "var_name": "Mã NV", "value_name": "v"},
            _wide_schedule(),
        )
    assert "Mã NV" in str(exc.value)


def test_value_name_collides_with_id_var_raises():
    with pytest.raises(OperationError):
        _run(
            {"id_vars": ["Mã NV"], "var_name": "d", "value_name": "Mã NV"},
            _wide_schedule(),
        )


def test_var_name_equals_value_name_raises():
    with pytest.raises(OperationError):
        _run(
            {"id_vars": ["Mã NV"], "var_name": "same", "value_name": "same"},
            _wide_schedule(),
        )


def test_missing_id_vars_param_raises():
    with pytest.raises(OperationError):
        _run({}, _wide_schedule())


def test_empty_id_vars_list_raises():
    # A present-but-EMPTY id_vars must fail-closed at the OP level (not only via the
    # schema/validator): melting with no identifier folds every column and destroys row
    # identity. Guards a direct execute() that bypasses validate_skill_spec.
    with pytest.raises(OperationError) as exc:
        _run({"id_vars": []}, _wide_schedule())
    assert "non-empty" in str(exc.value)


def test_non_list_id_vars_raises():
    with pytest.raises(OperationError):
        _run({"id_vars": "Mã NV"}, _wide_schedule())


def test_empty_string_in_id_vars_raises():
    with pytest.raises(OperationError):
        _run({"id_vars": ["Mã NV", ""]}, _wide_schedule())


def test_duplicate_id_vars_raises():
    with pytest.raises(OperationError):
        _run({"id_vars": ["Mã NV", "Mã NV"]}, _wide_schedule())


def test_non_dataframe_input_raises():
    with pytest.raises(OperationError):
        _run({"id_vars": ["Mã NV"]}, [1, 2, 3])


def test_no_value_columns_to_melt_raises():
    # A frame with only id columns and no other columns → empty pivot, no shape.
    df = pd.DataFrame({"id": ["A", "B"]})
    with pytest.raises(OperationError):
        _run({"id_vars": ["id"]}, df)


def test_dropna_wrong_type_raises():
    with pytest.raises(OperationError):
        _run({"id_vars": ["Mã NV"], "dropna": "true"}, _wide_schedule())


# ── Validator ──────────────────────────────────────────────────────────────────

def _unpivot_spec(params: dict) -> dict:
    return {
        "skill_id": "an_bung_bang_001",
        "name": "An Bung Bảng",
        "skill_type": "transform",
        "mission": "Bung bảng rộng (lịch tuần) thành bảng dọc: mỗi dòng một cặp Mã NV × Ngày.",
        "inputs": [{"name": "wide", "type": "table", "source": "skill"}],
        "outputs": [{"name": "long", "type": "table"}],
        "operations": [
            {"id": "op_unpivot", "kind": "unpivot", "input_ref": "wide", "params": params}
        ],
        "acceptance_criteria": [
            {"id": "AC-1", "kind": "output_schema", "expect": "long matches schema"}
        ],
        "code_gen": {"escape_hatch": False, "custom_python": None},
        "provenance": {"source_br": [], "generated_by": "test", "confidence": 1.0},
        "version": 1,
    }


def test_validator_accepts_unpivot_op():
    spec = _unpivot_spec(
        {"id_vars": ["Mã NV"], "var_name": "Ngày", "value_name": "Ca", "dropna": True}
    )
    result = validate_skill_spec(spec)
    assert result.ok, [str(e) for e in result.errors]


def test_validator_rejects_unpivot_missing_id_vars():
    spec = _unpivot_spec({"var_name": "Ngày", "value_name": "Ca"})
    result = validate_skill_spec(spec)
    assert not result.ok
    assert "schema" in {e.code for e in result.errors}


def test_validator_rejects_unpivot_empty_id_vars():
    spec = _unpivot_spec({"id_vars": [], "var_name": "Ngày", "value_name": "Ca"})
    result = validate_skill_spec(spec)
    assert not result.ok
    assert "schema" in {e.code for e in result.errors}


def test_validator_rejects_unpivot_extra_property():
    spec = _unpivot_spec({"id_vars": ["Mã NV"], "surprise": True})
    result = validate_skill_spec(spec)
    assert not result.ok
    assert "schema" in {e.code for e in result.errors}


# ── Interpreter end-to-end ──────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_interpreter_runs_unpivot_end_to_end():
    spec = _unpivot_spec(
        {
            "id_vars": ["Mã NV"],
            "var_name": "Ngày",
            "value_name": "Ca",
            "dropna": True,
        }
    )
    res = await Interpreter().run_skill_spec(spec, {"wide": _wide_schedule()})
    out = res.op_outputs["op_unpivot"]
    assert list(out.columns) == ["Mã NV", "Ngày", "Ca"]
    # Same row count as the direct-call path.
    assert len(out) == 7
    # Primary declared output maps to the terminal op.
    assert list(res.outputs["long"].columns) == ["Mã NV", "Ngày", "Ca"]
