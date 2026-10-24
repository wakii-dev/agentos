"""teach-compose-v2 x2 — stage-3 m3 groups G-R2, G-A, G-X, G-O, G-N (handoff
``teach-compose-v2-x2.md``).

Offline and deterministic: each IR is the shape the REAL endpoint returned in the m3 runs (a
reconcile naming its key / compared column as ONE side spells it; a join of three tables; a
source acquired through ``mcp`` with no tool; an output listing columns nobody said; a
recipient written only as a label next to the address; a tolerance said with a count noun);
the samples are the tracked golden / held-out v2 fixtures. Every test is red when its
group's fix is reverted.
"""
from __future__ import annotations

import copy
import json
from collections import Counter
from pathlib import Path
from typing import Any

from services.notifications.channels import CHANNEL_PHRASES
from services.runtime.ai.process_ir import business_checks, compose
from services.runtime.ai.process_ir.assemble import prepare_ir
from services.runtime.ai.process_ir.ground_columns import plan_step, source_frames
from services.runtime.ai.process_ir.validate import stream_columns
from services.runtime.ai.trial_runner import trial_clock
from services.runtime.notify_recipient_policy import RecipientPolicy

FIX = Path(__file__).parent / "fixtures" / "teach_compose_golden"
_CASES = {c["id"][:4]: c for c in json.loads((FIX / "cases_v2.json").read_text("utf-8"))["cases"]}
_CASES.update({c["id"][:4]: c for c in json.loads((FIX / "heldout_v2.json")
                                                     .read_text("utf-8"))["cases"]})
_EMPTY = {"sources": [], "steps": [], "outputs": [], "notifications": [], "approvals": [],
          "params": [], "questions": []}


def _ev(case: dict[str, Any], quote: str) -> list[dict[str, Any]]:
    assert quote in case["description"], quote
    return [{"turn": 0, "quote": quote}]


def _samples(case: dict[str, Any]) -> list[dict[str, Any]]:
    return [{"file": s["file"], "columns": s["columns"], "rows": s["rows"]}
            for s in case["samples"]]


def _prepare(case: dict[str, Any], parts: dict[str, Any], samples=None, **kw):
    return prepare_ir({**_EMPTY, **parts}, turns=[case["description"]], channels=CHANNEL_PHRASES,
                      samples=samples if samples is not None else _samples(case), **kw)


def _compose(case: dict[str, Any], parts: dict[str, Any], samples=None):
    samples = samples if samples is not None else _samples(case)
    ir = _prepare(case, parts, samples).ir
    return ir, compose.compose_from_ir(ir, turns=[case["description"]], samples=samples,
                                       run_clock=trial_clock(None))


def _spec(composed, skill_id: str) -> dict[str, Any]:
    return next(s for s in composed.skill_specs if s["skill_id"] == skill_id)


def _node(composed, node_id: str) -> dict[str, Any]:
    return next(n for n in composed.current_graph["nodes"] if n["id"] == node_id)


def _src(sid: str, case: dict[str, Any], file: str, quote: str, acquire: str = "upload"):
    return {"id": sid, "acquire": acquire, "sample_file": file, "name": quote,
            "evidence": _ev(case, quote)}


# ── G-R2: reconcile columns grounded on both sample frames ─────────────────────────────

