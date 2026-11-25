"""Factory loader ``_seed_servers`` — R-12 (mcp-enabler) on the seed door (Stage 0B, B-lib2).

* every URL the loader writes passes ``assert_safe_mcp_base_url`` (same guard as the
  admin door): a pack cannot aim a credential at loopback / metadata / a private IP;
* a v2 pack names ``server_key`` only — a ``base_url`` is refused; the URL comes from
  the registry (an operator-written row is kept; a new row gets the MCP gateway);
* ``credential_headers`` (header NAMES → "secret") is seeded and checked by the ONE
  allow-list rule the hub applies.
Real PostgreSQL; the shipped ``hr-leave-request`` pack is the template (synthetic data).
"""
from __future__ import annotations

import copy

import pytest

from services.runtime.workforce_seed import PackValidationError, load_pack, seed_worker_pack
from services.tests._dwf_lib_support import (  # noqa: F401 — store is a fixture
    GATEWAY_URL, TENANT, fetch, store,
)
from services.tests._legacy_leave_pack import legacy_leave_pack

OPERATOR_URL = "https://inside-real.example.com/mcp"


def v1_pack() -> dict:
    return copy.deepcopy(legacy_leave_pack())


def v2_pack() -> dict:
    pack = v1_pack()
    pack["schema"] = 2
    # A ``transport='aegis'`` server is operator registry config with no v2 pack shape
    # (same rule as ``_dwf_lib_support``); these steps never call it.
    pack["mcp_servers"] = [s for s in pack["mcp_servers"] if not s.get("transport")]
    for server in pack["mcp_servers"]:
        server.pop("base_url")
        server.pop("tools")
    return pack


def _server(store, key: str = "inside") -> dict | None:
    rows = fetch(store, "SELECT base_url, credential_headers, token_strategy FROM mcp_servers "
                        "WHERE tenant_id = %s AND server_key = %s", (TENANT, key))
    return rows[0] if rows else None


@pytest.mark.parametrize("url", [
    "http://169.254.169.254/latest",          # cloud metadata
    "http://localhost:8000",                  # loopback by name
    "https://127.0.0.1/mcp",                  # loopback literal
    "https://10.1.2.3/mcp",                   # private
    "https://[::ffff:127.0.0.1]/mcp",         # IPv4-mapped IPv6
    "http://inside.example.com/mcp",          # plain http outside the cluster
    "https://user:pw@inside.example.com/mcp",  # credentials in the URL
])
def test_v1_pack_with_a_dangerous_base_url_is_refused_and_writes_nothing(store, url):
    pack = v1_pack()
    pack["mcp_servers"][0]["base_url"] = url
    with pytest.raises(PackValidationError, match="base_url refused"):
        seed_worker_pack(store, pack)
    assert _server(store) is None
    assert not fetch(store, "SELECT 1 FROM workers WHERE worker_id = %s",
                     (pack["worker"]["worker_id"],))


def test_v1_pack_with_an_in_cluster_url_still_installs(store):
    seed_worker_pack(store, v1_pack())
    assert _server(store)["base_url"] == "http://mcp-mock-inside.agentos.svc.cluster.local:8000"


def test_v2_pack_that_carries_a_base_url_is_refused(store):
    pack = v2_pack()
    pack["mcp_servers"][0]["base_url"] = "https://inside.example.com/mcp"
    with pytest.raises(PackValidationError, match="server_key only"):
        seed_worker_pack(store, pack)
    assert _server(store) is None


def test_v2_new_server_row_points_at_the_gateway(store):
    seed_worker_pack(store, v2_pack())
    assert _server(store)["base_url"] == GATEWAY_URL
    assert _server(store, "ssc")["base_url"] == GATEWAY_URL


def test_v2_keeps_the_operator_written_url(store):
    with store._conn() as conn:
        conn.execute("INSERT INTO mcp_servers (id, tenant_id, server_key, display_name, base_url, "
                     "token_strategy, delegation_level, source, updated_by) VALUES "
                     "('mcps_lib2', %s, 'inside', 'Inside', %s, 'user', 'L1', 'seed', 'admin')",
                     (TENANT, OPERATOR_URL))
        conn.commit()
    seed_worker_pack(store, v2_pack())
    seed_worker_pack(store, v2_pack())
    assert _server(store)["base_url"] == OPERATOR_URL


def test_v2_unregistered_server_without_a_gateway_fails_loud(store, monkeypatch):
    monkeypatch.delenv("AGENTOS_MCP_GATEWAY_URL", raising=False)
    with pytest.raises(PackValidationError, match="not registered"):
        seed_worker_pack(store, v2_pack())
    assert _server(store) is None


