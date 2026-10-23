"""Final exam of a taught process (spec teach-compose-v2 T-21: R-23, D-27, D-29).

* the whole IR is compiled and dry-run end to end, the terminal frame is diffed against the
  teacher's expected table by ``_intake_golden.compute_golden_diff``;
* pass ⇔ 100 %, no missing / extra row, no differing cell, no expected column absent;
* an expected column the actual result lacks FAILS with its name (T-17a risk: the diff alone
  skips it and reports 100 %) — pinned on golden v3 tc13;
* suspects = skill letters by deterministic lineage; no key ⇒ "Cột nào xác định một dòng?";
* refusals are named (pending / failing DAG, ungrounded IR, ambiguous output).
"""
from __future__ import annotations

import ast
import copy
import json
from pathlib import Path

import pytest
from jsonschema import Draft202012Validator
from prometheus_client import REGISTRY
from referencing import Registry, Resource

from services.notifications.channels import CHANNEL_PHRASES
from services.runtime.ai.process_ir import exam
from services.runtime.ai.process_ir.assemble import prepare_ir
from services.runtime.ai.trial_runner import trial_clock

_ROOT = Path(__file__).resolve().parents[2]
_FIX = Path(__file__).parent / "fixtures" / "teach_compose_golden"
_SCHEMAS = _ROOT / "contracts" / "schemas"
_CLOCK = trial_clock(None)
_GROUNDED = {"value_leaves": 2, "ungrounded": 0}
_TEXT = ("Em tải lên file đơn hàng. Bỏ các đơn Đã huỷ. "
         "Cộng Số tiền theo Kho thành Tổng. Xuất file tổng hợp.")


def _ev(quote: str) -> list[dict]:
    assert quote in _TEXT, quote
    return [{"turn": 0, "quote": quote}]


_SAMPLES = [{"file": "don_hang.xlsx", "columns": ["Mã đơn", "Kho", "Trạng thái", "Số tiền"],
             "rows": [["D1", "Bắc", "Mới", 100], ["D2", "Bắc", "Đã huỷ", 50],
                      ["D3", "Nam", "Mới", 200], ["D4", "Nam", "Mới", 300],
                      ["D5", "Tây", "Đã huỷ", 70]]}]
_EXPECTED = {"columns": ["Kho", "Tổng"], "rows": [["Bắc", 100], ["Nam", 500]]}


def _parts(*, drop: str = "Đã huỷ", measure: str = "sum") -> dict:
    return {
        "sources": [{"id": "src_don", "acquire": "upload", "name": "File đơn hàng",
                     "evidence": _ev("file đơn hàng")}],
        "steps": [
            {"id": "stp_bo_huy", "kind": "clean", "inputs": ["src_don"], "name": "Bỏ đơn huỷ",
             "rule": {"steps": [{"drop_rows": {"cmp": "eq", "left": {"col": "Trạng thái"},
                                               "right": {"lit": drop}}}]},
             "evidence": _ev("Bỏ các đơn Đã huỷ")},
            {"id": "stp_tong", "kind": "aggregate", "inputs": ["stp_bo_huy"],
             "name": "Cộng theo kho",
             "rule": {"steps": [{"aggregate": {"group_by": ["Kho"], "measures": [
                 {"col": "Số tiền", "fn": measure, "as": "Tổng"}]}}]},
             "evidence": _ev("Cộng Số tiền theo Kho thành Tổng")}],
        "outputs": [{"id": "out_tong", "name": "File tổng hợp", "format": "xlsx",
                     "input": "stp_tong", "evidence": _ev("Xuất file tổng hợp")}],
        "notifications": [], "approvals": [], "params": [], "questions": []}


def _ir(**kw) -> dict:
    return prepare_ir(_parts(**kw), turns=[_TEXT], channels=CHANNEL_PHRASES,
                      samples=_SAMPLES).ir


