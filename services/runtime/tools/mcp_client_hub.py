"""MCP client hub — the one place the platform reaches a company system (T-16).

This is the **Tool** component of the harness (rules.md §0): a capability reached
through a registry, never free-form. Nothing here knows what "leave" is — it
resolves a ``(server_key, tool_name)`` pair against :mod:`mcp_policy`, validates
both directions against the stored JSON Schemas, and performs exactly ONE bounded
HTTP request through :func:`services.runtime.tools.http_gateway.fetch` — the single
outbound door the whole runtime shares (SSRF pinning, byte cap, redirect refusal).

TWO WIRE PATHS, ONE SWITCH (spec mcp-enablement R-3)
==================================================
``AGENTOS_MCP_TRANSPORT`` (``config_integrations.get_mcp_transport``) picks:

* ``gateway`` — the target: MCP ``tools/call`` (2026-07-28, stateless JSON-RPC over
  streamable HTTP, :mod:`.mcp_wire`) to the ONE endpoint AgentOS knows, the
  agentgateway federated backend (``AGENTOS_MCP_GATEWAY_URL``). The tool is named
  ``<server>_<tool>`` (gateway ``prefixMode: always``); the per-server ``base_url``
  is not dialled. The caller's JWT is the bearer; the gateway validates it
  (``jwtAuth: strict``), applies per-tool CEL RBAC and passes it through (BYOT).
* ``legacy_http`` — the pre-gateway ``POST {base_url}/tools/{tool}``. It exists only
  for the migration window and is deleted with it (R-3); it is the default until
  every environment runs the gateway.

Everything else — registry resolution, policy intersection, schema validation both
ways, credential resolution, metrics — is shared, so the two paths cannot diverge
on governance. Only :func:`_dial` differs.

``services/runtime/**`` does NOT import the ``mcp`` SDK (its starlette pin clashes with
the API image's fastapi); the SDK lives only in the mock's/connectors' own containers.

ZONES (spec mcp-external-gateway R-8): a ``zone='external'`` server (vendor SaaS) is
dialled on the EXTERNAL gateway with the vendor identity, every write first passes the
egress guard, and its output is labelled ``external_untrusted`` — all in
:mod:`.mcp_external_call`, so the internal path is unchanged.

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

import asyncio
import json
import logging
import time
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import urlparse

from prometheus_client import Counter, Histogram
from services.infra.object_key_scope import TENANT_HEADER  # S2b: refs under the tenant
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
#: mcp-enabler T-5. Bounded labels only (never a subject, credential id or value).
MCP_CALLS_BY_STRATEGY = Counter(
    "agentos_mcp_calls_total",
    "MCP tool calls by token strategy and outcome",
    ["server", "token_strategy", "outcome"],
)


class McpCallError(Exception):
    """A user-renderable MCP call failure. ``reason`` ∈ :data:`CALL_REASONS`.

    Carries a Vietnamese message because it surfaces as the step's honest error in
    the shift record and in Cowork — never a bare 500.

    ``retryable`` is the server's own verdict that the SAME call may be repeated
    (``_meta["io.agentos/error"].retryable``, TD-0647); it defaults to ``False`` so a
    failure without that verdict is never repeated by :func:`_dial`.
    """

    def __init__(self, message: str, *, reason: str = "http", retryable: bool = False,
                 code: str = "") -> None:
        self.reason, self.retryable = reason, retryable
        self.code = code  #: the tool contract's error code, when the server sent one
        super().__init__(message)


@dataclass(frozen=True)
class CallIdentity:
    """WHICH identity a tool call presented. Recorded on every invocation (O-6).

    ``kind='user'`` — the requesting person's own token (BYOT, the default).
    ``kind='service'`` — the platform's service identity, unlocked by ONE live
    ``worker_service_grants`` row; ``sub`` is then the human ACCOUNTABLE for that
    licence, which is the only answer that makes an unattended call attributable.
    ``kind='owner'`` — ``skill_owner_secret`` (``mcp_credentials_call``): the owner's
    credential bound to THIS skill usage, in ``headers``; ``sub`` = acting_as.

    ``token`` / ``headers`` are LIVE credentials, excluded from ``repr`` on purpose (this
    object rides on the returned :class:`McpCallOutcome`; one ``%r`` must never log one).
    """

    kind: str
    sub: str | None = None
    grant_id: str | None = None
    token: str = field(default="", repr=False)
    credential_id: str | None = None
    skill_id: str | None = None
    headers: dict[str, str] = field(default_factory=dict, repr=False)


@dataclass(frozen=True)
class McpCallOutcome:
    """One completed, schema-validated tool call."""

    output: dict[str, Any]
    status_code: int
    latency_ms: int
    policy: McpToolPolicy
    #: The identity the call was made as (``None`` only on paths that never dialled).
    identity: CallIdentity | None = None
    #: Egress-guard audit fields of an external write (content hash, approver, classes).
    egress: dict[str, Any] = field(default_factory=dict)


def tool_url(base_url: str, tool_name: str) -> str:
    """``{base_url}/tools/{tool}`` with exactly one slash. ``tool_name`` is NOT quoted:
    it already matched a ``mcp_server_tools`` row (a known identifier, not free input)."""
    return f"{base_url.rstrip('/')}/tools/{tool_name}"


def _host_of(url: str) -> str:
    host = urlparse(url).hostname
    if not host:
        raise McpCallError(
            f"Địa chỉ máy chủ công cụ không hợp lệ: {url!r}", reason="policy")
    return host


def _validate(payload: Any, schema: dict, *, what: str) -> None:
    """Validate against a stored JSON Schema — OUR gate on both directions (MCP SDK v2
    dropped automatic validation). The seed loader refuses a tool without schemas."""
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
    usage: dict[str, Any] | None = None,
) -> CallIdentity:
    """The credential to present: the server's zone first, then its ``token_strategy``.

    ``user`` (the DEFAULT) — the requesting person's own access token is forwarded, so
    Inside/SSC applies ITS authorisation to the real human (fact-fix #27 / R-8b,
    **unverified** until the company SSO metadata lands, OQ-8).
    ``client_credentials`` — a LICENSED exception (v3-teach-byot O-6): a live
    ``service_grants`` row for (tenant, worker, server, tool) first, a ``write`` refused
    outright, then the secret through the one vault door (``api_credentials``).
    ``skill_owner_secret`` — the owner credential bound to this skill usage.

    Fail-closed everywhere: a missing credential, a missing licence or a missing DB
    connection raises rather than calling anonymously or falling back to the person's
    token — an unauthenticated (or wrongly-attributed) call to a system of record may
    well succeed and do the wrong thing.
    """
    if policy.zone == "external":  # vendor identity (R-5): never the person's own token
        from .mcp_external_call import vendor_identity
        return await vendor_identity(policy, vault=vault, worker_id=worker_id, conn=conn,
                                     usage=usage or {})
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
    if policy.token_strategy == "skill_owner_secret":  # gateway: service JWT (OQ-A)
        from .mcp_gateway_identity import owner_identity
        return await owner_identity(
            policy, principal_token=principal_token, vault=vault, worker_id=worker_id,
            conn=conn, usage=usage or {})
    raise McpCallError(
        f"Chiến lược xác thực không hỗ trợ: {policy.token_strategy!r}", reason="policy")


def _map_fetch_error(exc: Exception) -> McpCallError:
    """Translate a gateway ``ApiFetchError`` into our bounded vocabulary. Timeout is
    detected by the CAUSE's TYPE (``httpx.TimeoutException``), never message text."""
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
    idempotency_key: str | None, extra_headers: dict[str, str] | None = None,
) -> tuple[int, bytes]:
    """ONE bounded, SSRF-pinned POST through the shared gateway. The only outbound
    network call in this module — swap this body to speak MCP ``tools/call`` when
    the transport slice lands (AD-1)."""
    import httpx

    from .http_gateway import HttpFetchPolicy, fetch

    host = _host_of(url)
    headers = {
        **(extra_headers or {}),  # allow-listed names; transport keys below win
        "Content-Type": "application/json",
        "Accept": "application/json",
    }
    if token:
        headers["Authorization"] = f"Bearer {token}"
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