def test_credential_headers_are_seeded_and_kept_when_undeclared(store):
    pack = v2_pack()
    pack["mcp_servers"][0]["credential_headers"] = ["X-Inside-Token"]  # schema: names
    seed_worker_pack(store, pack)
    assert _server(store)["credential_headers"] == {"X-Inside-Token": "secret"}
    seed_worker_pack(store, v2_pack())  # the same pack without the key: row value kept
    assert _server(store)["credential_headers"] == {"X-Inside-Token": "secret"}
    assert _server(store, "ssc")["credential_headers"] == {}


@pytest.mark.parametrize("headers", [
    ["Authorization"],                     # reserved: the caller JWT's header
    ["bad header"],                        # not a header name
    [],                                    # empty
    ["X-Inside-Token", "X-Inside-Token"],  # twice
    {"X-Inside-Token": "secret"},          # the stored form, not the pack's (schema: array)
])
def test_invalid_credential_headers_are_refused(store, headers):
    pack = v2_pack()
    pack["mcp_servers"][0]["credential_headers"] = headers
    with pytest.raises(PackValidationError):
        seed_worker_pack(store, pack)
    assert _server(store) is None


# ── tool schemas: platform catalog, then the server's contract — never the pack ──


def _tool(store, server: str, tool: str) -> dict | None:
    rows = fetch(store, "SELECT input_schema, effects, delegation_level, enabled, description "
                        "FROM mcp_server_tools WHERE tenant_id = %s AND server_key = %s "
                        "AND tool_name = %s", (TENANT, server, tool))
    return rows[0] if rows else None


def test_v2_tool_rows_come_from_the_servers_contract(store):
    from services.runtime.workforce_seed.pack_tools import contract_tools

    seed_worker_pack(store, v2_pack())
    contract = contract_tools("inside")["leave_balance"]
    row = _tool(store, "inside", "leave_balance")
    assert row["input_schema"] == contract["input_schema"]
    assert row["effects"] == contract["effects"]
    assert _tool(store, "inside", "new_hires") is None  # not in allow_tools ⇒ not installed


def test_v2_allowed_tool_unknown_to_the_contract_fails_loud(store):
    pack = v2_pack()
    pack["mcp_servers"][0]["allow_tools"].append("no_such_tool")
    with pytest.raises(PackValidationError, match="'inside' tool 'no_such_tool' is unknown"):
        seed_worker_pack(store, pack)
    assert _server(store) is None


def test_v2_server_without_any_contract_fails_loud(store):
    pack = v2_pack()
    pack["mcp_servers"][0]["server_key"] = "not-a-platform-server"
    with pytest.raises(PackValidationError, match="'not-a-platform-server' tool"):
        seed_worker_pack(store, pack)


def test_a_person_only_server_is_never_installed_even_with_an_approval(store):
    """Senior review 2026-10-25 (R-11): only the lint knew person-only servers, by a phrase
    of the catalog text — a pack seeded without lint installed tool-87333's L4 writes.
    The contract's structured ``human_only`` flag now refuses it at the loader."""
    from services.runtime.workforce_seed.pack_tools import human_only_servers

    assert "tool-87333" in human_only_servers()
    pack = v2_pack()
    pack["mcp_servers"].append({"server_key": "tool-87333", "display_name": "CSKH",
                                "allow_tools": ["cancel_family_account"]})
    with pytest.raises(PackValidationError, match="done by a person"):
        seed_worker_pack(store, pack)
    assert _server(store, "tool-87333") is None


def test_v2_inline_tool_declarations_are_refused(store):
    pack = v2_pack()
    pack["mcp_servers"][0]["tools"] = v1_pack()["mcp_servers"][0]["tools"]
    with pytest.raises(PackValidationError, match="declares tools inline"):
        seed_worker_pack(store, pack)


def test_v2_keeps_the_tenant_catalog_row_including_an_admin_disable(store):
    """An admin's kill switch survives a reseed; the description is contract-owned on a
    seeded row and comes back from the contract (2d76385c, #1800 ``pack_tools.reseeded``)."""
    seed_worker_pack(store, v2_pack())
    contract_description = _tool(store, "inside", "manager_of")["description"]
    assert contract_description not in ("", "admin")
    with store._conn() as conn:
        conn.execute("UPDATE mcp_server_tools SET enabled = FALSE, description = 'admin' "
                     "WHERE tenant_id = %s AND server_key = 'inside' "
                     "AND tool_name = 'manager_of'", (TENANT,))
        conn.commit()
    seed_worker_pack(store, v2_pack())
    row = _tool(store, "inside", "manager_of")
    assert (row["enabled"], row["description"]) == (False, contract_description)


