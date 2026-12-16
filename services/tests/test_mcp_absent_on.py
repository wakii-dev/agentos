"""A read op may say which refusals of its system mean "nothing found" (#3307,
``tools/mcp_absent_on``). First case: Inside answers 404 EMPLOYEE_NOT_FOUND when NONE of the
codes exists, and a folder of HR-17 with only wrong codes ended the whole run.

| Test | Red when… |
|---|---|
| `test_the_declared_refusal_is_an_empty_answer` | the run still stops |
| `test_any_other_refusal_stays_an_error` | an outage or a lost session reads as "nobody" |
| `test_only_the_op_that_says_so_reads_it_that_way` | WF-HR-07a stops seeing the error (AD-22) |
| `test_the_ledger_has_a_success_and_no_write_is_held` | the files of another batch are not sent |
"""
from __future__ import annotations

import asyncio
import json
import re
from pathlib import Path

import pytest

from services.runtime.activities import mcp_call as activity
from services.runtime.ai.mcp_step import McpStepError, compile_mcp_step
from services.runtime.run_faults import system_faults
from services.runtime.tools import mcp_client_hub, mcp_gate
from services.runtime.tools.mcp_absent_on import ABSENT_ON_KEY, problem, with_absent_on
from services.runtime.tools.mcp_aegis_result import body_codes

from .test_mcp_aegis_transport import (  # noqa: F401  (fixtures)
    SSO_TOKEN, TENANT, _call, _ok_text, _tool_error, hub_db, wire,
)

CODE = "404:EMPLOYEE_NOT_FOUND"
NOBODY = ('call failed, status: 404, response: {"error":"EMPLOYEE_NOT_FOUND",'
          '"message":"Không tìm thấy nhân viên."}')
LIBRARY = Path(__file__).resolve().parents[1] / "runtime/workforce_seed/packs/library-inside.json"
SKILL = "mcp_lc_hr_profile_get_employee_profiles_by_codes"


@pytest.mark.asyncio
async def test_the_declared_refusal_is_an_empty_answer(hub_db, wire):  # noqa: F811
    calls, script = wire
    script.append(_tool_error(NOBODY))
    outcome = await _call(hub_db, absent_on=[CODE])
    assert outcome.output == {"items": []} and len(calls) == 1


@pytest.mark.parametrize("text", [
    "call failed, status: 404, response: {\"error\":\"ROUTE_NOT_FOUND\"}",
    "call failed, status: 404, response: not found",
    "call failed, status: 404, response: {}",
    "call failed, status: 403, response: {\"error\":\"EMPLOYEE_NOT_FOUND\"}",
    "call failed, status: 401, response: {\"error\":\"EMPLOYEE_NOT_FOUND\"}",
    "call failed, status: 500, response: {\"error\":\"EMPLOYEE_NOT_FOUND\"}",
    "call failed, status: 503, response: no healthy upstream",
    "call failed, status: 404, response: {\"errorCode\":\"session_lost\","
    "\"error\":\"EMPLOYEE_NOT_FOUND\"}",
    "call failed, status: 404, response: {\"errorCode\":\"SESSION_LOST\","
    "\"error\":\"EMPLOYEE_NOT_FOUND\"}",
    "call failed, status: 404, response: {\"error\":\"X\",\"message\":\"EMPLOYEE_NOT_FOUND\"}"])
@pytest.mark.asyncio
async def test_any_other_refusal_stays_an_error(hub_db, wire, text):  # noqa: F811
    calls, script = wire
    script.extend([_tool_error(text)] * 3)
    with pytest.raises(mcp_client_hub.McpCallError):
        await _call(hub_db, absent_on=[CODE])


@pytest.mark.asyncio
async def test_only_the_op_that_says_so_reads_it_that_way(hub_db, wire):  # noqa: F811
    """The same tool, one call after the other: nothing sticks to the cached policy."""
    calls, script = wire
    script.extend([_tool_error(NOBODY)] * 2)
    assert (await _call(hub_db, absent_on=[CODE])).output == {"items": []}
    with pytest.raises(mcp_client_hub.McpCallError):
        await _call(hub_db)