async def _dial(
    policy: McpToolPolicy, arguments: dict[str, Any], *, token: str,
    idempotency_key: str | None, extra_headers: dict[str, str] | None = None,
) -> tuple[dict[str, Any], int]:
    """The ONE network step of a call, on the configured wire path. Returns
    ``(output, status_code)``. Fail-LOUD: ``gateway`` with no gateway URL is a
    configuration error (``reason="policy"``), never a fall back to ``base_url``."""
    from services.api.config_integrations import get_mcp_gateway_url, get_mcp_transport

    if policy.zone == "external":  # the external gateway only — never base_url, never internal
        from .mcp_external_call import dial_external
        return await dial_external(policy, arguments, token=token,
                                   idempotency_key=idempotency_key, extra_headers=extra_headers)
    try:
        transport = get_mcp_transport()
    except ValueError as exc:
        raise McpCallError(str(exc), reason="policy") from exc
    if transport == "gateway":
        from . import mcp_wire

        endpoint = get_mcp_gateway_url()
        if not endpoint:
            raise McpCallError(
                "Chưa cấu hình cổng MCP (AGENTOS_MCP_GATEWAY_URL).", reason="policy")
        # A read may be repeated after a transport fault, or after a tool error the
        # server itself marked ``retryable``; a write never is here (its exactly-once
        # guarantee is the activity's tool_invocations ledger). TD-0647.
        repeatable = not policy.is_write
        attempts = 1 + (mcp_wire.MAX_RETRIES if repeatable else 0)
        for attempt in range(attempts):
            try:
                output = await mcp_wire.call_tool(
                    endpoint, mcp_wire.gateway_tool_name(policy.server_key, policy.tool_name),
                    arguments, token=token, timeout_s=policy.timeout_s,
                    repeatable=repeatable, idempotency_key=idempotency_key,
                    extra_headers=extra_headers)
                return output, 200
            except McpCallError as exc:
                if not (exc.retryable and repeatable) or attempt == attempts - 1:
                    raise
                await asyncio.sleep(mcp_wire._backoff(attempt))
    url = tool_url(policy.base_url, policy.tool_name)
    status, body = await _post_tool_call(
        url, payload=arguments, token=token, timeout_s=policy.timeout_s,
        idempotency_key=idempotency_key, extra_headers=extra_headers,
    )
    if status >= 400:
        raise McpCallError(
            f"{policy.server_key}.{policy.tool_name} trả mã lỗi {status}.", reason="http")
    return _parse_output(body, policy), status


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
    compiled_effects: str | None = None,
    run_id: str | None = None,
    usage_id: str | None = None,
    workflow_id: str | None = None,
    egress: Any = None,
) -> McpCallOutcome:
    """Resolve → validate input → authenticate → ONE call → validate output.

    ``compiled_effects`` is what the step was proven to be when its definition was made
    runnable (``mcp_step`` stamps it; the R-5 gate ran on it). A step compiled as a READ
    whose tool the catalog NOW says writes is refused here (``not_permitted``) — the
    approval-ancestor proof was made for a read, so it does not cover this write.

    ``run_id`` / ``usage_id`` (step id) / ``workflow_id`` name the SKILL USAGE whose
    owner credential a ``skill_owner_secret`` server needs (ignored otherwise).
    ``egress`` (``mcp_external_call.EgressContext``) is what the egress guard needs for a
    WRITE to the external zone; absent there ⇒ refused before any byte leaves (R-6).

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
    if compiled_effects == "read" and policy.is_write:
        MCP_CALL_ERRORS.labels(server_key, tool_name, "not_permitted").inc()
        raise McpCallError(
            f"Công cụ {server_key}.{tool_name} nay là công cụ GHI nhưng bước này được kích "
            "hoạt như bước đọc (không có bước duyệt) — kích hoạt lại quy trình.",
            reason="not_permitted")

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
            conn=conn, principal_sub=principal_sub,
            usage={"run_id": run_id, "usage_id": usage_id, "workflow_id": workflow_id})
        guarded: dict[str, Any] = {}
        if policy.zone == "external":  # R-6: data class + redactor + guard + approval hash
            from .mcp_external_call import guard_write
            guarded = guard_write(conn, policy, arguments, egress=egress,
                                  requester=principal_sub)
        try:
            output, status = await _dial(
                policy, arguments, token=identity.token, idempotency_key=idempotency_key,
                extra_headers={**(identity.headers or {}), TENANT_HEADER: policy.tenant_id})
        except McpCallError as exc:  # R-12: an echoed credential is masked
            from .mcp_credentials_call import scrub_secrets
            masked = scrub_secrets(exc, identity)
            if masked is exc:
                raise
            raise masked from None
        if policy.output_schema:
            _validate(output, policy.output_schema, what="Kết quả trả về")
        if policy.zone == "external":  # R-7: what a vendor returns is data, never instruction
            from .mcp_provenance import wrap_output
            output = wrap_output(policy.server_key, output)
    except McpCallError as exc:
        MCP_CALLS_BY_STRATEGY.labels(policy.server_key, policy.token_strategy,
                                     exc.reason).inc()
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
    MCP_CALLS_BY_STRATEGY.labels(policy.server_key, policy.token_strategy, "ok").inc()
    return McpCallOutcome(
        output=output, status_code=status, latency_ms=int(elapsed * 1000),
        policy=policy, identity=identity, egress=guarded)


__all__ = [
    "CALL_REASONS",
    "MCP_CALL_ERRORS",
    "MCP_CALL_SECONDS",
    "MCP_CALLS_BY_STRATEGY",
    "MCP_RESPONSE_MAX_BYTES",
    "MCP_TIMEOUT_DEFAULT_S",
    "CallIdentity",
    "McpCallError",
    "McpCallOutcome",
    "call_tool",
    "tool_url",
]
