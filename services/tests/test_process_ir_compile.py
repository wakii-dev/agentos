"""Deterministic compilers of spec teach-compose-v2 (T-6: R-2, R-4, R-5).

* ``compile_rules`` lowers a Rule IR onto the executor vocabulary: every phrasing of the
  independent rule-phrasing set (``rule_phrasings_v2.json``, 8 row-step kinds + multi-step)
  is written here as its Rule IR, compiled, and RUN through the real registered operations
  on its input rows — the frame must equal the author's expected rows.
* ``compile_dag`` wires a Process IR through the ONE op→skill path into a graph the
  runnable-definition builder accepts; an element it cannot compile stays IN PLACE as a
  ``pending`` node (D-6) with the same edges, and blocks activation (REV3-7 gate).
* Same IR ⇒ byte-identical output; no model is constructed while compiling.
"""
from __future__ import annotations

import asyncio
import copy
import datetime as dt
import json
import re
from pathlib import Path

import pandas as pd
import pytest

from services.runtime.ai.process_ir import compile_dag as compile_dag_mod
from services.runtime.ai.process_ir.compile_dag import compile_ir
from services.runtime.ai.process_ir.compile_rules import (
    RuleNotCompilable, compile_rule_ir, schema_from_sample)
from services.runtime.ai.process_ir.enums import PENDING, PendingReason, RuleStepKind
from services.runtime.operations import base as op_base
from services.runtime.operations.base import OpContext
from services.runtime.specs.expr_engine import ExprEngine

_FIXTURE = Path(__file__).parent / "fixtures" / "teach_compose_golden" / "rule_phrasings_v2.json"
_PHRASINGS = json.loads(_FIXTURE.read_text(encoding="utf-8"))
_RUN_CLOCK = {"at": "2026-10-22T03:00:00+00:00", "tz": "Asia/Ho_Chi_Minh"}  # run date 22/10
_PROCESS_IR = Path(__file__).resolve().parents[1] / "runtime" / "ai" / "process_ir"


# ── Rule IR builders (the shape a model fills; schema rule-ir.schema.json) ───────────────
def C(n):  # noqa: N802
    return {"col": n}


def L(v):  # noqa: N802
    return {"lit": v}


RD = {"run_date": True}


def cmp(op, a, b):
    return {"cmp": op, "left": a, "right": b}


def da(x, days):
    return {"date_add": {"x": x, "days": days}}


def ar(op, *a):
    return {"op": op, "args": list(a)}


def fn(f, *a):
    return {"fn": f, "args": list(a)}


def iff(c, t, e):
    return {"if": c, "then": t, "else": e}


def R(*steps):  # noqa: N802
    return {"steps": list(steps)}


def agg(by, col, f, as_):
    return {"aggregate": {"group_by": [by], "measures": [{"col": col, "fn": f, "as": as_}]}}


CLOSED = cmp("eq", C("Trạng thái"), L("Đã đóng"))
STOCK_END = {"derive": {"as": "Tồn cuối", "expr": ar("sub", ar("add", C("Tồn đầu"), C("Nhập")), C("Xuất"))}}

