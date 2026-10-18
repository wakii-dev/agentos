"""Tests for the runtime session-read endpoint + service-principal auth (R-03).

Covers the Stage-3A auth path: the worker runtime authenticates as the
``agentos-runtime`` service principal and reads a bound session's
storage_state via POST /runtime/sessions/{key}/storage-state.

Bypass scenarios under test:
  - human token → 403 (cannot reach a service-only endpoint)
  - service token + worker bound to session → 200, returns storage_state
  - service token + worker NOT bound → 403 (binding is the authority)
  - service token carrying a worker_id claim that mismatches the body → 403
    (a per-worker-scoped token cannot widen to an arbitrary worker)
  - revoked session → 403
"""
from __future__ import annotations

import json
import os
import time
from unittest.mock import patch

import pytest


def _service_token(worker_id: str | None = None, *, with_azp: bool = True,
                   chain: str | None = "fptshop") -> str:
    """Mint an HS256 dev token that the API classifies as a service principal.

    _principal_kind() classifies service when worker_id claim present OR
    azp startswith 'agentos-runtime'. We mirror a per-chain Keycloak
    client-credentials token (Stage 3I): azp = agentos-runtime-<chain> and a
    hardcoded `chain` claim. ``chain=None`` mints a legacy chain-less token.
    """
    import jwt as pyjwt
    from services.api.config import JWT_DEV_SECRET, KEYCLOAK_AUDIENCE
    now = int(time.time())
    claims = {
        "iss": "agentos-dev",
        "aud": KEYCLOAK_AUDIENCE,
        "sub": "service-account-agentos-runtime",
        "iat": now,
        "exp": now + 3600,
    }
    if with_azp:
        claims["azp"] = f"agentos-runtime-{chain}" if chain else "agentos-runtime"
    if chain is not None:
        claims["chain"] = chain
    if worker_id is not None:
        claims["worker_id"] = worker_id
    return pyjwt.encode(claims, JWT_DEV_SECRET, algorithm="HS256")


