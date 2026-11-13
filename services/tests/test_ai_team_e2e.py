"""E2E integration test — full AI team creation chain."""
from __future__ import annotations

import os
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from services.tests._workflow_owner_support import activate_owner as _activate_owner


@pytest.fixture(autouse=True)
def _env(monkeypatch, tmp_path):
    monkeypatch.setenv("LLM_MOCK", "1")
    monkeypatch.setenv("AGENTOS_DEV_AUTH", "1")
    monkeypatch.setenv("TEAMS_UPLOAD_DIR", str(tmp_path / "uploads"))
    monkeypatch.setenv("SKILL_TYPE_PROPOSALS_PATH", str(tmp_path / "proposals.json"))


@pytest.fixture
def client():
    from services.api.routes_teams import _reset_rate_limits, _reset_directive_history, _reset_audit, _reset_activate_store
    from services.api.teams_session_store import reset_store
    from services.runtime.ai.ai_team_audit import _reset_audit_events
    reset_store()
    _reset_rate_limits()
    _reset_directive_history()
    _reset_audit_events()
    _reset_activate_store()
    import services.api.app as app_mod
    c = TestClient(app_mod.app, raise_server_exceptions=False)
    yield c
    reset_store()
    _reset_rate_limits()
    _reset_directive_history()
    _reset_audit_events()
    _reset_activate_store()


@pytest.fixture
def headers(client):
    resp = client.post("/auth/login", json={"username": "finance.lead", "password": "demo"})
    assert resp.status_code == 200
    return {"Authorization": f"Bearer {resp.json()['access_token']}"}


DOCX_PATH = Path(__file__).parent.parent.parent / "docs/requirements/af/long-chau/F-TranBTH-AI_Ready_DoiSoatViDienTu.docx"


class TestFullChainE2E:
    @pytest.mark.skipif(not DOCX_PATH.exists(), reason="fixture docx not found")
    def test_full_chain(self, client, headers):
        # 1. Upload
        with open(DOCX_PATH, "rb") as f:
            r = client.post("/teach/from-requirement", files={"file": ("test.docx", f, "application/vnd.openxmlformats-officedocument.wordprocessingml.document")}, data={"description": "E2E test", "name": "E2E team"}, headers=headers)
        assert r.status_code == 200, r.text
        sid = r.json()["data"]["session_id"]

        # 2. Propose
        r = client.post(f"/teach/{sid}/propose", headers=headers)
        assert r.status_code == 200, r.text
        assert r.json()["data"]["skills"]

        # 3. Directive
        r = client.post(f"/teach/{sid}/directive", json={"directive": "add validation step after fetch", "scope": "team"}, headers=headers)
        assert r.status_code == 200, r.text
        did = r.json()["data"]["directive_id"]

        # 4. Approve
        r = client.post(f"/teach/{sid}/directive/approve", json={"directive_id": did}, headers=headers)
        assert r.status_code == 200, r.text

        # 5. Trial
        # spec trial-sample-grounding R-2 (OQ-1 = 1-B): any upload source in this team needs a
        # REAL sample before Mode A runs at all — otherwise the honest verdict is the
        # ``not_ready`` refusal, and this step would stop asserting the fetch-simulated contract
        # it exists for.
        from services.tests._teams_flow_helpers import _seed_upload_samples
        _seed_upload_samples(sid)
        r = client.post(f"/teach/{sid}/trial", json={"mode": "sample"}, headers=headers)
        assert r.status_code == 200, r.text
        trial = r.json()["data"]
        # R-11 honest lane: THIS fixture is a recording-fetch team, and a Mode-A sample
        # trial performs NO real fetch — so the honest verdict is deterministically
        # 'simulated' (logic ⟂ fetch). The pre-R-11 (pass|partial)-only expectation encoded
        # the very false-green that lane removed; asserting the EXACT honest outcome here
        # (not a widened pass|partial|simulated OR) pins that a future flip back to a
        # green pass/partial for a no-fetch trial is caught.
        assert trial["overall_status"] == "simulated"
        assert len(trial["results"]) > 0

        # R-05: the "add validation step" directive adds a needs_detail detect scaffold
        # (predicate expr:False) that the activate gate INTENTIONALLY blocks until refined.
        # Simulate the per-skill edit-form refinement (shared helper, DRY) before activate.
        from services.tests._teams_flow_helpers import _refine_scaffolds
        _refine_scaffolds(sid)

        # 6. Activate
        r = client.post(f"/teach/{sid}/activate", json={"schedule": "every weekday at 7am", "department_scope": ["accounting"], "notify_on": ["error"], "supervisor": "lead1", "workflow_name": "E2E workflow", "worker_id": _activate_owner()}, headers=headers)
        assert r.status_code == 200, r.text
        act = r.json()["data"]
        assert act["status"] == "active"
        assert act["workflow_id"].startswith("wf_")
        assert act["cron"] == "0 7 * * 1-5"

        # 7. Verify audit events. Audit rows are tenant-scoped by ``tenant_of(p)`` (the
        # chain claim = "fptshop" for the dev-auth finance.lead login), NOT the username —
        # the old "finance.lead" arg was a stale pre-tenant-scoping expectation.
        from services.runtime.ai.ai_team_audit import get_audit_events
        events = get_audit_events("fptshop", sid)
        actions = [e["action"] for e in events]
        assert "upload" in actions
        assert "directive" in actions
        assert "approve" in actions
        assert "trial" in actions
        assert "activate" in actions
