"""SR-11.1 2.0.0 — Hỗ trợ đẩy lịch sử tiêm của KH lên cổng TCQG.

Chốt phạm vi với chị Ngân 14/12: *"này em chỉ đưa ticket về dự án, chứ mình đâu có đẩy đâu bé"*
⇒ AMS **không** đẩy lên cổng, chỉ định tuyến. Nên AgentOS cũng **chỉ đọc**, không cần quyền ghi
TCQG. Khớp sẵn với ``ams_use_case_routes``: ``SR-11.1 | needs_confirmation=0 | concludes=false``.

Trước đó ``wf_ams_sr_11_1`` còn là khung rỗng 1.2.7 (4 bước, tool RSA cũ ``mcp_rsa_get_customer``).
2.0.0 dựng theo khuôn SR-14.1: đọc mã LC (LP…) trên ticket → tra khách
(``get_vaccine_person_by_lcv_id``) → đọc lịch sử tiêm (``list_injection_history``) → xem mũi nào
CHƯA có ``vaccineHistoryTCQGId`` ⇒ còn mũi chưa lên cổng thì chuyển dự án Vaccine
(Assignee ``anhblv1``), mọi khách đã rõ thì trả lời người báo.

Cố ý KHÔNG dựa vào ``errorSynchronizedTcqg``: cột đó khai báo từ migration 10/2023 nhưng
**không service nào ghi vào** (grep ``vaccine-history-api-v2`` chỉ thấy đọc ra để chép sang log;
``tcqg-integration-v3`` không nhắc tới). Nó chỉ được dùng làm chi tiết phụ khi tình cờ có giá trị.

Offline, no DB.
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from services.runtime.specs.expr_engine import evaluate

PACKS = Path(__file__).resolve().parents[1] / "runtime/workforce_seed/packs"
WF = "wf_ams_sr_11_1"
LP = "LP581021789115186702"
SYNCED = {"vaccinatedDate": "2026-12-01", "vaccineName": "BEXSERO", "shopName": "58102",
          "vaccineHistoryTCQGId": "TCQG-1", "errorSynchronizedTcqg": ""}
PENDING = {"vaccinatedDate": "2026-12-05", "vaccineName": "QDENGA", "shopName": "58102",
           "vaccineHistoryTCQGId": "", "errorSynchronizedTcqg": ""}


def _w5() -> dict:
    return json.loads((PACKS / "ams-w5-customer-vaccination-data.json").read_text("utf-8"))


def _w1() -> dict:
    return json.loads((PACKS / "ams-w1-ticket-coordination.json").read_text("utf-8"))


def _wf(pack: dict | None = None) -> dict:
    return next(w for w in (pack or _w5())["workflows"] if w["id"] == WF)


def _steps(pack: dict | None = None) -> dict:
    return {s["id"]: s for s in _wf(pack)["definition"]["steps"]}


def _derive(step_id: str, col: dict) -> dict:
    step = _steps()[step_id]
    for d in step["params"]["derivations"]:
        col[d["as"]] = evaluate(d["expr"], {"col": col})
    return col


def _lcv_pattern() -> str:
    return next(r["pattern"] for t in _w1()["tables"] if t["name"] == "ams_required_fields"
                for r in t["rows"] if r.get("use_case") == "SR-11.1" and r["field"] == "lcv_code")


def _facts(ticket: str, *, monitor: str = "ngan@fpt.com", complete: int = 1, err: str = "") -> dict:
    return _derive("s00b_ticket_facts", {
        "ticket_raw": ticket, "rules": [{"field": "lcv_code", "pattern": _lcv_pattern()}],
        "gate_complete": complete, "gate_missing": "", "monitor_email_raw": monitor,
        "ticket_error": err})


def _verdict(doses: list, *, state: str = "found", h_ok: int = 1, pre: str = "") -> dict:
    return _derive("s01e_customer_facts", {
        "customers": [{"lcv_id": LP}], "h_items": [{"items": doses}],
        "h_report": [{"status": "succeeded" if h_ok else "failed"}], "issue_key": "VADS-9999",
        "jobs": [{"lcv_id": LP, "person_id": "p1"}],
        "persons": [{"lcv_id": LP, "person_id": "p1", "state": state}], "pre_stop": pre,
        "error_found": 0, "error_reply": ""})   # 2.1.0 (#3173): không có câu lỗi ⇒ luồng A


def _text(verdict: str, lines: list, *, project_masked: str = "", ref: str = "r1",
          missing: str = "") -> dict:
    return _derive("s02d_ticket_text", {
        "verdict": verdict, "lines": lines, "project_masked": project_masked, "over_limit": 0,
        "reporter_name": "sangpt19", "evidence_ref": ref,
        "evidence_filename": "vac-tcqg-sync-check-run_x.png", "missing_text": missing,
        "ticket_unread": 0, "error_line": "",    # 2.1.0 (#3173)
        "error_found": 0, "error_cause": "", "error_action": "", "error_team": "",
        "error_assignee": "", "error_epic": "", "error_reply": "", "error_from_image": 0})


# ── đọc mã LC trên ticket ────────────────────────────────────────────────────
def test_the_lc_code_is_read_from_a_real_ticket():
    """Mô tả thật của VADS-35495, xuống dòng kiểu Jira (\\r\\n)."""
    facts = _facts(f"Dạ nhờ anh chị hỗ trợ đẩy mũi tiêm\r\n{LP} - 501031519620013\r\n")
    assert facts["codes"] == [LP]
    assert facts["ready"] == 1 and facts["pre_stop"] == ""


@pytest.mark.parametrize("ticket, monitor, complete, err, expected", [
    ("Nhờ anh chị hỗ trợ đẩy mũi tiêm\r\n", "ngan@fpt.com", 0, "", "missing_info"),
    (f"đẩy mũi cho {LP}", "", 1, "", "no_monitor"),
    (f"đẩy mũi cho {LP}", "ngan@fpt.com", 1, "boom", "read_failed"),
])
def test_it_stops_before_looking_anything_up_when_it_cannot(ticket, monitor, complete, err, expected):
    facts = _facts(ticket, monitor=monitor, complete=complete, err=err)
    assert facts["pre_stop"] == expected and facts["ready"] == 0
    assert facts["lookup"] == []


def test_duplicate_codes_are_read_once_and_capped_at_ten():
    facts = _facts(" ".join([LP, LP] + [f"LP5810217891151867{i:02d}" for i in range(20)]))
    assert facts["codes"][0] == LP
    assert len(facts["codes"]) == 10 and facts["over_limit"] == 1


# ── kết luận theo đồng bộ TCQG ───────────────────────────────────────────────
def test_a_dose_without_a_tcqg_id_sends_the_ticket_to_the_project():
    col = _verdict([SYNCED, PENDING])
    assert col["checks"] == ["not_synced"] and col["verdict"] == "not_synced"
    assert "1/2 mũi CHƯA có mã trên cổng TCQG" in col["lines"][0]
    assert "05/12/2026 QDENGA" in col["lines"][0]


def test_every_dose_synced_is_answered_not_sent_to_the_project():
    col = _verdict([SYNCED])
    assert col["checks"] == ["synced"] and col["verdict"] == "answered"


@pytest.mark.parametrize("doses, kwargs, check, verdict", [
    ([], {"state": "not_found"}, "person_not_found", "answered"),
    ([], {"h_ok": 0}, "read_failed", "read_failed"),
    ([], {}, "no_dose", "answered"),
])
def test_the_other_outcomes(doses, kwargs, check, verdict):
    col = _verdict(doses, **kwargs)
    assert col["checks"] == [check] and col["verdict"] == verdict


def test_the_portal_error_is_only_extra_detail_never_the_signal():
    """errorSynchronizedTcqg là cột chết (không service nào ghi) ⇒ không được quyết định gì."""
    quiet = _verdict([dict(PENDING)])
    noisy = _verdict([dict(PENDING, errorSynchronizedTcqg="Mã TCQG đã bị gộp")])
    assert quiet["verdict"] == noisy["verdict"] == "not_synced"
    assert "Mã TCQG đã bị gộp" in noisy["lines"][0] and "cổng báo" not in quiet["lines"][0]


def test_the_customer_code_is_masked_everywhere_a_person_reads_it():
    col = _verdict([PENDING])
    assert col["masked"] == [LP[:6] + "…" + LP[-6:]]   # #3173: 4+4 làm hai khách trùng nhau
    assert LP not in json.dumps(col["lines"] + col["evidence_rows"], ensure_ascii=False)


# ── chữ cho ticket + bàn giao ────────────────────────────────────────────────
def test_sending_to_the_project_assigns_anhblv1():
    col = _text("not_synced", ["- KH LP58…6702: có 1/2 mũi CHƯA có mã trên cổng TCQG."],
                project_masked="LP58…6702")
    assert (col["to_project"], col["pl"], col["assignee_team"], col["assignee"]) == \
           (1, "Vaccine", "rsa_vaccine", "anhblv1")
    assert col["reply_only"] is False
    assert "Nhờ dự án đẩy lịch sử tiêm lên cổng TCQG" in col["ticket_note"]
    assert col["evidence_files"] == [{"ref": "r1", "filename": "vac-tcqg-sync-check-run_x.png"}]


def test_answering_the_requester_assigns_nobody():
    col = _text("answered", ["- KH LP58…6702: cả 1 mũi đều đã có mã trên cổng TCQG."])
    assert (col["to_project"], col["pl"], col["assignee"]) == (0, "", "")
    assert col["reply_only"] is True and col["ticket_note"] == ""
    assert col["reply_text"].startswith("Dear anh/chị [~sangpt19],")


@pytest.mark.parametrize("verdict, missing, needle", [
    ("missing_info", "mã LC của khách", "Ticket chưa có: mã LC của khách."),
    ("no_monitor", "", "chưa có Monitor"),
    ("read_failed", "", "Chưa đọc được"),
])
def test_a_stop_says_why_and_assigns_nobody(verdict, missing, needle):
    col = _text(verdict, [], missing=missing)
    assert needle in col["stop_reason"]
    assert col["assignee"] == "" and col["pl"] == ""


def test_the_handoff_carries_the_assignee_and_only_fires_on_a_real_outcome():
    step = _steps()["s02e_handoff"]
    assert step["params"]["handoff_inputs"]["assignee"] == \
           "${s02d_ticket_text.rows_derived.0.assignee}"
    assert "assignee" in step["params"]["business_keys"]
    assert step["params"]["allowed_targets"] == ["wf_ams_w1_02"]
    assert step["guard"] == \
        "s02d_ticket_text.rows_derived.0.verdict in ['not_synced', 'answered', 'portal_error']"


# ── phạm vi: chỉ đọc, không ghi ──────────────────────────────────────────────
def test_the_workflow_only_reads_it_never_writes_to_the_portal():
    """Chị Ngân 14/12: AMS chỉ đưa ticket về dự án, không tự đẩy."""
    tools = [(s.get("skill_ref") or {}).get("skill_id", "") for s in _wf()["definition"]["steps"]]
    mcp = [t for t in tools if t.startswith("mcp_")]
    # 2.1.0 (#3173) thêm đọc tệp đính kèm để OCR câu lỗi trong ảnh — vẫn chỉ đọc
    assert sorted(mcp) == ["mcp_jira_files_jira_get_attachment",
                           "mcp_jira_requester_read_jira_get_issue",
                           "mcp_vac_injection_history_read_list_injection_history",
                           "mcp_vac_person_lookup_get_vaccine_person_by_lcv_id"]
    assert not any("push" in t or "sync" in t or "write" in t for t in mcp)
    route = next(r for t in _w1()["tables"] if t["name"] == "ams_use_case_routes"
                 for r in t["rows"] if r.get("use_case") == "SR-11.1")
    assert route["concludes"] is False and route["workflow_id"] == WF


def test_the_ticket_must_carry_the_lc_code_and_a_picture():
    """#3202: 2.0.0 bỏ dòng ảnh vì «luồng này không đọc ảnh» — 2.1.0 (#3173) đã đọc ảnh
    bằng OCR nên lý do đó hết đúng, và AMS vốn yêu cầu «Đầu vào: ảnh lỗi»."""
    rows = [r for t in _w1()["tables"] if t["name"] == "ams_required_fields"
            for r in t["rows"] if r.get("use_case") == "SR-11.1"]
    assert sorted(r["field"] for r in rows) == ["image", "lcv_code"]
    pic = next(r for r in rows if r["field"] == "image")
    assert pic["source"] == "image_attachment" and pic["pattern"] == ""
    assert pic["tier"] == "", "ảnh là bắt buộc — thiếu thì hỏi lại, không phải optional"
    assert "đẩy lịch sử tiêm" in pic["ask"], "câu hỏi phải nói đúng use case này"


def test_versions():
    pack = _w5()
    assert _wf(pack)["version"] == "2.4.0" and _wf(pack)["status"] == "published"
    overlay = json.loads((PACKS / "authoring/ams-w5-customer-vaccination-data.json").read_text("utf-8"))
    assert overlay["workflows"][WF]["version"] == "2.4.0"
    assert set(overlay["workflows"][WF]["steps"]) == set(_steps(pack))
    table = next(t for t in _w1()["tables"] if t["name"] == "ams_required_fields")
    assert table["version"] == "1.56.0"


def test_the_ask_text_names_this_use_case_not_the_appointment_one():
    """E2E VADS-35632: câu hỏi lại chép nguyên của SR-14.1 nên bảo shop «kiểm tra lịch hẹn tiêm»."""
    row = next(r for t in _w1()["tables"] if t["name"] == "ams_required_fields"
               for r in t["rows"] if r.get("use_case") == "SR-11.1" and r["field"] == "lcv_code")
    assert "đẩy lịch sử tiêm lên cổng TCQG" in row["ask"]
    assert "lịch hẹn" not in row["ask"] and "lịch hẹn" not in row["label"]
