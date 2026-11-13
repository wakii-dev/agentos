"""``POST /runs`` refuses a workflow whose owning digital worker is not assigned.

Spec v3-teach-byot O-3, the "kịch bản vượt quyền": before this gate the endpoint
checked only ``runs.trigger`` + tenant, so anybody who could run *something* in the
tenant could run *everything* in it.

Both levels are pinned on purpose:

* the HTTP door (``TestClient`` → real app → real PostgreSQL) — RED when the
  ``principal=p`` wiring leaves ``routes_runs.start_run``;
* the service gate (``_run_start_service.assert_may_run``) — RED when the
  ``may_run`` call leaves the resolver.

One of them alone would let the other regress silently: a gate with no caller, or a
caller with no gate.
"""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient
from pytest import MonkeyPatch

from services.api import _run_start_service as start_service
from services.runtime.migrations.worker_members import apply_postgres
from services.runtime.workers import membership_store as ms

TENANT = "fptshop"
#: Seed user of the dev-auth realm: chain=fptshop, finance.tax_lead + finance.operator.
ME = "finance.lead"


def _definition(wf_id: str) -> dict:
    return {"id": wf_id, "name": "Quy trình đối soát", "version": "1.0.0",
            "steps": [{"id": "a", "type": "noop", "title": "A"}],
            "nodes": [{"id": "a", "type": "fetch", "data": {"label": "A"}}],
            "edges": []}


def _seed(store, *, wf_id: str, worker_id: str | None,
          worker_visibility: str = "personal", wf_visibility: str = "personal",
          members: tuple[tuple[str, str, str], ...] = ()) -> None:
    """A worker + the workflow it owns + its assignments, on the real schema."""
    ts = store._now()
    with store._conn() as c:
        apply_postgres(c)
        if worker_id:
            store._exec(
                c, "INSERT INTO workers (worker_id, tenant_id, display_name, "
                   "visibility) VALUES (?, ?, ?, ?) ON CONFLICT DO NOTHING",
                (worker_id, TENANT, f"An {worker_id}", worker_visibility))
        store._exec(
            c, "INSERT INTO workflows (id, name, description, version, domain, "
               "owner_role, definition_json, status, created_by, created_at, "
               "updated_at, published_at, tenant_id, worker_id, visibility) "
               "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (wf_id, "Quy trình đối soát", "", "1.0.0", "", "finance.tax_lead",
             store._json(_definition(wf_id)), "published", ME, ts, ts, ts,
             TENANT, worker_id, wf_visibility))
    for kind, ref, role in members:
        ms.add_member(store, worker_id=str(worker_id), member_kind=kind,
                      member_ref=ref, role=role, granted_by="boss",
                      tenant_id=TENANT)


@pytest.fixture
def app_client(pg_store):
    """Fresh app on a real cloned PostgreSQL DB, dev-auth on, in-process executor."""
    with MonkeyPatch.context() as mp:
        mp.setenv("AGENTOS_DB_URL", pg_store.dsn)
        mp.setenv("AGENTOS_DEV_AUTH", "1")
        mp.delenv("AGENTOS_TEMPORAL_HOST", raising=False)
        mp.delenv("AGENTOS_REQUIRE_TEMPORAL", raising=False)
        import importlib

        import services.api.app as app_mod
        importlib.reload(app_mod)
        app_mod._store = pg_store
        try:
            yield TestClient(app_mod.app, raise_server_exceptions=False), pg_store
        finally:
            importlib.reload(app_mod)


def _auth(client: TestClient, username: str = ME) -> dict:
    resp = client.post("/auth/login",
                       json={"username": username, "password": "demo"})
    assert resp.status_code == 200, resp.text
    return {"Authorization": f"Bearer {resp.json()['access_token']}"}


# ── the HTTP door ────────────────────────────────────────────────────────────

def test_post_runs_is_403_when_the_owning_worker_is_assigned_to_someone_else(
        app_client):
    """RED when ``principal=p`` leaves the ``resolve_workflow_for_run`` call."""
    client, store = app_client
    _seed(store, wf_id="wf_private", worker_id="wk_private",
          members=(("user", "another.person", "user"),))

    resp = client.post("/runs", json={"workflow_id": "wf_private", "inputs": {}},
                       headers=_auth(client))
    assert resp.status_code == 403, resp.text
    body = resp.json()
    assert body["code"] == "PERMISSION_DENIED"
    # Actionable: the portal has to be able to name the worker to ask access for.
    assert body["reason"] == "not_assigned"
    assert body["worker_id"] == "wk_private"
    # No run row was created for a refused submission.
    assert "run_id" not in body
    with store._conn() as c:
        left = store._fetchall(
            c, "SELECT run_id FROM runs WHERE workflow_id=%s", ("wf_private",))
    assert list(left) == []


