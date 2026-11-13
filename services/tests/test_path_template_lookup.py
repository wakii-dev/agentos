"""``path_template_lookup`` operation (spec ams-log-trace-worker T-2b).

Generic Context step: each row (method, concrete path) is joined to the catalog row whose
path TEMPLATE (``{name}`` = one segment) matches — the exact-key ``table_lookup`` merge
cannot do this. Pure op, no DB. Red when the op is reverted.
"""

from __future__ import annotations

import asyncio

import pandas as pd
import pytest

from services.runtime.operations.base import OpContext, OperationError
from services.runtime.specs.expr_engine import ExprEngine

PARAMS = {"left_method": "method", "left_path": "path",
          "right_method": "verb", "right_template": "pattern"}


def _run(rows, catalog, **params):
    from services.runtime.operations.path_template_lookup import execute

    frames = [pd.DataFrame(rows), pd.DataFrame(catalog)]
    return asyncio.run(execute({**PARAMS, **params}, frames, OpContext(expr=ExprEngine())))


def _cat(*entries):
    return [{"verb": v, "pattern": p, "name": n} for v, p, n in entries]


def test_registered_kind():
    from services.runtime.operations import known_kinds

    assert "path_template_lookup" in set(known_kinds())


def test_match_strips_query_extracts_vars_and_keeps_row_order():
    out = _run([{"id": 1, "method": "get", "path": "/v1/item/123456?x=1"},
                {"id": 2, "method": "GET", "path": "/v1/item/77/"}],
               _cat(("GET", "/v1/item/{code}", "item")))
    assert out["id"].tolist() == [1, 2]
    assert out["name"].tolist() == ["item", "item"]
    assert out["_join_status"].tolist() == ["both", "both"]
    assert out["_path_vars"].tolist() == [{"code": "123456"}, {"code": "77"}]


def test_query_kept_when_strip_query_false():
    out = _run([{"method": "GET", "path": "/v1/item/1?x=1"}],
               _cat(("GET", "/v1/item/{code}", "item")), strip_query=False)
    assert out["_path_vars"].tolist() == [{"code": "1?x=1"}]


def test_specificity_most_literal_segments_wins():
    out = _run([{"method": "GET", "path": "/v1/item/search"},
                {"method": "GET", "path": "/v1/item/42"}],
               _cat(("GET", "/v1/item/{code}", "by_code"), ("GET", "/v1/item/search", "search")))
    assert out["name"].tolist() == ["search", "by_code"]
    assert out["_path_vars"].tolist() == [{}, {"code": "42"}]


def test_tie_between_two_catalog_rows_is_ambiguous_never_a_pick():
    out = _run([{"method": "GET", "path": "/v1/a/b"}],
               _cat(("GET", "/v1/{x}/b", "one"), ("GET", "/v1/a/{y}", "two")))
    assert out["_join_status"].tolist() == ["ambiguous"]
    assert pd.isna(out["name"].iloc[0]) and out["_path_vars"].iloc[0] is None


def test_unmatched_row_kept_and_marked():
    out = _run([{"method": "GET", "path": "/v1/other"},
                {"method": "POST", "path": "/v1/item/1"},
                {"method": "GET", "path": "/v1/item/1/extra"}],
               _cat(("GET", "/v1/item/{code}", "item")))
    assert len(out) == 3
    assert out["_join_status"].tolist() == ["left_only"] * 3
    assert out["name"].isna().all()


def test_method_wildcard_and_exact_method_preferred():
    out = _run([{"method": "DELETE", "path": "/v1/item/9"},
                {"method": "get", "path": "/v1/item/9"}],
               _cat(("*", "/v1/item/{code}", "any"), ("GET", "/v1/item/{code}", "get")))
    assert out["name"].tolist() == ["any", "get"]
    assert out["_join_status"].tolist() == ["both", "both"]


def test_literal_is_case_sensitive():
    out = _run([{"method": "GET", "path": "/V1/item/1"}], _cat(("GET", "/v1/item/{c}", "x")))
    assert out["_join_status"].tolist() == ["left_only"]


def test_regex_metachars_in_literal_are_escaped():
    out = _run([{"method": "GET", "path": "/v1/aXb/1"}, {"method": "GET", "path": "/v1/a.b/1"}],
               _cat(("GET", "/v1/a.b/{id}", "dot")))
    assert out["_join_status"].tolist() == ["left_only", "both"]


def test_colliding_column_names_follow_merge_suffix_rule():
    out = _run([{"method": "GET", "path": "/v1/item/1", "name": "row"}],
               _cat(("GET", "/v1/item/{c}", "cat")))
    assert out["name_x"].tolist() == ["row"] and out["name_y"].tolist() == ["cat"]


@pytest.mark.parametrize("pattern, needle", [
    ("/v1/item/{code", "thiếu '}'"),
    ("/v1/item/code}", "thiếu '{'"),
    ("/v1/{1bad}", "tên biến không hợp lệ"),
    ("/v1/{a}/{a}", "lặp biến"),
    ("/v1/" + "x" * 600, "dài quá"),
    ("/v1/{a}-{b}", "hơn một biến"),  # ReDoS guard: one variable per segment
])
def test_bad_template_fails_loud_naming_the_catalog_row(pattern, needle):
    with pytest.raises(OperationError, match="dòng 2") as exc:
        _run([{"method": "GET", "path": "/v1/x"}],
             _cat(("GET", "/v1/ok", "ok"), ("GET", pattern, "bad")))
    assert needle in str(exc.value)


def test_empty_catalog_method_fails_loud():
    with pytest.raises(OperationError, match="dòng 1"):
        _run([{"method": "GET", "path": "/v1/x"}], _cat(("", "/v1/x", "x")))


@pytest.mark.parametrize("override", [{"left_path": "missing"}, {"right_template": "missing"}])
def test_missing_configured_column_fails_loud(override):
    with pytest.raises(OperationError, match="missing"):
        _run([{"method": "GET", "path": "/v1/x"}], _cat(("GET", "/v1/x", "x")), **override)


def test_requires_two_tables():
    from services.runtime.operations.path_template_lookup import execute

    with pytest.raises(OperationError, match="2 bảng"):
        asyncio.run(execute(PARAMS, pd.DataFrame(), OpContext(expr=ExprEngine())))


def test_ignore_case_matches_literals_and_keeps_the_variable_text():
    """#1899: ASP.NET routes ignore case, the log keeps what the caller sent
    (``/api/paymentGateway/...`` beside ``/api/PaymentGateway/...``). Off by default."""
    catalog = _cat(("GET", "/api/PaymentGateway/core/{code}", "read"))
    rows = [{"method": "GET", "path": "/api/paymentGateway/core/AbC"}]
    assert _run(rows, catalog)["_join_status"].tolist() == ["left_only"]
    out = _run(rows, catalog, ignore_case=True)
    assert out["_join_status"].tolist() == ["both"] and out["name"].tolist() == ["read"]
    assert out["_path_vars"].tolist() == [{"code": "AbC"}]


def test_ignore_case_never_picks_between_two_templates_that_differ_only_in_case():
    catalog = _cat(("GET", "/a/Item", "one"), ("GET", "/a/item", "two"))
    out = _run([{"method": "GET", "path": "/a/ITEM"}], catalog, ignore_case=True)
    assert out["_join_status"].tolist() == ["ambiguous"]


def test_ignore_case_must_be_a_boolean():
    with pytest.raises(OperationError, match="ignore_case"):
        _run([{"method": "GET", "path": "/a"}], _cat(("GET", "/a", "x")), ignore_case="yes")

