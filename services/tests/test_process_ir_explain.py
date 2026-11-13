"""Per-row reasons of a skill test (spec teach-compose-v2 T-18: R-18, R-19, D-23).

Each case compiles a Process IR with the real compiler (``compile_ir``), runs the step's
skill spec through the real executor path (``_run_contract_trial``, as the skill test does)
on sample rows carrying the hidden ``__row``, then explains the result:

* every D-23 kind has a case — filter ``and`` / ``or`` / ``not``, ``run_date``, derive,
  dedupe, aggregate, join, reconcile (match / mismatch / missing on each side), concat,
  rename / normalize / select;
* mutating the executor's result (a row dropped, a cell changed, a reconcile status, a leaf
  evaluated differently) ⇒ ``explain_mismatch``: no reason is shown (red when the
  reconciliation is removed);
* the module never imports the LLM gateway; every reason code has its copy in
  ``explain_copy`` and the table validates against ``TeachSkillLoopTestTable``.
"""
from __future__ import annotations

import ast
import json
from pathlib import Path

import pandas as pd
import pytest
from jsonschema import Draft202012Validator
from referencing import Registry, Resource

from services.runtime.ai.process_ir import explain as ex
from services.runtime.ai.process_ir import explain_copy as cp
from services.runtime.ai.process_ir.compile_dag import compile_ir
from services.runtime.ai.process_ir.enums import RowOutcome
from services.runtime.ai.trial_runner import _run_contract_trial

ROOT = Path(__file__).resolve().parents[2]
_PKG = ROOT / "services" / "runtime" / "ai" / "process_ir"
CLOCK = {"at": "2026-10-22T03:00:00+00:00", "tz": "Asia/Ho_Chi_Minh"}  # run date 22/10/2026


def C(n):  # noqa: N802
    return {"col": n}


def L(v):  # noqa: N802
    return {"lit": v}


def cmp(op, a, b):
    return {"cmp": op, "left": a, "right": b}


def _ev(quote="theo mô tả"):
    return [{"turn": 0, "quote": quote}]


def _ir(sources, steps):
    return {"ir_version": "2.0", "sources": [
        {"id": sid, "name": name, "acquire": "upload", "evidence": _ev()} for sid, name in sources],
        "steps": steps, "outputs": [], "notifications": [], "approvals": [], "params": [],
        "questions": []}


def _clean(rule_steps, quote="theo mô tả", kind="clean"):
    return {"id": "stp_x", "name": "Bước", "kind": kind, "inputs": ["src_a"],
            "rule": {"steps": rule_steps}, "evidence": _ev(quote)}


def _test(ir, samples, *, mutate=None, labels=None):
    """Compile, run the step node through the executor (the skill test), explain."""
    dag = compile_ir(ir, samples)
    step = ir["steps"][-1]
    spec = next(s for s in dag.skill_specs if s["skill_id"] == step["id"])
    frames = {inp["name"]: ex.attach_row_ids(pd.DataFrame(samples[src]["rows"],
                                                          columns=samples[src]["columns"]))
              for inp, src in zip(spec["inputs"], step["inputs"])}
    sim = _run_contract_trial(spec, dict(frames), run_clock=CLOCK)
    assert sim["status"] in ("pass", "fail"), sim
    out = sim["outputs"][spec["outputs"][0]["name"]]
    if mutate:
        out = mutate(out.copy())
    names = dict(zip((i["name"] for i in spec["inputs"]), step["inputs"]))
    return ex.explain_step(step, spec, frames, out, run_clock=CLOCK,
                           labels=labels or names), out


def _by_row(result):
    return {r["row"]: r for r in result.rows}


def _texts(row):
    return [x["text"] for x in row["reasons"]]


_SALES = {"src_a": {"columns": ["Mã", "Chênh lệch", "Loại"], "rows": [
    ["A", 500, "X"], ["B", 1500, "X"], ["C", 2000, "Y"], ["D", 1500, "X"], ["E", 0, "Y"]]}}


