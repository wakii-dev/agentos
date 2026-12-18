"""TADS-68474: SR-22.1 converts ticket Type Incident -> Support Request on both Step 5 and Step 8."""
from __future__ import annotations

import pytest

from services.tests._ams_need_info_w102 import w102
from services.tests.test_ams_2121_sr23_gapfix import _steps
from services.tests.test_ams_2132_sr221_pack import WF, _step5, _value

SR = "Support Request"


@pytest.mark.parametrize(
    "case_id",
    [
        "a_missing_info",               # Step 8: missing_info
        "b_order_refused_403",          # Step 8: order_not_found
        "d_missing_action_asks_back",   # Step 8: info_incomplete
        "c_complete_ticket_order_read", # Step 5: order_read
    ],
)
def test_sr221_hands_issue_type_to_support_request_on_both_step5_and_step8(case_id):
    hand = _steps(WF)["s03e_handoff"]["params"]
    assert "issue_type_to" in hand["business_keys"]
    assert hand["handoff_inputs"]["issue_type_to"] == "${s03d_ticket_text.rows_derived.0.issue_type_to}"
    assert _value(case_id, "outputs.s03e_handoff.inputs.issue_type_to") == SR


def test_sr221_step5_and_step8_w1_02_writes_issuetype_support_request_when_incident():
    # Step 5 (order_read): Incident -> Support Request
    out5 = _step5(check_id="order_read", pl_row="PL1.1", team_row="rsa_offline", reporter_name="baobtg")
    assert out5["issue_type_to"] == SR
    w5 = w102(
        {"issue_key": "TADS-68474", "project_key": "TADS", "issue_type": "Incident",
         "pl": "PL1.1", "assignee_team": "rsa_offline", "monitor": "90005",
         "issue_type_to": out5["issue_type_to"], "ticket_note": out5["ticket_note"],
         "skip_narrative": True, "_handoff_parent": "run_step5"},
        ticket_monitor="90005",
    )
    assert w5["s02e"]["type_to"] == SR
    assert w5["s02e"]["fields"]["issuetype"] == {"name": SR}
    assert "Loại ticket: Incident → Support Request" in w5["s02e"]["card_plan_note"]

    # Step 8 (order_not_found / info_incomplete, reply_only=True, pl=""): Incident -> Support Request
    out8 = _step5(check_id="order_not_found", code_valid=1, order_code="80006523641796138409999",
                  missing=[], reporter_name="baobtg")
    assert out8["issue_type_to"] == SR and out8["handoff_reply_only"] is True
    w8 = w102(
        {"issue_key": "TADS-68474", "project_key": "TADS", "issue_type": "Incident",
         "pl": "", "monitor": "90005", "reply_only": True,
         "reply_text": out8["handoff_reply_text"], "issue_type_to": out8["issue_type_to"],
         "ticket_note": out8["ticket_note"], "_handoff_parent": "run_step8"},
        ticket_monitor="90005",
    )
    assert w8["s02e"]["type_to"] == SR
    assert w8["s02e"]["fields"]["issuetype"] == {"name": SR}
    assert "Loại ticket: Incident → Support Request" in w8["s02e"]["card_plan_note"]

    # Already Support Request -> no redundant issuetype write
    same = w102(
        {"issue_key": "TADS-68474", "project_key": "TADS", "issue_type": SR,
         "pl": "", "monitor": "90005", "reply_only": True,
         "reply_text": out8["handoff_reply_text"], "issue_type_to": SR,
         "ticket_note": out8["ticket_note"], "_handoff_parent": "run_same"},
        ticket_monitor="90005",
    )
    assert same["s02e"]["type_to"] == ""
    assert "issuetype" not in same["s02e"]["fields"]


def test_tads_68509_w1_01_hands_sr221_missing_info_to_uc_so_incident_converts_to_sr():
    """TADS-68509: SR-22.1 missing order_code bypasses W1-01 required block -> SR-22.1 Step 8 -> W1-02 converts Incident -> Support Request."""
    from services.tests.test_ams_2798_sr222_dear_basis import _w1_derive, _w1_table

    rows = _w1_table("ams_use_case_fields")["rows"]
    sr221 = next(r for r in rows if r["project"] == "TADS" and r["use_case"] == "SR-22.1")
    assert sr221["required_in_use_case"] is True

    # W1-01 s03l_line_values skips required list for SR-22.1 so s03_evaluator does not block before wf_ams_sr_22_1
    req = _w1_table("ams_required_fields")["rows"]
    s03l = _w1_derive(
        "s03l_line_values",
        {
            "required": req,
            "use_case": "SR-22.1",
            "summary": "[AI TEST] SR-22.1 Check log thao tác của user trên đơn Long Châu",
            "description": "User 66096\nNhờ anh/ chị kiểm tra log user nào đã thu tiền và hoàn tất đơn giúp em nha",
            "comments": [],
            "reporter": "baobtg",
            "reporter_name": "baobtg",
            "supplied": "",
            "excluded_indexes": [],
            "uc_fields": rows,
        },
    )
    assert s03l["uc_required"] == 1
    assert s03l["required"] == []

    # SR-22.1 Step 8 (missing_info: missing order_code) -> W1-02 writes issuetype = Support Request + reply_only comment
    out = _step5(check_id="missing_info", code_valid=0, order_code="", pl_row="", team_row="",
                 missing=[], reporter_name="baobtg")
    assert out["issue_type_to"] == SR
    assert out["handoff_reply_only"] is True
    assert out["handoff_reply_text"] == "Dear [~baobtg], nhờ anh/chị bổ sung thêm thông tin còn thiếu: Mã đơn hàng."

    w = w102(
        {"issue_key": "TADS-68509", "project_key": "TADS", "issue_type": "Incident",
         "pl": "", "monitor": "90005", "reply_only": True,
         "reply_text": out["handoff_reply_text"], "issue_type_to": out["issue_type_to"],
         "ticket_note": out["ticket_note"], "_handoff_parent": "run_68509"},
        ticket_monitor="90005",
    )
    assert w["s02e"]["type_to"] == SR
    assert w["s02e"]["fields"]["issuetype"] == {"name": SR}
    assert "Loại ticket: Incident → Support Request" in w["s02e"]["card_plan_note"]


