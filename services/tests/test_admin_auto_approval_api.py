"""approval-policy-admin R-1, R-3, R-5, R-7, R-8, R-10 — the admin API
``/admin/auto-approval/*`` (``services/api/routes_admin_auto_approval.py``).

Red when reverted:
  * default-DENY (``auto_approval.admin``)   → ``test_every_route_denies_a_non_admin``
  * catalog route                            → ``test_steps_lists_the_flow``
  * R-8 tick tenants, one transaction        → ``test_put_sets_every_ticked_tenant`` /
                                               ``test_put_is_all_or_nothing_*``
  * R-3 / R-5 refusals (422 + reason)        → ``test_put_refuses_*``
  * R-7 own PAT confirm + admin check        → ``test_put_on_an_approver_pat_step_*``
  * R-10 log: cursor, filters, sources       → ``test_log_*``
"""
from __future__ import annotations

import json

import pytest
from fastapi.testclient import TestClient

from services.api import app as app_module
from services.api.app import app
from services.api.auth import make_dev_token
from services.runtime import approval_auto_rules as rules
from services.runtime import approval_step_policy as policy

from .test_approval_step_catalog import FLOW, STEP_EDIT, STEP_OK, WRITE, seed_flows

ADMIN, NON_ADMIN = "admin.platform", "finance.approver"
STEPS = "/admin/auto-approval/steps"
LOG = "/admin/auto-approval/log"


def _hdr(user: str = ADMIN) -> dict:
    return {"Authorization": f"Bearer {make_dev_token(user)}"}


@pytest.fixture
def client() -> TestClient:
    return TestClient(app, raise_server_exceptions=False)


@pytest.fixture
def store(monkeypatch, pg_store):
    monkeypatch.setattr(app_module, "_store", pg_store)
    monkeypatch.setattr(rules, "account_refusal", lambda person: None)
    seed_flows(pg_store)
    return pg_store


def _put(client, step: str, body: dict, user: str = ADMIN):
    return client.put(f"{STEPS}/{FLOW}/{step}", json=body, headers=_hdr(user))


def _live(store, tenant: str, step: str = STEP_OK) -> dict | None:
    with store._conn() as conn:
        return policy.current_policy(conn, tenant_id=tenant, flow_key=FLOW, step_id=step)


def test_every_route_denies_a_non_admin(client, store):
    assert client.get(STEPS, headers=_hdr(NON_ADMIN)).status_code == 403
    assert client.get(LOG, headers=_hdr(NON_ADMIN)).status_code == 403
    r = _put(client, STEP_OK, {"tenants": ["long_chau"], "mode": "auto"}, user=NON_ADMIN)
    assert r.status_code == 403 and r.json()["code"] == "PERMISSION_DENIED"
    assert _live(store, "long_chau") is None


def test_steps_lists_the_flow(client, store):
    r = client.get(STEPS, headers=_hdr())
    assert r.status_code == 200, r.text
    flows = [f for w in r.json()["workers"] for f in w["flows"] if f["flow_key"] == FLOW]
    assert [s["step_id"] for s in flows[0]["steps"]] == [STEP_OK, STEP_EDIT]


def test_put_sets_every_ticked_tenant(client, store):
    body = {"tenants": ["fptshop", "long_chau"], "mode": "inherit_parent",
            "fallback": "require"}
    r = _put(client, STEP_OK, body)
    assert r.status_code == 200, r.text
    step = r.json()
    assert step["step_id"] == STEP_OK
    modes = {t["tenant_id"]: (t["policy"] or {}).get("mode") for t in step["tenants"]}
    assert modes == {"fptshop": "inherit_parent", "long_chau": "inherit_parent"}
    assert _live(store, "fptshop")["set_by"] == ADMIN
    with store._conn() as c:
        n = c.execute("SELECT count(*) AS n FROM audit_events WHERE event_type = "
                      "'approval.step_policy.changed'").fetchone()["n"]
    assert n == 2


def test_put_leaves_unticked_tenants_unchanged(client, store):
    _put(client, STEP_OK, {"tenants": ["fptshop", "long_chau"], "mode": "inherit_parent",
                           "fallback": "require"})
    assert _put(client, STEP_OK, {"tenants": ["long_chau"], "mode": "require"}
                ).status_code == 200
    assert _live(store, "fptshop")["mode"] == "inherit_parent"
    assert _live(store, "long_chau")["mode"] == "require"


def test_put_is_all_or_nothing_when_a_tenant_lacks_the_flow(client, store):
    r = _put(client, STEP_OK, {"tenants": ["long_chau", "otherchain"], "mode": "require"})
    assert r.status_code == 422, r.text
    assert r.json()["reason"] == "not_installed"
    assert r.json()["tenants"] == {"otherchain": "not_installed"}
    assert _live(store, "long_chau") is None


