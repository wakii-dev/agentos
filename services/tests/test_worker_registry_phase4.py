"""Phase 4A worker registry scaffold tests."""
from __future__ import annotations

import pytest

from services.runtime.workers.registry import (
    _BOOTSTRAP,
    WorkerRegistry,
    Worker,
    Capability,
    worker_registry,
)


@pytest.fixture
def isolated_bootstrap_registry():
    """Reset the shared ``worker_registry`` singleton to its 7 bootstrap specs.

    Other test modules (bootstrap_finance, router tests) register extra workers on
    the process-level singleton, so when this test runs AFTER them the registry
    holds more than 7. Snapshot → reset to canonical ``_BOOTSTRAP`` → restore, so
    the "singleton covers exactly the DOMAIN-LEVEL kinds" invariant is asserted
    against a clean baseline without disturbing other suites.
    """
    snapshot = dict(worker_registry._workers)
    worker_registry._workers.clear()
    for spec in _BOOTSTRAP:
        worker_registry.register(spec)
    try:
        yield worker_registry
    finally:
        worker_registry._workers.clear()
        worker_registry._workers.update(snapshot)


def test_register_and_lookup():
    reg = WorkerRegistry()
    spec = Worker(
        worker_id="test_worker",
        capabilities=[Capability(name="review", description="Review documents")],
        owner_role="qa",
    )
    reg.register(spec)
    assert reg.lookup("test_worker") == spec
    assert reg.lookup("nonexistent") is None


def test_find_by_capability():
    reg = WorkerRegistry()
    spec = Worker(
        worker_id="mapper",
        capabilities=[Capability(name="map_columns", description="Map columns")],
    )
    reg.register(spec)
    found = reg.find_by_capability("map_columns")
    assert len(found) == 1
    assert found[0].worker_id == "mapper"
    assert reg.find_by_capability("nonexistent") == []


def test_bootstrap_singleton_has_seven_workers(isolated_bootstrap_registry):
    # The per-domain bootstrap singleton seeds exactly 7 workers, each carrying an
    # skill_type (AgentKind removed). The enterprise orchestrator lives in its own
    # registry (bootstrap_enterprise) and must NOT pollute the finance singleton.
    all_workers = isolated_bootstrap_registry.list_all()
    assert len(all_workers) == 7
    skill_types = {a.skill_type for a in all_workers}
    assert {"approval", "narrative", "action", "transform", "fetch"} <= skill_types
    for spec in all_workers:
        assert spec.skill_type is not None