def _grade(ir=None, expected=None, keys=("Kho",), grounding=None, **kw) -> exam.ExamOutcome:
    return exam.grade(_ir() if ir is None else ir, _SAMPLES,
                      _EXPECTED if expected is None else expected, keys=list(keys),
                      grounding=_GROUNDED if grounding is None else grounding,
                      run_clock=_CLOCK, **kw)


def _letters(ir: dict) -> dict[str, str]:
    from services.runtime.ai.process_ir.assemble import upgrade_ir

    up = upgrade_ir(ir)
    return {el["id"]: el["letter"] for s in ("sources", "steps", "outputs") for el in up[s]}


@pytest.fixture(scope="module")
def exam_schema():
    names = ("teach-skill-loop.schema.json", "process-ir.schema.json", "rule-ir.schema.json",
             "recording-param-schema.schema.json")
    docs = [json.loads((_SCHEMAS / n).read_text("utf-8")) for n in names]
    registry = Registry().with_resources((d["$id"], Resource.from_contents(d)) for d in docs)
    loop = docs[0]
    validator = Draft202012Validator(
        {"$schema": loop["$schema"], "$id": loop["$id"],
         "$ref": "#/$defs/TeachSkillLoopExamResult", "$defs": loop["$defs"]}, registry=registry)
    return validator.validate


# ── verdicts ────────────────────────────────────────────────────────────────────────────

def test_matching_result_passes_and_fits_the_contract(exam_schema):
    out = _grade()
    assert out.result["result"] == "pass" and out.result["match_pct"] == 100.0
    assert out.result["suspects"] == [] and out.missing_columns == () and out.question is None
    assert out.result["missing_columns"] == []
    assert out.result["grounding"] == {"value_leaves": 2, "ungrounded": 0}
    assert out.result["ir_digest"] == exam.ir_digest(_ir()) and out.terminal == "stp_tong"
    exam_schema(out.result)


def test_one_differing_column_fails_and_names_the_skill_that_wrote_it(exam_schema):
    ir = _ir(measure="max")                               # Nam: max 300 ≠ expected 500
    out = _grade(ir)
    assert out.result["result"] == "fail"
    assert [(d["col"], d["actual"], d["expected"]) for d in out.result["value_differs"]] == \
        [("Tổng", 300, 500)]
    assert out.result["suspects"] == [_letters(ir)["stp_tong"]]   # the aggregate, not the filter
    exam_schema(out.result)


def test_differing_value_passed_through_unchanged_names_the_skill_that_wrote_it():
    """Lineage, not 'the last skill': D3's amount comes unchanged from the source."""
    parts = _parts()
    parts["steps"] = parts["steps"][:1]
    parts["outputs"][0]["input"] = "stp_bo_huy"
    ir = prepare_ir(parts, turns=[_TEXT], channels=CHANNEL_PHRASES, samples=_SAMPLES).ir
    expected = {"columns": ["Mã đơn", "Số tiền"],
                "rows": [["D1", 100], ["D3", 999], ["D4", 300]]}
    out = _grade(ir, expected=expected, keys=("Mã đơn",))
    assert out.result["result"] == "fail" and out.terminal == "stp_bo_huy"
    assert out.result["suspects"] == [_letters(ir)["src_don"]]


def test_missing_row_fails_and_names_the_rule_that_dropped_it(exam_schema):
    expected = {"columns": ["Kho", "Tổng"], "rows": [["Bắc", 100], ["Nam", 500], ["Tây", 70]]}
    out = _grade(expected=expected)
    assert out.result["result"] == "fail" and out.result["missing"] == [{"Kho": "Tây"}]
    assert out.result["suspects"] == [_letters(_ir())["stp_bo_huy"]]
    exam_schema(out.result)


def test_extra_row_fails_and_names_the_row_rule_on_its_path():
    out = _grade(expected={"columns": ["Kho", "Tổng"], "rows": [["Nam", 500]]})
    assert out.result["result"] == "fail" and out.result["extra"] == [{"Kho": "Bắc"}]
    assert out.result["suspects"] == [_letters(_ir())["stp_bo_huy"]]


