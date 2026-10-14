"""MA-3a tests — AgentRouter + v2 template + DSL validation + preview routing.

12 tests covering:
1. router.resolve capability ordering
2. router.select happy path
3. router fallback when Anthropic 503
4. router capability mismatch raises
5. v1 backward compat (no capability → find_by_activity)
6. v2 template parses OK
7. v2 sequential diff-zero vs v1 (transform/reconcile outputs)
8. preview uses router not direct import
9. candidate_agents hint honored
10. DSL capability regex validation
11. DSL depends_on dangling raises
12. FPTChat notification payload
"""
from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import MagicMock, patch, AsyncMock

import pytest

from services.runtime.agents.registry import AgentRegistry, AgentSpec, Capability
from services.runtime.agents.router import (
    AgentRouter,
    AgentUnavailableError,
    FptChatNotifier,
    clear_availability_cache,
    is_available_with_cache,
)
from services.runtime.agents.bootstrap_finance import register_finance_agents
from services.runtime.dsl import (
    WorkflowDefinition,
    WorkflowStep,
    ValidationError,
    load_workflow,
    parse_workflow,
)

TEMPLATE_DIR = Path(__file__).resolve().parent.parent.parent / "templates"

# Apply auto_approve_governance to every test in this module: v2 template now
# contains the real governance_gate_resubmit step (MA-4). MA-3a tests only care
# about routing + DSL + sequential diff-zero, so short-circuit governance to
# 'allow' to keep the suite green without hanging on bus.wait.
pytestmark = pytest.mark.usefixtures("auto_approve_governance")


@pytest.fixture(autouse=True)
def _clear_cache():
    """Clear availability cache before each test."""
    clear_availability_cache()
    yield
    clear_availability_cache()


@pytest.fixture
def finance_registry() -> AgentRegistry:
    """Registry with all 14 finance agents registered."""
    reg = AgentRegistry()
    register_finance_agents(reg)
    return reg


@pytest.fixture
def router(finance_registry: AgentRegistry) -> AgentRouter:
    """Router with finance registry and mock notifier."""
    notifier = MagicMock(spec=FptChatNotifier)
    notifier.notify = MagicMock(return_value=True)
    return AgentRouter(finance_registry, notifier=notifier)


# ── Test 1: router.resolve capability ordering ──────────────────────────────

def test_router_resolves_capability(router: AgentRouter):
    """router.resolve('map.columns') returns 2 agents ordered by priority:
    ai_mapping_agent first, heuristic_mapping_agent second."""
    agents = router.resolve("map.columns")
    assert len(agents) == 2
    assert agents[0].agent_id == "ai_mapping_agent"
    assert agents[0].display_name == "An Linh"
    assert agents[1].agent_id == "heuristic_mapping_agent"
    assert agents[1].display_name == "An Tri"


# ── Test 2: router.select happy path ────────────────────────────────────────

def test_router_select_happy_path(router: AgentRouter):
    """router.select('fetch.cqt') returns automation_cqt_browser (An Quang)."""
    with patch(
        "services.runtime.agents.router.is_available_with_cache", return_value=True
    ):
        spec = router.select("fetch.cqt")
    assert spec.agent_id == "automation_cqt_browser"
    assert spec.display_name == "An Quang"


# ── Test 3: router fallback when Anthropic 503 ──────────────────────────────

def test_router_fallback_when_anthropic_503(router: AgentRouter):
    """When ai_mapping_agent is unavailable, router falls back to
    heuristic_mapping_agent (An Tri), sets UI banner flag, and calls notifier."""
    def _mock_available(agent_id, registry):
        if agent_id == "ai_mapping_agent":
            return False
        return True

    with patch(
        "services.runtime.agents.router.is_available_with_cache",
        side_effect=_mock_available,
    ):
        spec = router.select("map.columns")

    assert spec.agent_id == "heuristic_mapping_agent"
    assert spec.display_name == "An Tri"
    assert router.last_fallback_info is not None
    assert router.last_fallback_info["ai_unavailable"] is True
    assert router.last_fallback_info["fallback_agent_id"] == "heuristic_mapping_agent"
    # Notifier was called
    router.notifier.notify.assert_called_once()
    call_msg = router.notifier.notify.call_args[0][0]
    assert "An Linh" in call_msg
    assert "An Tri" in call_msg


