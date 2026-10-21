"""Mock MCP server (Inside / SSC) — the SDK half.

Runs ONE mock server per process, chosen by ``--server <key>`` (a fixture name in
``fixtures/``). Two Deployments of the same image therefore give us ``inside`` and
``ssc`` without a second image or any env-var config.

Everything it serves comes from the tracked fixture via the pure sibling module
(``tools/mcp_mock/__init__.py``), so the descriptors here, the schemas the seed
writes into ``mcp_server_tools``, and the shapes the contract test deep-equals are
all one source.

ROUTES
======
``GET  /healthz``            liveness/readiness.
``POST /tools/{tool}``       the plain-JSON tool call the platform uses THIS slice
                             (``mcp_client_hub``). Honours ``Idempotency-Key``.
``GET  /__stats``            call counters + active fixture modes + seen keys.
``POST /__fixture``          switch a tool to a named fixture, e.g.
                             ``{"inside.leave_balance": "__negative__"}``.
``POST /__reset``            clear counters/modes/keys between golden runs.
``ANY  /mcp``                the REAL MCP streamable-HTTP app, built with the SDK's
                             lowlevel ``Server`` (``on_list_tools`` / ``on_call_tool``).

Why both ``/tools/{tool}`` and ``/mcp``: AD-1 scopes the MCP *transport* biên to a
later slice of T-16, so the platform speaks plain HTTP for now — but G-06 requires
the mock to be a real MCP server, and standing it up now means the transport slice
has a genuine peer to talk to instead of a newly-written one. Both paths share
``_run_tool``, so the two can never answer differently.

SDK facts, verified against mcp 2.3.0 on 2026-10-16 (not copied from the SDD,
which describes a v1 API that no longer exists):
  * ``from mcp.server import Server, ServerRequestContext`` — there is no ``MCPServer``;
  * handlers are CONSTRUCTOR kwargs (``on_list_tools=`` / ``on_call_tool=``), each
    ``async (ctx, params) -> Result``;
  * ``Tool(name=…, description=…, input_schema=…, output_schema=…)`` is snake_case
    (``model_dump(by_alias=True)`` renders the camelCase wire form);
  * ``CallToolResult(content=[...], is_error=…, structured_content=…)``;
  * the SDK no longer validates arguments against ``input_schema`` — so we do
    (``validate_arguments``), otherwise a wrong argument shape would pass silently.

NOT A SECURITY BOUNDARY. This is an unauthenticated in-cluster mock (ClusterIP
only, never an Ingress) exactly like ``tools/llm_sim``. It does ASSERT that a
caller presented a bearer token, because the platform's ``token_strategy="user"``
passthrough is otherwise untestable (OQ-8) — but it never verifies the signature,
and must never be reachable from outside the cluster.
"""
from __future__ import annotations

import argparse
import json
import logging
import sys

import jsonschema
from mcp.server import Server, ServerRequestContext
from mcp.server.transport_security import TransportSecuritySettings
from mcp.types import (
    CallToolRequestParams,
    CallToolResult,
    ListToolsResult,
    PaginatedRequestParams,
    TextContent,
    Tool,
    ToolAnnotations,
)
from starlette.requests import Request
from starlette.responses import JSONResponse
from starlette.routing import Route

from . import (
    MockFixtureError,
    MockState,
    load_fixture,
    resolve_output,
    seed_rows,
    server_keys,
    tool_descriptors,
    validate_arguments,
)

logger = logging.getLogger("mcp_mock.server")

STATE = MockState()
#: Same value as ``services/runtime/tools/mcp_wire.IDEMPOTENCY_META_KEY`` (test-pinned).
IDEMPOTENCY_META_KEY = "io.agentos/idempotency-key"


def _problem(status: int, detail: str, *, code: str) -> JSONResponse:
    """A machine-readable error. ``code`` is the stable field a test asserts on;
    ``detail`` is for a human reading the pod log."""
    return JSONResponse({"error": code, "detail": detail}, status_code=status)


def _require_bearer(request: Request) -> str | None:
    """The presented bearer token, or ``None``.

    Deliberately NOT verified — this is a mock. Its only job is to make the
    platform's user-token passthrough observable: ``/tools/*`` refuses a call with
    no ``Authorization`` header, so a regression that silently dropped the user's
    identity (and fell back to a service identity) fails the golden run instead of
    passing it. The assumption that the real Inside/SSC accept a user token
    remains UNVERIFIED pending the company SSO metadata (OQ-8).
    """
    header = request.headers.get("authorization") or ""
    scheme, _, token = header.partition(" ")
    if scheme.lower() != "bearer" or not token.strip():
        return None
    return token.strip()