def _tc13_parts(tolerance: float = 0) -> dict[str, Any]:
    """m3 replay of the real answer: compare ``Số tiền`` (ledger only), key ``Số hoá đơn``."""
    c = _CASES["tc13"]
    return {"sources": [_src("src_so_cai", c, "so_cai_doanh_thu.xlsx", "sổ cái doanh thu"),
                        _src("src_bang_ke", c, "bang_ke_gtgt.xlsx", "bảng kê hoá đơn GTGT")],
            "steps": [{"id": "stp_bo_tong_cong", "kind": "clean", "inputs": ["src_so_cai"],
                       "name": "Bỏ dòng Tổng cộng",
                       "rule": {"steps": [{"drop_rows": {"cmp": "eq",
                                                         "left": {"col": "Diễn giải"},
                                                         "right": {"lit": "Tổng cộng"}}}]},
                       "evidence": _ev(c, "Bên sổ cái bỏ dòng Tổng cộng ở cuối file")},
                      {"id": "stp_khop", "kind": "reconcile",
                       "inputs": ["stp_bo_tong_cong", "src_bang_ke"], "name": "Khớp hai bên",
                       "reconcile": {"keys": ["Số hoá đơn"], "compare_fields": ["Số tiền"],
                                     "tolerance": tolerance},
                       "evidence": _ev(c, "Khớp hai bên theo số hoá đơn")}]}


def test_tc13_compare_column_named_on_one_side_is_paired_by_the_sample_and_dry_runs():
    """m3 G-R2: ``column_missing 'Số tiền'`` — the VAT list spells it ``Doanh thu chưa thuế``."""
    _, composed = _compose(_CASES["tc13"], _tc13_parts())
    ops = _spec(composed, "stp_khop")["operations"]
    assert [o["kind"] for o in ops] == ["transform", "reconcile"]
    assert ops[0]["params"]["rules"] == [{"type": "rename",
                                          "map": {"Doanh thu chưa thuế": "Số tiền"}}]
    assert ops[1]["params"]["right_ref"] == ops[0]["id"]
    assert ops[1]["params"]["compare_fields"] == ["Số tiền"]
    assert _node(composed, "stp_khop")["dry_run_status"] == "pass"
    status = Counter(r[composed.dry_run.frames["stp_khop"]["columns"].index("_match")]
                     for r in composed.dry_run.frames["stp_khop"]["rows"])
    # the golden's own reconcile expectation: 3 matched, 1 mismatched (103), 2 / 1 one-sided
    assert status == {"match": 3, "mismatch": 1, "missing_right": 2, "missing_left": 1}


def test_tc01_keys_and_compare_spelled_differently_by_bi_are_paired_with_normalisation():
    """m3 G-R2 tc01 replay: keys from the invoice header, compare from the BI header."""
    c = _CASES["tc01"]
    parts = {"sources": [_src("src_hd", c, "hoadon_chi_nhanh_a.xlsx",
                              "vào cổng hoá đơn điện tử", "device_recording"),
                         _src("src_bi", c, "bi_chi_tiet_ban_hang.csv",
                              "tải báo cáo chi tiết bán hàng tháng trước", "device_recording")],
             "steps": [{"id": "stp_doi_chieu", "kind": "reconcile", "inputs": ["src_hd", "src_bi"],
                        "reconcile": {"keys": ["Ký hiệu hóa đơn", "Số hóa đơn"],
                                      "compare_fields": ["Thành Tiền"], "tolerance": 1000},
                        "evidence": _ev(c, "khớp 1-1 hoá đơn với BI theo ký hiệu + số hoá đơn, "
                                           "lệch tổng tiền quá 1.000đ là lệch")}]}
    ir = _prepare(c, parts).ir
    plan = plan_step(ir["steps"][0], ir, source_frames(ir, _samples(c)),
                     stream_columns(ir, _samples(c)).get)
    assert plan.keys == [("Ký hiệu hóa đơn", "Ký hiệu HĐ"), ("Số hóa đơn", "Số Hóa Đơn Đỏ")]
    assert plan.compare == [("Tổng tiền thanh toán", "Thành Tiền")]
    assert "strip_leading_zeros" in plan.key_normalize  # 0000123 ↔ 123
    assert not [q for q in ir["questions"] if q["element_id"] == "stp_doi_chieu"]


