"""Tests for admin per-tenant feature flags (admin-tenant-feature-flags).

Covers:
  * R-2 tenant_config_store: get/set round-trip, unset → None, table-absent → None.
  * R-3 config.strict_output_schema resolution precedence: unset → env/default;
    per-tenant override wins; tenant isolation (override on T does not affect T2).
  * R-4 routes: GET list (+source), PUT set (+audit), 403 non-admin, 400 unknown
    flag_key, required tenant_id.
  * R-6 default-off unchanged: untyped team still activates when no override set.
"""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from services.api.app import app, get_store
from services.runtime import tenant_config_store
from services.runtime.admin_flags import FEATURE_FLAGS, get_flag, parse_bool

_FLAG = "validation.strict_output_schema"

_ADMIN = "admin.platform"
_NON_ADMIN = "finance.approver"


@pytest.fixture
def client():
    return TestClient(app, raise_server_exceptions=False)


def _hdr(username: str) -> dict:
    from services.api.auth import make_dev_token
    return {"Authorization": f"Bearer {make_dev_token(username)}"}


# ── R-2: tenant_config_store get/set ─────────────────────────────────────────

class TestTenantConfigStore:
    def test_set_then_get_round_trip(self, pg_store):
        store = pg_store
        assert tenant_config_store.get_value(store, "fptshop", "k") is None
        tenant_config_store.set_value(store, "fptshop", "k", "true")
        assert tenant_config_store.get_value(store, "fptshop", "k") == "true"

    def test_set_is_idempotent_upsert(self, pg_store):
        store = pg_store
        tenant_config_store.set_value(store, "t", "k", "false")
        tenant_config_store.set_value(store, "t", "k", "true")
        assert tenant_config_store.get_value(store, "t", "k") == "true"

    def test_get_unset_key_returns_none(self, pg_store):
        store = pg_store
        tenant_config_store.set_value(store, "t", "other", "x")
        assert tenant_config_store.get_value(store, "t", "k") is None

    def test_get_isolated_per_tenant(self, pg_store):
        store = pg_store
        tenant_config_store.set_value(store, "t1", "k", "true")
        assert tenant_config_store.get_value(store, "t1", "k") == "true"
        assert tenant_config_store.get_value(store, "t2", "k") is None

    def test_table_absent_returns_none(self):
        # A store whose _conn raises a DB error (table absent / pre-migration) →
        # get_value swallows it and returns None rather than crashing.
        import psycopg

        class _Broken:
            dialect = "postgres"

            def _conn(self):
                raise psycopg.errors.UndefinedTable(
                    'relation "tenant_config" does not exist'
                )

        assert tenant_config_store.get_value(_Broken(), "t", "k") is None


# ── R-3: config.strict_output_schema resolution precedence ───────────────────

class TestResolutionPrecedence:
    def test_unset_falls_to_default(self, monkeypatch, pg_store):
        from services.api import config
        monkeypatch.delenv("AGENTOS_STRICT_OUTPUT_SCHEMA", raising=False)
        # No tenant_id and no env → Settings default (False).
        assert config.strict_output_schema() is False
        # A tenant with no override also falls through to default.
        store = pg_store
        monkeypatch.setattr("services.api.app.get_store", lambda: store)
        assert config.strict_output_schema(tenant_id="fptshop") is False

    def test_env_used_when_no_override(self, monkeypatch, pg_store):
        from services.api import config
        monkeypatch.setenv("AGENTOS_STRICT_OUTPUT_SCHEMA", "true")
        assert config.strict_output_schema() is True
        monkeypatch.setenv("AGENTOS_STRICT_OUTPUT_SCHEMA", "false")
        assert config.strict_output_schema() is False

    def test_tenant_override_wins_over_env(self, monkeypatch, pg_store):
        from services.api import config
        store = pg_store
        # env says false, but a per-tenant override says true → override wins.
        monkeypatch.setenv("AGENTOS_STRICT_OUTPUT_SCHEMA", "false")
        tenant_config_store.set_value(store, "T", _FLAG, "true")
        monkeypatch.setattr("services.api.app.get_store", lambda: store)
        assert config.strict_output_schema(tenant_id="T") is True

    def test_tenant_isolation(self, monkeypatch, pg_store):
        from services.api import config
        store = pg_store
        monkeypatch.delenv("AGENTOS_STRICT_OUTPUT_SCHEMA", raising=False)
        tenant_config_store.set_value(store, "T", _FLAG, "true")
        monkeypatch.setattr("services.api.app.get_store", lambda: store)
        # T overridden → True; T2 (no override) → env/default → False.
        assert config.strict_output_schema(tenant_id="T") is True
        assert config.strict_output_schema(tenant_id="T2") is False

    def test_override_db_error_falls_through(self, monkeypatch):
        from services.api import config
        monkeypatch.delenv("AGENTOS_STRICT_OUTPUT_SCHEMA", raising=False)

        def _boom():
            raise RuntimeError("store unavailable")

        monkeypatch.setattr("services.api.app.get_store", _boom)
        # Resolution must not raise — falls through to env/default.
        assert config.strict_output_schema(tenant_id="T") is False


