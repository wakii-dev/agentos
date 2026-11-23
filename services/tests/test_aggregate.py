"""Tests for the ``aggregate`` operation — the 7th first-class kind (spec R-03,
Open-Q7).

Covers: group-by sum/count/mean correctness; multi-key grouping; global
aggregation (empty group_by -> single row); determinism (sorted group keys);
every supported func; fail-closed behavior (unknown func, absent column, malformed
params); validator acceptance + rejection; and an end-to-end interpreter run.
"""

import asyncio

import pandas as pd
import pytest

from services.runtime.operations import OperationError, aggregate, known_kinds
from services.runtime.operations.base import OpContext
from services.runtime.specs.expr_engine import ExprEngine
from services.runtime.specs.interpreter import Interpreter
from services.runtime.specs.validator import validate_skill_spec


def _ctx() -> OpContext:
    return OpContext(expr=ExprEngine())


def _run(params, data):
    return asyncio.run(aggregate.execute(params, data, _ctx()))


def _sample() -> pd.DataFrame:
    return pd.DataFrame(
        {
            "grp": ["b", "a", "b", "a", "b"],
            "amount": [10.0, 5.0, 20.0, 15.0, 30.0],
            "tag": ["x", "y", "x", "z", "x"],
        }
    )


# ── Registry ──────────────────────────────────────────────────────────────────

def test_aggregate_is_registered_as_seventh_kind():
    kinds = known_kinds()
    # The 7 built-in kinds must all be present. Use a subset check, not an exact
    # count: the operation REGISTRY is process-global and other tests may register
    # extra kinds (e.g. iteration's "entity_gate"), so an `== 7` assertion is
    # order-dependent. The 7 built-ins are the contract.
    builtin = {"merge", "transform", "reconcile", "detect", "report", "fetch", "aggregate"}
    assert builtin <= set(kinds), sorted(set(builtin) - set(kinds))


# ── Correctness ───────────────────────────────────────────────────────────────

def test_group_by_sum():
    out = _run(
        {"group_by": ["grp"], "aggregations": [{"field": "amount", "func": "sum", "as": "total"}]},
        _sample(),
    )
    # Group keys are sorted deterministically: a before b.
    assert out["grp"].tolist() == ["a", "b"]
    assert out["total"].tolist() == [20.0, 60.0]
    assert list(out.columns) == ["grp", "total"]


def test_group_by_count_and_mean_multi_aggregation():
    out = _run(
        {
            "group_by": ["grp"],
            "aggregations": [
                {"field": "amount", "func": "count", "as": "n"},
                {"field": "amount", "func": "mean", "as": "avg"},
            ],
        },
        _sample(),
    )
    assert out["grp"].tolist() == ["a", "b"]
    assert out["n"].tolist() == [2, 3]
    assert out["avg"].tolist() == [10.0, 20.0]
    # Declared aggregation order preserved.
    assert list(out.columns) == ["grp", "n", "avg"]


def test_nunique_min_max_first_last():
    out = _run(
        {
            "group_by": ["grp"],
            "aggregations": [
                {"field": "tag", "func": "nunique", "as": "tags"},
                {"field": "amount", "func": "min", "as": "lo"},
                {"field": "amount", "func": "max", "as": "hi"},
                {"field": "tag", "func": "first", "as": "first_tag"},
                {"field": "tag", "func": "last", "as": "last_tag"},
            ],
        },
        _sample(),
    )
    by = out.set_index("grp")
    assert by.loc["a", "tags"] == 2 and by.loc["b", "tags"] == 1
    assert by.loc["a", "lo"] == 5.0 and by.loc["a", "hi"] == 15.0
    assert by.loc["b", "first_tag"] == "x" and by.loc["b", "last_tag"] == "x"


def test_multi_key_group_by():
    df = pd.DataFrame(
        {
            "region": ["north", "north", "south", "south"],
            "kind": ["a", "a", "a", "b"],
            "val": [1.0, 2.0, 3.0, 4.0],
        }
    )
    out = _run(
        {"group_by": ["region", "kind"], "aggregations": [{"field": "val", "func": "sum", "as": "s"}]},
        df,
    )
    assert list(out.columns) == ["region", "kind", "s"]
    # Sorted by (region, kind): (north,a), (south,a), (south,b).
    assert out[["region", "kind"]].values.tolist() == [["north", "a"], ["south", "a"], ["south", "b"]]
    assert out["s"].tolist() == [3.0, 3.0, 4.0]


