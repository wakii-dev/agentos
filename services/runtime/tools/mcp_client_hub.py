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

A server row may override the switch (``mcp_servers.transport``, spec
mcp-aegis-inside R-1): ``aegis`` speaks the same ``tools/call`` to that server's own
``base_url`` (the FRT AI gateway) with the UNPREFIXED tool name; ``NULL`` = the switch.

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
import logging
import time
from dataclasses import dataclass, field
from typing import Any

from prometheus_client import Counter, Histogram
from services.infra.object_key_scope import RUN_HEADER, TENANT_HEADER  # S2b / D-4
from .mcp_arg_validate import drop_undeclared, validate_schema as _validate  # T-2c · #2348
from .mcp_args_check import _reject_blank_required, checked_arguments  # noqa: F401
from .mcp_policy import McpPolicyDenied, McpToolPolicy, resolve_tool_policy
from .mcp_file_ingest import hub_fetch, ingest_file_refs
from .mcp_file_input import mask_content_echo, resolve_file_inputs
from .mcp_keep_items import keep_at_hub
from .mcp_redact_items import redact_at_hub
from .mcp_absent_on import with_absent_on
from .mcp_usage_policy import with_usage_strategy

logger = logging.getLogger("agentos.runtime.tools.mcp_client_hub")

#: Response cap. A tool call returns a small JSON object; 4 MB is already two
#: orders of magnitude of headroom and bounds a hostile/looping upstream.
MCP_RESPONSE_MAX_BYTES = 4 * 1024 * 1024
MCP_TIMEOUT_DEFAULT_S = 30

