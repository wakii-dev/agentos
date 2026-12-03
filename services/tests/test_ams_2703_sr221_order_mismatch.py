"""#2703 (TADS-68143) — SR-22.1 Summary vs Description order-code mismatch and User ask example guard."""
from __future__ import annotations

from services.tests.test_ams_2121_sr23_gapfix import _derive, _table
from services.tests.test_ams_2132_sr221_pack import WF, _step5, _ticket_facts


def test_tads_68143_summary_vs_description_order_code_mismatch():
    """1.4.7 (TADS-68143): when Summary and Description contain different 23-digit order codes,
    SR-22.1 blocks RSA lookup (order_mismatch=1, code_valid=0) and replies with the mismatch message;
    matching codes proceeds normally."""
    summary_526 = "[AI TEST] SR-22.1 Check log thao tác của user trên đơn 80006523641796138406526"
    desc_525 = (
        "Mã đơn 80006523641796138406525.\n"
        "Mô tả hành động: nhân viên tạo đơn và thu tiền đơn trong ngày 12/01/2026.\n"
        "NVBH: 66096\n"
        "Nhờ anh chị kiểm tra user nào đã thu tiền và hoàn tất đơn."
    )
    bad = _derive(WF, "s00b_ticket_facts", [{
        "summary": summary_526, "description": desc_525, "order_code": "80006523641796138406526",
        "goal": "", "required": _table("ams_required_fields")["rows"], "ticket_error": "",
        "monitor_email": "m@mock.example"}])[0]
    assert bad["order_mismatch"] == 1 and bad["code"] == "" and bad["code_valid"] == 0 and bad["lookup"] == []

    reply = _step5(check_id="missing_info", code_valid=0, missing=[], reporter_name="baobtg", order_mismatch=1)
    assert reply["handoff_reply_only"] is True
    assert reply["handoff_reply_text"] == (
        "Dear [~baobtg] Thông tin mã đơn hàng chưa khớp ở Tiêu đề và Description , nhờ anh/ chị kiểm tra lại")

    same = _derive(WF, "s00b_ticket_facts", [{
        "summary": summary_526.replace("526", "525"), "description": desc_525, "order_code": "80006523641796138406525",
        "goal": "", "required": _table("ams_required_fields")["rows"], "ticket_error": "",
        "monitor_email": "m@mock.example"}])[0]
    assert same["order_mismatch"] == 0 and same["code_valid"] == 1 and len(same["lookup"]) == 1


def test_user_ask_example_does_not_self_match_while_real_reply_matches():
    """#2703: bot's example «ví dụ User: baobtg» never satisfies SR-22.1's user field; real «User: baobtg» does."""
    example = "Để xử lý tiếp, nhờ anh/chị bổ sung thêm thông tin User thao tác, ví dụ User: baobtg"
    assert _ticket_facts(example)["asked_user"] == ""
    assert _ticket_facts("User: baobtg")["asked_user"] == "baobtg"