# ── filters ───────────────────────────────────────────────────────────────────────────
def test_filter_and_drops_the_right_rows_with_the_first_false_leaf_and_money_from_quote():
    rule = [{"drop_rows": {"and": [cmp("gt", C("Chênh lệch"), L(1000)),
                                   cmp("eq", C("Loại"), L("X"))]}}]
    res, out = _test(_ir([("src_a", "Bảng A")], [_clean(rule, "bỏ dòng lệch trên 1.000đ")]),
                     _SALES)
    assert not res.mismatch and res.columns == ["Mã", "Chênh lệch", "Loại"]
    rows = _by_row(res)
    assert [r["row"] for r in res.rows] == [1, 2, 3, 4, 5]          # every sample row, in order
    assert {n for n, r in rows.items() if r["outcome"] == "dropped"} == {2, 4}
    assert _texts(rows[2]) == ["dòng 2 bị loại vì Chênh lệch = 1.500đ > 1.000đ",
                               "dòng 2 bị loại vì Loại là X"]        # and true ⇒ every leaf
    assert _texts(rows[1]) == ["dòng 1 được giữ vì Chênh lệch = 500đ ≤ 1.000đ"]  # 1st false
    assert _texts(rows[3]) == ["dòng 3 được giữ vì Loại là Y, khác X"]
    assert rows[2]["reasons"][0]["values"]["left"] == 1500                # real operand value
    assert rows[2]["cells"] == ["B", 1500, "X"] and rows[1]["cells"] == ["A", 500, "X"]
    assert len(out) == 3


def test_no_currency_suffix_without_a_currency_unit_in_the_evidence():
    rule = [{"drop_rows": cmp("gt", C("Chênh lệch"), L(1000))}]
    res, _ = _test(_ir([("src_a", "Bảng A")], [_clean(rule, "bỏ dòng lệch quá 1000")]), _SALES)
    assert _texts(_by_row(res)[2]) == ["dòng 2 bị loại vì Chênh lệch = 1.500 > 1.000"]
    assert cp.currency_amounts(["trên 1.000đ", "500k sản phẩm"]) == frozenset({1000.0})


def test_filter_or_true_gives_every_true_leaf_and_false_gives_all():
    rule = [{"keep_rows": {"or": [cmp("ge", C("Chênh lệch"), L(1500)),
                                  cmp("eq", C("Loại"), L("Y"))]}}]
    res, _ = _test(_ir([("src_a", "Bảng A")], [_clean(rule)]), _SALES)
    rows = _by_row(res)
    assert {n for n, r in rows.items() if r["outcome"] == "kept"} == {2, 3, 4, 5}
    assert _texts(rows[3]) == ["dòng 3 được giữ vì Chênh lệch = 2.000 ≥ 1.500",
                               "dòng 3 được giữ vì Loại là Y"]
    assert _texts(rows[1]) == ["dòng 1 bị loại vì Chênh lệch = 500 < 1.500",
                               "dòng 1 bị loại vì Loại là X, khác Y"]


def test_filter_not_states_the_leaf_as_it_is_on_the_row():
    rule = [{"keep_rows": {"not": cmp("eq", C("Loại"), L("X"))}}]
    res, _ = _test(_ir([("src_a", "Bảng A")], [_clean(rule)]), _SALES)
    rows = _by_row(res)
    assert rows[1]["outcome"] == "dropped" and _texts(rows[1]) == ["dòng 1 bị loại vì Loại là X"]
    assert rows[3]["outcome"] == "kept"
    assert _texts(rows[3]) == ["dòng 3 được giữ vì Loại là Y, khác X"]


def test_filter_test_leaf_is_empty():
    samples = {"src_a": {"columns": ["Mã", "Ghi chú"], "rows": [["A", ""], ["B", "huỷ"]]}}
    rule = [{"drop_rows": {"test": "not_empty", "arg": C("Ghi chú")}}]
    res, _ = _test(_ir([("src_a", "Bảng A")], [_clean(rule)]), samples)
    rows = _by_row(res)
    assert rows[2]["outcome"] == "dropped" and _texts(rows[2]) == [
        "dòng 2 bị loại vì Ghi chú có giá trị huỷ"]
    assert _texts(rows[1]) == ["dòng 1 được giữ vì Ghi chú trống"]


def test_run_date_operand_is_the_value_the_executor_bound_from_the_frozen_clock():
    samples = {"src_a": {"columns": ["Mã", "Hạn"], "rows": [
        ["A", "20/10/2026"], ["B", "25/10/2026"], ["C", "22/10/2026"]]}}
    rule = [{"keep_rows": cmp("lt", C("Hạn"), {"run_date": True})}]
    res, _ = _test(_ir([("src_a", "Bảng A")], [_clean(rule)]), samples)
    rows = _by_row(res)
    assert {n for n, r in rows.items() if r["outcome"] == "kept"} == {1}
    assert _texts(rows[1]) == ["dòng 1 được giữ vì Hạn = 20/10/2026 < ngày chạy = 22/10/2026"]
    assert _texts(rows[3]) == ["dòng 3 bị loại vì Hạn = 22/10/2026 ≥ ngày chạy = 22/10/2026"]
    assert rows[3]["reasons"][0]["values"]["right"] == "2026-10-22"


