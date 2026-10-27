"""mcp-external-gateway T-4 — schema: migrations idempotent, zone columns + CHECKs,
vendor columns on mcp_credentials, vendor_profiles append-only, internal_only/
marketing_public egress tier. Real PostgreSQL clone (``pg_conn``)."""
from __future__ import annotations

import psycopg
import pytest

from services.runtime import data_classes as dc
from services.runtime.migrations import mcp_credentials, mcp_endpoints, mcp_hub, vendor_profiles

TENANT = "t-ext"


def _cols(conn, table: str) -> dict[str, str]:
    with conn.cursor() as cur:
        cur.execute("SELECT column_name, data_type FROM information_schema.columns "
                    "WHERE table_name = %s", (table,))
        return {r["column_name"]: r["data_type"] for r in cur.fetchall()}


def _refused(conn, sql: str, params=()) -> str:
    with pytest.raises(psycopg.errors.CheckViolation) as exc, conn.cursor() as cur:
        cur.execute(sql, params)
    conn.rollback()
    return exc.value.diag.constraint_name or ""


def test_every_t4_migration_applies_twice(pg_conn):
    for mod in (mcp_hub, mcp_credentials, mcp_endpoints, vendor_profiles):
        mod.apply_postgres(pg_conn)
        mod.apply_postgres(pg_conn)
    assert {"zone"} <= set(_cols(pg_conn, "mcp_servers"))
    assert {"zone", "allowed_hosts"} <= set(_cols(pg_conn, "mcp_endpoints"))
    assert {"credential_kind", "account_kind", "account_ref", "refresh_vault_ref", "scopes",
            "refresh_expires_at", "last_refreshed_at"} <= set(_cols(pg_conn, "mcp_credentials"))
    assert _cols(pg_conn, "vendor_profiles")["profile"] == "jsonb"
    assert "actor" in _cols(pg_conn, "vendor_profile_versions")


def test_mcp_servers_zone_defaults_internal_and_is_closed(pg_conn):
    with pg_conn.cursor() as cur:
        cur.execute("INSERT INTO mcp_servers (id, tenant_id, server_key, base_url) "
                    "VALUES ('s1', %s, 'acme-social', 'https://x.example.com') RETURNING zone",
                    (TENANT,))
        assert cur.fetchone()["zone"] == "internal"
    assert _refused(pg_conn, "UPDATE mcp_servers SET zone = 'outside' WHERE id = 's1'") == \
        "chk_mcp_servers_zone"


def _endpoint(zone: str, hosts: str, cross: str | None = None) -> tuple[str, tuple]:
    return ("INSERT INTO mcp_endpoints (server_key, environment, zone, allowed_hosts, "
            "cross_env_of, updated_by) VALUES ('acme-social', 'ci', %s, %s::jsonb, %s, 't')",
            (zone, hosts, cross))


def test_mcp_endpoints_external_checks(pg_conn):
    assert _refused(pg_conn, *_endpoint("external", "[]")) == \
        "chk_mcp_endpoints_external_hosts"
    assert _refused(pg_conn, *_endpoint("internal", '["api.acme.example"]')) == \
        "chk_mcp_endpoints_external_hosts"
    assert _refused(pg_conn, *_endpoint("external", '["api.acme.example"]', "prod")) == \
        "chk_mcp_endpoints_external_no_cross_env"
    assert _refused(pg_conn, *_endpoint("external", '{"a": 1}')) in {
        "chk_mcp_endpoints_hosts_array", "chk_mcp_endpoints_external_hosts"}
    with pg_conn.cursor() as cur:
        cur.execute(*_endpoint("external", '["api.acme.example"]'))
    pg_conn.commit()


def _cred(kind: str, account_kind: str | None, ref: str, refresh: str | None = None):
    return ("INSERT INTO mcp_credentials (id, tenant_id, owner_sub, server_key, vault_ref, "
            "expires_at, consent_at, consent_text_version, created_by, credential_kind, "
            "account_kind, account_ref, refresh_vault_ref) VALUES ('c1', %s, 'owner', "
            "'acme-social', 'k', NOW() + interval '1 hour', NOW(), 'v1', 'owner', %s, %s, %s, "
            "%s)", (TENANT, kind, account_kind, ref, refresh))


