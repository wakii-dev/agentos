"""The SHIPPED ``hr-leave-request`` pack (1.3.2, specs leave-request-aegis and
run-form-options-datepicker): the leave process runs on the Inside tools behind aegis, the
write is L2 non-destructive (ADR-0096) and the tool contract carries the date format and
the leave-type source (with its max-days hint) as data.

Real PostgreSQL, synthetic pack data. The loader tests that only need a rich template
read the frozen 1.2.0 copy (``_legacy_leave_pack``); this file is about the shipped one.
"""
from __future__ import annotations

import copy

import pytest

from services.runtime.tools.mcp_schema_ddl import apply_to
from services.runtime.workforce_seed import PackValidationError, load_pack, seed_worker_pack
from services.runtime.workforce_seed.loader import published_definition

TENANT = "fptshop"
PACK_ID = "hr-leave-request"
READS, WRITES = "lc-leave", "lc-leave-request"  # aegis kong-routes f59d436
#: 1.3.2 (run-form-options-datepicker R-6): the max-days note beside each leave type.
LEAVE_TYPE_HINT = {"field": "maxLeaveDays", "format": "tối đa {value} ngày"}


@pytest.fixture
def store(pg_store):
    with pg_store._conn() as conn:
        apply_to(conn)
    from services.runtime.tools import mcp_policy

    mcp_policy.invalidate_policy_cache()
    return pg_store


def _tools(pack: dict) -> dict[str, dict]:
    return {t["name"]: t for s in pack["mcp_servers"] for t in s["tools"]}


def _rows(store) -> dict[str, dict]:
    with store._conn() as conn:
        rows = store._fetchall(
            conn, "SELECT tool_name, effects, delegation_level, annotations, input_schema "
                  "FROM mcp_server_tools WHERE tenant_id = ? AND server_key IN (?, ?)",
            (TENANT, READS, WRITES))
    return {r["tool_name"]: r for r in rows}


def test_the_pack_only_installs_the_two_aegis_leave_servers():
    """Read and write live on separate aegis servers (granted separately on the Console)."""
    pack = load_pack(PACK_ID)
    assert pack["pack_version"] == "1.3.2"
    assert pack["workflow"]["version"] == "1.3.2"
    servers = {s["server_key"]: s for s in pack["mcp_servers"]}
    assert set(servers) == {READS, WRITES}
    assert all(s["transport"] == "aegis" and s["token_strategy"] == "user"
               for s in servers.values())
    assert set(servers[READS]["allow_tools"]) == {"getLeaveTypes", "getLeaveRequests"}
    assert "createLeaveRequest" in servers[WRITES]["allow_tools"]


def test_install_twice_is_idempotent_and_labels_the_write_l2_non_destructive(store):
    first = seed_worker_pack(store, PACK_ID, tenant_id=TENANT)
    second = seed_worker_pack(store, PACK_ID, tenant_id=TENANT)
    assert first == second
    assert first["published"] == ["wf_leave_request"]
    rows = _rows(store)
    write = rows["createLeaveRequest"]
    assert (write["effects"], write["delegation_level"]) == ("write", "L2")
    assert write["annotations"]["destructiveHint"] is False
    props = write["input_schema"]["properties"]
    assert props["startDate"]["x-agentos-date-format"] == "dd/MM/yyyy"
    assert props["endDate"]["x-agentos-date-format"] == "dd/MM/yyyy"
    assert props["leaveTypeCode"]["x-agentos-options-from"] == {
        "server": READS, "tool": "getLeaveTypes", "items": "/leaves",
        "value": "leaveTypeCode", "label": "leaveTypeName", "hint": LEAVE_TYPE_HINT}
    assert {n: (r["effects"], r["delegation_level"]) for n, r in rows.items()
            if n != "createLeaveRequest"} == {
        n: ("read", "L0") for n in ("getLeaveTypes", "getLeaveRequests",
                                    "getEmployeeWarehouses", "getSubstituteEmployees")}


