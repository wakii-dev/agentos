"""MCP endpoint registry per FRT environment (B 2026-10-25): resolve the active env,
cross-environment borrow, fail-loud setting, R-12 guard, secret-shaped cells, header rule,
verified → ready demotion, render for the deploy step, idempotent migration.
Real PostgreSQL clone (``pg_conn``)."""
from __future__ import annotations

import pytest

from services.api.config_integrations import get_platform_environment
from services.runtime.migrations.mcp_endpoints import apply_postgres
from services.runtime.tools import mcp_endpoints as reg

SK = "jira-confluence"      # a contract fixture ⇒ a known server key
SK2 = "bravo"
URL_CI = "https://jira-ci.example.com"
URL_UAT = "https://jira-uat.example.com"


def _put(conn, env, sk=SK, **fields):
    return reg.upsert_endpoint(conn, server_key=sk, environment=env, fields=fields,
                               actor="admin.platform")


@pytest.fixture
def ci_env(monkeypatch):
    monkeypatch.setenv("AGENTOS_PLATFORM_ENVIRONMENT", "ci")


def test_migration_applies_twice(pg_conn):
    apply_postgres(pg_conn)
    apply_postgres(pg_conn)
    with pg_conn.cursor() as cur:
        cur.execute("SELECT to_regclass('mcp_endpoints') AS t")
        assert cur.fetchone()["t"] == "mcp_endpoints"


@pytest.mark.parametrize("value", ["", "  ", "staging", "PRODUCTION"])
def test_missing_or_unknown_platform_environment_fails_loud(monkeypatch, value):
    monkeypatch.setenv("AGENTOS_PLATFORM_ENVIRONMENT", value)
    with pytest.raises(ValueError, match="AGENTOS_PLATFORM_ENVIRONMENT"):
        get_platform_environment()


def test_unset_platform_environment_never_defaults_to_prod(monkeypatch, pg_conn):
    monkeypatch.delenv("AGENTOS_PLATFORM_ENVIRONMENT", raising=False)
    _put(pg_conn, "prod", base_url="https://jira.example.com", auth_method="pat")
    with pytest.raises(ValueError):
        reg.resolve_active(pg_conn, SK)


def test_kind_overlay_pins_ci():
    from pathlib import Path
    root = Path(__file__).resolve().parents[2]
    for chart in ("agentos-api", "agentos-worker"):
        text = (root / "infra/helm" / chart / "values-local.yaml").read_text()
        assert 'AGENTOS_PLATFORM_ENVIRONMENT: "ci"' in text, chart


def test_active_endpoint_is_the_row_of_the_deployment_environment(pg_conn, ci_env):
    _put(pg_conn, "ci", base_url=URL_CI, auth_method="pat",
         credential_headers=["X-Jira-Token"], gateway_target="jira-confluence")
    _put(pg_conn, "uat", base_url=URL_UAT, auth_method="pat")
    ep = reg.resolve_active(pg_conn, SK)
    assert (ep.environment, ep.source_environment, ep.base_url) == ("ci", "ci", URL_CI)
    assert ep.credential_headers == ["X-Jira-Token"] and not ep.cross_env
    assert reg.resolve_active(pg_conn, SK, environment="uat").base_url == URL_UAT


def test_cross_environment_row_borrows_the_other_url(pg_conn, ci_env):
    _put(pg_conn, "uat", base_url=URL_UAT, auth_method="service_account")
    out = _put(pg_conn, "ci", cross_env_of="uat", notes="Hệ thống chưa có CI")
    assert out["row"]["base_url"] == "" and out["row"]["status"] == "ready"
    ep = reg.resolve_active(pg_conn, SK)
    assert ep.cross_env and ep.source_environment == "uat"
    assert (ep.base_url, ep.auth_method) == (URL_UAT, "service_account")


def test_cross_environment_refusals(pg_conn, ci_env):
    with pytest.raises(reg.EndpointRefused) as exc:
        _put(pg_conn, "ci", cross_env_of="ci")
    assert exc.value.code == "invalid_cross_env"
    with pytest.raises(reg.EndpointRefused) as exc:
        _put(pg_conn, "ci", cross_env_of="uat", base_url=URL_CI)
    assert exc.value.code == "cross_env_has_url"
    _put(pg_conn, "ci", cross_env_of="uat")       # target not declared yet
    with pytest.raises(reg.EndpointUnresolved) as un:
        reg.resolve_active(pg_conn, SK)
    assert un.value.reason == "cross_env_target_missing"


def test_planned_or_absent_row_is_never_active(pg_conn, ci_env):
    with pytest.raises(reg.EndpointUnresolved) as un:
        reg.resolve_active(pg_conn, SK)
    assert un.value.reason == "no_row"
    _put(pg_conn, "ci", notes="URL chưa có")
    with pytest.raises(reg.EndpointUnresolved) as un:
        reg.resolve_active(pg_conn, SK)
    assert un.value.reason == "planned"


