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

    reply = _step5(check_id="missing_info", code_valid=0, missing=[], reporter_name="baobtg", order_mismatch=1,
                   summary_order_codes=["80006523641796138406526"], desc_order_codes=["80006523641796138406525"])
    assert reply["handoff_reply_only"] is True
    assert reply["handoff_reply_text"] == (
        "Dear [~baobtg] Thông tin mã đơn hàng chưa khớp ở Tiêu đề (80006523641796138406526) "
        "và Description (80006523641796138406525), nhờ anh/ chị kiểm tra lại")

    same = _derive(WF, "s00b_ticket_facts", [{
        "summary": summary_526.replace("526", "525"), "description": desc_525, "order_code": "80006523641796138406525",
        "goal": "", "required": _table("ams_required_fields")["rows"], "ticket_error": "",
        "monitor_email": "m@mock.example"}])[0]
    assert same["order_mismatch"] == 0 and same["code_valid"] == 1 and len(same["lookup"]) == 1


def test_tads_68316_editing_title_or_description_with_new_mismatch_posts_again_without_spam():
    """TADS-68316: editing Title or Description to a new mismatched order-code pair produces a new
    ask_body so ams_requester_ask_text@1.1.0 sets posted_before=0, while re-polling unchanged codes
    keeps posted_before=1 (no spam loop)."""
    import json
    from pathlib import Path
    from services.tests._ams_required_check import required_check
    from services.tests.test_ams_2333_required_data import _derive as _w1_derive, _rows, _steps as _w1_steps

    packs = Path(__file__).resolve().parents[2] / "services/runtime/workforce_seed/packs"
    w1 = json.loads((packs / "ams-w1-ticket-coordination.json").read_text("utf-8"))
    styles = next(t["rows"] for t in w1["tables"] if t["name"] == "ams_ask_styles")
    lib = json.loads((packs / "library-ams-intake.json").read_text("utf-8"))
    ask_op = next(s for s in lib["skills"]
                  if s["skill_id"] == "ams_requester_ask_text" and s["version"] == "1.1.0")["spec"]["operations"][0]
    steps = _w1_steps()

    def run_ask(summary: str, description: str, comments: list[dict],
                ledger_times: list[dict] | None = None) -> dict:
        req_row = required_check([{
            "use_case": "SR-22.1", "required": _rows(), "summary": summary, "description": description,
            "attachments": [], "comments": comments, "provided": {},
            "agent_comment_times": ledger_times or [],
        }])[0]
        vals = _w1_derive(steps["s03r_required_values"], {
            "s03r_required": {"rows_derived": [req_row]},
            "s01a_jira_get_issue": {"summary": summary, "description": description},
            "s07a_project_key": {"rows_derived": [{"use_case": "SR-22.1"}]},
        })
        ask = _w1_derive(steps["s03b_ask_reasons"], {
            "s03r_required": {"rows_derived": [req_row]},
            "s03r_required_values": {"rows_derived": [vals]},
            "s03_evaluator": {"verdict": {"reasons": ["ticket còn thiếu thông tin"],
                                          "by_check": {"missing_fields": 1}}},
            "s08c_confirm_facts": {"rows_derived": [{"reporter_mention": "[~baobtg]", "unlisted_note": ""}]},
            "ticket": {"key": "TADS-68316"},
            "s07a_project_key": {"rows_derived": [{"route_note": "", "use_case": "SR-22.1"}]},
            "s01a_jira_get_issue": {"reporter_name": "baobtg"},
            "table": {"ams_ask_styles": styles},
        })
        res = _w1_derive(
            {"inputs": {"rows": [{"key": "TADS-68316", "comments": comments, "body": ask["ask_body"],
                                  "ticket_monitor_email": "m@mock.example", "reporter_name": ask["ask_reporter"],
                                  "reask_after_reply": ask["reask_after_reply"]}]},
             "params": ask_op["params"]},
            {},
        )
        return {"body": res["body"], "posted_before": res["posted_before"]}

    # B1: initial mismatch (6526 vs 6525) -> posts comment 1
    b1 = run_ask("Đơn 80006523641796138406526", "Mã đơn 80006523641796138406525", [])
    assert b1["posted_before"] == 0
    assert "(80006523641796138406526)" in b1["body"] and "(80006523641796138406525)" in b1["body"]

    # Re-poll without edit -> blocked by dedup (no spam loop; bot comment filtered by ledger)
    c1 = [{"created": "2026-12-07T01:00:00.000Z", "body": b1["body"]}]
    t1 = [{"created": "2026-12-07T01:00:00.000000Z", "unresolved": 0}]
    assert run_ask("Đơn 80006523641796138406526", "Mã đơn 80006523641796138406525", c1, t1)["posted_before"] == 1

    # B2: user EDITS Title (6526 -> 6524), Description still 6525, no new comment -> MUST post again
    b2 = run_ask("Đơn 80006523641796138406524", "Mã đơn 80006523641796138406525", c1, t1)
    assert b2["posted_before"] == 0
    assert "(80006523641796138406524)" in b2["body"] and "(80006523641796138406525)" in b2["body"]

    # Re-poll after B2 comment without further edit -> blocked by dedup
    c2 = c1 + [{"created": "2026-12-07T01:05:00.000Z", "body": b2["body"]}]
    t2 = t1 + [{"created": "2026-12-07T01:05:00.000000Z", "unresolved": 0}]
    assert run_ask("Đơn 80006523641796138406524", "Mã đơn 80006523641796138406525", c2, t2)["posted_before"] == 1

    # B3: user EDITS Description (6525 -> 6527), Title still 6524, no new comment -> MUST post again
    b3 = run_ask("Đơn 80006523641796138406524", "Mã đơn 80006523641796138406527", c2, t2)
    assert b3["posted_before"] == 0
    assert "(80006523641796138406524)" in b3["body"] and "(80006523641796138406527)" in b3["body"]

    # B4: user reverts Title back to 6526 while Description is 6525 (latest comment is B2: 6524/6525) -> posts again
    b4 = run_ask("Đơn 80006523641796138406526", "Mã đơn 80006523641796138406525", c2, t2)
    assert b4["posted_before"] == 0

    # TADS-68319 (updated 1.5.1: user optional): mismatch + missing mong muốn -> ONE combined comment
    desc_missing_goal = (
        "Mã đơn 80006523641796138406525.\n"
        "Mô tả hành động: nhân viên tạo đơn và thu tiền đơn trong ngày 12/01/2026."
    )
    combined = run_ask("Đơn 80006523641796138406526", desc_missing_goal, [])
    assert combined["posted_before"] == 0
    assert combined["body"] == (
        "Dear [~baobtg] Thông tin mã đơn hàng chưa khớp ở Tiêu đề (80006523641796138406526) "
        "và Description (80006523641796138406525) "
        "và bổ sung thêm thông tin: mong muốn."
    )

    # Mismatch ONLY (action, goal all present; user optional) -> mismatch message without extra missing suffix
    only_mismatch = run_ask(
        "Đơn 80006523641796138406526",
        desc_missing_goal + "\nNhờ anh/ chị kiểm tra log user nào đã thu tiền và hoàn tất đơn giúp em nha",
        [],
    )
    assert only_mismatch["body"] == (
        "Dear [~baobtg] Thông tin mã đơn hàng chưa khớp ở Tiêu đề (80006523641796138406526) "
        "và Description (80006523641796138406525), nhờ anh/ chị kiểm tra lại"
    )

    # SR-22.1 s03d_ticket_text also combines mismatch + missing user in ONE reply
    sr_combined = _step5(
        check_id="missing_info", code_valid=0, missing=["mã user thao tác"],
        reporter_name="baobtg", order_mismatch=1,
        summary_order_codes=["80006523641796138406526"], desc_order_codes=["80006523641796138406525"],
    )
    assert sr_combined["handoff_reply_only"] is True
    assert sr_combined["handoff_reply_text"] == (
        "Dear [~baobtg] Thông tin mã đơn hàng chưa khớp ở Tiêu đề (80006523641796138406526) "
        "và Description (80006523641796138406525) "
        "và bổ sung thêm thông tin: User thao tác, ví dụ User: baobtg."
    )


