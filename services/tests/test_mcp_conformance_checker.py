"""MCP server conformance checker (spec mcp-enablement R-9) — pinned to the platform.

The checker (``connectors/agentos-mcps-template/conformance/``: ``mcp_conformance.py``
runner + ``contract_checks.py`` pure checks) is
deliberately an independent client, so these tests are what keep it honest against
the two platform consumers it speaks for:

* the wire: its request headers equal ``mcp_wire.build_request`` (2026-07-28 stateless);
* the catalog: the label and key it predicts equal what ``mcp_catalog_sync`` stores,
  and its projected descriptor validates ``tools/mcp_schema.json``.

Fixtures are the S1-B mock's own (``tools.mcp_mock``) — no second mock. The live run
against the mock server is in the S2-C handoff (the SDK is absent from this venv).
"""
from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

import pytest

from services.runtime.tools import mcp_catalog_sync as sync
from services.runtime.tools import mcp_wire
from tools import mcp_mock

ROOT = Path(__file__).resolve().parents[2]
_PATH = ROOT / "connectors" / "agentos-mcps-template" / "conformance" / "mcp_conformance.py"
sys.path.insert(0, str(_PATH.parent))  # the runner imports its sibling contract_checks
_spec = importlib.util.spec_from_file_location("mcp_conformance", _PATH)
checker = importlib.util.module_from_spec(_spec)
sys.modules["mcp_conformance"] = checker
_spec.loader.exec_module(checker)

DESCRIPTOR_SCHEMA = json.loads(
    (ROOT / "services" / "runtime" / "tools" / "mcp_schema.json").read_text(encoding="utf-8"))


def _contract_keys() -> tuple[str, ...]:
    """Mock servers held to the agentos-mcps contract: those whose fixture ``wire``
    publishes annotations (an aegis-shaped fixture disables them, so it is out of scope)."""
    return tuple(k for k in mcp_mock.server_keys()
                 if mcp_mock.wire_config(k).get("annotations", True))


def _wire_tools(server_key: str) -> list[dict]:
    """The mock's tools in MCP wire form, as tools/list serves them (``outputSchema`` and
    ``annotations`` only when the fixture's ``wire`` publishes them)."""
    effects = {t["name"]: t["effects"] for t in mcp_mock.load_fixture(server_key)["tools"]}
    wire = mcp_mock.wire_config(server_key)
    out = []
    for d in mcp_mock.tool_descriptors(server_key):
        read = effects[d["name"]] == "read"
        tool = {"name": d["name"], "description": d["description"],
                "inputSchema": d["input_schema"]}
        if wire["output_schema"]:
            tool["outputSchema"] = d["output_schema"]
        if wire["annotations"]:
            tool["annotations"] = {"readOnlyHint": read, "destructiveHint": not read}
        out.append(tool)
    return out


def _levels(report) -> dict[str, str]:
    return {c.id: c.level for c in report.checks}


def test_request_headers_match_the_platform_client():
    params = {"name": "inside_leave_balance", "arguments": {}}
    body, headers = checker.build_request("tools/call", params, request_id=7, token="t")
    wbody, wheaders = mcp_wire.build_request("tools/call", params, request_id=7, token="t")
    assert headers == wheaders
    assert body["params"]["_meta"].keys() == wbody["params"]["_meta"].keys()
    assert body["params"]["_meta"]["io.modelcontextprotocol/protocolVersion"] == \
        mcp_wire.PROTOCOL_VERSION


@pytest.mark.parametrize("server_key", _contract_keys())
def test_label_and_key_match_the_catalog_sync(server_key):
    for tool in _wire_tools(server_key):
        row, why = sync.parse_gateway_tool(
            {**tool, "name": mcp_wire.gateway_tool_name(server_key, tool["name"])})
        assert why is None
        assert checker.label_of(tool["annotations"]) == (row["effects"], row["delegation_level"])
        desc = checker.project_descriptor(server_key, tool)
        assert desc["name"] == sync.catalog_name(server_key, tool["name"])


