"""``/teach`` drafts lifecycle, cross-tenant denial, rate limiting and admin oversight view.

Split out of ``test_routes_teams.py`` (TD-0194).
Requires LLM_MOCK=1 (set by the autouse ``_env_setup`` fixture).
"""
from __future__ import annotations

from pathlib import Path

import pytest

# Shared fixtures/helpers (TD-0194: moved out of this module so the suite could be split
# by endpoint without copies). Importing a fixture registers it for this module.
from services.tests._teams_route_fixtures import (  # noqa: F401 — pytest fixtures by import
    DOCX_PATH,
    _auth_headers_admin,
    _env_setup,
    _upload_requirement,
    auth_headers,
    auth_headers_operator,
    auth_headers_same_tenant,
    client,
)


# ── Drafts: naming, list, detail, meta, delete, owner-scoping ──────────────

class TestDraftsLifecycle:
    def test_upload_without_name_returns_422(self, client, auth_headers):
        full_path = Path(__file__).parent.parent.parent / DOCX_PATH
        if not full_path.exists():
            pytest.skip(f"fixture missing: {full_path}")
        with open(full_path, "rb") as f:
            resp = client.post(
                "/teach/from-requirement",
                files={"file": ("test.docx", f, "application/vnd.openxmlformats-officedocument.wordprocessingml.document")},
                data={"description": "x"},  # no name
                headers=auth_headers,
            )
        assert resp.status_code == 422
        body = resp.json()
        assert body["code"] == "VALIDATION_ERROR"
        assert any(e["location"]["field"] == "name" for e in body["errors"])

    def test_list_returns_own_drafts_newest_first(self, client, auth_headers):
        _upload_requirement(client, auth_headers)
        _upload_requirement(client, auth_headers)
        resp = client.get("/teach", headers=auth_headers)
        assert resp.status_code == 200
        rows = resp.json()["data"]
        assert len(rows) == 2
        for r in rows:
            assert r["name"] == "Team đối soát ví"
            assert r["status"] == "draft"
            assert "session_id" in r and "phase" in r

    def test_list_is_per_user(self, client, auth_headers, auth_headers_same_tenant):
        # finance.lead owns a draft; finance.approver (same tenant) sees none.
        _upload_requirement(client, auth_headers)
        resp = client.get("/teach", headers=auth_headers_same_tenant)
        assert resp.status_code == 200
        assert resp.json()["data"] == []
        # owner still sees their own
        resp_owner = client.get("/teach", headers=auth_headers)
        assert len(resp_owner.json()["data"]) == 1

    def test_get_detail_returns_full_state(self, client, auth_headers):
        up = _upload_requirement(client, auth_headers)
        sid = up["data"]["session_id"]
        resp = client.get(f"/teach/{sid}", headers=auth_headers)
        assert resp.status_code == 200
        data = resp.json()["data"]
        assert data["session_id"] == sid
        assert data["name"] == "Team đối soát ví"
        assert data["analysis"] is not None  # rehydratable

    def test_patch_meta_updates_phase_and_name(self, client, auth_headers):
        up = _upload_requirement(client, auth_headers)
        sid = up["data"]["session_id"]
        resp = client.patch(f"/teach/{sid}", json={"phase": "propose", "name": "Tên mới"}, headers=auth_headers)
        assert resp.status_code == 200
        detail = client.get(f"/teach/{sid}", headers=auth_headers).json()["data"]
        assert detail["phase"] == "propose"
        assert detail["name"] == "Tên mới"

    def test_patch_invalid_phase_returns_422(self, client, auth_headers):
        up = _upload_requirement(client, auth_headers)
        sid = up["data"]["session_id"]
        resp = client.patch(f"/teach/{sid}", json={"phase": "bogus"}, headers=auth_headers)
        assert resp.status_code == 422

    def test_patch_form_draft_persists_and_whitelists(self, client, auth_headers):
        """B2: Phase-5 form draft persists server-side (survives resume) and only
        whitelisted keys are stored — a stray client key never lands in the blob."""
        up = _upload_requirement(client, auth_headers)
        sid = up["data"]["session_id"]
        resp = client.patch(f"/teach/{sid}", headers=auth_headers, json={"form_draft": {
            "schedule": "0 9 * * 1", "departments": "Kế toán", "notifyOn": ["fail"],
            "supervisor": "an.tax_lead", "evil": "should-be-dropped",
        }})
        assert resp.status_code == 200, resp.text
        detail = client.get(f"/teach/{sid}", headers=auth_headers).json()["data"]
        fd = detail["form_draft"]
        assert fd["schedule"] == "0 9 * * 1"
        assert fd["departments"] == "Kế toán"
        assert fd["notifyOn"] == ["fail"]
        assert fd["supervisor"] == "an.tax_lead"
        assert "evil" not in fd  # whitelist dropped the stray key

    def test_patch_form_draft_schedule_mode_round_trips(self, client, auth_headers):
        """R-3/AC-4.1 (P1 regression): the step-5 run mode (scheduleMode) MUST survive
        PATCH→GET so a 'manual' selection is not lost on resume. Without scheduleMode in
        the whitelist the BE silently strips it and the FE hydrates back to 'auto'."""
        up = _upload_requirement(client, auth_headers)
        sid = up["data"]["session_id"]
        resp = client.patch(f"/teach/{sid}", headers=auth_headers, json={"form_draft": {
            "scheduleMode": "manual", "schedule": "0 8 * * *",
        }})
        assert resp.status_code == 200, resp.text
        fd = client.get(f"/teach/{sid}", headers=auth_headers).json()["data"]["form_draft"]
        assert fd["scheduleMode"] == "manual"  # survived the round-trip
        assert fd["schedule"] == "0 8 * * *"

    def test_patch_form_draft_schedule_mode_clamps_bad_value(self, client, auth_headers):
        """A scheduleMode outside {'auto','manual'} is defensively dropped, not persisted,
        so a bad client value can't poison resume hydration."""
        up = _upload_requirement(client, auth_headers)
        sid = up["data"]["session_id"]
        resp = client.patch(f"/teach/{sid}", headers=auth_headers, json={"form_draft": {
            "scheduleMode": "bogus", "schedule": "0 8 * * *",
        }})
        assert resp.status_code == 200, resp.text
        fd = client.get(f"/teach/{sid}", headers=auth_headers).json()["data"]["form_draft"]
        assert "scheduleMode" not in fd  # clamp dropped the out-of-range value
        assert fd["schedule"] == "0 8 * * *"

    def test_patch_domain_override_persists_and_surfaces_on_resume(self, client, auth_headers):
        """Feature B: a valid domain-override is persisted and folded into the
        analysis blob on GET so a resumed draft shows the corrected domain."""
        up = _upload_requirement(client, auth_headers)
        sid = up["data"]["session_id"]
        resp = client.patch(f"/teach/{sid}", json={"domain": "hr"}, headers=auth_headers)
        assert resp.status_code == 200, resp.text
        detail = client.get(f"/teach/{sid}", headers=auth_headers).json()["data"]
        # The override wins — the FE mapper reads analysis.domain_detected.
        assert detail["analysis"]["domain_detected"] == "hr"

    def test_patch_unknown_domain_returns_422(self, client, auth_headers):
        """Only active Domain-SoT slugs are accepted — no free text."""
        up = _upload_requirement(client, auth_headers)
        sid = up["data"]["session_id"]
        resp = client.patch(f"/teach/{sid}", json={"domain": "not-a-real-domain"}, headers=auth_headers)
        assert resp.status_code == 422
        assert resp.json()["detail"]["fields"]["domain"] == "unknown_domain"

    def test_patch_blank_name_returns_422(self, client, auth_headers):
        up = _upload_requirement(client, auth_headers)
        sid = up["data"]["session_id"]
        resp = client.patch(f"/teach/{sid}", json={"name": "   "}, headers=auth_headers)
        assert resp.status_code == 422

    def test_delete_removes_draft(self, client, auth_headers):
        up = _upload_requirement(client, auth_headers)
        sid = up["data"]["session_id"]
        assert client.delete(f"/teach/{sid}", headers=auth_headers).status_code == 200
        assert client.get(f"/teach/{sid}", headers=auth_headers).status_code == 404
        assert client.get("/teach", headers=auth_headers).json()["data"] == []

    def test_other_user_same_tenant_denied(self, client, auth_headers, auth_headers_same_tenant):
        up = _upload_requirement(client, auth_headers)
        sid = up["data"]["session_id"]
        # finance.approver (same tenant fptshop) must be denied on the owned draft
        assert client.get(f"/teach/{sid}", headers=auth_headers_same_tenant).status_code == 403
        assert client.patch(f"/teach/{sid}", json={"phase": "propose"}, headers=auth_headers_same_tenant).status_code == 403
        assert client.delete(f"/teach/{sid}", headers=auth_headers_same_tenant).status_code == 403