@pytest.mark.asyncio
async def test_a_write_never_reads_a_refusal_as_nothing(hub_db, wire):  # noqa: F811
    calls, script = wire
    script.append(_tool_error(NOBODY))
    with pytest.raises(mcp_client_hub.McpCallError):
        await _call(hub_db, tool_name="createLeaveRequest", idempotency_key="k", absent_on=[CODE])


def test_a_write_policy_is_left_as_it_was():
    from dataclasses import dataclass

    @dataclass(frozen=True)
    class Policy:
        is_write: bool
        output_schema: dict

    for policy, declared in ((Policy(True, {}), [CODE]), (Policy(False, {}), ["500:X"])):
        assert with_absent_on(policy, declared) is policy
    read = Policy(False, {"x-agentos-absent-on": [410]})
    assert with_absent_on(read, [CODE]).output_schema == {"x-agentos-absent-on": [410, CODE]}
    assert read.output_schema == {"x-agentos-absent-on": [410]}  # the cached one is untouched


def test_the_ledger_has_a_success_and_no_write_is_held(  # noqa: F811
        hub_db, wire, pg_store, monkeypatch):
    """Two batches of one step, the first with no known code: what the run did is on the ledger
    the way ``run_faults`` reads it, so the sending of the second batch's files goes on."""
    calls, script = wire
    script.extend([_tool_error(NOBODY), _ok_text('{"items": [{"code": "1"}]}')])
    ctx = {"store": pg_store, "vault": object(), "run_id": "run_a", "vars": {"chain": TENANT},
           "initiator": "u", "principal_token": SSO_TOKEN}

    def batch(index, **more):
        return asyncio.run(activity.mcp_call(
            ctx, server="lcinside", tool="getLeaveTypes", step_id=f"s05[{index}]",
            idempotency="none", arguments={}, compiled_effects="read", **more))

    assert batch(0, absent_on=[CODE])["items"] == []
    assert batch(1, absent_on=[CODE])["items"] == [{"code": "1"}]
    with pg_store._conn() as conn:
        assert system_faults(pg_store, conn, "run_a", tenant_id=TENANT) == []
    script.append(_tool_error(NOBODY))
    with pytest.raises(activity.McpCallActivityError):
        batch(2)
    with pg_store._conn() as conn:  # without the declaration the same answer is a fault
        assert len(system_faults(pg_store, conn, "run_a", tenant_id=TENANT)) == 1


def test_the_golden_engine_reads_it_as_the_hub_does():
    """Else a golden case of "no known code" fails there and passes in production."""
    from tools import mcp_mock

    from ._golden_fake_engine import GoldenEngine, GoldenMocks

    call = ("lc-hr-profile", "getEmployeeProfilesByCodes", {"employeeCodes": "NV-MOCK-0799"})
    mocks = GoldenMocks({})
    mocks.state(call[0]).set_mode(f"{call[0]}.{call[1]}", "__none_found__")
    assert mcp_mock.tool_error_text(mcp_mock.resolve_output(
        *call, mode="__none_found__")).endswith(NOBODY[-30:])
    assert mocks.run(*call, key=None, absent_on=[CODE]) == {"items": []}
    with pytest.raises(mcp_client_hub.McpCallError):
        mocks.run(*call, key=None)
    engine, run = GoldenEngine({}, mocks, tenant="t1"), {"run_id": "r", "steps": []}

    def step(**declared):  # the engine hands over what the compiled step declares
        return {"id": "s", "type": "activity", "activity": "mcp_call", "inputs": {
            "server": call[0], "tool": call[1], "arguments": call[2], "idempotency": "none",
            "compiled_effects": "read", **declared}}

    assert engine._execute(run, {"vars": {}}, step(absent_on=[CODE]))["items"] == []
    with pytest.raises(mcp_client_hub.McpCallError):
        engine._execute(run, {"vars": {}}, step())


def _step(kind="fetch", skill_type="fetch", **params):
    op = {"id": "call", "kind": kind, "params": {"server": "s", "tool": "t", **params}}
    return {"id": "s1", "type": "ai_generated", "config": {"skill_spec": {
        "skill_id": "k", "skill_type": skill_type, "operations": [op], "outputs": []}}}


