"""Pack tools keep the server's MCP hints (``annotations``) and declared level.

The ONE level function (``mcp_catalog_levels.derived_level``) keeps a declared L2 only
for a write the server marks ``destructiveHint: false``. The loader resolves a v2 pack's
tools from the contract fixture / tenant catalog (``pack_tools``) and gates them with
``loader._pack_tool``; if either drops ``annotations`` every L2 notify write becomes L3
and needs an approval it does not need. Also pinned: the hints reach the seeded
``mcp_server_tools`` row (the runtime gate reads them from there).
Real PostgreSQL; synthetic data (the shipped ``hr-leave-request`` pack as template).
"""
from __future__ import annotations

import copy

import pytest

from services.runtime.workforce_seed import PackValidationError, load_pack, seed_worker_pack
from services.tests._dwf_lib_support import fetch, store  # noqa: F401 — fixture

JIRA = "jira-confluence"


def _pack(tool: str) -> dict:
    """v2 pack + the jira server + one ungated MCP step calling ``tool``."""
    pack = copy.deepcopy(load_pack("hr-leave-request"))
    pack["schema"] = 2
    for server in pack["mcp_servers"]:
        if server.get("transport") != "aegis":  # a v2 aegis server keeps its own URL (D-4)
            server.pop("base_url")
        server.pop("tools")
    pack["mcp_servers"].append({"server_key": JIRA, "token_strategy": "user",
                                "allow_tools": [tool]})
    steps = pack["workflow"]["definition"]["steps"]
    steps.append({"id": "note", "type": "activity", "activity": "mcp_call",
                  "depends_on": [],
                  "inputs": {"step_id": "note", "server": JIRA, "tool": tool,
                             "arguments": {"issue_key": "AMS-1", "body": "đã nhận"}}})
    return pack


def _contract(tool: str) -> dict:
    from services.runtime.workforce_seed.pack_tools import contract_tools

    return contract_tools(JIRA)[tool]


def test_contract_declaration_keeps_annotations_and_level():
    from services.runtime.workforce_seed.pack_tools import tool_index

    decl = tool_index(_pack("jira_add_comment"))[(JIRA, "jira_add_comment")]
    assert decl["annotations"] == _contract("jira_add_comment")["annotations"]
    assert decl["annotations"]["destructiveHint"] is False
    assert decl["delegation_level"] == "L2"


def test_a_declared_l2_non_destructive_write_needs_no_approval_at_install():
    from services.runtime.workforce_seed.loader import _validate_workflow

    pack = _pack("jira_add_comment")
    _validate_workflow(pack, pack["workflow"])  # no ERR_MCP_APPROVAL_REQUIRED


def test_a_destructive_write_still_needs_an_approval():
    from services.runtime.workforce_seed.loader import _validate_workflow

    pack = _pack("jira_update_issue")
    with pytest.raises(PackValidationError, match="ERR_MCP_APPROVAL_REQUIRED"):
        _validate_workflow(pack, pack["workflow"])


def test_seeded_tool_row_carries_the_hints_and_the_catalog_path_keeps_them(store):  # noqa: F811
    from services.runtime.workforce_seed.pack_tools import catalog_lookup

    pack = _pack("jira_add_comment")
    tenant = pack["tenant_id"]  # the template pack's OWN tenant (it moved, d922947d — #1605)
    seed_worker_pack(store, pack)
    row = fetch(store, "SELECT annotations, delegation_level FROM mcp_server_tools "
                       "WHERE tenant_id = %s AND server_key = %s AND tool_name = %s",
                (tenant, JIRA, "jira_add_comment"))[0]
    assert row["annotations"] == _contract("jira_add_comment")["annotations"]
    assert row["delegation_level"] == "L2"
    with store._conn() as conn:
        looked = catalog_lookup(store, conn, tenant)(JIRA, "jira_add_comment")
    assert looked["annotations"]["destructiveHint"] is False
    seed_worker_pack(store, _pack("jira_add_comment"))  # catalog row path: still installs
