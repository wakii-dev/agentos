"""Phase 0 — browser-recording concurrency cap.

Recording capture runs IN-PROCESS on the single API event loop (the live CDP
screencast + input injection). Two concurrent recordings contend on that one loop
and freeze each other. Until per-session pod isolation (Phase 1) lands, a recording
start over ``settings.max_concurrent_recordings`` must get a clean 429
(RECORDING_BUSY) BEFORE any browser is launched — never degrade in-flight sessions.
"""
from __future__ import annotations

import os
from unittest.mock import patch

import pytest


@pytest.fixture
def client(pg_store):
    # PG lane: boot the API against a real cloned-cluster PostgreSQL DB and rebind
    # the app store singleton to the fixture's PgStore (same isolated clone DB).
    env = {
        "AGENTOPS_DB_URL": pg_store.dsn,
        "AGENTOPS_DEV_AUTH": "1",
        "AGENTOPS_VAULT_KEY": "",
        "LLM_MOCK": "1",
    }
    with patch.dict(os.environ, env, clear=False):
        import importlib
        import services.runtime.session_vault as vault_mod
        from services.tests.conftest import TestSessionVault
        vault_mod.SessionVault = TestSessionVault
        import services.api.app as app_mod
        importlib.reload(app_mod)
        app_mod._store = pg_store
        from fastapi.testclient import TestClient
        from services.api import routes_recording
        routes_recording._vault_instance = None
        routes_recording._active_recordings.clear()
        c = TestClient(app_mod.app)
        resp = c.post("/auth/login", json={"username": "finance.lead", "password": "demo"})
        token = resp.json().get("access_token", "")
        yield {
            "client": c,
            "headers": {"Authorization": f"Bearer {token}"},
            "routes": routes_recording,
        }
    # Teardown: restore the app store singleton to the conftest default so the
    # dropped clone DB can't bleed into a later test that boots the app.
    import importlib
    import services.api.app as app_mod
    importlib.reload(app_mod)


def test_recording_start_over_cap_returns_429(client, monkeypatch):
    routes = client["routes"]
    from services.api.config import settings
    monkeypatch.setattr(settings, "max_concurrent_recordings", 1, raising=False)
    # One recording already in flight → at the cap. The 429 guard runs before any
    # browser launch, so no real Chromium is needed for this assertion.
    routes._active_recordings["rec_inflight"] = {
        "session": object(), "recorder": object(),
        "agent_id": "an_a", "tenant_id": "fptshop", "session_ref": None,
    }
    resp = client["client"].post(
        "/v1/agents/an_b/recordings/start",
        headers=client["headers"],
        json={"target_url": "https://portal.example.com"},
    )
    assert resp.status_code == 429, resp.text
    assert resp.json()["detail"]["error"] == "RECORDING_BUSY"
    # The capped request must NOT have created a second recording entry.
    assert list(routes._active_recordings) == ["rec_inflight"]
