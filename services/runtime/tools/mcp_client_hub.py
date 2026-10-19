"""MCP client hub — the one place the platform reaches a company system (T-16).

This is the **Tool** component of the harness (rules.md §0): a capability reached
through a registry, never free-form. Nothing here knows what "leave" is — it
resolves a ``(server_key, tool_name)`` pair against :mod:`mcp_policy`, validates
both directions against the stored JSON Schemas, and performs exactly ONE bounded
HTTP request through :func:`services.runtime.tools.http_gateway.fetch` — the single
outbound door the whole runtime shares (SSRF pinning, byte cap, redirect refusal).

WHY PLAIN HTTP AND NOT THE MCP WIRE PROTOCOL (yet)
==================================================
``docs/_handoff/v3-golden2-leave.md`` AD-1 scopes the MCP *transport* biên
(``POST /mcp`` ``tools/call`` + RFC 9728 discovery) to a later slice of T-16. This
slice speaks the mock's plain ``POST {base_url}/tools/{tool}`` and keeps every
GOVERNANCE property that matters — registry resolution, policy intersection,
schema validation both ways, idempotency ledger, redaction, audit. Swapping the
transport later touches :func:`_post_tool_call` and nothing else; the SDK-built
``/mcp`` app already runs in the mock (``tools/mcp_mock/server.py``) so the next
slice has a real peer to talk to.

Consequence worth stating plainly: ``services/runtime/**`` does NOT import the
``mcp`` SDK. It cannot — ``mcp 2.3.0`` requires ``sse-starlette>=3.0`` →
``starlette>=0.49``, while the API image pins ``starlette<0.39`` for
``fastapi 0.115.2``. The SDK therefore lives only in the mock's own container
(``tools/mcp_mock/requirements.txt``), the same way ``tools/llm_sim`` keeps its
own dependency closure out of the services image.

EGRESS ALLOW-LIST BY CONSTRUCTION
=================================
A workflow step names a ``server_key``, never a URL (§2.8), so ``base_url`` can
only ever be a value an operator wrote into ``mcp_servers``. The host of THAT url
is handed to the gateway as both ``allowed_hosts`` (nothing else may be reached,
including via a redirect) and ``trusted_hosts`` (a private/in-cluster address is
acceptable for this host). Loopback, link-local and cloud-metadata addresses stay
blocked for every caller by ``api_fetch._ip_is_blocked`` — an operator allow-list
is permission to reach a private network, never permission to reach this pod.
"""
from __future__ import annotations

import json
import logging
import time
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import urlparse

from prometheus_client import Counter, Histogram

from .mcp_policy import McpPolicyDenied, McpToolPolicy, resolve_tool_policy

logger = logging.getLogger("agentos.runtime.tools.mcp_client_hub")

#: Response cap. A tool call returns a small JSON object; 4 MB is already two
#: orders of magnitude of headroom and bounds a hostile/looping upstream.
MCP_RESPONSE_MAX_BYTES = 4 * 1024 * 1024
MCP_TIMEOUT_DEFAULT_S = 30

#: Bounded failure categories, set at the raise site so callers classify without
#: substring-matching a message (same contract as ``ApiFetchError.reason``).
CALL_REASONS: tuple[str, ...] = (
    "policy", "schema", "http", "ssrf", "timeout", "auth", "not_permitted",
)

MCP_CALL_SECONDS = Histogram(
    "agentos_mcp_call_seconds",
    "MCP tool call latency",
    ["server", "tool"],
    buckets=[0.05, 0.1, 0.25, 0.5, 1, 2, 5, 10, 30],
)
MCP_CALL_ERRORS = Counter(
    "agentos_mcp_call_errors_total",
    "MCP tool call failures",
    ["server", "tool", "reason"],
)


class McpCallError(Exception):
    """A user-renderable MCP call failure. ``reason`` ∈ :data:`CALL_REASONS`.

    Carries a Vietnamese message because it surfaces as the step's honest error in
    the shift record and in Cowork — never a bare 500.
    """

    def __init__(self, message: str, *, reason: str = "http") -> None:
        self.reason = reason
        super().__init__(message)


