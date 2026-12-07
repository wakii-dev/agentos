"""SR-22.1: only attach the check-log evidence image on Step 5 (check_id == 'order_read')."""
from __future__ import annotations

from services.tests.test_ams_2121_sr23_gapfix import _steps
from services.tests.test_ams_2132_sr221_pack import WF, _value


def test_sr_22_1_only_generates_and_attaches_evidence_on_step_5_order_read():
    guard = _steps(WF)["s03c_evidence"]["guard"]
    assert "s03b_conclusion.rows_mapped.0.check_id == 'order_read'" in guard
    # Step 8 (info_incomplete, missing_info, order_not_found): no evidence image created or handed off
    for cid in ("a_missing_info", "b_order_refused_403", "d_missing_action_asks_back"):
        assert _value(cid, "steps.s03c_evidence.status") == "skipped", cid
        assert _value(cid, "outputs.s03e_handoff.inputs.evidence_ref") is None, cid
    # Step 5 (order_read): evidence image generated and handed off
    assert _value("c_complete_ticket_order_read", "steps.s03c_evidence.status") == "succeeded"
    assert _value("c_complete_ticket_order_read", "outputs.s03c_evidence.report.row_count") == 5
    assert _value("c_complete_ticket_order_read", "outputs.s03e_handoff.inputs.evidence_ref")
