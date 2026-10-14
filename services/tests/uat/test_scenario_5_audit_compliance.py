"""Scenario 5: Audit & Compliance.

Tests: auditor views run history, run detail, downloads artifacts, cannot modify.
"""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient


# ---------------------------------------------------------------------------
# 5.1 — Auditor views run history
# ---------------------------------------------------------------------------
class TestAuditorRunHistory:
    def test_auditor_can_list_runs(self, client: TestClient, headers_auditor):
        """Auditor can view all runs with status, dates, initiator."""
        r = client.get("/runs", headers=headers_auditor)
        assert r.status_code == 200
        # Paginated envelope: {items, page, page_size, total}.
        body = r.json()
        assert isinstance(body["items"], list)

    def test_auditor_can_view_audit_log(self, client: TestClient, headers_auditor):
        """Auditor can access /audit endpoint."""
        r = client.get("/audit", headers=headers_auditor)
        assert r.status_code == 200

    @pytest.mark.skip(reason="manual UAT step — see runbook: auditor filters runs by date range and status in UI")
    def test_filter_by_date_and_status(self):
        """Human verifies filter by date range and status works in UI."""
        pass


# ---------------------------------------------------------------------------
# 5.2 — Auditor views run detail
# ---------------------------------------------------------------------------
class TestAuditorRunDetail:
    @pytest.mark.skip(reason="manual UAT step — see runbook: auditor views run detail, verifies step timeline with timestamps + actors")
    def test_run_detail_shows_timeline(self):
        """Full step timeline visible: who did what, evidence attached, timestamps."""
        pass


# ---------------------------------------------------------------------------
# 5.3 — Auditor downloads artifacts
# ---------------------------------------------------------------------------
class TestAuditorDownloadArtifacts:
    @pytest.mark.skip(reason="manual UAT step — see runbook: auditor downloads all 3 reports, verifies files match operator view")
    def test_auditor_downloads_reports(self):
        """All 3 reports downloadable; files match what operator saw."""
        pass


# ---------------------------------------------------------------------------
# 5.4 — Auditor cannot modify or approve
# ---------------------------------------------------------------------------
class TestAuditorReadOnly:
    def test_auditor_cannot_create_run(self, client: TestClient, headers_auditor):
        """Auditor cannot create runs — 403."""
        body = {"workflow_id": "finance.tax_reconciliation.v1", "inputs": {}}
        r = client.post("/runs", json=body, headers=headers_auditor)
        assert r.status_code == 403

    def test_auditor_cannot_approve(self, client: TestClient, headers_auditor):
        """Auditor cannot approve — 403."""
        r = client.post("/approvals/appr_test/decide",
                        json={"status": "approved", "comment": "audit"},
                        headers=headers_auditor)
        assert r.status_code == 403

    @pytest.mark.skip(reason="manual UAT step — see runbook: verify no action buttons visible for auditor in UI")
    def test_no_action_buttons_in_ui(self):
        """Human verifies auditor sees no modify/approve buttons in the UI."""
        pass
