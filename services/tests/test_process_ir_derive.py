"""teach-compose-v2 f15 — IR completions from the session's data + typed question copy
(handoff ``teach-compose-v2-f15.md`` groups F1–F4, D-F15-1…4).

Offline and deterministic: the "model output" is the shape the REAL endpoint returned in the
stage-3 m2 / rc1 runs (a source without ``sample_file``; a step whose input names nothing; a
map over a parameter extracted as ``runtime`` or not at all); the samples are the tracked
golden v2 / phrasing fixtures. Each test is red when its group's fix is reverted.
"""
from __future__ import annotations

import copy
import json
import re
from pathlib import Path
from typing import Any

import pytest

from services.notifications.channels import CHANNEL_PHRASES
from services.runtime.ai.eval.teach_compose_outcome import check_phrasing, run_clock
from services.runtime.ai.eval.teach_compose_run import render_description
from services.runtime.ai.process_ir import assemble, compose, derive
from services.runtime.ai.process_ir.assemble import prepare_ir
from services.runtime.ai.trial_runner import trial_clock

FIX = Path(__file__).parent / "fixtures" / "teach_compose_golden"
_CASES = {c["id"][:4]: c for c in json.loads((FIX / "cases_v2.json").read_text("utf-8"))["cases"]}
_PHRASINGS = {p["id"]: p for p in json.loads((FIX / "rule_phrasings_v2.json")
                                               .read_text("utf-8"))["phrasings"]}
_EMPTY = {"sources": [], "steps": [], "outputs": [], "notifications": [], "approvals": [],
          "params": [], "questions": []}


def _ev(case: dict[str, Any], quote: str) -> list[dict[str, Any]]:
    assert quote in case["description"], quote
    return [{"turn": 0, "quote": quote}]


def _samples(case: dict[str, Any]) -> list[dict[str, Any]]:
    return [{"file": s["file"], "columns": s["columns"], "rows": s["rows"]}
            for s in case["samples"]]


def _compose(case: dict[str, Any], parts: dict[str, Any]):
    turns, samples = [case["description"]], _samples(case)
    ir = prepare_ir({**_EMPTY, **parts}, turns=turns, channels=CHANNEL_PHRASES,
                    samples=samples).ir
    return ir, compose.compose_from_ir(ir, turns=turns, samples=samples,
                                       run_clock=trial_clock(None))


def _status(composed) -> dict[str, Any]:
    return {n["id"]: n.get("dry_run_status") or n.get("kind")
            for n in composed.current_graph["nodes"]}


# ── F1: the uploaded sample is bound to its source from the session's records ──────────

def _tc13_parts() -> dict[str, Any]:
    """tc13 as the model answered it: no ``sample_file`` on the source."""
    c = _CASES["tc13"]
    return {"sources": [{"id": "src_so_cai", "acquire": "upload", "name": "Sổ cái doanh thu",
                         "evidence": _ev(c, "sổ cái doanh thu")}],
            "steps": [{"id": "stp_bo_tong_cong", "kind": "clean", "inputs": ["src_so_cai"],
                       "name": "Bỏ dòng Tổng cộng",
                       "rule": {"steps": [{"drop_rows": {"cmp": "eq",
                                                         "left": {"col": "Diễn giải"},
                                                         "right": {"lit": "Tổng cộng"}}}]},
                       "evidence": _ev(c, "Bên sổ cái bỏ dòng Tổng cộng ở cuối file")}]}


def test_sources_without_sample_file_are_bound_by_the_session_uploads_and_dry_run():
    """m2 F1: every source came back with ``sample_file: null`` ⇒ dry run ``no_rows``."""
    ir, composed = _compose(_CASES["tc13"], _tc13_parts())
    # the source's own name shares {so, cai, doanh, thu} with one upload only (AD-5 rule 3b)
    assert {s["id"]: s["sample_file"] for s in ir["sources"]} == {
        "src_so_cai": "so_cai_doanh_thu.xlsx"}
    assert _status(composed)["stp_bo_tong_cong"] == "pass"
    node = next(n for n in composed.current_graph["nodes"] if n["id"] == "stp_bo_tong_cong")
    assert (node["rows_before"], node["rows_after"]) == (7, 6)


