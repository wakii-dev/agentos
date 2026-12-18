"""A tool only an activity of the platform may call (``mcp_targets.ACTIVITY_ONLY_KEY``, #3297).

``createEmployeeFileUploadUrl`` answers with an upload link: whoever holds it can write. A plain
call of it would store the link in the ledger and show it in the reply.

| Test | Red when… |
|---|---|
| `test_it_is_offered_to_nobody` | chat or Dạy việc can propose it |
| `test_only_the_folder_step_may_name_it` | a process may call it as a step of its own |
| `test_the_mark_is_read_from_the_tenants_catalog` | the doors that read the database miss it |
| `test_an_empty_answer_is_not_a_confirmation` | a file counts as filed although nobody said so |
"""
from __future__ import annotations

from types import SimpleNamespace

import pytest

from services.runtime.ai.mcp_tool_choice import tenant_mcp_tools
from services.runtime.tools import mcp_gate
from services.runtime.tools.mcp_targets import is_activity_only
from services.runtime.tools.mcp_wire import accepts_empty
from services.runtime.workforce_seed.loader import _tool_index
from services.runtime.workforce_seed.writers import _seed_servers
from tools.mcp_mock import load_fixture

from services.tests._golden_fake_engine import load_pack_file

SERVER = "lc-employee-file-write"
TOOLS = {t["name"]: t for t in load_fixture(SERVER)["tools"]}
LINK, CONFIRM = "createEmployeeFileUploadUrl", "confirmEmployeeFile"


def _lookup(server, tool):
    decl = TOOLS[tool]
    return {"effects": decl["effects"], "delegation_level": decl["delegation_level"],
            "destructive": True, "activity_only": is_activity_only(decl["output_schema"])}


def _definition(activity, tool=LINK, **inputs):
    return {"steps": [
        {"id": "duyet", "type": "approval", "depends_on": []},
        {"id": "gui", "type": "activity", "activity": activity, "depends_on": ["duyet"],
         "inputs": {"server": SERVER, "tool": tool, **inputs}}]}


def test_both_tools_carry_the_mark():
    assert {n for n, t in TOOLS.items() if is_activity_only(t["output_schema"])} == {
        LINK, CONFIRM}


def test_it_is_offered_to_nobody():
    policy = SimpleNamespace(effects="write", delegation_level="L3", destructive=True)
    catalog = [{"name": f"mcp:{SERVER}.{n}", "input_schema": t["input_schema"],
                "output_schema": t["output_schema"]} for n, t in TOOLS.items()]
    other = {"name": "mcp:kho.ghi", "input_schema": {}, "output_schema": {"type": "object"}}

    offered = tenant_mcp_tools(None, "long_chau", catalog=[*catalog, other],
                               resolve=lambda server, tool: policy)

    assert set(offered) == {"mcp:kho.ghi"}


@pytest.mark.parametrize("tool", [LINK, CONFIRM])
def test_only_the_folder_step_may_name_it(tool):
    with pytest.raises(mcp_gate.McpGateError, match="only an activity"):
        mcp_gate.mcp_step_levels(_definition("mcp_call", tool), tool_lookup=_lookup)


def test_the_folder_step_may_call_both():
    definition = _definition("folder_transfer", confirm={
        "tool": CONFIRM, "receipt_fields": {"fileId": "fileId"}})
    assert mcp_gate.mcp_step_levels(definition, tool_lookup=_lookup) == {"gui": "L3"}


def test_the_mark_is_read_from_the_tenants_catalog(pg_store):
    """Through the pack install's own writer, so a declaration the tables refuse is red here
    and not at the deploy."""
    pack = load_pack_file("hr-h5-labor-contract-review.json")
    with pg_store._conn() as c:
        _seed_servers(pg_store, c, pack, "long_chau", _tool_index(pack))
        with c.cursor() as cur:
            lookup = mcp_gate.db_tool_lookup(cur, "long_chau")
            found = [lookup(SERVER, name) for name in TOOLS]
            other = lookup("lc-hr-profile", "getEmployeeProfilesByCodes")
            cur.execute("SELECT token_strategy FROM mcp_servers WHERE server_key = %s "
                        "AND tenant_id = 'long_chau'", (SERVER,))
            strategy = cur.fetchone()["token_strategy"]
    assert [f["activity_only"] for f in found] == [True, True]
    assert {(f["effects"], f["delegation_level"]) for f in found} == {("write", "L3")}
    assert other["activity_only"] is False and strategy == "approver_sso"


def test_an_empty_answer_is_not_a_confirmation():
    assert not accepts_empty(TOOLS[CONFIRM]["output_schema"])