def test_an_undecidable_counterpart_is_a_question_naming_the_candidates():
    """With a 2.000.000đ tolerance both VAT amounts agree with ``Số tiền`` on every row: the
    sample cannot decide ⇒ asked, never a guess."""
    c = copy.deepcopy(_CASES["tc13"])
    parts = _tc13_parts(tolerance=2_000_000)
    issues = business_checks.business_issues(
        _prepare(c, parts).ir, turns=[c["description"]], samples=_samples(c))
    hit = [i for i in issues if i.element_id == "stp_khop" and i.code == "column_missing"]
    assert hit and set(hit[0].detail["candidates"]) == {"Doanh thu chưa thuế", "Thuế GTGT"}


# ── G-A: an N-way join compiles in IR order ────────────────────────────────────────────

def _tc11_parts() -> dict[str, Any]:
    c = _CASES["tc11"]
    srcs = [("src_dau", "ton_dau_ky.xlsx", "Tồn đầu kỳ"),
            ("src_nhap", "nhap_kho.xlsx", "Nhập kho trong kỳ"),
            ("src_xuat", "xuat_kho.xlsx", "Xuất kho trong kỳ")]
    return {"sources": [_src(i, c, f, q, "device_recording") for i, f, q in srcs],
            "steps": [{"id": "stp_ghep", "kind": "join", "name": "Ghép 3 bảng",
                       "inputs": [i for i, _, _ in srcs],
                       "join": {"left_on": ["Mã hàng"], "right_on": ["Mã hàng"], "how": "outer"},
                       "evidence": _ev(c, "Ghép 3 bảng theo mã hàng")}]}


def test_tc11_three_table_join_is_one_join_over_every_input_and_dry_runs():
    """m3 G-A: ``join cần 2 nguồn vào, nhận 3``."""
    _, composed = _compose(_CASES["tc11"], _tc11_parts())
    (op,) = _spec(composed, "stp_ghep")["operations"]
    assert op["params"] == {"mode": "join", "join_key": ["Mã hàng"], "join_how": "outer"}
    assert len(op["input_ref"]) == 3
    node = _node(composed, "stp_ghep")
    assert (node["dry_run_status"], node["rows_after"]) == ("pass", 6)  # SP01..SP06


def test_a_join_key_spelled_differently_on_a_later_table_chains_two_way_joins():
    c = copy.deepcopy(_CASES["tc11"])
    samples = _samples(c)
    samples[2]["columns"] = ["Mã SP", "Xuất"]  # the third report spells the key its own way
    _, composed = _compose(c, _tc11_parts(), samples)
    ops = _spec(composed, "stp_ghep")["operations"]
    assert [(o["params"]["left_on"], o["params"]["right_on"]) for o in ops] == [
        (["Mã hàng"], ["Mã hàng"]), (["Mã hàng"], ["Mã SP"])]
    assert ops[1]["input_ref"][0] == ops[0]["id"]
    assert _node(composed, "stp_ghep")["dry_run_status"] == "pass"


# ── G-X: a system read without a tool is asked as a source question ────────────────────

def test_an_mcp_source_without_a_tool_is_pending_with_a_source_question():
    c = _CASES["tc05"]
    parts = {"sources": [_src("src_so_phu", c, "so_phu_tien_gui.xlsx",
                              "tải sổ phụ tiền gửi từ phần mềm kế toán", "mcp")]}
    _, composed = _compose(c, parts)
    node = _node(composed, "src_so_phu")
    assert (node["kind"], node["reason"]) == ("pending", "schema_invalid")
    assert node["question"].startswith("Nguồn «tải sổ phụ tiền gửi từ phần mềm kế toán» đọc "
                                       "qua hệ thống (mcp)")


# ── G-O: an output projects what its stream carries; only what was said is asked ───────