def test_v1_reseed_keeps_an_admin_disable_of_a_tool_and_of_a_server(store):
    """Senior review 2026-10-25: the v1 tool upsert and every server upsert set
    ``enabled = TRUE`` on conflict, so each api boot (demo packs) undid an admin's
    kill switch."""
    seed_worker_pack(store, v1_pack())
    with store._conn() as conn:
        conn.execute("UPDATE mcp_server_tools SET enabled = FALSE WHERE tenant_id = %s "
                     "AND server_key = 'inside' AND tool_name = 'manager_of'", (TENANT,))
        conn.execute("UPDATE mcp_servers SET enabled = FALSE WHERE tenant_id = %s "
                     "AND server_key = 'ssc'", (TENANT,))
        conn.commit()
    seed_worker_pack(store, v1_pack())
    assert _tool(store, "inside", "manager_of")["enabled"] is False
    rows = fetch(store, "SELECT enabled FROM mcp_servers WHERE tenant_id = %s "
                        "AND server_key = 'ssc'", (TENANT,))
    assert rows[0]["enabled"] is False


def test_a_v1_tool_without_effects_is_stored_as_the_write_the_gate_proved(store):
    pack = v1_pack()
    tool = next(t for s in pack["mcp_servers"] for t in s["tools"]
                if t["name"] == "ticket_create")
    tool.pop("effects", None)
    seed_worker_pack(store, pack)
    assert _tool(store, "ssc", "ticket_create")["effects"] == "write"


def test_a_second_pack_never_revokes_a_tool_the_first_pack_uses(store):
    """E2E-3 on kind: the tenant ``mcp_servers`` row is shared by every worker; W7's install
    REPLACED ``allow_tools`` and W1-01 failed with "jira_search không nằm trong danh sách cho
    phép". A pack only adds its tools (union); the tools of the other pack stay allowed."""
    first = v2_pack()
    shipped = list(first["mcp_servers"][0]["allow_tools"])
    assert "new_hires" not in shipped
    first["mcp_servers"][0]["allow_tools"] = [*shipped, "new_hires"]
    seed_worker_pack(store, first)
    second = v2_pack()
    second["pack_id"] = "hr-leave-request-second"
    second["worker"]["worker_id"] = "wk_second_pack"
    second["worker"]["display_name"] = "An Thứ Hai"
    for wf in second.get("workflows") or [second.get("workflow")]:
        if wf:
            wf["id"] = f"{wf['id']}_second"
    second["intent_labels"] = [f"{label}_second" for label in second.get("intent_labels") or []]
    seed_worker_pack(store, second)  # its own (shipped) list, without new_hires
    rows = fetch(store, "SELECT allow_tools FROM mcp_servers WHERE tenant_id = %s AND "
                        "server_key = 'inside'", (TENANT,))
    assert rows[0]["allow_tools"] == sorted({*shipped, "new_hires"})


def test_a_reinstall_keeps_the_owner_and_the_published_status(store):
    """E2E-3 on kind: every api boot re-seeds the shipped packs. It reset a re-assigned
    worker owner to the pack's (⇒ trg_workers_owner_change_bindings revoked every
    credential binding) and set a published pack workflow back to 'tested'."""
    pack = v2_pack()
    pack["worker"]["owner_sub"] = "pack.owner"
    for wf in pack.get("workflows") or [pack.get("workflow")]:
        if wf:
            wf["status"] = "tested"
    seed_worker_pack(store, pack)
    worker_id = pack["worker"]["worker_id"]
    with store._conn() as conn:
        store._exec(conn, "UPDATE workers SET owner_sub = 'someone.else' WHERE worker_id = %s",
                    (worker_id,))
        store._exec(conn, "UPDATE workflows SET status = 'published' WHERE worker_id = %s",
                    (worker_id,))
        conn.commit()
    seed_worker_pack(store, pack)  # the boot re-seed: same pack, same version
    owner = fetch(store, "SELECT owner_sub FROM workers WHERE worker_id = %s", (worker_id,))
    statuses = fetch(store, "SELECT status FROM workflows WHERE worker_id = %s", (worker_id,))
    assert owner[0]["owner_sub"] == "someone.else"
    assert statuses and {r["status"] for r in statuses} == {"published"}


def test_a_reinstall_never_republishes_a_workflow_its_owner_deprecated(store):
    pack = v2_pack()
    seed_worker_pack(store, pack)
    worker_id = pack["worker"]["worker_id"]
    with store._conn() as conn:
        store._exec(conn, "UPDATE workflows SET status = 'deprecated' WHERE worker_id = %s",
                    (worker_id,))
        conn.commit()
    out = seed_worker_pack(store, pack)
    statuses = fetch(store, "SELECT status FROM workflows WHERE worker_id = %s", (worker_id,))
    assert {r["status"] for r in statuses} == {"deprecated"}
    assert set(out["unpublished"].values()) == {"kept: deprecated"}
