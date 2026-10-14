"""Tests for config-sot P3 — config flags + tunables → SoT.

Covers (per the program spec docs/specs/config-sot-migration-program.html §3C, P3):
  * Each migrated boolean flag (frtai.resubmit_live/cancel_live, redaction.enabled/
    strict, memory.runtime_enabled, integrations.fptchat_enabled, ff.rerun_agent,
    ai.synthetic_only): per-tenant override resolves; tenant isolation; default
    unchanged when unset; per-tenant override beats env.
  * dataset_gate.verify_synthetic_dataset routes its flag through config
    (config.ai_synthetic_only) — no scattered os.environ read.
  * config.tenant_timezone: tenant tz → default.
  * Tunable overrides via tenant_config (bottleneck weights / goal tolerance).
  * frtai live-action guard: the flags API exposes the risk marker and the PUT
    audits the change with the marker.
"""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from services.api import config
from services.api.app import app, get_store
from services.runtime import tenant_config_store

_ADMIN = "admin.platform"
_NON_ADMIN = "finance.approver"


@pytest.fixture
def client():
    return TestClient(app, raise_server_exceptions=False)


def _hdr(username: str) -> dict:
    from services.api.auth import make_dev_token
    return {"Authorization": f"Bearer {make_dev_token(username)}"}


# Each migrated boolean flag: (config accessor, tenant_config key, env var,
# env-true value, env-false value, default-when-unset).
_BOOL_FLAGS = [
    (config.frtai_resubmit_live, "frtai.resubmit_live", "FRTAI_RESUBMIT_LIVE", "1", "0", False),
    (config.frtai_cancel_live, "frtai.cancel_live", "FRTAI_CANCEL_LIVE", "1", "0", False),
    (config.redaction_enabled, "redaction.enabled", "AGENTOPS_REDACTION_ENABLED", "true", "false", True),
    (config.redaction_strict, "redaction.strict", "AGENTOPS_REDACTION_STRICT", "true", "false", False),
    (config.get_memory_runtime_enabled, "memory.runtime_enabled", "AGENTOPS_MEMORY_RUNTIME_ENABLED", "true", "false", True),
    (config.fptchat_enabled, "integrations.fptchat_enabled", "AGENTOPS_FPTCHAT_ENABLED", "true", "false", False),
    (config.ff_rerun_agent_enabled, "ff.rerun_agent", "FF_RERUN_AGENT", "true", "false", False),
    (config.ai_synthetic_only, "ai.synthetic_only", "AGENTOPS_AI_SYNTHETIC_ONLY", "true", "false", True),
]


@pytest.mark.parametrize("accessor,key,env,_t,_f,default", _BOOL_FLAGS,
                         ids=[f[1] for f in _BOOL_FLAGS])
def test_default_unchanged_when_unset(accessor, key, env, _t, _f, default, monkeypatch, pg_store):
    monkeypatch.delenv(env, raising=False)
    # No tenant, no env → the documented default.
    assert accessor() is default
    # A tenant with no override → also the default.
    store = pg_store
    monkeypatch.setattr("services.api.app.get_store", lambda: store)
    assert accessor(tenant_id="fptshop") is default


@pytest.mark.parametrize("accessor,key,env,env_true,env_false,default", _BOOL_FLAGS,
                         ids=[f[1] for f in _BOOL_FLAGS])
def test_per_tenant_override_resolves(accessor, key, env, env_true, env_false, default,
                                      monkeypatch, pg_store):
    store = pg_store
    monkeypatch.setattr("services.api.app.get_store", lambda: store)
    monkeypatch.delenv(env, raising=False)
    # Override to the opposite of the default and confirm it resolves.
    tenant_config_store.set_value(store, "T", key, "false" if default else "true")
    assert accessor(tenant_id="T") is (not default)
    tenant_config_store.set_value(store, "T", key, "true" if default else "false")
    assert accessor(tenant_id="T") is default


@pytest.mark.parametrize("accessor,key,env,env_true,env_false,default", _BOOL_FLAGS,
                         ids=[f[1] for f in _BOOL_FLAGS])
def test_per_tenant_override_beats_env(accessor, key, env, env_true, env_false, default,
                                       monkeypatch, pg_store):
    store = pg_store
    monkeypatch.setattr("services.api.app.get_store", lambda: store)
    # env says the opposite of the override; override must win.
    monkeypatch.setenv(env, env_false if not default else env_true)  # env = default
    tenant_config_store.set_value(store, "T", key, "true" if not default else "false")
    assert accessor(tenant_id="T") is (not default)


