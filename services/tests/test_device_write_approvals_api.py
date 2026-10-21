"""R-13 (spec mcp-enablement) — the HTTP surfaces of a form-submit confirmation:
the gateway's internal door (`/internal/edge/devices/{id}/approvals`,
`/approval-results`) and the Portal routes (`/devices/write-confirmations*`,
`/devices/standing-approvals*`), each response validated against the published
contract models. Core behaviour: `test_device_write_approvals.py`.

Red when reverted: the two internal routes (`_devices_internal`), the Portal router's
mount in `routes_devices`, the `devices.manage` gate on `scope=tenant`, the flag.
"""
from __future__ import annotations

from unittest.mock import patch

import pytest

from contracts.generated.python.openapi_models import (
    DeviceStandingApproval, DeviceStandingApprovalList, DeviceWriteConfirmation,
    DeviceWriteConfirmationList,
)
from contracts.generated.python.schemas import EdgeFrameApprovalResult
from services.runtime.devices import write_approvals as wa
from services.runtime.tenant_config_store import set_value
from services.tests._de_support import OTHER, OWNER, TENANT, device_client
from services.tests._write_approvals_support import (
    STEP_TITLE, WORKFLOW_NAME, form_env, form_job_on_machine, request_frame,
)

__all__ = ["form_env"]

INTERNAL_TOKEN = "test-internal-token"  # noqa: S105 - test fixture, not a secret
_INTERNAL = {"Authorization": f"Bearer {INTERNAL_TOKEN}"}


@pytest.fixture
def client(form_env, monkeypatch):
    monkeypatch.setenv("AGENTOS_EDGE_INTERNAL_TOKEN", INTERNAL_TOKEN)
    yield from device_client(form_env)


def _asked(c, pg_store, run_id: str) -> tuple[dict, str, dict]:
    job, device_id = form_job_on_machine(pg_store, run_id)
    response = c.post(f"/internal/edge/devices/{device_id}/approvals", headers=_INTERNAL,
                      json=request_frame(job))
    assert response.status_code == 200, response.text
    return job, device_id, response.json()


# ── internal door (gateway) ─────────────────────────────────────────────────


def test_internal_routes_need_the_edge_token(client, form_env):
    c, _ = client
    assert c.post("/internal/edge/devices/dev_0123456789abcdef/approvals",
                  json={}).status_code == 401
    assert c.post("/internal/edge/devices/dev_0123456789abcdef/approval-results",
                  json={"lease_id": "l"}).status_code == 401


def test_internal_ask_then_result_after_the_owner_confirms(client, form_env):
    c, headers = client
    job, device_id, asked = _asked(c, form_env, "run_wa_api_1")
    assert set(asked) == {"decision", "approval_ref", "reason", "decided_by", "decided_at",
                          "confirmation_id", "decision_hash"}
    assert asked["decision"] == "pending"
    results = f"/internal/edge/devices/{device_id}/approval-results"
    empty = c.post(results, headers=_INTERNAL, json={"lease_id": "l1", "lease_pod": "gw-0"})
    assert empty.json() == {"result": None}

    decided = c.post(f"/devices/write-confirmations/{asked['confirmation_id']}/decide",
                     headers=headers[OWNER], json={"decision": "confirm"})
    assert decided.status_code == 200, decided.text
    DeviceWriteConfirmation.model_validate(decided.json())
    assert decided.json()["status"] == "confirmed"
    assert decided.json()["device_name"]  # Pass 2: same joined shape as the list

    # Review Pass 2: a pod that does not hold the asking job's lease gets nothing and
    # does not consume the answer (red when next_result ignores lease_id).
    stale = c.post(results, headers=_INTERNAL, json={"lease_id": "stale-pod-lease"})
    assert stale.json() == {"result": None}
    out = c.post(results, headers=_INTERNAL, json={"lease_id": "lease-1"}).json()
    result = out["result"]
    assert set(result) == {"job_id", "decision", "approval_ref", "reason", "decided_by",
                           "decided_at", "decision_hash", "confirmation_id"}
    frame = EdgeFrameApprovalResult.model_validate(
        {"v": 1, "t": "approval_result", "seq": out["seq"],
         **{k: v for k, v in result.items() if k != "confirmation_id"}})
    assert frame.decision.value == "approved" and frame.approval_ref is not None
    assert wa.verify_ref(result["approval_ref"], expect={"job_id": job["job_id"]})
    assert c.post(results, headers=_INTERNAL, json={"lease_id": "lease-1"}).json() == {
        "result": None}


def test_internal_ask_refuses_extra_fields(client, form_env):
    c, _ = client
    job, device_id = form_job_on_machine(form_env, "run_wa_api_x")
    response = c.post(f"/internal/edge/devices/{device_id}/approvals", headers=_INTERNAL,
                      json={**request_frame(job), "approval_ref": {}})
    assert response.status_code == 422


