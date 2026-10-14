"""Phase 4A — Agent Registry tests.

Plan reference: ``docs/plans/overnight-2026-05-20-plan.html`` §02 row T1.
SDD reference: ``docs/design/overnight-2026-05-20-sdd.html`` §T1.

Covers:

* Registry CRUD (register / lookup / find_by_capability / list_by_kind /
  is_available).
* Lifecycle: status transitions (active → disabled / deprecated).
* Display name validation regex (rejects banned + accepts whitelist).
* ``GET /api/agents`` returns the full 7-agent payload.
* ``GET /api/agents`` requires auth (401 without token).
* ``GET /api/agents/{id}`` 404 for missing agent.

The Postgres migration runner is exercised live against ``ho-agentops-infra``
cluster Postgres and by the PG fidelity lane (``pg_store`` / ``pg_conn``
fixtures); the removed in-file SQLite migration tests no longer apply.
"""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from services.runtime.agents.registry import (
    AgentRegistry,
    AgentSpec,
    Capability,
    _BOOTSTRAP,
    _validate_display_name,
    agent_registry,
)


@pytest.fixture
def isolated_bootstrap_registry(monkeypatch):
    """Reset the singleton ``agent_registry`` to only the 7 bootstrap agents.

    Several other test modules (MA-1 ``bootstrap_finance``, MA-3 router tests)
    register additional agents on the shared module-level singleton. When this
    test file runs in the same pytest session AFTER them, the registry holds
    20+ agents instead of the 7 baseline. This fixture snapshots the
    pre-test state, resets to the canonical 7 ``_BOOTSTRAP`` specs, runs the
    test body, and restores the snapshot — so we can assert the cluster-truth
    "7 bootstrap agents" without breaking the other suites.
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


# ── 6. Registry CRUD: register + lookup + find_by_capability ────────────────


def test_registry_register_lookup_find():
    reg = AgentRegistry()
    spec = AgentSpec(
        agent_id="cap_test",
        capabilities=[
            Capability(name="map_columns", description="AI column mapping"),
            Capability(name="suggest_transform", description="AI transform suggestion"),
        ],
        owner_role="platform.ai",
    )
    reg.register(spec)
    assert reg.lookup("cap_test") is spec
    assert reg.lookup("missing") is None
    assert {s.agent_id for s in reg.find_by_capability("map_columns")} == {"cap_test"}
    assert reg.find_by_capability("not_a_capability") == []
    assert reg.find_by_activity("suggest_transform").agent_id == "cap_test"


# ── 7. Registry list_by_archetype groups specs by archetype ─────────────────


def test_registry_list_by_archetype_groups_specs():
    reg = AgentRegistry()
    a = AgentSpec(agent_id="h1", archetype="approval")
    b = AgentSpec(agent_id="h2", archetype="approval")
    c = AgentSpec(agent_id="r1", archetype="transform")
    for s in (a, b, c):
        reg.register(s)
    approvals = reg.list_by_archetype("approval")
    transforms = reg.list_by_archetype("transform")
    assert {s.agent_id for s in approvals} == {"h1", "h2"}
    assert {s.agent_id for s in transforms} == {"r1"}


# ── 8. Lifecycle: disable / deprecate via re-register ───────────────────────


def test_registry_lifecycle_status_transitions():
    reg = AgentRegistry()
    spec = AgentSpec(
        agent_id="lifecycle_one",
        status="active",
    )
    reg.register(spec)
    assert reg.is_available("lifecycle_one")

    # Disable.
    reg.register(spec.model_copy(update={"status": "disabled"}))
    assert not reg.is_available("lifecycle_one")
    assert reg.lookup("lifecycle_one").status == "disabled"

    # Deprecate.
    reg.register(spec.model_copy(update={"status": "deprecated"}))
    assert not reg.is_available("lifecycle_one")
    assert reg.lookup("lifecycle_one").status == "deprecated"

    # Unknown agent never available.
    assert not reg.is_available("never_registered")


# ── 9. Display name validation: banned + whitelist + regex ──────────────────


def test_display_name_validation():
    # Whitelist passes.
    assert _validate_display_name("Người duyệt") == "Người duyệt"
    # Pattern accepts well-formed names not in banned list.
    assert _validate_display_name("An Hoa") == "An Hoa"
    assert _validate_display_name("An Mai") == "An Mai"
    # Banned names rejected.
    with pytest.raises(ValueError, match="banned"):
        _validate_display_name("An Bao")
    with pytest.raises(ValueError, match="banned"):
        _validate_display_name("An Tue")
    # Pattern mismatch rejected. (Message updated when the rule became diacritic-aware:
    # "does not match the persona naming rule" — stale test assertion, pre-existing.)
    with pytest.raises(ValueError, match="does not match the persona naming rule"):
        _validate_display_name("lowercase")
    with pytest.raises(ValueError, match="cannot be empty"):
        _validate_display_name("")


# ── 10. Display name uniqueness across registry (case-insensitive) ──────────


def test_registry_display_name_uniqueness_case_insensitive():
    reg = AgentRegistry()
    reg.register(AgentSpec(
        agent_id="dn_a",
        display_name="An Mai",
    ))
    # Same display_name, different agent_id → conflict (case-insensitive check).
    # Note: Pydantic validator enforces ``^An [A-Z][a-z]+...$`` so we cannot use
    # ``AN MAI`` (regex would reject before registry sees it). Use the same
    # canonical form to verify the registry-level duplicate check fires after
    # validation passes.
    with pytest.raises(ValueError, match="conflicts"):
        reg.register(AgentSpec(
            agent_id="dn_b",
            display_name="An Mai",
        ))


# ── 11. GET /api/agents returns 7 agents with required fields ───────────────


def test_get_api_agents_returns_seven_agents(isolated_bootstrap_registry):
    # Lazy import; uses conftest's ephemeral sqlite DB URL.
    from services.api.app import app, _store
    from services.api.auth import make_dev_token

    # Seed the 7 bootstrap agents into the test DB
    for spec in _BOOTSTRAP:
        kind_val = spec.archetype  # the `kind` column now holds the archetype
        with _store._conn() as c:
            _store._exec(c,
                "INSERT INTO agents (agent_id, display_name, archetype, owner_role, "
                "version, status, risk_level) "
                "VALUES (?, ?, ?, ?, ?, ?, ?) "
                "ON CONFLICT (agent_id) DO UPDATE SET "
                "display_name=EXCLUDED.display_name, archetype=EXCLUDED.archetype, "
                "owner_role=EXCLUDED.owner_role, version=EXCLUDED.version, "
                "status=EXCLUDED.status, risk_level=EXCLUDED.risk_level",
                (spec.agent_id, spec.display_name, kind_val,
                 spec.owner_role, spec.version, spec.status, spec.risk_level))

    client = TestClient(app, raise_server_exceptions=False)
    token = make_dev_token("finance.lead")
    r = client.get("/agents", headers={"Authorization": f"Bearer {token}"})
    assert r.status_code == 200, r.text
    body = r.json()
    assert isinstance(body, list)
    assert len(body) >= 7
    # Required keys per plan exit criterion 4.
    required = {"agent_id", "archetype", "display_name", "version", "status", "risk_level"}
    for entry in body:
        missing = required - entry.keys()
        assert not missing, f"missing keys {missing} on {entry}"


# ── 12. GET /api/agents requires auth ───────────────────────────────────────


def test_get_api_agents_requires_auth():
    from services.api.app import app

    client = TestClient(app, raise_server_exceptions=False)
    r = client.get("/agents")
    assert r.status_code == 401


# ── 13. GET /api/agents/{id} 404 for missing agent ──────────────────────────


def test_get_api_agent_by_id_returns_404_for_missing():
    from services.api.app import app
    from services.api.auth import make_dev_token

    client = TestClient(app, raise_server_exceptions=False)
    token = make_dev_token("finance.lead")
    r = client.get(
        "/agents/nonexistent_agent_id",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert r.status_code == 404


# ── 14. Registry bootstrap singleton has 7 agents, each with an archetype ───


def test_bootstrap_singleton_agents_carry_archetypes(isolated_bootstrap_registry):
    # AgentKind removed: each bootstrap singleton carries an archetype (or "" for the
    # infra coordinator). The spread covers the main archetype families.
    all_agents = agent_registry.list_all()
    assert len(all_agents) == 7
    archetypes = {a.archetype for a in all_agents}
    assert {"approval", "narrative", "action", "transform", "fetch"} <= archetypes
    # Every bootstrap agent has at least one capability.
    for spec in all_agents:
        assert spec.capabilities, f"{spec.agent_id} has no capabilities"