def test_binding_takes_the_model_pick_only_for_an_uploaded_file():
    srcs = [{"id": "src_a", "name": "x", "sample_file": "b.csv", "evidence": []},
            {"id": "src_b", "name": "y", "sample_file": "pasted_only.xlsx", "evidence": []}]
    ups = [{"file": "a.csv", "columns": ["k"]}, {"file": "b.csv", "columns": ["k"]}]
    assert derive.bind_samples(srcs, ups) == {"src_a": ("b.csv", "model"),
                                              "src_b": ("a.csv", "binder")}


def test_ambiguous_binding_asks_a_typed_question_naming_the_files():
    srcs = [{"id": "src_a", "acquire": "upload", "name": "Nguồn một", "evidence": []},
            {"id": "src_b", "acquire": "upload", "name": "Nguồn hai", "evidence": []}]
    ups = [{"file": "x1.csv", "columns": ["k"], "rows": []},
           {"file": "x2.csv", "columns": ["k"], "rows": []}]
    out = derive.derive_ir({**_EMPTY, "sources": srcs}, ups)
    asks = [i for i in out.issues if i.code == "sample_unbound"]
    assert [i.element_id for i in asks] == ["src_a", "src_b"]
    q = assemble.attach_questions(out.ir, out.issues)["questions"][0]
    assert q["text"] == "Nguồn «Nguồn một» dùng file mẫu nào trong các file đã tải lên " \
                        "(x1.csv, x2.csv)?"
    assert q["reason"] == "sample_unbound"  # its own contract reason, not schema_invalid


# ── F2: an unsourced step input is fed by the one unclaimed upload ────────────────────

def _phrasing_extractor(pid: str, rule: dict[str, Any]):
    """The shape the real endpoint returned for rp01 (m2 diag): no source at all, the step
    reads an input id that names nothing."""
    phr = _PHRASINGS[pid]

    def run(turns: list[str], samples: list[dict[str, Any]]):
        parts = {**_EMPTY, "steps": [{"id": "stp_loc", "kind": "clean", "inputs": [f"stp_{pid}"],
                                      "name": "Lọc phiếu", "rule": rule,
                                      "evidence": [{"turn": 0, "quote": phr["phrasing"]}]}]}
        return prepare_ir(parts, turns=turns, channels=CHANNEL_PHRASES, samples=samples).ir, turns
    return run


def test_unsourced_step_reads_the_uploaded_sample_and_the_phrasing_passes():
    rule = {"steps": [{"keep_rows": {"cmp": "eq", "left": {"col": "Trạng thái"},
                                     "right": {"lit": "Đang xử lý"}}}]}
    row = check_phrasing(_PHRASINGS["rp01"], _phrasing_extractor("rp01", rule), run_clock(None))
    assert row["pass"], row


def test_unsourced_input_with_two_unclaimed_uploads_asks_and_names_them():
    phr = _PHRASINGS["rp01"]
    samples = [{"file": f, "columns": phr["columns"], "rows": phr["rows"]}
               for f in ("a.csv", "b.csv")]
    turns = [render_description({"description": phr["phrasing"], "samples": samples})]
    ir = _phrasing_extractor("rp01", {"steps": []})(turns, samples)[0]
    assert ir["sources"] == []  # never a guess between two files
    q = next(q for q in ir["questions"] if q["id"].endswith("forward_reference")
             or q["id"].endswith("dangling_reference"))
    assert "«Lọc phiếu»" in q["text"] and "(a.csv, b.csv)" in q["text"]


# ── F3: a map compiles as the map; its iterate parameter is completed ─────────────────

def _tc03_parts(params: list[dict[str, Any]]) -> dict[str, Any]:
    c = _CASES["tc03"]
    return {"params": params,
            "sources": [{"id": "src_cham_cong", "acquire": "device_recording",
                         "name": "File chấm công",
                         "map_over": {"over_param": "nha_may",
                                      "values": ["NM1", "NM2", "NM3", "NM4"]},
                         "evidence": _ev(c, "tải file chấm công")}],
            "steps": [{"id": "stp_gop", "kind": "merge_concat", "inputs": ["src_cham_cong"],
                       "name": "Gộp 4 file", "evidence": _ev(c, "Gộp 4 file")},
                      {"id": "stp_cong", "kind": "aggregate", "inputs": ["stp_gop"],
                       "name": "Cộng giờ", "rule": {"steps": [{"aggregate": {
                           "group_by": ["Mã NV"], "measures": [
                               {"fn": "sum", "col": "Giờ tăng ca", "as": "Giờ tăng ca"}]}}]},
                       "evidence": _ev(c, "cộng số giờ tăng ca theo mã nhân viên")}]}