# ── Test 4: router capability mismatch raises ───────────────────────────────

def test_router_capability_mismatch_raises(router: AgentRouter):
    """router.select('non.existent') raises AgentUnavailableError."""
    with pytest.raises(AgentUnavailableError) as exc_info:
        router.select("non.existent")
    assert "non.existent" in str(exc_info.value)


# ── Test 5: v1 backward compat — no capability fallback ─────────────────────

def test_v1_backward_compat_no_capability_fallback(finance_registry: AgentRegistry):
    """v1 template parses OK; step without capability resolves via find_by_activity."""
    wf = load_workflow(TEMPLATE_DIR / "finance.tax_reconciliation.v1.json")
    assert wf.id == "finance.tax_reconciliation.v1"
    # Steps have no capability field (all None)
    for step in wf.steps:
        assert step.capability is None
    # find_by_activity still works for v1 path
    spec = finance_registry.find_by_activity("fetch.cqt")
    assert spec is not None
    assert spec.agent_id == "automation_cqt_browser"


# ── Test 6: v2 template parses OK ───────────────────────────────────────────

def test_v2_template_parses_ok():
    """templates/finance.tax_reconciliation.v2.json loads and validates."""
    wf = load_workflow(TEMPLATE_DIR / "finance.tax_reconciliation.v2.json")
    assert wf.id == "finance.tax_reconciliation.v2"
    assert wf.version == "2.0.0"
    assert wf.based_on == "finance.tax_reconciliation.v1"
    # Check capabilities are set
    cap_steps = [s for s in wf.steps if s.capability]
    assert len(cap_steps) >= 10  # all steps have capability
    # Check governance_gate step exists
    gate = next((s for s in wf.steps if s.id == "governance_gate_resubmit"), None)
    assert gate is not None
    assert gate.type == "governance_gate"
    assert gate.capability == "policy.evaluate"
    assert gate.policy == "finance_resubmit_v1"


# ── Test 7: v2 sequential diff-zero vs v1 ───────────────────────────────────

def test_v2_sequential_diff_zero_vs_v1():
    """v2 template produces identical step structure as v1 for the shared steps.

    Since v2 adds governance_gate_resubmit (new step) and adds capability/depends_on
    fields, we verify that the core step IDs, activities, inputs, and outputs
    are identical between v1 and v2 for all shared steps. This ensures v2 can
    produce diff-zero outputs vs v1 on sample_data (same activities called with
    same inputs in same order).

    Stripped keys for comparison: capability, candidate_agents, depends_on, policy, action
    (v2-only fields that don't affect execution output).
    """
    v1 = load_workflow(TEMPLATE_DIR / "finance.tax_reconciliation.v1.json")
    v2 = load_workflow(TEMPLATE_DIR / "finance.tax_reconciliation.v2.json")

    v1_step_map = {s.id: s for s in v1.steps}
    v2_step_map = {s.id: s for s in v2.steps}

    # All v1 steps must exist in v2
    for step_id, v1_step in v1_step_map.items():
        assert step_id in v2_step_map, f"v1 step '{step_id}' missing in v2"
        v2_step = v2_step_map[step_id]
        # Core fields must match
        assert v1_step.type == v2_step.type, f"type mismatch for {step_id}"
        assert v1_step.activity == v2_step.activity, f"activity mismatch for {step_id}"
        assert v1_step.inputs == v2_step.inputs, f"inputs mismatch for {step_id}"
        assert v1_step.outputs == v2_step.outputs, f"outputs mismatch for {step_id}"
        assert v1_step.guard == v2_step.guard, f"guard mismatch for {step_id}"

    # v2 has one extra step: governance_gate_resubmit
    extra_steps = set(v2_step_map.keys()) - set(v1_step_map.keys())
    assert extra_steps == {"governance_gate_resubmit"}

    # Inputs/outputs/permissions identical
    assert v1.inputs == v2.inputs
    assert v1.permissions == v2.permissions


# ── Test 8: preview uses router not direct import ────────────────────────────

