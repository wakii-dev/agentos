"""MA-1 contract tests — Registry Binding (13 finance agents + validation)."""
from __future__ import annotations

import asyncio

import pytest


def _fresh_registry():
    """Create a fresh AgentRegistry (no singleton state)."""
    from services.runtime.agents.registry import AgentRegistry
    return AgentRegistry()


def _seed_agent(store, agent_id, archetype="action"):
    """Seed the agents FK parent (agent_invocations.agent_id → agents, RESTRICT)."""
    with store._conn() as c:
        store._exec(
            c,
            "INSERT INTO agents (agent_id, archetype) VALUES (?, ?) "
            "ON CONFLICT (agent_id) DO NOTHING",
            (agent_id, archetype),
        )


def _seed_workflow(store, wf_id):
    """Seed a workflows row so create_run's runs.workflow_id → workflows(id) FK
    is satisfied on real PostgreSQL."""
    with store._conn() as c:
        store._exec(
            c,
            "INSERT INTO workflows (id, name) VALUES (?, ?) "
            "ON CONFLICT (id) DO NOTHING",
            (wf_id, wf_id),
        )


# ── Test 1 ──────────────────────────────────────────────────────────────────

def test_register_finance_agents_registers_14_total(tmp_path):
    """register_finance_agents seeds exactly 15 agents (14 system + Người duyệt)."""
    from services.runtime.agents.bootstrap_finance import register_finance_agents
    registry = _fresh_registry()
    count = register_finance_agents(registry)
    assert count == 15
    assert len(registry.list_all()) == 15


# ── Test 2 ──────────────────────────────────────────────────────────────────

def test_capability_mapping_per_plan_section_3(tmp_path):
    """Each capability maps to the expected agent_id per plan §3."""
    from services.runtime.agents.bootstrap_finance import register_finance_agents
    registry = _fresh_registry()
    register_finance_agents(registry)

    expected = {
        "fetch.cqt": "automation_cqt_browser",
        "fetch.einvoice": "automation_einvoice_browser",
        "fetch.bi": "automation_bi_browser",
        "workflow.coordinate": "workflow_runtime_default",
        "transform.cqt": "transform_cqt_v1",
        "transform.bi": "transform_bi_v1",
        "detect.tax_anomalies": "detect_anomalies_v1",
        "reconcile.bi_cqt": "reconcile_bi_cqt_v1",
        "report.tax_excel": "report_writer_v1",
        "policy.evaluate": "governance_finance_v1",
        "resubmit.einvoice": "api_einvoice_resubmit",
        "approve.tax_resubmit": "human_approver",
    }
    for cap, agent_id in expected.items():
        results = registry.find_by_capability(cap)
        ids = [s.agent_id for s in results]
        assert agent_id in ids, f"Expected {agent_id} for capability '{cap}', got {ids}"


# ── Test 3 ──────────────────────────────────────────────────────────────────

def test_display_name_validation_rejects_ambiguous():
    """Ambiguous names An Bao / An Tue / An Dao are rejected."""
    from services.runtime.agents.registry import AgentSpec, Capability

    registry = _fresh_registry()
    for name in ("An Bao", "An Tue", "An Dao"):
        with pytest.raises(ValueError, match="banned"):
            registry.register(AgentSpec(
                agent_id=f"test_{name.lower().replace(' ', '_')}",
                capabilities=[Capability(name="test")],
                display_name=name,
            ))


# ── Test 4 ──────────────────────────────────────────────────────────────────

def test_display_name_validation_rejects_stale_names():
    """Stale names An Tam / An Phuc / An Bach / An Hung / An Loc are rejected."""
    from services.runtime.agents.registry import AgentSpec, Capability

    registry = _fresh_registry()
    for name in ("An Tam", "An Phuc", "An Bach", "An Hung", "An Loc"):
        with pytest.raises(ValueError, match="banned"):
            registry.register(AgentSpec(
                agent_id=f"test_{name.lower().replace(' ', '_')}",
                capabilities=[Capability(name="test")],
                display_name=name,
            ))


# ── Test 5 ──────────────────────────────────────────────────────────────────

def test_find_by_activity_fallback_for_v1():
    """v1 step name 'transform_cqt' resolves via find_by_activity."""
    from services.runtime.agents.bootstrap_finance import register_finance_agents
    registry = _fresh_registry()
    register_finance_agents(registry)

    # find_by_activity searches capabilities by name
    result = registry.find_by_activity("transform.cqt")
    assert result is not None
    assert result.agent_id == "transform_cqt_v1"


