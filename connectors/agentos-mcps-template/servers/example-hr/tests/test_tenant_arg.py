"""The SDK consumes the wire tenant before validating or calling a tool."""
from __future__ import annotations

import json

import mcp_conformance as checker
import pytest
import server as example
from agentos_mcp_sdk.contract import ToolSpec, load_catalog
from agentos_mcp_sdk.refs import TENANT_ARG, TENANT_HEADER, tenant_of
from agentos_mcp_sdk.server import build_app


@pytest.fixture
def tenant_client(serve):
    seen = []

    async def handler(args, ctx):
        seen.append((tenant_of(ctx.headers), args.copy()))
        return {"employee_id": args["employee_id"], "full_name": "A", "department": "B"}

    catalog = load_catalog(example.CATALOG_PATH)
    assert catalog.tools["get_employee"].input_schema["additionalProperties"] is False
    app = build_app(catalog, dict.fromkeys(catalog.tools, handler))
    return checker.Client(f"{serve(app)}/mcp", "user-jwt", 10), seen


def _call(client, extra_args, *, header=None):
    params = {"name": "get_employee", "arguments": {"employee_id": "E1", **extra_args}}
    body, headers = checker.build_request("tools/call", params, request_id=1, token=client.token)
    if header is not None:
        headers[TENANT_HEADER] = header
    response = client.post_raw(json.dumps(body).encode("utf-8"), headers)
    messages = checker.parse_messages(response.body, response.headers["content-type"])
    return checker.find_response(messages, 1)["result"]


@pytest.mark.parametrize(("extra_args", "header"), [
    ({TENANT_ARG: "tenant-a"}, None),
    ({TENANT_ARG: "tenant-a"}, "tenant-a"),
    ({}, "tenant-a"),
])
def test_handler_receives_tenant_with_only_schema_arguments(tenant_client, extra_args, header):
    client, seen = tenant_client
    result = _call(client, extra_args, header=header)

    assert result["structuredContent"]["employee_id"] == "E1"
    assert seen == [("tenant-a", {"employee_id": "E1"})]


def test_mock_renders_the_tenant_with_only_schema_arguments(serve, monkeypatch):
    seen = []

    def mock_output(self, args):
        seen.append(args.copy())
        return {"employee_id": "E1", "full_name": "A", "department": "{tenant}"}

    monkeypatch.setattr(ToolSpec, "mock_output", mock_output)
    app = build_app(load_catalog(example.CATALOG_PATH), {}, mock=True)
    client = checker.Client(f"{serve(app)}/mcp", "user-jwt", 10)
    result = _call(client, {TENANT_ARG: "tenant-a"})

    assert result["structuredContent"]["department"] == "tenant-a"
    assert seen == [{"employee_id": "E1"}]


@pytest.mark.parametrize(("extra_args", "header", "message"), [
    ({TENANT_ARG: "tenant-a"}, "tenant-b", "không khớp"),
    ({TENANT_ARG: "../x"}, None, "Thiếu hoặc sai đơn vị (tenant)"),
    ({TENANT_ARG: ""}, None, "Thiếu hoặc sai đơn vị (tenant)"),
    ({TENANT_ARG: None}, "tenant-a", "Thiếu hoặc sai đơn vị (tenant)"),
    ({}, None, "Thiếu hoặc sai đơn vị (tenant)"),
])
def test_invalid_tenant_returns_tool_error(tenant_client, extra_args, header, message):
    client, seen = tenant_client
    result = _call(client, extra_args, header=header)

    assert result["isError"] is True
    assert result["_meta"]["io.agentos/error"]["code"] == "invalid_arguments"
    assert message in result["content"][0]["text"]
    assert seen == []