@dataclass(frozen=True)
class CallIdentity:
    """WHICH identity a tool call presented. Recorded on every invocation (O-6).

    ``kind='user'`` — the requesting person's own token (BYOT, the default).
    ``kind='service'`` — the platform's service identity, unlocked by ONE live
    ``worker_service_grants`` row; ``sub`` is then the human ACCOUNTABLE for that
    licence, which is the only answer that makes an unattended call attributable.

    ``token`` is a LIVE credential and is excluded from ``repr`` on purpose: this
    object is attached to the returned :class:`McpCallOutcome`, so a dataclass repr
    carrying the bearer is one ``logger.debug("%r", outcome)`` (or one exception that
    formats its arguments) away from writing a usable company-system credential into
    the logs. ``field(repr=False)`` makes that impossible rather than relying on
    every future caller remembering.
    """

    kind: str
    sub: str | None = None
    grant_id: str | None = None
    token: str = field(default="", repr=False)


@dataclass(frozen=True)
class McpCallOutcome:
    """One completed, schema-validated tool call."""

    output: dict[str, Any]
    status_code: int
    latency_ms: int
    policy: McpToolPolicy
    #: The identity the call was made as (``None`` only on paths that never dialled).
    identity: CallIdentity | None = None


def tool_url(base_url: str, tool_name: str) -> str:
    """``{base_url}/tools/{tool}`` with exactly one separating slash.

    ``tool_name`` is NOT url-quoted on purpose: it has already been matched
    against a row in ``mcp_server_tools``, so it is a known identifier rather
    than free input, and quoting here would silently rewrite a name the registry
    accepted into one the server never published.
    """
    return f"{base_url.rstrip('/')}/tools/{tool_name}"


def _host_of(url: str) -> str:
    host = urlparse(url).hostname
    if not host:
        raise McpCallError(
            f"Địa chỉ máy chủ công cụ không hợp lệ: {url!r}", reason="policy")
    return host


def _validate(payload: Any, schema: dict, *, what: str) -> None:
    """Validate against a stored JSON Schema. MCP SDK v2 dropped automatic
    jsonschema validation (Context7-verified 2026-10-16), so this is OUR gate on
    both directions, not a convenience. An empty schema validates everything —
    that is a deliberate "not declared" rather than a silent pass, and the seed
    loader refuses to install a tool without schemas."""
    import jsonschema

    try:
        jsonschema.validate(payload, schema)
    except jsonschema.ValidationError as exc:
        # exc.message is the library's own short reason; the path locates the
        # offending field. Neither echoes a secret (the value is not interpolated).
        path = "/".join(str(p) for p in exc.absolute_path) or "(gốc)"
        raise McpCallError(
            f"{what} không đạt lược đồ tại {path}: {exc.message}", reason="schema",
        ) from exc
    except jsonschema.SchemaError as exc:
        raise McpCallError(
            f"Lược đồ {what} được lưu bị sai: {exc.message}", reason="policy") from exc