def _run_tool(
    server_key: str, tool_name: str, arguments: dict, *, idempotency_key: str | None,
) -> tuple[dict, bool]:
    """Validate → (maybe replay) → produce the canned output.

    Returns ``(output, replayed)``. ``replayed`` is True when an
    ``Idempotency-Key`` we have already answered short-circuited the call — in
    which case the counter is NOT bumped, which is precisely what golden step b14
    asserts ("same ticket_id, counter +0").

    Shared by the plain-HTTP route and the MCP ``on_call_tool`` handler so the two
    transports can never diverge.
    """
    validate_arguments(server_key, tool_name, arguments)
    replayed = STATE.replay(idempotency_key)
    if replayed is not None:
        logger.info(
            "replay %s.%s via Idempotency-Key (no new side effect)",
            server_key, tool_name)
        return replayed, True
    output = resolve_output(
        server_key, tool_name, arguments,
        mode=STATE.mode_of(f"{server_key}.{tool_name}"))
    STATE.record_call(server_key, tool_name)
    STATE.remember(idempotency_key, output)
    return output, False


def _build_routes(server_key: str) -> list[Route]:
    """The plain-HTTP routes, closed over the server this process serves."""

    async def healthz(_request: Request) -> JSONResponse:
        return JSONResponse({"status": "ok", "server": server_key})

    async def call_tool_http(request: Request) -> JSONResponse:
        tool_name = request.path_params["tool"]
        if _require_bearer(request) is None:
            return _problem(
                401, "missing or malformed Authorization: Bearer <token>",
                code="unauthenticated")
        try:
            payload = await request.json()
        except (ValueError, json.JSONDecodeError):
            return _problem(400, "body must be a JSON object", code="bad_json")
        if not isinstance(payload, dict):
            return _problem(400, "body must be a JSON object", code="bad_json")
        try:
            output, replayed = _run_tool(
                server_key, tool_name, payload,
                idempotency_key=request.headers.get("idempotency-key"))
        except MockFixtureError as exc:
            return _problem(404, str(exc), code="unknown_tool")
        except jsonschema.ValidationError as exc:
            return _problem(422, exc.message, code="schema_violation")
        headers = {"X-Mock-Replayed": "1"} if replayed else {}
        return JSONResponse(output, headers=headers)

    async def stats(_request: Request) -> JSONResponse:
        return JSONResponse({"server": server_key, **STATE.stats()})

    async def set_fixture(request: Request) -> JSONResponse:
        try:
            payload = await request.json()
        except (ValueError, json.JSONDecodeError):
            return _problem(400, "body must be a JSON object", code="bad_json")
        if not isinstance(payload, dict) or not payload:
            return _problem(
                400, 'expected {"<server>.<tool>": "<mode>"}', code="bad_request")
        try:
            for qualified, mode in payload.items():
                STATE.set_mode(str(qualified), str(mode))
        except MockFixtureError as exc:
            # Fail LOUD on an unknown mode: silently keeping the happy-path
            # fixture would make a negative-branch assertion pass vacuously.
            return _problem(422, str(exc), code="unknown_fixture_mode")
        return JSONResponse({"ok": True, "modes": STATE.stats()["modes"]})

    async def reset(_request: Request) -> JSONResponse:
        STATE.reset()
        return JSONResponse({"ok": True})

    return [
        Route("/healthz", healthz, methods=["GET"]),
        Route("/tools/{tool}", call_tool_http, methods=["POST"]),
        Route("/__stats", stats, methods=["GET"]),
        Route("/__fixture", set_fixture, methods=["POST"]),
        Route("/__reset", reset, methods=["POST"]),
    ]


def tool_annotations(server_key: str) -> dict[str, ToolAnnotations]:
    """MCP ``ToolAnnotations`` per tool, derived from the fixture's ``effects``.

    A ``read`` tool is published ``readOnlyHint=true, destructiveHint=false``; a
    ``write`` tool ``readOnlyHint=false, destructiveHint=true``. This is what lets the
    platform's catalog refresh (spec mcp-enablement R-2) label a tool from what the
    server says instead of from a hand-copied pack — the label still stays untrusted
    and admin-overridable on the platform side.
    """
    out: dict[str, ToolAnnotations] = {}
    for tool in load_fixture(server_key)["tools"]:
        read = tool.get("effects") == "read"
        out[tool["name"]] = ToolAnnotations(read_only_hint=read, destructive_hint=not read)
    return out


def require_bearer_on_mcp(app):
    """ASGI wrapper: ``/mcp`` refuses a request without ``Authorization: Bearer``.

    Same contract as ``/tools/*`` (``_require_bearer``): the mock never VERIFIES the
    token, it only makes the gateway's ``backendAuth.passthrough`` observable — a
    gateway that stripped the caller's JWT (agentgateway's default after jwtAuth)
    would get a 401 here and fail the proof instead of passing it silently.
    """

    async def wrapped(scope, receive, send):
        if scope.get("type") == "http" and scope.get("path", "").startswith("/mcp"):
            headers = dict(scope.get("headers") or [])
            scheme, _, token = headers.get(b"authorization", b"").decode(
                "latin-1").partition(" ")
            if scheme.lower() != "bearer" or not token.strip():
                response = _problem(
                    401, "missing or malformed Authorization: Bearer <token>",
                    code="unauthenticated")
                await response(scope, receive, send)
                return
        await app(scope, receive, send)

    return wrapped


