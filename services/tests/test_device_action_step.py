"""R-8 (spec mcp-enablement): an ``action`` step that fills in and submits a web form by
replaying a recording on the person's machine, then reads the result back.

The device-recording path (tax-reconciliation-onboarding R-5) is extended, not copied:
the op is the ``action`` skill's ``tool_call`` (ADR-0073) with ``source="recording"``,
the build compiles it to the SAME ``edge_dispatch`` / ``replay_web`` activity, and the
ONE gate (``tools/mcp_gate``) governs it like an MCP write.

Red when reverted:

* ``device_step.compile_device_action_steps`` dropped from ``build_workflow_definition``
  → the action stays an ``ai_generated`` step (``test_build_compiles_*``);
* ``mcp_gate._device_write_origin`` dropped from ``mcp_steps`` → a recorded submit with no
  approval builds and activates (``test_*_without_an_approval_*``);
* ``mcp_step.is_mcp_op`` treating every ``tool_call`` as MCP → the build fails "needs a
  non-empty 'server'" (``test_build_compiles_*``);
* ``replay_payload.result_fields_of`` / the ``expect_result`` wiring in ``edge_dispatch``
  → the job carries no ``result_fields`` and a submit with nothing to read back is queued
  (``test_dispatch_*``);
* ``device_result`` / the ``_record_outcome`` read-back → the step output has no
  ``account_id`` and a wrong read-back passes (``test_outcome_*``, ``test_parse_*``);
* the ``device_recording`` branch of ``_mcp_compose`` → the proposal is refused
  ("not in the tenant's tools") (``test_teach_*``);
* the ``params_tool_call_recording`` schema branch → the spec validator refuses the op.
"""
from __future__ import annotations

import asyncio
import hashlib
import json

import pytest
from temporalio.exceptions import ApplicationError

from services.runtime.activities import device_result
from services.runtime.activities import edge_dispatch as dispatch
from services.runtime.ai import _mcp_compose
from services.runtime.ai.device_step import (
    ACTION_JOB_LEVEL, DEVICE_RETRY_POLICY, compile_device_action_step,
    is_device_recording_op,
)
from services.runtime.ai.mcp_step import is_mcp_op
from services.runtime.ai.mcp_tool_choice import McpToolView
from services.runtime.ai.spec_workflow import build_workflow_definition
from services.runtime.ai.team_compose import compose_team_from_analysis
from services.runtime.devices import artifacts
from services.runtime.devices import jobs as jobs_module
from services.runtime.devices.replay_payload import ReplayPayloadError, result_fields_of
from services.runtime.tools.mcp_gate import (
    ERR_APPROVAL_REQUIRED, McpGateError, activation_block_reason, mcp_step_levels,
)
from services.tests._de_support import OWNER, TENANT, seed_device, seed_recording, seed_run

_NO_CODE_GEN = {"escape_hatch": False, "custom_python": None}
FORM_REC = "rec_ppxform01"
FORM_STEPS = [
    {"seq": 0, "action": "navigate", "url": "https://ppx.example.test/accounts/new"},
    {"seq": 1, "action": "input", "value": "${full_name}",
     "selectors": [{"strategy": "aria-label", "value": "Họ tên"}]},
    {"seq": 2, "action": "click", "selectors": [{"strategy": "text", "value": "Tạo tài khoản"}]},
    {"seq": 3, "action": "read_text", "result_field": "account_id",
     "selectors": [{"strategy": "data-testid", "value": "ppx-account-id"}]},
]


def _submit_op(recording_id: str = FORM_REC, **extra) -> dict:
    params = {"source": "recording", "access_method": "device_recording",
              "recording_id": recording_id, **extra}
    return {"id": "op_submit_0", "kind": "tool_call", "params": params}


def _spec(skill_id: str, skill_type: str, ops: list[dict], outputs: list[str]) -> dict:
    return {"skill_id": skill_id, "name": skill_id, "skill_type": skill_type, "mission": "m",
            "inputs": [], "outputs": [{"name": o, "type": "structured_data"} for o in outputs],
            "operations": ops, "acceptance_criteria": [], "code_gen": dict(_NO_CODE_GEN),
            "version": 1}