def test_mcp_credentials_vendor_shape(pg_conn):
    # a vendor token must name its account by an opaque vendor id (no PII shape)
    assert _refused(pg_conn, *_cred("vendor_oauth", None, "1234")) == \
        "chk_mcp_credentials_vendor_shape"
    assert _refused(pg_conn, *_cred("vendor_oauth", "page", "an chi@x")) == \
        "chk_mcp_credentials_vendor_shape"
    # a PAT carries no vendor fields
    assert _refused(pg_conn, *_cred("pat", "page", "1234")) == \
        "chk_mcp_credentials_vendor_shape"
    assert _refused(pg_conn, *_cred("vendor_oauth", "inbox", "1234")) == \
        "chk_mcp_credentials_account_kind"
    with pg_conn.cursor() as cur:
        cur.execute(*_cred("vendor_oauth", "page", "1029384756", "vault-ref-refresh"))
        cur.execute("SELECT credential_kind, scopes FROM mcp_credentials WHERE id = 'c1'")
        row = cur.fetchone()
    assert (row["credential_kind"], row["scopes"]) == ("vendor_oauth", [])
    pg_conn.rollback()


def test_existing_pat_rows_keep_working(pg_conn):
    with pg_conn.cursor() as cur:
        cur.execute("INSERT INTO mcp_credentials (id, tenant_id, owner_sub, server_key, "
                    "vault_ref, expires_at, consent_at, consent_text_version, created_by) "
                    "VALUES ('c2', %s, 'o', 'jira-confluence', 'k', NOW() + interval '1 day', "
                    "NOW(), 'v1', 'o') RETURNING credential_kind, account_ref", (TENANT,))
        assert dict(cur.fetchone()) == {"credential_kind": "pat", "account_ref": ""}
    pg_conn.rollback()


def test_vendor_profile_versions_are_append_only_and_profiles_never_deleted(pg_conn):
    doc = '{"server_key": "acme-social", "kind": "vendor_rest"}'
    with pg_conn.cursor() as cur:
        cur.execute("INSERT INTO vendor_profiles (server_key, kind, profile, profile_hash, "
                    "updated_by) VALUES ('acme-social', 'vendor_rest', %s::jsonb, 'h', 't')",
                    (doc,))
        cur.execute("INSERT INTO vendor_profile_versions (server_key, version, action, status, "
                    "profile, profile_hash, actor) VALUES ('acme-social', 1, 'create', "
                    "'active', %s::jsonb, 'h', 't')", (doc,))
    pg_conn.commit()
    for sql in ("UPDATE vendor_profile_versions SET actor = 'x'",
                "DELETE FROM vendor_profile_versions",
                "DELETE FROM vendor_profiles"):
        with pytest.raises(psycopg.errors.InsufficientPrivilege), pg_conn.cursor() as cur:
            cur.execute(sql)
        pg_conn.rollback()


def test_vendor_profile_doc_must_mirror_key_and_kind(pg_conn):
    assert _refused(pg_conn, "INSERT INTO vendor_profiles (server_key, kind, profile, "
                    "profile_hash, updated_by) VALUES ('acme-social', 'vendor_mcp', "
                    "'{\"server_key\": \"acme-social\", \"kind\": \"vendor_rest\"}', 'h', 't')"
                    ) == "chk_vendor_profiles_doc"
    assert _refused(pg_conn, "INSERT INTO vendor_profiles (server_key, kind, profile, "
                    "profile_hash, updated_by) VALUES ('acme_social', 'vendor_rest', "
                    "'{\"server_key\": \"acme_social\", \"kind\": \"vendor_rest\"}', 'h', 't')"
                    ) == "chk_vendor_profiles_server_key"


def test_egress_tier_is_fail_closed():
    assert dc.egress_tier_of_class("marketing_public") == dc.EXTERNAL_PUBLIC
    for cls in ("internal_only", "fund_report", "internal_account", "brand_new_class", ""):
        assert dc.egress_tier_of_class(cls) == dc.INTERNAL_ONLY, cls
    assert dc.category_of_class("internal_only") == dc.BUSINESS
    assert dc.category_of_class("marketing_public") == dc.BUSINESS
    assert dc.internal_only_classes(["marketing_public", "Fund_Report", "x"]) == \
        ["fund_report", "x"]