def test_no_annotation_is_write_like_the_catalog_sync():
    row, _ = sync.parse_gateway_tool({"name": "x_y", "inputSchema": {"type": "object"}})
    assert checker.label_of(None) == (row["effects"], row["delegation_level"]) == ("write", "L3")


@pytest.mark.parametrize("server_key", _contract_keys())
def test_mock_tools_have_no_fail(server_key):
    """The legacy mock passes the default level. Its one known strict gap — a write
    tool states no ``idempotentHint`` (SSC ``ticket_create``, Inside
    ``onboarding_update``; the mock derives annotations from ``effects`` only) — is a
    WARN (reported as debt in S2-C and T-8)."""
    report = checker.Report(url="-", strict=False)
    for tool in _wire_tools(server_key):
        checker.check_tool(report, server_key, tool, DESCRIPTOR_SCHEMA)
    assert [c for c in report.checks if c.level == checker.FAIL] == []
    assert {(c.tool, c.id) for c in report.checks if c.level == checker.WARN} <= {
        ("ticket_create", "tool.annotations"), ("onboarding_update", "tool.annotations")}


def _one(tool: dict, *, strict: bool = False, server_key: str = "inside") -> dict[str, str]:
    report = checker.Report(url="-", strict=strict)
    checker.check_tool(report, server_key, tool, DESCRIPTOR_SCHEMA)
    return _levels(report)


GOOD = _wire_tools("inside")[0]


@pytest.mark.parametrize(("mutate", "check", "loose", "strict"), [
    (lambda t: t.pop("annotations"), "tool.annotations", "WARN", "FAIL"),
    (lambda t: t.update(annotations={"readOnlyHint": True, "destructiveHint": True}),
     "tool.annotations", "FAIL", "FAIL"),
    (lambda t: t.update(annotations={"readOnlyHint": False}), "tool.annotations", "WARN", "FAIL"),
    (lambda t: t.update(name="Leave-Balance"), "tool.name", "FAIL", "FAIL"),
    (lambda t: t.update(description=""), "tool.description", "FAIL", "FAIL"),
    (lambda t: t.update(inputSchema={"type": "objec"}), "tool.input_schema", "FAIL", "FAIL"),
    (lambda t: t.update(inputSchema={"type": "object"}), "tool.input_schema", "WARN", "FAIL"),
    (lambda t: t.pop("outputSchema"), "tool.output_schema", "WARN", "FAIL"),
])
def test_each_contract_break_is_caught(mutate, check, loose, strict):
    tool = json.loads(json.dumps(GOOD))
    mutate(tool)
    assert _one(tool)[check] == loose
    assert _one(tool, strict=True)[check] == strict


def test_bind_keyword_is_the_platforms():
    from services.runtime.ai import mcp_tool_choice

    assert checker.BIND_KEYWORD == mcp_tool_choice.BIND_KEYWORD
    assert checker.BIND_VALUES == {mcp_tool_choice.BIND_INITIATOR}


@pytest.mark.parametrize("server_key", mcp_mock.server_keys())
def test_mock_bound_arguments_pass_and_match_the_platform_reading(server_key):
    from services.runtime.ai.mcp_tool_choice import principal_bound

    for tool in _wire_tools(server_key):
        levels = _one(tool, strict=True, server_key=server_key)
        if principal_bound(tool["inputSchema"]):
            assert levels["tool.bind"] == "PASS"
        else:
            assert "tool.bind" not in levels


def _bound(prop_patch: dict | None = None, *, where: str = "property") -> dict:
    tool = json.loads(json.dumps(GOOD))
    schema = tool["inputSchema"]
    if where == "root":
        schema[checker.BIND_KEYWORD] = "initiator"
    elif where == "nested":
        schema["properties"]["employee_id"] = {
            "type": "object", "properties": {"id": {"type": "string",
                                                    checker.BIND_KEYWORD: "initiator"}}}
    else:
        schema["properties"]["employee_id"].update(prop_patch or {})
    return tool


@pytest.mark.parametrize("tool", [
    _bound({checker.BIND_KEYWORD: "manager"}),
    _bound({"type": "integer"}),
    _bound(where="root"),
    _bound(where="nested"),
])
def test_a_misplaced_or_unknown_bind_fails(tool):
    assert _one(tool)["tool.bind"] == "FAIL"


