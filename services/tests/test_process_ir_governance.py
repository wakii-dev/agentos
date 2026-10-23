"""Deterministic governance defaults of the Process IR (spec teach-compose-v2 R-8, D-9,
R-13) — T-5. One block per MEAS5 root-cause group:

* B — an approval invented from the send sentence (tc05, tc14, ho04);
* C — a report invented when no output was named (ho20, ho21);
* F — notify lost to LLM variance (ho01) / a notify no channel grounds;
* G — the "từ … đến …" period collapsed into one parameter (tc09).

The person's words come from the tracked golden fixtures; the "model output" is a
hand-written per-element extraction (offline, deterministic).
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from services.runtime.ai.process_ir import assemble, governance, validate
from services.runtime.notify_recipient_policy import RecipientPolicy

FIXTURES = Path(__file__).parent / "fixtures" / "teach_compose_golden"
#: Channel registry double — the real registry is data owned by services/notifications.
CHANNELS = {"fptchat": ("FPT Chat",)}


def _text(file: str, case_id: str) -> str:
    cases = json.loads((FIXTURES / file).read_text(encoding="utf-8"))["cases"]
    return next(c for c in cases if c["id"].startswith(case_id))["description"]


def _ev(quote: str) -> list[dict[str, Any]]:
    return [{"turn": 0, "quote": quote}]


def _prepare(parts: dict[str, Any], text: str, **kw: Any):
    return assemble.prepare_ir(parts, turns=[text], channels=CHANNELS, **kw)


def _codes(issues) -> set[str]:
    return {i.code for i in issues}


def _clean_step(src: str, quote: str) -> dict[str, Any]:
    return {"id": "stp_clean", "kind": "clean", "inputs": [src],
            "rule": {"steps": [{"select_columns": ["A"]}]}, "evidence": _ev(quote)}


# ── B: no invented approval ──────────────────────────────────────────────────────────

@pytest.mark.parametrize("case_id, file, notify_quote, gate_quote", [
    ("tc14", "cases_v2.json", "nhắn em qua FPT Chat", "nhắn em qua FPT Chat"),
    ("tc05", "cases_v2.json", "gửi tóm tắt cho em qua FPT Chat",
     "Xuất file kết quả và gửi tóm tắt cho em qua FPT Chat"),
    ("ho04", "heldout.json", "nhắn FPT Chat cho tôi", "Xuất báo cáo Excel và nhắn FPT Chat cho tôi"),
])
def test_b_approval_quoting_the_send_sentence_is_not_an_approval(case_id, file, notify_quote,
                                                                 gate_quote):
    text = _text(file, case_id)
    parts = {"sources": [{"id": "src_a", "acquire": "upload", "evidence": _ev(notify_quote)}],
             "notifications": [{"id": "ntf_a", "channel": "fptchat", "evidence": _ev(notify_quote)}],
             "approvals": [{"id": "apr_a", "intent": "approve", "before_step": "src_a",
                            "evidence": _ev(gate_quote)}]}
    prepared = _prepare(parts, text)
    assert prepared.ir["approvals"] == []
    assert "approval_is_send_sentence" in _codes(prepared.issues)


def test_b_approval_missed_notify_still_not_an_approval():
    """tc14 with the notify NOT extracted (variance): the clause composed from the channel
    phrase (rule F) still exposes the gate quote as the send sentence."""
    text = _text("cases_v2.json", "tc14")
    parts = {"sources": [{"id": "src_a", "acquire": "upload", "evidence": _ev("xuất danh sách")}],
             "approvals": [{"id": "apr_a", "intent": "approve", "before_step": "src_a",
                            "evidence": _ev("nhắn em qua FPT Chat")}]}
    prepared = _prepare(parts, text)
    assert prepared.ir["approvals"] == []
    assert [n["channel"] for n in prepared.ir["notifications"]] == ["fptchat"]


def test_b_a_real_approval_sentence_is_kept():
    text = _text("heldout_v2.json", "hv04")
    parts = {"sources": [{"id": "src_a", "acquire": "device_recording",
                          "evidence": _ev("tải một file tất cả vận đơn trong ngày")}],
             "approvals": [{"id": "apr_a", "intent": "approve", "before_step": "src_a",
                            "evidence": _ev("Bước ghi lên hệ thống phải chờ tôi duyệt")}]}
    prepared = _prepare(parts, text)
    assert [a["id"] for a in prepared.ir["approvals"]] == ["apr_a"]
    assert validate.reference_issues(prepared.ir) == []


def test_b_approval_evidenced_only_by_a_sample_cell_is_dropped():
    text = "Tôi tải lên file a.csv rồi gửi qua FPT Chat cho tôi."
    sample = {"file": "a.csv", "columns": ["Ghi chú"], "rows": [["cần duyệt"]]}
    parts = {"sources": [{"id": "src_a", "acquire": "upload", "evidence": _ev("tải lên file")}],
             "approvals": [{"id": "apr_a", "intent": "approve", "before_step": "src_a",
                            "evidence": [{"file": "a.csv", "row": 0, "column": "Ghi chú"}]}]}
    prepared = _prepare(parts, text, samples=[sample])
    assert prepared.ir["approvals"] == []
    assert "approval_not_in_instruction" in _codes(prepared.issues)


# ── C: no invented report ────────────────────────────────────────────────────────────

@pytest.mark.parametrize("case_id", ["ho20", "ho21"])
def test_c_no_output_named_means_no_output(case_id):
    text = _text("heldout.json", case_id)
    parts = {"sources": [{"id": "src_a", "acquire": "upload", "evidence": _ev("Tôi tải lên")}]}
    prepared = _prepare(parts, text)
    assert prepared.ir["outputs"] == []


def test_c_output_quoting_only_the_send_sentence_is_dropped():
    text = _text("heldout.json", "ho21")
    parts = {"sources": [{"id": "src_a", "acquire": "upload", "evidence": _ev("Tôi tải lên")}],
             "notifications": [{"id": "ntf_a", "channel": "fptchat",
                                "evidence": _ev("Xong báo FPT Chat cho tôi")}],
             "outputs": [{"id": "out_a", "name": "Báo cáo", "format": "xlsx", "input": "src_a",
                          "evidence": _ev("báo FPT Chat cho tôi")}]}
    prepared = _prepare(parts, text)
    assert prepared.ir["outputs"] == []
    assert "output_is_send_sentence" in _codes(prepared.issues)


def test_c_named_file_output_beside_the_send_clause_is_kept():
    text = _text("cases_v2.json", "tc14")
    parts = {"sources": [{"id": "src_a", "acquire": "upload", "evidence": _ev("xuất danh sách")}],
             "outputs": [{"id": "out_a", "name": "Danh sách", "format": "xlsx", "input": "src_a",
                          "evidence": _ev("xuất file danh sách")}]}
    prepared = _prepare(parts, text)
    assert [o["id"] for o in prepared.ir["outputs"]] == ["out_a"]


# ── F: notify grounded by the channel registry ───────────────────────────────────────

def test_f_notify_missed_by_the_model_is_composed_from_the_channel_clause():
    text = _text("heldout.json", "ho01")
    prepared = _prepare({}, text)
    ntf = prepared.ir["notifications"]
    assert [n["channel"] for n in ntf] == ["fptchat"]
    ev = ntf[0]["evidence"][0]
    assert validate.turn_parts([text], 0)[0][ev["start"]:ev["end"]] == ev["quote"]
    assert "FPT Chat" in ev["quote"]
    assert "notification_from_channel_phrase" in _codes(prepared.issues)


def test_f_notify_is_composed_once_when_already_extracted():
    text = _text("heldout.json", "ho01")
    parts = {"notifications": [{"id": "ntf_a", "channel": "fptchat",
                                "evidence": _ev("gửi FPT Chat cho tôi")}]}
    prepared = _prepare(parts, text)
    assert [n["id"] for n in prepared.ir["notifications"]] == ["ntf_a"]


def test_f_notify_without_a_channel_phrase_is_dropped():
    text = _text("heldout_v2.json", "hv22")
    parts = {"notifications": [{"id": "ntf_a", "channel": "fptchat",
                                "evidence": _ev("Giữ những người chưa hoàn thành")}]}
    prepared = _prepare(parts, text)
    assert prepared.ir["notifications"] == []
    assert "channel_not_in_evidence" in _codes(prepared.issues)


def test_f_unknown_channel_is_dropped():
    text = "Tôi tải lên file và gửi qua FPT Chat cho tôi."
    parts = {"notifications": [{"id": "ntf_a", "channel": "zalo",
                                "evidence": _ev("gửi qua FPT Chat cho tôi")}]}
    prepared = _prepare(parts, text)
    assert "channel_unknown" in _codes(prepared.issues)
    assert [n["channel"] for n in prepared.ir["notifications"]] == ["fptchat"]


def test_recipients_come_from_instruction_lines_and_the_tenant_policy():
    text = ("Tôi tải lên file kết quả và gửi qua FPT Chat cho tôi, a.b@example.test "
            "và x@other.test.\nketqua.csv: Email | Điểm\n```\nc.d@example.test\n```")
    parts = {"notifications": [{"id": "ntf_a", "channel": "fptchat",
                                "recipients": ["a.b@example.test", "x@other.test",
                                               "c.d@example.test", "trưởng ca"],
                                "evidence": _ev("gửi qua FPT Chat cho tôi")}]}
    prepared = _prepare(parts, text,
                        recipient_policy=RecipientPolicy.of(["example.test"]))
    assert prepared.ir["notifications"][0]["recipients"] == ["a.b@example.test"]
    assert {"recipient_outside_policy", "recipient_not_in_instruction",
            "recipient_not_an_address"} <= _codes(prepared.issues)


def test_recipient_policy_defaults_to_closed():
    text = "Tôi tải lên file và gửi qua FPT Chat cho tôi và a.b@example.test."
    parts = {"notifications": [{"id": "ntf_a", "channel": "fptchat",
                                "recipients": ["a.b@example.test"],
                                "evidence": _ev("gửi qua FPT Chat cho tôi")}]}
    assert _prepare(parts, text).ir["notifications"][0]["recipients"] == []


# ── G: period parameters from the period grammar ─────────────────────────────────────

def _date_param(key: str, relative: str | None = None) -> dict[str, Any]:
    return {"key": key, "label": key, "type": "date", "required": True,
            "mode": "relative" if relative else "runtime",
            "default": {"relative": relative} if relative else None}


def test_g_from_to_period_collapsed_into_one_param_becomes_the_pair():
    text = _text("cases_v2.json", "tc09")
    parts = {"params": [{"id": "prm_range", "param": _date_param("date_range", "M-1:SOM"),
                         "evidence": _ev("chọn từ ngày – đến ngày là tháng trước")}]}
    prepared = _prepare(parts, text)
    params = [p["param"] for p in prepared.ir["params"]]
    assert [(p["key"], p["type"], p["mode"], p["default"]) for p in params] == [
        ("date_from", "date", "relative", {"relative": "M-1:SOM"}),
        ("date_to", "date", "relative", {"relative": "M-1:EOM"})]
    assert validate.validate_ir(prepared.ir, turns=[text]) == []


def test_g_pair_is_produced_even_when_the_model_gave_no_date():
    text = _text("cases_v2.json", "tc09")
    prepared = _prepare({}, text)
    assert [p["param"]["key"] for p in prepared.ir["params"]] == ["date_from", "date_to"]


def test_g_correct_pair_is_left_unchanged():
    text = _text("cases_v2.json", "tc09")
    first = _prepare({}, text).ir["params"]
    again = _prepare({"params": first}, text)
    assert again.ir["params"] == first
    assert not any(i.code.startswith("period_") for i in again.issues)


def test_g_a_period_picker_keeps_one_param_with_the_period_start():
    """tc03 "chọn tuần trước" — no from–to clause: the person's single date stays single."""
    text = _text("cases_v2.json", "tc03")
    parts = {"params": [{"id": "prm_week", "param": _date_param("week"),
                         "evidence": _ev("chọn tuần trước")}]}
    params = _prepare(parts, text).ir["params"]
    assert [(p["param"]["key"], p["param"]["default"]) for p in params] == [
        ("week", {"relative": "W-1:SOW"})]