# ── column steps ──────────────────────────────────────────────────────────────────────
def test_derive_reason_has_the_input_values_and_the_result_from_the_output_frame():
    samples = {"src_a": {"columns": ["Mã", "Giờ làm"], "rows": [["A", 215], ["B", 200]]}}
    expr = {"fn": "max", "args": [{"op": "sub", "args": [C("Giờ làm"), L(208)]}, L(0)]}
    res, _ = _test(_ir([("src_a", "Bảng A")], [_clean([{"derive": {"as": "Giờ tăng ca",
                                                                     "expr": expr}}])]), samples)
    rows = _by_row(res)
    assert res.columns == ["Mã", "Giờ làm", "Giờ tăng ca"]
    assert _texts(rows[1]) == ["Giờ tăng ca = max(215 − 208, 0) = 7"]
    assert _texts(rows[2]) == ["Giờ tăng ca = max(200 − 208, 0) = 0"]
    assert rows[1]["outcome"] == "changed" and rows[1]["cells"] == ["A", 215, 7]
    assert rows[1]["reasons"][0]["values"]["in:Giờ làm"] == 215


def test_rename_normalize_select_reason_by_column():
    samples = {"src_a": {"columns": ["Mã", "Tên", "Rác"],
                         "rows": [["A", " an ", 1], ["B", "Bo", 2]]}}
    rule = [{"rename": [{"from": "Tên", "to": "Họ tên"}]},
            {"normalize": {"column": "Họ tên", "normalizer": "trim"}},
            {"select_columns": ["Mã", "Họ tên"]}]
    res, _ = _test(_ir([("src_a", "Bảng A")], [_clean(rule)]), samples)
    rows = _by_row(res)
    assert not res.mismatch and res.columns == ["Mã", "Họ tên"]
    assert _texts(rows[1]) == ["đổi tên cột Tên → Họ tên", "Họ tên chuẩn hoá:  an  → an",
                               "giữ các cột Mã, Họ tên; bỏ cột Rác"]
    assert rows[1]["outcome"] == "changed" and rows[2]["outcome"] == "kept"
    assert _texts(rows[2])[1] == "Họ tên giữ nguyên Bo"


def test_dedupe_names_the_kept_row_per_key_and_keep_param():
    samples = {"src_a": {"columns": ["Mã", "Tiền"], "rows": [["A", 1], ["B", 2], ["A", 3]]}}
    first, _ = _test(_ir([("src_a", "Bảng A")],
                         [_clean([{"dedupe": {"keys": ["Mã"], "keep": "first"}}])]), samples)
    rows = _by_row(first)
    assert rows[3]["outcome"] == "dropped"
    assert _texts(rows[3]) == ["dòng 3 bị loại vì trùng (Mã = A) với dòng 1"]
    assert _texts(rows[1]) == ["dòng 1 được giữ, các dòng 3 trùng với nó (Mã = A)"]
    assert _texts(rows[2]) == ["dòng 2 được giữ vì không trùng (Mã = B)"]
    last, _ = _test(_ir([("src_a", "Bảng A")], [_clean([{"dedupe": {"keys": ["Mã"],
                                                                     "keep": "last"}}])]), samples)
    assert _by_row(last)[1]["outcome"] == "dropped" and _by_row(last)[3]["outcome"] == "kept"


def test_aggregate_rows_are_groups_with_member_sample_rows():
    samples = {"src_a": {"columns": ["Cửa hàng", "Tiền"], "rows": [
        ["CH1", 1000], ["CH2", 500], ["CH1", 2500]]}}
    rule = [{"aggregate": {"group_by": ["Cửa hàng"],
                           "measures": [{"col": "Tiền", "fn": "sum", "as": "Tổng"}]}}]
    res, _ = _test(_ir([("src_a", "Bảng A")], [_clean(rule, kind="aggregate")]), samples)
    assert not res.mismatch and res.columns == ["Cửa hàng", "Tổng"]
    assert [(r["row"], r["outcome"]) for r in res.rows] == [(1, "added"), (2, "added")]
    assert _texts(res.rows[0]) == ["nhóm Cửa hàng = CH1 gồm dòng 1, 3: Tổng = 3.500"]
    assert res.rows[0]["reasons"][0]["values"]["rows"] == [1, 3]