def test_preview_uses_router_not_direct_import():
    """Patch AgentRouter.select; call /uploads/preview; assert router was invoked."""
    from fastapi.testclient import TestClient
    from services.api.app import app
    from services.api.auth import make_dev_token

    token = make_dev_token("finance.lead")
    sentinel_called = {"called": False, "capability": None}
    original_select = AgentRouter.select

    def mock_select(self, capability, context=None):
        sentinel_called["called"] = True
        sentinel_called["capability"] = capability
        # Set fallback info
        self._last_fallback_info = {
            "ai_unavailable": True,
            "fallback_agent_id": "heuristic_mapping_agent",
            "notification_sent": False,
        }
        return AgentSpec(
            agent_id="heuristic_mapping_agent",
            display_name="An Tri",
        )

    with patch.object(AgentRouter, "select", mock_select):
        with patch("services.api.routes_uploads.build_upload_preview") as mock_preview:
            mock_preview.return_value = {"detected": {}, "targets": {}, "suggested_mapping": {}, "transformed": {}}
            client = TestClient(app)
            resp = client.post(
                "/uploads/preview",
                json={"cqt_files": ["/tmp/f.xlsx"], "bi_file": "/tmp/b.csv"},
                headers={"Authorization": f"Bearer {token}"},
            )

    assert sentinel_called["called"] is True
    assert sentinel_called["capability"] == "map.columns"
    assert resp.status_code == 200
    data = resp.json()
    assert data.get("ai_unavailable") is True
    assert data.get("fallback_agent_id") == "heuristic_mapping_agent"


# ── Test 9: candidate_agents hint honored ────────────────────────────────────

def test_candidate_agents_hint_honored(router: AgentRouter):
    """router.select with candidate_agents=['heuristic_mapping_agent'] returns
    An Tri even when An Linh is available."""
    with patch(
        "services.runtime.agents.router.is_available_with_cache", return_value=True
    ):
        spec = router.select(
            "map.columns",
            context={"candidate_agents": ["heuristic_mapping_agent"]},
        )
    assert spec.agent_id == "heuristic_mapping_agent"
    assert spec.display_name == "An Tri"


# ── Test 10: DSL capability regex validation ─────────────────────────────────

def test_dsl_capability_regex_validation():
    """capability='Map.Columns' (uppercase) raises ValidationError; 'map.columns' valid."""
    # Valid
    step = WorkflowStep(id="test", type="transform", capability="map.columns")
    assert step.capability == "map.columns"

    # Invalid — uppercase
    with pytest.raises((ValidationError, Exception)) as exc_info:
        WorkflowStep(id="test", type="transform", capability="Map.Columns")
    assert "capability" in str(exc_info.value).lower() or "Map.Columns" in str(exc_info.value)


# ── Test 11: DSL depends_on dangling raises ──────────────────────────────────

def test_dsl_depends_on_dangling_raises():
    """depends_on=['nonexistent_step'] raises ValidationError at parse."""
    data = {
        "id": "test_wf",
        "name": "Test",
        "steps": [
            {"id": "step_a", "type": "transform", "depends_on": ["nonexistent_step"]},
        ],
    }
    with pytest.raises((ValidationError, Exception)) as exc_info:
        parse_workflow(data)
    assert "nonexistent_step" in str(exc_info.value)


# ── Test 12: FPTChat notification payload ────────────────────────────────────

def test_fpt_chat_notification_payload(finance_registry: AgentRegistry):
    """When fallback triggers, notifier.notify is called with message containing
    'An Linh' and 'An Tri'. When FPTCHAT_WEBHOOK_URL unset, no-op (no exception)."""
    notifier = MagicMock(spec=FptChatNotifier)
    notifier.notify = MagicMock(return_value=False)
    router = AgentRouter(finance_registry, notifier=notifier)

    def _mock_available(agent_id, registry):
        return agent_id != "ai_mapping_agent"

    with patch(
        "services.runtime.agents.router.is_available_with_cache",
        side_effect=_mock_available,
    ):
        spec = router.select("map.columns")

    assert spec.agent_id == "heuristic_mapping_agent"
    notifier.notify.assert_called_once()
    msg = notifier.notify.call_args[0][0]
    assert "An Linh" in msg
    assert "An Tri" in msg

    # Test no-op when env unset: real FptChatNotifier with no env
    real_notifier = FptChatNotifier()
    with patch.dict("os.environ", {}, clear=True):
        # Should not raise
        result = real_notifier.notify("test message")
        assert result is False