# ── Portal ──────────────────────────────────────────────────────────────────


def test_portal_lists_my_pending_asks_and_scopes_the_tenant_view(client, form_env):
    c, headers = client
    _, device_id, asked = _asked(c, form_env, "run_wa_api_2")
    mine = c.get("/devices/write-confirmations", headers=headers[OWNER])
    assert mine.status_code == 200, mine.text
    body = DeviceWriteConfirmationList.model_validate(mine.json())
    [item] = body.items
    assert item.confirmation_id == asked["confirmation_id"]
    assert item.standing_allowed is True and item.device_name == f"Máy của {OWNER}"
    assert item.summary.workflow_name == WORKFLOW_NAME and item.summary.step_name == STEP_TITLE
    assert c.get("/devices/write-confirmations", headers=headers[OTHER]).json() == {"items": []}
    assert c.get("/devices/write-confirmations?scope=tenant",
                 headers=headers[OWNER]).status_code == 403
    with patch("services.api.routes_device_write_confirmations._may_manage",
               return_value=True):
        tenant = c.get("/devices/write-confirmations?scope=tenant&status=all",
                       headers=headers[OTHER])
    assert [i["confirmation_id"] for i in tenant.json()["items"]] == [asked["confirmation_id"]]
    assert c.get("/devices/write-confirmations?status=bogus",
                 headers=headers[OWNER]).status_code == 422


def test_portal_decide_is_owner_only(client, form_env):
    c, headers = client
    _, _, asked = _asked(c, form_env, "run_wa_api_3")
    path = f"/devices/write-confirmations/{asked['confirmation_id']}/decide"
    assert c.post(path, headers=headers[OTHER], json={"decision": "confirm"}).status_code == 403
    assert c.post("/devices/write-confirmations/dwc_zz/decide", headers=headers[OWNER],
                  json={"decision": "confirm"}).status_code == 404
    assert c.post(path, headers=headers[OWNER],
                  json={"decision": "cancel", "standing": True}).status_code == 400
    ok = c.post(path, headers=headers[OWNER], json={"decision": "cancel", "reason": "sai"})
    assert ok.status_code == 200 and ok.json()["status"] == "cancelled"
    assert c.post(path, headers=headers[OWNER], json={"decision": "confirm"}).status_code == 409


def test_portal_standing_create_list_revoke(client, form_env):
    c, headers = client
    _, _, asked = _asked(c, form_env, "run_wa_api_4")
    path = f"/devices/write-confirmations/{asked['confirmation_id']}/decide"
    set_value(form_env, TENANT, "devices.standing_approval_enabled", "false")
    assert c.post(path, headers=headers[OWNER],
                  json={"decision": "confirm", "standing": True}).status_code == 409
    off = c.get("/devices/standing-approvals", headers=headers[OWNER]).json()
    assert off == {"items": [], "standing_enabled": False}
    set_value(form_env, TENANT, "devices.standing_approval_enabled", "true")
    assert c.post(path, headers=headers[OWNER],
                  json={"decision": "confirm", "standing": True}).status_code == 200

    listed = c.get("/devices/standing-approvals", headers=headers[OWNER])
    assert listed.status_code == 200, listed.text
    body = DeviceStandingApprovalList.model_validate(listed.json())
    [standing] = body.items
    assert body.standing_enabled is True
    assert (standing.workflow_name, standing.step_name) == (WORKFLOW_NAME, STEP_TITLE)
    assert standing.created_from == asked["confirmation_id"]

    revoke = f"/devices/standing-approvals/{standing.standing_id}/revoke"
    assert c.post(revoke, headers=headers[OWNER], json={"reason": "ab"}).status_code == 422
    assert c.post(revoke, headers=headers[OTHER],
                  json={"reason": "không dùng nữa"}).status_code == 404
    done = c.post(revoke, headers=headers[OWNER], json={"reason": "không dùng nữa"})
    assert done.status_code == 200, done.text
    assert DeviceStandingApproval.model_validate(done.json()).status.value == "revoked"
    assert c.post(revoke, headers=headers[OWNER],
                  json={"reason": "không dùng nữa"}).status_code == 409
    assert c.get("/devices/standing-approvals", headers=headers[OWNER]).json()["items"] == []
    every = c.get("/devices/standing-approvals?status=all", headers=headers[OWNER]).json()
    assert [i["status"] for i in every["items"]] == ["revoked"]


def test_portal_routes_need_auth(client):
    c, _ = client
    assert c.get("/devices/write-confirmations").status_code == 401
    assert c.get("/devices/standing-approvals").status_code == 401