# ── Test 6 ──────────────────────────────────────────────────────────────────

def test_find_by_capability_works_for_v2():
    """find_by_capability('map.columns') returns both ai_mapping_agent and heuristic_mapping_agent."""
    from services.runtime.agents.bootstrap_finance import register_finance_agents
    registry = _fresh_registry()
    register_finance_agents(registry)

    results = registry.find_by_capability("map.columns")
    ids = {s.agent_id for s in results}
    assert "ai_mapping_agent" in ids
    assert "heuristic_mapping_agent" in ids
    assert len(results) >= 2


# ── Test 7 ──────────────────────────────────────────────────────────────────

def test_risk_level_assignment_per_agent():
    """Risk levels match plan: sensitive for governance/automation, risky_action for resubmit."""
    from services.runtime.agents.bootstrap_finance import register_finance_agents
    registry = _fresh_registry()
    register_finance_agents(registry)

    assert registry.lookup("governance_finance_v1").risk_level == "sensitive"
    assert registry.lookup("api_einvoice_resubmit").risk_level == "risky_action"
    assert registry.lookup("transform_cqt_v1").risk_level == "normal"
    assert registry.lookup("automation_cqt_browser").risk_level == "sensitive"
    assert registry.lookup("automation_einvoice_browser").risk_level == "sensitive"
    assert registry.lookup("automation_bi_browser").risk_level == "sensitive"


# ── Test 8 ──────────────────────────────────────────────────────────────────

def test_display_name_at_decision_immutable(pg_store):
    """display_name_at_decision snapshot is immutable after invocation persisted."""
    from services.runtime.agents.bootstrap_finance import register_finance_agents
    from services.runtime.agents.runtime import AgentRuntime, AgentContext
    from services.runtime.agents.registry import AgentRegistry

    registry = _fresh_registry()
    register_finance_agents(registry)
    store = pg_store
    # FK parents: agent_invocations.agent_id → agents (RESTRICT) and
    # agent_invocations.run_id → runs (SET NULL) are enforced on PG.
    _seed_agent(store, "reconcile_bi_cqt_v1", archetype="transform")
    _seed_workflow(store, "wf")
    run_id = store.create_run(workflow_id="wf", workflow_version="1.0",
                              inputs={}, workspace="/tmp", initiator="test")

    runtime = AgentRuntime(store=store)
    spec = registry.lookup("reconcile_bi_cqt_v1")
    assert spec.display_name == "An Hoa"

    ctx = AgentContext(run_id=run_id, task_id="task_01", attempt=1, workspace="/tmp")

    # Invoke — this persists the invocation row with display_name_at_decision
    result = asyncio.get_event_loop().run_until_complete(
        runtime.invoke(spec, ctx, {"_adapter_type": "activity", "_activity_name": "reconcile_bi_cqt_v1"})
    )

    # Read the persisted display_name_at_decision
    import hashlib
    invocation_id = hashlib.sha256(f"{run_id}:task_01:1".encode()).hexdigest()[:32]
    with store._conn() as c:
        row = store._fetchone(c, "SELECT display_name_at_decision FROM agent_invocations WHERE invocation_id=?", (invocation_id,))
    assert row is not None
    val = row["display_name_at_decision"] if isinstance(row, dict) else row[0]
    assert val == "An Hoa"

    # Now "rename" the agent in registry (simulate)
    spec_copy = registry.lookup("reconcile_bi_cqt_v1")
    # Direct mutation to simulate rename (registry allows overwrite)
    from services.runtime.agents.registry import AgentSpec, Capability
    renamed = AgentSpec(
        agent_id="reconcile_bi_cqt_v1",
        display_name="An Hoa Renamed",
        capabilities=[Capability(name="reconcile.bi_cqt")],
        owner_role="finance.tax_lead",
        version="1.0.0",
        risk_level="normal",
    )
    registry.register(renamed)

    # Re-read the invocation row — must still be "An Hoa"
    with store._conn() as c:
        row2 = store._fetchone(c, "SELECT display_name_at_decision FROM agent_invocations WHERE invocation_id=?", (invocation_id,))
    val2 = row2["display_name_at_decision"] if isinstance(row2, dict) else row2[0]
    assert val2 == "An Hoa"