RULE_IRS: dict[str, dict] = {
    "rp01": R({"keep_rows": cmp("eq", C("Trạng thái"), L("Đang xử lý"))}),
    "rp02": R({"drop_rows": CLOSED}),
    "rp03": R({"keep_rows": {"and": [cmp("eq", C("Ưu tiên"), L("Cao")),
                                     cmp("ne", C("Trạng thái"), L("Đã đóng"))]}}),
    "rp04": R({"keep_rows": {"or": [cmp("eq", C("Ưu tiên"), L("Cao")),
                                    cmp("eq", C("Nhóm xử lý"), L("Mạng"))]}}),
    "rp05": R({"keep_rows": cmp("ge", C("Ngày mở"), da(RD, -7))}),
    "rp06": R({"keep_rows": {"and": [cmp("lt", C("Ngày mở"), da(RD, -14)), {"not": CLOSED}]}}),
    "rp07": R({"drop_rows": {"and": [cmp("eq", C("Tồn đầu"), L(0)), cmp("eq", C("Nhập"), L(0)),
                                     cmp("eq", C("Xuất"), L(0))]}}),
    "rp08": R({"keep_rows": cmp("ge", C("Đơn giá"), L(12000))}),
    "rp09": R({"keep_rows": cmp("in", C("Kho"), L(["Kho Bắc", "Kho Nam"]))}),
    "rp10": R({"keep_rows": cmp("gt", C("Ngày giao"), C("Ngày hẹn"))}),
    "rp11": R({"keep_rows": {"and": [cmp("gt", C("Trọng lượng kg"), L(3)),
                                     cmp("in", C("Tuyến"), L(["HN-ĐN", "HN-HP"]))]}}),
    "rp12": R({"drop_rows": cmp("ge", C("Số buổi vắng"), L(2))}),
    "rp13": R({"keep_rows": {"and": [cmp("ge", C("Hạn dùng"), RD),
                                     cmp("le", C("Hạn dùng"), da(RD, 30))]}}),
    "rp14": R({"drop_rows": cmp("lt", C("Hạn dùng"), RD)}),
    "rp15": R({"keep_rows": {"and": [cmp("ge", C("Nhiệt độ bảo quản"), L(2)),
                                     cmp("le", C("Nhiệt độ bảo quản"), L(8))]}}),
    "rp16": R({"keep_rows": cmp("lt", C("Doanh số"), C("Chỉ tiêu"))}),
    "rp17": R({"drop_rows": cmp("eq", C("Kênh"), L("Online"))}),
    "rp18": R({"keep_rows": {"and": [cmp("eq", C("Vùng"), L("Bắc")),
                                     cmp("gt", C("Doanh số"), L(1000000))]}}),
    "rp19": R(STOCK_END),
    "rp20": R({"derive": {"as": "Giá trị nhập", "expr": ar("mul", C("Nhập"), C("Đơn giá"))}}),
    "rp21": R({"derive": {"as": "Số ngày trễ",
                          "expr": fn("max", ar("sub", C("Ngày giao"), C("Ngày hẹn")), L(0))}}),
    "rp22": R({"derive": {"as": "Phí vận chuyển",
                          "expr": ar("add", L(15000), ar("mul", L(12000), C("Trọng lượng kg")))}}),
    "rp23": R({"derive": {"as": "Xếp loại",
                          "expr": iff(cmp("ge", C("Điểm"), L(8)), L("Đạt"), L("Chưa đạt"))}}),
    "rp24": R({"derive": {"as": "Phân loại", "expr": iff(
        cmp("ge", C("Điểm"), L(9)), L("Giỏi"),
        iff(cmp("ge", C("Điểm"), L(7)), L("Khá"), L("Cần bồi dưỡng")))}}),
    "rp25": R({"derive": {"as": "Điểm sau trừ",
                          "expr": fn("max", ar("sub", C("Điểm"), C("Số buổi vắng")), L(0))}}),
    "rp26": R({"derive": {"as": "Thưởng",
                          "expr": fn("min", ar("div", C("Doanh số"), L(100)), L(15000))}}),
    "rp27": R({"derive": {"as": "Phần vượt",
                          "expr": fn("max", ar("sub", C("Doanh số"), C("Chỉ tiêu")), L(0))}}),
    "rp28": R({"derive": {"as": "Ngày kiểm tra lại", "expr": da(C("Ngày mở"), 5)}}),
    "rp29": R({"derive": {"as": "Tuổi phiếu", "expr": ar("sub", RD, C("Ngày mở"))}}),
    "rp30": R({"derive": {"as": "Số ngày còn hạn",
                          "expr": fn("max", ar("sub", C("Hạn dùng"), RD), L(0))}}),
    "rp31": R({"derive": {"as": "Đạt chỉ tiêu", "expr": iff(
        cmp("ge", C("Doanh số"), C("Chỉ tiêu")), L("Có"), L("Không"))}}),
    "rp32": R({"derive": {"as": "Điểm quy đổi", "expr": fn("max", fn("min", C("Điểm"), L(9)), L(5))}}),
    "rp33": R({"select_columns": ["Mã phiếu", "Ưu tiên", "Trạng thái"]}),
    "rp34": R({"rename": [{"from": "Mã NV", "to": "Mã nhân viên"}]}),
    "rp35": R({"rename": [{"from": "Ngày hẹn", "to": "Ngày cam kết"},
                          {"from": "Ngày giao", "to": "Ngày thực giao"}]}),
    "rp36": R({"dedupe": {"keys": ["Mã đơn"], "keep": "first"}}),
    "rp37": R({"dedupe": {"keys": [], "keep": "first"}}),
    "rp38": R({"normalize": {"column": "Mã cửa hàng", "normalizer": "strip_leading_zeros"}}),
    "rp39": R({"normalize": {"column": "Tên kho", "normalizer": "trim"}},
              {"normalize": {"column": "Tên kho", "normalizer": "upper"}}),
    "rp40": R(agg("Kho", "Xuất", "sum", "Tổng xuất")),
    "rp41": R(agg("Ưu tiên", "Mã phiếu", "count", "Số phiếu")),
    "rp42": R(agg("Khoá học", "Điểm", "mean", "Điểm trung bình")),
    "rp43": R(agg("Vùng", "Doanh số", "max", "Doanh số cao nhất")),
    "rp44": R({"drop_rows": CLOSED}, agg("Nhóm xử lý", "Mã phiếu", "count", "Số phiếu")),
    "rp45": R(STOCK_END, {"keep_rows": cmp("lt", C("Tồn cuối"), L(50))}),
    "rp46": R({"keep_rows": cmp("eq", C("Kênh"), L("Bán lẻ"))},
              agg("Vùng", "Doanh số", "sum", "Tổng doanh số")),
    "rp47": R({"dedupe": {"keys": ["Mã đơn"], "keep": "first"}},
              agg("Kênh", "Số lượng", "sum", "Tổng số lượng")),
}


