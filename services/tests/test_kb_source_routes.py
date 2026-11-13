"""T-15/T-16 (spec kb-policy-chatbot R-19): the ``/kb/sources`` admin API.

Runs against the per-test PostgreSQL clone (the autouse PG isolation fixture
rebinds ``app._store``), so routes and assertions share one real DB.

Covered: deny-by-default on EVERY route, the JSON-Schema gate returning per-field
Vietnamese messages, the credential contract (a vault ref — never a secret — in
``config``, cross-tenant refs refused, the secret value never echoed), scope
validation against ``kb_scope``, tenant isolation, "sync now" (dispatch, the
one-run-in-flight 409, paused/archived 409, Temporal-unavailable 503) and the run
journal the admin screen renders.

Spec kb-doc-faq-lifecycle v2 R-35 / D-21 turned source sync OFF for every tenant: every
write route answers 409 ``SOURCE_SYNC_DISABLED`` first (pinned in
``test_kb_lifecycle_v2_rules``). The connector code is KEPT for the day it is turned back
on (code change + ADR), so this suite keeps proving it works behind that one switch —
the autouse fixture below lifts the refusal for these tests only.
"""
from __future__ import annotations

import json

import pytest
from fastapi.testclient import TestClient

from services.api._kb_db import kb_connection
from services.api.app import app
from services.api.auth import make_dev_token

#: finance.lead → authoring group ⇒ kb.admin.
ADMIN = "finance.lead"
#: finance.approver → kb.read only ⇒ 403 on every route here.
READER = "finance.approver"
TENANT = "fptshop"

BASE_CONFIG = {
    "base_url": "https://qms.example.com/api",
    "list": {"path": "/documents", "items_path": "data.items"},
    "pagination": {"kind": "page", "page_param": "page", "page_size": 50},
    "updated_since": {"param": "updatedSince", "format": "iso8601"},
    "mapping": {"external_id": "id", "title": "name", "content": "body"},
    "defaults": {"scope_ids": [1], "audience": [{"kind": "all"}]},
}


@pytest.fixture(autouse=True)
def _kept_connector_code(monkeypatch):
    """R-35: lift the 409 so the KEPT connector code stays tested (see module doc)."""
    from services.api import routes_kb_sources

    monkeypatch.setattr(routes_kb_sources, "refuse_source_write", lambda: None)


@pytest.fixture()
def client():
    return TestClient(app, raise_server_exceptions=False)


def _hdr(username: str) -> dict:
    return {"Authorization": f"Bearer {make_dev_token(username)}"}


def _seed_scope(label: str = "FPTShop", business_unit=None) -> int:
    with kb_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "INSERT INTO kb_scope (tenant_id, business_unit, label) VALUES (%s, %s, %s) "
                "ON CONFLICT (coalesce(tenant_id, ''), coalesce(business_unit, '')) "
                "DO UPDATE SET label = EXCLUDED.label RETURNING id",
                (TENANT, business_unit, label))
            scope_id = int(cur.fetchone()["id"])
        conn.commit()
    return scope_id


def _config(scope_id: int, **over) -> dict:
    config = json.loads(json.dumps(BASE_CONFIG))
    config["defaults"]["scope_ids"] = [scope_id]
    config.update(over)
    return config


def _create(client, scope_id: int, name: str = "QMS", **over) -> dict:
    body = {"name": name, "kind": "connector", "config": _config(scope_id)}
    body.update(over)
    response = client.post("/kb/sources", json=body, headers=_hdr(ADMIN))
    assert response.status_code == 200, response.text
    return response.json()


@pytest.fixture(autouse=True)
def _no_temporal(monkeypatch):
    """Default: a fake Temporal client that records started workflows."""
    started: list[dict] = []

    class _Client:
        async def start_workflow(self, name, payload, *, id, task_queue, **kw):
            started.append({"name": name, "payload": payload, "id": id,
                            "task_queue": task_queue})

    import services.api.routes_kb_sources as routes

    async def _client():
        return _Client()

    monkeypatch.setattr(routes, "_temporal_client", _client)
    return started


# ── authz: deny by default ───────────────────────────────────────────────────


@pytest.mark.parametrize("method,path", [
    ("get", "/kb/sources"),
    ("post", "/kb/sources"),
    ("get", "/kb/sources/1"),
    ("patch", "/kb/sources/1"),
    ("put", "/kb/sources/1/credential"),
    ("post", "/kb/sources/1/sync"),
    ("get", "/kb/sources/1/runs"),
])
def test_reader_is_denied_on_every_route(client, method, path):
    call = getattr(client, method)
    response = (call(path, json={}, headers=_hdr(READER))
                if method in ("post", "patch", "put")
                else call(path, headers=_hdr(READER)))
    assert response.status_code == 403, response.text