@pytest.mark.parametrize("accessor,key,env,env_true,env_false,default", _BOOL_FLAGS,
                         ids=[f[1] for f in _BOOL_FLAGS])
def test_tenant_isolation(accessor, key, env, env_true, env_false, default,
                          monkeypatch, pg_store):
    store = pg_store
    monkeypatch.setattr("services.api.app.get_store", lambda: store)
    monkeypatch.delenv(env, raising=False)
    tenant_config_store.set_value(store, "A", key, "false" if default else "true")
    # A overridden to non-default; B (no override) stays default.
    assert accessor(tenant_id="A") is (not default)
    assert accessor(tenant_id="B") is default


@pytest.mark.parametrize("accessor,key,env,env_true,env_false,default", _BOOL_FLAGS,
                         ids=[f[1] for f in _BOOL_FLAGS])
def test_db_error_falls_through(accessor, key, env, env_true, env_false, default, monkeypatch):
    monkeypatch.delenv(env, raising=False)

    def _boom():
        raise RuntimeError("store unavailable")

    monkeypatch.setattr("services.api.app.get_store", _boom)
    # Resolution must not raise — falls through to env/default.
    assert accessor(tenant_id="T") is default


# ── dataset_gate routes through config (no scattered os.environ) ──────────────

class TestDatasetGate:
    def test_reads_through_config_default_on(self, monkeypatch):
        from services.runtime.ai.dataset_gate import verify_synthetic_dataset, DatasetGateError
        monkeypatch.delenv("AGENTOPS_AI_SYNTHETIC_ONLY", raising=False)
        # Default ON → production data rejected.
        with pytest.raises(DatasetGateError):
            verify_synthetic_dataset({"dataset_kind": "production"})
        # synthetic accepted.
        verify_synthetic_dataset({"dataset_kind": "synthetic"})

    def test_no_raw_os_environ_read(self):
        # The module must not read os.environ directly any more (B7 / single
        # config home) — it routes through config.ai_synthetic_only. Check the
        # module no longer imports/uses ``os`` at all (prose mentions of the env
        # var name in docstrings are fine; ``import os`` being gone proves no read).
        import services.runtime.ai.dataset_gate as dg
        assert not hasattr(dg, "os"), "dataset_gate must not import os (no env reads)"

    def test_per_tenant_override_disables_gate(self, monkeypatch, pg_store):
        from services.runtime.ai.dataset_gate import verify_synthetic_dataset
        store = pg_store
        monkeypatch.setattr("services.api.app.get_store", lambda: store)
        monkeypatch.delenv("AGENTOPS_AI_SYNTHETIC_ONLY", raising=False)
        # Tenant T disables synthetic-only (M2) → production data passes for T.
        tenant_config_store.set_value(store, "T", "ai.synthetic_only", "false")
        verify_synthetic_dataset({"dataset_kind": "production"}, tenant_id="T")


# ── timezone resolver ────────────────────────────────────────────────────────

class TestTenantTimezone:
    def test_default_when_no_tenant(self):
        assert config.tenant_timezone() == "Asia/Ho_Chi_Minh"
        assert config.tenant_timezone(None) == "Asia/Ho_Chi_Minh"

    def test_default_for_seeded_tenant(self):
        # Seeded tenants carry the default TZ.
        assert config.tenant_timezone("frt") == "Asia/Ho_Chi_Minh"

    def test_reads_tenant_timezone(self, monkeypatch):
        # Stub the registry so a tenant returns a custom TZ.
        import services.runtime.tenant_registry as tr
        monkeypatch.setattr(tr, "get_tenant",
                            lambda slug: {"timezone": "Europe/Paris"} if slug == "eu" else None)
        assert config.tenant_timezone("eu") == "Europe/Paris"

    def test_unknown_tenant_falls_to_default(self, monkeypatch):
        import services.runtime.tenant_registry as tr
        monkeypatch.setattr(tr, "get_tenant", lambda slug: None)
        assert config.tenant_timezone("nope") == "Asia/Ho_Chi_Minh"

    def test_registry_error_falls_to_default(self, monkeypatch):
        import services.runtime.tenant_registry as tr

        def _boom(slug):
            raise RuntimeError("db down")

        monkeypatch.setattr(tr, "get_tenant", _boom)
        assert config.tenant_timezone("x") == "Asia/Ho_Chi_Minh"


# ── non-boolean tunables → tenant_config ─────────────────────────────────────

