"""Phase 4A — Worker Registry tests.

Plan reference: ``docs/plans/overnight-2026-05-20-plan.html`` §02 row T1.
SDD reference: ``docs/design/overnight-2026-05-20-sdd.html`` §T1.

Covers:

* Registry CRUD (register / lookup / find_by_capability / list_by_kind /
  is_available).
* Lifecycle: status transitions (active → disabled / deprecated).
* Display name validation regex (rejects banned + accepts whitelist).
* ``GET /api/workers`` returns the full 7-worker payload.
* ``GET /api/workers`` requires auth (401 without token).
* ``GET /api/workers/{id}`` 404 for missing worker.

The Postgres migration runner is exercised live against ``ho-agentos-infra``
cluster Postgres and by the PG fidelity lane (``pg_store`` / ``pg_conn``
fixtures); the removed in-file SQLite migration tests no longer apply.
"""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from services.runtime.workers.registry import (
    WorkerRegistry,
    Worker,
    Capability,
    _BOOTSTRAP,
    _validate_display_name,
    worker_registry,
)


@pytest.fixture
def isolated_bootstrap_registry(monkeypatch):
    """Reset the singleton ``worker_registry`` to only the 7 bootstrap workers.

    Several other test modules (MA-1 ``bootstrap_finance``, MA-3 router tests)
    register additional workers on the shared module-level singleton. When this
    test file runs in the same pytest session AFTER them, the registry holds
    20+ workers instead of the 7 baseline. This fixture snapshots the
    pre-test state, resets to the canonical 7 ``_BOOTSTRAP`` specs, runs the
    test body, and restores the snapshot — so we can assert the cluster-truth
    "7 bootstrap workers" without breaking the other suites.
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


# ── 6. Registry CRUD: register + lookup + find_by_capability ────────────────


def test_registry_register_lookup_find():
    reg = WorkerRegistry()
    spec = Worker(
        worker_id="cap_test",
        capabilities=[
            Capability(name="map_columns", description="AI column mapping"),
            Capability(name="suggest_transform", description="AI transform suggestion"),
        ],
        owner_role="platform.ai",
    )
    reg.register(spec)
    assert reg.lookup("cap_test") is spec
    assert reg.lookup("missing") is None
    assert {s.worker_id for s in reg.find_by_capability("map_columns")} == {"cap_test"}
    assert reg.find_by_capability("not_a_capability") == []
    assert reg.find_by_activity("suggest_transform").worker_id == "cap_test"


# ── 7. Registry list_by_skill_type groups specs by skill_type ─────────────────


def test_registry_list_by_skill_type_groups_specs():
    reg = WorkerRegistry()
    a = Worker(worker_id="h1", skill_type="approval")
    b = Worker(worker_id="h2", skill_type="approval")
    c = Worker(worker_id="r1", skill_type="transform")
    for s in (a, b, c):
        reg.register(s)
    approvals = reg.list_by_skill_type("approval")
    transforms = reg.list_by_skill_type("transform")
    assert {s.worker_id for s in approvals} == {"h1", "h2"}
    assert {s.worker_id for s in transforms} == {"r1"}


# ── 8. Lifecycle: disable / deprecate via re-register ───────────────────────


def test_registry_lifecycle_status_transitions():
    reg = WorkerRegistry()
    spec = Worker(
        worker_id="lifecycle_one",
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

    # Unknown worker never available.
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
    reg = WorkerRegistry()
    reg.register(Worker(
        worker_id="dn_a",
        display_name="An Mai",
    ))
    # Same display_name, different worker_id → conflict (case-insensitive check).
    # Note: Pydantic validator enforces ``^An [A-Z][a-z]+...$`` so we cannot use
    # ``AN MAI`` (regex would reject before registry sees it). Use the same
    # canonical form to verify the registry-level duplicate check fires after
    # validation passes.
    with pytest.raises(ValueError, match="conflicts"):
        reg.register(Worker(
            worker_id="dn_b",
            display_name="An Mai",
        ))


# ── 11. GET /api/workers returns 7 workers with required fields ───────────────


def test_get_api_workers_returns_seven_workers(isolated_bootstrap_registry):
    # Lazy import; uses conftest's ephemeral sqlite DB URL.
    from services.api.app import app, _store
    from services.api.auth import make_dev_token

    # Seed the 7 bootstrap workers into the test DB
    for spec in _BOOTSTRAP:
        # No skill-type column on ``workers`` (OQ-22 / ADR-0058 §6): the response
        # field is derived from the capability links, so seed those too.
        with _store._conn() as c:
            _store._exec(c,
                "INSERT INTO workers (worker_id, display_name, owner_role, "
                "version, status, risk_level, tenant_id) "
                "VALUES (?, ?, ?, ?, ?, ?, 'fptshop') "  # the reader's chain (TD-1207)
                "ON CONFLICT (worker_id) DO UPDATE SET "
                "display_name=EXCLUDED.display_name, "
                "owner_role=EXCLUDED.owner_role, version=EXCLUDED.version, "
                "status=EXCLUDED.status, risk_level=EXCLUDED.risk_level",
                (spec.worker_id, spec.display_name,
                 spec.owner_role, spec.version, spec.status, spec.risk_level))
            for i, cap in enumerate(spec.capabilities):
                _store._exec(c, "INSERT INTO capabilities (name, description) "
                                "VALUES (?, '') ON CONFLICT (name) DO NOTHING", (cap.name,))
                _store._exec(c, "INSERT INTO worker_capabilities (worker_id, capability, "
                                "priority, tenant_id) VALUES (?, ?, ?, 'fptshop') ON CONFLICT DO NOTHING",
                             (spec.worker_id, cap.name, i))

    client = TestClient(app, raise_server_exceptions=False)
    token = make_dev_token("finance.lead")
    r = client.get("/workers", params={"limit": 200},
                   headers={"Authorization": f"Bearer {token}"})
    assert r.status_code == 200, r.text
    page = r.json()
    # T-2: ``WorkerPage`` envelope; the per-item shape is the ``Worker`` schema, so
    # the retired v2 keys (``skill_type``/``version``/``risk_level``) are gone —
    # a worker's skill types come from its job role (OQ-22 / ADR-0058 §6).
    assert set(page) == {"items", "next_cursor", "has_more"}
    body = page["items"]
    assert len(body) >= 7
    required = {"worker_id", "display_name", "status", "visibility", "workplace",
                "delegation_level", "job_role", "org_unit", "created_at"}
    for entry in body:
        missing = required - entry.keys()
        assert not missing, f"missing keys {missing} on {entry}"


# ── 12. GET /api/workers requires auth ───────────────────────────────────────


def test_get_api_workers_requires_auth():
    from services.api.app import app

    client = TestClient(app, raise_server_exceptions=False)
    r = client.get("/workers")
    assert r.status_code == 401


# ── 13. GET /api/workers/{id} 404 for missing worker ──────────────────────────


def test_get_api_worker_by_id_returns_404_for_missing():
    from services.api.app import app
    from services.api.auth import make_dev_token

    client = TestClient(app, raise_server_exceptions=False)
    token = make_dev_token("finance.lead")
    r = client.get(
        "/workers/nonexistent_worker_id",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert r.status_code == 404


# ── 14. Registry bootstrap singleton has 7 workers, each with a skill_type ───


def test_bootstrap_singleton_workers_carry_skill_types(isolated_bootstrap_registry):
    # AgentKind removed: each bootstrap singleton carries a skill_type (or "" for the
    # infra coordinator). The spread covers the main skill_type families.
    all_workers = worker_registry.list_all()
    assert len(all_workers) == 7
    skill_types = {a.skill_type for a in all_workers}
    assert {"approval", "narrative", "action", "transform", "fetch"} <= skill_types
    # Every bootstrap worker has at least one capability.
    for spec in all_workers:
        assert spec.capabilities, f"{spec.worker_id} has no capabilities"
