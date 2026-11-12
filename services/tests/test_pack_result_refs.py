"""T-20 (spec access-request-chat-self-service) — a step never reads a key its MCP usage's
result cannot have (``workforce_seed.pack_checks.check_result_refs``).

Red when reverted:
  * a guard / degrade ``unless`` / case ``when`` / ``${…}`` naming a key the tool's
    contract does not declare ⇒ ``ValueError`` naming step, expression, key and tool
    (a key never in the result makes the guard false ⇒ the step skips SILENTLY);
  * the activity envelope, the presence field and a ``for_each`` step's collected keys
    stay readable; a contract that declares no ``properties`` is not judged;
  * a ``for_each`` usage's items are the tool's results: ``<step>.items.<i>.<key>`` and
    the usage's declared ``outputs`` (what a later step's untraceable expression over
    ``<step>.items`` reads — ams-inc-08-1-aegis #2009) must be keys of an item;
  * the loader runs the check at install (``loader._validate_workflow``);
  * the envelope the check allows is exactly what ``activities.mcp_call._result`` returns.
Synthetic declarations only.
"""
from __future__ import annotations

import pytest

from services.runtime.workforce_seed.pack_checks import check_result_refs, mcp_result_keys

ROLES = ("tracker", "list_roles")
SCHEMA = {"type": "object", "required": ["items"], "x-agentos-presence": "found",
          "properties": {"items": {"type": "array"}, "found": {"type": "boolean"}}}
TOOLS = {ROLES: {"effects": "read", "output_schema": SCHEMA}}


def _mcp(step_id: str, **extra) -> dict:
    return {"id": step_id, "activity": "mcp_call",
            "inputs": {"step_id": step_id, "server": ROLES[0], "tool": ROLES[1]}, **extra}


def _definition(*readers: dict) -> dict:
    return {"steps": [_mcp("s1"), *readers]}


@pytest.mark.parametrize("reader,where", [
    ({"id": "s2", "guard": "x and s1.missing"}, "guard"),
    ({"id": "s2", "guard": "x", "degrade_when_skipped": {
        "reason": "r", "unless": "not s1.missing"}}, "unless"),
    ({"id": "s2", "guard": "x", "degrade_when_skipped": {
        "reason": "r", "cases": [{"when": "s1.missing", "reason": "r"}]}}, "when"),
    ({"id": "s2", "params": {"key": "${s1.missing.0 || '-'}"}}, "params"),
    ({"id": "s2", "type": "approval", "payload": {"why": "a ${s1.missing?} b"}}, "payload"),
])
def test_a_read_of_an_undeclared_key_fails_loud(reader, where):
    with pytest.raises(ValueError) as caught:
        check_result_refs(_definition(reader), TOOLS)
    message = str(caught.value)
    for part in ("'s2'", where, "s1.missing", "tracker.list_roles", "silent skip"):
        assert part in message


def test_declared_presence_envelope_and_paths_are_readable():
    reader = {"id": "s2", "guard": "s1.found and s1.items.0.key and s1.ok and not s1.reused",
              "params": {"rows": "${s1.items}", "who": "${s1.server}"}}
    check_result_refs(_definition(reader), TOOLS)  # no raise
    check_result_refs(_definition({"id": "s2", "guard": "s1 and other.anything"}), TOOLS)


def test_a_for_each_usage_has_its_collected_keys_not_the_tools():
    fan = _mcp("s1", for_each={"over": "${rows}", "gather": {"groups": "actors.*.name"}})
    ok = {"id": "s2", "guard": "s1.groups.0 and s1.count and s1.items"}
    check_result_refs({"steps": [fan, ok]}, TOOLS)
    with pytest.raises(ValueError, match="s1.found"):  # the tool's key is per item only
        check_result_refs({"steps": [fan, {"id": "s2", "guard": "s1.found"}]}, TOOLS)


@pytest.mark.parametrize("reader", [{"id": "s2", "guard": "s1.items.0.missing"},
                                    {"id": "s2", "params": {"v": "${s1.items.1.missing}"}}])
def test_a_for_each_item_read_is_judged_on_the_tools_keys(reader):
    fan = _mcp("s1", for_each={"over": "${rows}"})
    ok = {"id": "s2", "guard": "s1.items.0.found", "params": {"v": "${s1.items.1.items}"}}
    check_result_refs({"steps": [fan, ok]}, TOOLS)  # no raise
    with pytest.raises(ValueError, match=r"s1\.items\.[01]\.missing"):
        check_result_refs({"steps": [fan, reader]}, TOOLS)


def test_a_for_each_usage_declares_only_outputs_an_item_has():
    """Its items reach a later step whole (``${s1.items}``), where the fields are read in
    an expression the check cannot trace: the usage's ``outputs`` stand for those reads,
    so a catalog row older than the skill still fails loud at install."""
    fan = _mcp("s1", for_each={"over": "${rows}"}, outputs=["items", "found"])
    check_result_refs({"steps": [fan]}, TOOLS)  # no raise
    with pytest.raises(ValueError, match=r"for_each outputs reads s1\.items\.\*\.newer"):
        check_result_refs({"steps": [{**fan, "outputs": ["items", "newer"]}]}, TOOLS)
    # a tool answering nothing (no properties) is not judged; nor a step without for_each
    check_result_refs({"steps": [{**fan, "outputs": ["result"]}]},
                      {ROLES: {"output_schema": {"type": "object", "properties": {}}}})
    check_result_refs({"steps": [_mcp("s1", outputs=["newer"])]}, TOOLS)


def test_a_contract_without_properties_or_an_unknown_tool_is_not_judged():
    assert mcp_result_keys(_mcp("s1"), {"output_schema": {"type": "object"}}) is None
    assert mcp_result_keys(_mcp("s1"), None) is None
    check_result_refs(_definition({"id": "s2", "guard": "s1.anything"}),
                      {ROLES: {"output_schema": {"type": "object"}}})


def test_the_allowed_envelope_is_the_activitys_own():
    from services.runtime.activities.mcp_call import _result
    from services.runtime.tools.mcp_gate import MCP_RESULT_ENVELOPE

    result = _result(output={}, key="k", server_key="s", tool_name="t", latency_ms=1,
                     delegation_level="L0", reused=False)
    assert set(result) == MCP_RESULT_ENVELOPE


def test_the_loader_runs_the_check_at_install(monkeypatch):
    from services.runtime.workforce_seed import loader, pack_checks

    seen: list[dict] = []
    monkeypatch.setattr(pack_checks, "check_result_refs",
                        lambda definition, tools: seen.append(definition))
    pack = {"pack_id": "p", "mcp_servers": []}
    workflow = {"id": "wf", "definition": {"steps": [{"id": "a", "type": "approval",
                                                      "guard": "True"}]}}
    loader._validate_workflow(pack, workflow, tools={})
    assert [s["id"] for s in seen[0]["steps"]] == ["a"]
