"""TD-2057 — the owner of an HO-shared worker family publishes the workflow of EVERY
tenant instance (X1 ``?tenant=`` on ``POST /workflows/{id}/publish``), and nobody
else crosses a tenant.

Real PostgreSQL clone, the production ``/workflows`` router (``api`` fixture of
``test_workflow_lifecycle_api``), the real publish gate. A shared family = workers
carrying ``config_json.pack_ref`` (``pack_v2.instance_view``); ordinary rows carry none.

Red when reverted: without the ``tenant`` resolution in ``_workflows_publish`` the
owner/admin cross-tenant publishes are 404 and the audit has no ``acting_tenant``.
"""
from __future__ import annotations

import json

import pytest

from .test_workflow_lifecycle_api import DEFINITION, api  # noqa: F401 - pytest fixture

OWNER = "finance.lead"          # home fptshop — owns every instance of the family
OTHER = "finance.approver"      # fptshop, not an owner
ADMIN = "admin.platform"        # platform.admin, home long_chau
HOME, AWAY = "fptshop", "long_chau"
PACK = {"pack_id": "pk_td2057", "worker_id": "wk_td2057"}
WF_HOME, WF_AWAY, WF_WIDE = "wf_td2057.fptshop", "wf_td2057.long_chau", "wf_td2057w.long_chau"
WF_PLAIN = "wf_td2057_plain"    # ordinary long_chau row, same owner, no pack_ref


@pytest.fixture
def env(api, pg_conn):  # noqa: F811 - pytest fixture
    rows = [("wk_td2057.fptshop", HOME, WF_HOME, True, "personal"),
            ("wk_td2057.long_chau", AWAY, WF_AWAY, True, "personal"),
            ("wk_td2057w.long_chau", AWAY, WF_WIDE, True, "department"),
            ("wk_td2057_plain", AWAY, WF_PLAIN, False, "personal")]
    with pg_conn.cursor() as cur:
        for i, (worker, tenant, workflow, shared, visibility) in enumerate(rows):
            pack = {**PACK, "tenant_id": tenant} if shared else None
            cfg = {"pack_ref": pack} if pack else {}
            cur.execute("INSERT INTO workers (worker_id, tenant_id, display_name, owner_sub, "
                        " config_json) VALUES (%s, %s, %s, %s, %s::jsonb)",
                        (worker, tenant, f"An Phát Hành W{i}", OWNER, json.dumps(cfg)))
            cur.execute(
                "INSERT INTO workflows (id, tenant_id, name, worker_id, owner_sub, "
                " definition_json, status, visibility) "
                "VALUES (%s, %s, 'Đối soát X1', %s, %s, %s::jsonb, 'draft', %s)",
                (workflow, tenant, worker, OWNER, json.dumps(DEFINITION), visibility))
    pg_conn.commit()
    return api, pg_conn


def _publish(env, wf_id: str, user: str, tenant: str | None = None):
    (client, headers, _), _ = env
    q = f"?tenant={tenant}" if tenant else ""
    return client.post(f"/{wf_id}/publish{q}", headers=headers(user))


def _row(conn, wf_id: str) -> dict:
    with conn.cursor() as cur:
        cur.execute("SELECT tenant_id, status FROM workflows WHERE id = %s", (wf_id,))
        return dict(cur.fetchone())


def _audits(conn, wf_id: str) -> list[dict]:
    with conn.cursor() as cur:
        cur.execute("SELECT tenant_id, actor, payload_json FROM audit_events "
                    "WHERE event_type = 'workflow.published' "
                    "AND payload_json ->> 'workflow_id' = %s ORDER BY id", (wf_id,))
        return [dict(r) for r in cur.fetchall()]


def test_owner_publishes_the_instance_in_another_tenant(env):
    _, conn = env
    resp = _publish(env, WF_AWAY, OWNER, tenant=AWAY)
    assert resp.status_code == 200, resp.text
    assert resp.json()["status"] == "published"
    assert _row(conn, WF_AWAY) == {"tenant_id": AWAY, "status": "published"}
    # audit lands in the workflow's tenant and names the acting (home) tenant
    [audit] = _audits(conn, WF_AWAY)
    assert audit["tenant_id"] == AWAY and audit["actor"] == OWNER
    assert audit["payload_json"]["acting_tenant"] == HOME


def test_home_publish_is_unchanged_and_carries_no_acting_tenant(env):
    _, conn = env
    assert _publish(env, WF_HOME, OWNER).status_code == 200
    [audit] = _audits(conn, WF_HOME)
    assert audit["tenant_id"] == HOME and "acting_tenant" not in audit["payload_json"]
    # naming the caller's own tenant is the ordinary path too
    assert _publish(env, WF_HOME, OWNER, tenant=HOME).status_code == 200
    assert all("acting_tenant" not in a["payload_json"] for a in _audits(conn, WF_HOME))


def test_platform_admin_publishes_with_tenant(env):
    _, conn = env
    assert _publish(env, WF_HOME, ADMIN).status_code == 404     # home long_chau: as before
    resp = _publish(env, WF_HOME, ADMIN, tenant=HOME)
    assert resp.status_code == 200, resp.text
    assert _audits(conn, WF_HOME)[0]["payload_json"]["acting_tenant"] == AWAY


@pytest.mark.parametrize("wf_id,user,tenant", [
    (WF_AWAY, OWNER, None),        # no tenant ⇒ home only (default-deny unchanged)
    (WF_AWAY, OTHER, AWAY),        # not the owner of the family
    (WF_PLAIN, OWNER, AWAY),       # ordinary (non-shared) row of the other tenant
    ("wf_td2057_missing", OWNER, AWAY),
])
def test_everyone_else_still_gets_404_and_nothing_is_published(env, wf_id, user, tenant):
    _, conn = env
    assert _publish(env, wf_id, user, tenant=tenant).status_code == 404
    assert _audits(conn, wf_id) == []
    if wf_id in (WF_AWAY, WF_PLAIN):
        assert _row(conn, wf_id)["status"] == "draft"


def test_the_publish_gate_still_applies_across_tenants(env):
    """Department scope needs ``workflow.publish_wide`` — the owner does not hold it."""
    _, conn = env
    assert _publish(env, WF_WIDE, OWNER, tenant=AWAY).status_code == 403
    assert _row(conn, WF_WIDE)["status"] == "draft"


def test_malformed_tenant_is_refused(env):
    assert _publish(env, WF_AWAY, OWNER, tenant="Bad Tenant!").status_code in (404, 422)


def test_cross_tenant_publish_of_a_raw_dataset_workflow_is_refused(env):
    """The raw-dataset grant is stamped from the caller's HOME role and the runtime refuses
    a grant whose tenant is not the workflow's: a cross-tenant publish would look green
    while every scheduled run is denied — refuse it loudly instead."""
    _, conn = env
    raw = {**DEFINITION, "steps": [*DEFINITION.get("steps", []),
                                   {"id": "read_raw", "skill_type": "dataset_source"}]}
    with conn.cursor() as cur:
        cur.execute("UPDATE workflows SET definition_json = %s::jsonb WHERE id = %s",
                    (json.dumps(raw), WF_AWAY))
    conn.commit()
    resp = _publish(env, WF_AWAY, OWNER, tenant=AWAY)
    assert resp.status_code == 403, resp.text
    assert "datasets.raw_read" in resp.text
    assert _row(conn, WF_AWAY)["status"] == "draft" and _audits(conn, WF_AWAY) == []
