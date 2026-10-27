"""ER-2 run-option snapshot and Portal v2 opt-in contract."""
from __future__ import annotations

import pytest

from services.api._run_start_service import build_run_inputs
from services.api.routes_runs import RunExecutionOptions, RunRequest
from services.api.routes_v2_workflows import V2RunBody, v2_run_workflow


def test_run_request_defaults_projection_off_without_shared_model_state():
    first = RunRequest(workflow_id="wf-1", inputs={})
    second = RunRequest(workflow_id="wf-2", inputs={})

    assert first.execution_options.reconciliation_projection is False
    assert first.execution_options is not second.execution_options


def test_build_run_inputs_overwrites_untrusted_reserved_options_in_both_snapshots():
    supplied = {"_execution_options": {"reconciliation_projection": True}, "amount": 7}

    run_inputs, record_inputs = build_run_inputs(
        supplied,
        "tenant-a",
        {},
        execution_options={"reconciliation_projection": False},
    )

    expected = {"reconciliation_projection": False}
    assert run_inputs["_execution_options"] == expected
    assert record_inputs["_execution_options"] == expected
    assert run_inputs["_execution_options"] is not record_inputs["_execution_options"]
    assert supplied["_execution_options"] == {"reconciliation_projection": True}


def test_build_run_inputs_keeps_projection_option_in_runtime_and_record_snapshots():
    run_inputs, record_inputs = build_run_inputs(
        {},
        "tenant-a",
        {"session": "worker"},
        execution_options={"reconciliation_projection": True},
    )

    assert run_inputs["_execution_options"]["reconciliation_projection"] is True
    assert record_inputs["_execution_options"]["reconciliation_projection"] is True
    assert "_session_worker_map" in run_inputs
    assert "_session_worker_map" not in record_inputs


@pytest.mark.asyncio
async def test_v2_run_forces_trust_capabilities_without_accepting_client_option(monkeypatch):
    captured = {}

    async def fake_start_run(req, principal, creds=None):
        captured["request"] = req
        captured["principal"] = principal
        captured["creds"] = creds
        return {"run_id": "run-1"}

    import services.api.routes_runs as routes_runs
    import services.api.routes_workflows as routes_workflows

    monkeypatch.setattr(routes_runs, "start_run", fake_start_run)
    async def fake_get_workflow(_wf_id, _principal):
        return {"inputs": [{"name": "amount", "type": "number", "source": "user"}]}

    monkeypatch.setattr(routes_workflows, "get_workflow", fake_get_workflow)
    principal = object()
    bearer_creds = object()
    result = await v2_run_workflow("wf-1", V2RunBody(inputs={"amount": 7}), principal,
                                   bearer_creds)

    assert result == {"run_id": "run-1"}
    assert captured["principal"] is principal
    # mcp-aegis-jira-confluence stage 3: the requester's bearer reaches POST /runs, which
    # vaults it for the run and stamps the workflow's worker_id (runner_pat / user tools).
    assert captured["creds"] is bearer_creds
    assert captured["request"].inputs == {"amount": 7}
    # Portal v2 exposes BOTH trust surfaces (ER-2 reconciliation + ER-3
    # questions/answers), and ER-3 only projects questions when the run snapshot
    # carries both flags — so the facade opts into both. Engine defaults stay off.
    assert captured["request"].execution_options == RunExecutionOptions(
        reconciliation_projection=True, unverified_resolution=True
    )
    assert "execution_options" not in V2RunBody.model_fields  # client cannot supply it
