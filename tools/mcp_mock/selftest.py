"""Build-time selftest of every mock server (``python -m tools.mcp_mock.server --selftest``).

Runs inside the Docker build (``tools/mcp_mock/Dockerfile``), so an image that cannot
construct its own tools, or that serves the wrong wire shape, fails at build time rather
than at the first golden step. This is the only place the ``Tool(**d)`` wrapping and the
real ASGI app are exercised: the SDK is deliberately absent from the services virtualenv
(``services/tests/test_mcp_mock_contract.py`` pins that).

Per server key it proves:

* the fixture meets the contract (``contract.validate_fixture``);
* every descriptor round-trips through ``mcp.types.Tool`` and its schemas are valid;
* ``/mcp`` (the fixture's ``wire.mcp_path``) refuses a request without a bearer (401);
* an aegis-wrapped server with ``credential_headers`` refuses ``tools/list`` without its PAT
  header with the aegis 403 body on ``tools/list`` AND ``tools/call``
  (``contract.gateway_credential_refusal``);
* ``tools/list`` publishes ``annotations`` / ``outputSchema`` exactly when ``wire`` says so;
* each tool callable with a minimal schema-derived input answers ``tools/call`` with
  ``structuredContent`` exactly when ``wire`` says so, and its text block is JSON;
* a tool whose fixture answers with a JSON list is served as a text JSON array.

And once for the image: every synthetic ``files/**/*.png`` shows content (not blank).
"""
from __future__ import annotations

import json
import sys
from typing import Any

import jsonschema
from mcp.types import Tool

from . import (
    load_fixture,
    resolve_output,
    seed_rows,
    server_keys,
    tool_descriptors,
    validate_server,
    wire_config,
)
from .contract import (
    GATEWAY_FORBIDDEN_STATUS,
    FixtureContractError,
    credential_headers,
    gateway_credential_refusal,
)
from .multi import wire_paths
from .server import build_all_app, build_app, require_bearer_on_mcp

_ACCEPT = "application/json, text/event-stream"  # streamable HTTP requires both


def _fail(message: str) -> int:
    print(f"FAIL {message}", file=sys.stderr)
    return 1


def _rpc(client, path: str, method: str, params: dict | None = None,
         bearer: bool = True, extra: dict[str, str] | None = None) -> Any:
    headers = {"accept": _ACCEPT, **(extra or {})}
    if bearer:
        headers["authorization"] = "Bearer selftest"
    body: dict[str, Any] = {"jsonrpc": "2.0", "id": 1, "method": method}
    if params is not None:
        body["params"] = params
    return client.post(path, json=body, headers=headers)


def _check_descriptors(key: str) -> int:
    for descriptor in tool_descriptors(key):
        tool = Tool(**descriptor)
        # A plain dump is snake_case (by_alias would render the camelCase wire form),
        # so this compares like-for-like with the fixture.
        dumped = tool.model_dump(exclude_none=True)
        for field, expected in descriptor.items():
            if dumped.get(field) != expected:
                return _fail(f"{key}.{tool.name}: field {field!r} did not round-trip "
                             "through mcp.types.Tool")
        jsonschema.Draft202012Validator.check_schema(descriptor["input_schema"])
        if "output_schema" in descriptor:
            jsonschema.Draft202012Validator.check_schema(descriptor["output_schema"])
    return 0


def _credential(key: str) -> dict[str, str] | None:
    """A stand-in value for the server's first declared credential header (the mock
    checks presence only, never the value); ``None`` when it declares none."""
    declared = credential_headers(load_fixture(key))
    return {declared[0]: "selftest"} if declared else None


def _check_list(key: str, client, wire: dict) -> tuple[int, list[dict]]:
    path = wire["mcp_path"]
    unauth = _rpc(client, path, "tools/list", bearer=False)
    if unauth.status_code != 401:
        return _fail(f"{key}: no bearer must be 401, got {unauth.status_code}"), []
    expected = gateway_credential_refusal(load_fixture(key), {})
    if expected is not None:
        no_pat = _rpc(client, path, "tools/list")
        if no_pat.status_code != GATEWAY_FORBIDDEN_STATUS or no_pat.json() != expected:
            return _fail(f"{key}: tools/list without the PAT header must be "
                         f"{GATEWAY_FORBIDDEN_STATUS} {expected}, got {no_pat.status_code}"), []
    listed = _rpc(client, path, "tools/list", extra=_credential(key))
    if listed.status_code != 200:
        return _fail(f"{key}: tools/list returned {listed.status_code}"), []
    tools = listed.json().get("result", {}).get("tools", [])
    for tool in tools:
        for key_name, flag in (("annotations", "annotations"), ("outputSchema", "output_schema")):
            if (key_name in tool) != bool(wire[flag]):
                return _fail(f"{key}.{tool['name']}: '{key_name}' present={key_name in tool}, "
                             f"wire.{flag}={wire[flag]}"), []
    return 0, tools