def _norm(v):
    """Value comparison of the fixture convention: 7.0 == 7, a midnight date == 'YYYY-MM-DD'."""
    if isinstance(v, (pd.Timestamp, dt.datetime)):
        return v.strftime("%Y-%m-%d") if (v.hour, v.minute, v.second) == (0, 0, 0) else v.isoformat()
    if hasattr(v, "item"):
        v = v.item()
    if v is None or (isinstance(v, float) and v != v):
        return None
    return int(v) if isinstance(v, float) and v.is_integer() else v


def _run_ops(ops, df: pd.DataFrame) -> pd.DataFrame:
    ctx = OpContext(expr=ExprEngine(), extra={"run_inputs": {"_param_clock": _RUN_CLOCK}})
    for kind, params in ops:
        df = asyncio.run(op_base.get(kind)(params, df, ctx))
    return df


def test_every_phrasing_has_a_rule_ir_and_all_eight_row_kinds_are_covered():
    ids = {p["id"] for p in _PHRASINGS["phrasings"]}
    assert ids == set(RULE_IRS)
    used = {k for ir in RULE_IRS.values() for s in ir["steps"] for k in s}
    assert used == {k.value for k in RuleStepKind}


@pytest.mark.parametrize("case", _PHRASINGS["phrasings"], ids=lambda c: f"{c['id']}-{c['kind']}")
def test_rule_ir_compiles_and_executes_to_expected_rows(case):
    ir = RULE_IRS[case["id"]]
    compiled = compile_rule_ir(ir, schema_from_sample(case["columns"], case["rows"]))
    out = _run_ops(compiled.ops, pd.DataFrame(case["rows"], columns=case["columns"]))
    got = [[_norm(v) for v in r] for r in out.itertuples(index=False, name=None)]
    want = [[_norm(v) for v in r] for r in case["expected_rows"]]
    if any("aggregate" in s for s in ir["steps"]):  # group order is not part of the claim
        got, want = sorted(map(json.dumps, got)), sorted(map(json.dumps, want))
    assert list(out.columns) == case["expected_columns"]
    assert got == want
    assert compiled.schema.columns == case["expected_columns"]  # the tracked header is exact


# ── lowering shape ────────────────────────────────────────────────────────────────────────
def _ops_for(case_id: str):
    case = next(p for p in _PHRASINGS["phrasings"] if p["id"] == case_id)
    return compile_rule_ir(RULE_IRS[case_id], schema_from_sample(case["columns"], case["rows"])).ops


def test_flat_literal_filters_take_the_vectorised_conditions_path():
    (kind, params), = _ops_for("rp04")
    rule, = params["rules"]
    assert kind == "transform" and rule["match"] == "any" and "predicate" not in rule
    assert [c["op"] for c in rule["conditions"]] == ["==", "=="]