def test_the_published_process_submits_then_reads_back_with_no_approval_step():
    definition = published_definition(load_pack(PACK_ID))
    steps = {s["id"]: s for s in definition["steps"]}
    assert set(steps) == {"create_leave", "list_leaves"}
    assert all(s["type"] == "activity" and s["activity"] == "mcp_call" for s in steps.values())
    create, read = steps["create_leave"]["inputs"], steps["list_leaves"]["inputs"]
    assert (create["server"], create["tool"], create["compiled_effects"]) == (
        WRITES, "createLeaveRequest", "write")
    assert create["arguments"] == {"leaveTypeCode": "${leave_type}",
                                   "startDate": "${start_date}", "endDate": "${end_date}",
                                   "reasonOff": "${reason}"}
    assert (read["server"], read["tool"], read["compiled_effects"]) == (
        READS, "getLeaveRequests", "read")
    assert steps["list_leaves"]["depends_on"] == ["create_leave"]
    inputs = {i["name"]: i for i in definition["inputs"]}
    assert inputs["leave_type"]["x-agentos-options-from"]["tool"] == "getLeaveTypes"
    assert inputs["leave_type"]["x-agentos-options-from"]["hint"] == LEAVE_TYPE_HINT
    assert "values" not in inputs["leave_type"]


def test_the_chips_check_requests_and_types_through_the_tools():
    chips = {c["id"]: c["target"] for c in
             load_pack(PACK_ID)["workflow"]["definition"]["next_steps"]}
    assert chips == {
        "leave_request": "workflow:wf_leave_request",
        "leave_requests_view": f"action:mcp:{READS}.getLeaveRequests",
        "leave_types_view": f"action:mcp:{READS}.getLeaveTypes"}


def test_a_destructive_create_leave_request_without_approval_is_refused(store):
    """Red when the L2 label stops depending on destructiveHint=false: the SAME pack with
    the hint removed must not install (an L3 write with no approval ancestor)."""
    pack = copy.deepcopy(load_pack(PACK_ID))
    _tools(pack)["createLeaveRequest"].pop("annotations")
    with pytest.raises(PackValidationError, match="ERR_MCP_APPROVAL_REQUIRED"):
        seed_worker_pack(store, pack, tenant_id=TENANT)


def test_the_hub_sends_the_pack_dates_in_insides_format_and_they_pass_the_schema():
    """The boundary the run crosses: run inputs are ISO (the date slot), Inside wants
    dd/MM/yyyy. The hub renders BEFORE it validates, and the pack's ``format: date`` (kept
    for the chat date slot) is an annotation there — a FormatChecker turned on later would
    refuse every request, so this pins it."""
    from services.runtime.tools.mcp_arg_format import render_arguments
    from services.runtime.tools.mcp_client_hub import _validate

    schema = _tools(load_pack(PACK_ID))["createLeaveRequest"]["input_schema"]
    sent = render_arguments({"leaveTypeCode": "ODY", "startDate": "2026-11-03",
                             "endDate": "2026-11-04", "reasonOff": "việc gia đình"}, schema)
    assert (sent["startDate"], sent["endDate"]) == ("03/11/2026", "04/11/2026")
    _validate(sent, schema, what="Tham số đầu vào")  # no raise


def test_install_makes_the_pack_tools_reachable_from_chat(store, monkeypatch):
    """A pack writes catalog rows, so it fires the admin post-write hook for the tenant
    it installed into. RED when the loader skips it: on CI ``lc-leave`` was synced but
    "cho em xem các loại phép" never offered ``action:mcp:lc-leave.getLeaveTypes``."""
    from services.runtime.ai import mcp_tool_examples

    calls: list[str] = []
    monkeypatch.setattr(mcp_tool_examples, "refresh_tool_examples_safely",
                        lambda *, tenant_id, connection: calls.append(tenant_id))
    seed_worker_pack(store, PACK_ID, tenant_id=TENANT)
    assert calls == [TENANT]