def test_post_runs_succeeds_for_an_assigned_member(app_client):
    """The guard against false-blocking: an assigned person still runs."""
    client, store = app_client
    _seed(store, wf_id="wf_mine", worker_id="wk_mine",
          members=(("user", ME, "user"), ("user", "another.person", "approver")))

    resp = client.post("/runs", json={"workflow_id": "wf_mine", "inputs": {}},
                       headers=_auth(client))
    assert resp.status_code == 200, resp.text
    assert "run_id" in resp.json()


def test_post_runs_still_works_for_a_workflow_with_no_owning_worker(app_client):
    """Existing data must not break: pre-TB-5 rows have ``worker_id IS NULL``."""
    client, store = app_client
    _seed(store, wf_id="wf_legacy", worker_id=None)

    resp = client.post("/runs", json={"workflow_id": "wf_legacy", "inputs": {}},
                       headers=_auth(client))
    assert resp.status_code == 200, resp.text


def test_post_runs_still_works_when_the_worker_has_no_members_yet(app_client):
    client, store = app_client
    _seed(store, wf_id="wf_unassigned", worker_id="wk_unassigned")

    resp = client.post("/runs",
                       json={"workflow_id": "wf_unassigned", "inputs": {}},
                       headers=_auth(client))
    assert resp.status_code == 200, resp.text


def test_post_runs_denies_a_tenant_visible_workflow_once_the_worker_has_a_roster(app_client):
    """O-3 proof (spec): an outsider gets 403 even for tenant-visible worker +
    workflow. RED when a visibility carve-out returns."""
    client, store = app_client
    _seed(store, wf_id="wf_open", worker_id="wk_open",
          worker_visibility="tenant", wf_visibility="tenant",
          members=(("user", "another.person", "user"),))

    resp = client.post("/runs", json={"workflow_id": "wf_open", "inputs": {}},
                       headers=_auth(client))
    assert resp.status_code == 403, resp.text


# ── the service gate (one layer down) ────────────────────────────────────────

class _P:
    def __init__(self, sub=ME, roles=("finance.operator",), is_admin=False):
        self.username = sub
        self.roles = tuple(roles)
        self.departments = ()
        self.is_admin = is_admin
        self.tenant_id = TENANT


def test_assert_may_run_raises_a_canonical_403(pg_store):
    """RED when ``may_run`` leaves ``assert_may_run``."""
    _seed(pg_store, wf_id="wf_svc", worker_id="wk_svc",
          members=(("user", "another.person", "user"),))
    wf_data = {"id": "wf_svc", "tenant_id": TENANT, "worker_id": "wk_svc",
               "visibility": "personal"}

    from services.api.errors import AppException

    with pytest.raises(AppException) as excinfo:
        start_service.assert_may_run(pg_store, wf_data, _P())
    problem = excinfo.value
    assert problem.definition.code == "PERMISSION_DENIED"
    assert problem.definition.status == 403
    # The owning worker travels with the refusal so the UI can name it.
    assert problem.extensions == {"reason": "not_assigned", "worker_id": "wk_svc"}


def test_resolve_workflow_for_run_applies_the_gate_when_given_a_principal(pg_store):
    """RED when the resolver stops calling ``assert_may_run``."""
    _seed(pg_store, wf_id="wf_res", worker_id="wk_res",
          members=(("user", "another.person", "user"),))

    with pytest.raises(Exception):
        start_service.resolve_workflow_for_run(pg_store, "wf_res", TENANT,
                                               principal=_P())
    # Same row, an assigned caller: resolves normally.
    ms.add_member(pg_store, worker_id="wk_res", member_kind="user",
                  member_ref=ME, role="user", granted_by="boss", tenant_id=TENANT)
    row = start_service.resolve_workflow_for_run(pg_store, "wf_res", TENANT,
                                                 principal=_P())
    assert row["id"] == "wf_res"


def test_resolve_workflow_for_run_without_a_principal_keeps_the_old_contract(
        pg_store):
    """Internal callers that pass no principal are unchanged (the gate is opt-in at
    the call site; the HTTP door above proves the real one passes it)."""
    _seed(pg_store, wf_id="wf_nop", worker_id="wk_nop",
          members=(("user", "another.person", "user"),))
    row = start_service.resolve_workflow_for_run(pg_store, "wf_nop", TENANT)
    assert row["id"] == "wf_nop"
