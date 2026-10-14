"""Tests for the runtime session-read endpoint + service-principal auth (R-03).

Covers the Stage-3A auth path: the agent runtime authenticates as the
``agentops-runtime`` service principal and reads a bound session's
storage_state via POST /runtime/sessions/{key}/storage-state.

Bypass scenarios under test:
  - human token → 403 (cannot reach a service-only endpoint)
  - service token + agent bound to session → 200, returns storage_state
  - service token + agent NOT bound → 403 (binding is the authority)
  - service token carrying an agent_id claim that mismatches the body → 403
    (a per-agent-scoped token cannot widen to an arbitrary agent)
  - revoked session → 403
"""
from __future__ import annotations

import json
import os
import time
from unittest.mock import patch

import pytest


def _service_token(agent_id: str | None = None, *, with_azp: bool = True,
                   chain: str | None = "fptshop") -> str:
    """Mint an HS256 dev token that the API classifies as a service principal.

    _principal_kind() classifies service when agent_id claim present OR
    azp startswith 'agentops-runtime'. We mirror a per-chain Keycloak
    client-credentials token (Stage 3I): azp = agentops-runtime-<chain> and a
    hardcoded `chain` claim. ``chain=None`` mints a legacy chain-less token.
    """
    import jwt as pyjwt
    from services.api.config import JWT_DEV_SECRET, KEYCLOAK_AUDIENCE
    now = int(time.time())
    claims = {
        "iss": "agentops-dev",
        "aud": KEYCLOAK_AUDIENCE,
        "sub": "service-account-agentops-runtime",
        "iat": now,
        "exp": now + 3600,
    }
    if with_azp:
        claims["azp"] = f"agentops-runtime-{chain}" if chain else "agentops-runtime"
    if chain is not None:
        claims["chain"] = chain
    if agent_id is not None:
        claims["agent_id"] = agent_id
    return pyjwt.encode(claims, JWT_DEV_SECRET, algorithm="HS256")


@pytest.fixture
def env(pg_store):
    """PG fidelity lane: rebind the API app singleton to ``pg_store`` (real PgStore
    on an isolated cloned cluster-PG DB). Session storage is the in-memory
    ``TestSessionVault`` (conftest monkeypatch); the DB backs app boot + audit."""
    e = {
        "AGENTOPS_DB_URL": pg_store.dsn,
        "AGENTOPS_DEV_AUTH": "1",
        "AGENTOPS_VAULT_KEY": "",
        "LLM_MOCK": "1",
    }
    with patch.dict(os.environ, e, clear=False):
        import importlib
        import services.runtime.session_vault as vault_mod
        from services.tests.conftest import TestSessionVault
        vault_mod.SessionVault = TestSessionVault
        import services.api.app as app_mod
        importlib.reload(app_mod)
        app_mod._store = pg_store
        from fastapi.testclient import TestClient
        # Reach the singleton the routes use so we can seed sessions/bindings.
        import services.api.routes_sessions as rs
        rs._vault_instance = None  # force fresh
        client = TestClient(app_mod.app)
        # Human login for negative test.
        ha = client.post("/auth/login", json={"username": "finance.lead", "password": "demo"})
        human_token = ha.json().get("access_token", "")
        yield {"client": client, "rs": rs, "human_token": human_token}


def _seed_session(rs, *, key: str, owner: str, agent_id: str | None,
                  state: dict | None = None, tenant: str = "fptshop") -> None:
    vault = rs._get_vault()
    blob = json.dumps(state or {"cookies": [{"name": "sid", "value": "x"}], "origins": []}).encode()
    vault.put(key, blob, actor=owner, source_system="report_frt", tenant_id=tenant)
    if agent_id:
        vault.bind_agent(key, agent_id, bound_by=owner)


def test_human_token_rejected(env):
    c = env["client"]
    _seed_session(env["rs"], key="sess_h", owner="finance.lead", agent_id="agent_x")
    r = c.post("/runtime/sessions/sess_h/storage-state",
               json={"agent_id": "agent_x"},
               headers={"Authorization": f"Bearer {env['human_token']}"})
    assert r.status_code == 403
    assert "service principal" in r.json().get("detail", "")


def test_service_bound_agent_ok(env):
    c = env["client"]
    _seed_session(env["rs"], key="sess_ok", owner="finance.lead", agent_id="agent_a")
    tok = _service_token()  # azp-only service token (no per-agent claim)
    r = c.post("/runtime/sessions/sess_ok/storage-state",
               json={"agent_id": "agent_a"},
               headers={"Authorization": f"Bearer {tok}"})
    assert r.status_code == 200, r.text
    body = r.json()
    assert "storage_state" in body
    assert isinstance(body["storage_state"]["cookies"], list)
    assert isinstance(body["storage_state"]["origins"], list)


