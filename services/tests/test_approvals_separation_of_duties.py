"""Separation of duties on the approval barrier (TD-0465).

Approval routing is by ROLE, and ``platform.admin`` holds both ``runs.trigger`` and
``approvals.decide`` — so before this gate an admin could open a request and then
approve it. ``POST /approvals/{id}/decide`` now refuses the run's own initiator,
admin included, on BOTH the first decision and the terminal re-delivery path.
"""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from services.api import app as app_module
from services.api.app import app
from services.api.auth import make_dev_token


def _bearer(username: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {make_dev_token(username)}"}


@pytest.fixture
def client() -> TestClient:
    return TestClient(app, raise_server_exceptions=False)


@pytest.fixture
def store(monkeypatch, pg_store):
    from services.api import routes_runs

    monkeypatch.setattr(app_module, "_store", pg_store)
    monkeypatch.setattr(routes_runs, "_get_store", lambda: pg_store)
    return pg_store


def _seed(store, *, initiator: str | None, tenant: str = "fptshop") -> tuple[str, str]:
    with store._conn() as c:
        store._exec(c, "INSERT INTO workflows (id, name, status) VALUES (?, ?, ?) "
                       "ON CONFLICT (id) DO NOTHING", ("wf_sod", "n", "published"))
    run_id = store.create_run("wf_sod", "1", {"chain": tenant}, workspace="/tmp/ws",
                              initiator=initiator)
    return run_id, store.create_approval(run_id, "manager_approval", "finance.approver", {})


def test_admin_cannot_approve_a_run_they_started(client, store):
    _, appr = _seed(store, initiator="admin.platform")
    r = client.post(f"/approvals/{appr}/decide", json={"status": "approved"},
                    headers=_bearer("admin.platform"))
    assert r.status_code == 403, r.text
    body = r.json()
    assert body["type"].endswith("/approval-self-decision")
    assert body.get("reason") == "self_approval_forbidden"
    # Refused BEFORE anything was written: the barrier is still waiting.
    assert store.get_approval(appr)["status"] == "pending"


def test_the_initiator_cannot_reject_either(client, store):
    _, appr = _seed(store, initiator="finance.approver")
    r = client.post(f"/approvals/{appr}/decide", json={"status": "rejected"},
                    headers=_bearer("finance.approver"))
    assert r.status_code == 403, r.text
    assert store.get_approval(appr)["status"] == "pending"


def test_another_approver_passes_the_gate(client, store):
    _, appr = _seed(store, initiator="finance.lead")
    r = client.post(f"/approvals/{appr}/decide", json={"status": "approved"},
                    headers=_bearer("finance.approver"))
    # Downstream (Temporal signal) may fail in-process; the SoD gate must not be the 403.
    assert r.status_code != 403, r.text
    assert store.get_approval(appr)["status"] == "approved"


def test_the_terminal_redelivery_path_is_gated_too(client, store):
    _, appr = _seed(store, initiator="admin.platform")
    store.decide_approval(appr, "approved", decided_by="finance.approver", comment=None)
    r = client.post(f"/approvals/{appr}/decide", json={"status": "approved"},
                    headers=_bearer("admin.platform"))
    assert r.status_code == 403, r.text


def test_a_run_without_an_initiator_keeps_role_based_routing(client, store):
    # Legacy/system-started run: no requester to separate from.
    _, appr = _seed(store, initiator=None)
    r = client.post(f"/approvals/{appr}/decide", json={"status": "approved"},
                    headers=_bearer("finance.approver"))
    assert r.status_code != 403, r.text