def test_descriptor_projection_rejects_a_bad_server_key():
    assert _one(GOOD, server_key="Inside_HR")["tool.descriptor"] == "FAIL"


def _err(code=None, *, text="x"):
    meta = {checker.ERROR_META_KEY: {"code": code}} if code else {}
    return {"result": {"isError": True, "content": [{"type": "text", "text": text}],
                       "_meta": meta}}


@pytest.mark.parametrize(("resp", "level"), [
    ({"error": {"code": -32602}}, "PASS"),
    (_err(), "WARN"),
    ({"result": {"isError": False, "content": []}}, "FAIL"),
    ({"error": {"code": -32603}}, "FAIL"),
    (None, "FAIL"),
])
def test_unknown_tool_classification(resp, level):
    assert checker.classify_unknown_tool(resp)[0] == level


@pytest.mark.parametrize(("resp", "level"), [
    (_err("invalid_arguments"), "PASS"),
    (_err(), "WARN"),
    (_err("not_found"), "WARN"),
    (_err("invalid_arguments", text=""), "FAIL"),
    ({"result": {"isError": False, "structuredContent": {}}}, "FAIL"),
    ({"error": {"code": -32602}}, "PASS"),
])
def test_invalid_arguments_classification(resp, level):
    got = checker.classify_tool_error(resp, expected_code="invalid_arguments", protocol_ok=True)
    assert got[0] == level


def test_probe_arguments_always_violate_the_schema():
    for tool in _wire_tools("inside") + _wire_tools("ssc"):
        args = checker.invalid_arguments_for(tool["inputSchema"])
        assert args is not None
        with pytest.raises(Exception):  # noqa: B017 - any jsonschema.ValidationError
            __import__("jsonschema").validate(args, tool["inputSchema"])
    assert checker.invalid_arguments_for({"type": "object"}) is None


def test_sse_and_json_bodies_parse_alike():
    msg = {"jsonrpc": "2.0", "id": 3, "result": {"tools": []}}
    sse = f"event: message\ndata: {json.dumps(msg)}\n\n".encode()
    assert checker.parse_messages(sse, "text/event-stream") == [msg]
    assert checker.parse_messages(json.dumps(msg).encode(), "application/json") == [msg]
    assert checker.find_response([msg], 3) == msg


def test_behind_the_gateway_only_this_targets_tools_are_checked(monkeypatch):
    """R-10 acceptance runs the checker at the agentgateway URL, which lists EVERY
    target as ``<target>_<tool>``. Unscoped, the prefixed name failed ``tool.name`` and
    other targets' tools were judged as this server's (S3 kind, 2026-10-21). Red when
    ``_gateway_scope`` / the prefix strip is removed."""
    prefixed = [{**t, "name": f"{key}_{t['name']}"}
                for key in ("inside", "ssc") for t in _wire_tools(key)]
    for name in ("_check_auth", "_check_protocol_errors", "_probe_invalid_arguments",
                 "_run_samples"):
        monkeypatch.setattr(checker, name, lambda *a, **k: None)
    monkeypatch.setattr(checker, "_list_tools", lambda client, report: prefixed)

    report = checker.run("http://gw/mcp", server_key="ssc", token="t", strict=False,
                         probe_writes=False, samples={}, descriptor_schema=DESCRIPTOR_SCHEMA)

    checked = {c.tool for c in report.checks if c.id == "tool.name"}
    assert checked == {t["name"] for t in _wire_tools("ssc")}  # unprefixed, ssc only
    assert [c for c in report.checks if c.level == checker.FAIL] == []
    assert _levels(report)["protocol.gateway"] == checker.PASS


def test_contract_keys_select_by_wire_data():
    """The agentos-mcps contract applies to fixtures that publish annotations; an
    aegis-shaped fixture (``wire.annotations: false``) is out of scope, never inside/ssc."""
    keys = set(_contract_keys())
    assert {"inside", "ssc"} <= keys
    assert "lc-inside-service" not in keys

