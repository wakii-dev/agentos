"""Server opt-in for the reserved Aegis tenant argument (mail-worker AD-8)."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from services.runtime.tools.mcp_policy import invalidate_policy_cache, resolve_tool_policy
from services.runtime.workforce_seed import load_pack
from services.runtime.workforce_seed.pack_v2 import SCHEMA_V2
from services.runtime.workforce_seed.writers import _seed_servers

TENANT = "fptshop"
SERVER = "tenant-arg-test"
TOOL = "lookup"
PACKS = Path(__file__).resolve().parents[1] / "runtime" / "workforce_seed" / "packs"


def _seed(store, conn, **server_fields):
    pack = {"schema": SCHEMA_V2, "pack_id": SERVER,
            "mcp_servers": [{"server_key": SERVER, **server_fields}]}
    schema = {"type": "object"}
    tools = {(SERVER, TOOL): {"name": TOOL, "input_schema": schema, "output_schema": schema}}
    _seed_servers(store, conn, pack, TENANT, tools)


def _assert_flag(store, conn, expected):
    row = store._fetchone(conn, "SELECT tenant_via_args FROM mcp_servers "
                                "WHERE tenant_id = ? AND server_key = ?", (TENANT, SERVER))
    assert row["tenant_via_args"] is expected
    invalidate_policy_cache()
    policy = resolve_tool_policy(conn, tenant_id=TENANT, server_key=SERVER, tool_name=TOOL)
    assert policy.tenant_via_args is expected


@pytest.mark.parametrize("initial_opt_in", [True, False])
def test_seed_can_enable_disable_and_preserve_tenant_opt_in(
    pg_store, pg_conn, monkeypatch, initial_opt_in,
):
    monkeypatch.setenv("AGENTOS_MCP_GATEWAY_URL", "https://gateway.example.com/mcp")
    monkeypatch.setenv("AGENTOS_MCP_AEGIS_BASE_URL", "https://aegis.example.com")

    initial = {"transport": "aegis", "tenant_via_args": True} if initial_opt_in else {}
    _seed(pg_store, pg_conn, **initial)
    _assert_flag(pg_store, pg_conn, initial_opt_in)

    _seed(pg_store, pg_conn, transport="aegis", tenant_via_args=True)
    _assert_flag(pg_store, pg_conn, True)

    _seed(pg_store, pg_conn)
    _assert_flag(pg_store, pg_conn, True)

    _seed(pg_store, pg_conn, transport="aegis", tenant_via_args=False)
    _assert_flag(pg_store, pg_conn, False)


def test_seed_refuses_opt_in_without_aegis(pg_store, pg_conn):
    with pytest.raises(ValueError, match=rf"{SERVER}.*tenant_via_args.*aegis"):
        _seed(pg_store, pg_conn, tenant_via_args=True)


@pytest.mark.parametrize("value", ["true", 1, None])
def test_seed_refuses_non_boolean_opt_in(pg_store, pg_conn, value):
    with pytest.raises(ValueError, match=rf"{SERVER}.*tenant_via_args.*boolean"):
        _seed(pg_store, pg_conn, transport="aegis", tenant_via_args=value)


def test_only_the_three_mail_servers_declare_tenant_via_args():
    declarations = []
    for path in PACKS.rglob("*.json"):
        pack = (load_pack(str(path)) if path == PACKS / "mail-worker.json"
                else json.loads(path.read_text(encoding="utf-8")))
        if not isinstance(pack, dict):
            continue
        for server in pack.get("mcp_servers", []):
            if "tenant_via_args" in server:
                assert server["tenant_via_args"] is True, path
                assert server["transport"] == "aegis", path
                declarations.append((path.relative_to(PACKS).as_posix(), server["server_key"]))
    assert sorted(declarations) == [
        ("mail-worker.json", "mail"),
        ("mail-worker.json", "mail-dispatch"),
        ("mail-worker.json", "mail-replies"),
    ]