def build_app(server_key: str):
    """The Starlette ASGI app: the SDK's streamable-HTTP MCP app at ``/mcp`` plus
    the plain-HTTP routes mounted alongside it."""
    descriptors = tool_descriptors(server_key)
    annotations = tool_annotations(server_key)

    async def handle_list_tools(
        _ctx: ServerRequestContext, _params: PaginatedRequestParams | None,
    ) -> ListToolsResult:
        # ``Tool(**d)`` over the SAME dicts the contract test deep-equals, so what
        # MCP publishes and what the registry stores cannot drift.
        return ListToolsResult(tools=[
            Tool(**d, annotations=annotations.get(d["name"])) for d in descriptors])

    async def handle_call_tool(
        _ctx: ServerRequestContext, params: CallToolRequestParams,
    ) -> CallToolResult:
        try:
            # The gateway path carries the key in ``_meta`` (no HTTP header reaches
            # the target): ``mcp_wire.IDEMPOTENCY_META_KEY``, pinned by the contract test.
            output, _replayed = _run_tool(
                server_key, params.name, dict(params.arguments or {}),
                idempotency_key=(params.meta or {}).get(IDEMPOTENCY_META_KEY))
        except (MockFixtureError, jsonschema.ValidationError) as exc:
            message = getattr(exc, "message", str(exc))
            return CallToolResult(
                content=[TextContent(type="text", text=message)], is_error=True)
        return CallToolResult(
            content=[TextContent(
                type="text", text=json.dumps(output, ensure_ascii=False))],
            structured_content=output,
            is_error=False,
        )

    server = Server(
        f"agentos-mock-{server_key}",
        on_list_tools=handle_list_tools,
        on_call_tool=handle_call_tool,
    )
    app = server.streamable_http_app(
        streamable_http_path="/mcp",
        json_response=True,
        stateless_http=True,
        custom_starlette_routes=_build_routes(server_key),
        # Cluster-internal mock reached by its Service DNS name, so the SDK's
        # DNS-rebinding Host/Origin check has no fixed hostname to pin and would
        # only produce confusing 421s. Safe ONLY because this never has an
        # Ingress (see the module docstring + infra/kind/mcp-mocks.yaml).
        transport_security=TransportSecuritySettings(
            enable_dns_rebinding_protection=False),
    )
    return app


def selftest() -> int:
    """Prove the fixture → SDK wrapping round-trips, for EVERY mock server.

    Run inside the Docker build (``RUN python -m mcp_mock.server --selftest``), so
    an image that cannot construct its own tools fails at build time rather than
    at the first golden step. This is also the only place the ``Tool(**d)``
    wrapping is exercised, because the SDK is deliberately absent from the main
    virtualenv (see the package docstring).
    """
    for key in server_keys():
        descriptors = tool_descriptors(key)
        rows = seed_rows(key)
        tools = [Tool(**d) for d in descriptors]
        for descriptor, tool in zip(descriptors, tools, strict=True):
            # A plain dump is snake_case (by_alias would render the camelCase
            # wire form), so this compares like-for-like with the fixture.
            dumped = tool.model_dump(exclude_none=True)
            for field, expected in descriptor.items():
                if dumped.get(field) != expected:
                    print(
                        f"FAIL {key}.{tool.name}: field {field!r} did not round-trip "
                        f"through mcp.types.Tool", file=sys.stderr)
                    return 1
            jsonschema.Draft202012Validator.check_schema(descriptor["input_schema"])
            jsonschema.Draft202012Validator.check_schema(descriptor["output_schema"])
        build_app(key)
        print(f"selftest OK: {key} — {len(tools)} tools, {len(rows)} seed rows")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="AgentOS mock MCP server")
    # CLI rather than env on purpose: an explicit `args:` in the manifest is
    # easier to read than an env var, and it keeps this file clear of the
    # os.environ reads the code-health guardrail blocks outside config modules.
    parser.add_argument("--server", help="fixture key to serve (e.g. inside, ssc)")
    parser.add_argument("--host", default="0.0.0.0")  # noqa: S104 - in-cluster mock
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--selftest", action="store_true",
                        help="validate every fixture against the SDK, then exit")
    args = parser.parse_args(argv)

    logging.basicConfig(level=logging.INFO,
                        format="%(asctime)s | %(name)s | %(levelname)s | %(message)s")
    if args.selftest:
        return selftest()
    if not args.server:
        parser.error("--server is required (one of: " + ", ".join(server_keys()) + ")")
    if args.server not in server_keys():
        parser.error(
            f"unknown server {args.server!r}; have: {', '.join(server_keys())}")

    import uvicorn

    logger.info("mock MCP server %r listening on %s:%d",
                args.server, args.host, args.port)
    uvicorn.run(require_bearer_on_mcp(build_app(args.server)), host=args.host, port=args.port,
                log_level="info")
    return 0


if __name__ == "__main__":
    sys.exit(main())
