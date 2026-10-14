"""Scenario 4: Error Handling & Edge Cases.

Tests: wrong file format, session expired, unauthorized approval, empty file, duplicate run.
"""
from __future__ import annotations

import io

import pytest
from fastapi.testclient import TestClient


# ---------------------------------------------------------------------------
# 4.1 — Upload wrong file format (PDF instead of XLSX)
# ---------------------------------------------------------------------------
class TestWrongFileFormat:
    def test_upload_pdf_rejected(self, client: TestClient, headers_lead):
        """Upload a PDF file; system should reject with clear error, no crash."""
        fake_pdf = io.BytesIO(b"%PDF-1.4 fake content")
        r = client.post("/uploads", headers=headers_lead,
                        files={"file": ("wrong.pdf", fake_pdf, "application/pdf")})
        # Should either reject (4xx) or accept but fail at preview/run
        # At minimum, no 500 crash
        assert r.status_code < 500

    def test_upload_preview_invalid_file(self, client: TestClient, headers_lead):
        """Preview of non-Excel file should return error, not crash."""
        fake = io.BytesIO(b"not an excel file at all")
        r = client.post("/uploads/preview", headers=headers_lead,
                        files={"file": ("garbage.txt", fake, "text/plain")})
        assert r.status_code < 500


# ---------------------------------------------------------------------------
# 4.2 — Session expired during live fetch
# ---------------------------------------------------------------------------
class TestSessionExpired:
    @pytest.mark.skip(reason="manual UAT step — see runbook: let session expire, trigger live fetch, verify retry message")
    def test_expired_session_retry_message(self):
        """System shows clear message to re-login when session expired. No data loss."""
        pass


# ---------------------------------------------------------------------------
# 4.3 — Unauthorized user tries to approve
# ---------------------------------------------------------------------------
class TestUnauthorizedApproval:
    def test_auditor_cannot_approve(self, client: TestClient, headers_auditor):
        """finance.auditor cannot approve — 403."""
        r = client.post("/approvals/appr_test/decide",
                        json={"status": "approved", "comment": "hack"},
                        headers=headers_auditor)
        assert r.status_code == 403

    def test_lead_cannot_approve(self, client: TestClient, headers_lead):
        """finance.lead cannot approve — 403."""
        r = client.post("/approvals/appr_test/decide",
                        json={"status": "approved", "comment": "hack"},
                        headers=headers_lead)
        assert r.status_code == 403


# ---------------------------------------------------------------------------
# 4.4 — Empty CQT file (0 invoices)
# ---------------------------------------------------------------------------
class TestEmptyFile:
    @pytest.mark.skip(reason="manual UAT step — see runbook: upload empty CQT file, verify run completes with 0-row report")
    def test_empty_cqt_no_crash(self):
        """Run with empty CQT file completes with empty report, no crash."""
        pass


# ---------------------------------------------------------------------------
# 4.5 — Duplicate run for same date range
# ---------------------------------------------------------------------------
class TestDuplicateRun:
    @pytest.mark.skip(reason="manual UAT step — see runbook: create 2 runs for same date range, verify warning shown")
    def test_duplicate_run_warning(self):
        """System warns about duplicate date range; no silent overwrite."""
        pass
