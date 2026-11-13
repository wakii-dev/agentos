"""TD-0555 — ``PUT /workflows/{id}`` binds the owner only AFTER the mutability gate.

Before the fix the owner was written first, so a PUT carrying ``worker_id`` and a
``definition`` on a published workflow answered 409 yet had already re-assigned
the owner. Runs on migrated PostgreSQL through the production router, reusing the
fixture + helpers of ``test_workflow_owner_assign`` (same client, same auth).
"""
from __future__ import annotations

from services.tests.test_workflow_owner_assign import (  # noqa: F401 — ``api`` is a fixture
    DEFINITION,
    api,
    assign,
    make_workflow,
    owner_of,
    seed_worker,
)


def _set_status(store, wf_id: str, status: str) -> None:
    with store._conn() as c:
        store._exec(c, "UPDATE workflows SET status=%s WHERE id=%s", (status, wf_id))


def test_refused_definition_edit_does_not_reassign_the_owner(api):
    client, headers, store = api
    wf_id = make_workflow(api)
    first = seed_worker(store, display_name="An Chủ Ban Đầu")
    second = seed_worker(store, display_name="An Chủ Mới")
    assert assign(api, wf_id, first).status_code == 200
    _set_status(store, wf_id, "published")

    resp = client.put(f"/workflows/{wf_id}", json={
        "worker_id": second, "definition": DEFINITION}, headers=headers())

    assert resp.status_code == 409, resp.text
    assert owner_of(store, wf_id) == first


def test_mutable_workflow_gets_definition_and_owner_in_one_put(api):
    client, headers, store = api
    wf_id = make_workflow(api)
    worker = seed_worker(store, display_name="An Chủ Nháp")

    resp = client.put(f"/workflows/{wf_id}", json={
        "worker_id": worker, "name": "Đổi tên", "definition": DEFINITION},
        headers=headers())

    assert resp.status_code == 200, resp.text
    assert owner_of(store, wf_id) == worker
    with store._conn() as c:
        row = dict(store._row(store._fetchone(
            c, "SELECT name FROM workflows WHERE id=%s", (wf_id,))))
    assert row["name"] == "Đổi tên"


def test_put_route_still_registered_once_under_workflows_prefix():
    from fastapi.routing import APIRoute

    from services.api import routes_workflows
    from services.api._workflows_update import update_workflow

    puts = [r for r in routes_workflows.router.routes
            if isinstance(r, APIRoute) and "PUT" in r.methods
            and r.path == "/workflows/{wf_id}"]
    assert len(puts) == 1
    assert puts[0].endpoint is update_workflow is routes_workflows.update_workflow
