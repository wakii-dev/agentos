"""#2758 (vận hành chị Ngân, TADS-68322, chat kbc_5337adfdbbf0) — SR-22.2: Tiêu đề và Description ghi mã đơn 23 số khác
nhau (…576 / …577) mà WF vẫn tra một mã và qua Bước 5. Khuôn SR-22.1 #2703: lệch ⇒ không tra RSA, missing_info, ghi chú
cho Monitor nêu hai mã và nhờ Requester kiểm tra lại; cùng một mã ⇒ tra như cũ."""
from __future__ import annotations

from services.tests.test_ams_2121_sr23_gapfix import _derive, _steps, _table

WF = "wf_ams_sr_22_2"
A, B = "80006293511794816299576", "80006293511794816299577"
DESC = f"Mã đơn: {B}\nMã CTKM: KM-1026-057\nThời gian áp dụng: 16/11/2026 15:04\nMong muốn: nhờ kiểm tra CTKM có áp đúng điều kiện trên đơn không"


def _facts(summary: str, code: str = B) -> dict:
    row = {"summary": summary, "description": DESC, "order_code": code, "goal": "", "ticket_error": "",
           "required": _table("ams_required_fields")["rows"], "monitor_email": "m@mock.example"}
    return _derive(WF, "s00b_ticket_facts", [row])[0]


def test_tads_68322_summary_and_description_with_different_order_codes_ask_instead_of_looking_up():
    bad = _facts(f"[TEST AgentOS SR-22.2] Nhờ kiểm tra thông tin khuyến mãi của đơn {A}")
    assert (bad["order_mismatch"], bad["code_valid"], bad["lookup"]) == (1, 0, [])
    assert (bad["summary_order_codes"], bad["desc_order_codes"]) == ([A], [B])
    rules = {r["id"]: r for r in _steps(WF)["s03a_detect"]["params"]["rules"]}
    assert rules["missing_info"]["conditions"] == [{"column": "code_valid", "op": "==", "value": 0}]

    text = _steps(WF)["s03d_ticket_text"]["inputs"]["rows"][0]
    row = {**text, "issue_key": "TADS-68322", "order_code": B, "code_valid": 0, "missing": [], "ticket_unread": 0,
           "ticket_unread_text": "", "check_id": "missing_info", "reason": rules["missing_info"]["reason"], "pl_row": None,
           "assignee_row": None, "monitor": "ngannn10", "order_mismatch": 1, "summary_order_codes": [A],
           "desc_order_codes": [B], "has_promo": 0, "order_found": 0, "evidence_ref": None}
    out = _derive(WF, "s03d_ticket_text", [row])[0]
    # #3379 (TADS-69131 ý 2): mảnh này từng đứng riêng một dòng, không có «Dear» — giờ gộp vào câu hỏi
    assert out["ticket_note"] == ("Dear anh/chị, chưa đủ cơ sở để kiểm tra, nhờ anh/chị check lại và "
                                  f"chỉnh sửa/bổ sung lên Description: Thông tin mã đơn hàng chưa khớp "
                                  f"ở Tiêu đề ({A}) và Description ({B}).")
    assert out["handoff_assignee"] == "ngannn10" and out["handoff_confirmed"] is False and out["handoff_pl"] is None
    # không lệch nhưng thiếu mã ⇒ câu hỏi cũ giữ nguyên
    old = _derive(WF, "s03d_ticket_text", [{**row, "order_mismatch": 0, "order_code": ""}])[0]
    assert old["ticket_note"] == ("Dear anh/chị, chưa đủ cơ sở để kiểm tra, nhờ anh/chị check lại và "
                                  "chỉnh sửa/bổ sung lên Description: Thiếu thông tin mã đơn hàng Long Châu "
                                  "(23 chữ số).")  # #2798 (TADS-68422), lời mới #3379 (TADS-69131 ý 2)


def test_the_same_code_in_both_places_or_only_one_place_is_looked_up_as_before():
    same = _facts(f"[TEST AgentOS SR-22.2] Nhờ kiểm tra thông tin khuyến mãi của đơn {B}")
    assert (same["order_mismatch"], same["code_valid"], len(same["lookup"])) == (0, 1, 1)
    no_code_in_title = _facts("[TEST AgentOS SR-22.2] Nhờ kiểm tra thông tin khuyến mãi")
    assert (no_code_in_title["order_mismatch"], no_code_in_title["code_valid"]) == (0, 1)