def test_the_compiler_carries_it_for_a_read_only():
    compiled = compile_mcp_step(_step(source="mcp", absent_on=[CODE]))
    assert compiled["inputs"][ABSENT_ON_KEY] == [CODE]
    assert ABSENT_ON_KEY not in compile_mcp_step(_step(source="mcp"))["inputs"]
    with pytest.raises(McpStepError, match="READ"):
        compile_mcp_step(_step("tool_call", "action", absent_on=[CODE]))


@pytest.mark.parametrize("bad", [
    [], "404:EMPLOYEE_NOT_FOUND", [404], ["404"], ["404:"], ["404:lower_case"], ["500:DOWN"],
    ["401:UNAUTHORIZED"], ["403:FORBIDDEN"], ["408:SLOW"], ["429:TOO_MANY"], [CODE] * 6])
def test_what_cannot_mean_nothing_found_is_refused(bad):
    assert problem(bad)
    with pytest.raises(McpStepError, match=ABSENT_ON_KEY):
        compile_mcp_step(_step(source="mcp", absent_on=bad))
    with pytest.raises(mcp_gate.McpGateError, match=ABSENT_ON_KEY):  # a step written by hand
        mcp_gate.mcp_step_levels(_by_hand(bad), tool_lookup=lambda *_: {"effects": "read"})


def _by_hand(declared):
    return {"steps": [{"id": "s", "type": "activity", "activity": "mcp_call", "inputs": {
        "server": "s", "tool": "t", "compiled_effects": "read", ABSENT_ON_KEY: declared}}]}


def test_the_gate_takes_it_for_a_read_and_refuses_it_for_a_write():
    levels = mcp_gate.mcp_step_levels
    assert levels(_by_hand([CODE]), tool_lookup=lambda *_: {
        "effects": "read", "delegation_level": "L0", "destructive": False})
    with pytest.raises(mcp_gate.McpGateError, match="write"):
        levels(_by_hand([CODE]), tool_lookup=lambda *_: {"effects": "write"})


def test_the_schema_of_the_op_says_the_same():
    schema = json.loads((LIBRARY.parents[2] / "specs/schemas/operation_kinds.schema.json")
                        .read_text("utf-8"))
    [declared] = [d["properties"][ABSENT_ON_KEY] for d in schema["$defs"].values()
                  if ABSENT_ON_KEY in (d.get("properties") or {})]
    for value in ("404:EMPLOYEE_NOT_FOUND", "410:GONE", "401:UNAUTHORIZED", "403:FORBIDDEN",
                  "408:SLOW", "429:TOO_MANY", "500:DOWN", "404:", "404:lower"):
        assert bool(re.search(declared["items"]["pattern"], value)) is (problem([value]) is None)


@pytest.mark.parametrize(("body", "codes"), [
    ('{"error":"A_CODE"}', {"A_CODE"}),
    ('{"errorCode":"A_CODE","code":"B_CODE"}', {"A_CODE", "B_CODE"}),
    ('{"error":{"code":"A_CODE"}}', {"A_CODE"}),
    ('{"errorCode":"session_lost","code":17,"error":"A_CODE"}',
     {"session_lost", "17", "A_CODE"}), ('{"error":"Không tìm thấy"}', set()),
    ("[]", set()), ("oops", set())])
def test_the_codes_of_an_error_body(body, codes):
    assert body_codes(f"call failed, status: 404, response: {body}") == codes


def test_the_library_has_both_readings_and_they_differ_in_this_only():
    """Two skills, not two versions: a newer version would be offered to WF-HR-07a."""
    skills = json.loads(LIBRARY.read_text("utf-8"))["skills"]
    [old] = [s for s in skills if s["skill_id"] == SKILL]
    [new] = [s for s in skills if s["skill_id"] == SKILL.replace("_get_", "_find_")]
    params = new["spec"]["operations"][0]["params"]
    assert params.pop(ABSENT_ON_KEY) == [CODE]
    assert params == old["spec"]["operations"][0]["params"]
    assert (new["status"], new["tools"], new["parameters"]) == (
        old["status"], old["tools"], old["parameters"])
