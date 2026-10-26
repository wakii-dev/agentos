"""mcp-external-gateway T-9 — the catalog refresh knows the zone (R-8, T-4 request 4).

A refresh of the EXTERNAL gateway creates its servers in zone ``external`` pointing at
the external gateway endpoint (so ``mcp:<server>.<tool>`` routes there); a server of the
other zone is never moved and its tools are skipped + reported; "disable what the gateway
no longer lists" stays inside the refreshing zone. Real PostgreSQL clone (``pg_conn``).
"""
from __future__ import annotations

import pytest

from services.runtime.tools import mcp_catalog_sync as sync
from services.runtime.tools import mcp_policy
from services.runtime.tools.mcp_schema_ddl import apply_to

TENANT = "fptshop"
GW_INT = "http://agentos-mcp-gateway.agentos.svc.cluster.local/mcp"
GW_EXT = "http://agentos-mcp-external-gateway.agentos-external.svc.cluster.local/mcp"
IN = {"type": "object", "properties": {"q": {"type": "string"}}}
READ = {"readOnlyHint": True}


def _tool(name: str) -> dict:
    return {"name": name, "description": name, "inputSchema": IN, "annotations": READ}


@pytest.fixture
def db(pg_conn):
    apply_to(pg_conn)
    mcp_policy.invalidate_policy_cache()
    return pg_conn


def _refresh(conn, tools, endpoint, zone=None):
    kw = {} if zone is None else {"zone": zone}
    return sync.apply_refresh(conn, tenant_id=TENANT, tools=tools, endpoint=endpoint,
                              actor="admin", **kw)


def _server(conn, key):
    with conn.cursor() as cur:
        cur.execute("SELECT zone, base_url FROM mcp_servers WHERE tenant_id=%s AND server_key=%s",
                    (TENANT, key))
        return cur.fetchone()


def _enabled(conn, key, tool):
    with conn.cursor() as cur:
        cur.execute("SELECT enabled FROM mcp_server_tools WHERE tenant_id=%s AND server_key=%s "
                    "AND tool_name=%s", (TENANT, key, tool))
        return cur.fetchone()["enabled"]


def test_external_refresh_creates_external_rows_routed_to_external_gateway(db):
    report = _refresh(db, [_tool("meta-pages_list_comments")], GW_EXT, zone="external")
    assert report.upserted == ["mcp:meta-pages.list_comments"]
    assert _server(db, "meta-pages") == {"zone": "external", "base_url": GW_EXT}


def test_default_refresh_stays_internal(db):
    _refresh(db, [_tool("inside_get_headcount")], GW_INT)
    assert _server(db, "inside") == {"zone": "internal", "base_url": GW_INT}


def test_a_refresh_never_moves_a_server_of_the_other_zone(db):
    _refresh(db, [_tool("inside_get_headcount")], GW_INT)
    report = _refresh(db, [_tool("inside_get_headcount"), _tool("meta-pages_list_comments")],
                      GW_EXT, zone="external")
    assert report.upserted == ["mcp:meta-pages.list_comments"]
    assert [s["name"] for s in report.skipped] == ["mcp:inside.get_headcount"]
    assert report.skipped[0]["reason"].startswith("zone_mismatch")
    assert _server(db, "inside") == {"zone": "internal", "base_url": GW_INT}
    # …and the other way round: an external tool listed by the internal gateway is skipped
    back = _refresh(db, [_tool("inside_get_headcount"), _tool("meta-pages_list_comments")],
                    GW_INT)
    assert [s["name"] for s in back.skipped] == ["mcp:meta-pages.list_comments"]


def test_disable_missing_stays_inside_the_refreshing_zone(db):
    _refresh(db, [_tool("inside_get_headcount")], GW_INT)
    _refresh(db, [_tool("meta-pages_list_comments")], GW_EXT, zone="external")
    # the external answer does not list inside → inside must stay enabled
    _refresh(db, [_tool("meta-pages_get_comment")], GW_EXT, zone="external")
    assert _enabled(db, "inside", "get_headcount") is True
    assert _enabled(db, "meta-pages", "list_comments") is False      # same zone: disabled
    _refresh(db, [_tool("inside_get_headcount")], GW_INT)
    assert _enabled(db, "meta-pages", "get_comment") is True


def test_unknown_zone_fails_loud(db):
    with pytest.raises(ValueError):
        _refresh(db, [_tool("inside_get_headcount")], GW_INT, zone="dmz")