def test_g_no_period_named_leaves_params_alone():
    text = "Tôi tải lên file đơn hàng và giữ đơn chưa giao."
    parts = {"params": [{"id": "prm_d", "param": _date_param("ngay"), "evidence": _ev("tải lên")}]}
    assert _prepare(parts, text).ir["params"][0]["param"]["mode"] == "runtime"


@pytest.mark.parametrize("case_id, key, quote", [
    ("tc04", "period", "chọn tháng trước và tải file"),
    ("tc07", "period", "tải tờ khai tháng trước của cả 6 chi nhánh"),
])
def test_g_text_param_quoting_the_period_becomes_the_relative_date(case_id, key, quote):
    """x1 G-P (real tc04/tc07 answers): the period param came back typed ``text``; it is the
    period whatever its type — re-typed ``date`` with the grammar's relative default."""
    text = _text("cases_v2.json", case_id)
    parts = {"params": [{"id": "prm_p", "param": {"key": key, "label": "Tháng", "type": "text",
                                                  "required": True, "mode": "runtime"},
                         "evidence": _ev(quote)}]}
    prepared = _prepare(parts, text)
    [param] = [p["param"] for p in prepared.ir["params"]]
    assert (param["type"], param["mode"], param["default"]) == (
        "date", "relative", {"relative": "M-1:SOM"})
    assert "period_param_retyped" in _codes(prepared.issues)