_TUNABLES = [
    (config.bottleneck_weight_wait, "bottleneck.weight_wait", 0.40, "0.55", 0.55),
    (config.bottleneck_weight_escalation, "bottleneck.weight_escalation", 0.25, "0.30", 0.30),
    (config.bottleneck_weight_retry, "bottleneck.weight_retry", 0.20, "0.10", 0.10),
    (config.bottleneck_weight_blocked, "bottleneck.weight_blocked", 0.15, "0.05", 0.05),
    (config.bottleneck_pending_sla_hours, "bottleneck.pending_sla_hours", 24.0, "48", 48.0),
    (config.goal_status_tolerance, "goal.status_tolerance", 0.10, "0.25", 0.25),
]


@pytest.mark.parametrize("accessor,key,default,raw,expected", _TUNABLES,
                         ids=[t[1] for t in _TUNABLES])
def test_tunable_default_and_override(accessor, key, default, raw, expected,
                                      monkeypatch, pg_store):
    # No tenant → Settings default.
    assert accessor() == pytest.approx(default)
    store = pg_store
    monkeypatch.setattr("services.api.app.get_store", lambda: store)
    # No override → default; override → parsed value; isolation holds.
    assert accessor("T") == pytest.approx(default)
    tenant_config_store.set_value(store, "T", key, raw)
    assert accessor("T") == pytest.approx(expected)
    assert accessor("OTHER") == pytest.approx(default)


def test_bottleneck_min_sample_int_override(monkeypatch, pg_store):
    store = pg_store
    monkeypatch.setattr("services.api.app.get_store", lambda: store)
    assert config.bottleneck_min_sample("T") == 5
    tenant_config_store.set_value(store, "T", "bottleneck.min_sample", "12")
    assert config.bottleneck_min_sample("T") == 12


def test_tunable_malformed_falls_to_default(monkeypatch, pg_store):
    store = pg_store
    monkeypatch.setattr("services.api.app.get_store", lambda: store)
    tenant_config_store.set_value(store, "T", "goal.status_tolerance", "not-a-number")
    assert config.goal_status_tolerance("T") == pytest.approx(0.10)


# ── frtai live-action guard (registry marker + API + audit) ──────────────────

class TestFrtaiGuard:
    def test_registry_marks_live_action(self):
        from services.runtime.admin_flags import get_flag
        for key in ("frtai.resubmit_live", "frtai.cancel_live"):
            f = get_flag(key)
            assert f is not None
            assert f.risk == "live_action"

    def test_redaction_flags_marked_security_sensitive(self):
        from services.runtime.admin_flags import get_flag
        for key in ("redaction.enabled", "redaction.strict", "ai.synthetic_only"):
            f = get_flag(key)
            assert f is not None and f.security_sensitive is True

    def test_flags_api_exposes_risk_marker(self, client):
        resp = client.get("/admin/tenant-flags?tenant_id=fptshop", headers=_hdr(_ADMIN))
        assert resp.status_code == 200
        flags = {f["key"]: f for f in resp.json()["flags"]}
        assert flags["frtai.resubmit_live"]["risk"] == "live_action"
        assert flags["frtai.cancel_live"]["risk"] == "live_action"
        assert flags["redaction.enabled"]["security_sensitive"] is True

    def test_put_live_action_is_audited_with_marker(self, client):
        # Toggling a live-action flag emits an audit event carrying the risk
        # marker (the "mandatory audit" guard).
        store = get_store()
        with store._conn() as c:
            store._exec(c, "DELETE FROM tenant_config WHERE key = %s", ("frtai.resubmit_live",))
        resp = client.put("/admin/tenant-flags", headers=_hdr(_ADMIN), json={
            "tenant_id": "fptshop", "flag_key": "frtai.resubmit_live", "enabled": True,
        })
        assert resp.status_code == 200
        assert resp.json()["risk"] == "live_action"
        # Audit row recorded the marker.
        events = [e for e in store.list_audit(page_size=200)[0]
                  if e.get("event_type") == "admin.flag.set"
                  and e["payload"].get("flag_key") == "frtai.resubmit_live"]
        assert events, "expected admin.flag.set audit event for the live-action flag"
        assert events[-1]["actor"] == _ADMIN
        assert events[-1]["payload"].get("risk") == "live_action"
        assert events[-1]["payload"].get("enabled") is True
        # cleanup
        with store._conn() as c:
            store._exec(c, "DELETE FROM tenant_config WHERE key = %s", ("frtai.resubmit_live",))
