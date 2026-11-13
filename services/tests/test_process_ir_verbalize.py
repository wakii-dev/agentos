"""teach-compose-v2 T-19 — Tím's deterministic explanation of a skill (R-17, D-24).

The explanation is built from the IR that runs: one sentence per Rule IR row step / join /
reconcile / source / output / notification from a closed template table, expressions worded
by ``explain_copy`` (the same copy as the per-row reasons). No model, same input ⇒ same words.
"""
from __future__ import annotations

import ast
from pathlib import Path
from typing import Any

import pytest

from services.runtime.ai.process_ir import verbalize
from services.runtime.ai.process_ir.assemble import upgrade_ir

SAMPLES = [{"file": "ban_hang.xlsx", "columns": ["Mã", "Ngày", "Tiền", "Kho"], "rows": []},
           {"file": "ngan_hang.xlsx", "columns": ["Mã", "Số tiền"], "rows": []}]


def _ev() -> list[dict[str, Any]]:
    return [{"turn": 0, "quote": "theo mô tả"}]


def _ir(steps: list[dict[str, Any]], **extra: Any) -> dict[str, Any]:
    return upgrade_ir({
        "ir_version": "2.0",
        "sources": [{"id": "src_a", "acquire": "upload", "sample_file": "ban_hang.xlsx",
                     "name": "Bán hàng", "evidence": _ev()},
                    {"id": "src_b", "acquire": "upload", "sample_file": "ngan_hang.xlsx",
                     "evidence": _ev()}],
        "steps": steps, "outputs": extra.get("outputs", []),
        "notifications": extra.get("notifications", []), "approvals": [], "params": [],
        "questions": []})


def _clean(rule_steps: list[dict[str, Any]], **kw: Any) -> dict[str, Any]:
    return {"id": "stp_x", "kind": kw.get("kind", "clean"), "inputs": ["src_a"],
            "name": "Làm sạch", "rule": {"steps": rule_steps}, "evidence": _ev()}


def _cmp(op: str, col: str, lit: Any) -> dict[str, Any]:
    return {"cmp": op, "left": {"col": col}, "right": {"lit": lit}}


@pytest.mark.parametrize("rule_step, text", [
    ({"keep_rows": _cmp("gt", "Tiền", 1500)}, "Giữ các dòng có Tiền > 1.500"),
    ({"drop_rows": {"or": [_cmp("eq", "Kho", "HN"), {"test": "is_empty", "arg": {"col": "Mã"}}]}},
     "Bỏ các dòng có (Kho = HN hoặc Mã trống)"),
    ({"keep_rows": {"not": _cmp("in", "Kho", ["HN", "SG"])}},
     "Giữ các dòng có không phải Kho thuộc HN, SG"),
    ({"select_columns": ["Mã", "Tiền"]}, "Chỉ giữ các cột «Mã», «Tiền» (theo thứ tự này)"),
    ({"rename": [{"from": "Tiền", "to": "Số tiền"}]}, "Đổi tên cột «Tiền» thành «Số tiền»"),
    ({"derive": {"as": "Thuế", "expr": {"op": "mul", "args": [{"col": "Tiền"}, {"lit": 0.1}]}}},
     "Tính cột «Thuế» = Tiền × 0,1"),
    ({"derive": {"as": "Hạn", "expr": {"date_add": {"x": {"run_date": True}, "days": -7}}}},
     "Tính cột «Hạn» = ngày chạy − 7 ngày"),
    ({"normalize": {"column": "Mã", "normalizer": "upper"}},
     "Chuẩn hoá cột «Mã» theo cách «upper»"),
    ({"dedupe": {"keys": ["Mã"], "keep": "last"}}, "Bỏ các dòng trùng «Mã», giữ dòng cuối"),
    ({"dedupe": {"keys": [], "keep": "first"}},
     "Bỏ các dòng trùng nhau ở mọi cột, giữ dòng đầu"),
    ({"aggregate": {"group_by": ["Kho"], "measures": [{"col": "Tiền", "fn": "sum",
                                                        "as": "Tổng tiền"}]}},
     "Gộp theo «Kho»: tổng của «Tiền» thành «Tổng tiền»"),
])
def test_every_row_step_has_its_sentence(rule_step, text):
    out = verbalize.explain(_ir([_clean([rule_step])]), "stp_x", SAMPLES)
    assert out["rule_text"] == text + "."