@pytest.mark.parametrize("params", [
    [],  # m2 tc02: PARAMS [] although map_over names "kho"
    [{"id": "prm_nha_may", "param": {"key": "nha_may", "label": "Nhà máy", "type": "text",
                                     "required": True, "mode": "runtime"},
      "evidence": [{"turn": 0, "quote": "mỗi nhà máy em có một tài khoản riêng"}]}],  # rc1 tc01
], ids=["param-missing", "param-runtime"])
def test_map_source_compiles_as_a_map_with_its_fan_in_dry_run(params):
    ir, composed = _compose(_CASES["tc03"], _tc03_parts(params))
    param = next(p["param"] for p in ir["params"] if p["param"]["key"] == "nha_may")
    assert param["mode"] == "iterate"
    assert not [q for q in ir["questions"] if q["element_id"] == "src_cham_cong"]
    status = _status(composed)
    assert "stp_gop" not in status  # the map's own concat fan-in IS the merge step
    fan_in = next(k for k, n in status.items() if k.endswith("_merge"))
    assert status[fan_in] == "pass" and status["stp_cong"] == "pass"
    assert any(n.get("type") == "map" for n in composed.current_graph["nodes"])


def test_map_over_an_unusable_key_asks_by_name():
    out = derive.derive_ir({**_EMPTY, "sources": [{
        "id": "src_x", "name": "Hoá đơn", "acquire": "device_recording",
        "map_over": {"over_param": "chi nhánh"}, "evidence": []}]})
    q = assemble.attach_questions(out.ir, out.issues)["questions"]
    assert [x["element_id"] for x in q] == ["src_x"] and "«Hoá đơn»" in q[0]["text"]


# ── F4: every question names its element and the missing part ─────────────────────────

_PROCESS_IR = Path(assemble.__file__).parent


def _emitted_codes() -> set[str]:
    src = "\n".join(p.read_text("utf-8") for p in _PROCESS_IR.glob("*.py"))
    # + the codes chosen at run time (``schema_issues``; ``reference_issues`` forward/dangling)
    return set(re.findall(r'question\(\s*"([a-z_]+)"', src)) | {
        "schema_invalid", "ir_evidence_missing", "forward_reference"}


def test_every_emitted_question_code_has_a_template():
    codes = _emitted_codes()
    assert {"dangling_reference", "forward_reference", "spec_missing", "sample_unbound",
            "map_param_missing", "input_arity"} <= codes
    templates = {k.split(".")[0] for k in assemble._QUESTION_TEXT}
    assert codes <= templates, codes - templates


@pytest.mark.parametrize("code, detail, want", [
    ("dangling_reference", {"field": "inputs", "target": "stp_rp01", "files": ["rp01.csv"]},
     "Bước «Lọc» đọc dữ liệu «stp_rp01» nhưng em chưa thấy nguồn đó — dữ liệu của bước này "
     "lấy từ file nào đã tải lên (rp01.csv) hay từ trang/hệ thống nào?"),
    ("spec_missing", {"spec": "reconcile"},
     "Bước đối chiếu «Lọc» chưa nêu khoá và cột so sánh — khớp theo cột nào và so cột nào?"),
    ("input_arity", {"inputs": 3}, "Bước «Lọc» đang nhận 3 bảng đầu vào"),
    # x2 REQUEST 1: grounding candidates are named, an empty list keeps the base copy
    ("reconcile_key_missing", {"columns": ["Số HĐ"], "candidates": ["Số hoá đơn", "Mã HĐ"]},
     "Ở bước «Lọc», cột khoá Số HĐ không có ở một bên đối chiếu — cột tương ứng là cột nào "
     "trong: Số hoá đơn, Mã HĐ?"),
    ("column_missing", {"columns": ["Số tiền"], "candidates": ["Doanh thu"]},
     "Ở «Lọc», em không thấy cột Số tiền ở một bên — cột tương ứng là cột nào trong: "
     "Doanh thu?"),
    ("join_key_missing", {"columns": ["Mã"], "candidates": ["Mã hàng"]},
     "Ở bước «Lọc», cột ghép Mã không có ở một bảng — cột tương ứng là cột nào trong: "
     "Mã hàng?"),
    ("column_missing", {"columns": ["Số tiền"], "candidates": []},
     "Ở «Lọc», em không thấy cột Số tiền trong dữ liệu"),
])
def test_question_copy_names_the_element_and_the_missing_part(code, detail, want):
    from services.runtime.ai.process_ir.enums import PendingReason
    from services.runtime.ai.process_ir.validate import question

    text = assemble.question_text(question(code, "stp_loc", PendingReason.SCHEMA_INVALID,
                                           **detail), "Lọc")
    assert text.startswith(want)
    assert "xác nhận thêm trước khi chạy" not in text