#: Bounded failure categories, set at the raise site so callers classify without
#: substring-matching a message (same contract as ``ApiFetchError.reason``).
CALL_REASONS: tuple[str, ...] = (
    "policy", "schema", "http", "ssrf", "timeout", "auth", "not_permitted",
    "sso_required",  # requester signed in by password; company system needs SSO
    "sso_relogin",  # company sign-in the gateway could not use: sign in again (#1877)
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

    ``retryable``: the server's own verdict that the SAME call may be repeated (TD-0647; default
    ``False``: never repeated by :func:`_dial`). ``upstream_code``: the system's business error
    code, bounded (``workflow_step_policy.UPSTREAM_CODE_RE``, #2302) — never its message.
    """

    def __init__(self, message: str, *, reason: str = "http", retryable: bool = False,
                 code: str = "", gateway_reason: str = "", upstream_code: str = "") -> None:
        self.reason, self.retryable, self.upstream_code = reason, retryable, upstream_code
        self.code = code  #: the tool contract's error code, when the server sent one
        self.gateway_reason = gateway_reason  #: a gateway 4xx's own sanitized reason (#1806)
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


async def _resolve_token(
    policy: McpToolPolicy, *, principal_token: str | None, vault: Any,
    worker_id: str | None, conn: Any = None, principal_sub: str | None = None,
    usage: dict[str, Any] | None = None,
) -> CallIdentity:
    """The credential to present: the server's zone first, then the USAGE's
    ``token_strategy`` (AD-S5-1).

    ``user`` (the DEFAULT) — the requesting person's own token is forwarded, so
    Inside/SSC applies ITS authorisation to the real human (fact-fix #27 / R-8b;
    **unverified** until the company SSO metadata lands, OQ-8: the mock asserts a
    user bearer, which proves OUR side of the contract only).
    ``client_credentials`` — a LICENSED exception (v3-teach-byot O-6): a live
    ``service_grants`` row for (tenant, worker, server, tool) first, a ``write`` refused
    outright, then the secret through the one vault door (``api_credentials``).
    ``skill_owner_secret`` — the owner credential bound to this skill usage.

    Fail-closed everywhere: a missing credential, licence or DB connection raises
    rather than calling anonymously or falling back to the person's token — a wrongly
    attributed call to a system of record may well succeed and do the wrong thing.
    """
    if policy.zone == "external":  # vendor identity (R-5): never the person's own token
        from .mcp_external_call import vendor_identity
        return await vendor_identity(policy, vault=vault, worker_id=worker_id, conn=conn,
                                     usage=usage or {})
    if policy.token_strategy == "user":  # one rule with approver_sso's pre-approval read
        from .mcp_requester_identity import requester_identity
        return requester_identity(policy, principal_token=principal_token,
                                  principal_sub=principal_sub, conn=conn)
    if policy.token_strategy == "approver_sso":  # the approver's own SSO (ADR-0111)
        from .mcp_approver_sso import approver_sso_identity
        return approver_sso_identity(policy, principal_token=principal_token, vault=vault,
                                     principal_sub=principal_sub, conn=conn, usage=usage or {},
                                     worker_id=worker_id)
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
        if policy.transport == "aegis":  # #2904: fresh runtime-client token, never a stored one
            from .mcp_gateway_identity import service_bearer
            return CallIdentity(kind="service", sub=grant.accountable_sub,
                                grant_id=grant.id, token=service_bearer(policy.tenant_id))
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
    if policy.token_strategy in ("runner_pat", "approver_pat", "item_actor_pat"):
        from .mcp_person_pat import item_actor_identity, person_identity  # R-11 / per-item actor
        from .mcp_actor_subject import approver_fallback  # blank actor + opt-in ⇒ approver_pat
        policy = approver_fallback(policy, usage or {})
        if policy.token_strategy == "item_actor_pat":  # per-item actor (e.g. ticket Monitor)
            return item_actor_identity(policy, vault=vault, worker_id=worker_id, conn=conn, usage=usage or {})
        return person_identity(policy, principal_token=principal_token, vault=vault,
                               principal_sub=principal_sub, worker_id=worker_id, conn=conn, usage=usage or {})
    if policy.token_strategy == "item_actor_sso":  # per-item person's own SSO (ADR-0103)
        from .mcp_item_actor_sso import item_actor_sso_identity
        return item_actor_sso_identity(policy, vault=vault, worker_id=worker_id, conn=conn,
                                       usage=usage or {})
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


async def _dial(
    policy: McpToolPolicy, arguments: dict[str, Any], *, token: str,
    idempotency_key: str | None, extra_headers: dict[str, str] | None = None,
) -> tuple[dict[str, Any], int]:
    """The ONE network step of a call, on the configured wire path. Returns
    ``(output, status_code)``. A server with ``transport='aegis'`` is dialled at its
    own ``base_url`` whatever the global switch says. Fail-LOUD: ``gateway`` with no
    gateway URL (or ``aegis`` with no ``base_url``) is a configuration error
    (``reason="policy"``), never a fall back to another path."""
    from services.api.config_integrations import get_mcp_gateway_url, get_mcp_transport
    from .mcp_aegis_result import wire_arguments
    arguments = wire_arguments(policy, arguments)
    if policy.zone == "external":  # the external gateway only — never base_url, never internal
        from .mcp_external_call import dial_external
        return await dial_external(policy, arguments, token=token,
                                   idempotency_key=idempotency_key, extra_headers=extra_headers)
    from . import mcp_wire

    if policy.transport == "aegis":
        # Per-server override (spec mcp-aegis-inside R-2), decided BEFORE the global
        # switch: the server's own base_url, its own unprefixed tool name, and never a
        # fall back to the gateway or legacy path.
        from .mcp_aegis_result import aegis_endpoint, tool_error_hook

        endpoint, name = aegis_endpoint(policy.server_key, policy.base_url), policy.tool_name
        if not endpoint:  # R-14: the deployment's aegis base, else the row's own URL
            raise McpCallError(
                f"Máy chủ {policy.server_key} đi qua aegis nhưng chưa có base_url.",
                reason="policy")
        tool_error = tool_error_hook(qualified=f"{policy.server_key}.{policy.tool_name}",
                                     output_schema=policy.output_schema,
                                     is_write=policy.is_write)
    else:
        tool_error = None
        try:
            transport = get_mcp_transport()
        except ValueError as exc:
            raise McpCallError(str(exc), reason="policy") from exc
        if transport != "gateway":
            from .mcp_hub_legacy import _dial_legacy

            return await _dial_legacy(policy, arguments, token=token,
                                      idempotency_key=idempotency_key,
                                      extra_headers=extra_headers)
        endpoint = get_mcp_gateway_url()
        if not endpoint:
            raise McpCallError(
                "Chưa cấu hình cổng MCP (AGENTOS_MCP_GATEWAY_URL).", reason="policy")
        name = mcp_wire.gateway_tool_name(policy.server_key, policy.tool_name)
    # A read may be repeated after a transport fault, or after a tool error the
    # server itself marked ``retryable``; a write never is here (its exactly-once
    # guarantee is the activity's tool_invocations ledger). TD-0647.
    repeatable = not policy.is_write
    attempts = 1 + (mcp_wire.MAX_RETRIES if repeatable else 0)
    # a WRITE whose contract accepts ``{}`` may succeed with no body (upstream 204)
    empty_ok = policy.is_write and mcp_wire.accepts_empty(policy.output_schema)
    for attempt in range(attempts):
        try:
            output = await mcp_wire.call_tool(
                endpoint, name, arguments, token=token, timeout_s=policy.timeout_s,
                repeatable=repeatable, idempotency_key=idempotency_key, empty_ok=empty_ok,
                extra_headers=extra_headers, tool_error=tool_error,  # #2244: the gateway judges
                anonymous_ok=policy.token_strategy == "item_actor_sso")  # an absent SSO bearer
            return output, 200
        except McpCallError as exc:
            if not (exc.retryable and repeatable) or attempt == attempts - 1:
                raise
            await asyncio.sleep(mcp_wire._backoff(attempt))
    raise McpCallError("Không gọi được công cụ sau khi thử lại.", reason="http")


async def call_tool(
    conn,
    *,
    tenant_id: str,
    server_key: str,
    tool_name: str,
    arguments: dict[str, Any],
    idempotency_key: str | None = None,
    principal_token: str | None = None, vault: Any = None,
    worker_id: str | None = None,
    principal_sub: str | None = None,
    compiled_effects: str | None = None,
    run_id: str | None = None,
    usage_id: str | None = None, workflow_id: str | None = None,
    usage_server: str | None = None,
    egress: Any = None,
    keep_items: Any = None, item_actor_sub: str | None = None, redact_items: Any = None,
    item_actor_fallback: str | None = None, step_config: Any = None, absent_on: Any = None,
) -> McpCallOutcome:
    """Resolve → validate input → authenticate → ONE call → validate output → bring
    declared system files into the object store (AD-S5-2, ``mcp_file_ingest``).

    ``compiled_effects`` is what the step was proven to be when its definition was made
    runnable (``mcp_step`` stamps it; the R-5 gate ran on it). A step compiled as a READ
    whose tool the catalog NOW says writes is refused here (``not_permitted``) — the
    approval-ancestor proof was made for a read, so it does not cover this write.

    ``run_id``/``usage_id``/``workflow_id`` = the SKILL USAGE (strategy, owner PAT, run header).
    ``egress`` (``mcp_external_call.EgressContext``) is what the egress guard needs for a
    WRITE to the external zone; absent there ⇒ refused before any byte leaves (R-6).
    ``keep_items`` (the read op's declaration, ``mcp_keep_items``): only those answer items
    leave the hub — the ledger, audit and step output never see the others. ``redact_items``
    (``mcp_redact_items``): those item fields leave the hub masked.

    Ordering is the contract (ADR-0053): policy BEFORE schema BEFORE credential BEFORE
    network — a refusal never performs a side effect; a bad argument never goes out.

    Idempotency is NOT handled here: the ledger belongs to the owner of the run/step
    identity (:mod:`services.runtime.activities.mcp_call`); this is "call once"."""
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

    # AD-S5-1: the USAGE's token strategy (its pack's declaration), not the server default
    policy = with_absent_on(
        with_usage_strategy(conn, policy, workflow_id=workflow_id, run_id=run_id), absent_on)
    if not policy.input_schema:
        MCP_CALL_ERRORS.labels(server_key, tool_name, "policy").inc()
        raise McpCallError(
            f"Công cụ {server_key}.{tool_name} chưa khai báo lược đồ đầu vào.",
            reason="policy")

    labels = (policy.server_key, policy.tool_name)
    started = time.monotonic()
    try:
        schema, tool = policy.input_schema, f"{policy.server_key}.{policy.tool_name}"
        arguments = checked_arguments(  # names the tool + argument (T-2c); final (R-7)
            arguments, schema,
            lambda a: _validate(a, schema, what=f"Tham số đầu vào của {tool}"))
        from .option_exclusions import declared_constraints, guard_write  # #2167 R-4
        constraints = declared_constraints(step_config)  # the engine's ``_step_config``
        if policy.is_write and constraints is not None:  # undeclared: no extra query
            guard_write(conn, run_id=run_id, workflow_id=workflow_id,
                        constraints=constraints, arguments=arguments)
        identity = await _resolve_token(
            policy, principal_token=principal_token, vault=vault, worker_id=worker_id,
            conn=conn, principal_sub=principal_sub,
            usage={"run_id": run_id, "usage_id": usage_id, "workflow_id": workflow_id,
                   "usage_server": usage_server, "item_actor_sub": item_actor_sub,
                   "item_actor_fallback": item_actor_fallback})
        guarded: dict[str, Any] = {}
        if policy.zone == "external":  # R-6: data class + redactor + guard + approval hash
            from .mcp_external_call import guard_write
            guarded = guard_write(conn, policy, arguments, egress=egress,
                                  requester=principal_sub, identity=identity)
        # AD-34: a declared file field goes out as base64, on a copy, after the guard
        wire_arguments = resolve_file_inputs(conn, policy, arguments, run_id=run_id)
        try:
            output, status = await _dial(
                policy, wire_arguments, token=identity.token, idempotency_key=idempotency_key,
                extra_headers={**(identity.headers or {}), TENANT_HEADER: policy.tenant_id,
                               **({RUN_HEADER: str(run_id)} if run_id else {})})
        except McpCallError as exc:  # R-12: an echoed credential is masked
            from .mcp_approver_sso import refused_for_approver_sso
            from .mcp_credentials_call import scrub_secrets
            from .mcp_item_actor_sso import refused_for_item_actor
            from .mcp_person_pat import refused_by_system
            from .mcp_requester_identity import stale_sign_in_refusal
            unechoed = mask_content_echo(exc, wire_arguments, arguments)
            used = {"run_id": run_id, "usage_id": usage_id}
            masked = refused_by_system(scrub_secrets(unechoed, identity), conn, policy, identity,
                                       used)
            masked = refused_for_item_actor(masked, conn, policy, identity)
            masked = refused_for_approver_sso(masked, conn, policy, identity, used)
            masked = stale_sign_in_refusal(masked, conn, policy)
            if masked is exc:
                raise
            raise masked from None
        if policy.output_schema:
            from .mcp_wire import contract_view  # R-4; #2348: a read drops undeclared
            output = drop_undeclared(contract_view(output, policy.output_schema), policy)
            _validate(output, policy.output_schema, what="Kết quả trả về")
        output = keep_at_hub(output, keep_items)  # data minimisation BEFORE anything is stored
        if redact_items:  # NER: off the event loop
            output = await asyncio.to_thread(redact_at_hub, output, redact_items)
        if policy.output_schema:
            output = await ingest_file_refs(conn, policy, output, run_id=run_id, fetch=hub_fetch(
                conn, tenant_id=tenant_id, server_key=server_key, principal_token=principal_token,
                vault=vault, worker_id=worker_id, principal_sub=principal_sub, run_id=run_id,
                usage_id=usage_id, workflow_id=workflow_id))  # AD-S5-2: system files in
        if policy.zone == "external":  # R-7: what a vendor returns is data, never instruction
            from .mcp_guard_scan import wrap_and_scan
            output = await wrap_and_scan(policy, output, run_id)
    except McpCallError as exc:
        MCP_CALLS_BY_STRATEGY.labels(policy.server_key, policy.token_strategy,
                                     exc.reason).inc()
        MCP_CALL_ERRORS.labels(*labels, exc.reason).inc()
        MCP_CALL_SECONDS.labels(*labels).observe(time.monotonic() - started)
        logger.warning(
            "mcp_call failed server=%s tool=%s reason=%s gateway_reason=%s", policy.server_key,
            policy.tool_name, exc.reason, getattr(exc, "gateway_reason", "") or "-")
        raise

    # ONE elapsed measurement for both the histogram and the returned value (reading
    # the histogram back would give the CUMULATIVE sum, not this call's latency).
    elapsed = time.monotonic() - started
    MCP_CALL_SECONDS.labels(*labels).observe(elapsed)
    MCP_CALLS_BY_STRATEGY.labels(policy.server_key, policy.token_strategy, "ok").inc()
    return McpCallOutcome(
        output=output, status_code=status, latency_ms=int(elapsed * 1000),
        policy=policy, identity=identity, egress=guarded)


# The legacy_http transport (``POST {base_url}/tools/{tool}``) lives in its own module.
from .mcp_hub_legacy import tool_url  # noqa: E402 - re-exported public name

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