@pytest.mark.parametrize("url", [
    "http://jira.example.com", "https://127.0.0.1", "https://169.254.169.254/latest",
    "https://10.0.0.5", "https://[::ffff:127.0.0.1]", "https://user:pw@jira.example.com",
    "https://localhost:8443", "https://2130706433",
])
def test_unsafe_url_is_refused_and_nothing_written(pg_conn, url):
    with pytest.raises(reg.EndpointRefused) as exc:
        _put(pg_conn, "ci", base_url=url, auth_method="pat")
    assert exc.value.field == "base_url"
    assert reg.get_endpoint(pg_conn, SK, "ci") is None


def test_unknown_server_key_is_refused(pg_conn):
    with pytest.raises(reg.EndpointRefused) as exc:
        _put(pg_conn, "ci", sk="not-a-system", base_url=URL_CI, auth_method="pat")
    assert exc.value.code == "unknown_server_key"


def _fake_secrets() -> list[str]:  # built at run time: no literal credential in the file
    return ["gl" + "pat-" + "A1b2C3d4E5f6G7h8I9j0K1", "pass" + "word: hunter2",
            "Bearer " + "abcdefghijklmnopqrstu12345", "mật khẩu = 1234"]


@pytest.mark.parametrize("field", ["test_account", "notes", "rate_limit"])
def test_secret_shaped_cells_are_refused(pg_conn, field):
    for value in _fake_secrets():
        with pytest.raises(reg.EndpointRefused) as exc:
            _put(pg_conn, "ci", **{field: value})
        assert exc.value.code in ("looks_like_secret", "invalid_test_account"), value
        assert value not in str(exc.value)


def test_test_account_is_a_name_only(pg_conn):
    with pytest.raises(reg.EndpointRefused) as exc:
        _put(pg_conn, "ci", test_account="svc.agentos:abc")
    assert exc.value.code == "invalid_test_account"
    assert _put(pg_conn, "ci", test_account="svc.agentos")["row"]["test_account"] == "svc.agentos"


@pytest.mark.parametrize("headers", [["Authorization"], ["bad name"], ["Cookie"],
                                     ["X-A", "x-a"]])
def test_credential_headers_follow_the_hub_rule(pg_conn, headers):
    with pytest.raises(reg.EndpointRefused) as exc:
        _put(pg_conn, "ci", credential_headers=headers)
    assert exc.value.code == "invalid_credential_headers"


def test_ready_needs_url_and_auth(pg_conn):
    with pytest.raises(reg.EndpointRefused):
        _put(pg_conn, "ci", status="ready")
    with pytest.raises(reg.EndpointRefused):
        _put(pg_conn, "ci", base_url=URL_CI, status="ready")
    assert _put(pg_conn, "ci", base_url=URL_CI)["row"]["status"] == "planned"
    assert _put(pg_conn, "ci", auth_method="pat")["row"]["status"] == "ready"


def test_verify_then_material_change_demotes_to_ready(pg_conn):
    with pytest.raises(reg.EndpointRefused):
        reg.verify_endpoint(pg_conn, server_key=SK, environment="ci", actor="a")
    _put(pg_conn, "ci", base_url=URL_CI, auth_method="pat")
    row = reg.verify_endpoint(pg_conn, server_key=SK, environment="ci", actor="admin.platform")
    assert row["status"] == "verified" and row["verified_by"] == "admin.platform"
    kept = _put(pg_conn, "ci", notes="đã chạy conformance")
    assert kept["row"]["status"] == "verified"
    moved = _put(pg_conn, "ci", base_url="https://jira-ci2.example.com")
    assert moved["row"]["status"] == "ready" and moved["row"]["verified_at"] is None
    assert moved["changes"]["status"] == ["verified", "ready"]


def test_render_gateway_values_lists_targets_and_unresolved(pg_conn):
    _put(pg_conn, "ci", base_url=URL_CI + "/rest", auth_method="pat",
         credential_headers=["X-Jira-Token"])
    _put(pg_conn, "ci", sk=SK2, notes="chưa có URL")
    doc = reg.render_gateway_values(pg_conn, "ci")
    assert doc["environment"] == "ci"
    [target] = doc["targets"]
    assert target["gateway_target"] == SK and target["allowed_host"] == "jira-ci.example.com"
    assert doc["unresolved"] == [{"server_key": SK2, "reason": "planned"}]


def test_no_url_ever_comes_from_a_pack():
    """The pack door stays closed (B-lib2 R-12): v2 packs declare server_key only."""
    import inspect

    from services.runtime.workforce_seed import pack_tools, writers
    assert "mcp_endpoints" not in inspect.getsource(writers)
    assert "mcp_endpoints" not in inspect.getsource(pack_tools)