def test_attached_questions_carry_the_element_name_not_the_generic_copy():
    c = copy.deepcopy(_CASES["tc13"])
    parts = _tc13_parts()
    parts["sources"].append({"id": "src_bang_ke", "acquire": "upload", "name": "Bảng kê GTGT",
                             "evidence": _ev(c, "bảng kê hoá đơn GTGT")})
    parts["steps"].append({"id": "stp_khop", "kind": "reconcile", "name": "Khớp hai bên",
                           "inputs": ["stp_bo_tong_cong", "src_bang_ke"],
                           "evidence": _ev(c, "Khớp hai bên theo số hoá đơn")})
    ir = prepare_ir({**_EMPTY, **parts}, turns=[c["description"]], channels=CHANNEL_PHRASES,
                    samples=_samples(c)).ir
    q = next(q for q in ir["questions"] if q["element_id"] == "stp_khop")
    assert q["text"].startswith("Bước đối chiếu «Khớp hai bên» chưa nêu khoá")


# ── step 0: the measurement can pass a correct v2 draft (map and non-map) ──────────────

def _record(case: dict[str, Any], composed) -> dict[str, Any]:
    """The run record the v2 runner writes for a draft (public GET shapes)."""
    return {"id": case["id"], "status": "ok", "protocol": "v2",
            "session": {"team_proposal": composed.team_proposal,
                        "current_graph": composed.current_graph, "form_draft": {}},
            "propose": {"data": composed.team_proposal},
            "specs": {s["skill_id"]: s for s in composed.skill_specs},
            "questions": {"asked": [], "unmatched": [], "credential": []}}


def test_a_correct_map_draft_is_executable_strict():
    """Before f15 no map case could pass executable-strict whatever the model answered: the
    map fan-in had no dry-run verdict (scorer: ``missing``) and the person's "gộp N file" step
    compiled to a pending second merge."""
    from services.runtime.ai.eval.teach_compose_score_v2 import normalize_case, score_executable

    c = _CASES["tc03"]
    parts = _tc03_parts([])
    parts["params"] = [{"id": "prm_tuan", "param": {
        "key": "tuan", "label": "Tuần", "type": "date", "required": True, "mode": "relative",
        "default": {"anchor": "W-1:SOW"}}, "evidence": _ev(c, "chọn tuần trước")}]
    parts["outputs"] = [{"id": "out_th", "name": "Bảng tổng hợp", "format": "xlsx",
                         "input": "stp_cong", "evidence": _ev(c, "xuất bảng tổng hợp")}]
    parts["notifications"] = [{"id": "ntf_chat", "channel": "fptchat", "after": "out_th",
                               "evidence": _ev(c, "gửi cho em qua FPT Chat")}]
    _, composed = _compose(c, parts)
    verdict = score_executable(normalize_case(c), _record(c, composed))
    assert verdict["pass"], verdict["failed"]


# ── G2 (rf1): a plan without sources reads the uploads by evidence, never stuck ─────

_PO_TURN = ("Mỗi tháng em đối soát file đơn đặt hàng với file phiếu nhập kho theo Mã PO. "
            "Xuất file Excel Kết quả.")
_PO_SAMPLES = [{"file": "don_dat_hang.csv", "columns": ["Mã PO", "Số lượng"],
                "rows": [["P1", 5], ["P2", 7]]},
               {"file": "phieu_nhap.csv", "columns": ["Mã PO", "Số lượng nhập"],
                "rows": [["P1", 5], ["P2", 6]]}]


