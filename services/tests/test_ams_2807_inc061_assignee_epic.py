"""#2807 — chị Ngân 08/12 (INC-06.1).

- TADS-68434: comment chuyển team Shipment mở đầu «Dear {assignee}, nhờ team hỗ trợ kiểm tra giúp em nhé.» (giữ bảng); gửi qua
  ``team_comment`` để W1-02 s04e thay {assignee} bằng tag người được gán (khuôn SR-20.1).
- Epic TADS-47652 gán cứng cho các ca chuyển dự án; W1-02 thẻ duyệt cho sửa Epic (``editable_inputs``).
- TADS-68433: đầu vào đã kiểm mà chưa đọc được trạng thái ở NVC ⇒ chuyển dự án như các ca lệch (dòng carrier_unreadable).

Offline, no DB.
"""
from __future__ import annotations

import json
from pathlib import Path

PACKS = Path(__file__).resolve().parents[1] / "runtime/workforce_seed/packs"


def _load(name: str) -> dict:
    return json.loads((PACKS / name).read_text("utf-8"))


def _wf(pack: dict, wf_id: str) -> dict:
    return next(w for w in pack["workflows"] if w["id"] == wf_id)


def test_the_hand_off_carries_the_team_comment_and_the_epic():
    steps = {s["id"]: s for s in _wf(_load("ams-w2-order-payment-investigation.json"), "wf_ams_inc_06_1")["definition"]["steps"]}
    hi = steps["s03d_handoff"]["params"]["handoff_inputs"]
    assert hi["team_comment"] == "${s03c_ticket_text.rows_derived.0.team_comment?}"
    assert hi["epic"] == "${s03c_ticket_text.rows_derived.0.handoff_epic?}"
    w102 = {s["id"]: s for s in _wf(_load("ams-w1-ticket-coordination.json"), "wf_ams_w1_02")["definition"]["steps"]}
    assert w102["s04e_comment_text"]["inputs"]["rows"][0]["assignee_placeholder"] == "{assignee}"


def test_every_inc_06_1_project_row_carries_epic_tads_47652():
    t = next(t for t in _load("ams-w2-order-payment-investigation.json")["tables"] if t["name"] == "ams_w2_conclusions")
    rows = {r["conclusion"]: r for r in t["rows"] if r["use_case"] == "INC-06.1"}
    assert set(rows) == {"rsa_shipment_mismatch", "shipment_missing", "carrier_mismatch", "carrier_unreadable", "carrier_match"}
    assert {(r["pl"], r["team"], r["epic"]) for r in rows.values()} == {("PL1.1", "shipment", "TADS-47652")}


def test_the_approval_card_lets_ams_edit_the_epic():
    w102 = _wf(_load("ams-w1-ticket-coordination.json"), "wf_ams_w1_02")
    appr = next(s for s in w102["definition"]["steps"] if s["id"] == "s05_approval")
    assert [e["name"] if isinstance(e, dict) else e for e in appr["editable_inputs"]] == ["monitor", "pl", "epic"]
    epic = next(i for i in w102["definition"]["inputs"] if i["name"] == "epic")
    assert not epic.get("handoff_only")  # approval_amendments: a handoff_only input is never editable


def test_versions():
    w2 = _load("ams-w2-order-payment-investigation.json")
    assert (_wf(w2, "wf_ams_inc_06_1")["version"], w2["pack_version"]) == ("2.10.2", "0.7.72")  # 0.7.70: #3089 R-24 (mã ngắn 5+7); 0.7.53: SR-23.2 promo log (#2912)
    assert _wf(_load("ams-w1-ticket-coordination.json"), "wf_ams_w1_02")["version"] == "1.72.0"


def test_the_evidence_image_shows_only_the_check_time_and_team_shipment_check():
    """Tester 08/12 (ảnh TADS-68464): bỏ dòng nguồn, chỉ còn «Thời gian kiểm tra hệ thống …»; «Hướng xử lý» = «Team Shipment check»."""
    from types import SimpleNamespace

    from services.runtime.report_delivery.image_info import source_line

    steps = {s["id"]: s for s in _wf(_load("ams-w2-order-payment-investigation.json"), "wf_ams_inc_06_1")["definition"]["steps"]}
    assert steps["s02f_delivery_evidence"]["inputs"]["source_note"] == ""
    drawn = "Thời gian kiểm tra hệ thống 08/12/2026 15:12"
    assert source_line(SimpleNamespace(source_note=""), drawn) == drawn
    rows = next(d for d in steps["s02e_evidence_rows"]["params"]["derivations"] if d["as"] == "rows")["expr"]
    for state in ("carrier_match", "carrier_mismatch", "rsa_shipment_mismatch", "shipment_missing", "carrier_unreadable"):
        assert f"'{state}': 'Team Shipment check'" in rows
    assert "' — ' + cell_text(map_value('car_note', f))" not in rows  # ghi chú NVC dài không còn đưa nguyên vào ảnh


def test_the_project_comment_says_what_the_team_checked_now():
    # chị Ngân 09/12: «Dear …, nhờ team hỗ trợ kiểm tra giúp em nhé.» rồi «Hiện tại team check ở thời điểm này như sau:» rồi bảng
    golden = Path(__file__).parent / "fixtures/workflow_golden/wf_ams_inc_06_1.jsonl"
    notes = [(json.loads(x).get("expect") or {}).get("decisions", {}).get("outputs.s03c_ticket_text.rows_derived.0.ticket_note")
             for x in golden.read_text("utf-8").splitlines() if x.strip()]
    pl = [n for n in notes if n and n.startswith("Dear anh {assignee}")]
    assert pl and all(n.startswith("Dear anh {assignee}, nhờ team hỗ trợ kiểm tra giúp em nhé.\n"
                                   "Hiện tại team check ở thời điểm này như sau:\n\n||Đơn||") for n in pl)
