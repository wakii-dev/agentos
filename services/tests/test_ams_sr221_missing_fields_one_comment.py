"""SR-22.1: list all missing fields (including Mã đơn hàng) in ONE W1-01 comment, and accept 'xem'/'tra' in goal."""
from __future__ import annotations

import json
from pathlib import Path

from services.tests._ams_required_check import required_check
from services.tests.test_ams_2132_sr221_pack import _ticket_facts
from services.tests.test_ams_2333_required_data import _derive, _rows, _steps

W1 = Path(__file__).resolve().parents[2] / "services/runtime/workforce_seed/packs/ams-w1-ticket-coordination.json"


def _ask_styles() -> list[dict]:
    w1 = json.loads(W1.read_text("utf-8"))
    return next(t["rows"] for t in w1["tables"] if t["name"] == "ams_ask_styles")


def _w1_ask(description: str, *, summary: str = "[AI TEST] SR-22.1 Check log thao tác của user trên đơn Long Châu",
            provided_order_code: str = "", comments: list[dict] | None = None) -> dict:
    steps = _steps()
    req_row = required_check([{
        "use_case": "SR-22.1", "required": _rows(), "summary": summary, "description": description,
        "attachments": [], "comments": comments or [], "provided": {"order_code": provided_order_code},
        "agent_comment_times": [],
    }])[0]
    vals = _derive(steps["s03r_required_values"], {
        "s03r_required": {"rows_derived": [req_row]},
        "s01a_jira_get_issue": {"summary": summary, "description": description},
        "s07a_project_key": {"rows_derived": [{"use_case": "SR-22.1"}]},
    })
    ask = _derive(steps["s03b_ask_reasons"], {
        "s03r_required": {"rows_derived": [req_row]},
        "s03r_required_values": {"rows_derived": [vals]},
        "s03_evaluator": {"verdict": {"reasons": ["ticket còn thiếu thông tin"] if vals["missing_text"] else [],
                                      "by_check": {"missing_fields": 1 if vals["missing_text"] else 0}}},
        "s08c_confirm_facts": {"rows_derived": [{"reporter_mention": "[~baobtg]", "unlisted_note": ""}]},
        "ticket": {"key": "TADS-68231"},
        "s07a_project_key": {"rows_derived": [{"route_note": "", "use_case": "SR-22.1"}]},
        "s01a_jira_get_issue": {"reporter_name": "baobtg"},
        "table": {"ams_ask_styles": _ask_styles()},
    })
    return {"present": vals["present"], "missing_text": vals["missing_text"],
            "ask_text": ask["ask_text"], "ask_body": ask["ask_body"]}


def test_tads_68231_missing_order_code_and_user_asked_in_one_comment():
    """TADS-68231: description has action + goal but no 23-digit order code and no user.
    W1-01 must ask for BOTH Mã đơn hàng and User thao tác in ONE single comment (even if LLM supplied junk)."""
    desc = "Nhờ anh/ chị kiểm tra log user nào đã thu tiền và hoàn tất đơn giúp em nha"
    out = _w1_ask(desc, provided_order_code="FB-0055")
    assert out["present"] == [0, 1, 0, 1]
    assert out["missing_text"] != ""
    assert out["ask_text"] == "Mã đơn hàng; User thao tác, ví dụ User: baobtg"
    assert out["ask_body"] == (
        "Dear [~baobtg], AMS đã tiếp nhận ticket TADS-68231. "
        "Để xử lý tiếp, nhờ anh/chị bổ sung/làm rõ: Mã đơn hàng; User thao tác, ví dụ User: baobtg."
    )


def test_missing_all_four_fields_combined_in_one_comment():
    """When all 4 required fields are missing, W1-01 lists every missing item in ONE single comment."""
    out = _w1_ask("Phiếu này gửi bộ phận liên quan ạ")
    assert out["present"] == [0, 0, 0, 0]
    assert out["missing_text"] != ""
    assert out["ask_text"] == (
        "Mã đơn hàng; mô tả hành động thao tác trên đơn; User thao tác, ví dụ User: baobtg; mong muốn"
    )
    assert "Mã đơn hàng" in out["ask_body"]
    assert "User thao tác, ví dụ User: baobtg" in out["ask_body"]
    assert "mong muốn" in out["ask_body"]