def test_two_unsourced_inputs_bind_their_uploads_by_name_and_test():
    """hv3-04 shape (k9 G2): ``sources: []``, the reconcile reads ``stp_don_dat_hang`` and
    ``stp_phieu_nhap``; the two uploads are named alike ⇒ two upload sources, no dangling
    reference, the reconcile is testable. Red when the binder is back to 1 ↔ 1 only."""
    parts = {**_EMPTY, "steps": [{
        "id": "stp_recon", "kind": "reconcile", "name": "Đối soát",
        "inputs": ["stp_don_dat_hang", "stp_phieu_nhap"],
        "reconcile": {"keys": ["Mã PO"], "compare_fields": []},
        "evidence": [{"turn": 0, "quote": "đối soát file đơn đặt hàng với file phiếu nhập kho"}]}]}
    ir = prepare_ir(parts, turns=[_PO_TURN], channels=CHANNEL_PHRASES, samples=_PO_SAMPLES).ir
    assert {s["sample_file"] for s in ir["sources"]} == {"don_dat_hang.csv", "phieu_nhap.csv"}
    by_file = {s["sample_file"]: s["id"] for s in ir["sources"]}
    step = ir["steps"][0]
    assert step["inputs"] == [by_file["don_dat_hang.csv"], by_file["phieu_nhap.csv"]]
    assert not [q for q in ir["questions"] if "reference" in q["id"]]
    assert all(s["evidence"] and isinstance(s["evidence"][0].get("start"), int)
               for s in ir["sources"])


def test_the_one_upload_binds_even_when_the_first_reader_has_no_located_span():
    """hv3-15 shape: two readers of ``stp_tai_san``; the first one's evidence is not located
    (``evidence_missing``) — the source takes the located span of the other reader."""
    turn = "Mỗi tháng em tải file tai_san.csv rồi tính Ngày đến hạn = Ngày mua + 30 ngày."
    samples = [{"file": "tai_san.csv", "columns": ["Mã TS", "Ngày mua"],
                "rows": [["T1", "2026-01-01"]]}]
    parts = {**_EMPTY, "steps": [
        {"id": "stp_a", "kind": "clean", "name": "Tính", "inputs": ["stp_tai_san"],
         "evidence": [{"turn": 0, "quote": "câu không có trong mô tả"}]},
        {"id": "stp_b", "kind": "clean", "name": "Tính", "inputs": ["stp_tai_san"],
         "evidence": [{"turn": 0, "quote": "tính Ngày đến hạn = Ngày mua + 30 ngày"}]}]}
    ir = prepare_ir(parts, turns=[turn], channels=CHANNEL_PHRASES, samples=samples).ir
    assert [s["sample_file"] for s in ir["sources"]] == ["tai_san.csv"]
    sid = ir["sources"][0]["id"]
    assert all(st["inputs"] == [sid] for st in ir["steps"])


# ── rf2 (k9b K3): an output consumes the last step of its stream ─────────────────────

_K3_TURN = ("Mỗi tháng em tải file doanh_thu.xlsx. Giữ các dòng có Doanh thu nhỏ hơn Chỉ tiêu. "
            "Xuất file Excel Kết quả.")
_K3_SAMPLE = [{"file": "doanh_thu.xlsx", "columns": ["Mã", "Doanh thu", "Chỉ tiêu"],
               "rows": [["N1", "900", "1000"], ["N2", "1500", "1000"]]}]


def _k3_parts(*filters: str) -> dict[str, Any]:
    ev = [{"turn": 0, "quote": "Giữ các dòng có Doanh thu nhỏ hơn Chỉ tiêu"}]
    rule = {"steps": [{"keep_rows": {"cmp": "lt", "left": {"col": "Doanh thu"},
                                     "right": {"col": "Chỉ tiêu"}}}]}
    return {**_EMPTY,
            "sources": [{"id": "src_dt", "acquire": "upload", "sample_file": "doanh_thu.xlsx",
                         "evidence": [{"turn": 0, "quote": "tải file doanh_thu.xlsx"}]}],
            "steps": [{"id": f, "kind": "clean", "inputs": ["src_dt"], "rule": rule,
                       "evidence": ev} for f in filters],
            "outputs": [{"id": "out_kq", "name": "Kết quả", "format": "xlsx", "input": "src_dt",
                         "evidence": [{"turn": 0, "quote": "Xuất file Excel Kết quả"}]}]}


