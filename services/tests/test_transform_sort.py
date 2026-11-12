"""``sort`` transform rule (spec hr-16 G-3): stable multi-key sort, nulls last,
``group_first_seen``, fail-loud on absent / mixed-type columns; schema + library skill."""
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

_SCHEMA = (Path(__file__).parents[1] / "runtime/specs/schemas/operation_kinds.schema.json")


def _run(df: pd.DataFrame, rule: dict) -> pd.DataFrame:
    ctx = OpContext(expr=ExprEngine(), extra={})
    return asyncio.run(transform.execute({"rules": [{"type": "sort", **rule}]}, df, ctx))


def _by(field: str, order: str = "asc") -> dict:
    return {"field": field, "order": order}


def test_stable_ties_keep_input_order():
    df = pd.DataFrame({"k": [2, 1, 2, 1], "id": ["a", "b", "c", "d"]})
    assert _run(df, {"by": [_by("k")]})["id"].tolist() == ["b", "d", "a", "c"]
    assert _run(df, {"by": [_by("k", "desc")]})["id"].tolist() == ["a", "c", "b", "d"]


def test_multi_key_mixed_direction():
    df = pd.DataFrame({"a": [1, 2, 1, 2], "b": [1, 1, 2, 2]})
    out = _run(df, {"by": [_by("a"), _by("b", "desc")]})
    assert list(zip(out["a"], out["b"])) == [(1, 2), (1, 1), (2, 2), (2, 1)]


@pytest.mark.parametrize("order", ["asc", "desc"])
def test_nulls_last_both_directions(order):
    df = pd.DataFrame({"n": [None, 2.0, None, 1.0], "id": list("abcd")})
    out = _run(df, {"by": [_by("n", order)]})
    assert out["id"].tolist()[2:] == ["a", "c"]
    assert out["n"].tolist()[:2] == ([1.0, 2.0] if order == "asc" else [2.0, 1.0])


def test_text_and_date_columns_sort_by_own_type():
    df = pd.DataFrame({"s": ["b", "a", None],
                       "d": pd.to_datetime(["2026-02-01", "2026-01-01", None])})
    assert _run(df, {"by": [_by("s")]})["s"].tolist()[:2] == ["a", "b"]
    assert _run(df, {"by": [_by("d")]})["s"].tolist()[:2] == ["a", "b"]


def test_default_order_is_asc():
    df = pd.DataFrame({"n": [3, 1, 2]})
    assert _run(df, {"by": [{"field": "n"}]})["n"].tolist() == [1, 2, 3]


def test_group_first_seen_keeps_group_order_and_sorts_inside():
    df = pd.DataFrame({"g": ["y", "x", "y", "x", None, "y"], "n": [1, 5, 3, 2, 9, 2]})
    out = _run(df, {"by": [_by("n", "desc")], "group_first_seen": "g"})
    assert out["g"].tolist() == ["y", "y", "y", "x", "x", None]
    assert out["n"].tolist() == [3, 2, 1, 5, 2, 9]


def test_empty_group_param_is_unset_and_index_reset():
    df = pd.DataFrame({"n": [2, 1]}, index=[7, 8])
    out = _run(df, {"by": [_by("n")], "group_first_seen": ""})
    assert out["n"].tolist() == [1, 2] and out.index.tolist() == [0, 1]


def test_absent_column_named():
    df = pd.DataFrame({"a": [1]})
    with pytest.raises(OperationError, match=r"sort columns absent: \['zz'\]"):
        _run(df, {"by": [_by("zz")]})
    with pytest.raises(OperationError, match=r"sort columns absent: \['gg'\]"):
        _run(df, {"by": [_by("a")], "group_first_seen": "gg"})


def test_mixed_type_column_fails_loud():
    df = pd.DataFrame({"m": ["a", 1, "b"]})
    with pytest.raises(OperationError, match="'m' mixes"):
        _run(df, {"by": [_by("m")]})


@pytest.mark.parametrize("rule, match", [
    ({"by": []}, "non-empty"),
    ({}, "non-empty"),
    ({"by": [{"order": "asc"}]}, "must be"),
    ({"by": [_by("a", "up")]}, "must be"),
    ({"by": [_by("a")], "nulls": "first"}, "nulls"),
])
def test_malformed_fails_closed(rule, match):
    with pytest.raises(OperationError, match=match):
        _run(pd.DataFrame({"a": [1]}), rule)


def _validator() -> jsonschema.Draft202012Validator:
    schema = json.loads(_SCHEMA.read_text(encoding="utf-8"))
    sub = {"$ref": "#/$defs/transformRule", "$defs": schema["$defs"]}
    return jsonschema.Draft202012Validator(sub)


def test_schema_accepts_and_rejects():
    v = _validator()
    v.validate({"type": "sort", "by": [_by("a")], "group_first_seen": "g", "nulls": "last"})
    for bad in ({"type": "sort"}, {"type": "sort", "by": []},
                {"type": "sort", "by": [{"order": "asc"}]},
                {"type": "sort", "by": [_by("a", "up")]},
                {"type": "sort", "by": [_by("a")], "nulls": "first"}):
        with pytest.raises(jsonschema.ValidationError):
            v.validate(bad)


def test_library_skill_table_sort_is_published_hand_authored():
    from services.runtime.workforce_seed import load_pack

    e = next(s for s in load_pack("library-table")["skills"] if s["skill_id"] == "table_sort")
    assert e["version"] == "1.0.0" and e["spec"]["skill_type"] == "transform"
    assert "library_key" not in e["spec"].get("provenance", {})
    assert [o["kind"] for o in e["spec"]["operations"]] == ["transform"]


def test_schema_accepts_an_unset_group_param_as_the_op_does():
    """T-28: a table_sort usage that does not set the optional group_first_seen binds it as ""
    — the op reads that as "no grouping" (test above), so the schema must not refuse it (it
    did: every such usage failed with "should be non-empty" before any row was sorted)."""
    _validator().validate({"type": "sort", "by": [_by("a")], "group_first_seen": ""})
    with pytest.raises(jsonschema.ValidationError):
        _validator().validate({"type": "sort", "by": [_by("a")], "group_first_seen": 3})