def _minimal_arguments(input_schema: dict) -> dict[str, str] | None:
    """The smallest input the schema accepts when every required field is a string
    (``None`` when a required field is not, so the tool is not called blind)."""
    props = input_schema.get("properties") or {}
    args: dict[str, str] = {}
    for name in input_schema.get("required") or []:
        prop = props.get(name) or {}
        if prop.get("type") != "string" or "pattern" in prop or "enum" in prop:
            return None
        args[name] = "x" * max(int(prop.get("minLength", 1)), 1)
    # A root combinator (``anyOf`` …) or any other rule may still refuse it: then the
    # tool is not called blind either.
    return args if jsonschema.Draft202012Validator(input_schema).is_valid(args) else None


def _check_calls(key: str, client, wire: dict) -> int:
    path = wire["mcp_path"]
    extra = _credential(key)
    expected = gateway_credential_refusal(load_fixture(key), {})
    first = load_fixture(key)["tools"][0]["name"]
    if expected is not None:  # aegis refuses tools/call without the PAT too, before MCP
        no_pat = _rpc(client, path, "tools/call", {"name": first, "arguments": {}})
        if no_pat.status_code != GATEWAY_FORBIDDEN_STATUS or no_pat.json() != expected:
            return _fail(f"{key}: tools/call without the PAT header must be "
                         f"{GATEWAY_FORBIDDEN_STATUS} {expected}, got {no_pat.status_code}")
    for entry in load_fixture(key)["tools"]:
        args = _minimal_arguments(entry.get("input_schema") or {})
        if args is None or entry.get("serves_files") is True:  # a file tool needs a real ref
            continue
        call = _rpc(client, path, "tools/call", {"name": entry["name"], "arguments": args},
                    extra=extra)
        if call.status_code != 200:
            return _fail(f"{key}.{entry['name']}: tools/call returned {call.status_code}")
        result = call.json().get("result", {})
        if result.get("isError"):
            return _fail(f"{key}.{entry['name']}: tools/call is an error result")
        if ("structuredContent" in result) != bool(wire["structured_content"]):
            return _fail(f"{key}.{entry['name']}: structuredContent present="
                         f"{'structuredContent' in result}, wire={wire['structured_content']}")
        try:
            served = json.loads((result.get("content") or [{}])[0].get("text", ""))
        except ValueError:
            return _fail(f"{key}.{entry['name']}: text block is not JSON")
        expected = resolve_output(key, entry["name"], args)
        if isinstance(expected, list) and not isinstance(served, list):
            return _fail(f"{key}.{entry['name']}: a list fixture must be served as a JSON array")
    return 0


def _check_files() -> int:
    """Every synthetic image the mock serves shows content (a blank scan makes the
    vision tier read nothing — ``image_check``)."""
    from .file_refs import FILES_DIR
    from .image_check import blank_png_reason

    images = sorted(FILES_DIR.rglob("*.png"))
    for path in images:
        reason = blank_png_reason(path.read_bytes())
        if reason:
            return _fail(f"files/{path.relative_to(FILES_DIR)}: {reason} — regenerate with "
                         "`python -m tools.mcp_mock.make_scan_samples`")
    print(f"selftest OK: files — {len(images)} images show content")
    return 0


def _check_co_hosted() -> int:
    """``--server a,b,c``: every key with its own wire path (aegis ``/mcp/<key>``) answers
    ``tools/list`` there from ONE process byte-for-byte as its own pod does (AD-11)."""
    from starlette.testclient import TestClient

    keys = tuple(wire_paths(server_keys()).values())
    with TestClient(build_all_app(keys)) as shared:
        for key in keys:
            path, extra = wire_config(key)["mcp_path"], _credential(key)
            with TestClient(require_bearer_on_mcp(build_app(key), key)) as own:
                if (_rpc(shared, path, "tools/list", extra=extra).content
                        != _rpc(own, path, "tools/list", extra=extra).content):
                    return _fail(f"{key}: co-hosted tools/list differs from its own pod")
    print(f"selftest OK: co-hosted — {len(keys)} servers on their own wire paths, one process")
    return 0


def selftest() -> int:
    from starlette.testclient import TestClient

    if _check_files():
        return 1
    for key in server_keys():
        try:
            validate_server(key)
        except FixtureContractError as exc:
            return _fail(f"{key}: {exc}")
        if _check_descriptors(key):
            return 1
        wire = wire_config(key)
        # The bearer check lives in the wrapper main() serves; `with` runs the lifespan
        # that starts the SDK's streamable-HTTP session manager.
        with TestClient(require_bearer_on_mcp(build_app(key), key)) as client:
            status, tools = _check_list(key, client, wire)
            if status or _check_calls(key, client, wire):
                return 1
        print(f"selftest OK: {key} — {len(tools)} tools, {len(seed_rows(key))} seed rows, "
              "wire contract verified")
    build_all_app()
    print(f"selftest OK: all — {len(server_keys())} servers in one process")
    return _check_co_hosted()