def test_filter_then_aggregate_keeps_dropped_rows_and_groups():
    samples = {"src_a": {"columns": ["Cửa hàng", "Tiền"], "rows": [
        ["CH1", 1000], ["CH2", -5], ["CH1", 2500]]}}
    rule = [{"drop_rows": cmp("lt", C("Tiền"), L(0))},
            {"aggregate": {"group_by": ["Cửa hàng"],
                           "measures": [{"col": "Tiền", "fn": "sum", "as": "Tổng"}]}}]
    res, _ = _test(_ir([("src_a", "Bảng A")], [_clean(rule)]), samples)
    assert [(r["row"], r["outcome"]) for r in res.rows] == [(1, "added"), (2, "dropped")]
    assert res.rows[1]["cells"] == ["CH2", None]  # the output's columns, read when dropped


# ── fan-in steps ──────────────────────────────────────────────────────────────────────
_TWO = {"src_a": {"columns": ["Mã", "Tiền"], "rows": [["A", 100], ["B", 200], ["C", 300]]},
        "src_b": {"columns": ["Mã", "Tiền"], "rows": [["A", 100], ["B", 250], ["D", 50]]}}


def _fan(kind, **extra):
    return {"id": "stp_x", "name": "Bước", "kind": kind, "inputs": ["src_a", "src_b"],
            "evidence": _ev(extra.pop("quote", "theo Mã")), **extra}


def test_join_pairs_rows_and_lists_rows_left_out():
    step = _fan("join", join={"left_on": ["Mã"], "right_on": ["Mã"], "how": "inner"})
    res, _ = _test(_ir([("src_a", "Bảng A"), ("src_b", "Bảng B")], [step]), _TWO,
                   labels={"bang_a_data": "Bảng A", "bang_b_data": "Bảng B"})
    assert not res.mismatch and "__row_x" not in res.columns
    assert [(r["row"], r["outcome"]) for r in res.rows] == [
        (1, "added"), (2, "added"), (3, "dropped"), (3, "dropped")]
    assert _texts(res.rows[0]) == ["ghép dòng 1 (Bảng A) với dòng 1 (Bảng B) theo Mã = A"]
    assert {t for r in res.rows[2:] for t in _texts(r)} == {
        "dòng 3 (Bảng A) không có dòng khớp để ghép (Mã = C)",
        "dòng 3 (Bảng B) không có dòng khớp để ghép (Mã = D)"}


def test_reconcile_statuses_are_the_executor_match_column_with_field_differences():
    step = _fan("reconcile", quote="đối soát theo Mã, lệch quá 10đ",
                reconcile={"keys": ["Mã"], "compare_fields": ["Tiền"], "tolerance": 10})
    res, out = _test(_ir([("src_a", "Bảng A"), ("src_b", "Bảng B")], [step]), _TWO)
    assert not res.mismatch
    got = {tuple(r["cells"][res.columns.index("Mã")] for _ in [0]): r for r in res.rows}
    assert [r["outcome"] for r in res.rows] == list(out["_match"])
    assert _texts(got[("A",)]) == ["khớp theo Mã = A (dòng 1 bên trái ↔ dòng 1 bên phải)"]
    assert _texts(got[("B",)]) == ["Tiền lệch: 200đ ≠ 250đ (chênh 50đ > dung sai 10đ)"]
    assert _texts(got[("C",)]) == ["chỉ có ở bên trái (dòng 3): Mã = C"]
    assert _texts(got[("D",)]) == ["chỉ có ở bên phải (dòng 3): Mã = D"]
    assert {RowOutcome(r["outcome"]) for r in res.rows} == {
        RowOutcome.MATCH, RowOutcome.MISMATCH, RowOutcome.MISSING_LEFT, RowOutcome.MISSING_RIGHT}


def test_concat_rows_name_their_source_table_row():
    res, _ = _test(_ir([("src_a", "Bảng A"), ("src_b", "Bảng B")],
                       [_fan("merge_concat", quote="nối hai bảng")]), _TWO,
                   labels={"bang_a_data": "Bảng A", "bang_b_data": "Bảng B"})
    assert not res.mismatch and len(res.rows) == 6
    assert _texts(res.rows[4]) == ["dòng 2 của Bảng B"] and res.rows[4]["row"] == 5


# ── reconciliation with the executor (đối chiếu) ──────────────────────────────────────
def _assert_withheld(res):
    assert res.mismatch and res.detail
    assert all(r["reasons"] == [] for r in res.rows)


