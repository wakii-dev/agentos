"""Tests for the ``pivot`` operation — pandas ``pivot_table`` cross-tab flattened to
a flat-column frame (đối-soát / báo cáo domain capability).

Covers: a basic cross-tab; deterministic flat column naming (single + multi value /
multi column-key); index-only and columns-only pivots; every aggfunc; determinism
(repeat runs identical, sorted columns); validator acceptance + rejection; an
interpreter end-to-end run; and the fail-closed paths (missing column, unknown
aggfunc, both index+columns empty, non-DataFrame, duplicate / mis-roled keys).
"""

import asyncio

import pandas as pd
import pytest

from services.runtime.operations import OperationError, known_kinds, pivot
from services.runtime.operations.base import OpContext
from services.runtime.specs.expr_engine import ExprEngine
from services.runtime.specs.interpreter import Interpreter
from services.runtime.specs.validator import validate_skill_spec


def _ctx() -> OpContext:
    return OpContext(expr=ExprEngine())


def _run(params, data):
    return asyncio.run(pivot.execute(params, data, _ctx()))


def _sales() -> pd.DataFrame:
    # store × month sales — the canonical "doanh thu theo cửa hàng × tháng" cross-tab.
    return pd.DataFrame(
        {
            "store": ["HN", "HN", "HCM", "HCM", "HN", "HCM"],
            "month": ["1", "2", "1", "2", "1", "1"],
            "revenue": [10.0, 20.0, 30.0, 40.0, 5.0, 15.0],
            "units": [1, 2, 3, 4, 1, 2],
        }
    )


# ── Registry ──────────────────────────────────────────────────────────────────

def test_pivot_is_registered():
    assert "pivot" in set(known_kinds())


# ── Basic cross-tab + flat columns ──────────────────────────────────────────────

def test_basic_cross_tab_flat_columns():
    # index=store, columns=month, values=revenue, sum → a 2×(index+months) wide frame.
    out = _run(
        {"index": ["store"], "columns": ["month"], "values": ["revenue"], "aggfunc": "sum"},
        _sales(),
    )
    # Single value + single columns-key → the spread columns are JUST the month values,
    # flat (no MultiIndex), the store key leads, and the spread columns are SORTED.
    assert list(out.columns) == ["store", "1", "2"]
    # Rows sorted by the (single) index key: HCM before HN.
    assert out["store"].tolist() == ["HCM", "HN"]
    # HN month-1 = 10 + 5 = 15; HN month-2 = 20. HCM month-1 = 30 + 15 = 45; month-2 = 40.
    by = out.set_index("store")
    assert by.loc["HN", "1"] == 15.0 and by.loc["HN", "2"] == 20.0
    assert by.loc["HCM", "1"] == 45.0 and by.loc["HCM", "2"] == 40.0
    # No residual MultiIndex / column-axis name leaked into the flat frame.
    assert out.columns.name is None
    assert all(isinstance(c, str) for c in out.columns)


def test_multi_value_prefixes_columns():
    # Two measures → the value field PREFIXES each flattened column to disambiguate.
    out = _run(
        {"index": ["store"], "columns": ["month"], "values": ["revenue", "units"], "aggfunc": "sum"},
        _sales(),
    )
    # revenue__1, revenue__2, units__1, units__2 (sorted) + the leading store key.
    assert list(out.columns) == ["store", "revenue__1", "revenue__2", "units__1", "units__2"]
    by = out.set_index("store")
    assert by.loc["HN", "revenue__1"] == 15.0
    assert by.loc["HCM", "units__1"] == 3 + 2  # two HCM month-1 rows: 3 + 2 = 5


def test_multi_column_keys_joined_deterministically():
    df = pd.DataFrame(
        {
            "store": ["HN", "HN", "HCM"],
            "month": ["1", "1", "1"],
            "channel": ["web", "shop", "web"],
            "revenue": [10.0, 20.0, 30.0],
        }
    )
    out = _run(
        {"index": ["store"], "columns": ["month", "channel"], "values": ["revenue"], "aggfunc": "sum"},
        df,
    )
    # Single value + two columns-keys → "<month>__<channel>", sorted.
    assert list(out.columns) == ["store", "1__shop", "1__web"]
    by = out.set_index("store")
    assert by.loc["HN", "1__web"] == 10.0 and by.loc["HN", "1__shop"] == 20.0
    assert by.loc["HCM", "1__web"] == 30.0


