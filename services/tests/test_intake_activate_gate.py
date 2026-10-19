"""An intake-built HITL / policy gate must survive activate (DB-free).

``POST /intake/confirm`` persists ``current_graph`` through ``session_blobs_from_definition``;
``POST /activate`` recompiles it with ``spec_workflow.build_workflow_definition``. A gate step
has no skill spec, so the bridge used to stamp it ``stepType: "transform"`` — activate then
compiled it to a ``noop`` and the published workflow ran straight past the approval (seen on
ci: the overtime team's ``gate_exceptions`` let the report out with 11 unconfirmed exceptions).
"""

from services.api._intake_activate_bridge import session_blobs_from_definition
from services.runtime.ai.spec_workflow import build_workflow_definition

DEFINITION = {
    "steps": [
        {"id": "gate_exceptions", "type": "approval", "title": "Xác nhận ngoại lệ",
         "approver_role": "Leader", "guard": "check_exceptions_summary.exceptions > 0"},
        {"id": "policy_check", "type": "governance_gate", "title": "Kiểm tra chính sách",
         "policy": "finance_resubmit_v1", "action": "submit", "depends_on": ["gate_exceptions"]},
    ],
}


def _published_steps() -> dict[str, dict]:
    blobs = session_blobs_from_definition(DEFINITION, analysis_hash=None)
    published = build_workflow_definition(
        blobs["current_graph"], blobs["skill_specs"], workflow_id="wf_test", name="Tăng ca",
    )
    return {step["id"]: step for step in published["steps"]}


def test_approval_step_stays_an_approval_with_its_role_and_guard_after_activate():
    gate = _published_steps()["gate_exceptions"]
    assert gate["type"] == "approval", "the HITL gate was compiled away"
    assert gate["approver_role"] == "Leader"
    assert gate["guard"] == "check_exceptions_summary.exceptions > 0"


def test_governance_gate_keeps_its_policy_and_action_after_activate():
    step = _published_steps()["policy_check"]
    assert step["type"] == "governance_gate"
    assert step["policy"] == "finance_resubmit_v1" and step["action"] == "submit"
    assert step["depends_on"] == ["gate_exceptions"]


def test_graph_node_carries_the_gate_kind_for_the_canvas():
    nodes = {n["id"]: n for n in session_blobs_from_definition(DEFINITION, analysis_hash=None)["current_graph"]["nodes"]}
    assert nodes["gate_exceptions"]["type"] == "approval"
    assert nodes["gate_exceptions"]["data"]["approverRole"] == "Leader"
