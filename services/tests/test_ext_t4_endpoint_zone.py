"""mcp-external-gateway T-4 — mcp_endpoints zone + allowed_hosts (R-2/R-3/R-11): host
rule, one zone per server, no cross-env for external, URL host in allow-list, resolve
re-check, render ``egress_allow_list``. Real PostgreSQL clone (``pg_conn``)."""
from __future__ import annotations

import pytest

from services.runtime.tools import mcp_endpoints as reg

SK = "acme-social"
SK_INT = "jira-confluence"
HOST = "graph.acme-social.example"
MOCK = "http://agentos-mcp-ext-mock.agentos-external.svc.cluster.local:8080"


@pytest.fixture(autouse=True)
def _known(monkeypatch):
    monkeypatch.setattr(reg, "known_server_keys", lambda conn: {SK, SK_INT})


def _put(conn, env, sk=SK, **fields):
    return reg.upsert_endpoint(conn, server_key=sk, environment=env, fields=fields,
                               actor="admin.platform")


def _ext(conn, env, **over):
    fields = {"zone": "external", "base_url": f"https://{HOST}", "auth_method":
              "client_credentials", "allowed_hosts": [HOST], **over}
    return _put(conn, env, **fields)


def _code(fn) -> str:
    with pytest.raises(reg.EndpointRefused) as exc:
        fn()
    return exc.value.code


@pytest.mark.parametrize("host", ["10.0.0.1", "169.254.169.254", "localhost", "*.acme.example",
                                  "acme.example:443", "https://acme.example", "a/b.example",
                                  "postgres.agentos-infra.svc.cluster.local", "box.local",
                                  "metadata.google.internal", "2130706433", "nodot"])
def test_allowed_host_rule_refuses_non_internet_names(host):
    with pytest.raises(reg.EndpointRefused) as exc:
        reg.normalize_host(host)
    assert exc.value.code == "invalid_allowed_host"


def test_allowed_hosts_are_normalised(pg_conn):
    out = _ext(pg_conn, "ci", allowed_hosts=f"{HOST.upper()}., auth.acme-social.example")
    assert out["row"]["allowed_hosts"] == ["auth.acme-social.example", HOST]
    assert out["row"]["zone"] == "external" and out["row"]["status"] == "ready"


def test_external_rules(pg_conn):
    assert _code(lambda: _ext(pg_conn, "ci", allowed_hosts=[])) == "external_needs_hosts"
    assert _code(lambda: _ext(pg_conn, "ci", base_url="https://other.example")) == \
        "host_not_allowed"
    assert _code(lambda: _ext(pg_conn, "ci",
                              base_url="http://agentos-mcp-gateway.agentos.svc.cluster.local")
                 ) == "host_not_allowed"                         # R-3: never inward
    _ext(pg_conn, "prod")
    # R-11: ci never borrows the prod app/URL
    assert _code(lambda: _put(pg_conn, "ci", zone="external", cross_env_of="prod",
                              allowed_hosts=[HOST])) == "external_no_cross_env"
    assert _code(lambda: _put(pg_conn, "ci", cross_env_of="prod")) == "external_no_cross_env"


def test_in_zone_mock_url_is_allowed(pg_conn):
    row = _ext(pg_conn, "ci", base_url=MOCK)["row"]
    assert row["base_url"] == MOCK
    ep = reg.resolve_active(pg_conn, SK, environment="ci")
    assert ep.zone == "external" and ep.allowed_hosts == (HOST,)


def test_one_zone_per_server_and_new_rows_inherit_it(pg_conn):
    _ext(pg_conn, "ci")
    assert _code(lambda: _put(pg_conn, "uat", zone="internal",
                              base_url="https://x.example", auth_method="pat")) == "zone_mismatch"
    row = _put(pg_conn, "uat", base_url=f"https://{HOST}", auth_method="client_credentials",
               allowed_hosts=[HOST])["row"]
    assert row["zone"] == "external"
    assert _code(lambda: _put(pg_conn, "ci", sk=SK_INT, base_url="https://jira.example",
                              auth_method="pat", allowed_hosts=["jira.example"])) == \
        "hosts_need_external_zone"


def test_internal_rows_unchanged(pg_conn):
    row = _put(pg_conn, "ci", sk=SK_INT, base_url="https://jira-ci.example.com",
               auth_method="pat")["row"]
    assert (row["zone"], row["allowed_hosts"]) == ("internal", [])
    assert reg.resolve_active(pg_conn, SK_INT, environment="ci").zone == "internal"


def test_zone_or_hosts_change_demotes_verified(pg_conn):
    _ext(pg_conn, "ci")
    reg.verify_endpoint(pg_conn, server_key=SK, environment="ci", actor="admin")
    out = _put(pg_conn, "ci", allowed_hosts=[HOST, "auth.acme-social.example"])
    assert out["row"]["status"] == "ready" and "allowed_hosts" in out["changes"]


def test_resolve_rechecks_the_allow_list(pg_conn):
    _ext(pg_conn, "ci")
    with pg_conn.cursor() as cur:   # a row written around the store (old data / hand edit)
        cur.execute("UPDATE mcp_endpoints SET base_url = 'https://evil.example' "
                    "WHERE server_key = %s", (SK,))
    pg_conn.commit()
    with pytest.raises(reg.EndpointUnresolved) as exc:
        reg.resolve_active(pg_conn, SK, environment="ci")
    assert exc.value.reason == "host_not_allowed"


def test_render_returns_the_egress_allow_list_per_environment(pg_conn):
    _ext(pg_conn, "ci", allowed_hosts=[HOST, "sandbox.acme-social.example"])
    _ext(pg_conn, "prod")
    _put(pg_conn, "ci", sk=SK_INT, base_url="https://jira-ci.example.com", auth_method="pat")
    ci = reg.render_gateway_values(pg_conn, "ci")
    assert ci["egress_allow_list"] == [HOST, "sandbox.acme-social.example"]
    assert {t["server_key"]: t["zone"] for t in ci["targets"]} == {SK: "external",
                                                                   SK_INT: "internal"}
    prod = reg.render_gateway_values(pg_conn, "prod")
    assert prod["egress_allow_list"] == [HOST]       # ci-only sandbox host never in prod
    assert reg.render_gateway_values(pg_conn, "uat")["egress_allow_list"] == []