async def _resolve_token(
    policy: McpToolPolicy, *, principal_token: str | None, vault: Any,
    worker_id: str | None, conn: Any = None, principal_sub: str | None = None,
) -> CallIdentity:
    """The credential to present, per the server's ``token_strategy``.

    ``user`` (the DEFAULT — ``mcp_servers.token_strategy`` defaults to ``'user'`` in
    the schema and the seed loader) — the requesting person's own access token is
    forwarded, so Inside/SSC applies ITS authorisation to the real human instead of
    to a platform identity. This is the behaviour fact-fix #27 / R-8b assumes and it
    remains **unverified** until the company SSO metadata lands (OQ-8): the mock
    asserts it receives a user bearer, which proves OUR side of the contract and
    nothing about theirs.

    ``client_credentials`` — a LICENSED exception (v3-teach-byot O-6). Before the
    secret is read, :func:`service_grants.assert_service_identity_allowed` must find a
    live grant for this (tenant, worker, server, tool); a ``write`` tool is refused
    outright, with no row able to permit it. Only then is the service secret read
    through the canonical vault door (:mod:`services.runtime.api_credentials`), never
    a second secret store.

    Fail-closed everywhere: a missing credential, a missing licence or a missing DB
    connection raises rather than calling anonymously or falling back to the person's
    token — an unauthenticated (or wrongly-attributed) call to a system of record may
    well succeed and do the wrong thing.
    """
    if policy.token_strategy == "user":
        if not principal_token:
            raise McpCallError(
                "Thiếu thông tin đăng nhập của người dùng để gọi công cụ "
                f"{policy.server_key}.{policy.tool_name}.", reason="auth")
        return CallIdentity(kind="user", sub=principal_sub, token=principal_token)
    if policy.token_strategy == "client_credentials":
        from .service_grants import ServiceGrantDenied, assert_service_identity_allowed

        if conn is None:
            raise McpCallError(
                "Không có kết nối dữ liệu để kiểm tra cấp phép danh tính dịch vụ.",
                reason="auth")
        try:
            grant = assert_service_identity_allowed(
                conn, tenant_id=policy.tenant_id, worker_id=worker_id,
                server_key=policy.server_key, tool_name=policy.tool_name,
                effects=policy.effects)
        except ServiceGrantDenied as exc:
            # A write tool asking for a platform identity is a POLICY refusal (it can
            # never be granted); a missing/expired licence is an AUTH refusal (an admin
            # can grant one). Different reasons so retry/UI classify correctly.
            reason = ("not_permitted"
                      if exc.reason == "write_tool_requires_user_token" else "auth")
            raise McpCallError(str(exc), reason=reason) from exc
        if vault is None:
            raise McpCallError(
                "Không có vault để đọc thông tin xác thực dịch vụ.", reason="auth")
        from ..api_credentials import load_api_secret, op_ref

        secret = load_api_secret(
            vault, tenant_id=policy.tenant_id,
            op_ref=op_ref("mcp", policy.server_key), kind="token",
            caller_kind="service", caller_worker_id=worker_id,
        )
        if not secret:
            raise McpCallError(
                f"Chưa lưu thông tin xác thực dịch vụ cho {policy.server_key}.",
                reason="auth")
        return CallIdentity(kind="service", sub=grant.accountable_sub,
                            grant_id=grant.id, token=secret)
    raise McpCallError(
        f"Chiến lược xác thực không hỗ trợ: {policy.token_strategy!r}", reason="policy")


def _map_fetch_error(exc: Exception) -> McpCallError:
    """Translate a gateway ``ApiFetchError`` into our bounded vocabulary.

    Timeout is detected by the CAUSE's TYPE (``httpx.TimeoutException``), not by
    matching message text: the gateway folds every transport fault into
    ``reason='error'``, and a retry policy that cannot tell "upstream was slow"
    from "upstream refused" would retry the wrong failures.
    """
    import httpx

    reason = getattr(exc, "reason", "error")
    if reason == "ssrf":
        mapped = "ssrf"
    elif reason in ("oversize", "redirect"):
        mapped = "http"
    elif isinstance(exc.__cause__, httpx.TimeoutException):
        mapped = "timeout"
    else:
        mapped = "http"
    return McpCallError(str(exc), reason=mapped)


async def _post_tool_call(
    url: str, *, payload: dict, token: str, timeout_s: int,
    idempotency_key: str | None,
) -> tuple[int, bytes]:
    """ONE bounded, SSRF-pinned POST through the shared gateway. The only outbound
    network call in this module — swap this body to speak MCP ``tools/call`` when
    the transport slice lands (AD-1)."""
    import httpx

    from .http_gateway import HttpFetchPolicy, fetch

    host = _host_of(url)
    headers = {
        "Authorization": f"Bearer {token}",
        "Content-Type": "application/json",
        "Accept": "application/json",
    }
    if idempotency_key:
        headers["Idempotency-Key"] = idempotency_key
    policy = HttpFetchPolicy(
        redirect="reject",
        allowed_hosts=frozenset({host}),
        trusted_hosts=frozenset({host}),
    )
    try:
        async with httpx.AsyncClient(
            timeout=timeout_s, follow_redirects=False) as client:
            result = await fetch(
                client, "POST", url, cap=MCP_RESPONSE_MAX_BYTES, policy=policy,
                headers=headers, json_body=payload,
            )
    except Exception as exc:  # noqa: BLE001 - re-raised as a bounded McpCallError
        from ..activities.api_fetch import ApiFetchError

        if isinstance(exc, ApiFetchError):
            raise _map_fetch_error(exc) from exc
        raise
    return result.status_code, result.body