def test_expected_column_absent_from_the_actual_result_fails_named(exam_schema):
    """T-17a risk: compute_golden_diff alone skips 'Ghi chú' and says 100 %."""
    expected = {"columns": ["Kho", "Tổng", "Ghi chú"], "rows": [["Bắc", 100, "ok"],
                                                               ["Nam", 500, "ok"]]}
    out = _grade(expected=expected)
    assert out.result["result"] == "fail" and out.missing_columns == ("Ghi chú",)
    assert out.result["missing_columns"] == ["Ghi chú"]  # x6 R1: named in the contract
    exam_schema(out.result)
    assert {d["col"] for d in out.result["value_differs"]} == {"Ghi chú"}
    assert out.result["suspects"] == [_letters(_ir())["stp_tong"]]  # producer of the result


def test_blank_expected_column_absent_still_fails():
    """No differing cell (both sides empty) — the missing column alone decides."""
    expected = {"columns": ["Kho", "Tổng", "Ghi chú"], "rows": [["Bắc", 100, None],
                                                               ["Nam", 500, ""]]}
    out = _grade(expected=expected)
    assert out.result["value_differs"] == [] and out.result["match_pct"] == 100.0
    assert out.result["result"] == "fail" and out.missing_columns == ("Ghi chú",)


def test_column_dropped_by_the_output_projection_suspects_the_output():
    parts = _parts()
    parts["outputs"][0]["columns"] = ["Kho"]
    ir = prepare_ir(parts, turns=[_TEXT], channels=CHANNEL_PHRASES, samples=_SAMPLES).ir
    out = _grade(ir)
    assert out.result["result"] == "fail" and out.missing_columns == ("Tổng",)
    assert out.result["suspects"] == [_letters(ir)["out_tong"]]


def test_golden_v3_reconcile_case_lacking_expected_columns_does_not_pass():
    """tc13 (golden v3): the reconcile output carries 'Số tiền_left/_right' + '_match', the
    expected result 'Số tiền', 'Doanh thu chưa thuế', 'Kết quả' — keys alone match 7/7."""
    case = next(c for c in json.loads((_FIX / "cases_v3.json").read_text("utf-8"))["cases"]
                if c["id"].startswith("tc13"))
    turn = case["description"]

    def ev(quote: str) -> list[dict]:
        return [{"turn": 0, "quote": quote}]

    parts = {
        "sources": [{"id": "src_so_cai", "acquire": "upload", "name": "Sổ cái doanh thu",
                     "evidence": ev("sổ cái doanh thu")},
                    {"id": "src_gtgt", "acquire": "upload", "name": "Bảng kê hoá đơn GTGT",
                     "evidence": ev("bảng kê hoá đơn GTGT")}],
        "steps": [
            {"id": "stp_bo_tong", "kind": "clean", "inputs": ["src_so_cai"],
             "name": "Bỏ dòng Tổng cộng", "evidence": ev("Bên sổ cái bỏ dòng Tổng cộng"),
             "rule": {"steps": [{"drop_rows": {"cmp": "eq", "left": {"col": "Diễn giải"},
                                               "right": {"lit": "Tổng cộng"}}}]}},
            {"id": "stp_khop", "kind": "reconcile", "inputs": ["stp_bo_tong", "src_gtgt"],
             "name": "Khớp hai bên", "evidence": ev("Khớp hai bên theo số hoá đơn"),
             "reconcile": {"keys": ["Số hoá đơn"], "compare_fields": ["Số tiền"],
                           "tolerance": 0}}],
        "outputs": [{"id": "out_kq", "name": "File kết quả", "format": "xlsx",
                     "input": "stp_khop", "evidence": ev("xuất file kết quả cho em")}],
        "notifications": [], "approvals": [], "params": [], "questions": []}
    samples = [{k: s[k] for k in ("file", "columns", "rows")} for s in case["samples"]]
    ir = prepare_ir(parts, turns=[turn], channels=CHANNEL_PHRASES, samples=samples).ir
    want = case["expected_result"]
    raw = _golden_diff_on_keys_only(ir, samples, want)
    assert raw["match_pct"] == 100.0           # the silent pass the exam must not inherit
    out = exam.grade(ir, samples, want, keys=want["keys"], grounding=_GROUNDED, run_clock=_CLOCK)
    assert out.result["result"] == "fail"
    assert set(out.missing_columns) == {"Số tiền", "Doanh thu chưa thuế", "Kết quả"}
    assert out.result["suspects"] == [_letters(ir)["stp_khop"]]