def _tc23_parts(columns: list[str]) -> dict[str, Any]:
    c = _CASES["tc23"]
    return {"sources": [_src("src_xang", c, "nhien_lieu_mien_bac.xlsx", "tải lịch sử đổ xăng")],
            "steps": [{"id": "stp_cong", "kind": "aggregate", "inputs": ["src_xang"],
                       "name": "Cộng theo biển số",
                       "rule": {"steps": [{"aggregate": {
                           "group_by": ["Biển số xe"],
                           "measures": [{"col": "Số lít", "fn": "sum", "as": "Số lít"},
                                        {"col": "Thành tiền", "fn": "sum", "as": "Thành tiền"}]}}]},
                       "evidence": _ev(c, "cộng số lít và số tiền theo biển số xe")}],
            "outputs": [{"id": "out_file", "name": "File tổng hợp", "format": "xlsx",
                         "input": "stp_cong", "columns": columns,
                         "evidence": _ev(c, "xuất file cho em")}]}


def test_output_columns_nobody_said_are_projected_away_not_asked():
    """m3 G-O tc23: output named ``Ngày, Tài xế, Đơn giá, Trạm`` of the summed stream."""
    ir, composed = _compose(_CASES["tc23"],
                            _tc23_parts(["Ngày", "Biển số xe", "Tài xế", "Số lít", "Trạm"]))
    assert not [q for q in ir["questions"] if q["element_id"] == "out_file"]
    report = next(s for s in composed.skill_specs if s["skill_type"] == "report")
    assert report["operations"][0]["params"]["columns"] == ["Biển số xe", "Số lít"]


def test_an_output_column_the_person_said_but_the_stream_lacks_is_still_asked():
    c = _CASES["tc23"]
    parts = _tc23_parts(["Biển số xe", "số tiền"])
    parts["outputs"][0]["evidence"] = _ev(c, "cộng số lít và số tiền theo biển số xe")
    ir = _prepare(c, parts).ir
    (q,) = [q for q in ir["questions"] if q["element_id"] == "out_file"]
    assert q["reason"] == "column_missing" and "số tiền" in q["text"]


# ── G-N: recipients written next to a label; a tolerance said with a count noun ────────

def test_hv18_address_written_after_a_label_is_a_recipient():
    """m3 G-N hv18: the model listed ``tổ bảo vệ``; the address sits in the same sentence."""
    c = _CASES["hv18"]
    parts = {"notifications": [{"id": "ntf_chat", "channel": "fptchat",
                                "recipients": ["tổ bảo vệ"],
                                "evidence": _ev(c, "gửi qua FPT Chat cho tôi và tổ bảo vệ")}]}
    ir = _prepare(c, parts, recipient_policy=RecipientPolicy.of(["example.test"])).ir
    assert ir["notifications"][0]["recipients"] == ["bao.ve@example.test"]


def test_hv21_tolerance_said_as_a_count_bound_is_the_stated_tolerance():
    """m3 G-N hv21: "chênh lệch số lượng không quá 5 sản phẩm" — 5 IS stated."""
    c = _CASES["hv21"]
    parts = {"sources": [_src("src_xuong", c, "san_luong_xuong.csv", "sản lượng của xưởng"),
                         _src("src_qc", c, "so_luong_qc.csv", "số lượng kiểm QC")],
             "steps": [{"id": "stp_doi_chieu", "kind": "reconcile",
                        "inputs": ["src_xuong", "src_qc"],
                        "reconcile": {"keys": ["Mã lô"], "compare_fields": ["Số lượng"],
                                      "tolerance": 5},
                        "evidence": _ev(c, "Đối chiếu theo Mã lô, chênh lệch số lượng không "
                                           "quá 5 sản phẩm thì coi là khớp")}]}
    issues = business_checks.business_issues(_prepare(c, parts).ir, turns=[c["description"]],
                                             samples=_samples(c))
    codes = {i.code for i in issues if i.element_id == "stp_doi_chieu"}
    assert not codes & {"tolerance_not_stated", "tolerance_mismatch", "column_missing"}
    assert business_checks.read_amounts("lệch quá 1.000đ, không quá 5 sản phẩm, > 3") == [
        (1000.0, False), (5.0, False), (3.0, False)]


