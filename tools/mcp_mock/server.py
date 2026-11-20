"""Generic mock MCP server — the SDK half (spec mcp-enabler R-3, T-1).

``--server <key>`` serves ONE fixture from ``fixtures/`` (the Golden-2 Inside / SSC
Deployments). ``--server all`` serves EVERY fixture from one process, each under its own
prefix: ``/<key>/mcp``, ``/<key>/tools/{tool}``, ``/<key>/__stats`` … with state kept
per server (one Deployment on kind instead of 30+ pods). Same image, no env-var config.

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
``POST /__reset``            clear counters/modes/keys/records between golden runs.
``POST /__records``          seed records a tool reads by argument (``records.py``).
``ANY  /mcp``                the REAL MCP streamable-HTTP app, built with the SDK's
                             lowlevel ``Server`` (``on_list_tools`` / ``on_call_tool``).

``--server all`` (every fixture) or ``--server a,b,c`` (exactly those) serves several keys
from ONE process (``multi.py``): every route above sits under ``/<key>``, a key with its own
wire path (aegis ``/mcp/<key>``) also answers there unchanged, and a request that dialled the
key's Service (Host ``mcp-mock-<key>``) gets that key's root routes — so a pod co-hosting a
family answers each per-key Service like its own pod while writes and reads share the
process (R-21 ``reflects``). ``GET /healthz`` and ``GET /__stats`` at the root (any other
Host, e.g. a probe on the pod IP) cover all served servers.

Writes: a write tool honours ``Idempotency-Key`` (header on ``/tools``, ``_meta`` key on
``/mcp``) and every write that runs gets an ``audit_ref`` — in the output when the tool's
contract declares it, always in ``_meta["io.agentos/audit-ref"]`` / ``X-Mock-Audit-Ref``.
Reads, incl. ``check_*`` dry runs, never mutate (``run_call`` in ``__init__.py``).

Errors follow the agentos-mcps contract so ``conformance --strict`` passes on the mock:
unknown tool → JSON-RPC -32602; bad arguments → ``isError`` + ``_meta["io.agentos/error"]``
``invalid_arguments``; no bearer on ``/mcp`` → 401 + ``WWW-Authenticate: Bearer``.

Why both ``/tools/{tool}`` and ``/mcp``: AD-1 scopes the MCP *transport* biên to a
later slice of T-16, so the platform speaks plain HTTP for now — but G-06 requires
the mock to be a real MCP server, and standing it up now means the transport slice
has a genuine peer to talk to instead of a newly-written one. Both paths share
``run_call``, so the two can never answer differently.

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
import contextlib
import json
import logging
import sys

import jsonschema
from mcp import MCPError
from mcp.server import Server, ServerRequestContext
from mcp.server.transport_security import TransportSecuritySettings
from mcp.types import (
    INVALID_PARAMS,
    CallToolRequestParams,
    CallToolResult,
    ListToolsResult,
    PaginatedRequestParams,
    TextContent,
    Tool,
    ToolAnnotations,
)
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import JSONResponse
from starlette.routing import Route

from . import (
    MockFixtureError,
    MockState,
    MockToolError,
    credential_refusal,
    load_fixture,
    run_call,
    server_keys,
    tool_descriptors,
    wire_config,
)
from .contract import CREDENTIAL_ERROR_CODE, GATEWAY_FORBIDDEN_STATUS, gateway_credential_refusal
from .contract import expired_bearer
from .contract import tool_annotations as _wire_annotations
from .contract import tool_meta as _wire_meta
from .multi import checked_keys, parse_servers, route, wire_paths

logger = logging.getLogger("mcp_mock.server")

#: One state per server, so ``--server all`` never mixes two servers' counters.
STATES: dict[str, MockState] = {}
#: Same value as ``services/runtime/tools/mcp_wire.IDEMPOTENCY_META_KEY`` (test-pinned).
IDEMPOTENCY_META_KEY = "io.agentos/idempotency-key"
#: The caller's tenant (platform ``object_key_scope.TENANT_HEADER``; mirrored here — this
#: container does not import the platform). Renders ``{tenant}`` in fixture refs (S2b).
TENANT_HEADER_NAME = "x-agentos-tenant"
#: The platform run a call belongs to (``mcp_client_hub.RUN_HEADER``, D-4): counted per run.
RUN_HEADER_NAME = "x-agentos-run"
#: Where a write's audit reference travels on the MCP wire (and ``X-Mock-Audit-Ref`` on HTTP).
AUDIT_META_KEY = "io.agentos/audit-ref"
#: Same as the agentos-mcps contract (``agentos_mcp_sdk.contract.ERROR_META_KEY``).
ERROR_META_KEY = "io.agentos/error"


def state_of(server_key: str) -> MockState:
    return STATES.setdefault(server_key, MockState(server_key))


def _problem(status: int, detail: str, *, code: str) -> JSONResponse:
    """A machine-readable error. ``code`` is the stable field a test asserts on;
    ``detail`` is for a human reading the pod log."""
    headers = {"WWW-Authenticate": 'Bearer realm="mcp"'} if status == 401 else None
    return JSONResponse({"error": code, "detail": detail}, status_code=status, headers=headers)


def _require_bearer(request: Request) -> str | None:
    """The presented bearer token, or ``None``.

    Deliberately NOT verified — this is a mock. Its only job is to make the
    platform's user-token passthrough observable: ``/tools/*`` refuses a call with
    no ``Authorization`` header, so a regression that silently dropped the user's
    identity (and fell back to a service identity) fails the golden run instead of
    passing it. Whether each real system accepts that token stays an open swap item.
    """
    header = request.headers.get("authorization") or ""
    scheme, _, token = header.partition(" ")
    if scheme.lower() != "bearer" or not token.strip():
        return None
    return token.strip()


def _tool_error(code: str, message: str) -> CallToolResult:
    return CallToolResult(content=[TextContent(type="text", text=message)], is_error=True,
                          _meta={ERROR_META_KEY: {"code": code, "retryable": False}})


def _build_routes(server_key: str) -> list[Route]:
    """The plain-HTTP routes, closed over the server they serve."""

    async def healthz(_request: Request) -> JSONResponse:
        return JSONResponse({"status": "ok", "server": server_key})

    async def call_tool_http(request: Request) -> JSONResponse:
        tool_name = request.path_params["tool"]
        token = _require_bearer(request)
        if token is None:
            return _problem(
                401, "missing or malformed Authorization: Bearer <token>",
                code="unauthenticated")
        if expired_bearer(token):  # like a real gateway: an expired JWT is refused
            return _problem(401, "bearer token expired", code="token_expired")
        refusal = credential_refusal(server_key, request.headers)
        if refusal:
            return _problem(401, refusal, code=CREDENTIAL_ERROR_CODE)
        try:
            payload = await request.json()
        except (ValueError, json.JSONDecodeError):
            return _problem(400, "body must be a JSON object", code="bad_json")
        if not isinstance(payload, dict):
            return _problem(400, "body must be a JSON object", code="bad_json")
        try:
            outcome = run_call(state_of(server_key), server_key, tool_name, payload,
                               idempotency_key=request.headers.get("idempotency-key"),
                               tenant=request.headers.get(TENANT_HEADER_NAME),
                               run_id=request.headers.get(RUN_HEADER_NAME))
        except MockFixtureError as exc:
            return _problem(404, str(exc), code="unknown_tool")
        except jsonschema.ValidationError as exc:
            return _problem(422, exc.message, code="schema_violation")
        except MockToolError as exc:  # legacy wire: an upstream refusal is a 502
            return _problem(502, exc.text, code="upstream_error")
        headers = {"X-Mock-Replayed": "1"} if outcome.replayed else {}
        if outcome.audit_ref:
            headers["X-Mock-Audit-Ref"] = outcome.audit_ref
        return JSONResponse(outcome.output, headers=headers)

    async def stats(_request: Request) -> JSONResponse:
        return JSONResponse({"server": server_key, **state_of(server_key).stats()})

    async def set_fixture(request: Request) -> JSONResponse:
        try:
            payload = await request.json()
        except (ValueError, json.JSONDecodeError):
            return _problem(400, "body must be a JSON object", code="bad_json")
        if not isinstance(payload, dict) or not payload:
            return _problem(
                400, 'expected {"<server>.<tool>": "<mode>"}', code="bad_request")
        state = state_of(server_key)
        try:
            for qualified, mode in payload.items():
                state.set_mode(str(qualified), str(mode))
        except MockFixtureError as exc:
            # Fail LOUD on an unknown mode: silently keeping the happy-path
            # fixture would make a negative-branch assertion pass vacuously.
            return _problem(422, str(exc), code="unknown_fixture_mode")
        return JSONResponse({"ok": True, "modes": state.stats()["modes"]})

    async def seed_records(request: Request) -> JSONResponse:
        try:
            payload = await request.json()
        except (ValueError, json.JSONDecodeError):
            return _problem(400, "body must be a JSON object", code="bad_json")
        try:
            count = state_of(server_key).seed_records((payload or {}).get("records")
                                                      if isinstance(payload, dict) else None)
        except MockFixtureError as exc:
            return _problem(422, str(exc), code="bad_records")
        return JSONResponse({"ok": True, "records": count})

    async def reset(_request: Request) -> JSONResponse:
        state_of(server_key).reset()
        return JSONResponse({"ok": True})

    return [
        Route("/healthz", healthz, methods=["GET"]),
        Route("/tools/{tool}", call_tool_http, methods=["POST"]),
        Route("/__stats", stats, methods=["GET"]),
        Route("/__fixture", set_fixture, methods=["POST"]),
        Route("/__reset", reset, methods=["POST"]),
        Route("/__records", seed_records, methods=["POST"]),
    ]


def tool_annotations(server_key: str) -> dict[str, ToolAnnotations]:
    """MCP ``ToolAnnotations`` per tool, every hint explicit, derived from the fixture's
    ``effects`` + ``idempotency`` by the SAME rule as the agentos-mcps SDK
    (``contract.tool_annotations``). This lets the catalog refresh (mcp-enablement R-2)
    label a tool from what the server says; the label stays admin-overridable.

    A server whose fixture ``wire`` publishes no annotations (aegis) gets none."""
    if not wire_config(server_key)["annotations"]:
        return {}
    out: dict[str, ToolAnnotations] = {}
    for tool in load_fixture(server_key)["tools"]:
        ann = _wire_annotations(tool)
        out[tool["name"]] = ToolAnnotations(
            read_only_hint=ann["readOnlyHint"], destructive_hint=ann["destructiveHint"],
            idempotent_hint=ann["idempotentHint"], open_world_hint=ann["openWorldHint"])
    return out


def require_bearer_on_mcp(app, server_key: str, path_prefix: str = "/mcp"):
    """ASGI wrapper: ``/mcp`` refuses a request without ``Authorization: Bearer``.

    Same contract as ``/tools/*`` (``_require_bearer``): the mock never VERIFIES the
    token's signature — it refuses one whose unverified ``exp`` has passed (401, like a real
    gateway, ``contract.expired_bearer``) — it only makes the gateway's
    ``backendAuth.passthrough`` observable — a
    gateway that stripped the caller's JWT (agentgateway's default after jwtAuth)
    would get a 401 here and fail the proof instead of passing it silently.

    An aegis-wrapped server (fixture ``wire`` without annotations) that declares
    ``credential_headers`` also refuses a request without its PAT header with HTTP 403,
    on every ``/mcp`` request including ``tools/list``, as aegis does
    (``contract.gateway_credential_refusal``). Other servers are unchanged.
    """

    async def wrapped(scope, receive, send):
        if scope.get("type") == "http" and scope.get("path", "").startswith(path_prefix):
            headers = {k.decode("latin-1").lower(): v.decode("latin-1")
                       for k, v in scope.get("headers") or []}
            scheme, _, token = headers.get("authorization", "").partition(" ")
            if scheme.lower() != "bearer" or not token.strip():
                response = _problem(
                    401, "missing or malformed Authorization: Bearer <token>",
                    code="unauthenticated")
                await response(scope, receive, send)
                return
            if expired_bearer(token.strip()):  # every server, before the PAT check
                await _problem(401, "bearer token expired", code="token_expired")(
                    scope, receive, send)
                return
            refusal = gateway_credential_refusal(load_fixture(server_key), headers)
            if refusal:
                await JSONResponse(refusal, status_code=GATEWAY_FORBIDDEN_STATUS)(
                    scope, receive, send)
                return
        await app(scope, receive, send)

    return wrapped


def build_app(server_key: str) -> Starlette:
    """One server's Starlette ASGI app: the SDK's streamable-HTTP MCP app at ``/mcp``
    (the fixture's ``wire.mcp_path``)
    plus the plain-HTTP routes mounted alongside it (NOT bearer-wrapped; see ``serve``)."""
    wire = wire_config(server_key)
    descriptors = tool_descriptors(server_key)
    annotations = tool_annotations(server_key)
    metas = ({t["name"]: _wire_meta(t) for t in load_fixture(server_key)["tools"]}
             if wire["annotations"] else {})
    known = {d["name"] for d in descriptors}

    async def handle_list_tools(
        _ctx: ServerRequestContext, _params: PaginatedRequestParams | None,
    ) -> ListToolsResult:
        # ``Tool(**d)`` over the SAME dicts the contract test deep-equals, so what
        # MCP publishes and what the registry stores cannot drift.
        # (``outputSchema`` is already absent from the descriptors when wire says so.)
        return ListToolsResult(tools=[
            Tool(**d, annotations=annotations.get(d["name"]), meta=metas.get(d["name"]))
            for d in descriptors])

    async def handle_call_tool(
        _ctx: ServerRequestContext, params: CallToolRequestParams,
    ) -> CallToolResult:
        if params.name not in known:
            raise MCPError(INVALID_PARAMS, f"Unknown tool: {params.name}")
        # skill_owner_secret: the owner's credential header must have come THROUGH the
        # gateway (fail-closed — no request object ⇒ no header ⇒ refused, never counted).
        request = getattr(_ctx, "request", None)
        refusal = credential_refusal(server_key, getattr(request, "headers", None))
        if refusal:
            return _tool_error(CREDENTIAL_ERROR_CODE, refusal)
        try:
            # The gateway path carries the key in ``_meta`` (no HTTP header reaches
            # the target): ``mcp_wire.IDEMPOTENCY_META_KEY``, pinned by the contract test.
            outcome = run_call(
                state_of(server_key), server_key, params.name, dict(params.arguments or {}),
                idempotency_key=(params.meta or {}).get(IDEMPOTENCY_META_KEY),
                tenant=(getattr(request, "headers", None) or {}).get(TENANT_HEADER_NAME),
                run_id=(getattr(request, "headers", None) or {}).get(RUN_HEADER_NAME))
        except jsonschema.ValidationError as exc:
            return _tool_error("invalid_arguments", f"Tham số không hợp lệ: {exc.message}")
        except MockToolError as exc:  # the upstream's own refusal text (+ a declared code)
            if exc.code:  # the SDK tool-error shape: the hub records this code (#2352)
                return _tool_error(exc.code, exc.text)
            return CallToolResult(content=[TextContent(type="text", text=exc.text)],
                                  is_error=True)
        except MockFixtureError as exc:
            logger.error("fixture error %s.%s: %s", server_key, params.name, exc)
            return _tool_error("internal", "Lỗi nội bộ của máy chủ mock.")
        result = CallToolResult(
            content=[TextContent(
                type="text", text=json.dumps(outcome.output, ensure_ascii=False))],
            is_error=False,
            _meta={AUDIT_META_KEY: outcome.audit_ref} if outcome.audit_ref else None,
        )
        # ``structuredContent`` only where the wire publishes it (aegis answers text JSON)
        if wire["structured_content"]:
            result.structured_content = outcome.output
        return result

    server = Server(
        f"agentos-mock-{server_key}",
        on_list_tools=handle_list_tools,
        on_call_tool=handle_call_tool,
    )
    return server.streamable_http_app(
        streamable_http_path=wire["mcp_path"],
        json_response=True,
        stateless_http=True,
        custom_starlette_routes=_build_routes(server_key),
        # Cluster-internal mock reached by its Service DNS name, so the SDK's
        # DNS-rebinding Host/Origin check has no fixed hostname to pin and would
        # only produce confusing 421s. Safe ONLY because this never has an
        # Ingress (see the module docstring + infra/eks/mcp-mocks.yaml).
        transport_security=TransportSecuritySettings(
            enable_dns_rebinding_protection=False),
    )


def build_all_app(keys: tuple[str, ...] | None = None):
    """``--server all`` (``keys=None``) / ``--server a,b,c``: those fixtures in ONE process.

    Each server keeps its own SDK app (own ``tools/list``) and its own ``MockState``; the
    R-21 write ledger is the process's, so a read on one key reflects a write on another.
    A small dispatcher picks the key (``multi.route``: own wire path, ``/<key>`` prefix,
    dialled Service) and hands its app the path single-server mode would receive
    (``/mcp/<key>`` unchanged; ``/<key>/__stats`` → ``/__stats``), so the bearer wrapper
    applies unchanged. The sub-apps' lifespans (the SDK session manager's task group,
    required even when stateless) all run inside the root app's lifespan.
    """
    keys = server_keys() if keys is None else checked_keys(keys)
    paths = wire_paths(keys)
    apps = {key: build_app(key) for key in keys}
    wrapped = {key: require_bearer_on_mcp(app, key) for key, app in apps.items()}

    @contextlib.asynccontextmanager
    async def lifespan(_root):
        async with contextlib.AsyncExitStack() as stack:
            for app in apps.values():
                await stack.enter_async_context(app.router.lifespan_context(app))
            yield

    async def healthz(_request: Request) -> JSONResponse:
        return JSONResponse({"status": "ok", "servers": list(keys)})

    async def stats(_request: Request) -> JSONResponse:
        return JSONResponse({key: state_of(key).stats() for key in keys})

    root = Starlette(routes=[Route("/healthz", healthz, methods=["GET"]),
                             Route("/__stats", stats, methods=["GET"])],
                     lifespan=lifespan)

    async def dispatch(scope, receive, send):
        if scope.get("type") in ("http", "websocket"):
            host = next((v.decode("latin-1") for k, v in scope.get("headers") or []
                         if k.lower() == b"host"), None)
            hit = route(scope.get("path", ""), host, wrapped, paths)
            if hit is not None:
                key, sub_path = hit
                sub = dict(scope, path=sub_path, raw_path=sub_path.encode("latin-1"))
                await wrapped[key](sub, receive, send)
                return
        await root(scope, receive, send)

    return dispatch


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="AgentOS mock MCP server")
    # CLI rather than env on purpose: an explicit `args:` in the manifest is
    # easier to read than an env var, and it keeps this file clear of the
    # os.environ reads the code-health guardrail blocks outside config modules.
    parser.add_argument("--server", help="fixture key to serve (e.g. inside, ssc), 'all', or "
                        "a comma-separated list served by one process (e.g. jira,jira-admin)")
    parser.add_argument("--host", default="0.0.0.0")  # noqa: S104 - in-cluster mock
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--selftest", action="store_true",
                        help="validate every fixture against the SDK, then exit")
    args = parser.parse_args(argv)

    logging.basicConfig(level=logging.INFO,
                        format="%(asctime)s | %(name)s | %(levelname)s | %(message)s")
    if args.selftest:
        from .selftest import selftest

        return selftest()
    if not args.server:
        parser.error("--server is required (all, a,b,c, or one of: "
                     + ", ".join(server_keys()) + ")")
    try:
        keys = parse_servers(args.server)
    except MockFixtureError as exc:
        parser.error(str(exc))

    import uvicorn

    app = (require_bearer_on_mcp(build_app(args.server), args.server) if keys is None
           else build_all_app(keys))
    logger.info("mock MCP server %r listening on %s:%d", args.server, args.host, args.port)
    uvicorn.run(app, host=args.host, port=args.port, log_level="info")
    return 0


if __name__ == "__main__":
    sys.exit(main())