@pytest.mark.parametrize("method,path", [
    ("get", "/kb/sources"), ("post", "/kb/sources"), ("post", "/kb/sources/1/sync"),
])
def test_anonymous_is_denied(client, method, path):
    call = getattr(client, method)
    response = call(path, json={}) if method == "post" else call(path)
    assert response.status_code in (401, 403)


# ── CRUD ─────────────────────────────────────────────────────────────────────


def test_create_and_list(client):
    scope_id = _seed_scope()
    created = _create(client, scope_id)

    assert created["kind"] == "connector" and created["status"] == "active"
    assert created["config"]["base_url"] == BASE_CONFIG["base_url"]

    listed = client.get("/kb/sources", headers=_hdr(ADMIN))
    assert listed.status_code == 200
    body = listed.json()
    assert [s["name"] for s in body["sources"]] == ["QMS"]
    # The screen needs the last report to render; there is none yet.
    assert body["sources"][0]["last_run"] is None
    assert body["trusted_hosts_source"] in ("env", "default")


def test_duplicate_name_is_422(client):
    scope_id = _seed_scope()
    _create(client, scope_id)
    again = client.post("/kb/sources",
                        json={"name": "QMS", "kind": "connector",
                              "config": _config(scope_id)},
                        headers=_hdr(ADMIN))
    assert again.status_code == 422


def test_get_detail_and_404(client):
    scope_id = _seed_scope()
    created = _create(client, scope_id)
    assert client.get(f"/kb/sources/{created['id']}",
                      headers=_hdr(ADMIN)).status_code == 200
    missing = client.get("/kb/sources/999999", headers=_hdr(ADMIN))
    assert missing.status_code == 404
    assert missing.json()["detail"]["error"] == "SOURCE_NOT_FOUND"


def test_patch_config_status_and_cursor(client):
    scope_id = _seed_scope()
    created = _create(client, scope_id)
    with kb_connection() as conn:
        with conn.cursor() as cur:
            cur.execute("UPDATE kb_source SET sync_cursor = 'WATERMARK' WHERE id = %s",
                        (created["id"],))
        conn.commit()

    config = _config(scope_id)
    config["list"]["path"] = "/v2/documents"
    patched = client.patch(f"/kb/sources/{created['id']}",
                           json={"config": config, "status": "paused",
                                 "reset_cursor": True, "schedule": "0 2 * * *"},
                           headers=_hdr(ADMIN))
    assert patched.status_code == 200, patched.text
    row = patched.json()
    assert row["config"]["list"]["path"] == "/v2/documents"
    assert row["status"] == "paused" and row["schedule"] == "0 2 * * *"
    assert row["sync_cursor"] is None


def test_patch_rejects_unknown_status(client):
    scope_id = _seed_scope()
    created = _create(client, scope_id)
    response = client.patch(f"/kb/sources/{created['id']}",
                            json={"status": "deleted"}, headers=_hdr(ADMIN))
    assert response.status_code == 422


# ── config validation ───────────────────────────────────────────────────────


@pytest.mark.parametrize("mutate,field", [
    (lambda c: c.pop("base_url"), "base_url"),
    (lambda c: c.update(list={}), "list.path"),
    (lambda c: c.update(mapping={"title": "name"}), "mapping.external_id"),
    (lambda c: c["defaults"].update(scope_ids=[]), "defaults.scope_ids"),
    (lambda c: c.update(auth={"kind": "bearer"}), "auth.credential_ref"),
])
def test_invalid_config_is_422_with_field_message(client, mutate, field):
    scope_id = _seed_scope()
    config = _config(scope_id)
    mutate(config)
    response = client.post("/kb/sources",
                           json={"name": "Bad", "kind": "connector", "config": config},
                           headers=_hdr(ADMIN))
    assert response.status_code == 422, response.text
    detail = response.json()["detail"]
    assert detail["error"] == "VALIDATION_ERROR"
    assert field in detail["fields"]
    assert detail["fields"][field]  # a human-readable Vietnamese hint


def test_unknown_scope_is_rejected(client):
    _seed_scope()
    config = _config(987654)
    response = client.post("/kb/sources",
                           json={"name": "Bad scope", "kind": "connector",
                                 "config": config},
                           headers=_hdr(ADMIN))
    assert response.status_code == 422
    assert "scope_ids" in response.json()["detail"]["fields"]


