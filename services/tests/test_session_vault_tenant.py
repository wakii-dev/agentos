"""Tests for SessionVault tenant_id isolation (D-1)."""
from __future__ import annotations

import os

import pytest


@pytest.fixture
def vault():
    """Create a fresh TestSessionVault (in-memory, no DB required)."""
    os.environ.setdefault("AGENTOPS_VAULT_KEY", "")
    from services.runtime.session_vault import SessionVault
    yield SessionVault()


class TestTenantIsolation:
    def test_put_with_tenant_id_and_get_same_tenant(self, vault):
        vault.put("s1", b"data", actor="user1", tenant_id="tenant_a")
        result = vault.get("s1", actor="user1", roles=["platform.admin"],
                           task_id="test", tenant_id="tenant_a")
        assert result == b"data"

    def test_get_wrong_tenant_raises_permission_error(self, vault):
        vault.put("s2", b"secret", actor="user1", tenant_id="tenant_a")
        with pytest.raises(PermissionError, match="tenant mismatch"):
            vault.get("s2", actor="user1", roles=["platform.admin"],
                      task_id="test", tenant_id="tenant_b")

    def test_get_without_tenant_id_returns_data(self, vault):
        """Backward compat: internal callers without tenant_id can still read."""
        vault.put("s3", b"data", actor="user1", tenant_id="tenant_a")
        result = vault.get("s3", actor="user1", roles=["platform.admin"], task_id="test")
        assert result == b"data"

    def test_list_sessions_filters_by_tenant(self, vault):
        vault.put("s4", b"a", actor="u1", tenant_id="t1")
        vault.put("s5", b"b", actor="u2", tenant_id="t2")
        vault.put("s6", b"c", actor="u3", tenant_id="t1")

        t1_sessions = vault.list_sessions(tenant_id="t1")
        assert len(t1_sessions) == 2
        assert {s["key"] for s in t1_sessions} == {"s4", "s6"}

        t2_sessions = vault.list_sessions(tenant_id="t2")
        assert len(t2_sessions) == 1
        assert t2_sessions[0]["key"] == "s5"

    def test_list_sessions_no_tenant_returns_all(self, vault):
        vault.put("s7", b"a", actor="u1", tenant_id="t1")
        vault.put("s8", b"b", actor="u2", tenant_id="t2")
        all_sessions = vault.list_sessions()
        assert len(all_sessions) == 2

    def test_legacy_rows_readable_with_legacy_tenant(self, vault):
        """Rows with default '__legacy__' tenant can be read by passing '__legacy__'."""
        vault.put("s9", b"old", actor="u1")  # no tenant_id → defaults to __legacy__
        result = vault.get("s9", actor="u1", roles=["platform.admin"],
                           task_id="test", tenant_id="__legacy__")
        assert result == b"old"

    def test_read_meta_with_tenant_filter(self, vault):
        vault.put("s10", b"x", actor="u1", tenant_id="ta")
        meta = vault._read_meta("s10", tenant_id="ta")
        assert meta is not None
        assert meta["key"] == "s10"

        meta_wrong = vault._read_meta("s10", tenant_id="tb")
        assert meta_wrong is None

    def test_revoke_with_tenant_check(self, vault):
        vault.put("s11", b"x", actor="u1", tenant_id="ta")
        # Wrong tenant revoke is a no-op (silent)
        vault.revoke("s11", tenant_id="tb")
        # Session still active
        result = vault.get("s11", actor="u1", roles=["platform.admin"],
                           task_id="test", tenant_id="ta")
        assert result == b"x"

        # Correct tenant revoke works
        vault.revoke("s11", tenant_id="ta")
        with pytest.raises(PermissionError, match="revoked"):
            vault.get("s11", actor="u1", roles=["platform.admin"],
                      task_id="test", tenant_id="ta")


