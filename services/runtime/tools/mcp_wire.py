"""MCP wire client — raw JSON-RPC over streamable HTTP, MCP **2026-07-28** (stateless).

Spec mcp-enablement R-3, S0 spike §2. This is the **Tool** component's only MCP
transport: AgentOS speaks to ONE endpoint (the agentgateway federated backend,
``config_integrations.get_mcp_gateway_url``) and every byte goes through
:func:`services.runtime.tools.http_gateway.fetch` — the shared outbound door
(SSRF pin + re-pin, byte cap, redirect refusal). No ``mcp`` SDK here: it cannot be
installed next to our pins (TD-0042) and would bring a second HTTP stack
(``httpx2``) beside ``http_gateway`` (rules §13.1.3).

WHAT 2026-07-28 REQUIRES (streamable-HTTP transport, read 2026-10-21)
=====================================================================
* No ``initialize`` and no ``Mcp-Session-Id`` — every POST stands alone.
* Headers on every POST: ``Content-Type: application/json``,
  ``Accept: application/json, text/event-stream``, ``MCP-Protocol-Version`` (equal
  to ``params._meta`` below), ``Mcp-Method: <method>``, ``Mcp-Name: <params.name>``
  for ``tools/call``, and ``Authorization: Bearer <the caller's JWT>`` (BYOT — the
  gateway validates it, applies per-tool CEL RBAC, and passes it through).
* ``params._meta`` carries ``io.modelcontextprotocol/protocolVersion``,
  ``…/clientCapabilities`` and ``…/clientInfo``.
* The answer is EITHER ``application/json`` OR ``text/event-stream``; both are
  handled (:func:`parse_rpc_body`). A broken stream is re-issued, not resumed.

Not implemented (fail-LOUD instead): the ≤2025-11-25 handshake fallback. The
gateway targets 2026-07-28 and translates down to older peers itself; if it ever
answers ``UnsupportedProtocolVersion`` (-32022) this raises ``reason="http"`` with
the code in the message rather than guessing a second protocol.

RETRY. Only failures that cannot have reached the upstream system twice are
retried, with exponential backoff + full jitter: transport faults and 502/503/504
— and only when the caller says the request is repeatable (``tools/list``, a read
tool). A write is NEVER retried here: its exactly-once guarantee is the
``tool_invocations`` ledger in ``activities/mcp_call``, which owns the run/step key.
"""
from __future__ import annotations

import asyncio
import json
import os
import random
import ssl
import time
from typing import Any
from urllib.parse import urlparse

from prometheus_client import Counter, Histogram

from .mcp_client_hub import MCP_RESPONSE_MAX_BYTES, McpCallError, _map_fetch_error
from .mcp_gateway_deny import (  # GATEWAY_*: ``McpCallError.code`` of a 401/403, re-exported
    GATEWAY_FORBIDDEN, GATEWAY_UNAUTHENTICATED, gateway_refusal)  # noqa: F401

#: The protocol revision this client speaks (stateless).
PROTOCOL_VERSION = "2026-07-28"
CLIENT_INFO = {"name": "agentos-mcp-hub", "version": "1"}

#: Bounded retry: at most this many EXTRA attempts for a repeatable request.
MAX_RETRIES = 2
_BACKOFF_BASE_S = 0.25
_BACKOFF_CAP_S = 2.0
_RETRYABLE_STATUS = frozenset({502, 503, 504})

#: ``tools/list`` page bound: a looping cursor must not spin forever.
MAX_LIST_PAGES = 50

GATEWAY_SECONDS = Histogram(
    "agentos_mcp_gateway_seconds",
    "Latency of one JSON-RPC request to the MCP gateway",
    ["method"],
    buckets=[0.05, 0.1, 0.25, 0.5, 1, 2, 5, 10, 30],
)
GATEWAY_REQUESTS = Counter(
    "agentos_mcp_gateway_requests_total",
    "JSON-RPC requests to the MCP gateway by outcome",
    ["method", "outcome"],
)