def _team(*, with_approval: bool = True) -> tuple[dict, list[dict]]:
    """read (MCP) → [approval] → submit (recording) → notify."""
    read = _spec("doc_nhan_su", "fetch", [{"id": "op_read", "kind": "fetch", "params": {
        "source": "mcp", "server": "inside", "tool": "new_hires",
        "arguments": {"from": "{{runtime.from}}"}}}], ["doc_nhan_su_data"])
    submit = _spec("act_ppx", "action",
                   [_submit_op(dynamic_params={"full_name": "${doc_nhan_su.next.full_name}"})],
                   ["act_ppx_result"])
    nodes = [{"id": "doc_nhan_su", "type": "fetch", "data": {"label": "Đọc"}},
             {"id": "act_ppx", "type": "action", "data": {"label": "Tạo tài khoản"}},
             {"id": "notify_0", "type": "notify", "data": {"label": "Báo"}}]
    edges = [{"source": "act_ppx", "target": "notify_0"}]
    if with_approval:
        nodes.insert(1, {"id": "gate_0_approval", "type": "approval",
                         "data": {"label": "Duyệt", "approverRole": "hr.lead"}})
        edges += [{"source": "doc_nhan_su", "target": "gate_0_approval"},
                  {"source": "gate_0_approval", "target": "act_ppx"}]
    else:
        edges.append({"source": "doc_nhan_su", "target": "act_ppx"})
    return {"nodes": nodes, "edges": edges}, [read, submit]


def _step(definition: dict, step_id: str) -> dict:
    return next(s for s in definition["steps"] if s["id"] == step_id)


# ── op shape + compile ──────────────────────────────────────────────────────


def test_a_recorded_submit_is_a_device_op_and_not_an_mcp_op():
    op = _submit_op()
    assert is_device_recording_op(op) is True
    assert is_mcp_op(op) is False
    assert is_mcp_op({"kind": "tool_call", "params": {"server": "inside", "tool": "x"}}) is True


def test_the_spec_validator_accepts_the_recording_shape_and_refuses_a_mix():
    from services.runtime.specs.validator import validate_skill_spec

    good = validate_skill_spec(_spec("act_ppx", "action", [_submit_op()], ["act_ppx_result"]))
    assert good.ok, [str(e) for e in good.errors]
    mixed = validate_skill_spec(
        _spec("act_ppx", "action", [_submit_op(server="inside")], ["act_ppx_result"]))
    assert not mixed.ok


def test_build_compiles_the_submit_to_one_edge_dispatch_step_under_its_own_id():
    graph, specs = _team()
    definition = build_workflow_definition(graph, specs, workflow_id="wf_r8", name="r8")
    step = _step(definition, "act_ppx")
    assert step["type"] == "activity" and step["activity"] == "edge_dispatch"
    assert step["inputs"] == {
        "kind": "replay_web", "recording_id": FORM_REC, "step_id": "act_ppx",
        "level": ACTION_JOB_LEVEL, "expect": "result", "filename": "result.json",
        "content_type": "application/json",
        "dynamic_params": {"full_name": "${doc_nhan_su.next.full_name}"},
        # teach-recorded R-20a: a one-shot browser job runs in the person's own profile.
        "profile": {"mode": "default", "key": None, "label": None},
    }
    assert step["retry_policy"] == DEVICE_RETRY_POLICY
    assert step["device_for"]["op_kind"] == "tool_call"
    assert step["device_for"]["skill_type"] == "action"
    assert step["depends_on"] == ["gate_0_approval"]
    assert not any(s["id"].endswith("__device") for s in definition["steps"])
    assert _step(definition, "doc_nhan_su")["activity"] == "mcp_call"


def test_compile_refuses_a_submit_that_is_not_its_skill_s_only_op_or_not_an_action():
    two = {"id": "s", "type": "ai_generated", "config": {"skill_spec": _spec(
        "s", "action", [_submit_op(), {"id": "x", "kind": "transform", "params": {}}], [])}}
    with pytest.raises(ValueError, match="only operation"):
        compile_device_action_step(two)
    wrong = {"id": "s", "type": "ai_generated",
             "config": {"skill_spec": _spec("s", "fetch", [_submit_op()], [])}}
    with pytest.raises(ValueError, match="belongs to skill_type 'action'"):
        compile_device_action_step(wrong)
    blank = {"id": "s", "type": "ai_generated",
             "config": {"skill_spec": _spec("s", "action", [_submit_op(recording_id=" ")], [])}}
    with pytest.raises(ValueError, match="no recording_id"):
        compile_device_action_step(blank)