def test_dates_cast_with_the_sample_format_then_compare_null_safe():
    (_, params), = _ops_for("rp13")
    cast, keep = params["rules"]
    assert cast == {"type": "cast", "field": "Hạn dùng", "to_type": "date", "format": "%Y-%m-%d"}
    assert keep["predicate"].startswith("expr: (dt_ge(") and "run_date" in keep["predicate"]


def test_steps_keep_order_transform_and_aggregate_interleave():
    assert [k for k, _ in _ops_for("rp44")] == ["transform", "aggregate"]
    assert [k for k, _ in _ops_for("rp45")] == ["transform"]  # derive + filter share one op


def test_strip_leading_zeros_runs_as_the_executor_alias_and_digits_only_is_refused_named():
    (_, params), = _ops_for("rp38")
    assert params["rules"][0]["ops"] == ["lstrip_zeros"]
    with pytest.raises(RuleNotCompilable) as exc:
        compile_rule_ir(R({"normalize": {"column": "Mã", "normalizer": "digits_only"}}),
                        schema_from_sample(["Mã"], [["01"]]))
    assert exc.value.reason is PendingReason.RULE_NOT_EXPRESSIBLE
    assert "digits_only" in exc.value.detail and exc.value.node_kind == "normalize"


@pytest.mark.parametrize("rule, columns, rows, reason", [
    (R({"keep_rows": cmp("eq", C("Không có"), L("x"))}), ["A"], [["x"]],
     PendingReason.COLUMN_MISSING),
    (R({"keep_rows": cmp("ge", C("Ngày"), RD)}), ["Ngày"], [["mai"]],
     PendingReason.RULE_NEEDS_VALUES),  # a text column with no readable date format
    (R({"derive": {"as": "X", "expr": ar("mul", C("Ngày"), L(2))}}), ["Ngày"], [["2026-10-01"]],
     PendingReason.RULE_NOT_EXPRESSIBLE),
    (R({"select_columns": ["A"]}, {"dedupe": {"keys": ["B"], "keep": "first"}}), ["A", "B"],
     [[1, 2]], PendingReason.COLUMN_MISSING),  # B is gone after the select (tracked header)
])
def test_uncompilable_rules_raise_a_typed_reason(rule, columns, rows, reason):
    with pytest.raises(RuleNotCompilable) as exc:
        compile_rule_ir(rule, schema_from_sample(columns, rows))
    assert exc.value.reason is reason


# ── IR → DAG ──────────────────────────────────────────────────────────────────────────────
_EV = [{"turn": 0, "quote": "theo mô tả"}]


def _ir() -> dict:
    return {
        "ir_version": "2.0",
        "sources": [
            {"id": "src_sales", "name": "Bảng kê bán hàng", "acquire": "device_recording",
             "map_over": {"over_param": "store_code", "values": ["CH01", "CH02"]}, "evidence": _EV},
            {"id": "src_bank", "name": "Sao kê ngân hàng", "acquire": "upload", "evidence": _EV}],
        "steps": [
            {"id": "stp_clean", "name": "Bỏ hoá đơn huỷ", "kind": "clean", "inputs": ["src_sales"],
             "rule": R({"drop_rows": cmp("eq", C("Trạng thái"), L("Đã hủy"))}), "evidence": _EV},
            {"id": "stp_rec", "name": "Đối soát", "kind": "reconcile",
             "inputs": ["stp_clean", "src_bank"], "evidence": _EV,
             "reconcile": {"keys": ["Mã GD"], "compare_fields": ["Số tiền"], "tolerance": 0}}],
        "outputs": [{"id": "out_diff", "name": "Chênh lệch", "format": "xlsx", "input": "stp_rec",
                     "evidence": _EV}],
        "notifications": [{"id": "ntf_chat", "channel": "fptchat", "evidence": _EV}],
        "approvals": [],
        "params": [{"id": "prm_store", "evidence": _EV, "param": {
            "key": "store_code", "label": "Cửa hàng", "type": "enum", "format": None,
            "enum_values": ["CH01", "CH02"], "required": True, "mode": "iterate",
            "default": None, "min": None, "max": None}}],
        "questions": []}


_SAMPLES = {"src_sales": {"columns": ["Mã GD", "Số tiền", "Trạng thái"], "rows": [["A", 1, "OK"]]},
            "src_bank": {"columns": ["Mã GD", "Số tiền"], "rows": [["A", 1]]}}


def _dump(dag) -> str:
    return json.dumps(dag.__dict__, ensure_ascii=False)


