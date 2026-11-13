"""Shared fixtures + helpers for the ``/teach`` route suites (``test_routes_teams*.py``).

TD-0194: ``test_routes_teams.py`` was 2111 LOC; it is split by endpoint and these
definitions live here ONCE. ``test_tenant_isolation.py`` still imports them through
``test_routes_teams`` (re-exported there).
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient


_GOLDEN_SPEC_PATH = Path(__file__).parent / "fixtures" / "an_khoa_skill_spec.json"


def _load_golden_spec() -> dict:
    return json.loads(_GOLDEN_SPEC_PATH.read_text(encoding="utf-8"))


@pytest.fixture(autouse=True)
def _env_setup(monkeypatch, tmp_path):
    """Set up env for all tests."""
    monkeypatch.setenv("LLM_MOCK", "1")
    monkeypatch.setenv("AGENTOS_DEV_AUTH", "1")
    monkeypatch.setenv("TEAMS_UPLOAD_DIR", str(tmp_path / "uploads"))
    monkeypatch.setenv("SKILL_TYPE_PROPOSALS_PATH", str(tmp_path / "proposals.json"))


@pytest.fixture
def client():
    """Fresh TestClient with clean session store and rate limits."""
    from services.api.routes_teams import _reset_rate_limits, _reset_directive_history
    from services.api.teams_session_store import reset_store
    reset_store()
    _reset_rate_limits()
    _reset_directive_history()

    import services.api.app as app_mod
    c = TestClient(app_mod.app, raise_server_exceptions=False)
    yield c

    reset_store()
    _reset_rate_limits()
    _reset_directive_history()


@pytest.fixture
def auth_headers(client: TestClient) -> dict:
    resp = client.post("/auth/login", json={"username": "finance.lead", "password": "demo"})
    assert resp.status_code == 200, resp.text
    token = resp.json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture
def auth_headers_operator(client: TestClient) -> dict:
    """Different user from a DIFFERENT chain/tenant (long_chau vs fptshop).
    admin.platform is in chain=long_chau; finance.lead is in chain=fptshop.
    This fixture provides a user that should be denied access to fptshop sessions.
    """
    resp = client.post("/auth/login", json={"username": "builder.longchau", "password": "demo"})
    assert resp.status_code == 200, resp.text
    token = resp.json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


# ── Helpers ─────────────────────────────────────────────────────────────────

DOCX_PATH = "docs/requirements/af/long-chau/F-TranBTH-AI_Ready_DoiSoatViDienTu.docx"


def _upload_requirement(client: TestClient, headers: dict, docx_path: str = DOCX_PATH) -> dict:
    """Upload a real .docx and return the response JSON."""
    full_path = Path(__file__).parent.parent.parent / docx_path
    if not full_path.exists():
        pytest.skip(f"Test fixture not found: {full_path}")
    with open(full_path, "rb") as f:
        resp = client.post(
            "/teach/from-requirement",
            files={"file": ("test.docx", f, "application/vnd.openxmlformats-officedocument.wordprocessingml.document")},
            data={"description": "Đối soát ví điện tử", "name": "Team đối soát ví"},
            headers=headers,
        )
    assert resp.status_code == 200, resp.text
    return resp.json()


@pytest.fixture
def auth_headers_same_tenant(client: TestClient) -> dict:
    """A DIFFERENT user in the SAME tenant (fptshop) as finance.lead.
    Used to prove per-user owner scoping: same tenant, must NOT see/touch
    another user's owned draft."""
    resp = client.post("/auth/login", json={"username": "finance.approver", "password": "demo"})
    assert resp.status_code == 200, resp.text
    token = resp.json()["access_token"]
    return {"Authorization": f"Bearer {token}"}



def _seed_session_with_spec(client: TestClient, headers: dict) -> tuple[str, str, dict]:
    """Create a session (via upload) and attach the golden spec to one skill.

    Returns (session_id, skill_id, spec). Writes directly to the store so the
    test does not depend on the LLM-mock proposal producing a validator-clean
    spec — the API surface under test is the GET/PATCH spec endpoints.
    """
    up = _upload_requirement(client, headers)
    session_id = up["data"]["session_id"]
    spec = _load_golden_spec()
    skill_id = spec["skill_id"]

    from services.api._teams_session import get_store
    store = get_store()
    team_proposal = {
        "skills": [{"id": skill_id, "name": spec["name"], "skill_type": spec["skill_type"], "skill_spec": spec}],
        "new_types_needed": [],
    }
    store.update(session_id, skill_specs=[spec], team_proposal=team_proposal)
    return session_id, skill_id, spec



def _auth_headers_admin(client: TestClient) -> dict:
    resp = client.post("/auth/login", json={"username": "admin.platform", "password": "demo"})
    assert resp.status_code == 200, resp.text
    return {"Authorization": f"Bearer {resp.json()['access_token']}"}