def test_user_ask_example_does_not_self_match_while_real_reply_matches():
    """#2703: bot's example «ví dụ User: baobtg» never satisfies SR-22.1's user field; real «User: baobtg» does."""
    example = "Để xử lý tiếp, nhờ anh/chị bổ sung thêm thông tin User thao tác, ví dụ User: baobtg"
    assert _ticket_facts(example)["asked_user"] == ""
    assert _ticket_facts("User: baobtg")["asked_user"] == "baobtg"


def test_tads_68404_order_not_found_sends_reply_only_tagging_reporter():
    """1.4.11 (TADS-68404): order_not_found sends reply_only + reply_text tagging [~reporter_name]."""
    not_found = _step5(
        check_id="order_not_found", code_valid=1, missing=[], reporter_name="baobtg",
        order_code="80006523641796138406527",
    )
    assert not_found["handoff_reply_only"] is True
    assert not_found["handoff_reply_text"] == (
        "Dear [~baobtg] check thấy đơn hàng 80006523641796138406527 không tồn tại, nhờ anh/ chị check và chỉnh sửa lại Description cho đúng giúp em"
    )

    no_reporter = _step5(
        check_id="order_not_found", code_valid=1, missing=[], reporter_name="",
        order_code="80006523641796138406527",
    )
    assert no_reporter["handoff_reply_only"] is True
    assert no_reporter["handoff_reply_text"] == (
        "Dear anh/chị check thấy đơn hàng 80006523641796138406527 không tồn tại, nhờ anh/ chị check và chỉnh sửa lại Description cho đúng giúp em"
    )