def _pairs(dag) -> list[tuple[str, str]]:
    return [(e["source"], e["target"]) for e in dag.edges]


def test_compile_is_deterministic_byte_identical():
    assert _dump(compile_ir(_ir(), _SAMPLES)) == _dump(compile_ir(_ir(), _SAMPLES))
    for case_id, ir in RULE_IRS.items():
        case = next(p for p in _PHRASINGS["phrasings"] if p["id"] == case_id)
        a = compile_rule_ir(ir, schema_from_sample(case["columns"], case["rows"])).ops
        b = compile_rule_ir(copy.deepcopy(ir), schema_from_sample(case["columns"], case["rows"])).ops
        assert json.dumps(a, ensure_ascii=False) == json.dumps(b, ensure_ascii=False)


def test_full_ir_builds_a_runnable_definition_through_the_canonical_wiring():
    from services.runtime.ai.spec_workflow import build_workflow_definition

    dag = compile_ir(_ir(), _SAMPLES)
    assert not any(n.get("type") == PENDING for n in dag.nodes) and not dag.rule_questions
    build_workflow_definition({"nodes": dag.nodes, "edges": dag.edges}, dag.skill_specs,
                              workflow_id="t6_compile", name="t6")  # raises on a broken graph
    by_id = {s["skill_id"]: s for s in dag.skill_specs}
    rec_op = by_id["stp_rec"]["operations"][0]
    assert rec_op["kind"] == "reconcile" and rec_op["params"]["key"] == ["Mã GD"]
    assert rec_op["params"]["left_ref"] == by_id["stp_clean"]["outputs"][0]["name"]
    merge = next(s for s in dag.skill_specs if s["skill_id"].endswith("_merge"))
    assert merge["operations"][0]["params"]["expected_parts"] == 2  # = len(map values)
    body = next(k for k, v in dag.card_extra.items() if v.get("map_step_id"))
    assert [p["key"] for p in dag.card_extra[body]["param_proposals"]] == ["store_code"]
    assert [n["id"] for n in dag.nodes if n.get("type") in ("report", "notify")] == \
        ["report_output", "notify_0"]
    assert ("report_output", "notify_0") in _pairs(dag)


def test_every_step_goes_through_the_one_op_to_skill_path(monkeypatch):
    calls: list[str] = []
    real = compile_dag_mod.op_to_skill

    def spy(skill_id, op, **kw):
        calls.append(skill_id)
        return real(skill_id, op, **kw)

    monkeypatch.setattr(compile_dag_mod, "op_to_skill", spy)
    dag = compile_ir(_ir(), _SAMPLES)
    assert calls == ["stp_clean", "stp_rec"]
    assert {"stp_clean", "stp_rec"} <= {s["skill_id"] for s in dag.skill_specs}


def test_uncompilable_rule_stays_in_place_as_a_pending_node_and_blocks_activation():
    from services.api._teams_contract import open_rule_questions

    real = compile_ir(_ir(), _SAMPLES)
    ir = _ir()
    ir["steps"][0]["rule"] = R({"normalize": {"column": "Mã GD", "normalizer": "digits_only"}})
    dag = compile_ir(ir, _SAMPLES)
    node = next(n for n in dag.nodes if n["id"] == "stp_clean")
    assert node["type"] == node["kind"] == node["status"] == PENDING
    assert node["reason"] == PendingReason.RULE_NOT_EXPRESSIBLE.value
    assert node["expected_kind"] == "transform" and node["evidence"] == _EV and "params" not in node
    assert "stp_clean" not in {s["skill_id"] for s in dag.skill_specs}
    assert _pairs(dag) == _pairs(real)  # same edges as the real node: nothing re-wires later
    rec = next(s for s in dag.skill_specs if s["skill_id"] == "stp_rec")
    assert rec["operations"][0]["params"]["left_ref"] == "stp_clean_out"  # the real output name
    questions = open_rule_questions({"rule_questions": dag.rule_questions})
    assert [q["element_id"] for q in questions] == ["stp_clean"]


