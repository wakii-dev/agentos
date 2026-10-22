"""Review patch PI — a rule step is composed only with params compiled from the person's rule
(review PA P1: "a rule op with no executable params is synthesized as drop-nothing + dedupe").

Red when removed:
* ``_rule_params.is_uncompiled`` in either composer → a transform / aggregate whose rule the
  executor cannot run is composed as the generic scaffold (a de-duplication / a sum nobody
  asked for) instead of a ``rule_not_executable`` question;
* ``_rule_params.rule_params`` → a written filter / dedupe / rename is asked instead of built;
* the operand checks → a column-vs-column or run-date comparison is compiled as a literal.
Pure tests — no Postgres, no model.
"""
from __future__ import annotations

from services.runtime.ai._rule_params import is_uncompiled, rule_params
from services.runtime.ai._synth_params import synthesize_op_params
from services.runtime.ai.team_compose import compose_team_from_analysis
from services.runtime.operations._conditions import MULTI_COND_OPS

HEADER = ["Mã hàng", "Trạng thái hàng", "Số lượng tồn", "Tồn sổ sách"]


def _op(rule: dict, kind: str = "transform") -> dict:
    return {"kind": kind, "description": "quy tắc", "rule": rule}


def test_a_filter_compiles_to_structured_keep_rows_in_the_header_spelling():
    params = rule_params("transform", _op({"type": "filter", "keep": True, "columns": ["trang thai hang"],
                                           "operator": "ne", "values": ["Ngừng bán"]}), HEADER)
    assert params == {"rules": [{"type": "keep_rows", "match": "all", "conditions": [
        {"column": "Trạng thái hàng", "op": "!=", "value": "Ngừng bán"}]}]}
    between = rule_params("transform", _op({"type": "filter", "keep": True, "columns": ["Số lượng tồn"],
                                            "operator": "between", "values": ["1", "9"]}), HEADER)
    conds = between["rules"][0]["conditions"]
    assert [(c["op"], c["value"]) for c in conds] == [(">=", "1"), ("<=", "9")]
    assert all(c["op"] in MULTI_COND_OPS for c in conds)


def test_operands_the_executor_cannot_compare_as_literals_are_not_compiled():
    for rule in (
        {"type": "filter", "keep": True, "columns": ["Số lượng tồn"], "operator": "lt",
         "values": ["Tồn sổ sách"]},                                   # column vs column
        {"type": "filter", "keep": True, "columns": ["Mã hàng"], "operator": "lt", "values": ["RUN_DATE"]},
        {"type": "filter", "keep": True, "columns": ["Mã hàng"], "operator": "not_in", "values": ["A"]},
        {"type": "filter", "keep": True, "columns": ["Mã hàng"], "operator": "eq", "values": ["A", "B"]},
        {"type": "filter", "keep": True, "columns": ["Mã hàng"], "operator": "is_empty", "values": []},
        {"type": "normalize", "columns": ["Mã hàng"], "values": ["upper"]},
        {"type": "sort", "columns": ["Mã hàng"]},
    ):
        assert rule_params("transform", _op(rule), HEADER) is None, rule


def test_dedupe_and_rename_compile():
    assert rule_params("transform", _op({"type": "dedupe"}), HEADER) == {
        "rules": [{"type": "dedupe"}]}
    assert rule_params("transform", _op({"type": "dedupe", "columns": ["mã hàng"]}), HEADER) == {
        "rules": [{"type": "dedupe", "key": ["Mã hàng"]}]}
    assert rule_params("transform", _op({"type": "rename", "columns": ["Tồn sổ sách"],
                                         "values": ["Số lượng"]}), HEADER) == {
        "rules": [{"type": "rename", "map": {"Tồn sổ sách": "Số lượng"}}]}


def test_the_scaffolds_are_recognised_and_compiled_params_are_not():
    assert is_uncompiled("transform", synthesize_op_params("transform"))
    assert is_uncompiled("aggregate", synthesize_op_params("aggregate"))
    assert not is_uncompiled("transform", {"rules": [{"type": "dedupe"}]})
    assert not is_uncompiled("detect", synthesize_op_params("detect"))   # gate refuses it


def _analysis(ops: list[dict]) -> dict:
    return {"domain_detected": "ops", "summary": "kiểm tồn", "business_rules": [],
            "decision_points": [], "human_gates": [],
            "data_sources": [
                {"name": "Tồn kho", "type": "file", "role": "input", "access_method": "upload"},
                {"name": "Báo cáo", "type": "file", "role": "output", "format": "xlsx"}],
            "detailed_operations": ops}


def _transforms(data: dict) -> list[dict]:
    return [op for s in data["skill_specs"] for op in s.get("operations") or []
            if op.get("kind") in ("transform", "aggregate")]


def test_a_rule_the_executor_cannot_run_is_asked_not_composed():
    data = compose_team_from_analysis(_analysis([
        {"kind": "transform", "description": "chuẩn hoá dữ liệu cho đẹp"},
        {"kind": "aggregate", "description": "cộng theo nhóm"}]), name="t")["data"]
    assert _transforms(data) == []                       # no drop-nothing + dedupe scaffold
    asked = [(q["op_index"], q["kind"]) for q in data["rule_questions"]
             if q.get("reason") == "rule_not_executable"]
    assert asked == [(0, "transform"), (1, "aggregate")]


def test_a_written_rule_is_built_with_its_compiled_params():
    data = compose_team_from_analysis(_analysis([
        {"kind": "transform", "description": "bỏ hàng ngừng bán",
         "rule": {"type": "filter", "keep": True, "columns": ["Trạng thái hàng"], "operator": "ne",
                  "values": ["ngừng bán"]}}]), name="t")["data"]
    [op] = _transforms(data)
    assert op["params"]["rules"][0]["type"] == "keep_rows"
    assert not data["rule_questions"]
