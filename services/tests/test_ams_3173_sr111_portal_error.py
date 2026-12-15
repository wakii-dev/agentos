"""SR-11.1 2.1.0 — đọc câu lỗi cổng TCQG ngay trên ticket (#3173).

Trước đó WF chỉ làm được **loại A** ("nhờ đẩy hộ"): xem mũi đã có ``vaccineHistoryTCQGId``
chưa rồi chuyển dự án. **Loại B** ("đẩy báo lỗi, vì sao?") tưởng bị chặn vì
``errorSynchronizedTcqg`` là cột chết — nhưng đó là **tìm nhầm chỗ**: câu lỗi do chính
người báo gõ vào ticket.

Bằng chứng:

* VADS-35516 (mô tả do shop viết): *…đẩy lịch sử tiêm báo lỗi "Cannot read properties of
  null (reading 'querySelectorAll')" ạ*
* tiêu đề mang câu lỗi: VADS-33737 (*hệ thống tạm dừng đẩy mũi tiêm*), VADS-34722
  (*mũi tiêm đã tồn tại*), VADS-34868 (*đã tồn tại nhưng không có*)
* dự án đã đặt tên **Epic đúng bằng câu lỗi**: VADS-33824 / VADS-33952 / VADS-34908 —
  khớp từng chữ với bảng mã lỗi trong source ``tcqg-integration-v3``.

2.1.0 thêm bảng ``ams_tcqg_error_rules`` + bước ``s00h_error_scan`` quét câu lỗi trên
**tiêu đề + mô tả + bình luận của người + chữ OCR trong ảnh**.

Offline, no DB.
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from services.runtime.specs.expr_engine import evaluate

PACKS = Path(__file__).resolve().parents[1] / "runtime/workforce_seed/packs"
WF = "wf_ams_sr_11_1"
A, B = "LP580021779962630835", "LP580051796185220835"
SYNCED = {"vaccinatedDate": "2026-12-01", "vaccineName": "BEXSERO", "shopName": "58002",
          "vaccineHistoryTCQGId": "T1", "errorSynchronizedTcqg": ""}
PENDING = {"vaccinatedDate": "2026-12-05", "vaccineName": "QDENGA", "shopName": "58002",
           "vaccineHistoryTCQGId": "", "errorSynchronizedTcqg": ""}


def _pack() -> dict:
    return json.loads((PACKS / "ams-w5-customer-vaccination-data.json").read_text("utf-8"))


def _wf(pack: dict | None = None) -> dict:
    return next(w for w in (pack or _pack())["workflows"] if w["id"] == WF)


def _steps(pack: dict | None = None) -> dict:
    return {s["id"]: s for s in _wf(pack)["definition"]["steps"]}


def _rules() -> list:
    return next(t["rows"] for t in _pack()["tables"] if t["name"] == "ams_tcqg_error_rules")


def _derive(step_id: str, col: dict) -> dict:
    for d in _steps()[step_id]["params"]["derivations"]:
        col[d["as"]] = evaluate(d["expr"], {"col": col})
    return col


def _scan(ticket: str, images: tuple = ()) -> dict:
    return _derive("s00h_error_scan", {
        "ticket_raw": ticket,
        "image_texts": [{"file": f"img{i}.png", "text": t} for i, t in enumerate(images)],
        "rules": _rules()})


def _conclude(ticket: str, doses: list, images: tuple = (), custs: list | None = None) -> tuple:
    custs = custs or [{"lcv_id": A}]
    scan = _scan(ticket, images)
    facts = _derive("s01e_customer_facts", {
        "customers": custs, "h_items": [{"items": doses}] * len(custs),
        "h_report": [{"status": "succeeded"}] * len(custs), "issue_key": "VADS-1",
        "jobs": [{"lcv_id": c["lcv_id"], "person_id": "p"} for c in custs],
        "persons": [{"lcv_id": c["lcv_id"], "person_id": "p", "state": "found"} for c in custs],
        "pre_stop": "", "error_found": scan["error_found"], "error_reply": scan["error_reply"]})
    text = _derive("s02d_ticket_text", dict(
        {k: scan[k] for k in ("error_found", "error_cause", "error_action", "error_team",
                              "error_assignee", "error_epic", "error_reply", "error_from_image")},
        verdict=facts["verdict"], lines=facts["lines"], error_line=facts["error_line"],
        project_masked=facts["project_masked"], over_limit=0, reporter_name="sangpt19",
        evidence_ref="r", evidence_filename="f.png", missing_text="", ticket_unread=0))
    return facts, text


# ── câu lỗi đọc được ở đâu ───────────────────────────────────────────────────
@pytest.mark.parametrize("where, ticket, images, expected", [
    ("tiêu đề", "[58048] Kiểm tra đẩy lịch sử tiêm lên TCQG báo lỗi mũi tiêm đã tồn tại",
     (), "err_already_exist"),
    # #3185: luật cho lỗi kỹ thuật chưa được AMS duyệt ⇒ chưa phân loại, rơi về luồng A
    ("mô tả (VADS-35516 nguyên văn) — chưa có luật",
     'các khách này đều cập nhật CCCD rồi, nhưng đẩy lịch sử tiêm báo lỗi '
     '"Cannot read properties of null (reading \'querySelectorAll\')" ạ', (), ""),
    ("tiêu đề (VADS-33737)",
     "Tài khoản TCQG không đẩy được lịch sử tiêm báo lỗi hệ thống tạm dừng đẩy mũi tiêm",
     (), "err_portal_down"),
    ("mô tả (Epic VADS-33824)",
     "Đẩy lịch sử tiêm lên cổng TCQG báo lỗi đối tượng không tồn tại hoặc đã bị xóa",
     (), "err_invalid_object"),
    # #3185: luật "trả shop" chưa được AMS duyệt ⇒ chưa phân loại, rơi về luồng A
    ("mô tả — chưa có luật", "cổng báo Mã định danh/CCCD không hợp lệ hoặc không khớp ngày sinh",
     (), ""),
])
def test_the_portal_error_is_read_from_the_ticket_text(where, ticket, images, expected):
    assert _scan(ticket, images)["error_id"] == expected


@pytest.mark.parametrize("image_text, expected", [
    ("Thông báo\nMũi tiêm đã tồn tại trên cổng TCQG. Vui lòng kiểm tra lại!", "err_already_exist"),
    ("Kết nối đến cổng TCQG không thành công. Vui lòng thử lại sau ít phút.", "err_portal_down"),
])
def test_the_portal_error_is_read_from_the_picture_too(image_text, expected):
    """Ảnh chụp màn báo lỗi: mô tả không nêu câu lỗi, chỉ ảnh có."""
    scan = _scan("Dạ nhờ anh chị hỗ trợ đẩy mũi tiêm lên cổng TCQG", (image_text,))
    assert scan["error_id"] == expected
    assert scan["error_from_image"] == 1


def test_an_error_written_in_the_ticket_is_not_credited_to_the_picture():
    scan = _scan("đẩy lịch sử tiêm báo lỗi mũi tiêm đã tồn tại", ("ảnh không liên quan",))
    assert scan["error_id"] == "err_already_exist" and scan["error_from_image"] == 0


def test_no_error_text_anywhere_keeps_the_old_flow():
    assert _scan("Dạ nhờ anh chị hỗ trợ đẩy mũi tiêm lên cổng TCQG")["error_found"] == 0


# ── kết luận theo câu lỗi ────────────────────────────────────────────────────
def test_a_portal_error_routes_by_the_rule_table_with_its_epic():
    facts, text = _conclude("đẩy lịch sử tiêm báo lỗi mũi tiêm đã tồn tại trên cổng", [PENDING])
    assert facts["verdict"] == "portal_error"
    assert (text["assignee"], text["assignee_team"], text["pl"], text["epic"]) == \
           ("anhblv1", "rsa_vaccine", "Vaccine", "VADS-34908")
    assert "Câu lỗi cổng đọc được trên ticket" in text["ticket_note"]


@pytest.mark.parametrize("ticket, images", [
    ("nhờ hỗ trợ đẩy mũi tiêm",
     ("Cannot read properties of null (reading 'querySelectorAll')",)),
    ("cổng báo Mã định danh/CCCD không hợp lệ hoặc không khớp ngày sinh", ()),
])
def test_an_error_with_no_approved_rule_falls_back_to_flow_a(ticket, images):
    """#3185 — bảng chỉ giữ luật đã có Epic chính thức của dự án.

    Lỗi kỹ thuật (``tuantm27``) và lỗi định danh (trả shop) là luật do dev tự đặt,
    AMS chưa duyệt ⇒ gỡ khỏi bảng. Ticket như vậy đi đúng đường cũ của luồng A
    (chuyển dự án Vaccine, ``anhblv1``) chứ không tự giao cho ai khác.
    """
    facts, text = _conclude(ticket, [PENDING], images=images)
    assert facts["verdict"] == "not_synced"
    assert text["assignee"] == "anhblv1"


def test_without_an_error_the_old_flow_a_is_unchanged():
    facts, text = _conclude("Dạ nhờ anh chị hỗ trợ đẩy mũi tiêm lên cổng TCQG", [SYNCED, PENDING])
    assert facts["verdict"] == "not_synced"
    assert text["assignee"] == "anhblv1" and text["epic"] == ""


def test_the_dead_column_still_decides_nothing():
    quiet = _conclude("nhờ đẩy mũi tiêm", [dict(PENDING)])[0]
    noisy = _conclude("nhờ đẩy mũi tiêm",
                      [dict(PENDING, errorSynchronizedTcqg="Mã TCQG đã bị gộp")])[0]
    assert quiet["verdict"] == noisy["verdict"] == "not_synced"


# ── che mã khách ─────────────────────────────────────────────────────────────
def test_two_customers_no_longer_mask_to_the_same_string():
    """E2E VADS-35595: 4+4 làm cả hai ra «LP58…0835», dự án không biết tra ai."""
    facts, _ = _conclude("nhờ đẩy mũi", [SYNCED], custs=[{"lcv_id": A}, {"lcv_id": B}])
    assert facts["masked"] == ["LP5800…630835", "LP5800…220835"]
    assert facts["masked"][0] != facts["masked"][1]
    assert A not in json.dumps(facts["lines"], ensure_ascii=False)


# ── bảng luật + nối dây ──────────────────────────────────────────────────────
def test_the_rule_table_covers_the_epics_the_project_already_opened():
    epics = {r["check_id"]: r["epic"] for r in _rules()}
    assert epics["err_already_exist"] == "VADS-34908"
    assert epics["err_invalid_object"] == "VADS-33824"
    assert epics["err_portal_down"] == "VADS-33952"
    assert all(r["pattern"] and r["cause"] and r["action"] for r in _rules())
    # #3185: chỉ giữ luật có Epic chính thức; mọi dòng đều về đúng đích của luồng A
    assert set(epics) == {"err_already_exist", "err_invalid_object", "err_portal_down"}
    assert all(r["assignee"] == "anhblv1" and r["team"] == "rsa_vaccine" for r in _rules())


def test_the_scan_reads_the_ticket_text_and_the_picture_text():
    row = _steps()["s00h_error_scan"]["inputs"]["rows"][0]
    assert row["ticket_raw"] == "${s00r_required.rows_derived.0.ticket_raw}"
    assert row["image_texts"] == "${s00f_image_text.rows_derived.0.image_texts?}"
    assert row["rules"] == "${table.ams_tcqg_error_rules}"
    ids = [s["id"] for s in _wf()["definition"]["steps"]]
    for sid in ("s00c_image_candidates", "s00d_jira_get_attachment", "s00e_image_ocr",
                "s00f_image_text"):
        assert ids.index(sid) < ids.index("s00h_error_scan")


def test_the_ocr_runs_on_the_self_hosted_vision_tier_only():
    ocr = _steps()["s00e_image_ocr"]
    assert ocr["skill_ref"]["skill_id"] == "document_text_extract"
    assert "shot.base64" in ocr["guard"]


def test_it_still_only_reads_never_writes():
    tools = [(s.get("skill_ref") or {}).get("skill_id", "") for s in _wf()["definition"]["steps"]]
    mcp = sorted(t for t in tools if t.startswith("mcp_"))
    assert mcp == ["mcp_jira_files_jira_get_attachment",
                   "mcp_jira_requester_read_jira_get_issue",
                   "mcp_vac_injection_history_read_list_injection_history",
                   "mcp_vac_person_lookup_get_vaccine_person_by_lcv_id"]
    assert not any(k in t for t in mcp for k in ("push", "sync", "write", "update"))


def test_the_intent_matches_what_the_workflow_can_actually_do():
    intent = _wf()["intent"]
    joined = " ".join(intent["examples"])
    assert "hỗ trợ đẩy lịch sử tiêm" in joined        # loại A
    assert "báo lỗi" in joined                         # loại B
    neg = " ".join(intent["negative_examples"])
    assert "yêu cầu không hợp lệ" not in neg           # Epic VADS-15710, phải nhận


def test_versions():
    pack = _pack()
    assert _wf(pack)["version"] == "2.2.0"
    assert next(t["version"] for t in pack["tables"] if t["name"] == "ams_tcqg_error_rules") == "1.1.0"
    overlay = json.loads((PACKS / "authoring/ams-w5-customer-vaccination-data.json").read_text("utf-8"))
    assert overlay["workflows"][WF]["version"] == "2.2.0"
    assert set(overlay["workflows"][WF]["steps"]) == set(_steps(pack))
