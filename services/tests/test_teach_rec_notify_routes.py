"""T-5 (spec teach-recorded-workflow-e2e R-15 / D-15): ``GET/PUT
/workflows/{wf_id}/notify-recipients`` — the production router on real PostgreSQL,
dev-auth principals (same harness as ``test_workflow_owner_assign``).

Red when removed: owner claim stored on read · extra add/remove audited · non-owner
and foreign tenant are ``404`` · adding someone else without ``workflow.edit`` is
``403`` while touching only one's own address is not · unknown step is ``422`` ·
an extra recipient flips ``requires_activation_approval``.
"""
from __future__ import annotations

from unittest.mock import patch

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

TENANT = "fptshop"
OWNER = "finance.lead"          # chain fptshop
COLLEAGUE = "finance.approver"  # chain fptshop, not the owner
FOREIGN = "builder.longchau"    # chain long_chau
WF = "wf_rcp_t5"
STEP = "notify_0"
DEFINITION = {"steps": [
    {"id": "reconcile_0", "type": "ai_generated"},
    {"id": STEP, "type": "activity", "activity": "notify_send", "depends_on": ["reconcile_0"]},
]}


@pytest.fixture
def api(pg_store):
    from services.api import routes_notify_recipients
    from services.api.auth import make_dev_token

    now = pg_store._now()
    with pg_store._conn() as c:
        pg_store._exec(c, "INSERT INTO workflows (id, name, domain, status, tenant_id, "
                          "owner_sub, created_by, definition_json, created_at, updated_at) "
                          "VALUES (?,?,?,?,?,?,?,?,?,?)",
                       (WF, "Quy trình", "finance", "published", TENANT, OWNER, OWNER,
                        pg_store._json(DEFINITION), now, now))
    # R6b: extras must pass the tenant's recipient policy (allowed e-mail domains).
    from services.runtime.notify_recipient_policy import set_domains
    set_domains(pg_store, TENANT, ["corp.test"])
    app = FastAPI()
    app.include_router(routes_notify_recipients.router)

    def call(method: str, user: str, json: dict | None = None):
        headers = {"Authorization": f"Bearer {make_dev_token(user)}"}
        return TestClient(app).request(method, f"/workflows/{WF}/notify-recipients",
                                       json=json, headers=headers)

    with patch("services.api.app._store", pg_store):
        yield call, pg_store


def _owner_email() -> str:
    from services.api.auth import SEED_USERS
    return SEED_USERS[OWNER]["email"].lower()


def _audits(store, prefix: str) -> list[dict]:
    with store._conn() as c:
        rows = store._fetchall(c, "SELECT event_type, actor, payload_json FROM audit_events "
                                  "WHERE event_type LIKE %s ORDER BY id", (prefix + "%",))
    return [dict(r) for r in rows]


def test_owner_read_lists_and_stores_the_owner_claim(api):
    call, store = api
    resp = call("GET", OWNER)
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body == {"workflow_id": WF, "requires_activation_approval": False, "items": [
        {**body["items"][0], "step_id": STEP, "email": _owner_email(), "role": "owner",
         "status": "active", "added_by": OWNER}]}
    # Idempotent: a second read does not add a second owner row.
    call("GET", OWNER)
    with store._conn() as c:
        n = store._fetchone(c, "SELECT count(*) AS n FROM notify_recipients WHERE role='owner'")
    assert n["n"] == 1


def test_owner_adds_and_removes_an_extra_with_audit(api):
    call, store = api
    resp = call("PUT", OWNER, {"step_id": STEP, "emails": ["Ke.Toan@corp.test"]})
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["requires_activation_approval"] is True
    assert {(i["email"], i["role"]) for i in body["items"]} == {
        (_owner_email(), "owner"), ("ke.toan@corp.test", "extra")}
    resp = call("PUT", OWNER, {"step_id": STEP, "emails": []})
    assert resp.json()["requires_activation_approval"] is False
    events = [(a["event_type"], a["actor"]) for a in _audits(store, "notify.recipient.")]
    assert events == [("notify.recipient.added", OWNER), ("notify.recipient.removed", OWNER)]
    with store._conn() as c:
        row = store._fetchone(c, "SELECT status, removed_by FROM notify_recipients "
                                 "WHERE role='extra'")
    assert (row["status"], row["removed_by"]) == ("removed", OWNER)  # soft-removed


def test_duplicate_and_owner_address_are_ignored(api):
    call, _ = api
    call("GET", OWNER)
    resp = call("PUT", OWNER, {"step_id": STEP,
                               "emails": ["a@corp.test", "A@corp.test", _owner_email()]})
    extras = [i["email"] for i in resp.json()["items"] if i["role"] == "extra"]
    assert extras == ["a@corp.test"]


def test_adding_someone_else_needs_workflow_edit(api):
    call, _ = api
    with patch("services.api.routes_notify_recipients.has_lifecycle_permission",
               return_value=False):
        assert call("PUT", OWNER, {"step_id": STEP,
                                   "emails": ["other@corp.test"]}).status_code == 403
        # Only one's own address: allowed without workflow.edit.
        assert call("PUT", OWNER, {"step_id": STEP,
                                   "emails": [_owner_email()]}).status_code == 200


def test_not_the_owner_and_foreign_tenant_get_404(api):
    call, _ = api
    assert call("GET", COLLEAGUE).status_code == 404
    assert call("PUT", COLLEAGUE, {"step_id": STEP, "emails": []}).status_code == 404
    assert call("GET", FOREIGN).status_code == 404


def test_unknown_step_and_bad_address_are_422(api):
    call, _ = api
    assert call("PUT", OWNER, {"step_id": "reconcile_0", "emails": []}).status_code == 422
    assert call("PUT", OWNER, {"step_id": STEP, "emails": ["not-an-email"]}).status_code == 422
    assert call("PUT", OWNER, {"step_id": STEP,
                               "emails": [f"u{i}@corp.test" for i in range(51)]}
                ).status_code == 422


def test_response_matches_the_contract_schema(api):
    """Boundary shape (rules §8.5): the body validates against the published
    ``NotifyRecipientList`` (``additionalProperties: false`` on every level)."""
    import json
    from pathlib import Path

    import jsonschema
    import yaml

    call, _ = api
    call("PUT", OWNER, {"step_id": STEP, "emails": ["x@corp.test"]})
    spec = yaml.safe_load((Path(__file__).resolve().parents[2]
                           / "contracts/openapi/agentos-core.yaml").read_text())
    defs = json.loads(json.dumps(spec["components"]["schemas"])
                      .replace("#/components/schemas/", "#/$defs/"))
    jsonschema.validate(call("GET", OWNER).json(),
                        {**defs["NotifyRecipientList"], "$defs": defs})
