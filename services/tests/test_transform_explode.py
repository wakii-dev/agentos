"""``explode`` transform rule (spec ams-inc-08-1-aegis AD-54): one row per list element,
object keys spread into columns, empty lists dropped unless kept, fail-loud on a non-list
cell / key collision / mixed elements / too many rows; schema + library skill table_unnest."""
from __future__ import annotations

import asyncio
import json
from pathlib import Path

import jsonschema
import numpy as np
import pandas as pd
import pytest

from services.runtime.operations import _explode_rows, transform
from services.runtime.operations.base import OpContext, OperationError
from services.runtime.reconciliation.provenance import (
    RowLineage, attach_lineage, lineage_rows,
)
from services.runtime.specs.expr_engine import ExprEngine

_SCHEMA = (Path(__file__).parents[1] / "runtime/specs/schemas/operation_kinds.schema.json")


def _run(df: pd.DataFrame, rule: dict) -> pd.DataFrame:
    ctx = OpContext(expr=ExprEngine(), extra={})
    return asyncio.run(transform.execute({"rules": [{"type": "explode", **rule}]}, df, ctx))


def _orders() -> pd.DataFrame:
    return pd.DataFrame({
        "orderCode": ["A", "B", "C", "D"], "n": [1, 2, 3, 4],
        "payments": [[{"code": "p1", "total": 10}, {"code": "p2", "method": "cash"}], [],
                     None, [{"code": "p3", "total": 7}]]})


def test_object_elements_spread_into_columns_in_order():
    out = _run(_orders(), {"column": "payments"})
    assert list(out.columns) == ["orderCode", "n", "code", "total", "method"]
    assert out.to_dict("records") == [
        {"orderCode": "A", "n": 1, "code": "p1", "total": 10, "method": None},
        {"orderCode": "A", "n": 1, "code": "p2", "total": None, "method": "cash"},
        {"orderCode": "D", "n": 4, "code": "p3", "total": 7, "method": None}]
    assert out["n"].dtype == np.int64 and out.index.tolist() == [0, 1, 2]


def test_carry_limits_the_copied_columns_and_keep_empty_keeps_the_row_once():
    out = _run(_orders(), {"column": "payments", "carry": ["orderCode"], "keep_empty": True})
    assert out["orderCode"].tolist() == ["A", "A", "B", "C", "D"]
    assert list(out.columns) == ["orderCode", "code", "total", "method"]
    assert out.loc[2].isna().tolist() == [False, True, True, True]


def test_unset_usage_params_bind_to_the_defaults():
    out = _run(_orders(), {"column": "payments", "carry": None, "keep_empty": ""})
    assert len(out) == 3 and "n" in out.columns


def test_scalar_elements_land_in_the_column_itself():
    df = pd.DataFrame({"k": ["a", "b"], "xs": [["u", "v"], np.array(["w"], dtype=object)]})
    out = _run(df, {"column": "xs"})
    assert out.to_dict("records") == [{"k": "a", "xs": "u"}, {"k": "a", "xs": "v"},
                                      {"k": "b", "xs": "w"}]


def test_every_list_empty_gives_an_empty_table_with_the_columns():
    out = _run(pd.DataFrame({"k": ["a"], "xs": [[]]}), {"column": "xs"})
    assert len(out) == 0 and list(out.columns) == ["k", "xs"]


@pytest.mark.parametrize("cell", ["p1,p2", 5, {"code": "p1"}])
def test_a_cell_that_is_not_a_list_fails_loud_named(cell):
    df = pd.DataFrame({"k": ["a", "b"], "xs": [["x"], cell]})
    with pytest.raises(OperationError, match="dòng 1 cột 'xs'"):
        _run(df, {"column": "xs"})


def test_key_equal_to_a_carried_column_fails_loud():
    df = pd.DataFrame({"code": ["A"], "xs": [[{"code": "p1"}]]})
    with pytest.raises(OperationError, match=r"trùng cột giữ lại \['code'\]"):
        _run(df, {"column": "xs"})
    assert _run(df, {"column": "xs", "carry": []})["code"].tolist() == ["p1"]


