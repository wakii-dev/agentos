"""Golden round 3 · R3 — the op grounding gate's operator taxonomy (spec
``teach-recorded-workflow-e2e`` R-2 / R-9; residual groups A–C of R2-I).

A comparing rule (filter / flag) needs an operator and a grounded operand — a literal the
person wrote or a second grounded column. A non-comparing rule (aggregate, normalize,
dedupe, derive, rename, sort) needs only the columns it names (a derive: its input columns
or its expression). The requirement per type is DATA (``RULE_REQUIREMENTS``).

Synthetic, generic analyses (sales / HR words); pure tests — no network, no model.

Red when removed (each verified by reverting the named piece in place):
* ``_from_mapping`` operator vocabulary: a type word in the operator field (``"op":
  "aggregate"``) is read as a comparison and the rule is held for a missing value (group A);
* ``rule_issues`` value check limited to ``compare``: an aggregate's function word / a
  rename's new name is held as ``value_not_literal`` (group A);
* the column-vs-column operand: ``filter lt`` on two grounded columns is held (group B);
* the ``derive`` class: a derive with only an expression is held for ``column_missing`` (C);
* type-only evidence + ``_KIND_RULE_TYPE``: a bare known-kind rule is ``rule_missing`` (C).
"""
from __future__ import annotations

import pytest

from services.runtime.ai._job_analyzer_schema_parts import RULE_EVIDENCE_SCHEMA
from services.runtime.ai._op_grounding import (
    OPERATORS,
    RULE_REQUIREMENTS,
    RULE_TYPES,
    ground_operations,
    regate_rule_ops,
)

TEXT = ("Mỗi sáng em tải file đơn hàng, chuẩn hoá cột Số điện thoại, bỏ dòng trùng theo Mã đơn, "
        "cộng tổng Thành tiền theo Cửa hàng, tính cột Lãi = Thành tiền - Giá vốn, gắn cột Kỳ "
        "là tháng trước, đổi tên cột Mã KH thành Mã khách hàng, giữ các đơn có Ngày giao "
        "trước Ngày hẹn, sắp xếp theo Ngày giao rồi xuất file tổng hợp.\n"
        "File mẫu (dòng tiêu đề):\n"
        "- don_hang.csv: Mã đơn | Mã KH | Cửa hàng | Số điện thoại | Thành tiền | Giá vốn | "
        "Ngày giao | Ngày hẹn")


def _analysis(ops: list[dict]) -> dict:
    return {"domain_detected": "ops", "confidence": 0.8, "summary": "Tổng hợp đơn",
            "data_sources": [], "business_rules": [], "decision_points": [],
            "human_gates": [], "detailed_operations": ops}


def _gate(op: dict, text: str = TEXT) -> dict:
    out, _ = ground_operations(_analysis([op]), text)
    return out["detailed_operations"][0]


def _rule_op(quote: str, item: dict, *, kind: str = "transform", where: str = "sketch") -> dict:
    op = {"kind": kind, "description": quote, "quote": quote}
    if where == "rule":
        op["rule"] = item
    else:
        op["params_sketch"] = {"rules": [item]}
    return op


# ── Group A: non-comparing rules need only their columns ────────────────────

@pytest.mark.parametrize("quote, item", [
    # the model's shape: the operator field repeats the type word
    ("cộng tổng Thành tiền theo Cửa hàng",
     {"type": "aggregate", "operator": "aggregate", "columns": ["Thành tiền", "Cửa hàng"]}),
    ("cộng tổng Thành tiền theo Cửa hàng",                      # function word as a value
     {"type": "aggregate", "operator": "aggregate", "columns": ["Thành tiền"],
      "group_by": ["Cửa hàng"], "values": ["sum"]}),
    ("chuẩn hoá cột Số điện thoại",
     {"type": "normalize", "operator": "normalize", "columns": ["Số điện thoại"]}),
    ("bỏ dòng trùng theo Mã đơn",                                # type only in the op field
     {"op": "dedupe", "columns": ["Mã đơn"]}),
    ("tính cột Lãi = Thành tiền - Giá vốn",
     {"type": "derive", "operator": "derive", "columns": ["Thành tiền", "Giá vốn"],
      "values": ["Thành tiền - Giá vốn"]}),
    ("đổi tên cột Mã KH thành Mã khách hàng",                   # new name is an output
     {"type": "rename", "operator": "rename", "columns": ["Mã KH"],
      "values": ["Customer code"]}),
    ("sắp xếp theo Ngày giao", {"type": "sort", "columns": ["Ngày giao"]}),
])
@pytest.mark.parametrize("where", ["sketch", "rule"])
def test_non_comparing_rules_are_grounded_by_their_columns(quote, item, where):
    op = _gate(_rule_op(quote, item, where=where))
    assert op["grounded"] is True, op.get("grounding_issues")


def test_a_non_comparing_rule_on_a_column_nobody_wrote_is_still_held():
    op = _gate(_rule_op("cộng tổng Thành tiền theo Cửa hàng",
                        {"type": "aggregate", "operator": "aggregate",
                         "columns": ["Doanh thu thuần"]}))
    assert op["grounded"] is False
    assert [i["code"] for i in op["grounding_issues"]] == ["column_unknown"]


