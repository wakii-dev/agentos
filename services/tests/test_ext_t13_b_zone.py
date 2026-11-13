"""External MCP gateway T-13 (senior review) fix B — server rows across zones.

Real PostgreSQL clone with the production migrations, the real DDL text and seed writers.
Red when reverted:
  * B4 (1) no schema guard → ``test_schema_refuses_a_transport_on_an_external_row``,
    ``test_the_guard_is_idempotent_and_degrades_on_a_legacy_row``
  * B4 (2) internal aegis refresh lists an external row →
    ``test_aegis_refresh_lists_internal_rows_only``
  * B4 (3) the seed writes a transport on an external server →
    ``test_seed_refuses_a_transport_on_an_external_server``
  * B5 an external row seeded before any refresh gets ``{}`` →
    ``test_seeded_external_row_gets_the_profile_token_header``,
    ``test_reseed_heals_an_external_row_left_without_headers``
"""
from __future__ import annotations

from pathlib import Path

import psycopg
import pytest

from services.runtime.tools.mcp_schema_ddl import apply_to as apply_hub
from services.runtime.workforce_seed import writers
from services.runtime.workforce_seed.loader import PackValidationError
from services.runtime.workforce_seed.pack_v2 import SCHEMA_V2

TENANT = "t-ext13b"
EXT_SERVER = "meta-pages"  # contract zone external (tools/mcp_mock/fixtures)
HEADER = "X-Sample-Vendor-Access"
EXT_URL = "http://agentos-mcp-external-gateway.agentos-external.svc.cluster.local/mcp"
CONSTRAINT = "chk_mcp_servers_zone_transport"


def _insert(conn, key: str, *, zone: str, transport: str | None) -> None:
    with conn.cursor() as cur:
        cur.execute("INSERT INTO mcp_servers (id, tenant_id, server_key, base_url, zone, "
                    " transport) VALUES (%s, %s, %s, 'https://mcp.example.test/mcp', %s, %s)",
                    (f"mcps_{key}", TENANT, key, zone, transport))
    conn.commit()


def _validated(conn) -> bool | None:
    with conn.cursor() as cur:
        cur.execute("SELECT convalidated FROM pg_constraint WHERE conname = %s", (CONSTRAINT,))
        row = cur.fetchone()
    return None if row is None else bool(row["convalidated"])


def _drop_guard(conn) -> None:
    with conn.cursor() as cur:
        cur.execute(f"ALTER TABLE mcp_servers DROP CONSTRAINT IF EXISTS {CONSTRAINT}")
    conn.commit()


# ── B4 (1) schema ────────────────────────────────────────────────────────────


def test_schema_refuses_a_transport_on_an_external_row(pg_conn):
    apply_hub(pg_conn)
    apply_hub(pg_conn)  # idempotent
    assert _validated(pg_conn) is True
    _insert(pg_conn, "inside-x", zone="internal", transport="aegis")
    with pytest.raises(psycopg.errors.CheckViolation):
        _insert(pg_conn, "vendor-x", zone="external", transport="aegis")
    pg_conn.rollback()
    _insert(pg_conn, "vendor-y", zone="external", transport=None)
    with pytest.raises(psycopg.errors.CheckViolation):
        with pg_conn.cursor() as cur:
            cur.execute("UPDATE mcp_servers SET transport = 'aegis' WHERE server_key = "
                        "'vendor-y'")
    pg_conn.rollback()


def test_the_guard_is_idempotent_and_degrades_on_a_legacy_row(pg_conn):
    _drop_guard(pg_conn)
    _insert(pg_conn, "legacy-x", zone="external", transport="aegis")
    apply_hub(pg_conn)  # no crash: added NOT VALID, a WARNING names it
    assert _validated(pg_conn) is False
    with pytest.raises(psycopg.errors.CheckViolation):  # new rows refused already
        _insert(pg_conn, "vendor-x", zone="external", transport="aegis")
    pg_conn.rollback()
    with pg_conn.cursor() as cur:
        cur.execute("UPDATE mcp_servers SET transport = NULL WHERE server_key = 'legacy-x'")
    pg_conn.commit()
    apply_hub(pg_conn)  # the next migrate validates it
    assert _validated(pg_conn) is True


# ── B4 (2) internal aegis refresh ────────────────────────────────────────────