def test_index_only_pivot_aggregates_per_key():
    # columns empty → a long group-by-like frame (index keys + one column per value).
    out = _run(
        {"index": ["store"], "values": ["revenue"], "aggfunc": "sum"},
        _sales(),
    )
    assert list(out.columns) == ["store", "revenue"]
    by = out.set_index("store")
    assert by.loc["HN", "revenue"] == 35.0 and by.loc["HCM", "revenue"] == 85.0


def test_columns_only_pivot_single_row():
    # index empty → a single-row wide frame (one cell per spread-key value).
    out = _run(
        {"columns": ["month"], "values": ["revenue"], "aggfunc": "sum"},
        _sales(),
    )
    assert len(out) == 1
    assert list(out.columns) == ["1", "2"]
    assert out.loc[0, "1"] == 60.0 and out.loc[0, "2"] == 60.0


def test_aggfunc_count_and_mean():
    cnt = _run(
        {"index": ["store"], "columns": ["month"], "values": ["units"], "aggfunc": "count"},
        _sales(),
    )
    by = cnt.set_index("store")
    assert by.loc["HN", "1"] == 2  # two HN month-1 rows
    avg = _run(
        {"index": ["store"], "columns": ["month"], "values": ["revenue"], "aggfunc": "mean"},
        _sales(),
    )
    by_avg = avg.set_index("store")
    assert by_avg.loc["HN", "1"] == 7.5  # (10 + 5) / 2


# ── Determinism ────────────────────────────────────────────────────────────────

def test_deterministic_repeated_runs():
    params = {"index": ["store"], "columns": ["month"], "values": ["revenue"], "aggfunc": "sum"}
    a = _run(params, _sales())
    b = _run(params, _sales())
    pd.testing.assert_frame_equal(a, b)


def test_column_order_is_sorted_regardless_of_input_order():
    # Same data, month values arriving in a different row order → identical sorted columns.
    df1 = _sales()
    df2 = _sales().iloc[::-1].reset_index(drop=True)
    params = {"index": ["store"], "columns": ["month"], "values": ["revenue"], "aggfunc": "sum"}
    a = _run(params, df1)
    b = _run(params, df2)
    assert list(a.columns) == list(b.columns) == ["store", "1", "2"]
    pd.testing.assert_frame_equal(a, b)


# ── Fail-closed ────────────────────────────────────────────────────────────────

def test_missing_index_column_raises():
    with pytest.raises(OperationError) as exc:
        _run({"index": ["nope"], "columns": ["month"], "values": ["revenue"]}, _sales())
    assert "nope" in str(exc.value)


def test_missing_columns_column_raises():
    with pytest.raises(OperationError) as exc:
        _run({"index": ["store"], "columns": ["nope"], "values": ["revenue"]}, _sales())
    assert "nope" in str(exc.value)


def test_missing_values_column_raises():
    with pytest.raises(OperationError) as exc:
        _run({"index": ["store"], "columns": ["month"], "values": ["nope"]}, _sales())
    assert "nope" in str(exc.value)


def test_unknown_aggfunc_raises():
    with pytest.raises(OperationError) as exc:
        _run(
            {"index": ["store"], "columns": ["month"], "values": ["revenue"], "aggfunc": "stdev"},
            _sales(),
        )
    assert "stdev" in str(exc.value)


def test_both_index_and_columns_empty_raises():
    with pytest.raises(OperationError):
        _run({"index": [], "columns": [], "values": ["revenue"]}, _sales())


def test_non_dataframe_input_raises():
    with pytest.raises(OperationError):
        _run({"index": ["store"], "columns": ["month"], "values": ["revenue"]}, [1, 2, 3])