def test_tads_68479_matched_header_ignores_stale_comment_code_and_4b_latest_comment_wins():
    """TADS-68479: once Summary & Description agree on one 23-digit order code, an earlier human comment
    with a different 23-digit code must NOT trap W1-01 or SR-22.1 in missing order_code.
    Option 4b: when neither Summary nor Description has an order code, the latest human comment with
    a single 23-digit code wins (bot comments excluded; two codes in one comment stays ambiguous)."""
    from services.tests._ams_required_check import required_check
    from services.tests.test_ams_2333_required_data import _derive as _w1_derive, _rows, _steps as _w1_steps

    steps = _w1_steps()
    c_6524 = "80006523641796138406524"
    c_6525 = "80006523641796138406525"
    c_6526 = "80006523641796138406526"

    def w1_vals(summary: str, description: str, comments: list[dict], ledger: list[dict] | None = None) -> dict:
        req_row = required_check([{
            "use_case": "SR-22.1", "required": _rows(), "summary": summary, "description": description,
            "attachments": [], "comments": comments, "provided": {}, "agent_comment_times": ledger or [],
        }])[0]
        return _w1_derive(steps["s03r_required_values"], {
            "s03r_required": {"rows_derived": [req_row]},
            "s01a_jira_get_issue": {"summary": summary, "description": description, "comments": comments},
            "s07a_project_key": {"rows_derived": [{"use_case": "SR-22.1"}]},
        })

    # 1) Exact TADS-68479 scenario: Summary & Description fixed to 6525, stale human comment has 6524
    stale_comments = [{"created": "2026-12-08T09:57:22.451Z", "body": c_6524}]
    v1 = w1_vals(
        f"[AI TEST] SR-22.1 Check log thao tác của user trên đơn Long Châu {c_6525}",
        f"Mã đơn {c_6525}.\nNhờ anh/ chị kiểm tra log user nào đã thu tiền và hoàn tất đơn giúp em nha",
        stale_comments,
    )
    assert v1["order_mismatch"] == 0 and v1["values"]["order_code"] == c_6525 and v1["present"][0] == 1

    # SR-22.1 s00b_ticket_facts also picks 6525 even when order_code input is empty and stale comment has 6524
    sr1 = _derive(WF, "s00b_ticket_facts", [{
        "summary": f"Check log đơn {c_6525}", "description": f"Mã đơn {c_6525}.\nUser: 66096\nNhờ kiểm tra đơn",
        "comments": stale_comments, "order_code": "", "goal": "", "required": _table("ams_required_fields")["rows"],
        "ticket_error": "", "monitor_email": "m@mock.example",
    }])[0]
    assert sr1["order_mismatch"] == 0 and sr1["code"] == c_6525 and sr1["code_valid"] == 1

    # 2) Rule 3: only Description has 1 code (Title has none), stale comment has 6524 -> picks Description's 6525
    v2 = w1_vals("Check log thao tác user", f"Mã đơn {c_6525}.", stale_comments)
    assert v2["order_mismatch"] == 0 and v2["values"]["order_code"] == c_6525

    # 3) Rule 4b: neither Title nor Description has order code; Comment 1=6524, Comment 2=6525 -> picks latest 6525
    two_comments = [
        {"created": "2026-12-08T09:57:22.451Z", "body": c_6524},
        {"created": "2026-12-08T10:10:07.484Z", "body": c_6525},
        {"created": "2026-12-08T10:11:00.000Z", "body": f"Bot reply {c_6526}"},
    ]
    bot_ledger = [{"created": "2026-12-08T10:11:00.000000Z", "unresolved": 0}]
    v3 = w1_vals("Check log thao tác user", "Nhờ kiểm tra đơn giúp em", two_comments, bot_ledger)
    assert v3["values"]["order_code"] == c_6525 and v3["present"][0] == 1

    sr3 = _derive(WF, "s00b_ticket_facts", [{
        "summary": "Check log thao tác user", "description": "Nhờ kiểm tra đơn giúp em",
        "comments": two_comments, "excluded_indexes": "2", "order_code": "", "goal": "",
        "required": _table("ams_required_fields")["rows"], "ticket_error": "", "monitor_email": "m@mock.example",
    }])[0]
    assert sr3["code"] == c_6525 and sr3["code_valid"] == 1

    # 4) Multi-order comment (two distinct 23-digit codes in the latest comment) -> accepted by SR-22.1 (1.5.0)
    v4 = w1_vals("Check log thao tác user", "Nhờ kiểm tra đơn", [{"created": "2026-12-08T10:12:00.000Z",
                                                                 "body": f"Đơn {c_6524} và {c_6525}"}])
    assert v4["values"]["order_code"] == c_6524 and v4["present"][0] == 1