def test_global_aggregation_empty_group_by_single_row():
    out = _run(
        {
            "group_by": [],
            "aggregations": [
                {"field": "amount", "func": "sum", "as": "grand_total"},
                {"field": "grp", "func": "count", "as": "rows"},
            ],
        },
        _sample(),
    )
    assert len(out) == 1
    assert list(out.columns) == ["grand_total", "rows"]
    assert out.loc[0, "grand_total"] == 80.0
    assert out.loc[0, "rows"] == 5


def test_deterministic_repeated_runs():
    params = {"group_by": ["grp"], "aggregations": [{"field": "amount", "func": "sum", "as": "t"}]}
    a = _run(params, _sample())
    b = _run(params, _sample())
    pd.testing.assert_frame_equal(a, b)


# ── Fail-closed ───────────────────────────────────────────────────────────────

def test_missing_group_by_raises():
    with pytest.raises(OperationError):
        _run({"aggregations": [{"field": "amount", "func": "sum", "as": "t"}]}, _sample())


def test_missing_aggregations_raises():
    with pytest.raises(OperationError):
        _run({"group_by": ["grp"]}, _sample())


def test_empty_aggregations_raises():
    with pytest.raises(OperationError):
        _run({"group_by": ["grp"], "aggregations": []}, _sample())


def test_unknown_func_raises():
    with pytest.raises(OperationError) as exc:
        _run({"group_by": ["grp"], "aggregations": [{"field": "amount", "func": "median", "as": "m"}]}, _sample())
    assert "median" in str(exc.value)


def test_absent_group_by_column_raises():
    with pytest.raises(OperationError):
        _run({"group_by": ["nope"], "aggregations": [{"field": "amount", "func": "sum", "as": "t"}]}, _sample())


def test_absent_aggregation_field_raises():
    with pytest.raises(OperationError):
        _run({"group_by": ["grp"], "aggregations": [{"field": "nope", "func": "sum", "as": "t"}]}, _sample())


def test_aggregation_missing_as_raises():
    with pytest.raises(OperationError):
        _run({"group_by": ["grp"], "aggregations": [{"field": "amount", "func": "sum"}]}, _sample())


def test_duplicate_output_name_raises():
    with pytest.raises(OperationError):
        _run(
            {
                "group_by": ["grp"],
                "aggregations": [
                    {"field": "amount", "func": "sum", "as": "t"},
                    {"field": "amount", "func": "count", "as": "t"},
                ],
            },
            _sample(),
        )


def test_non_dataframe_input_raises():
    with pytest.raises(OperationError):
        _run({"group_by": [], "aggregations": [{"field": "x", "func": "sum", "as": "t"}]}, [1, 2, 3])


def test_as_name_colliding_with_group_key_raises():
    # An aggregation output named the same as a group key would make pandas
    # silently overwrite the key column with the aggregated value (key labels lost).
    with pytest.raises(OperationError) as exc:
        _run(
            {"group_by": ["grp"], "aggregations": [{"field": "amount", "func": "sum", "as": "grp"}]},
            _sample(),
        )
    assert "grp" in str(exc.value)


def test_duplicate_group_by_keys_raises():
    # ['grp', 'grp'] — pandas collapses to one column, masking a malformed grouping.
    with pytest.raises(OperationError):
        _run(
            {"group_by": ["grp", "grp"], "aggregations": [{"field": "amount", "func": "sum", "as": "t"}]},
            _sample(),
        )


def test_non_string_group_by_key_raises():
    with pytest.raises(OperationError):
        _run(
            {"group_by": [123], "aggregations": [{"field": "amount", "func": "sum", "as": "t"}]},
            _sample(),
        )


def test_empty_input_global_aggregation_yields_single_row():
    # A global aggregation over an EMPTY frame still yields exactly one row (sum=0,
    # count=0) — deterministic, no crash, no silent drop.
    empty = pd.DataFrame({"amount": pd.Series([], dtype=float), "grp": pd.Series([], dtype=object)})
    out = _run(
        {"group_by": [], "aggregations": [
            {"field": "amount", "func": "sum", "as": "s"},
            {"field": "amount", "func": "count", "as": "n"},
        ]},
        empty,
    )
    assert len(out) == 1
    assert out.loc[0, "s"] == 0.0
    assert out.loc[0, "n"] == 0