def test_inputs_name_letter_name_and_the_columns_used_and_output_follows_the_rule():
    rule = [{"keep_rows": _cmp("gt", "Tiền", 0)}, {"select_columns": ["Mã", "Tiền"]}]
    out = verbalize.explain(_ir([_clean(rule)]), "stp_x", SAMPLES)
    assert out["inputs"] == [{"letter": "A", "name": "Bán hàng", "columns": ["Tiền", "Mã"]}]
    assert out["output"] == ["Mã", "Tiền"]
    assert out["rule_text"] == "Giữ các dòng có Tiền > 0. Chỉ giữ các cột «Mã», «Tiền» (theo thứ " \
                               "tự này)."


def test_join_reconcile_merge_sentences_name_the_input_letters():
    join = {"id": "stp_j", "kind": "join", "inputs": ["src_a", "src_b"], "evidence": _ev(),
            "join": {"left_on": ["Mã"], "right_on": ["Mã"], "how": "inner"}}
    rec = {"id": "stp_r", "kind": "reconcile", "inputs": ["src_a", "src_b"], "evidence": _ev(),
           "reconcile": {"keys": ["Mã"], "compare_fields": ["Tiền"], "tolerance": 1000}}
    cat = {"id": "stp_c", "kind": "merge_concat", "inputs": ["src_a", "src_b"], "evidence": _ev()}
    ir = _ir([join, rec, cat])
    assert verbalize.explain(ir, "stp_j", SAMPLES)["rule_text"] == (
        "Ghép A «Bán hàng», B «Đọc dữ liệu» theo «Mã», chỉ giữ các dòng khớp ở cả hai bên.")
    assert verbalize.explain(ir, "stp_r", SAMPLES)["rule_text"] == (
        "Đối soát A «Bán hàng», B «Đọc dữ liệu» theo «Mã», so sánh «Tiền» "
        "(lệch quá 1.000 mới tính là lệch).")
    assert verbalize.explain(ir, "stp_c", SAMPLES)["rule_text"] == (
        "Nối các bảng A «Bán hàng», B «Đọc dữ liệu» thành một bảng.")
    assert verbalize.explain(ir, "stp_j", SAMPLES)["inputs"][1]["columns"] == ["Mã"]


def test_source_output_notification_and_default_names():
    ir = _ir([_clean([{"keep_rows": _cmp("gt", "Tiền", 0)}])],
             outputs=[{"id": "out_r", "name": "Báo cáo", "format": "xlsx", "input": "stp_x",
                       "columns": ["Mã", "Không có"], "evidence": _ev()}],
             notifications=[{"id": "ntf_n", "channel": "fptchat", "recipients": ["kế toán"],
                             "after": "out_r", "evidence": _ev()}])
    assert verbalize.explain(ir, "src_a", SAMPLES) == {
        "inputs": [], "rule_text": "Đọc dữ liệu từ «ban_hang.xlsx».",
        "output": ["Mã", "Ngày", "Tiền", "Kho"]}
    out = verbalize.explain(ir, "out_r", SAMPLES)
    assert out["output"] == ["Mã"]  # projection of what the stream carries
    assert out["rule_text"] == ("Xuất báo cáo «Báo cáo» dạng XLSX từ C «Làm sạch», "
                                "gồm các cột «Mã».")
    assert verbalize.explain(ir, "ntf_n", SAMPLES)["rule_text"] == (
        "Gửi thông báo qua fptchat tới kế toán sau D «Báo cáo».")
    src_b = ir["sources"][1]
    assert verbalize.skill_name("sources", src_b) == "Đọc dữ liệu"
    assert {verbalize.skill_name("steps", {"kind": k}) for k in
            ("clean", "join", "aggregate", "reconcile", "merge_concat")} == {
        "Làm sạch dữ liệu", "Ghép bảng", "Tổng hợp", "Đối soát", "Gộp bảng"}


def test_explanation_is_deterministic():
    ir = _ir([_clean([{"keep_rows": _cmp("ge", "Tiền", 2.5)}])])
    assert verbalize.explain(ir, "stp_x", SAMPLES) == verbalize.explain(ir, "stp_x", SAMPLES)


def test_verbalize_imports_no_llm_gateway_and_owns_no_expression_copy():
    src = Path(verbalize.__file__).read_text(encoding="utf-8")
    assert "llm_service" not in src and "complete_with_tool" not in src
    tree = ast.parse(src)
    froms = {n.module for n in ast.walk(tree) if isinstance(n, ast.ImportFrom)}
    assert "explain_copy" in froms  # one copy owner for expressions (D-23/D-24)
