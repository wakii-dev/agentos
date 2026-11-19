"""``window`` rule ``group_by`` + library ``table_row_window@1.1.0`` (#2297): one window per
value of a column, groups in first-appearance order, ungrouped output untouched."""
from __future__ import annotations

import asyncio
import json
from pathlib import Path

import jsonschema
import pandas as pd
import pytest

from services.runtime.operations import transform
from services.runtime.operations.base import OpContext, OperationError
from services.runtime.specs.expr_engine import ExprEngine

_SCHEMA = Path(__file__).parents[1] / "runtime/specs/schemas/operation_kinds.schema.json"


def _run(df: pd.DataFrame, **rule) -> pd.DataFrame:
    ctx = OpContext(expr=ExprEngine(), extra={})
    return asyncio.run(transform.execute({"rules": [{"type": "window", **rule}]}, df, ctx))


def _match(*codes: str) -> dict:
    return {"conditions": [{"column": "code", "op": "in", "value": ",".join(codes)}]}


def _ledger(order: list[str], codes: list[str]) -> pd.DataFrame:
    return pd.DataFrame({"id": range(len(codes)), "ord": order, "code": codes})


# ids 0..5: A a1, A a2, B b1, A a3, B b2, B b3   (A and B interleaved)
MIXED = _ledger(list("AABABB"), ["a1", "a2", "b1", "a3", "b2", "b3"])


def test_single_group_equals_ungrouped():
    one = _ledger(["A"] * 6, ["x", "y", "m", "z", "w", "v"])
    plain = _run(one, **_match("m"), before=1, after=2, flag_column="f", row_number_column="n")
    grouped = _run(one, **_match("m"), before=1, after=2, flag_column="f", row_number_column="n",
                   group_by="ord")
    pd.testing.assert_frame_equal(plain, grouped)


@pytest.mark.parametrize("unset", [None, ""])
def test_unset_group_by_is_byte_identical(unset):
    base = _run(MIXED, **_match("a2"), before=1, after=1)
    pd.testing.assert_frame_equal(base, _run(MIXED, **_match("a2"), before=1, after=1,
                                             group_by=unset))
    assert base["id"].tolist() == [0, 1, 2]  # one window over the interleaved table


def test_window_is_computed_per_group_not_across_interleaved_rows():
    ungrouped = _run(MIXED, **_match("a2", "b3"), before=1, after=0)
    assert ungrouped["id"].tolist() == [0, 1, 2, 3, 4, 5]  # one span from a2 to b3
    out = _run(MIXED, **_match("a2", "b3"), before=1, after=0, flag_column="f", group_by="ord")
    # A: a1 above a2; B: b2 above b3 (b1 is two rows above, outside the window)
    assert out["id"].tolist() == [0, 1, 4, 5]
    assert out["f"].tolist() == ["", "x", "", "x"]
    assert out["ord"].tolist() == ["A", "A", "B", "B"]
    assert out.index.tolist() == [0, 1, 2, 3]


def test_groups_in_first_appearance_order_and_rows_in_input_order():
    df = _ledger(list("BABAB"), ["b1", "a1", "b2", "a2", "b3"])
    out = _run(df, **_match("b3", "a2"), before=5, after=5, group_by="ord")
    assert out["ord"].tolist() == ["B", "B", "B", "A", "A"]
    assert out["id"].tolist() == [0, 2, 4, 1, 3]


def test_bridging_inside_a_group_only():
    # A matches first and last: every A row between them is kept (bridged); B's own match is
    # its own window and the B row sitting inside A's span does not bridge anything
    df = _ledger(list("AAABAA"), ["m", "x", "y", "m", "z", "m"])
    out = _run(df, **_match("m"), before=0, after=0, group_by="ord")
    assert out["id"].tolist() == [0, 1, 2, 4, 5, 3]
    ungrouped = _run(df, **_match("m"), before=0, after=0)
    assert ungrouped["id"].tolist() == [0, 1, 2, 3, 4, 5]


def test_group_without_match_follows_on_no_match():
    df = _ledger(list("AABB"), ["m", "x", "y", "z"])
    none = _run(df, **_match("m"), before=0, after=0, group_by="ord")
    assert none["id"].tolist() == [0]
    full = _run(df, **_match("m"), before=0, after=0, group_by="ord", on_no_match="all")
    assert full["id"].tolist() == [0, 2, 3]


def test_nearest_is_taken_inside_each_group():
    df = pd.DataFrame({"ord": list("AABB"), "code": ["p"] * 4, "t": [1, 10, 100, 200]})
    out = _run(df, **_match("zzz"), before=0, after=0, group_by="ord", on_no_match="nearest",
               nearest_column="t", nearest_value=9)
    assert out["t"].tolist() == [10, 100]  # A: 10 is closest to 9; B: 100 is its closest


def test_row_number_stays_whole_table():
    out = _run(MIXED, **_match("b3"), before=0, after=0, row_number_column="n", group_by="ord")
    assert out["n"].tolist() == [6]


def test_null_and_numeric_group_values_group_by_text():
    df = pd.DataFrame({"g": [1.0, None, 1, "", 2], "code": ["m", "m", "x", "x", "m"]})
    out = _run(df, **_match("m"), before=0, after=0, group_by="g")
    assert len(out) == 3  # 1.0 == 1 (one group), None == "" (one group), 2


def test_absent_group_column_fails_loud():
    with pytest.raises(OperationError, match="group_by"):
        _run(MIXED, **_match("a2"), before=0, after=0, group_by="nope")


def test_schema_accepts_group_by():
    schema = json.loads(_SCHEMA.read_text())
    ref = {"$ref": "#/$defs/transformRule", **{k: v for k, v in schema.items() if k == "$defs"}}
    rule = {"type": "window", **_match("m"), "before": 1, "after": 1, "group_by": "ord"}
    jsonschema.validate(rule, ref)
    jsonschema.validate({**rule, "group_by": ""}, ref)
