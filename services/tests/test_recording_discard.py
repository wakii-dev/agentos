"""Stage 3F: discarding a recording unbinds its session (R-02 bind-on-capture
must be matched by unbind-on-discard so a thrown-away draft never leaves the
worker able to read a login session)."""
from __future__ import annotations

import os
from unittest.mock import patch

import pytest


@pytest.fixture
def client(pg_store):
    # PG lane: boot the API against a real cloned-cluster PostgreSQL DB and rebind
    # the app store singleton to the fixture's PgStore (same isolated clone DB).
    env = {
        "AGENTOS_DB_URL": pg_store.dsn,
        "AGENTOS_DEV_AUTH": "1",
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
        # Fresh vault singleton + empty active-recording map per test so neither
        # bindings nor in-flight recordings bleed across tests.
        routes_recording._vault_instance = None
        routes_recording._active_recordings.clear()
        c = TestClient(app_mod.app)
        resp = c.post("/auth/login", json={"username": "finance.lead", "password": "demo"})
        token = resp.json().get("access_token", "")
        yield {
            "client": c,
            "headers": {"Authorization": f"Bearer {token}"},
            "user": "finance.lead",
            "routes": routes_recording,
        }
    # Teardown: restore the app store singleton to the conftest default so the
    # dropped clone DB can't bleed into a later test that boots the app.
    import importlib
    import services.api.app as app_mod
    importlib.reload(app_mod)


def _insert_recording(routes, *, rec_id, worker_id, tenant, version, session_ref):
    store = routes._get_store()
    with store._conn() as con:
        # Seed the FK parent FIRST: skill_recordings.worker_id REFERENCES
        # workers(worker_id). SQLite did not enforce this FK; real PostgreSQL does,
        # so the worker row must exist before the recording row is inserted.
        # Leave display_name='' (the default): the uq_workers_display_name_ci unique
        # index is partial (WHERE display_name != ''), so an empty name is exempt —
        # avoids colliding with a canonical-roster worker the app boot already seeded.
        store._exec(
            con,
            "INSERT INTO workers (worker_id, status, tenant_id) VALUES (%s, 'active', 'frt') ON CONFLICT (worker_id) DO NOTHING",
            (worker_id,),
        )
        # v3: skill_recordings.skill_id → skills(id); seed the FK parent.
        store._exec(
            con,
            "INSERT INTO skills (id, tenant_id, skill_type, name) "
            "VALUES (%s, %s, 'fetch', %s) ON CONFLICT (id) DO NOTHING",
            (worker_id, tenant, worker_id),
        )
        store._exec(
            con,
            "INSERT INTO skill_recordings (id, skill_id, tenant_id, version, recorded_steps, "
            "recorded_at, recorded_by, status, session_ref) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s)",
            (rec_id, worker_id, tenant, version, "[]", store._now(), "finance.lead", "draft", session_ref),
        )


def _recording_exists(routes, rec_id) -> bool:
    store = routes._get_store()
    with store._conn() as con:
        return store._fetchone(con, "SELECT 1 FROM skill_recordings WHERE id=%s", (rec_id,)) is not None


def test_discard_saved_recording_unbinds_when_last(client):
    routes = client["routes"]
    vault = routes._get_vault()
    vault.put("sess-1", b"{}", actor="finance.lead", tenant_id="fptshop")
    vault.bind_worker("sess-1", "an_truy")
    _insert_recording(routes, rec_id="rec1", worker_id="an_truy", tenant="fptshop",
                      version=1, session_ref="sess-1")

    resp = client["client"].post("/skills/an_truy/recordings/rec1/discard", headers=client["headers"])
    assert resp.status_code == 200, resp.text
    assert resp.json()["unbound"] is True
    assert vault.bound_workers("sess-1") == []
    assert not _recording_exists(routes, "rec1")


def test_discard_keeps_binding_when_another_recording_shares_session(client):
    routes = client["routes"]
    vault = routes._get_vault()
    vault.put("sess-2", b"{}", actor="finance.lead", tenant_id="fptshop")
    vault.bind_worker("sess-2", "an_lan")
    _insert_recording(routes, rec_id="rec2a", worker_id="an_lan", tenant="fptshop",
                      version=1, session_ref="sess-2")
    _insert_recording(routes, rec_id="rec2b", worker_id="an_lan", tenant="fptshop",
                      version=2, session_ref="sess-2")

    resp = client["client"].post("/skills/an_lan/recordings/rec2a/discard", headers=client["headers"])
    assert resp.status_code == 200, resp.text
    # rec2b still uses sess-2 → must NOT unbind.
    assert resp.json()["unbound"] is False
    assert vault.bound_workers("sess-2") == ["an_lan"]
    assert not _recording_exists(routes, "rec2a")
    assert _recording_exists(routes, "rec2b")


def test_discard_recording_without_session_ref_not_unbound(client):
    routes = client["routes"]
    _insert_recording(routes, rec_id="rec3", worker_id="an_thu", tenant="fptshop",
                      version=1, session_ref=None)
    resp = client["client"].post("/skills/an_thu/recordings/rec3/discard", headers=client["headers"])
    assert resp.status_code == 200, resp.text
    assert resp.json()["unbound"] is False
    assert not _recording_exists(routes, "rec3")


def test_discard_missing_recording_404(client):
    resp = client["client"].post("/skills/an_truy/recordings/nope/discard", headers=client["headers"])
    assert resp.status_code == 404


def test_discard_other_tenant_recording_404(client):
    routes = client["routes"]
    # A recording owned by a different tenant must be invisible to finance.lead.
    _insert_recording(routes, rec_id="rec4", worker_id="an_truy", tenant="someone.else",
                      version=1, session_ref="sess-x")
    resp = client["client"].post("/skills/an_truy/recordings/rec4/discard", headers=client["headers"])
    assert resp.status_code == 404
    assert _recording_exists(routes, "rec4")


class _StubRecorder:
    async def stop(self):
        return []


class _StubSession:
    async def close(self):
        return None


def _put_active(routes, *, rec_id, worker_id, tenant, session_ref):
    """Inject a fake in-flight recording into the active map (no real browser).

    Keys mirror the PRODUCER (``routes_recording`` start handler, which writes
    ``skill_id`` + ``route_key``): the discard route scopes on
    ``rec["route_key"] or rec["skill_id"]`` against the path id, so a double that
    only carried ``worker_id`` made every discard 404.
    """
    routes._active_recordings[rec_id] = {
        "session": _StubSession(), "recorder": _StubRecorder(),
        "skill_id": worker_id, "route_key": worker_id,
        "tenant_id": tenant, "session_ref": session_ref,
    }


def test_discard_active_recording_unbinds_when_last(client):
    routes = client["routes"]
    vault = routes._get_vault()
    vault.put("sess-a", b"{}", actor="finance.lead", tenant_id="fptshop")
    vault.bind_worker("sess-a", "an_quang")
    _put_active(routes, rec_id="recA", worker_id="an_quang", tenant="fptshop", session_ref="sess-a")

    resp = client["client"].post("/skills/an_quang/recordings/recA/discard", headers=client["headers"])
    assert resp.status_code == 200, resp.text
    assert resp.json()["unbound"] is True
    assert vault.bound_workers("sess-a") == []
    # Active recording torn down (no save).
    assert "recA" not in routes._active_recordings
    assert not _recording_exists(routes, "recA")


def test_discard_active_recording_wrong_worker_id_404(client):
    """An active recording started for worker A must NOT be discardable via a URL
    that names worker B — otherwise A's recording would be torn down and the
    (session, A) binding left dangling (the leak this route exists to prevent)."""
    routes = client["routes"]
    vault = routes._get_vault()
    vault.put("sess-b", b"{}", actor="finance.lead", tenant_id="fptshop")
    vault.bind_worker("sess-b", "an_quang")
    _put_active(routes, rec_id="recB", worker_id="an_quang", tenant="fptshop", session_ref="sess-b")

    resp = client["client"].post("/skills/an_other/recordings/recB/discard", headers=client["headers"])
    assert resp.status_code == 404
    # The real recording + its binding must survive the mismatched request.
    assert "recB" in routes._active_recordings
    assert vault.bound_workers("sess-b") == ["an_quang"]


def test_stop_wrong_worker_id_404_does_not_persist(client):
    """recording_stop must scope by the path worker_id too — stopping worker A's
    in-flight recording via a URL naming worker B must 404 (not persist the row
    under the wrong worker, nor tear down A's recording)."""
    routes = client["routes"]
    _put_active(routes, rec_id="recC", worker_id="an_quang", tenant="fptshop", session_ref="sess-c")

    resp = client["client"].post("/skills/an_other/recordings/recC/stop", headers=client["headers"])
    assert resp.status_code == 404
    assert "recC" in routes._active_recordings           # not torn down
    assert not _recording_exists(routes, "recC")          # nothing persisted
