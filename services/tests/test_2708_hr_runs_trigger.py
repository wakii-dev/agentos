"""#2708 — HR roles may start a run (``runs.trigger``).

Prod symptom: an HR Long Châu user (``hr.operator`` + ``hr.lead``) got the
permission-gate 403 on ``POST /v2/workflows/{id}/run`` for HR-16 because the
code default of ``runs.trigger`` named only finance roles. The fix widens the
code default; the worker roster (``workers.membership.may_run``) still decides
WHICH workflows a person runs, so this is not "every HR user runs everything".

Red when reverted: ``hr.operator`` / ``hr.lead`` fall back to 403 PERMISSION_DENIED.
"""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from services.api.app import app
from services.api.auth import Principal, current_principal
from services.api.authz_evaluator import authorize
from services.runtime import rbac_permissions_store as rbac_store


@pytest.fixture(autouse=True)
def _clean():
    rbac_store.reset_store()
    yield
    rbac_store.reset_store()
    app.dependency_overrides.pop(current_principal, None)


def _principal(*roles: str) -> Principal:
    return Principal(username="hr.user", email="", name="HR", roles=list(roles),
                     groups=["/chains/long_chau"], kind="human")


@pytest.mark.parametrize("role", ["hr.operator", "hr.lead"])
def test_hr_run_roles_hold_runs_trigger_in_both_models(role):
    decision = authorize(_principal(role), "runs.trigger", _telemetry=False)
    assert decision.legacy_allow and decision.parameterized_allow, decision


@pytest.mark.parametrize("role", ["hr.approver", "hr.auditor"])
def test_read_or_approve_hr_roles_still_cannot_start_runs(role):
    decision = authorize(_principal(role), "runs.trigger", _telemetry=False)
    assert not decision.legacy_allow and not decision.parameterized_allow, decision


def _run_status(*roles: str) -> tuple[int, dict]:
    app.dependency_overrides[current_principal] = lambda: _principal(*roles)
    client = TestClient(app, raise_server_exceptions=False)
    r = client.post("/v2/workflows/wf_does_not_exist_2708/run", json={"inputs": {}})
    try:
        body = r.json()
    except ValueError:
        body = {}
    return r.status_code, body


def test_hr_operator_passes_the_run_gate_on_the_portal_route():
    # The gate passes, so the request reaches the workflow lookup (unknown id) —
    # anything but the permission-gate 403 is the point here.
    status, body = _run_status("hr.operator", "hr.lead", "hr.approver", "hr.auditor")
    assert not (status == 403 and body.get("permission") == "runs.trigger"), (status, body)


def test_hr_auditor_alone_is_still_denied_by_the_run_gate():
    # kb-chat-intent-access R-9: the run gate is decided on the ROW
    # (``membership_access.may_trigger``), so an unknown workflow is 404 for everyone and
    # never a started run; without ``runs.trigger`` every implicit branch stays closed.
    from services.runtime.workers.membership_access import may_trigger

    status, _body = _run_status("hr.auditor")
    assert status in (403, 404), status
    for row in ({"worker_id": "", "tenant_id": "long_chau"},
                {"worker_id": "wk_x", "tenant_id": "long_chau", "ephemeral": True}):
        decision = may_trigger(None, _principal("hr.auditor"), row)
        assert not decision.allowed and decision.via == "no_permission", decision
