"""Only a holder of the approval's ``approver_role`` decides it (spec
approver-executor-split R-8 / D-6, OQ-1: every workflow).

Before R-8 any principal with the ``approvals.decide`` permission (e.g. a
``finance.approver``) could decide an approval routed to another role (e.g.
``ams.approver``). ``routes_approvals._decidable`` — the one gate for decide AND
options — now also requires the role, except for admin and an O-4 assigned approver.
An approval with no ``approver_role`` keeps the old behaviour.
"""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from services.api import app as app_module
from services.api import routes_approvals
from services.api.app import app
from services.api.auth import make_dev_token
from services.runtime.migrations.worker_members import apply_postgres
from services.runtime.workers import membership_store as ms

TENANT = "fptshop"


def _bearer(username: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {make_dev_token(username)}"}


@pytest.fixture
def client() -> TestClient:
    return TestClient(app, raise_server_exceptions=False)


@pytest.fixture
def store(monkeypatch, pg_store):
    from services.api import routes_runs

    with pg_store._conn() as c:
        apply_postgres(c)
    monkeypatch.setattr(app_module, "_store", pg_store)
    monkeypatch.setattr(routes_runs, "_get_store", lambda: pg_store)
    return pg_store


def _seed(store, role: str | None, *, worker_id: str | None = None,
          approvers: tuple[str, ...] = ()) -> str:
    """A run started by ``finance.lead`` (not a decider here) + one pending approval."""
    wf_id = f"wf_rg_{worker_id or 'none'}"
    ts = store._now()
    with store._conn() as c:
        if worker_id:
            store._exec(c, "INSERT INTO workers (worker_id, tenant_id, display_name) "
                           "VALUES (?, ?, ?) ON CONFLICT DO NOTHING",
                        (worker_id, TENANT, f"An {worker_id}"))
        store._exec(c, "INSERT INTO workflows (id, tenant_id, name, status, worker_id, "
                       "definition_json, created_at, updated_at) "
                       "VALUES (?, ?, ?, 'published', ?, ?, ?, ?) ON CONFLICT (id) DO NOTHING",
                    (wf_id, TENANT, wf_id, worker_id, store._json({"steps": []}), ts, ts))
    run_id = store.create_run(wf_id, "1", {"chain": TENANT}, workspace="/tmp/ws",
                              initiator="finance.lead")
    for ref in approvers:
        ms.add_member(store, worker_id=worker_id, member_kind="user", member_ref=ref,
                      role="approver", granted_by="boss", tenant_id=TENANT)
    return store.create_approval(run_id, "appr", role, {})


def _decide(client, appr: str, user: str):
    return client.post(f"/approvals/{appr}/decide", json={"status": "approved"},
                       headers=_bearer(user))


def test_the_role_holder_decides(client, store):
    appr = _seed(store, "finance.approver")
    r = _decide(client, appr, "finance.approver")
    assert r.status_code != 403, r.text
    assert store.get_approval(appr)["status"] == "approved"


def test_another_approver_role_is_refused_with_the_required_role(client, store):
    appr = _seed(store, "ams.approver")
    r = _decide(client, appr, "finance.approver")
    assert r.status_code == 403, r.text
    body = r.json()
    assert body["reason"] == "approver_role_required"
    assert body["required_role"] == "ams.approver"
    assert "ams.approver" in body["detail"]
    # Refused before anything was written.
    assert store.get_approval(appr)["status"] == "pending"


def test_admin_decides_without_the_role(client, store):
    appr = _seed(store, "ams.approver")
    r = _decide(client, appr, "admin.platform")
    assert r.status_code != 403, r.text
    assert store.get_approval(appr)["status"] == "approved"


def test_an_assigned_approver_decides_without_the_role(client, store):
    """O-4 names the person — a stricter grant than the role, so it wins."""
    appr = _seed(store, "ams.approver", worker_id="wk_rg",
                 approvers=("finance.approver",))
    r = _decide(client, appr, "finance.approver")
    assert r.status_code != 403, r.text
    assert store.get_approval(appr)["status"] == "approved"


@pytest.mark.parametrize("role", [None, ""])
def test_an_approval_without_a_role_keeps_the_old_behaviour(client, store, role):
    appr = _seed(store, role)
    r = _decide(client, appr, "finance.approver")
    assert r.status_code != 403, r.text
    assert store.get_approval(appr)["status"] == "approved"


def test_options_use_the_same_gate(client, store):
    appr = _seed(store, "ams.approver")
    r = client.get(f"/approvals/{appr}/options/role", headers=_bearer("finance.approver"))
    assert r.status_code == 403, r.text
    assert r.json()["reason"] == "approver_role_required"


# ── the rule, without a DB ───────────────────────────────────────────────────

class _P:
    def __init__(self, roles=(), is_admin=False):
        self.roles = list(roles)
        self.is_admin = is_admin


@pytest.mark.parametrize(("role", "principal", "via", "missing"), [
    ("ams.approver", _P(["ams.approver"]), "legacy_no_worker", ""),
    ("ams.approver", _P(["finance.approver"]), "legacy_no_approvers", "ams.approver"),
    ("ams.approver", _P(["platform.admin"]), "", ""),
    ("ams.approver", _P([], is_admin=True), "", ""),
    ("ams.approver", _P(["finance.approver"]), "assigned_approver", ""),
    (None, _P(["finance.approver"]), "legacy_no_worker", ""),
    ("  ", _P([]), "", ""),
    # not a platform role (no token can carry it): the runtime default of a step
    # without approver_role, an intake / builder free-text label — no role gate
    ("approver", _P(["finance.approver"]), "legacy_no_worker", ""),
    ("quản lý", _P(["finance.approver"]), "legacy_no_worker", ""),
    ("platform.admin", _P(["finance.approver"]), "legacy_no_worker", "platform.admin"),
])
def test_approver_role_required(role, principal, via, missing):
    appr = {"approver_role": role}
    assert routes_approvals.approver_role_required(appr, principal, via=via) == missing


# ── auto-approve: since #2285 only ``auto_approval.admin`` sets it; the old per-person
# "enable" route is gone (the admin route re-checks the role: approval-policy-admin R-7) ──


def test_the_old_per_person_auto_approve_route_is_gone(client, store):
    r = client.put("/workflows/wf_rg_auto/auto-approve/appr", json={"enabled": True},
                   headers=_bearer("finance.approver"))
    assert r.status_code in (404, 405), r.text
