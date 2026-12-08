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
