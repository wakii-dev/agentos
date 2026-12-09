"""Build a contract-conformant MCP server from a catalog + handlers.

Same SDK pattern as the platform mock (``tools/mcp_mock/server.py`` in agentos):
``mcp`` 2.3.0 lowlevel ``Server(on_list_tools=…, on_call_tool=…)`` served by
``streamable_http_app(stateless_http=True, json_response=True)`` — MCP 2026-07-28,
no ``initialize``, no ``Mcp-Session-Id``. The SDK lives ONLY in the connector images
(TD-0042 in agentos: it cannot be installed next to the platform's starlette pin, and
``services/`` never imports it).

What every server built here guarantees (the conformance checker verifies it):

* ``/mcp`` refuses a request without ``Authorization: Bearer`` → HTTP 401 +
  ``WWW-Authenticate: Bearer`` (agentgateway passes the user's token through, or an
  RFC 8693-exchanged one; this server never invents an identity). A server whose only
  legitimate caller is a gateway holding a static key (``build_app(bearer_key=…)``,
  :func:`read_bearer_key`) also refuses a bearer that is not THAT key (constant-time).
* ``tools/list`` comes from the catalog file with explicit annotations.
* unknown tool → JSON-RPC ``-32602``; arguments violating ``inputSchema`` → tool error
  ``invalid_arguments`` BEFORE the handler (so before any upstream side effect);
  a result violating ``outputSchema`` → ``upstream_bad_response``; any other handler
  failure → ``internal`` with no detail on the wire (detail in the log only).
* every tool error = ``isError: true`` + one text block + ``_meta["io.agentos/error"]``.
* the reserved ``_agentos_tenant`` argument requires ``tenant_via_args=True`` (mail-worker AD-8).
  When enabled, the SDK validates it and moves it into the context headers before checking
  ``inputSchema``. It must match any tenant header supplied with the request.
* ``GET /healthz`` and ``GET /metrics`` (Prometheus) beside ``/mcp``.
"""
from __future__ import annotations

import hmac
import json
import logging
import time
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass, field
from typing import Any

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
from prometheus_client import CONTENT_TYPE_LATEST, Counter, Histogram, generate_latest
from starlette.requests import Request
from starlette.responses import JSONResponse, Response
from starlette.routing import Route

from .contract import Catalog, CatalogError, ToolFailure, ToolSpec, error_meta
from .refs import TENANT_ARG, TENANT_HEADER, render_tenant, tenant_of

logger = logging.getLogger("agentos_mcp_sdk.server")

TOOL_CALLS = Counter("agentos_mcp_tool_calls_total", "tools/call by outcome",
                     ["server", "tool", "outcome"])
TOOL_SECONDS = Histogram("agentos_mcp_tool_seconds", "tools/call latency", ["server", "tool"],
                         buckets=[0.05, 0.1, 0.25, 0.5, 1, 2, 5, 10, 30])


@dataclass(frozen=True)
class CallContext:
    """What a handler gets besides its arguments. ``token`` is the caller's bearer:
    forward it upstream, never log or store it. ``headers`` are the request headers
    (lower-case names) — a server whose system needs a per-call personal token
    (``skill_owner_secret``: e.g. ``X-Jira-Token`` inserted by the platform client
    hub) reads it here; same rule: never log, store or echo a value."""
    token: str
    tool: ToolSpec
    headers: Mapping[str, str] = field(default_factory=dict)


Handler = Callable[[dict[str, Any], CallContext], Awaitable[dict[str, Any]]]


def bearer_of(headers: Any) -> str | None:
    value = (headers.get("authorization") if headers is not None else None) or ""
    scheme, _, token = value.partition(" ")
    return token.strip() if scheme.lower() == "bearer" and token.strip() else None


def tool_error(code: str, message: str) -> CallToolResult:
    return CallToolResult(content=[TextContent(type="text", text=message)], is_error=True,
                          _meta=error_meta(code))


def _as_tool(spec: ToolSpec) -> Tool:
    ann = spec.annotations()
    return Tool(name=spec.name, description=spec.description, input_schema=spec.input_schema,
                output_schema=spec.output_schema,
                annotations=ToolAnnotations(
                    read_only_hint=ann["readOnlyHint"], destructive_hint=ann["destructiveHint"],
                    idempotent_hint=ann["idempotentHint"], open_world_hint=ann["openWorldHint"]))


class BearerKeyError(RuntimeError):
    """A configured bearer key file is missing or empty (fail closed at start-up)."""


def read_bearer_key(path: str | None) -> str | None:
    """The static key of a gateway → server hop, from a mounted file. ``None`` when no
    file is configured; a configured file that is missing or empty raises — the server
    must not start open."""
    if not path:
        return None
    from pathlib import Path

    try:
        key = Path(path).read_text(encoding="utf-8").strip()
    except OSError as exc:
        raise BearerKeyError(f"bearer key file {path} is not readable") from exc
    if not key:
        raise BearerKeyError(f"bearer key file {path} is empty")
    return key