def test_mixed_elements_fail_loud():
    df = pd.DataFrame({"xs": [[{"a": 1}, "b"]]})
    with pytest.raises(OperationError, match="lẫn đối tượng"):
        _run(df, {"column": "xs"})


@pytest.mark.parametrize("rule, match", [
    ({}, "cần column"),
    ({"column": "zz"}, "không có cột 'zz'"),
    ({"column": "xs", "carry": ["nope"]}, r"carry không có: \['nope'\]"),
    ({"column": "xs", "carry": ["xs"]}, "vừa là cột trải"),
    ({"column": "xs", "carry": "k"}, "carry phải là danh sách"),
    ({"column": "xs", "keep_empty": "yes"}, "keep_empty"),
])
def test_malformed_fails_closed(rule, match):
    with pytest.raises(OperationError, match=match):
        _run(pd.DataFrame({"k": [1], "xs": [[1]]}), rule)


def test_row_cap_fails_loud(monkeypatch):
    monkeypatch.setattr(_explode_rows, "MAX_EXPLODE_ROWS", 2)
    with pytest.raises(OperationError, match="vượt giới hạn 2"):
        _run(pd.DataFrame({"xs": [[1, 2, 3]]}), {"column": "xs"})


def test_each_element_row_keeps_its_source_row_lineage():
    df = pd.DataFrame({"k": ["a", "b"], "xs": [[1, 2], [3]]})
    marked = attach_lineage(df, [RowLineage(matched_count=1), RowLineage(matched_count=2)])
    out = _run(marked, {"column": "xs"})
    assert [r.matched_count for r in lineage_rows(out)] == [1, 1, 2]


def _validator() -> jsonschema.Draft202012Validator:
    schema = json.loads(_SCHEMA.read_text(encoding="utf-8"))
    return jsonschema.Draft202012Validator({"$ref": "#/$defs/transformRule",
                                            "$defs": schema["$defs"]})


def test_schema_accepts_and_rejects():
    v = _validator()
    v.validate({"type": "explode", "column": "xs", "carry": ["k"], "keep_empty": True})
    for bad in ({"type": "explode"}, {"type": "explode", "column": ""},
                {"type": "explode", "column": "xs", "carry": "k"},
                {"type": "explode", "column": "xs", "keep_empty": "no"}):
        with pytest.raises(jsonschema.ValidationError):
            v.validate(bad)


def test_library_skill_table_unnest_is_published_hand_authored():
    from services.runtime.workforce_seed import load_pack

    pack = load_pack("library-table")
    # 1.34.0: #3343 clock_now@1.0.0 + start_date_stamp@1.0.0;
    # 1.32.0: #2763 file_password_check@1.0.0 (file_protection);
    # 1.31.0: #2613 ref_table_header@1.0.0 (read_ref header);
    # 1.30.0: #2559 table_lookup@1.1.0 (target_readiness); 1.29.0: 70521e15 hr-07b T-9; 1.28.0: cfb4cfaf (#2343); 1.27.0: be614c3e (#2297);
    # 1.26.0: 25513a01 (#2106); 1.25.0 = + plan_time_slices (ams-log-trace-multi-chain T-9)
    assert pack["pack_version"] == "1.35.0"  # 1.35.0: clock_now + start_date_stamp (#3343); 1.34.0: #3342 ref_table_header@1.1.0
    e = next(s for s in pack["skills"] if s["skill_id"] == "table_unnest")
    assert e["version"] == "1.0.0" and e["spec"]["skill_type"] == "transform"
    assert e["delegation_level"] == "L0"
    # T-28: keyed so a reviewed binding's ``after`` can place it (the generator resolves keyed
    # definitions only); the key is not a template phrase, so no row is matched to it by text
    assert e["spec"]["provenance"] == {"library_key": "transform:trải danh sách thành dòng"}
    (op,) = e["spec"]["operations"]
    assert op["kind"] == "transform" and op["params"]["rules"][0]["type"] == "explode"