# ── the ONE gate ────────────────────────────────────────────────────────────


def test_a_submit_without_an_approval_does_not_build():
    graph, specs = _team(with_approval=False)
    with pytest.raises(McpGateError) as excinfo:
        build_workflow_definition(graph, specs, workflow_id="wf_r8n", name="r8")
    assert excinfo.value.code == ERR_APPROVAL_REQUIRED
    assert "act_ppx" in str(excinfo.value)


def test_a_definition_without_an_approval_is_blocked_at_activation_too():
    """The activate / publish form of the gate (hand-edited definition, no build)."""
    graph, specs = _team()
    definition = build_workflow_definition(graph, specs, workflow_id="wf_r8a", name="r8")
    assert mcp_step_levels(definition)["act_ppx"] == "L3"
    assert activation_block_reason(definition, tenant_id=TENANT, store=None) is None
    stripped = {**definition, "steps": [
        {**s, "depends_on": ["doc_nhan_su"]} if s["id"] == "act_ppx" else s
        for s in definition["steps"] if s["id"] != "gate_0_approval"]}
    reason = activation_block_reason(stripped, tenant_id=TENANT, store=None)
    assert reason and reason.startswith(ERR_APPROVAL_REQUIRED)


def test_a_device_download_is_not_governed_as_a_write():
    step = {"id": "tai__device", "activity": "edge_dispatch",
            "device_for": {"step_id": "tai", "op_id": "op"}, "inputs": {}}
    assert mcp_step_levels({"steps": [step]}) == {}


# ── Dạy việc proposes it ────────────────────────────────────────────────────

ONBOARD = McpToolView(
    "mcp:inside.onboarding_update", "inside", "onboarding_update", "Cập nhật onboarding",
    "write", "L3", {"type": "object", "required": ["employee_id"],
                    "properties": {"employee_id": {"type": "string"}}})


def _analysis(actions: list[dict]) -> dict:
    return {"summary": "Onboarding", "data_sources": [], "system_actions": actions,
            "human_gates": [{"role": "HR lead", "required_action": "duyệt"}],
            "business_rules": [], "decision_points": [], "detailed_operations": []}


FORM_ACTION = {"access_method": "device_recording", "name": "Tạo tài khoản PPX",
               "description": "Tạo tài khoản PPX cho nhân sự mới",
               "target_url": "https://ppx.example.test/accounts/new",
               "fixed_params": {"department": "Kế toán"}}


def test_teach_proposes_a_recorded_submit_behind_the_approval_without_reading_the_catalog(
        monkeypatch):
    def loader(_tenant):
        raise AssertionError("a recorded form needs no tool catalog")

    monkeypatch.setattr(_mcp_compose, "load_tenant_mcp_tools", loader)
    result = compose_team_from_analysis(_analysis([FORM_ACTION]), tenant_id="t1")
    assert result["ok"], result.get("issues")
    cards = result["data"]["skills"]
    assert [c["skill_type"] for c in cards] == ["approval", "action", "notify"]
    card = cards[1]
    assert card["config_draft"]["step_key"] == card["skill_spec"]["skill_id"]
    assert card["config_draft"]["access_method"] == "device_recording"
    assert "tool" not in card["config_draft"]
    op = card["skill_spec"]["operations"][0]
    assert op["kind"] == "tool_call"
    assert op["params"] == {"source": "recording", "access_method": "device_recording",
                            "recording_id": f"rec_pending_{card['skill_spec']['skill_id']}",
                            "dynamic_params": {"department": "Kế toán"},
                            "target_url": "https://ppx.example.test/accounts/new"}
    graph = result["data"]["current_graph"]
    definition = build_workflow_definition(
        {"nodes": graph["nodes"], "edges": graph["edges"]}, result["data"]["skill_specs"],
        workflow_id="wf_t8", name="t")
    step = _step(definition, card["id"])
    assert step["activity"] == "edge_dispatch" and step["inputs"]["expect"] == "result"


def test_teach_mixes_a_recorded_submit_with_an_mcp_write(monkeypatch):
    monkeypatch.setattr(_mcp_compose, "load_tenant_mcp_tools",
                        lambda _t: {ONBOARD.name: ONBOARD})
    result = compose_team_from_analysis(_analysis([
        FORM_ACTION, {"tool": ONBOARD.name, "description": "Cập nhật onboarding"}]),
        tenant_id="t1")
    assert result["ok"], result.get("issues")
    assert [c["skill_type"] for c in result["data"]["skills"]] == [
        "approval", "action", "action", "notify"]