def test_mutated_executor_rows_give_explain_mismatch():
    rule = [{"drop_rows": cmp("gt", C("Chênh lệch"), L(1000))}]
    ir = _ir([("src_a", "Bảng A")], [_clean(rule)])
    res, _ = _test(ir, _SALES, mutate=lambda o: o.iloc[:-1])           # one kept row lost
    _assert_withheld(res)
    res, _ = _test(ir, _SALES, mutate=lambda o: o.assign(**{"Loại": "Z"}))  # a cell changed
    _assert_withheld(res)


def test_a_leaf_evaluated_differently_from_the_executor_gives_explain_mismatch(monkeypatch):
    real = ex._row_filter

    def flipped(kind, leaf, low):  # the leaf probe says the opposite of the executor
        return real(kind, {**leaf, "cmp": "le"} if leaf.get("cmp") == "gt" else leaf, low)

    monkeypatch.setattr(ex, "_row_filter", flipped)
    rule = [{"drop_rows": cmp("gt", C("Chênh lệch"), L(1000))}]
    res, _ = _test(_ir([("src_a", "Bảng A")], [_clean(rule)]), _SALES)
    _assert_withheld(res)
    assert "lọc" in res.detail


def test_mutated_reconcile_status_gives_explain_mismatch():
    step = _fan("reconcile", reconcile={"keys": ["Mã"], "compare_fields": ["Tiền"],
                                        "tolerance": 100})
    ir = _ir([("src_a", "Bảng A"), ("src_b", "Bảng B")], [step])
    clean, _ = _test(ir, _TWO)
    assert not clean.mismatch and "mismatch" not in [r["outcome"] for r in clean.rows]
    res, _ = _test(ir, _TWO, mutate=lambda o: o.assign(_match="match"))
    _assert_withheld(res)


def test_reconcile_status_not_reproduced_by_the_field_rule_gives_explain_mismatch(monkeypatch):
    real = ex._run_contract_trial

    def all_match(spec, inputs, **kw):  # an executor whose statuses the reasons cannot derive
        sim = real(spec, inputs, **kw)
        for v in (sim.get("outputs") or {}).values():
            if isinstance(v, pd.DataFrame) and "_match" in v.columns:
                v["_match"] = "match"
        return sim

    monkeypatch.setattr(ex, "_run_contract_trial", all_match)
    step = _fan("reconcile", reconcile={"keys": ["Mã"], "compare_fields": ["Tiền"]})
    res, _ = _test(_ir([("src_a", "Bảng A"), ("src_b", "Bảng B")], [step]), _TWO,
                   mutate=lambda o: o.assign(_match="match"))
    _assert_withheld(res)
    assert "đối soát" in res.detail


def test_mutated_join_pair_gives_explain_mismatch():
    step = _fan("join", join={"left_on": ["Mã"], "right_on": ["Mã"], "how": "inner"})
    res, _ = _test(_ir([("src_a", "Bảng A"), ("src_b", "Bảng B")], [step]), _TWO,
                   mutate=lambda o: o.assign(__row_y=[2, 1]))
    _assert_withheld(res)


# ── shape, limits, purity ─────────────────────────────────────────────────────────────
def _table_validator():
    names = ("teach-skill-loop.schema.json", "process-ir.schema.json", "rule-ir.schema.json",
             "recording-param-schema.schema.json")
    docs = [json.loads((ROOT / "contracts" / "schemas" / n).read_text(encoding="utf-8"))
            for n in names]
    loop = docs[0]
    schema = {"$schema": loop["$schema"], "$id": loop["$id"],
              "$ref": "#/$defs/TeachSkillLoopTestTable", "$defs": loop["$defs"]}
    reg = Registry().with_resources((d["$id"], Resource.from_contents(d)) for d in docs)
    return Draft202012Validator(schema, registry=reg)


def test_tables_validate_against_the_contract_and_every_row_has_a_reason():
    v = _table_validator()
    rule = [{"drop_rows": cmp("gt", C("Chênh lệch"), L(1000))}]
    for res, _ in (_test(_ir([("src_a", "Bảng A")], [_clean(rule)]), _SALES),
                   _test(_ir([("src_a", "Bảng A"), ("src_b", "Bảng B")], [_fan(
                       "reconcile", reconcile={"keys": ["Mã"], "compare_fields": ["Tiền"]})]),
                       _TWO)):
        assert [e.message for e in v.iter_errors(res.table())] == []
        assert all(r["reasons"] and {x["code"] for x in r["reasons"]} <= cp.CODES
                   for r in res.rows)