# ── R-1: registry whitelist ──────────────────────────────────────────────────

class TestRegistry:
    def test_first_flag_registered(self):
        assert get_flag(_FLAG) is not None
        assert any(f.key == _FLAG for f in FEATURE_FLAGS)

    def test_unknown_flag_not_in_registry(self):
        assert get_flag("validation.does_not_exist") is None

    def test_parse_bool(self):
        assert parse_bool("true") is True
        assert parse_bool("TRUE") is True
        assert parse_bool("1") is True
        assert parse_bool("false") is False
        assert parse_bool(None) is False
        assert parse_bool("") is False


# ── R-4: admin routes ────────────────────────────────────────────────────────

@pytest.fixture(autouse=True)
def _clear_flag_rows():
    """Clear any feature-flag rows from the shared app store before/after each
    route test so tests are order-independent (the app store is a singleton)."""
    def _wipe():
        store = get_store()
        with store._conn() as c:
            store._exec(c, "DELETE FROM tenant_config WHERE key = %s", (_FLAG,))
    _wipe()
    yield
    _wipe()


class TestAdminFlagsRoutes:
    def test_get_lists_flags_with_source(self, client, monkeypatch):
        monkeypatch.delenv("AGENTOS_STRICT_OUTPUT_SCHEMA", raising=False)
        resp = client.get("/admin/tenant-flags?tenant_id=fptshop", headers=_hdr(_ADMIN))
        assert resp.status_code == 200
        body = resp.json()
        assert body["tenant_id"] == "fptshop"
        flags = {f["key"]: f for f in body["flags"]}
        assert _FLAG in flags
        f = flags[_FLAG]
        # config-sot P3 added risk + security_sensitive markers (additive).
        assert set(f.keys()) == {
            "key", "label", "description", "enabled", "source",
            "risk", "security_sensitive",
        }
        # No override, no env → default.
        assert f["enabled"] is False
        assert f["source"] == "default"
        # strict_output_schema is neither live-action nor security-sensitive.
        assert f["risk"] is None
        assert f["security_sensitive"] is False

    def test_get_requires_tenant_id(self, client):
        resp = client.get("/admin/tenant-flags", headers=_hdr(_ADMIN))
        assert resp.status_code == 422  # missing required query param

    def test_get_requires_admin_403(self, client):
        resp = client.get("/admin/tenant-flags?tenant_id=fptshop", headers=_hdr(_NON_ADMIN))
        assert resp.status_code == 403

    def test_get_requires_auth(self, client):
        resp = client.get("/admin/tenant-flags?tenant_id=fptshop")
        assert resp.status_code in (401, 403)

    def test_put_sets_flag_and_get_reflects_tenant_source(self, client, monkeypatch):
        monkeypatch.delenv("AGENTOS_STRICT_OUTPUT_SCHEMA", raising=False)
        resp = client.put(
            "/admin/tenant-flags",
            json={"tenant_id": "fptshop", "flag_key": _FLAG, "enabled": True},
            headers=_hdr(_ADMIN),
        )
        assert resp.status_code == 200
        assert resp.json()["enabled"] is True
        assert resp.json()["source"] == "tenant"
        # GET now reflects the override with source=tenant.
        got = client.get("/admin/tenant-flags?tenant_id=fptshop", headers=_hdr(_ADMIN)).json()
        f = next(x for x in got["flags"] if x["key"] == _FLAG)
        assert f["enabled"] is True
        assert f["source"] == "tenant"

    def test_put_stores_text_bool_and_is_isolated(self, client, monkeypatch):
        monkeypatch.delenv("AGENTOS_STRICT_OUTPUT_SCHEMA", raising=False)
        client.put("/admin/tenant-flags",
                   json={"tenant_id": "long_chau", "flag_key": _FLAG, "enabled": True},
                   headers=_hdr(_ADMIN))
        # The value is stored as the TEXT string "true".
        assert tenant_config_store.get_value(get_store(), "long_chau", _FLAG) == "true"
        # Another tenant is unaffected (isolation).
        other = client.get("/admin/tenant-flags?tenant_id=fptshop", headers=_hdr(_ADMIN)).json()
        f = next(x for x in other["flags"] if x["key"] == _FLAG)
        assert f["source"] in ("env", "default")

    def test_put_emits_audit(self, client):
        client.put("/admin/tenant-flags",
                   json={"tenant_id": "fptshop", "flag_key": _FLAG, "enabled": True},
                   headers=_hdr(_ADMIN))
        events = [e for e in get_store().list_audit(page_size=200)[0]
                  if e.get("event_type") == "admin.flag.set"]
        match = [e for e in events
                 if e["payload"].get("tenant_id") == "fptshop"
                 and e["payload"].get("flag_key") == _FLAG]
        assert match, "expected admin.flag.set audit event"
        assert match[-1]["actor"] == _ADMIN
        assert match[-1]["payload"]["enabled"] is True

    def test_put_unknown_flag_400(self, client):
        resp = client.put(
            "/admin/tenant-flags",
            json={"tenant_id": "fptshop", "flag_key": "validation.bogus", "enabled": True},
            headers=_hdr(_ADMIN),
        )
        assert resp.status_code == 400

    def test_put_requires_admin_403(self, client):
        resp = client.put(
            "/admin/tenant-flags",
            json={"tenant_id": "fptshop", "flag_key": _FLAG, "enabled": True},
            headers=_hdr(_NON_ADMIN),
        )
        assert resp.status_code == 403

    def test_put_invalid_tenant_slug_422(self, client):
        resp = client.put(
            "/admin/tenant-flags",
            json={"tenant_id": "Bad Slug!", "flag_key": _FLAG, "enabled": True},
            headers=_hdr(_ADMIN),
        )
        assert resp.status_code == 422