def _parse_output(body: bytes, policy: McpToolPolicy) -> dict[str, Any]:
    try:
        parsed = json.loads(body.decode("utf-8"))
    except (ValueError, UnicodeDecodeError) as exc:
        raise McpCallError(
            f"{policy.server_key}.{policy.tool_name} trả về dữ liệu không phải "
            "JSON hợp lệ.", reason="schema") from exc
    if not isinstance(parsed, dict):
        raise McpCallError(
            f"{policy.server_key}.{policy.tool_name} phải trả về một đối tượng JSON.",
            reason="schema")
    return parsed


async def call_tool(
    conn,
    *,
    tenant_id: str,
    server_key: str,
    tool_name: str,
    arguments: dict[str, Any],
    idempotency_key: str | None = None,
    principal_token: str | None = None,
    vault: Any = None,
    worker_id: str | None = None,
    principal_sub: str | None = None,
) -> McpCallOutcome:
    """Resolve → validate input → authenticate → ONE call → validate output.

    Ordering is the contract (ADR-0053): policy BEFORE schema BEFORE credential
    BEFORE network. A refusal therefore never performs a side effect, and a
    malformed argument never reaches the upstream system.

    Idempotency is NOT handled here — the ledger write has to happen in the same
    place that owns the run/step identity, which is
    :mod:`services.runtime.activities.mcp_call`. This hub is deliberately a pure
    "call once" primitive so the activity can wrap it in the before/after ledger.
    """
    try:
        policy = resolve_tool_policy(
            conn, tenant_id=tenant_id, server_key=server_key, tool_name=tool_name)
    except McpPolicyDenied as exc:
        MCP_CALL_ERRORS.labels(server_key, tool_name, "not_permitted").inc()
        raise McpCallError(str(exc), reason="not_permitted") from exc

    if not policy.input_schema:
        MCP_CALL_ERRORS.labels(server_key, tool_name, "policy").inc()
        raise McpCallError(
            f"Công cụ {server_key}.{tool_name} chưa khai báo lược đồ đầu vào.",
            reason="policy")

    labels = (policy.server_key, policy.tool_name)
    started = time.monotonic()
    try:
        _validate(arguments, policy.input_schema, what="Tham số đầu vào")
        identity = await _resolve_token(
            policy, principal_token=principal_token, vault=vault, worker_id=worker_id,
            conn=conn, principal_sub=principal_sub)
        url = tool_url(policy.base_url, policy.tool_name)
        status, body = await _post_tool_call(
            url, payload=arguments, token=identity.token, timeout_s=policy.timeout_s,
            idempotency_key=idempotency_key,
        )
        if status >= 400:
            raise McpCallError(
                f"{policy.server_key}.{policy.tool_name} trả mã lỗi {status}.",
                reason="http")
        output = _parse_output(body, policy)
        if policy.output_schema:
            _validate(output, policy.output_schema, what="Kết quả trả về")
    except McpCallError as exc:
        MCP_CALL_ERRORS.labels(*labels, exc.reason).inc()
        MCP_CALL_SECONDS.labels(*labels).observe(time.monotonic() - started)
        logger.warning(
            "mcp_call failed server=%s tool=%s reason=%s",
            policy.server_key, policy.tool_name, exc.reason)
        raise

    # ONE elapsed measurement feeds both the Prometheus histogram and the value
    # returned to the caller/audit. (Reading the histogram back would yield the
    # CUMULATIVE sum for the label pair, not this call's latency.)
    elapsed = time.monotonic() - started
    MCP_CALL_SECONDS.labels(*labels).observe(elapsed)
    return McpCallOutcome(
        output=output, status_code=status, latency_ms=int(elapsed * 1000),
        policy=policy, identity=identity)


__all__ = [
    "CALL_REASONS",
    "MCP_CALL_ERRORS",
    "MCP_CALL_SECONDS",
    "MCP_RESPONSE_MAX_BYTES",
    "MCP_TIMEOUT_DEFAULT_S",
    "CallIdentity",
    "McpCallError",
    "McpCallOutcome",
    "call_tool",
    "tool_url",
]