# ── dispatch: the job carries the read-back contract ────────────────────────


@pytest.fixture
def no_wait(monkeypatch):
    monkeypatch.setattr(dispatch, "MAX_WAIT_SECONDS", 0)
    monkeypatch.setattr(dispatch, "POLL_INTERVAL_SECONDS", 0.01)


def _seed_form(pg_store, steps=None, recording_id=FORM_REC) -> None:
    with pg_store._conn() as c:
        seed_recording(pg_store, c, recording_id=recording_id, steps=steps or FORM_STEPS,
                       target_url="https://ppx.example.test/accounts/new")


def _submit(pg_store, run_id: str, **extra):
    ctx = {"store": pg_store, "run_id": run_id, "vars": {}, "inputs": {}}
    inputs = {"kind": "replay_web", "recording_id": FORM_REC, "step_id": "act_ppx",
              "level": ACTION_JOB_LEVEL, "expect": "result", "filename": "result.json",
              "content_type": "application/json", "_run_id": run_id,
              "dynamic_params": {"full_name": "Nguyễn Văn Thử"}} | extra
    return asyncio.run(dispatch.edge_dispatch(ctx, **inputs))


def _payload(pg_store, run_id: str) -> dict | None:
    with pg_store._conn() as c:
        job = jobs_module.job_for_step(pg_store, c, run_id=run_id, step_id="act_ppx")
    if job is None:
        return None
    return json.loads(job["payload"]) if isinstance(job["payload"], str) else job["payload"]


def test_dispatch_sends_the_form_job_at_l3_with_its_result_fields(pg_store, no_wait):
    _seed_form(pg_store)
    seed_run(pg_store, run_id="run_r8_ok", initiator=f"user:{OWNER}")
    with pytest.raises(dispatch.EdgeStepWaiting):
        _submit(pg_store, "run_r8_ok")
    payload = _payload(pg_store, "run_r8_ok")
    assert payload["level"] == 3 and payload["kind"] == "replay_web"
    assert payload["result_fields"] == ["account_id"]
    assert payload["steps"][1]["value"] == "${full_name}"
    assert payload["dynamic_params"] == {"full_name": "Nguyễn Văn Thử"}
    assert payload["upload"]["object_key"].endswith("/act_ppx/result.json")
    assert "expect" not in payload  # engine control, never sent to the laptop


def test_dispatch_refuses_a_submit_recording_that_reads_nothing_back(pg_store, no_wait):
    _seed_form(pg_store, steps=FORM_STEPS[:3])
    seed_run(pg_store, run_id="run_r8_noread", initiator=f"user:{OWNER}")
    with pytest.raises(ApplicationError) as excinfo:
        _submit(pg_store, "run_r8_noread")
    assert excinfo.value.non_retryable is True
    assert excinfo.value.details == ("recording_no_result",)
    assert _payload(pg_store, "run_r8_noread") is None


def test_dispatch_refuses_a_download_recording_that_reads_text(pg_store, no_wait):
    _seed_form(pg_store)
    seed_run(pg_store, run_id="run_r8_dl", initiator=f"user:{OWNER}")
    with pytest.raises(ApplicationError) as excinfo:
        _submit(pg_store, "run_r8_dl", expect=None, filename="x.xlsx", content_type=None)
    assert excinfo.value.details == ("recording_invalid",)


@pytest.mark.parametrize("fields, reason", [
    ([], "recording_no_result"),
    (["status"], "recording_invalid"),          # shadows an edge_dispatch output
    (["a", "a"], "recording_invalid"),          # duplicate
])
def test_result_fields_of_holds_the_recording_to_the_contract(fields, reason):
    steps = [{"seq": i, "action": "read_text", "result_field": f} for i, f in enumerate(fields)]
    with pytest.raises(ReplayPayloadError) as excinfo:
        result_fields_of(steps, recording_id="r", expect_result=True)
    assert excinfo.value.reason == reason


# ── outcome: the read-back becomes the step's output ────────────────────────