# ── R-6: default-off unchanged ───────────────────────────────────────────────

class TestDefaultOffUnchanged:
    def test_untyped_team_activates_when_flag_unset(self, monkeypatch):
        """An untyped team still activates (fail-open) when no tenant has the flag
        set and no env override — proving the default behavior is unchanged.

        "Untyped" = the skill_specs carry no typed output schema, so the strict
        cross-skill contract check is the thing under test. The team MUST still
        carry skill_specs so it compiles to a RUNNABLE definition (the R-2
        NOT_RUNNABLE gate rejects a stepless bare graph) — spec presence is
        orthogonal to the strict-output-schema flag (which only acts when specs
        exist). Supply specs matching the graph nodes via a mocked session store."""
        monkeypatch.setenv("LLM_MOCK", "1")
        monkeypatch.delenv("AGENTOS_STRICT_OUTPUT_SCHEMA", raising=False)
        monkeypatch.delenv("AGENTOS_TEMPORAL_HOST", raising=False)
        from services.runtime.ai import activate_flow
        from services.tests.test_activate_flow import (
            _valid_graph, _RecordingStore, _default_session_specs,
        )

        class _SessStore:
            def get(self, sid):
                return {"analysis": {}, "skill_specs": _default_session_specs()}

        monkeypatch.setattr(
            "services.api.teams_session_store.get_teams_session_store",
            lambda: _SessStore(),
        )
        # tenant with no override → strict_output_schema(tenant_id) is False → pass.
        r = activate_flow.activate_workflow(
            "s1", _valid_graph(), "daily at 9:00", ["dept"], [], "user1",
            tenant_id="fptshop", store=_RecordingStore(),
        )
        assert r["ok"] is True


# ── TD-0221: every per-tenant override a resolver reads is admin-settable ────

def test_put_intake_from_example_reaches_its_resolver(client, monkeypatch):
    from services.api.config_flags import intake_from_example_enabled

    monkeypatch.delenv("AGENTOS_INTAKE_FROM_EXAMPLE", raising=False)
    assert intake_from_example_enabled(tenant_id="fptshop") is False
    resp = client.put(
        "/admin/tenant-flags",
        json={"tenant_id": "fptshop", "flag_key": "intake.from_example", "enabled": True},
        headers=_hdr(_ADMIN),
    )
    assert resp.status_code == 200 and resp.json()["source"] == "tenant"
    assert intake_from_example_enabled(tenant_id="fptshop") is True
    assert intake_from_example_enabled(tenant_id="long_chau") is False


