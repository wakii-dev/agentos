"""MA-0 contract tests — adapters, schemas, SessionVault, registry."""
from __future__ import annotations

import pytest


# ── Test 20: Adapter registry resolves all 6 types ─────────────────────────

def test_adapter_registry_resolves_all_6():
    """ADAPTER_REGISTRY has all 6 required adapter types."""
    from services.runtime.agents.runtime import ADAPTER_REGISTRY, AgentHandler

    expected = {"activity", "class", "langgraph", "human_task", "external_service", "composite_graph"}
    assert set(ADAPTER_REGISTRY.keys()) == expected
    for name, adapter in ADAPTER_REGISTRY.items():
        assert isinstance(adapter, AgentHandler), f"{name} is not AgentHandler"


# ── Test 21: Schema registry resolves 4 seeded refs ────────────────────────

def test_schema_registry_resolves_4_refs():
    """Schema registry resolves all 4 seeded tax schema refs."""
    from services.runtime.schemas import resolve, SCHEMA_REGISTRY, _ensure_loaded

    _ensure_loaded()

    refs = [
        "tax.transform_cqt.input.v1",
        "tax.transform_cqt.output.v1",
        "tax.reconcile_bi_cqt.input.v1",
        "tax.reconcile_bi_cqt.output.v1",
    ]
    for ref in refs:
        cls = resolve(ref)
        assert cls is not None
        assert hasattr(cls, "model_validate")


# ── Test 22: SessionVault put/get round-trip ───────────────────────────────

def test_session_vault_sqlite_put_get(tmp_path):
    """SessionVault: put then get round-trip."""
    from services.runtime.session_vault import SessionVault

    vault = SessionVault()
    assert vault.dialect == "postgres"

    vault.put("sess_001", b"secret_data", actor="user1", source_system="cqt_portal")

    data = vault.get(
        "sess_001",
        actor="user1",
        roles=["platform.admin"],
        task_id="task_1",
        action="read",
    )
    assert data == b"secret_data"


# ── Test 23: SessionVault revoke ────────────────────────────────────────────

def test_session_vault_sqlite_revoke(tmp_path):
    """SessionVault: revoke prevents access."""
    from services.runtime.session_vault import SessionVault

    vault = SessionVault()
    vault.put("sess_revoke", b"data", actor="user1", source_system="bi_report")
    vault.revoke("sess_revoke", actor="user1")

    with pytest.raises(PermissionError, match="revoked"):
        vault.get(
            "sess_revoke",
            actor="user1",
            roles=["platform.admin"],
            task_id="task_1",
            action="read",
        )


# Test 24 (test_migration_9_tables_sqlite_idempotent) DELETED — it asserted the
# SQLite-DIALECT migration path (apply_sqlite + sqlite_master); PostgreSQL is now
# the only dialect, so the test is obsolete (Stage 3 PG-only sweep).


# ── Test 25: AgentRegistry display_name validation ─────────────────────────

def test_registry_display_name_validation():
    """AgentRegistry rejects invalid display names (regex validation)."""
    from services.runtime.agents.registry import AgentSpec

    # Valid names pass
    AgentSpec(agent_id="a1", display_name="An Trung")
    AgentSpec(agent_id="a2", display_name="An Long")
    AgentSpec(agent_id="a3", display_name="Người duyệt")

    # Invalid: lowercase
    with pytest.raises(Exception):
        AgentSpec(agent_id="x1", display_name="an trung")

    # Invalid: no space after An
    with pytest.raises(Exception):
        AgentSpec(agent_id="x2", display_name="AnTrung")

    # Invalid: no "An" prefix
    with pytest.raises(Exception):
        AgentSpec(agent_id="x3", display_name="Bob Smith")
