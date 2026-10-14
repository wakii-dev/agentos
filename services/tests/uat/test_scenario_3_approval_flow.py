"""Scenario 3: Approval Flow.

Tests the approval gate: run pauses → approver sees request → approve/reject → run continues.
"""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient


# ---------------------------------------------------------------------------
# 3.1 — Run detects invalid invoices, pauses at approval step
# ---------------------------------------------------------------------------
class TestApprovalGatePause:
    def test_approvals_endpoint_accessible(self, client: TestClient, headers_approver):
        """Verify /approvals endpoint returns list for approver."""
        r = client.get("/approvals", headers=headers_approver)
        assert r.status_code == 200
        assert isinstance(r.json(), list)

    @pytest.mark.skip(reason="manual UAT step — see runbook: trigger run with invalid invoices, verify status=awaiting_approval")
    def test_run_pauses_at_approval_step(self):
        """Run with data containing logic errors pauses at approval gate."""
        pass


# ---------------------------------------------------------------------------
# 3.2 — Approver receives notification / sees in inbox
# ---------------------------------------------------------------------------
class TestApproverInbox:
    @pytest.mark.skip(reason="manual UAT step — see runbook: approver checks inbox for approval request with summary")
    def test_approver_sees_approval_request(self):
        """Approver sees approval request with count + invoice types summary."""
        pass

    @pytest.mark.skip(reason="manual UAT step — see runbook: tester confirms approval card text matches Vietnamese UI")
    def test_approval_card_vietnamese_text(self):
        """Human verifies approval card displays correctly in Vietnamese."""
        pass


# ---------------------------------------------------------------------------
# 3.3 — Approver approves → run continues
# ---------------------------------------------------------------------------
class TestApproveFlow:
    def test_approve_requires_approver_role(self, client: TestClient, headers_lead):
        """finance.lead cannot approve — 403."""
        r = client.post("/approvals/appr_fake/decide", json={"status": "approved", "comment": "test"},
                        headers=headers_lead)
        assert r.status_code == 403

    def test_approve_nonexistent_returns_404(self, client: TestClient, headers_approver):
        """Approving non-existent approval returns 404."""
        r = client.post("/approvals/appr_nonexist/decide",
                        json={"status": "approved", "comment": "uat"},
                        headers=headers_approver)
        assert r.status_code == 404

    @pytest.mark.skip(reason="manual UAT step — see runbook: approver approves, verify run continues and resubmit recorded in audit")
    def test_approve_continues_run(self):
        """After approval, run continues; resubmit recorded in audit trail."""
        pass


# ---------------------------------------------------------------------------
# 3.4 — Approver rejects → run completes without resubmit
# ---------------------------------------------------------------------------
class TestRejectFlow:
    @pytest.mark.skip(reason="manual UAT step — see runbook: approver rejects, verify rejection reason visible in run detail")
    def test_reject_completes_without_resubmit(self):
        """After rejection, run completes without resubmit; reason recorded."""
        pass