def test_service_wrong_agent_forbidden(env):
    c = env["client"]
    _seed_session(env["rs"], key="sess_wa", owner="finance.lead", agent_id="agent_a")
    tok = _service_token()
    r = c.post("/runtime/sessions/sess_wa/storage-state",
               json={"agent_id": "agent_b"},  # not bound
               headers={"Authorization": f"Bearer {tok}"})
    assert r.status_code == 403
    assert r.json()["detail"]["error"] == "SESSION_FORBIDDEN"


def test_service_token_claim_must_match_body(env):
    """A token scoped to agent_a cannot read agent_b's session even if agent_b
    is bound — the body cannot widen a per-agent-claimed token."""
    c = env["client"]
    _seed_session(env["rs"], key="sess_claim", owner="finance.lead", agent_id="agent_b")
    tok = _service_token(agent_id="agent_a")  # token says agent_a
    r = c.post("/runtime/sessions/sess_claim/storage-state",
               json={"agent_id": "agent_b"},  # body tries to widen
               headers={"Authorization": f"Bearer {tok}"})
    assert r.status_code == 403
    assert r.json()["detail"]["error"] == "SESSION_FORBIDDEN"


def test_service_token_claim_match_ok(env):
    c = env["client"]
    _seed_session(env["rs"], key="sess_match", owner="finance.lead", agent_id="agent_a")
    tok = _service_token(agent_id="agent_a")
    r = c.post("/runtime/sessions/sess_match/storage-state",
               json={"agent_id": "agent_a"},
               headers={"Authorization": f"Bearer {tok}"})
    assert r.status_code == 200, r.text


def test_service_revoked_session_forbidden(env):
    c = env["client"]
    _seed_session(env["rs"], key="sess_rev", owner="finance.lead", agent_id="agent_a")
    env["rs"]._get_vault().revoke("sess_rev", actor="finance.lead", tenant_id="fptshop")
    tok = _service_token()
    r = c.post("/runtime/sessions/sess_rev/storage-state",
               json={"agent_id": "agent_a"},
               headers={"Authorization": f"Bearer {tok}"})
    assert r.status_code == 403
    assert r.json()["detail"]["error"] == "SESSION_FORBIDDEN"


def test_service_missing_session_404(env):
    c = env["client"]
    tok = _service_token(agent_id="agent_a")
    r = c.post("/runtime/sessions/sess_nope/storage-state",
               json={"agent_id": "agent_a"},
               headers={"Authorization": f"Bearer {tok}"})
    # Non-existent session → vault.get returns None → endpoint maps to 404.
    assert r.status_code == 404
    assert r.json()["detail"]["error"] == "SESSION_NOT_FOUND"


# ── Stage 3I: tenant scoping on the service read ─────────────────────────────

def test_service_token_without_chain_forbidden(env):
    """A chain-less runtime token (legacy agentops-runtime) must be rejected — the
    global fetch agent could otherwise read any tenant's bound session."""
    c = env["client"]
    _seed_session(env["rs"], key="sess_nc", owner="finance.lead", agent_id="agent_a", tenant="fptshop")
    tok = _service_token(chain=None)  # azp=agentops-runtime, no chain claim
    r = c.post("/runtime/sessions/sess_nc/storage-state",
               json={"agent_id": "agent_a"},
               headers={"Authorization": f"Bearer {tok}"})
    assert r.status_code == 403
    assert r.json()["detail"]["error"] == "SESSION_FORBIDDEN"


def test_service_cross_tenant_forbidden(env):
    """The P1 fix: a long_chau runtime token cannot read an fptshop session even
    though the SAME global fetch agent is bound to it."""
    c = env["client"]
    _seed_session(env["rs"], key="sess_ft", owner="finance.lead", agent_id="automation_cqt_browser", tenant="fptshop")
    tok = _service_token(chain="long_chau")  # different chain
    r = c.post("/runtime/sessions/sess_ft/storage-state",
               json={"agent_id": "automation_cqt_browser"},
               headers={"Authorization": f"Bearer {tok}"})
    assert r.status_code == 403
    assert r.json()["detail"]["error"] == "SESSION_FORBIDDEN"


def test_service_same_tenant_ok(env):
    """Same-chain runtime token reads its own tenant's bound session."""
    c = env["client"]
    _seed_session(env["rs"], key="sess_st", owner="finance.lead", agent_id="automation_cqt_browser", tenant="fptshop")
    tok = _service_token(chain="fptshop")
    r = c.post("/runtime/sessions/sess_st/storage-state",
               json={"agent_id": "automation_cqt_browser"},
               headers={"Authorization": f"Bearer {tok}"})
    assert r.status_code == 200, r.text