def require_bearer(app: Any, path_prefix: str = "/mcp", *,
                   expected_key: str | None = None) -> Any:
    """ASGI wrapper: no bearer on ``/mcp`` ⇒ 401 before the SDK sees the request. With
    ``expected_key``, a bearer other than that key is refused the same way (compared in
    constant time); ``/healthz`` and ``/metrics`` stay open."""
    expected = expected_key.encode("utf-8") if expected_key else None

    async def wrapped(scope: dict, receive: Any, send: Any) -> None:
        if scope.get("type") == "http" and scope.get("path", "").startswith(path_prefix):
            headers = {k.decode("latin-1").lower(): v.decode("latin-1")
                       for k, v in scope.get("headers") or []}
            token = bearer_of(headers)
            if token is None or (expected is not None and not hmac.compare_digest(
                    token.encode("utf-8"), expected)):
                resp = JSONResponse(
                    {"jsonrpc": "2.0", "id": None,
                     "error": {"code": -32001, "message": "Thiếu hoặc sai Authorization: Bearer"}},
                    status_code=401, headers={"WWW-Authenticate": 'Bearer realm="mcp"'})
                await resp(scope, receive, send)
                return
        await app(scope, receive, send)

    return wrapped


def build_app(catalog: Catalog, handlers: dict[str, Handler], *, mock: bool = False,
              bearer_key: str | None = None, tenant_via_args: bool = False) -> Any:
    """The ASGI app. ``mock=True`` answers every tool from the catalog's
    ``fixtures`` (no upstream) — what the platform team develops against.
    ``bearer_key``: only that bearer reaches ``/mcp`` (see :func:`require_bearer`).
    ``tenant_via_args`` enables the reserved tenant argument for servers behind Aegis."""
    if not mock:
        missing = sorted(set(catalog.tools) - set(handlers))
        extra = sorted(set(handlers) - set(catalog.tools))
        if missing or extra:
            raise CatalogError(f"handlers do not match the catalog: missing={missing} "
                               f"unknown={extra}")
    tools = [_as_tool(s) for s in catalog.tools.values()]
    server_key = catalog.server_key

    async def on_list_tools(_ctx: ServerRequestContext,
                            _params: PaginatedRequestParams | None) -> ListToolsResult:
        return ListToolsResult(tools=tools)

    async def on_call_tool(ctx: ServerRequestContext,
                           params: CallToolRequestParams) -> CallToolResult:
        spec = catalog.tools.get(params.name)
        if spec is None:
            raise MCPError(INVALID_PARAMS, f"Unknown tool: {params.name}")
        started, outcome = time.monotonic(), "ok"
        try:
            result = await _call(ctx, spec, dict(params.arguments or {}))
            if result.is_error:
                outcome = (result.meta or {}).get("io.agentos/error", {}).get("code", "error")
            return result
        finally:
            TOOL_CALLS.labels(server_key, spec.name, outcome).inc()
            TOOL_SECONDS.labels(server_key, spec.name).observe(time.monotonic() - started)

    async def _call(ctx: ServerRequestContext, spec: ToolSpec,
                    args: dict[str, Any]) -> CallToolResult:
        request = getattr(ctx, "request", None)
        req_headers = getattr(request, "headers", None)
        headers = {k.lower(): v for k, v in (req_headers or {}).items()}
        try:
            if TENANT_ARG in args:
                if not tenant_via_args:
                    return tool_error("invalid_arguments",
                                      "Máy chủ không nhận đơn vị (tenant) qua tham số MCP.")
                tenant = tenant_of({TENANT_HEADER: args.pop(TENANT_ARG)})
                if TENANT_HEADER in headers and headers[TENANT_HEADER] != tenant:
                    return tool_error("invalid_arguments",
                                      "Đơn vị (tenant) trong tham số không khớp với tiêu đề MCP.")
                headers[TENANT_HEADER] = tenant
            jsonschema.validate(args, spec.input_schema)
        except ToolFailure as exc:
            return tool_error(exc.code, exc.message)
        except jsonschema.ValidationError as exc:
            return tool_error("invalid_arguments", f"Tham số không hợp lệ: {exc.message}")
        token = bearer_of(req_headers) or ""
        try:
            if mock:
                output = render_tenant(spec.mock_output(args), headers)
            else:
                output = await handlers[spec.name](args, CallContext(token=token, tool=spec,
                                                                     headers=headers))
        except ToolFailure as exc:
            return tool_error(exc.code, exc.message)
        except Exception:  # noqa: BLE001 - mapped to the contract's `internal`, logged in full
            logger.exception("tool %s.%s raised", server_key, spec.name)
            return tool_error("internal", "Lỗi nội bộ của máy chủ công cụ.")
        try:
            jsonschema.validate(output, spec.output_schema)
        except jsonschema.ValidationError as exc:
            logger.error("tool %s.%s output violates outputSchema: %s",
                         server_key, spec.name, exc.message)
            return tool_error("upstream_bad_response", "Dữ liệu trả về không đúng lược đồ.")
        return CallToolResult(
            content=[TextContent(type="text", text=json.dumps(output, ensure_ascii=False))],
            structured_content=output, is_error=False)

    async def healthz(_request: Request) -> JSONResponse:
        return JSONResponse({"status": "ok", "server": server_key, "mock": mock})

    async def metrics(_request: Request) -> Response:
        return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)

    server = Server(f"agentos-mcp-{server_key}", on_list_tools=on_list_tools,
                    on_call_tool=on_call_tool)
    app = server.streamable_http_app(
        streamable_http_path="/mcp", json_response=True, stateless_http=True,
        custom_starlette_routes=[Route("/healthz", healthz, methods=["GET"]),
                                 Route("/metrics", metrics, methods=["GET"])],
        # Reached only through agentgateway by its Service DNS name (ClusterIP, never an
        # Ingress), so there is no fixed Host to pin; the gateway does authN/authZ.
        transport_security=TransportSecuritySettings(enable_dns_rebinding_protection=False),
    )
    return require_bearer(app, expected_key=bearer_key)


__all__ = ["BearerKeyError", "CallContext", "Handler", "bearer_of", "build_app",
           "read_bearer_key", "require_bearer", "tool_error"]