def test_tads_68143_goal_xem_thong_tin_is_accepted_and_only_missing_user_is_asked():
    """TADS-68143: 'Nhờ anh chị xem thông tin xác nhận...' satisfies goal in both W1-01 and SR-22.1."""
    desc = (
        "Mã đơn 80006523641796138406525.\n"
        "Mô tả hành động: nhân viên tạo đơn và thu tiền đơn trong ngày 12/01/2026.\n"
        "Nhờ anh chị xem thông tin xác nhận user nào đã thu tiền và hoàn tất đơn."
    )
    out = _w1_ask(desc)
    assert out["present"] == [1, 1, 0, 1]
    # TADS-68446: with a valid unique 23-digit order code (no mismatch), W1-01 lets SR-22.1 check RSA first
    assert out["missing_text"] == ""
    sr = _ticket_facts(desc + "\nUser: baobtg")
    assert sr["missing"] == []
    assert "Nhờ anh chị xem thông tin" in sr["goal_text"]


def test_tads_68446_commented_order_code_checks_rsa_before_asking_missing_user():
    """TADS-68446: ticket missing order code + user -> Round 1 asks both in W1-01.
    Round 2: user comments a 23-digit order code (non-existent on RSA), still no user ->
    W1-01 does NOT block on missing user (missing_text == '') and hands off to SR-22.1 so RSA is checked first;
    SR-22.1 reports order_not_found BEFORE asking for User thao tác."""
    from services.tests.test_ams_2121_sr23_gapfix import _steps as _w2_steps
    from services.tests.test_ams_2132_sr221_pack import WF, _step5

    desc = "Nhờ anh/ chị kiểm tra log user nào đã thu tiền và hoàn tất đơn giúp em nha"
    # Round 1: missing order code + user -> W1-01 blocks and asks both
    r1 = _w1_ask(desc)
    assert r1["present"] == [0, 1, 0, 1]
    assert r1["missing_text"] != ""
    assert "Mã đơn hàng" in r1["ask_body"] and "User thao tác, ví dụ User: baobtg" in r1["ask_body"]

    # Round 2: user comments a 23-digit order code (still no user) -> W1-01 lets it pass to SR-22.1
    fake_code = "80006523641796138409999"
    r2 = _w1_ask(desc, comments=[{"author": "baobtg", "body": f"Mã đơn: {fake_code}"}])
    assert r2["present"] == [1, 1, 0, 1]
    assert r2["missing_text"] == ""

    # Inside SR-22.1: s03a_detect checks order_not_found BEFORE info_incomplete
    rules = _w2_steps(WF)["s03a_detect"]["params"]["rules"]
    rule_ids = [r["id"] for r in rules]
    assert rule_ids.index("order_not_found") < rule_ids.index("info_incomplete")

    not_found = _step5(
        check_id="order_not_found", code_valid=1, order_code=fake_code,
        missing=["mã user thao tác"], reporter_name="baobtg",
    )
    assert not_found["handoff_reply_only"] is True
    assert not_found["handoff_reply_text"] == (
        f"Dear [~baobtg] check thấy đơn hàng {fake_code} không tồn tại, nhờ anh/ chị check lại giúp em"
    )

    # When RSA DOES find the order, SR-22.1 concludes info_incomplete and asks for User thao tác
    incomplete = _step5(
        check_id="info_incomplete", code_valid=1, order_code=fake_code,
        missing=["mã user thao tác"], reporter_name="baobtg",
    )
    assert incomplete["handoff_reply_only"] is True
    assert incomplete["handoff_reply_text"] == (
        "Dear [~baobtg], nhờ anh/chị bổ sung thêm thông tin còn thiếu: User thao tác, ví dụ User: baobtg."
    )