#: A write's idempotency key on the MCP wire (the gateway path has no HTTP header to
#: carry it; ``params._meta`` reaches the target unchanged). Contract rule 7a in
#: ``docs/conventions/tool-mcp-protocol.md``; the mock honours it like the header.
IDEMPOTENCY_META_KEY = "io.agentos/idempotency-key"


def _meta() -> dict[str, Any]:
    return {
        "io.modelcontextprotocol/protocolVersion": PROTOCOL_VERSION,
        "io.modelcontextprotocol/clientCapabilities": {},
        "io.modelcontextprotocol/clientInfo": dict(CLIENT_INFO),
    }


def build_request(method: str, params: dict[str, Any], *, request_id: int,
                  token: str, extra_headers: dict[str, str] | None = None, anonymous_ok: bool = False,
                  ) -> tuple[dict[str, Any], dict[str, str]]:
    """The JSON-RPC body + headers for one stateless request (pure — unit-tested)."""
    if not token and not anonymous_ok:
        # jwtAuth ``strict``: an anonymous call only earns a 401, so refuse before dialling;
        # ``anonymous_ok``: the caller wants that 401 from the gateway itself (#2244).
        raise McpCallError("Thiếu thông tin đăng nhập để gọi cổng MCP.", reason="auth")
    body = {"jsonrpc": "2.0", "id": request_id, "method": method,
            "params": {**params, "_meta": {**_meta(), **(params.get("_meta") or {})}}}
    headers = {
        # skill_owner_secret credential header(s), allow-listed by the hub
        # (mcp_credentials_resolve.RESERVED_HEADERS); the protocol keys below win.
        **(extra_headers or {}),
        "Content-Type": "application/json",
        "Accept": "application/json, text/event-stream",
        "MCP-Protocol-Version": PROTOCOL_VERSION,
        "Mcp-Method": method,
        **({"Authorization": f"Bearer {token}"} if token else {}),
    }
    name = params.get("name")
    if name is not None:
        if not str(name).isascii():
            # The base64 sentinel form for non-ASCII names is not implemented;
            # catalog names are ASCII by construction, so refuse instead of guessing.
            raise McpCallError(f"Tên công cụ không phải ASCII: {name!r}", reason="policy")
        headers["Mcp-Name"] = str(name)
    return body, headers


def _sse_messages(text: str) -> list[Any]:
    """JSON payloads of every SSE event (``data:`` lines joined per event)."""
    out: list[Any] = []
    for block in text.replace("\r\n", "\n").split("\n\n"):
        data = [line[5:].lstrip(" ") for line in block.split("\n") if line.startswith("data:")]
        if not data:
            continue
        try:
            out.append(json.loads("\n".join(data)))
        except ValueError as exc:
            raise McpCallError("Cổng MCP trả về sự kiện SSE không phải JSON.",
                               reason="schema") from exc
    return out


def parse_rpc_body(body: bytes, content_type: str | None, *, request_id: int) -> dict[str, Any]:
    """The JSON-RPC response for ``request_id`` from a JSON or SSE body.

    Returns the ``result`` object. A JSON-RPC ``error`` raises ``reason="http"``
    carrying the code; a missing/garbled response raises ``reason="schema"`` —
    never an empty result standing in for "nothing came back"."""
    ctype = (content_type or "").split(";")[0].strip().lower()
    try:
        text = body.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise McpCallError("Cổng MCP trả về dữ liệu không phải UTF-8.", reason="schema") from exc
    if ctype == "text/event-stream":
        messages = _sse_messages(text)
    else:
        try:
            parsed = json.loads(text)
        except ValueError as exc:
            raise McpCallError("Cổng MCP trả về dữ liệu không phải JSON.",
                               reason="schema") from exc
        messages = parsed if isinstance(parsed, list) else [parsed]
    for msg in messages:
        if not isinstance(msg, dict) or msg.get("id") != request_id:
            continue  # notifications / other ids on the same stream
        if "error" in msg:
            err = msg.get("error") or {}
            invalid = err.get("code") == -32602  # invalid params ⇒ final (R-7)
            raise McpCallError(
                f"Cổng MCP từ chối yêu cầu (mã {err.get('code')}): {err.get('message', '')}",
                reason="schema" if invalid else "http",
                code="invalid_arguments" if invalid else "")
        result = msg.get("result")
        if not isinstance(result, dict):
            break
        return result
    raise McpCallError("Cổng MCP không trả lời yêu cầu.", reason="schema")