def test_ir_question_and_bad_arity_make_pending_with_their_reason():
    ir = _ir()
    ir["questions"] = [{"id": "q_rec", "element_id": "stp_rec", "reason": "rule_needs_values",
                        "text": "Đối soát theo cột nào?"}]
    ir["steps"][0]["inputs"] = ["src_sales", "src_bank"]  # a clean step reads ONE stream
    dag = compile_ir(ir, _SAMPLES)
    by_id = {n["id"]: n for n in dag.nodes}
    assert by_id["stp_clean"]["reason"] == PendingReason.SCHEMA_INVALID.value
    assert by_id["stp_rec"]["reason"] == PendingReason.RULE_NEEDS_VALUES.value
    assert by_id["stp_rec"]["question"] == "Đối soát theo cột nào?"
    assert ("stp_rec", "report_output") in _pairs(dag)


def test_first_question_per_element_decides_its_pending_reason():
    """IR order is the contract (extraction's questions precede validation's): a later
    question on the same element never overrides the first one's reason or copy."""
    ir = _ir()
    ir["questions"] = [
        {"id": "q_a", "element_id": "stp_rec", "reason": "rule_needs_values",
         "text": "Đối soát theo cột nào?"},
        {"id": "q_b", "element_id": "stp_rec", "reason": "column_missing", "text": "Câu sau."}]
    node = next(n for n in compile_ir(ir, _SAMPLES).nodes if n["id"] == "stp_rec")
    assert node["reason"] == PendingReason.RULE_NEEDS_VALUES.value
    assert node["question"] == "Đối soát theo cột nào?"


def test_no_output_named_means_no_report_node():
    ir = _ir()
    ir["outputs"], ir["notifications"] = [], []
    dag = compile_ir(ir, _SAMPLES)
    assert not any(n.get("type") == "report" for n in dag.nodes)


def test_pending_metric_counts_by_reason():
    from prometheus_client import REGISTRY

    def value():
        return REGISTRY.get_sample_value("agentos_teach_ir_pending_total",
                                         {"reason": "rule_not_expressible"}) or 0.0

    before = value()
    ir = _ir()
    ir["steps"][0]["rule"] = R({"normalize": {"column": "Mã GD", "normalizer": "digits_only"}})
    compile_ir(ir, _SAMPLES)
    assert value() == before + 1


def test_compilers_never_reach_a_model(monkeypatch):
    from services.runtime.ai import llm_service

    def refuse(*_a, **_k):
        raise AssertionError("a compiler constructed a model client")

    monkeypatch.setattr(llm_service.LLMService, "__init__", refuse)
    compile_ir(_ir(), _SAMPLES)
    for case in _PHRASINGS["phrasings"]:
        compile_rule_ir(RULE_IRS[case["id"]], schema_from_sample(case["columns"], case["rows"]))
    pattern = re.compile(r"llm|gateway")
    for name in ("compile_rules.py", "compile_dag.py", "compile_steps.py", "ground_columns.py"):
        assert not pattern.search((_PROCESS_IR / name).read_text(encoding="utf-8")), name


# ── R2-4: Approval.before_step places the gate ───────────────────────────────────────────
def _apr(aid: str, before: str, approver: str = "Trưởng nhóm") -> dict:
    return {"id": aid, "intent": "approve", "before_step": before, "approver": approver,
            "evidence": _EV}


def _parents(dag) -> dict[str, set[str]]:
    out: dict[str, set[str]] = {}
    for s, t in _pairs(dag):
        out.setdefault(t, set()).add(s)
    return out


def _ancestors_of(dag, node: str) -> set[str]:
    parents, seen, todo = _parents(dag), set(), [node]
    while todo:
        for p in parents.get(todo.pop(), ()):
            if p not in seen:
                seen.add(p)
                todo.append(p)
    return seen


def test_approval_is_wired_immediately_before_its_step_not_at_the_tail():
    from services.runtime.ai.spec_workflow import build_workflow_definition

    plain = compile_ir(_ir(), _SAMPLES)
    ir = _ir()
    ir["approvals"] = [_apr("apr_lead", "stp_rec")]
    dag = compile_ir(ir, _SAMPLES)
    gate = next(n for n in dag.nodes if n["type"] == "approval")
    assert gate["data"]["ir_element"] == "apr_lead"
    rec_feeds = _parents(plain)["stp_rec"]                 # stp_clean + the bank source
    assert _parents(dag)["stp_rec"] == {gate["id"]}        # every path into stp_rec waits
    assert _parents(dag)[gate["id"]] == rec_feeds
    assert ("report_output", gate["id"]) not in _pairs(dag)
    assert ("report_output", "notify_0") in _pairs(dag)    # notify still after the report
    assert gate["id"] in _ancestors_of(dag, "notify_0")
    assert [c["skill_type"] for c in dag.governance_cards] == ["approval", "notify"]
    build_workflow_definition({"nodes": dag.nodes, "edges": dag.edges}, dag.skill_specs,
                              workflow_id="t6_gate", name="t6")