def _golden_diff_on_keys_only(ir, samples, want):
    from services.api._intake_golden import compute_golden_diff
    from services.runtime.ai.process_ir.exam import _full_run, _Lineage

    completed, run = _full_run(ir, samples, _CLOCK)
    actual = _Lineage(completed, run).frames["stp_khop"]
    expected = exam._expected_frame(want)
    return compute_golden_diff(actual, expected, keys=want["keys"], tolerance=0)


# ── keys ────────────────────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("keys", [(), ("  ",)])
def test_no_key_named_asks_which_column_identifies_a_row(keys, exam_schema):
    out = _grade(keys=keys)
    assert out.result["result"] == "key_error" and out.result["match_pct"] is None
    assert out.question == exam.KEY_QUESTION == "Cột nào xác định một dòng?"
    assert out.result["key_error"] == exam.KEY_QUESTION
    exam_schema(out.result)


def test_key_absent_on_a_side_is_a_key_error_never_a_percentage():
    out = _grade(keys=("Mã kho",))
    assert out.result["result"] == "key_error" and out.result["match_pct"] is None
    assert "Mã kho" in out.result["key_error"] and out.question is None


def test_non_unique_key_is_a_key_error_with_the_question():
    expected = {"columns": ["Kho", "Tổng"], "rows": [["Bắc", 100], ["Bắc", 100], ["Nam", 500]]}
    out = _grade(expected=expected)
    assert out.result["result"] == "key_error" and out.question == exam.KEY_QUESTION


def test_unreadable_expected_result_is_a_key_error():
    out = _grade(expected={"columns": [], "rows": []})
    assert out.result["result"] == "key_error" and out.result["match_pct"] is None


# ── refusals ────────────────────────────────────────────────────────────────────────────

def test_ungrounded_ir_is_refused_before_running():
    with pytest.raises(exam.ExamRefused) as err:
        _grade(grounding={"value_leaves": 3, "ungrounded": 1})
    assert err.value.code == "IR_UNGROUNDED"
    with pytest.raises(ValueError):
        _grade(grounding={"value_leaves": -1, "ungrounded": 0})


def test_pending_skill_refuses_the_exam_with_its_element():
    ir = _ir()
    ir["questions"] = [{"id": "q_stp_tong_x", "element_id": "stp_tong",
                        "reason": "rule_needs_values", "text": "Cộng cột nào?", "detail": {}}]
    with pytest.raises(exam.ExamRefused) as err:
        _grade(ir)
    assert err.value.code == exam.DAG_NOT_RUNNABLE and "stp_tong" in err.value.element_ids


def test_failing_skill_in_the_full_run_refuses_the_exam():
    ir = _ir(drop="Mới")                    # keeps only cancelled orders: Nam disappears
    ir["steps"][0]["rule"] = {"steps": [{"drop_rows": {"cmp": "ne", "left": {"col": "Kho"},
                                                       "right": {"lit": "__none__"}}}]}
    with pytest.raises(exam.ExamRefused) as err:
        _grade(ir)                          # the rule leaves no row ⇒ the DAG does not run
    assert err.value.code == exam.DAG_NOT_RUNNABLE and "stp_bo_huy" in err.value.element_ids