# ── Cross-tenant access blocked ────────────────────────────────────────────

class TestCrossTenant:
    def test_tenant_a_cannot_access_tenant_b_session(self, client, auth_headers, auth_headers_operator):
        upload = _upload_requirement(client, auth_headers)
        session_id = upload["data"]["session_id"]

        # Operator (different user = different tenant_id) tries to access
        resp = client.post(f"/teach/{session_id}/propose", headers=auth_headers_operator)
        assert resp.status_code == 403


# ── Rate limiting ──────────────────────────────────────────────────────────

class TestRateLimiting:
    def test_21st_session_returns_429(self, client, auth_headers, tmp_path, monkeypatch):
        """Per-tenant rate limit: the configured N sessions/hr → N+1 returns 429. The limit
        is configurable (settings.teams_session_create_limit_per_hour, default 100); pin it
        to 20 here so the test stays fast + independent of the default."""
        from services.api.config import settings
        monkeypatch.setattr(settings, "teams_session_create_limit_per_hour", 20)
        # Create a minimal valid docx for fast uploads
        from docx import Document
        doc = Document()
        doc.add_paragraph("Đối soát ví điện tử e-wallet reconciliation")
        docx_path = tmp_path / "small.docx"
        doc.save(str(docx_path))

        for i in range(20):
            with open(docx_path, "rb") as f:
                resp = client.post(
                    "/teach/from-requirement",
                    files={"file": (f"test_{i}.docx", f, "application/vnd.openxmlformats-officedocument.wordprocessingml.document")},
                    data={"description": "test", "name": f"Team {i}"},
                    headers=auth_headers,
                )
            assert resp.status_code == 200, f"Upload {i} failed: {resp.text}"

        # 21st should be rate limited
        with open(docx_path, "rb") as f:
            resp = client.post(
                "/teach/from-requirement",
                files={"file": ("test_21.docx", f, "application/vnd.openxmlformats-officedocument.wordprocessingml.document")},
                data={"description": "test"},
                headers=auth_headers,
            )
        assert resp.status_code == 429