def test_approval_before_a_mapped_source_gates_the_group_entry():
    ir = _ir()
    ir["approvals"] = [_apr("apr_dl", "src_sales")]
    dag = compile_ir(ir, _SAMPLES)
    gate = next(n["id"] for n in dag.nodes if n["type"] == "approval")
    own = {n["id"] for n in dag.nodes if (n.get("data") or {}).get("ir_element") == "src_sales"}
    entries = {t for s, t in _pairs(dag) if s == gate}
    assert entries and entries <= own
    assert not _parents(dag).get(gate)                     # nothing runs before the approval
    assert entries == {n["id"] for n in dag.nodes if n["type"] == "map"}  # the group head
    assert all(gate in _ancestors_of(dag, n) for n in own - entries)  # body + merge behind it


def test_two_approvals_before_one_step_chain_in_ir_order():
    ir = _ir()
    ir["approvals"] = [_apr("apr_a", "out_diff", "Kế toán"), _apr("apr_b", "out_diff", "Giám đốc")]
    dag = compile_ir(ir, _SAMPLES)
    a, b = (next(n["id"] for n in dag.nodes if (n.get("data") or {}).get("ir_element") == x)
            for x in ("apr_a", "apr_b"))
    assert _parents(dag)["report_output"] == {b} and _parents(dag)[b] == {a}
    assert _parents(dag)[a] == {"stp_rec"}


def test_unknown_before_step_or_asked_approval_is_pending_with_a_typed_reason():
    from services.api._teams_contract import open_rule_questions

    ir = _ir()
    ir["approvals"] = [_apr("apr_ghost", "stp_missing"), _apr("apr_q", "stp_rec")]
    ir["questions"] = [{"id": "q_apr", "element_id": "apr_q", "reason": "evidence_missing",
                        "text": "Ai duyệt?"}]
    dag = compile_ir(ir, _SAMPLES)
    by_id = {n["id"]: n for n in dag.nodes}
    assert by_id["apr_ghost"]["type"] == PENDING
    assert by_id["apr_ghost"]["reason"] == PendingReason.SCHEMA_INVALID.value
    assert by_id["apr_ghost"]["expected_kind"] == "approval"
    assert by_id["apr_q"]["reason"] == PendingReason.EVIDENCE_MISSING.value
    assert not any(n.get("type") == "approval" for n in dag.nodes)
    assert _parents(dag)["notify_0"] == {"apr_ghost", "apr_q"}
    assert {q["element_id"] for q in open_rule_questions({"rule_questions": dag.rule_questions})} \
        == {"apr_ghost", "apr_q"}


def test_gate_placement_is_proven_fail_loud(monkeypatch):
    monkeypatch.setattr(compile_dag_mod._Compiler, "_gate_before", lambda *_a: None)
    ir = _ir()
    ir["approvals"] = [_apr("apr_lead", "stp_rec")]
    with pytest.raises(ValueError, match="approval"):
        compile_ir(ir, _SAMPLES)


# ── contract: compiled ops are valid skill-spec operations (fix-fx2, rp33) ───────────────
_SPEC_FIXTURE = Path(__file__).parent / "fixtures" / "an_khoa_skill_spec.json"


@pytest.mark.parametrize("case", _PHRASINGS["phrasings"], ids=lambda c: c["id"])
def test_compiled_rule_ops_pass_the_skill_spec_contract(case):
    """Every lowered op validates against operation_kinds.schema.json (the contract the
    trial runs) — not only via ``op_base`` — so e.g. ``select`` is never a pending
    ``schema_invalid`` at propose time."""
    from services.runtime.specs.validator import _structural_errors
    spec = json.loads(_SPEC_FIXTURE.read_text(encoding="utf-8"))
    input_ref = spec["operations"][0]["input_ref"]
    spec["operations"] = [{"id": f"op{n}", "kind": kind, "input_ref": input_ref, "params": params}
                          for n, (kind, params) in enumerate(_ops_for(case["id"]))]
    assert _structural_errors(spec) == []