def _is_transport_fault(exc: McpCallError) -> bool:
    """True when the request never got an HTTP answer (connect/read/timeout) — the
    only failure class that is safe to repeat. An oversize body or a refused
    redirect DID get an answer and is not retried."""
    import httpx

    root = getattr(exc.__cause__, "__cause__", None)
    return isinstance(root, httpx.TransportError)


def _backoff(attempt: int) -> float:
    """Full-jitter exponential backoff (AWS architecture blog form)."""
    return random.uniform(0, min(_BACKOFF_CAP_S, _BACKOFF_BASE_S * (2 ** attempt)))  # noqa: S311


def tls_verify() -> ssl.SSLContext | bool:
    """httpx ``verify`` for the MCP wire (spec mcp-aegis-inside R-10).

    ``AGENTOS_MCP_CA_BUNDLE`` set ⇒ an ``SSLContext`` trusting httpx's default roots
    (certifi) PLUS that PEM bundle — the internal CA is ADDED, it does not replace the
    public roots another MCP endpoint may rely on (an ``SSLContext`` rather than a path
    string: httpx is deprecating ``verify=<str>``); unset ⇒ ``True`` (httpx default).
    Never ``False``. A configured path that does not exist is a deploy error and fails
    loud before any network call."""
    import certifi

    from services.api.config_integrations import get_mcp_ca_bundle

    path = get_mcp_ca_bundle()
    if not path:
        return True
    if not os.path.isfile(path):
        raise McpCallError(
            f"Không tìm thấy tệp CA cho kết nối MCP (AGENTOS_MCP_CA_BUNDLE={path!r}).",
            reason="policy")
    try:
        ctx = ssl.create_default_context(cafile=certifi.where())
        ctx.load_verify_locations(cafile=path)
        return ctx
    except (OSError, ssl.SSLError) as exc:
        raise McpCallError(
            f"Tệp CA cho kết nối MCP không đọc được ({path!r}): {exc}",
            reason="policy") from exc


async def _post_once(endpoint: str, body: dict, headers: dict, *, timeout_s: float):
    import httpx

    from ..activities.api_fetch import ApiFetchError
    from .http_gateway import HttpFetchPolicy, fetch

    host = urlparse(endpoint).hostname
    if not host:
        raise McpCallError(f"Địa chỉ cổng MCP không hợp lệ: {endpoint!r}", reason="policy")
    policy = HttpFetchPolicy(redirect="reject", allowed_hosts=frozenset({host}),
                             trusted_hosts=frozenset({host}))
    verify = tls_verify()
    try:
        async with httpx.AsyncClient(timeout=timeout_s, follow_redirects=False,
                                     verify=verify) as client:
            return await fetch(client, "POST", endpoint, cap=MCP_RESPONSE_MAX_BYTES,
                               policy=policy, headers=headers, json_body=body)
    except ApiFetchError as exc:
        raise _map_fetch_error(exc) from exc