def test_outcome_returns_the_read_back_flattened(pg_store, no_wait, monkeypatch):
    _seed_form(pg_store)
    seed_run(pg_store, run_id="run_r8_done", initiator=f"user:{OWNER}")
    device_id = seed_device(pg_store)
    with pytest.raises(dispatch.EdgeStepWaiting):
        _submit(pg_store, "run_r8_done")
    body = json.dumps({"account_id": "PPX-0001"}).encode()
    with pg_store._conn() as c:
        job = jobs_module.lease_next(pg_store, c, device_id=device_id, lease_id="l1")
        assert job is not None and job["step_id"] == "act_ppx"
        key = _payload(pg_store, "run_r8_done")["upload"]["object_key"]
        jobs_module.report(pg_store, c, job_id=job["job_id"], device_id=device_id,
                           status="succeeded", seq=1, result_ref={
                               "object_key": key, "sha256": hashlib.sha256(body).hexdigest(),
                               "bytes": len(body)})
        c.commit()
    monkeypatch.setattr(artifacts, "_stored_size", lambda _key: len(body))
    monkeypatch.setattr(device_result, "_read_object", lambda _key: body)

    out = _submit(pg_store, "run_r8_done")
    assert out["ok"] is True and out["status"] == "succeeded"
    assert out["result"] == {"account_id": "PPX-0001"}
    assert out["account_id"] == "PPX-0001"


@pytest.mark.parametrize("raw, match", [
    (b"not json", "JSON"),
    (b"[1]", "đối tượng"),
    (json.dumps({}).encode(), "thiếu"),
    (json.dumps({"account_id": "x", "extra": "y"}).encode(), "thừa"),
    (json.dumps({"account_id": "  "}).encode(), "không rỗng"),
    (json.dumps({"account_id": 7}).encode(), "không rỗng"),
    (b"{" + b" " * (device_result.MAX_RESULT_BYTES + 1) + b"}", "vượt"),
])
def test_parse_refuses_a_read_back_that_breaks_the_contract(raw, match):
    with pytest.raises(ApplicationError, match=match) as excinfo:
        device_result.parse_result(raw, expected_fields=["account_id"])
    assert excinfo.value.non_retryable is True
    assert excinfo.value.type == "EdgeResultInvalid"


def test_parse_trims_and_keeps_the_declared_order():
    assert device_result.parse_result(
        json.dumps({"b": " 2 ", "a": "1"}).encode(), expected_fields=["a", "b"]) == {
            "a": "1", "b": "2"}


# ── the T-8 lane's fixtures stay in step with the composer ──────────────────


def test_the_onboarding_lane_double_compiles_to_the_golden_s_steps(monkeypatch):
    """``scripts/e2e/fixtures/mcp_onboarding`` is graded on kind, where a drift costs a
    deploy to find; pin it here: the analysis double, composed against the mock Inside
    catalog, builds exactly the steps (ids, activities) the golden names."""
    from pathlib import Path

    root = Path(__file__).resolve().parents[2]
    fixtures = root / "scripts" / "e2e" / "fixtures" / "mcp_onboarding"
    catalog = json.loads((root / "tools" / "mcp_mock" / "fixtures" / "inside.json").read_text())
    views = {f"mcp:inside.{t['name']}": McpToolView(
        f"mcp:inside.{t['name']}", "inside", t["name"], t["description"], t["effects"],
        t["delegation_level"], t["input_schema"]) for t in catalog["tools"]}
    monkeypatch.setattr(_mcp_compose, "load_tenant_mcp_tools", lambda _t: views)
    result = compose_team_from_analysis(
        json.loads((fixtures / "analysis.json").read_text()), tenant_id=TENANT)
    assert result["ok"], result.get("issues")
    graph = result["data"]["current_graph"]
    definition = build_workflow_definition(
        {"nodes": graph["nodes"], "edges": graph["edges"]}, result["data"]["skill_specs"],
        workflow_id="wf_onb", name="onb")
    golden = json.loads((fixtures / "golden.json").read_text())
    assert [s["id"] for s in definition["steps"]] == list(golden["steps"])
    by_id = {s["id"]: s for s in definition["steps"]}
    assert [by_id[k].get("activity") for k in golden["steps"]] == [
        "mcp_call", None, "edge_dispatch", "mcp_call",
        "notify_send"]  # teach-recorded-workflow-e2e D-12: notify sends (was noop, TD-0662)
    assert [i["name"] for i in definition["inputs"]] == list(golden["run_inputs"])