def test_cross_tenant_credential_ref_is_rejected(client):
    scope_id = _seed_scope()
    config = _config(scope_id)
    config["auth"] = {"kind": "bearer",
                      "credential_ref": "api_cred:longchau:kb_source.1:token"}
    response = client.post("/kb/sources",
                           json={"name": "Foreign", "kind": "connector",
                                 "config": config},
                           headers=_hdr(ADMIN))
    assert response.status_code == 422
    assert "auth.credential_ref" in response.json()["detail"]["fields"]


def test_own_tenant_credential_ref_is_accepted_and_echoed(client):
    scope_id = _seed_scope()
    ref = f"api_cred:{TENANT}:kb_source.1:token"
    config = _config(scope_id)
    config["auth"] = {"kind": "bearer", "credential_ref": ref}
    created = _create(client, scope_id, name="With auth", config=config)

    # Stored in its own column, re-merged into the config the API returns.
    assert created["credential_ref"] == ref
    assert created["config"]["auth"]["credential_ref"] == ref
    with kb_connection() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT config, credential_ref FROM kb_source WHERE id = %s",
                        (created["id"],))
            row = cur.fetchone()
    assert "credential_ref" not in (row["config"].get("auth") or {})
    assert row["credential_ref"] == ref


# ── credential provisioning ─────────────────────────────────────────────────


def test_credential_is_stored_in_the_vault_and_never_echoed(client, monkeypatch):
    scope_id = _seed_scope()
    created = _create(client, scope_id)
    puts: list[dict] = []

    class _Vault:
        def put(self, key, value, **kw):
            puts.append({"key": key, "value": value, **kw})

        def bind_worker(self, key, worker_id, **kw):
            puts.append({"bind": key, "worker_id": worker_id})

    import services.runtime.session_vault as sv

    monkeypatch.setattr(sv, "SessionVault", lambda *a, **kw: _Vault())
    response = client.put(f"/kb/sources/{created['id']}/credential",
                          json={"auth_kind": "bearer", "secret": "top-secret-value"},
                          headers=_hdr(ADMIN))
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["credential_ref"] == (
        f"api_cred:{TENANT}:kb_source.{created['id']}:token")
    assert "top-secret-value" not in response.text
    assert puts[0]["value"] == b"top-secret-value"
    assert puts[0]["tenant_id"] == TENANT
    # Bound to the sync service principal so only the sync path may read it.
    assert puts[1]["worker_id"] == "kb-source-sync"

    # The ref is now on the source and surfaces inside config.auth.
    detail = client.get(f"/kb/sources/{created['id']}", headers=_hdr(ADMIN)).json()
    assert detail["config"]["auth"]["credential_ref"] == body["credential_ref"]


def test_credential_rejects_an_auth_kind_without_a_secret(client, monkeypatch):
    scope_id = _seed_scope()
    created = _create(client, scope_id)
    import services.runtime.session_vault as sv

    monkeypatch.setattr(sv, "SessionVault", lambda *a, **kw: object())
    response = client.put(f"/kb/sources/{created['id']}/credential",
                          json={"auth_kind": "none", "secret": "x"},
                          headers=_hdr(ADMIN))
    assert response.status_code == 422


def test_credential_404_for_unknown_source(client):
    response = client.put("/kb/sources/999999/credential",
                          json={"auth_kind": "bearer", "secret": "x"},
                          headers=_hdr(ADMIN))
    assert response.status_code == 404


# ── sync now ────────────────────────────────────────────────────────────────


def test_sync_now_opens_a_run_and_starts_the_workflow(client, _no_temporal):
    scope_id = _seed_scope()
    created = _create(client, scope_id)

    response = client.post(f"/kb/sources/{created['id']}/sync", headers=_hdr(ADMIN))
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["status"] == "running" and body["run_id"] > 0
    assert body["workflow_id"] == f"kb-sync-{created['id']}-{body['run_id']}"

    assert len(_no_temporal) == 1
    started = _no_temporal[0]
    assert started["name"] == "KbSyncSourceWorkflow"
    assert started["payload"] == {"tenant_id": TENANT, "source_id": created["id"],
                                  "run_id": body["run_id"]}
    assert started["id"] == body["workflow_id"]

    runs = client.get(f"/kb/sources/{created['id']}/runs", headers=_hdr(ADMIN)).json()
    assert len(runs["runs"]) == 1
    assert runs["runs"][0]["status"] == "running"
    assert runs["runs"][0]["workflow_id"] == body["workflow_id"]
    assert runs["runs"][0]["started_by"] == ADMIN