async def rpc(endpoint: str, method: str, params: dict[str, Any], *, token: str,
              timeout_s: float, repeatable: bool, anonymous_ok: bool = False,
              extra_headers: dict[str, str] | None = None) -> dict[str, Any]:
    """One JSON-RPC request through the shared door; returns ``result``.

    401/403 from the gateway ⇒ ``reason="auth"``, never a fall back to another identity;
    ``code`` keeps them apart (review P1-1): 401 :data:`GATEWAY_UNAUTHENTICATED` = the
    caller's BEARER was refused (expired/invalid session — resolvable by logging in),
    403 :data:`GATEWAY_FORBIDDEN` = refused for this caller. Other HTTP errors ⇒ ``"http"``."""
    request_id = random.randint(1, 2**31 - 1)  # noqa: S311 - correlation id, not a secret
    body, headers = build_request(method, params, request_id=request_id, token=token,
                                  extra_headers=extra_headers, anonymous_ok=anonymous_ok)
    attempts = 1 + (MAX_RETRIES if repeatable else 0)
    started = time.monotonic()
    outcome = "error"
    try:
        for attempt in range(attempts):
            last = attempt == attempts - 1
            try:
                result = await _post_once(endpoint, body, headers, timeout_s=timeout_s)
            except McpCallError as exc:
                if _is_transport_fault(exc) and not last:
                    await asyncio.sleep(_backoff(attempt))
                    continue
                raise
            status = result.status_code
            if status in (401, 403):
                outcome = "auth"  # the gateway's stated reason rides along (#1806)
                raise gateway_refusal(result, secrets=(token,))
            if status in _RETRYABLE_STATUS and not last:
                await asyncio.sleep(_backoff(attempt))
                continue
            if status >= 400:
                raise gateway_refusal(result, secrets=(token,))
            parsed = parse_rpc_body(result.body, result.content_type, request_id=request_id)
            outcome = "ok"
            return parsed
        raise McpCallError("Cổng MCP không phản hồi sau khi thử lại.", reason="http")
    finally:
        GATEWAY_REQUESTS.labels(method, outcome).inc()
        GATEWAY_SECONDS.labels(method).observe(time.monotonic() - started)


async def list_tools(endpoint: str, *, token: str, timeout_s: float) -> list[dict[str, Any]]:
    """Every tool the gateway shows THIS caller (CEL RBAC already filtered it),
    following ``nextCursor`` up to :data:`MAX_LIST_PAGES`."""
    tools: list[dict[str, Any]] = []
    cursor: str | None = None
    for _ in range(MAX_LIST_PAGES):
        params: dict[str, Any] = {"cursor": cursor} if cursor else {}
        result = await rpc(endpoint, "tools/list", params, token=token,
                           timeout_s=timeout_s, repeatable=True)
        page = result.get("tools")
        if not isinstance(page, list):
            raise McpCallError("tools/list không có danh sách 'tools'.", reason="schema")
        tools.extend(t for t in page if isinstance(t, dict))
        cursor = result.get("nextCursor")
        if not cursor:
            return tools
    raise McpCallError(f"tools/list vượt {MAX_LIST_PAGES} trang.", reason="schema")



#: ``_meta`` key of a contract-shaped tool error (``{code, retryable}``) — the SAME key
#: as the connector SDK's ``contract.ERROR_META_KEY`` (spec mcp-enablement R-9).
ERROR_META_KEY = "io.agentos/error"

#: The SDK's 10 stable tool-error codes (``contract.ERROR_CODES``) → our bounded
#: :data:`~.mcp_client_hub.CALL_REASONS`. ``upstream_unauthorized`` is ``auth`` so the
#: activity parks for re-login like a gateway 401; an unknown/absent code stays
#: ``http`` (the pre-contract behaviour) rather than guessing. TD-0647.
TOOL_ERROR_REASONS: dict[str, str] = {
    "invalid_arguments": "schema",
    "not_found": "http",
    "conflict": "http",
    "upstream_unauthorized": "auth",
    "upstream_forbidden": "not_permitted",
    "upstream_rate_limited": "http",
    "upstream_unavailable": "http",
    "upstream_timeout": "timeout",
    "upstream_bad_response": "schema",
    "internal": "http",
}


def _tool_error_meta(result: dict[str, Any]) -> tuple[str, bool, str]:
    """``(reason, retryable, code)`` from ``_meta[ERROR_META_KEY]``. ``retryable`` is
    honoured only when it is literally ``true`` — a missing or garbled verdict never
    retries. ``code`` is the contract code itself (``""`` when absent): a WRITE answered
    ``conflict`` means "outcome unknown" to the external zone (T-10)."""
    meta = result.get("_meta")
    err = meta.get(ERROR_META_KEY) if isinstance(meta, dict) else None
    if not isinstance(err, dict):
        return "http", False, ""
    code = str(err.get("code") or "")
    return TOOL_ERROR_REASONS.get(code, "http"), err.get("retryable") is True, code