def test_aegis_refresh_lists_internal_rows_only(pg_conn):
    from services.runtime.tools.mcp_catalog_aegis import aegis_servers

    _drop_guard(pg_conn)  # a legacy row the schema guard could not validate
    _insert(pg_conn, "inside-x", zone="internal", transport="aegis")
    _insert(pg_conn, "vendor-x", zone="external", transport="aegis")
    assert [s["server_key"] for s in aegis_servers(pg_conn, tenant_id=TENANT)] == ["inside-x"]


# ── B4 (3) seed ──────────────────────────────────────────────────────────────


def test_seed_refuses_a_transport_on_an_external_server(pg_store, monkeypatch):
    monkeypatch.setenv("AGENTOS_MCP_EXTERNAL_GATEWAY_URL", EXT_URL)
    pack = {"schema": SCHEMA_V2, "pack_id": "p13",
            "mcp_servers": [{"server_key": EXT_SERVER, "token_strategy": "skill_owner_secret",
                             "transport": "aegis"}]}
    with pg_store._conn() as conn:
        with pytest.raises(PackValidationError, match="transport"):
            writers._seed_servers(pg_store, conn, pack, TENANT, {})
        conn.rollback()
        assert pg_store._fetchone(conn, "SELECT 1 FROM mcp_servers WHERE tenant_id = ?",
                                  (TENANT,)) is None


# ── B5 seeded external row ───────────────────────────────────────────────────


def _profiles(conn) -> None:
    from services.runtime.tools.vendor_profiles import seed_profiles

    root = Path(__file__).resolve().parents[1] / "runtime" / "workforce_seed" / "vendor_profiles"
    seed_profiles(conn, root)
    with conn.cursor() as cur:
        cur.execute("UPDATE vendor_profiles SET profile = jsonb_set(profile, "
                    "'{auth,token_header}', to_jsonb(%s::text)) WHERE server_key = %s",
                    (HEADER, EXT_SERVER))
        assert cur.rowcount == 1
    conn.commit()


def _headers(store, conn) -> dict:
    row = store._fetchone(conn, "SELECT credential_headers FROM mcp_servers WHERE "
                                "tenant_id = ? AND server_key = ?", (TENANT, EXT_SERVER))
    return row["credential_headers"]


def _pack() -> dict:
    return {"schema": SCHEMA_V2, "pack_id": "p13",
            "mcp_servers": [{"server_key": EXT_SERVER, "token_strategy": "skill_owner_secret"}]}


def test_seeded_external_row_gets_the_profile_token_header(pg_store, monkeypatch):
    from services.runtime.tools.mcp_credentials_resolve import credential_headers

    monkeypatch.setenv("AGENTOS_MCP_EXTERNAL_GATEWAY_URL", EXT_URL)
    with pg_store._conn() as conn:
        _profiles(conn)
        writers._seed_servers(pg_store, conn, _pack(), TENANT, {})
        assert _headers(pg_store, conn) == {HEADER: "secret"}
        # the hub's own rule accepts it: no "chưa khai header" policy refusal on first call
        assert credential_headers(conn, tenant_id=TENANT, server_key=EXT_SERVER) == {
            HEADER: "secret"}


def test_reseed_heals_an_external_row_left_without_headers(pg_store, monkeypatch):
    monkeypatch.setenv("AGENTOS_MCP_EXTERNAL_GATEWAY_URL", EXT_URL)
    with pg_store._conn() as conn:
        _profiles(conn)
        writers._seed_servers(pg_store, conn, _pack(), TENANT, {})
        pg_store._exec(conn, "UPDATE mcp_servers SET credential_headers = '{}'::jsonb "
                             "WHERE tenant_id = ?", (TENANT,))
        writers._seed_servers(pg_store, conn, _pack(), TENANT, {})
        assert _headers(pg_store, conn) == {HEADER: "secret"}
        # an operator's non-empty value is never overwritten by the default
        pg_store._exec(conn, "UPDATE mcp_servers SET credential_headers = "
                             "'{\"X-Operator-Token\": \"secret\"}'::jsonb WHERE tenant_id = ?",
                       (TENANT,))
        writers._seed_servers(pg_store, conn, _pack(), TENANT, {})
        assert _headers(pg_store, conn) == {"X-Operator-Token": "secret"}