def test_several_outputs_need_the_one_to_grade():
    ir = _ir()
    second = copy.deepcopy(ir["outputs"][0])
    second.update(id="out_hai", letter="Z")
    ir["outputs"].append(second)
    with pytest.raises(exam.ExamRefused) as err:
        _grade(ir)
    assert err.value.code == exam.OUTPUT_AMBIGUOUS
    assert _grade(ir, output_id="out_tong").result["result"] == "pass"


# ── digest, determinism, purity, metric ─────────────────────────────────────────────────

def test_ir_digest_ignores_review_and_tracks_every_other_change():
    ir = _ir()
    base = exam.ir_digest(ir)
    reviewed = copy.deepcopy(ir)
    reviewed["steps"][0]["review"] = {"state": "locked"}
    assert exam.ir_digest(reviewed) == base and len(base) == 64
    edited = copy.deepcopy(ir)
    edited["steps"][0]["name"] = "Bỏ đơn đã huỷ"
    assert exam.ir_digest(edited) != base


def test_same_inputs_give_byte_identical_results():
    a = json.dumps(_grade(_ir(measure="max")).result, ensure_ascii=False, sort_keys=True)
    b = json.dumps(_grade(_ir(measure="max")).result, ensure_ascii=False, sort_keys=True)
    assert a == b


def test_exam_counts_each_verdict():
    def value(result):
        return REGISTRY.get_sample_value("agentos_teach_exam_total", {"result": result}) or 0.0

    before = {r: value(r) for r in ("pass", "fail", "key_error")}
    _grade()
    _grade(_ir(measure="max"))
    _grade(keys=())
    assert {r: value(r) - before[r] for r in before} == {"pass": 1, "fail": 1, "key_error": 1}


def test_exam_module_never_reaches_a_model_or_the_chat_log():
    tree = ast.parse((_ROOT / "services/runtime/ai/process_ir/exam.py").read_text("utf-8"))
    names = [a.name for n in ast.walk(tree) if isinstance(n, (ast.Import, ast.ImportFrom))
             for a in n.names] + [n.module or "" for n in ast.walk(tree)
                                  if isinstance(n, ast.ImportFrom)]
    banned = ("llm", "gateway", "complete_with_tool", "teams_chat_store", "psycopg", "httpx")
    assert not [n for n in names if any(b in n for b in banned)]


def test_exam_reads_full_frames_through_the_public_dry_run_accessor():
    """x6 R2: the exam grades whole tables — a frame beyond dryrun.FRAME_ROWS keeps every
    row, read through the public ``dry_run_full`` (no private ``_Run`` use)."""
    from services.runtime.ai.process_ir import dryrun

    rows = [[f"D{i}", "Bắc", "Đã huỷ" if i % 7 == 0 else "Mới", 10] for i in range(1, 71)]
    samples = [{**_SAMPLES[0], "rows": rows}]
    ir = prepare_ir(_parts(), turns=[_TEXT], channels=CHANNEL_PHRASES, samples=samples).ir
    _completed, run = exam._full_run(ir, samples, _CLOCK)
    assert isinstance(run, dryrun.FullDryRun)
    assert len(run.frames["stp_bo_huy"]) == 60 > dryrun.FRAME_ROWS
    out = exam.grade(ir, samples, {"columns": ["Kho", "Tổng"], "rows": [["Bắc", 600]]},
                     keys=["Kho"], grounding=_GROUNDED, run_clock=_CLOCK)
    assert out.result["result"] == "pass"
    tree = ast.parse((Path(exam.__file__)).read_text(encoding="utf-8"))
    names = [a.name for n in ast.walk(tree) if isinstance(n, ast.ImportFrom)
             and (n.module or "").endswith("dryrun") for a in n.names]
    assert names and not [x for x in names if x.startswith("_")], names