def test_g_text_param_not_quoting_the_period_stays_text():
    text = _text("cases_v2.json", "tc04")
    parts = {"params": [{"id": "prm_shop", "param": {"key": "shop", "label": "Gian hàng",
                                                     "type": "text", "required": True,
                                                     "mode": "runtime"},
                         "evidence": _ev("đăng nhập từng gian hàng")}]}
    [param] = [p["param"] for p in _prepare(parts, text).ir["params"]]
    assert param["type"] == "text" and param["mode"] == "runtime"


# ── pipeline ─────────────────────────────────────────────────────────────────────────

def test_governance_never_mutates_its_input():
    text = _text("cases_v2.json", "tc14")
    ir = assemble.assemble_ir({"approvals": [{"id": "apr_a", "intent": "approve",
                                              "before_step": "x",
                                              "evidence": _ev("nhắn em qua FPT Chat")}]},
                              turns=[text]).ir
    before = json.dumps(ir, sort_keys=True, ensure_ascii=False)
    governance.apply_governance(ir, turns=[text], channels=CHANNELS)
    assert json.dumps(ir, sort_keys=True, ensure_ascii=False) == before


def test_prepared_ir_is_schema_valid_and_carries_no_dropped_element_question():
    text = _text("cases_v2.json", "tc14")
    parts = {"sources": [{"id": "src_web", "acquire": "device_recording",
                          "columns": ["A"], "evidence": _ev("xuất danh sách đơn hàng")}],
             "steps": [_clean_step("src_web", "Chỉ giữ đơn chưa giao và đã đặt quá 3 ngày")],
             "outputs": [{"id": "out_list", "name": "Danh sách", "format": "xlsx",
                          "input": "stp_clean", "evidence": _ev("xuất file danh sách")}],
             "approvals": [{"id": "apr_x", "intent": "approve", "before_step": "out_list",
                            "evidence": _ev("nhắn em qua FPT Chat")}]}
    prepared = _prepare(parts, text)
    assert validate.schema_issues(prepared.ir) == []
    assert prepared.ir["questions"] == []
    assert [n["channel"] for n in prepared.ir["notifications"]] == ["fptchat"]
    assert prepared.ir["approvals"] == []


def test_f_channel_named_as_a_data_source_is_not_a_notification():
    """Review Pass 2: the F fallback composes a notify from a clause naming a registered
    channel — but not when that clause is a SOURCE's own words (where the file comes
    from). Otherwise "tải file từ nhóm FPT Chat" invents a message nobody asked for."""
    text = "Mỗi sáng em tải file đơn hàng từ nhóm FPT Chat kế toán. Bỏ các dòng trống."
    parts = {"sources": [{"id": "src_a", "acquire": "upload",
                          "evidence": _ev("tải file đơn hàng từ nhóm FPT Chat kế toán")}]}
    prepared = _prepare(parts, text)
    assert prepared.ir["notifications"] == []
    assert "notification_from_channel_phrase" not in _codes(prepared.issues)