def test_second_sync_while_running_is_409(client):
    scope_id = _seed_scope()
    created = _create(client, scope_id)
    assert client.post(f"/kb/sources/{created['id']}/sync",
                       headers=_hdr(ADMIN)).status_code == 200
    second = client.post(f"/kb/sources/{created['id']}/sync", headers=_hdr(ADMIN))
    assert second.status_code == 409
    assert second.json()["detail"]["error"] == "SYNC_IN_PROGRESS"


def test_sync_requires_an_active_source(client):
    scope_id = _seed_scope()
    created = _create(client, scope_id)
    client.patch(f"/kb/sources/{created['id']}", json={"status": "paused"},
                 headers=_hdr(ADMIN))
    response = client.post(f"/kb/sources/{created['id']}/sync", headers=_hdr(ADMIN))
    assert response.status_code == 409
    assert response.json()["detail"]["error"] == "SOURCE_NOT_ACTIVE"


def test_sync_without_temporal_is_503_and_closes_the_run(client, monkeypatch,
                                                         _no_temporal):
    scope_id = _seed_scope()
    created = _create(client, scope_id)
    import services.api.routes_kb_sources as routes

    working = routes._temporal_client  # the fixture's fake client

    async def _none():
        return None

    monkeypatch.setattr(routes, "_temporal_client", _none)
    response = client.post(f"/kb/sources/{created['id']}/sync", headers=_hdr(ADMIN))
    assert response.status_code == 503
    assert response.json()["detail"]["error"] == "TEMPORAL_UNAVAILABLE"

    # The run row must not stay in flight, or every future sync would be refused
    # by the one-run-per-source index even after Temporal came back.
    runs = client.get(f"/kb/sources/{created['id']}/runs", headers=_hdr(ADMIN)).json()
    assert runs["runs"][0]["status"] == "failed"
    assert runs["runs"][0]["error_code"] == "TEMPORAL_UNAVAILABLE"
    monkeypatch.setattr(routes, "_temporal_client", working)
    assert client.post(f"/kb/sources/{created['id']}/sync",
                       headers=_hdr(ADMIN)).status_code == 200


def test_sync_dispatch_failure_is_502_and_closes_the_run(client, monkeypatch):
    scope_id = _seed_scope()
    created = _create(client, scope_id)
    import services.api.routes_kb_sources as routes

    class _Broken:
        async def start_workflow(self, *a, **kw):
            raise RuntimeError("temporal refused")

    async def _client():
        return _Broken()

    monkeypatch.setattr(routes, "_temporal_client", _client)
    response = client.post(f"/kb/sources/{created['id']}/sync", headers=_hdr(ADMIN))
    assert response.status_code == 502
    assert response.json()["detail"]["error"] == "SYNC_DISPATCH_FAILED"
    runs = client.get(f"/kb/sources/{created['id']}/runs", headers=_hdr(ADMIN)).json()
    assert runs["runs"][0]["status"] == "failed"
    assert runs["runs"][0]["error_code"] == "DISPATCH_FAILED"


def test_runs_404_for_unknown_source(client):
    assert client.get("/kb/sources/999999/runs",
                      headers=_hdr(ADMIN)).status_code == 404


# ── tenant isolation ────────────────────────────────────────────────────────


def test_another_tenants_source_is_invisible(client):
    scope_id = _seed_scope()
    created = _create(client, scope_id)
    with kb_connection() as conn:
        with conn.cursor() as cur:
            cur.execute("UPDATE kb_source SET tenant_id = 'longchau' WHERE id = %s",
                        (created["id"],))
        conn.commit()

    assert client.get(f"/kb/sources/{created['id']}",
                      headers=_hdr(ADMIN)).status_code == 404
    assert client.get("/kb/sources", headers=_hdr(ADMIN)).json()["sources"] == []
    assert client.post(f"/kb/sources/{created['id']}/sync",
                       headers=_hdr(ADMIN)).status_code == 404


def test_archived_sources_are_hidden_unless_asked(client):
    scope_id = _seed_scope()
    created = _create(client, scope_id)
    client.patch(f"/kb/sources/{created['id']}", json={"status": "archived"},
                 headers=_hdr(ADMIN))

    assert client.get("/kb/sources", headers=_hdr(ADMIN)).json()["sources"] == []
    with_archived = client.get("/kb/sources?include_archived=true",
                               headers=_hdr(ADMIN)).json()
    assert [s["status"] for s in with_archived["sources"]] == ["archived"]
