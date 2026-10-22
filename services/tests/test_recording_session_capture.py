"""Recording teach auto-captures the login session (the teaching-loop root cause).

A taught browser recording used to be born ``session_ref=NULL`` because
``recording_start`` never persisted the login session the user establishes DURING
teaching — so its test-run replayed UN-authenticated, died at the first post-login
selector, never earned a green ``test_result``, and the Mode-B fetch was forever
"Mô phỏng". Fix (``routes_recording.recording_start``): wire an ``on_captured``
callback that, on ``success_pattern`` match, persists the captured state to the vault
+ binds it to the worker + stamps ``session_ref`` on the active recording (so
``recording_stop`` writes a real ref). Generic — works for ANY ``fetch`` worker.

The conftest harness is PG-only (a live ``postgresql://`` DSN via
``AGENTOPS_TEST_PG_URL``); without it the ``pg_store`` fixture skips.
"""
from __future__ import annotations

import importlib
import json
import os
from unittest.mock import patch

import pytest


@pytest.fixture
def client(pg_store):
    """Boot the API against a real cloned-cluster PostgreSQL DB + in-memory vault.
    Resets the vault singleton + the in-process active-recordings map per test."""
    env = {
        "AGENTOS_DB_URL": pg_store.dsn,
        "AGENTOS_DEV_AUTH": "1",
        "AGENTOPS_VAULT_KEY": "",
        "LLM_MOCK": "1",
    }
    with patch.dict(os.environ, env, clear=False):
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
        c = TestClient(app_mod.app, raise_server_exceptions=False)
        resp = c.post("/auth/login", json={"username": "finance.lead", "password": "demo"})
        token = resp.json().get("access_token", "")
        yield {
            "client": c,
            "headers": {"Authorization": f"Bearer {token}"},
            "user": "finance.lead",
            "routes": routes_recording,
        }
    importlib.reload(__import__("services.api.app", fromlist=["app"]))


def _seed_worker(routes, worker_id: str) -> None:
    store = routes._get_store()
    with store._conn() as con:
        store._exec(
            con,
            "INSERT INTO workers (worker_id, status, config_json, tenant_id) "
            "VALUES (%s,'active','{}', 'frt') ON CONFLICT (worker_id) DO NOTHING",
            (worker_id,),
        )


class TestOnCapturedPersistsSession:
    """The on_captured callback wired by recording_start must persist the captured login
    state to the vault, bind it to the worker, and stamp session_ref on the active recording
    — so recording_stop writes a real session_ref."""

    @pytest.mark.asyncio
    async def test_on_captured_persists_binds_and_stamps_session_ref(self, client):
        routes = client["routes"]
        worker_id = "an_fetch_a1"
        _seed_worker(routes, worker_id)

        captured_cb: dict = {}

        class _FakeSession:
            """Stands in for BrowserSession: records the on_captured kwarg, no browser.
            ``_page`` is read by recording_start to build the BrowserRecorder."""
            def __init__(self, session_id, on_captured=None):
                self.session_id = session_id
                self._page = object()
                captured_cb["fn"] = on_captured
                captured_cb["session_id"] = session_id

            async def start(self, *a, **k):
                return None

            async def close(self):
                return None

        class _FakeRecorder:
            def __init__(self, *a, **k):
                pass

            async def start(self):
                return None

        # Pool is OFF in this unit (no _live admission), so the in-process path runs.
        with patch("services.runtime.browser_session.BrowserSession", _FakeSession), \
             patch("services.runtime.recording_engine.BrowserRecorder", _FakeRecorder), \
             patch("services.runtime.browser_pool_client.pool_endpoint", return_value=None):
            resp = client["client"].post(
                f"/skills/{worker_id}/recordings/start",
                json={"target_url": "https://portal.example.test/login",
                      "success_pattern": "dashboard"},
                headers=client["headers"],
            )
        assert resp.status_code == 200, resp.text
        recording_id = resp.json()["recording_id"]
        session_id = captured_cb["session_id"]

        on_captured = captured_cb["fn"]
        assert on_captured is not None, "live-login recording must wire an on_captured callback"

        # A fake captured Playwright state (cookies + a JWT) as success_pattern would yield.
        fake_state = {"cookies": [{"name": "SESS", "value": "abc", "domain": "x", "path": "/"}],
                      "origins": [], "jwt": "h.e.s"}
        await on_captured(fake_state)

        # 1) The session blob is now in the vault, readable by THIS owner+tenant.
        vault = routes._get_vault()
        blob = vault.get(session_id, actor=client["user"], roles=["finance.tax_lead"],
                         task_id=recording_id, tenant_id="fptshop", is_admin=False)
        assert blob, "captured login session must be persisted to the vault"
        assert json.loads(blob.decode())["cookies"][0]["name"] == "SESS"

        # 2) The session is bound to the worker (so runtime/replay can read it).
        assert worker_id in vault.bound_workers(session_id)

        # 3) The active recording carries the captured session_ref → recording_stop
        #    will write a real session_ref (not NULL).
        rec = routes._active_recordings.get(recording_id)
        assert rec is not None and rec.get("session_ref") == session_id, rec

    @pytest.mark.asyncio
    async def test_explicit_session_ref_skips_autocapture_wiring(self, client):
        """When the caller reuses an explicit session_ref, recording_start must NOT wire
        an auto-capture callback (the session is used as-is, no re-capture)."""
        routes = client["routes"]
        worker_id = "an_fetch_a2"
        _seed_worker(routes, worker_id)
        # Seed + bind an existing captured session so the session_ref read path is happy.
        vault = routes._get_vault()
        vault.put("sess_existing_a2", json.dumps({"cookies": [], "origins": []}).encode(),
                  actor=client["user"], tenant_id="fptshop")

        captured_cb: dict = {}

        class _FakeSession:
            def __init__(self, session_id, on_captured=None):
                self._page = object()
                captured_cb["fn"] = on_captured

            async def start(self, *a, **k):
                return None

            async def close(self):
                return None

        class _FakeRecorder:
            def __init__(self, *a, **k):
                pass

            async def start(self):
                return None

        with patch("services.runtime.browser_session.BrowserSession", _FakeSession), \
             patch("services.runtime.recording_engine.BrowserRecorder", _FakeRecorder), \
             patch("services.runtime.browser_pool_client.pool_endpoint", return_value=None):
            resp = client["client"].post(
                f"/skills/{worker_id}/recordings/start",
                json={"target_url": "https://portal.example.test/login",
                      "success_pattern": "dashboard",
                      "session_ref": "sess_existing_a2"},
                headers=client["headers"],
            )
        assert resp.status_code == 200, resp.text
        assert captured_cb["fn"] is None, "explicit session_ref must not wire auto-capture"