def test_rows_beyond_the_limit_are_cut_and_stated(monkeypatch):
    monkeypatch.setattr(ex, "EXPLAIN_MAX_ROWS", 2)
    rule = [{"drop_rows": cmp("gt", C("Chênh lệch"), L(1000))}]
    res, _ = _test(_ir([("src_a", "Bảng A")], [_clean(rule)]), _SALES)
    assert res.truncated and len(res.rows) == 2


def test_source_and_output_rows_and_hidden_column_clash():
    frame = ex.attach_row_ids(pd.DataFrame({"Mã": ["A", "B"]}))
    src = ex.explain_rows(frame, "source_row")
    assert src.columns == ["Mã"] and _texts(src.rows[1]) == ["dòng 2 đọc từ file mẫu"]
    with pytest.raises(ex.ExplainError):
        ex.attach_row_ids(pd.DataFrame({"__row": [1]}))
    up = ex.row_input(pd.DataFrame({"Mã": ["A"], "__row_x": [3], "__row_y": [1]}))
    assert list(up.columns) == ["Mã", "__row"] and list(up["__row"]) == [1]


def test_vi_vn_numbers_and_every_code_renders():
    assert cp.number(1500) == "1.500" and cp.number(1500.5) == "1.500,5"
    assert cp.number(-2000000) == "-2.000.000" and cp.value(None) == "(trống)"
    assert cp.lead_in(5) == "Em thử trên 5 dòng mẫu:"
    assert cp.truncated_note(100, 250) == "Bảng chỉ hiện 100 trên 250 dòng."
    assert "filter_cmp" in cp.CODES and "reconcile_diff" in cp.CODES


def test_explain_modules_import_no_llm_gateway_and_own_no_copy():
    banned = ("llm", "gateway", "complete_with_tool", "teams_chat_store", "psycopg", "httpx")
    for name in ("explain.py", "explain_frame.py", "explain_fanin.py", "explain_copy.py"):
        tree = ast.parse((_PKG / name).read_text(encoding="utf-8"))
        mods = [n.module or "" for n in ast.walk(tree) if isinstance(n, ast.ImportFrom)]
        mods += [a.name for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names]
        assert not [m for m in mods if any(b in m for b in banned)], (name, mods)
    body = "".join((_PKG / n).read_text(encoding="utf-8")
                   for n in ("explain.py", "explain_frame.py", "explain_fanin.py"))
    assert "bị loại" not in body and "được giữ" not in body  # reason copy lives in explain_copy


def test_an_input_with_a_missing_row_number_is_withheld_not_raised():
    """k9 G4 second line: whatever frame shape reaches the replay, the answer is a named
    ``explain_mismatch`` (no reasons) — never a ValueError that becomes an HTTP 500."""
    rule = [{"drop_rows": cmp("gt", C("Chênh lệch"), L(1000))}]
    ir = _ir([("src_a", "Bảng A")], [_clean(rule)])
    dag = compile_ir(ir, _SALES)
    spec = next(s for s in dag.skill_specs if s["skill_id"] == "stp_x")
    frame = ex.attach_row_ids(pd.DataFrame(_SALES["src_a"]["rows"],
                                           columns=_SALES["src_a"]["columns"]))
    frame[ex.ROW] = frame[ex.ROW].astype("Int64").mask(frame.index == 0)  # one NA row id
    name = spec["inputs"][0]["name"]
    out = _run_contract_trial(spec, {name: frame}, run_clock=CLOCK)["outputs"][
        spec["outputs"][0]["name"]]
    res = ex.explain_step(ir["steps"][0], spec, {name: frame}, out, run_clock=CLOCK)
    _assert_withheld(res)


def test_a_fan_in_output_is_renumbered_as_a_created_table():
    three = pd.DataFrame({"Mã": ["A", "B"], "__row_x": [1, 2], "__row_y": [1, None],
                          ex.ROW: [1, None]})
    assert list(ex.row_input(three)[ex.ROW]) == [1, 2]
    assert list(ex.row_input(three).columns) == ["Mã", ex.ROW]
    concat = pd.DataFrame({"Mã": ["A", "B", "C"], ex.ROW: [1, 2, 1]})
    assert list(ex.row_input(concat)[ex.ROW]) == [1, 2, 3]
    kept = pd.DataFrame({"Mã": ["B", "D"], ex.ROW: [2, 4]})
    assert list(ex.row_input(kept)[ex.ROW]) == [2, 4]  # the teacher's numbers survive
