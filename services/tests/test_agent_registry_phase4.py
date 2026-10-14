"""Phase 4A agent registry scaffold tests."""
from __future__ import annotations

import pytest

from services.runtime.agents.registry import (
    _BOOTSTRAP,
    AgentRegistry,
    AgentSpec,
    Capability,
    agent_registry,
)


@pytest.fixture
def isolated_bootstrap_registry():
    """Reset the shared ``agent_registry`` singleton to its 7 bootstrap specs.

    Other test modules (bootstrap_finance, router tests) register extra agents on
    the process-level singleton, so when this test runs AFTER them the registry
    holds more than 7. Snapshot → reset to canonical ``_BOOTSTRAP`` → restore, so
    the "singleton covers exactly the DOMAIN-LEVEL kinds" invariant is asserted
    against a clean baseline without disturbing other suites.
    """
    snapshot = dict(agent_registry._agents)
    agent_registry._agents.clear()
    for spec in _BOOTSTRAP:
        agent_registry.register(spec)
    try:
        yield agent_registry
    finally:
        agent_registry._agents.clear()
        agent_registry._agents.update(snapshot)


def test_register_and_lookup():
    reg = AgentRegistry()
    spec = AgentSpec(
        agent_id="test_agent",
        capabilities=[Capability(name="review", description="Review documents")],
        owner_role="qa",
    )
    reg.register(spec)
    assert reg.lookup("test_agent") == spec
    assert reg.lookup("nonexistent") is None


def test_find_by_capability():
    reg = AgentRegistry()
    spec = AgentSpec(
        agent_id="mapper",
        capabilities=[Capability(name="map_columns", description="Map columns")],
    )
    reg.register(spec)
    found = reg.find_by_capability("map_columns")
    assert len(found) == 1
    assert found[0].agent_id == "mapper"
    assert reg.find_by_capability("nonexistent") == []


def test_bootstrap_singleton_has_seven_agents(isolated_bootstrap_registry):
    # The per-domain bootstrap singleton seeds exactly 7 agents, each carrying an
    # archetype (AgentKind removed). The enterprise orchestrator lives in its own
    # registry (bootstrap_enterprise) and must NOT pollute the finance singleton.
    all_agents = isolated_bootstrap_registry.list_all()
    assert len(all_agents) == 7
    archetypes = {a.archetype for a in all_agents}
    assert {"approval", "narrative", "action", "transform", "fetch"} <= archetypes
    for spec in all_agents:
        assert spec.archetype is not None