def test_an_output_reading_the_source_reads_the_one_dead_end_step_of_its_stream():
    """k9b K3 (tc09 shape): the model wired the report to the SOURCE while the filter's result
    went nowhere ⇒ ``rows_extra`` forever. Red when ``prepare_ir`` stops rewiring."""
    prepared = prepare_ir(_k3_parts("stp_loc"), turns=[_K3_TURN], channels=CHANNEL_PHRASES,
                          samples=_K3_SAMPLE)
    assert prepared.ir["outputs"][0]["input"] == "stp_loc"
    assert ("input_rewired", "out_kq") in {(i.code, i.element_id) for i in prepared.issues}
    assert prepared.ir["questions"] == []


def test_several_dead_ends_are_asked_never_guessed():
    prepared = prepare_ir(_k3_parts("stp_a", "stp_b"), turns=[_K3_TURN],
                          channels=CHANNEL_PHRASES, samples=_K3_SAMPLE)
    assert prepared.ir["outputs"][0]["input"] == "src_dt"
    asked = {(q["element_id"], q["id"]) for q in prepared.ir["questions"]}
    assert asked == {("stp_a", "q_stp_a_unused_step_output"),
                     ("stp_b", "q_stp_b_unused_step_output")}


def test_a_reconcile_reading_a_source_reads_its_clean_step_when_that_step_feeds_nothing():
    """k9b K3 (generic lane): the reconcile read ``src_ton`` while ``stp_clean_ton`` (clean of
    that source) fed nothing — the cleaning was done and dropped. Red when only outputs are
    rewired."""
    turn = ("Em tải file ton.xlsx và file so.xlsx. Bỏ các dòng có Trạng thái là Ngừng. "
            "Đối soát theo Mã hàng, so sánh Số lượng. Xuất file Excel Kết quả.")
    samples = [{"file": "ton.xlsx", "columns": ["Mã hàng", "Số lượng", "Trạng thái"],
                "rows": [["A", "1", "Bán"], ["B", "2", "Ngừng"]]},
               {"file": "so.xlsx", "columns": ["Mã hàng", "Số lượng"],
                "rows": [["A", "1"], ["B", "3"]]}]
    ev = [{"turn": 0, "quote": "Đối soát theo Mã hàng, so sánh Số lượng"}]
    parts = {**_EMPTY,
             "sources": [{"id": "src_ton", "acquire": "upload", "sample_file": "ton.xlsx",
                          "evidence": [{"turn": 0, "quote": "tải file ton.xlsx"}]},
                         {"id": "src_so", "acquire": "upload", "sample_file": "so.xlsx",
                          "evidence": [{"turn": 0, "quote": "file so.xlsx"}]}],
             "steps": [{"id": "stp_clean_ton", "kind": "clean", "inputs": ["src_ton"],
                        "evidence": [{"turn": 0, "quote": "Bỏ các dòng có Trạng thái là Ngừng"}],
                        "rule": {"steps": [{"drop_rows": {"cmp": "eq",
                                                          "left": {"col": "Trạng thái"},
                                                          "right": {"lit": "Ngừng"}}}]}},
                       {"id": "stp_rec", "kind": "reconcile", "inputs": ["src_ton", "src_so"],
                        "evidence": ev, "reconcile": {"keys": ["Mã hàng"],
                                                      "compare_fields": ["Số lượng"],
                                                      "tolerance": 0}}],
             "outputs": [{"id": "out_kq", "name": "Kết quả", "format": "xlsx", "input": "stp_rec",
                          "evidence": [{"turn": 0, "quote": "Xuất file Excel Kết quả"}]}]}
    ir = prepare_ir(parts, turns=[turn], channels=CHANNEL_PHRASES, samples=samples).ir
    rec = next(s for s in ir["steps"] if s["id"] == "stp_rec")
    assert rec["inputs"] == ["stp_clean_ton", "src_so"]
    assert [s["id"] for s in ir["steps"]] == ["stp_clean_ton", "stp_rec"]
    assert not [q for q in ir["questions"] if q["id"].endswith("unused_step_output")]