#: Platform contract key (a tool's stored ``output_schema``) of a tool that answers a
#: NAME → VALUE map (Jira's project roles, ``{"Developers": ".../role/10001"}``): the hub
#: reads it as rows ``{"items": [{"key": <name>, "value": <value>}, …]}`` so a table step
#: can pick one entry by name (spec mcp-aegis-jira-confluence R-4). Data, never a tool name.
ENTRIES_KEY = "x-agentos-entries"


def hub_view(parsed: Any) -> dict[str, Any] | None:
    """The object the hub works on: an object as-is, an ARRAY as ``{"items": [...]}``
    (spec mcp-aegis-inside R-5 — Higress returns list endpoints as a bare array), anything
    else ``None``. The ONE rule :func:`tool_output`, the contract trial and the offline
    golden engine share, so they can never read an answer differently."""
    if isinstance(parsed, dict):
        return parsed
    if isinstance(parsed, list):
        return {"items": parsed}
    return None


def accepts_empty(schema: dict | None) -> bool:
    """Does the stored output contract accept an empty object (no schema = accepts)?"""
    if not schema:
        return True
    import jsonschema

    try:
        return jsonschema.validators.validator_for(schema)(schema).is_valid({})
    except jsonschema.SchemaError:
        return False


def contract_view(output: dict[str, Any], schema: dict | None) -> dict[str, Any]:
    """``output`` as the platform contract (``schema``) declares it: a contract carrying
    :data:`ENTRIES_KEY` reads a flat name → scalar map as ``{"items": [{key, value}]}`` (map
    order kept); a declared presence field is set (``mcp_aegis_result.presence_view``). Any
    other shape is returned unchanged — the schema check then fails loud."""
    from .mcp_aegis_result import presence_view

    if not (isinstance(schema, dict) and schema.get(ENTRIES_KEY) is True):
        return presence_view(output, schema)
    if "items" in output or not all(isinstance(v, (str, int, float)) and not isinstance(v, bool)
                                    for v in output.values()):
        return presence_view(output, schema)
    return presence_view({"items": [{"key": str(k), "value": v} for k, v in output.items()]},
                         schema)


def tool_output(result: dict[str, Any], *, qualified: str, empty_ok: bool = False,
                tool_error: Any = None) -> dict[str, Any]:
    """The tool's JSON object from a ``tools/call`` result.

    ``isError: true`` (a tool failure, or a gateway rate-limit denial, both HTTP 200)
    raises with the tool's own text, the reason mapped from the contract's
    ``_meta["io.agentos/error"].code`` and its ``retryable`` verdict carried on the
    error (:func:`_tool_error_meta`). Otherwise prefer ``structuredContent``; fall back
    to the first text block that parses as JSON (:func:`hub_view`) so ``output_schema``
    always sees an object. ``empty_ok`` (the hub sets it only for a WRITE whose contract
    accepts ``{}``): a success with NO content at all — the upstream answered 204 and the
    gateway passed an empty text through — is ``{}``; non-empty text that is not JSON
    still fails loud, and a read never gets this leniency. ``tool_error`` (the transport's
    own reading of an ``isError`` result, ``mcp_aegis_result.tool_error_hook``) may answer
    it (a declared "not found") or raise its own reason; ``None`` ⇒ the generic error."""
    texts = [c.get("text", "") for c in (result.get("content") or [])
             if isinstance(c, dict) and c.get("type") == "text"]
    if result.get("isError"):
        answered = tool_error(result) if tool_error is not None else None
        if answered is not None:
            return answered
        detail = (texts[0] if texts else "")[:300]
        reason, retryable, code = _tool_error_meta(result)
        raise McpCallError(f"{qualified} báo lỗi: {detail}", reason=reason,
                           retryable=retryable, code=code)
    structured = result.get("structuredContent")
    if isinstance(structured, dict):
        return structured
    for text in texts:
        try:
            parsed = json.loads(text)
        except ValueError:
            continue
        view = hub_view(parsed)
        if view is not None:
            return view
    if empty_ok:
        # A WRITE whose contract accepts {} (``accepts_empty``) succeeding with no JSON object.
        # Jira's PUT /issue & POST .../transitions reply 204 No Content and aegis cannot
        # template an empty body into JSON (Higress gjson_template rejects a non-JSON input),
        # so the write arrives empty or as non-JSON text: "wrote, no body" ⇒ {} (§0; a read
        # never sets empty_ok, so a read answering non-JSON still fails loud below).
        return {}
    raise McpCallError(f"{qualified} không trả về một đối tượng JSON.", reason="schema")