def test_non_list_index_raises():
    with pytest.raises(OperationError):
        _run({"index": "store", "columns": ["month"], "values": ["revenue"]}, _sales())


def test_duplicate_index_key_raises():
    with pytest.raises(OperationError):
        _run({"index": ["store", "store"], "columns": ["month"], "values": ["revenue"]}, _sales())


def test_column_in_two_roles_raises():
    # 'store' as both index and columns is an ambiguous pivot — fail-closed.
    with pytest.raises(OperationError) as exc:
        _run({"index": ["store"], "columns": ["store"], "values": ["revenue"]}, _sales())
    assert "store" in str(exc.value)


def test_non_string_aggfunc_raises():
    with pytest.raises(OperationError):
        _run({"index": ["store"], "columns": ["month"], "values": ["revenue"], "aggfunc": 123}, _sales())


def test_mean_over_non_numeric_fails_closed():
    # mean over a string measure raises in pandas (no numeric reduction) → surfaced as a
    # precise OperationError, never a crash that escapes the op. (``sum`` over strings is
    # legal concatenation in pandas, so ``mean`` is the genuine non-numeric failure.)
    df = pd.DataFrame({"k": ["a", "b"], "c": ["x", "y"], "txt": ["p", "q"]})
    with pytest.raises(OperationError):
        _run({"index": ["k"], "columns": ["c"], "values": ["txt"], "aggfunc": "mean"}, df)


# ── Validator ──────────────────────────────────────────────────────────────────

def _pivot_spec(params: dict) -> dict:
    return {
        "skill_id": "an_pivot_001",
        "name": "An Xoay",
        "skill_type": "transform",
        "mission": "Xoay bảng chéo doanh thu theo cửa hàng × tháng.",
        "inputs": [{"name": "rows", "type": "table", "source": "skill"}],
        "outputs": [{"name": "crosstab", "type": "table"}],
        "operations": [
            {"id": "op_pivot", "kind": "pivot", "input_ref": "rows", "params": params}
        ],
        "acceptance_criteria": [
            {"id": "AC-1", "kind": "output_schema", "expect": "crosstab matches schema"}
        ],
        "code_gen": {"escape_hatch": False, "custom_python": None},
        "provenance": {"source_br": [], "generated_by": "test", "confidence": 1.0},
        "version": 1,
    }


def test_validator_accepts_pivot_op():
    spec = _pivot_spec({"index": ["store"], "columns": ["month"], "values": ["revenue"], "aggfunc": "sum"})
    result = validate_skill_spec(spec)
    assert result.ok, [str(e) for e in result.errors]


def test_validator_rejects_pivot_no_index_or_columns():
    spec = _pivot_spec({"values": ["revenue"], "aggfunc": "sum"})
    result = validate_skill_spec(spec)
    assert not result.ok
    assert "schema" in {e.code for e in result.errors}


def test_validator_rejects_pivot_unknown_aggfunc():
    spec = _pivot_spec({"index": ["store"], "columns": ["month"], "aggfunc": "stdev"})
    result = validate_skill_spec(spec)
    assert not result.ok
    assert "schema" in {e.code for e in result.errors}


def test_validator_rejects_pivot_extra_property():
    spec = _pivot_spec({"index": ["store"], "columns": ["month"], "surprise": True})
    result = validate_skill_spec(spec)
    assert not result.ok
    assert "schema" in {e.code for e in result.errors}


# ── Interpreter end-to-end ──────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_interpreter_runs_pivot_end_to_end():
    spec = _pivot_spec({"index": ["store"], "columns": ["month"], "values": ["revenue"], "aggfunc": "sum"})
    res = await Interpreter().run_skill_spec(spec, {"rows": _sales()})
    out = res.op_outputs["op_pivot"]
    assert list(out.columns) == ["store", "1", "2"]
    assert out.set_index("store").loc["HN", "1"] == 15.0
    # Primary declared output maps to the terminal op.
    assert list(res.outputs["crosstab"].columns) == ["store", "1", "2"]