def test_null_group_key_is_kept_not_dropped():
    # dropna=False: a null group key is a real fact, never silently dropped.
    df = pd.DataFrame({"grp": ["a", None, "a"], "v": [1.0, 2.0, 3.0]})
    out = _run({"group_by": ["grp"], "aggregations": [{"field": "v", "func": "sum", "as": "s"}]}, df)
    assert len(out) == 2  # 'a' group + null group
    assert out["v" if "v" in out.columns else "s"].sum() == 6.0


def test_validator_rejects_duplicate_group_by_keys():
    spec = _aggregate_spec(
        {"group_by": ["grp", "grp"], "aggregations": [{"field": "amount", "func": "sum", "as": "t"}]}
    )
    result = validate_skill_spec(spec)
    assert not result.ok
    assert "schema" in {e.code for e in result.errors}


# ── Validator ─────────────────────────────────────────────────────────────────

def _aggregate_spec(params: dict) -> dict:
    return {
        "skill_id": "an_agg_001",
        "name": "An Tổng",
        "skill_type": "transform",
        "mission": "Tổng hợp số liệu theo nhóm.",
        "inputs": [{"name": "rows", "type": "table", "source": "skill"}],
        "outputs": [{"name": "summary", "type": "table"}],
        "operations": [
            {"id": "op_agg", "kind": "aggregate", "input_ref": "rows", "params": params}
        ],
        "acceptance_criteria": [
            {"id": "AC-1", "kind": "output_schema", "expect": "summary matches schema"}
        ],
        "code_gen": {"escape_hatch": False, "custom_python": None},
        "provenance": {"source_br": [], "generated_by": "test", "confidence": 1.0},
        "version": 1,
    }


def test_validator_accepts_aggregate_op():
    spec = _aggregate_spec(
        {"group_by": ["grp"], "aggregations": [{"field": "amount", "func": "sum", "as": "total"}]}
    )
    result = validate_skill_spec(spec)
    assert result.ok, [str(e) for e in result.errors]


def test_validator_rejects_aggregate_missing_aggregations():
    spec = _aggregate_spec({"group_by": ["grp"]})
    result = validate_skill_spec(spec)
    assert not result.ok
    assert "schema" in {e.code for e in result.errors}


def test_validator_rejects_aggregate_unknown_func():
    spec = _aggregate_spec(
        {"group_by": ["grp"], "aggregations": [{"field": "amount", "func": "median", "as": "m"}]}
    )
    result = validate_skill_spec(spec)
    assert not result.ok
    assert "schema" in {e.code for e in result.errors}


def test_validator_rejects_aggregate_extra_property():
    spec = _aggregate_spec(
        {
            "group_by": ["grp"],
            "aggregations": [{"field": "amount", "func": "sum", "as": "t"}],
            "surprise": True,
        }
    )
    result = validate_skill_spec(spec)
    assert not result.ok
    assert "schema" in {e.code for e in result.errors}


# ── Interpreter end-to-end ────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_interpreter_runs_aggregate_end_to_end():
    spec = _aggregate_spec(
        {"group_by": ["grp"], "aggregations": [{"field": "amount", "func": "sum", "as": "total"}]}
    )
    res = await Interpreter().run_skill_spec(spec, {"rows": _sample()})
    out = res.op_outputs["op_agg"]
    assert out["grp"].tolist() == ["a", "b"]
    assert out["total"].tolist() == [20.0, 60.0]
    # Primary declared output maps to the terminal op.
    assert res.outputs["summary"]["total"].tolist() == [20.0, 60.0]


# ── join_unique + sort_groups (hr-16-work-assignment-decision R-22, #2343) ────

def test_join_unique_keeps_distinct_values_in_first_seen_order_one_per_line():
    frame = pd.DataFrame({"k": ["a", "a", "a", "b"],
                          "v": ["Điều dưỡng", "Dược sĩ", "Điều dưỡng", None]})
    out = _run({"group_by": ["k"],
                "aggregations": [{"field": "v", "func": "join_unique", "as": "all"}]}, frame)
    assert out["all"].tolist() == ["Điều dưỡng\nDược sĩ", ""]  # blanks skipped, never "None"


def test_sort_groups_false_keeps_groups_in_first_seen_order():
    frame = pd.DataFrame({"k": ["b", "a", "b"], "n": [1, 2, 3]})
    params = {"group_by": ["k"], "aggregations": [{"field": "n", "func": "sum", "as": "t"}]}
    assert _run(params, frame)["k"].tolist() == ["a", "b"]  # default: sorted keys
    assert _run({**params, "sort_groups": False}, frame)["k"].tolist() == ["b", "a"]