async def call_tool(endpoint: str, gateway_name: str, arguments: dict[str, Any], *,
                    token: str, timeout_s: float, repeatable: bool,
                    idempotency_key: str | None = None, anonymous_ok: bool = False,
                    extra_headers: dict[str, str] | None = None,
                    empty_ok: bool = False, tool_error: Any = None) -> dict[str, Any]:
    """``tools/call`` for the gateway-qualified name (``<target>_<tool>``). A write's
    ``idempotency_key`` travels as ``params._meta[IDEMPOTENCY_META_KEY]``; ``empty_ok`` /
    ``tool_error`` see :func:`tool_output`."""
    params: dict[str, Any] = {"name": gateway_name, "arguments": arguments}
    if idempotency_key:
        params["_meta"] = {IDEMPOTENCY_META_KEY: idempotency_key}
    result = await rpc(endpoint, "tools/call", params, token=token, timeout_s=timeout_s,
                       repeatable=repeatable, extra_headers=extra_headers,
                       anonymous_ok=anonymous_ok)
    return tool_output(result, qualified=gateway_name, empty_ok=empty_ok,
                       tool_error=tool_error)


def gateway_tool_name(server_key: str, tool_name: str) -> str:
    """Catalog ``(server, tool)`` → gateway name (``prefixMode: always``)."""
    return f"{server_key}_{tool_name}"


def split_gateway_name(name: str) -> tuple[str, str] | None:
    """Gateway ``<target>_<tool>`` → ``(server, tool)``; ``None`` when unprefixed.
    Target names cannot contain ``_`` (agentgateway rule), so the FIRST ``_`` splits."""
    server, sep, tool = name.partition("_")
    if not sep or not server or not tool:
        return None
    return server, tool


def error_text(payload: Any, pointer: Any) -> str:
    """The system's own refusal text a schema names with ``x-agentos-error-text`` (a
    JSON pointer, e.g. ``/items/0/mess``), so a rejected write says WHY. Data, not code."""
    if not isinstance(pointer, str) or not pointer.startswith("/"):
        return ""
    node = payload
    for raw in pointer.split("/")[1:]:
        part = raw.replace("~1", "/").replace("~0", "~")  # RFC 6901 escapes
        if isinstance(node, list) and part.isdigit() and int(part) < len(node):
            node = node[int(part)]
        else:
            node = node.get(part) if isinstance(node, dict) else None
    return f" — {node.strip()[:300]}" if isinstance(node, str) and node.strip() else ""


__all__ = [
    "GATEWAY_REQUESTS",
    "GATEWAY_SECONDS",
    "ENTRIES_KEY",
    "ERROR_META_KEY",
    "IDEMPOTENCY_META_KEY",
    "MAX_RETRIES",
    "PROTOCOL_VERSION",
    "build_request",
    "error_text",
    "call_tool",
    "contract_view",
    "gateway_tool_name",
    "hub_view",
    "list_tools",
    "parse_rpc_body",
    "rpc",
    "split_gateway_name",
    "TOOL_ERROR_REASONS",
    "tls_verify",
    "tool_output",
]