@pytest.mark.parametrize("step, body, reason", [
    (STEP_EDIT, {"mode": "auto"}, rules.EDITABLE_INPUTS),
    (WRITE, {"mode": "require"}, rules.NOT_APPROVAL),
    (STEP_OK, {"mode": "auto", "fallback": "require"}, "bad_fallback"),
    (STEP_OK, {"mode": "inherit_parent"}, "bad_fallback"),
])
def test_put_refuses_a_bad_request(client, store, step, body, reason):
    r = _put(client, step, {"tenants": ["long_chau"], **body})
    assert r.status_code == 422, r.text
    assert r.json()["reason"] == reason
    assert _live(store, "long_chau", step) is None


def test_put_refuses_an_unknown_field(client, store):
    r = _put(client, STEP_OK, {"tenants": ["long_chau"], "mode": "auto", "extra": 1})
    assert r.status_code == 422


def test_put_require_on_an_ineligible_step_is_allowed(client, store):
    assert _put(client, STEP_EDIT, {"tenants": ["long_chau"], "mode": "require"}
                ).status_code == 200


def test_put_on_an_approver_pat_step_needs_the_own_pat_confirmation(client, store):
    r = _put(client, STEP_OK, {"tenants": ["fptshop"], "mode": "auto"})
    assert r.status_code == 422 and r.json()["reason"] == policy.CONFIRM_OWN_PAT_REQUIRED
    # item_actor_pat in long_chau: the admin's PAT is never used, no confirmation needed
    assert _put(client, STEP_OK, {"tenants": ["long_chau"], "mode": "auto"}
                ).status_code == 200


def test_put_on_an_approver_pat_step_checks_the_admin_per_tenant(client, store):
    r = _put(client, STEP_OK, {"tenants": ["fptshop", "long_chau"], "mode": "auto",
                               "confirm_own_pat": True})
    assert r.status_code == 422, r.text
    assert r.json()["tenants"] == {"fptshop": rules.PAT_MISSING}
    assert _live(store, "fptshop") is None and _live(store, "long_chau") is None


# ── log ──────────────────────────────────────────────────────────────────────

def _log(client, **params):
    r = client.get(LOG, params=params, headers=_hdr())
    assert r.status_code == 200, r.text
    return r.json()


def test_log_changes_page_with_a_cursor(client, store):
    _put(client, STEP_OK, {"tenants": ["long_chau"], "mode": "auto"})
    _put(client, STEP_OK, {"tenants": ["long_chau"], "mode": "require"})
    first = _log(client, kind="changes", limit=1)
    assert first["has_more"] is True and first["next_cursor"]
    assert first["items"][0]["mode"] == "require"
    assert first["items"][0]["previous_mode"] == "auto"
    second = _log(client, kind="changes", limit=1, cursor=first["next_cursor"])
    assert second["items"][0]["mode"] == "auto" and second["items"][0]["by"] == ADMIN
    assert second["items"][0]["event"] == "set"


def test_log_filters_by_flow_tenant_and_date(client, store):
    _put(client, STEP_OK, {"tenants": ["long_chau"], "mode": "auto"})
    assert len(_log(client, kind="changes", flow_key=FLOW, tenant_id="long_chau")["items"]) == 1
    assert _log(client, kind="changes", tenant_id="fptshop")["items"] == []
    assert _log(client, kind="changes", flow_key="wf_other")["items"] == []
    assert _log(client, kind="changes", date_from="2999-01-01")["items"] == []
    assert _log(client, kind="changes", date_to="2000-01-01")["items"] == []


def test_log_refuses_an_unreadable_cursor(client, store):
    r = client.get(LOG, params={"cursor": "not-a-cursor"}, headers=_hdr())
    assert r.status_code == 422


def _decided(store, approval_id: str, payload: dict) -> None:
    run_id = store.create_run(workflow_id=f"{FLOW}.long_chau", workflow_version="1.0.0",
                              inputs={}, workspace="/tmp/t", initiator="user:req")
    with store._conn() as c:
        c.execute("UPDATE runs SET tenant_id = 'long_chau' WHERE run_id = %s", (run_id,))
        c.execute("INSERT INTO approvals (approval_id, run_id, step_id, status, payload_json, "
                  " decided_by, decided_at, created_at) VALUES (%s, %s, %s, 'approved', "
                  " %s::jsonb, 'system:auto', NOW(), NOW())",
                  (approval_id, run_id, STEP_OK, json.dumps(payload)))


def test_log_decisions_show_on_behalf_of_and_the_source(client, store):
    _decided(store, "appr_new", {rules.ON_BEHALF_KEY: ADMIN, policy.AUTO_MODE_KEY: "auto"})
    _decided(store, "appr_old", {rules.ON_BEHALF_KEY: "old.enabler"})
    items = {i["approval_id"]: i for i in _log(client, kind="decisions", flow_key=FLOW)["items"]}
    assert items["appr_new"]["source"] == "auto" and items["appr_new"]["on_behalf_of"] == ADMIN
    assert items["appr_old"]["source"] == "legacy_rule"
    assert items["appr_new"]["tenant_id"] == "long_chau"
    assert items["appr_new"]["workflow_id"] == f"{FLOW}.long_chau"