class TestPerUserIsolation:
    """R-01: cross-user reads within the same tenant must be denied."""

    def test_owner_can_read_own_session(self, vault):
        vault.put("o1", b"mine", actor="userA", tenant_id="t1")
        assert vault.get("o1", actor="userA", roles=["finance.tax_lead"],
                         task_id="t", tenant_id="t1") == b"mine"

    def test_other_user_same_tenant_denied(self, vault):
        # userB has the right ROLE + same TENANT, but is not the owner.
        vault.put("o2", b"secret", actor="userA", tenant_id="t1")
        with pytest.raises(PermissionError, match="not session owner"):
            vault.get("o2", actor="userB", roles=["finance.tax_lead"],
                      task_id="t", tenant_id="t1")

    def test_admin_reads_any(self, vault):
        vault.put("o3", b"secret", actor="userA", tenant_id="t1")
        assert vault.get("o3", actor="admin", roles=["platform.admin"],
                         task_id="t", tenant_id="t1", is_admin=True) == b"secret"

    def test_list_scopes_to_owner(self, vault):
        vault.put("la", b"a", actor="userA", tenant_id="t1")
        vault.put("lb", b"b", actor="userB", tenant_id="t1")
        a_only = vault.list_sessions(tenant_id="t1", actor="userA")
        assert {s["key"] for s in a_only} == {"la"}
        all_admin = vault.list_sessions(tenant_id="t1", actor="userA", is_admin=True)
        assert {s["key"] for s in all_admin} == {"la", "lb"}


class TestWorkerBinding:
    """R-03: worker runtime (service principal) reads only bound sessions."""

    def test_service_reads_bound_session(self, vault):
        vault.put("b1", b"data", actor="userA", tenant_id="t1")
        vault.bind_worker("b1", "worker_x", bound_by="userA")
        assert vault.bound_workers("b1") == ["worker_x"]
        # service principal for worker_x can read even though it's not the owner —
        # but only ON BEHALF OF the owner (BYOT O-5): the binding authorises the
        # worker, the run still has to say who it acts for.
        assert vault.get("b1", actor="agentos-runtime", roles=["platform.admin"],
                         task_id="t", tenant_id="t1",
                         caller_kind="service", caller_worker_id="worker_x",
                         on_behalf_of="userA") == b"data"

    def test_service_wrong_worker_denied(self, vault):
        vault.put("b2", b"data", actor="userA", tenant_id="t1")
        vault.bind_worker("b2", "worker_x")
        with pytest.raises(PermissionError, match="not bound"):
            vault.get("b2", actor="agentos-runtime", roles=["platform.admin"],
                      task_id="t", tenant_id="t1",
                      caller_kind="service", caller_worker_id="worker_y")

    def test_service_unbound_session_denied(self, vault):
        vault.put("b3", b"data", actor="userA", tenant_id="t1")
        with pytest.raises(PermissionError, match="not bound"):
            vault.get("b3", actor="agentos-runtime", roles=["platform.admin"],
                      task_id="t", tenant_id="t1",
                      caller_kind="service", caller_worker_id="worker_x")

    def test_unbind(self, vault):
        vault.put("b4", b"data", actor="userA", tenant_id="t1")
        vault.bind_worker("b4", "worker_x")
        vault.unbind_worker("b4", "worker_x")
        assert vault.bound_workers("b4") == []

    def test_service_read_without_tenant_denied(self, vault):
        """Stage 3I: a service read with no tenant scope must fail closed at the
        vault layer (defense in depth, independent of the endpoint's chain gate).
        Fetch workers are global, so binding alone could otherwise leak a session
        to a tenant-less runtime token."""
        vault.put("b5", b"data", actor="userA", tenant_id="t1")
        vault.bind_worker("b5", "worker_x", bound_by="userA")
        with pytest.raises(PermissionError, match="tenant scope"):
            vault.get("b5", actor="agentos-runtime", roles=["platform.admin"],
                      task_id="t", caller_kind="service", caller_worker_id="worker_x",
                      on_behalf_of="userA")

    def test_service_cross_tenant_denied(self, vault):
        """A service token scoped to tenant t2 cannot read a t1 session even when
        the SAME global worker is bound (the P1 cross-tenant gap)."""
        vault.put("b6", b"data", actor="userA", tenant_id="t1")
        vault.bind_worker("b6", "automation_cqt_browser", bound_by="userA")
        with pytest.raises(PermissionError, match="tenant mismatch"):
            vault.get("b6", actor="agentos-runtime", roles=["platform.admin"],
                      task_id="t", tenant_id="t2",
                      caller_kind="service",
                      caller_worker_id="automation_cqt_browser",
                      on_behalf_of="userA")