# ── 1f. Admin cross-tenant VIEW (oversight) — platform.admin sees any draft ──


class TestAdminCrossTenantView:
    """platform.admin may VIEW any team draft across tenants/users for oversight
    (parity with the drafts list_all + runs/workflows). Non-admins stay scoped."""

    def test_admin_can_view_another_users_draft(self, client, auth_headers):
        # finance.lead (fptshop) creates a draft.
        created = client.post(
            "/teach/from-requirement",
            data={"description": "Đối soát ví điện tử hằng ngày", "name": "Owned by lead"},
            headers=auth_headers,
        )
        assert created.status_code == 200, created.text
        sid = created.json()["data"]["session_id"]

        # platform.admin GETs the SAME draft → 200 (not 403), despite not owning it.
        admin_h = _auth_headers_admin(client)
        r = client.get(f"/teach/{sid}", headers=admin_h)
        assert r.status_code == 200, r.text
        assert r.json()["data"]["session_id"] == sid

    def test_non_admin_other_user_still_forbidden(self, client, auth_headers, auth_headers_operator):
        created = client.post(
            "/teach/from-requirement",
            data={"description": "Đối soát ví điện tử", "name": "Owned by lead 2"},
            headers=auth_headers,
        )
        assert created.status_code == 200, created.text
        sid = created.json()["data"]["session_id"]

        # A different non-admin user must NOT see it (owner/tenant gate still holds).
        r = client.get(f"/teach/{sid}", headers=auth_headers_operator)
        assert r.status_code == 403, r.text