def test_tads_68535_w1_01_does_not_block_sr221_order_mismatch_when_rules_empty():
    """TADS-68535: with required_in_use_case=True (rules=[]), W1-01 s03r_required_values does NOT block on
    order_mismatch; SR-22.1 handles mismatch + missing User thao tác and W1-02 converts Incident -> Support Request."""
    from services.tests.test_ams_2333_required_data import _derive as _w1_derive_step, _steps as _w1_steps

    summary = "[AI TEST] SR-22.1 Check log thao tác của user trên đơn Long Châu 80006523641796138406526"
    description = "Nhờ anh/ chị kiểm tra log user nào đã thu tiền và hoàn tất đơn giúp em nha\n\n80006523641796138406525"

    # W1-01 s03r_required_values with rules=[] (from s03l_line_values when required_in_use_case=True)
    vals = _w1_derive_step(_w1_steps()["s03r_required_values"], {
        "s03r_required": {"rows_derived": [{"rules": [], "present": [], "provided": {}, "text": f"{summary}\n{description}",
                                            "ticket_raw": f"{summary}\n{description}"}]},
        "s01a_jira_get_issue": {"summary": summary, "description": description, "comments": []},
        "s07a_project_key": {"rows_derived": [{"use_case": "SR-22.1"}]},
    })
    assert vals["order_mismatch"] == 0
    assert vals["missing_text"] == ""

    # SR-22.1 Step 8 catches BOTH order_mismatch + missing User thao tác -> W1-02 converts Incident -> Support Request
    out = _step5(
        check_id="missing_info", code_valid=0, order_code="", pl_row="", team_row="",
        missing=["mã user thao tác"], reporter_name="baobtg", order_mismatch=1,
        summary_order_codes=["80006523641796138406526"], desc_order_codes=["80006523641796138406525"],
    )
    assert out["issue_type_to"] == SR and out["handoff_reply_only"] is True
    assert out["handoff_reply_text"] == (
        "Dear [~baobtg] Thông tin mã đơn hàng chưa khớp ở Tiêu đề (80006523641796138406526) "
        "và Description (80006523641796138406525) và bổ sung thêm thông tin: User thao tác, ví dụ User: baobtg."
    )
    w = w102(
        {"issue_key": "TADS-68535", "project_key": "TADS", "issue_type": "Incident",
         "pl": "", "monitor": "90005", "reply_only": True,
         "reply_text": out["handoff_reply_text"], "issue_type_to": out["issue_type_to"],
         "ticket_note": out["ticket_note"], "_handoff_parent": "run_68535"},
        ticket_monitor="90005",
    )
    assert w["s02e"]["type_to"] == SR
    assert w["s02e"]["fields"]["issuetype"] == {"name": SR}
    assert "Loại ticket: Incident → Support Request" in w["s02e"]["card_plan_note"]


def test_sr221_step5_attaches_epic_tads_36460_only_on_step5():
    """SR-22.1 1.5.3: Step 5 (order_read) attaches Epic TADS-36460; Step 8 leaves epic empty."""
    hand = _steps(WF)["s03e_handoff"]["params"]
    assert "epic" in hand["business_keys"]
    assert hand["handoff_inputs"]["epic"] == "${s03d_ticket_text.rows_derived.0.handoff_epic?}"
    assert _value("c_complete_ticket_order_read", "outputs.s03e_handoff.inputs.epic") == "TADS-36460"
    for cid in ("a_missing_info", "b_order_refused_403", "d_missing_action_asks_back"):
        assert _value(cid, "outputs.s03e_handoff.inputs.epic") == "", cid

    out5 = _step5(check_id="order_read", pl_row="PL1.1", team_row="rsa_offline", reporter_name="baobtg")
    assert out5["handoff_epic"] == "TADS-36460"
    w5 = w102(
        {"issue_key": "TADS-68474", "project_key": "TADS", "issue_type": SR,
         "pl": "PL1.1", "assignee_team": "rsa_offline", "monitor": "90005",
         "epic": out5["handoff_epic"], "issue_type_to": out5["issue_type_to"],
         "ticket_note": out5["ticket_note"], "skip_narrative": True, "_handoff_parent": "run_epic5"},
        ticket_monitor="90005",
    )
    assert w5["s02e"]["epic"] == "TADS-36460"