def test_rename_and_sort_must_name_a_column():
    for item in ({"type": "rename", "values": ["Mã khách hàng"]}, {"type": "sort"}):
        op = _gate(_rule_op("đổi tên cột Mã KH thành Mã khách hàng", item))
        assert op["grounded"] is False and op["grounding_issues"] == [
            {"code": "column_missing"}], item


# ── Group B: a comparison's operand may be a second grounded column ─────────

def test_column_vs_column_comparison_is_grounded():
    op = _gate(_rule_op("giữ các đơn có Ngày giao trước Ngày hẹn",
                        {"type": "filter", "columns": ["Ngày giao", "Ngày hẹn"],
                         "operator": "lt"}, where="rule"))
    assert op["grounded"] is True


@pytest.mark.parametrize("item, code", [
    ({"type": "filter", "columns": ["Ngày giao"], "operator": "lt"}, "value_missing"),
    ({"type": "filter", "columns": ["Ngày giao", "Ngày hẹn"]}, "operator_missing"),
    ({"type": "filter", "columns": ["Ngày giao", "Ngày hẹn"], "operator": "before"},
     "operator_missing"),                                     # off-vocabulary operator
    ({"type": "filter", "columns": ["Ngày giao", "Hạn chót"], "operator": "lt"},
     "column_unknown"),
    ({"type": "flag", "columns": ["Thành tiền"], "operator": "gt", "values": ["5000000"]},
     "value_not_literal"),
])
def test_a_comparison_without_a_grounded_operand_is_held(item, code):
    op = _gate(_rule_op("giữ các đơn có Ngày giao trước Ngày hẹn", item, where="rule"))
    assert op["grounded"] is False
    assert code in [i["code"] for i in op["grounding_issues"]]


# ── Group C: derive with an expression; bare rules of a known kind ──────────

def test_a_derive_with_only_a_constant_expression_is_grounded_by_its_quote():
    op = _gate(_rule_op("gắn cột Kỳ là tháng trước",
                        {"type": "derive", "operator": "derive", "values": ["tháng trước"]}))
    assert op["grounded"] is True


def test_a_derive_with_neither_input_column_nor_expression_is_held():
    op = _gate(_rule_op("gắn cột Kỳ là tháng trước", {"type": "derive", "columns": []},
                        where="rule"))
    assert op["grounded"] is False and op["grounding_issues"] == [{"code": "column_missing"}]


def test_a_type_only_rule_follows_its_kinds_requirement():
    # a whole-row dedupe is deterministic with no column (the tool schema's contract) …
    assert _gate(_rule_op("cộng tổng Thành tiền theo Cửa hàng",
                          {"type": "dedupe"}))["grounded"] is True
    # … an aggregate / normalize naming no column is not (golden round 5): asked, never built
    for item in ({"type": "aggregate"}, {"type": "normalize"}):
        held = _gate(_rule_op("cộng tổng Thành tiền theo Cửa hàng", item))
        assert held["grounded"] is False
        assert held["grounding_issues"] == [{"code": "column_missing"}]
    # a bare comparison is vague: asked, never built (R-9)
    held = _gate(_rule_op("giữ các đơn có Ngày giao trước Ngày hẹn", {"type": "filter"},
                          where="rule"))
    assert held["grounded"] is False
    assert {i["code"] for i in held["grounding_issues"]} == {"column_missing",
                                                              "operator_missing"}


def test_an_aggregate_op_kind_names_its_rule_type_a_transform_does_not():
    bare = {"description": "Tổng", "quote": "cộng tổng Thành tiền theo Cửa hàng"}
    # the kind names an aggregate, which must name its column (golden round 5) …
    agg = _gate({**bare, "kind": "aggregate"})
    assert agg["grounded"] is False and agg["grounding_issues"] == [{"code": "column_missing"}]
    # … a transform with nothing says no rule at all
    held = _gate({**bare, "kind": "transform"})
    assert held["grounded"] is False and held["grounding_issues"] == [{"code": "rule_missing"}]


# ── The taxonomy is data, and the tool schema reads the same lists ──────────

def test_taxonomy_covers_the_schema_vocabulary():
    props = RULE_EVIDENCE_SCHEMA["properties"]
    assert props["type"]["enum"] == list(RULE_TYPES) == list(RULE_REQUIREMENTS)
    assert props["operator"]["enum"] == list(OPERATORS)
    assert set(RULE_REQUIREMENTS.values()) == {"compare", "columns", "columns_if_named",
                                                "derive"}
    assert {t for t, need in RULE_REQUIREMENTS.items() if need == "compare"} == {"filter",
                                                                                 "flag"}


def test_compose_time_regate_uses_the_same_taxonomy():
    text = "Cộng tổng doanh số theo vùng rồi xuất báo cáo."
    op = {"kind": "transform", "description": "Tổng", "quote": "Cộng tổng doanh số theo vùng",
          "params_sketch": {"rules": [{"type": "aggregate", "operator": "aggregate",
                                       "columns": ["Doanh số", "Vùng"]}]}}
    analysis, _ = ground_operations(_analysis([op]), text)
    assert analysis["detailed_operations"][0]["grounded"] is True      # written in the text
    out = regate_rule_ops(analysis, headers=["Mã", "Vùng", "Doanh số"])
    assert out["detailed_operations"][0]["grounded"] is True and out["rule_questions"] == []
    out = regate_rule_ops(analysis, headers=["Mã", "Khu vực", "Doanh thu"])
    assert out["detailed_operations"][0]["grounded"] is False           # sample lacks them