# ── rf2 (k9b K4): an executor / plan finding is typed, never a wrong ``column_missing`` ──

_K4_TURN = ("Em tải file nop_bhxh.xlsx và file luong.xlsx. Đối soát theo Mã số BHXH, so sánh "
            "Mã số BHXH. Xuất file Excel Kết quả.")
_K4_SAMPLES = [{"file": "nop_bhxh.xlsx", "columns": ["Mã số BHXH", "Số tiền"],
                "rows": [["1", "10"], ["2", "20"]]},
               {"file": "luong.xlsx", "columns": ["Mã số BHXH", "Lương"],
                "rows": [["1", "10"], ["3", "30"]]}]


def test_comparing_the_reconcile_key_itself_is_asked_as_such_not_as_a_missing_column():
    """k9b K4 (tc12 / tc17): "theo Mã số BHXH, so sánh Mã số BHXH" was asked as «em không thấy
    cột Mã số BHXH» although both files carry it. Red when the plan files it under
    ``column_missing``."""
    def ev(q: str) -> list[dict[str, Any]]:
        return [{"turn": 0, "quote": q}]
    parts = {**_EMPTY,
             "sources": [{"id": "src_a", "acquire": "upload", "sample_file": "nop_bhxh.xlsx",
                          "evidence": ev("tải file nop_bhxh.xlsx")},
                         {"id": "src_b", "acquire": "upload", "sample_file": "luong.xlsx",
                          "evidence": ev("file luong.xlsx")}],
             "steps": [{"id": "stp_rec", "kind": "reconcile", "inputs": ["src_a", "src_b"],
                        "evidence": ev("Đối soát theo Mã số BHXH, so sánh Mã số BHXH"),
                        "reconcile": {"keys": ["Mã số BHXH"], "compare_fields": ["Mã số BHXH"],
                                      "tolerance": 0}}],
             "outputs": [{"id": "out_kq", "name": "Kết quả", "format": "xlsx",
                          "input": "stp_rec", "evidence": ev("Xuất file Excel Kết quả")}]}
    ir = prepare_ir(parts, turns=[_K4_TURN], channels=CHANNEL_PHRASES, samples=_K4_SAMPLES).ir
    asked = [(q["id"], q["reason"]) for q in ir["questions"] if q["element_id"] == "stp_rec"]
    assert asked == [("q_stp_rec_reconcile_compare_is_key", "business_check_failed")]


def test_an_executor_error_is_column_missing_only_when_it_names_a_column_the_input_lacks():
    """k9b K4 boundary: every failed op carrying ``available_columns`` was labelled
    ``column_missing``. Red when ``error_reason`` labels by the presence of that list."""
    import asyncio

    import pandas as pd

    from services.runtime.ai.process_ir.dryrun import error_reason
    from services.runtime.ai.process_ir.enums import PendingReason
    from services.runtime.operations import OperationError
    from services.runtime.operations.base import OpContext
    from services.runtime.operations.reconcile import execute

    left = pd.DataFrame({"Mã số BHXH": ["1"], "Số tiền": ["10"]})
    right = pd.DataFrame({"Mã số BHXH": ["1"], "Lương": ["10"]})
    try:
        asyncio.run(execute({"key": ["Mã số BHXH"], "compare_fields": ["Mã số BHXH"]},
                            [left, right], OpContext(expr=None)))
    except OperationError as exc:
        message = str(exc)
    cols = list(left.columns)
    reason, detail = error_reason({"detail": message, "available_columns": cols})
    assert reason is PendingReason.EXECUTOR_ERROR and detail == message
    reason, detail = error_reason({"detail": "column 'Điểm' not found",
                                   "available_columns": ["Mã", "Điểm trung bình"]})
    assert reason is PendingReason.COLUMN_MISSING and "Điểm trung bình" in detail
    assert error_reason({"detail": "boom"})[0] is PendingReason.EXECUTOR_ERROR