def test_put_rerun_worker_reaches_its_resolver(client, monkeypatch):
    """TD-0619: the admin page writes the registry key ``ff.rerun_worker``; the resolver
    must read THAT key (it used to read ``ff.rerun_skill`` — a silent no-op write)."""
    from services.api.config_flags import ff_rerun_skill_enabled

    monkeypatch.delenv("FF_RERUN_SKILL", raising=False)
    assert ff_rerun_skill_enabled(tenant_id="fptshop") is False
    resp = client.put(
        "/admin/tenant-flags",
        json={"tenant_id": "fptshop", "flag_key": "ff.rerun_worker", "enabled": True},
        headers=_hdr(_ADMIN),
    )
    assert resp.status_code == 200 and resp.json()["source"] == "tenant"
    assert ff_rerun_skill_enabled(tenant_id="fptshop") is True
    assert ff_rerun_skill_enabled(tenant_id="long_chau") is False


def test_rerun_legacy_key_still_resolves_but_registry_key_wins(pg_store, monkeypatch, caplog):
    from services.api.config_flags import ff_rerun_skill_enabled
    from services.runtime import tenant_config_store

    monkeypatch.delenv("FF_RERUN_SKILL", raising=False)
    monkeypatch.setattr("services.api.app.get_store", lambda: pg_store)
    tenant_config_store.set_value(pg_store, "T", "ff.rerun_skill", "true")
    with caplog.at_level("WARNING", logger="agentos.config"):
        assert ff_rerun_skill_enabled(tenant_id="T") is True
    assert "legacy key ff.rerun_skill" in caplog.text
    tenant_config_store.set_value(pg_store, "T", "ff.rerun_worker", "false")
    assert ff_rerun_skill_enabled(tenant_id="T") is False


def test_put_kb_faq_autogen_reaches_its_resolver(client, monkeypatch):
    """#3194: the admin page can turn FAQ auto-generation on upload OFF per tenant; the
    resolver ``kb_derive`` / ``routes_kb_ocr`` read must see it, other tenants stay ON."""
    from services.api.config_flags_extra import kb_faq_autogen_enabled

    monkeypatch.delenv("AGENTOS_KB_FAQ_AUTOGEN", raising=False)
    assert kb_faq_autogen_enabled(tenant_id="fptshop") is True
    resp = client.put(
        "/admin/tenant-flags",
        json={"tenant_id": "fptshop", "flag_key": "kb.faq_autogen", "enabled": False},
        headers=_hdr(_ADMIN),
    )
    assert resp.status_code == 200 and resp.json()["source"] == "tenant"
    assert kb_faq_autogen_enabled(tenant_id="fptshop") is False
    assert kb_faq_autogen_enabled(tenant_id="long_chau") is True


def test_kb_faq_autogen_flag_default_and_source(monkeypatch):
    """No tenant override: default ON from code, env wins and is reported as ``env``."""
    flag = get_flag("kb.faq_autogen")
    assert flag is not None and not flag.security_sensitive and flag.risk is None
    monkeypatch.delenv("AGENTOS_KB_FAQ_AUTOGEN", raising=False)
    assert (flag.default_resolver(), flag.default_source_resolver()) == (True, "default")
    monkeypatch.setenv("AGENTOS_KB_FAQ_AUTOGEN", "false")
    assert (flag.default_resolver(), flag.default_source_resolver()) == (False, "env")


#: Override keys a resolver reads that are NOT (yet) in the admin registry. A ratchet:
#: this set may only SHRINK. ``rbac.parameterized`` is deliberately not tenant-editable
#: from the admin page (``kb.faq_autogen`` was registered by #3194).
_UNREGISTERED_OVERRIDE_KEYS = {"rbac.parameterized"}


def test_resolver_override_keys_are_registered_flags():
    import re
    from pathlib import Path

    api = Path(__file__).resolve().parents[1] / "api"
    read = set()
    for path in api.glob("config_flags*.py"):
        read |= set(re.findall(r'_tenant_flag_override\(\s*"([^"]+)"', path.read_text()))
    registered = {f.key for f in FEATURE_FLAGS}
    assert "intake.from_example" in read
    assert read - registered == _UNREGISTERED_OVERRIDE_KEYS