@pytest.fixture
def env(pg_store):
    """PG fidelity lane: rebind the API app singleton to ``pg_store`` (real PgStore
    on an isolated cloned cluster-PG DB). Session storage is the in-memory
    ``TestSessionVault`` (conftest monkeypatch); the DB backs app boot + audit."""
    e = {
        "AGENTOS_DB_URL": pg_store.dsn,
        "AGENTOS_DEV_AUTH": "1",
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


#: Owner of every seeded session below. BYOT O-5: a SERVICE read must name the
#: person it acts for, and it must be this owner — so each test declares it and
#: therefore exercises ITS OWN rule (binding / claim / tenant / revoked) instead
#: of being refused by the ownership gate first.
_OWNER = "finance.lead"


def _seed_session(rs, *, key: str, owner: str, worker_id: str | None,
                  state: dict | None = None, tenant: str = "fptshop") -> None:
    vault = rs._get_vault()
    blob = json.dumps(state or {"cookies": [{"name": "sid", "value": "x"}], "origins": []}).encode()
    vault.put(key, blob, actor=owner, source_system="report_frt", tenant_id=tenant)
    if worker_id:
        vault.bind_worker(key, worker_id, bound_by=owner)


def test_human_token_rejected(env):
    c = env["client"]
    _seed_session(env["rs"], key="sess_h", owner="finance.lead", worker_id="worker_x")
    r = c.post("/runtime/sessions/sess_h/storage-state",
               json={"worker_id": "worker_x"},
               headers={"Authorization": f"Bearer {env['human_token']}"})
    assert r.status_code == 403
    assert "service principal" in r.json().get("detail", "")


def test_service_bound_worker_ok(env):
    c = env["client"]
    _seed_session(env["rs"], key="sess_ok", owner="finance.lead", worker_id="worker_a")
    tok = _service_token()  # azp-only service token (no per-worker claim)
    r = c.post("/runtime/sessions/sess_ok/storage-state",
               json={"worker_id": "worker_a", "on_behalf_of": _OWNER},
               headers={"Authorization": f"Bearer {tok}"})
    assert r.status_code == 200, r.text
    body = r.json()
    assert "storage_state" in body
    assert isinstance(body["storage_state"]["cookies"], list)
    assert isinstance(body["storage_state"]["origins"], list)


def test_service_wrong_worker_forbidden(env):
    c = env["client"]
    _seed_session(env["rs"], key="sess_wa", owner="finance.lead", worker_id="worker_a")
    tok = _service_token()
    r = c.post("/runtime/sessions/sess_wa/storage-state",
               json={"worker_id": "worker_b", "on_behalf_of": _OWNER},  # not bound
               headers={"Authorization": f"Bearer {tok}"})
    assert r.status_code == 403
    assert r.json()["detail"]["error"] == "SESSION_FORBIDDEN"


def test_service_token_claim_must_match_body(env):
    """A token scoped to worker_a cannot read worker_b's session even if worker_b
    is bound — the body cannot widen a per-worker-claimed token."""
    c = env["client"]
    _seed_session(env["rs"], key="sess_claim", owner="finance.lead", worker_id="worker_b")
    tok = _service_token(worker_id="worker_a")  # token says worker_a
    r = c.post("/runtime/sessions/sess_claim/storage-state",
               json={"worker_id": "worker_b", "on_behalf_of": _OWNER},  # body tries to widen
               headers={"Authorization": f"Bearer {tok}"})
    assert r.status_code == 403
    assert r.json()["detail"]["error"] == "SESSION_FORBIDDEN"


def test_service_token_claim_match_ok(env):
    c = env["client"]
    _seed_session(env["rs"], key="sess_match", owner="finance.lead", worker_id="worker_a")
    tok = _service_token(worker_id="worker_a")
    r = c.post("/runtime/sessions/sess_match/storage-state",
               json={"worker_id": "worker_a", "on_behalf_of": _OWNER},
               headers={"Authorization": f"Bearer {tok}"})
    assert r.status_code == 200, r.text


def test_service_revoked_session_forbidden(env):
    c = env["client"]
    _seed_session(env["rs"], key="sess_rev", owner="finance.lead", worker_id="worker_a")
    env["rs"]._get_vault().revoke("sess_rev", actor="finance.lead", tenant_id="fptshop")
    tok = _service_token()
    r = c.post("/runtime/sessions/sess_rev/storage-state",
               json={"worker_id": "worker_a", "on_behalf_of": _OWNER},
               headers={"Authorization": f"Bearer {tok}"})
    assert r.status_code == 403
    assert r.json()["detail"]["error"] == "SESSION_FORBIDDEN"


def test_service_missing_session_404(env):
    c = env["client"]
    tok = _service_token(worker_id="worker_a")
    r = c.post("/runtime/sessions/sess_nope/storage-state",
               json={"worker_id": "worker_a", "on_behalf_of": _OWNER},
               headers={"Authorization": f"Bearer {tok}"})
    # Non-existent session → vault.get returns None → endpoint maps to 404.
    assert r.status_code == 404
    assert r.json()["detail"]["error"] == "SESSION_NOT_FOUND"


# ── Stage 3I: tenant scoping on the service read ─────────────────────────────

def test_service_token_without_chain_forbidden(env):
    """A chain-less runtime token (legacy agentos-runtime) must be rejected — the
    global fetch worker could otherwise read any tenant's bound session."""
    c = env["client"]
    _seed_session(env["rs"], key="sess_nc", owner="finance.lead", worker_id="worker_a", tenant="fptshop")
    tok = _service_token(chain=None)  # azp=agentos-runtime, no chain claim
    r = c.post("/runtime/sessions/sess_nc/storage-state",
               json={"worker_id": "worker_a", "on_behalf_of": _OWNER},
               headers={"Authorization": f"Bearer {tok}"})
    assert r.status_code == 403
    assert r.json()["detail"]["error"] == "SESSION_FORBIDDEN"


def test_service_cross_tenant_forbidden(env):
    """The P1 fix: a long_chau runtime token cannot read an fptshop session even
    though the SAME global fetch worker is bound to it."""
    c = env["client"]
    _seed_session(env["rs"], key="sess_ft", owner="finance.lead", worker_id="automation_cqt_browser", tenant="fptshop")
    tok = _service_token(chain="long_chau")  # different chain
    r = c.post("/runtime/sessions/sess_ft/storage-state",
               json={"worker_id": "automation_cqt_browser", "on_behalf_of": _OWNER},
               headers={"Authorization": f"Bearer {tok}"})
    assert r.status_code == 403
    assert r.json()["detail"]["error"] == "SESSION_FORBIDDEN"


def test_service_same_tenant_ok(env):
    """Same-chain runtime token reads its own tenant's bound session."""
    c = env["client"]
    _seed_session(env["rs"], key="sess_st", owner="finance.lead", worker_id="automation_cqt_browser", tenant="fptshop")
    tok = _service_token(chain="fptshop")
    r = c.post("/runtime/sessions/sess_st/storage-state",
               json={"worker_id": "automation_cqt_browser", "on_behalf_of": _OWNER},
               headers={"Authorization": f"Bearer {tok}"})
    assert r.status_code == 200, r.text
