"""The hub's EXTERNAL-zone path (spec mcp-external-gateway R-5..R-10, T-10).

Harness components (rules.md §0): **Security** (vendor token only from vault scope
``mcp-ext``, only for the bound owner credential, only from the ``mcp_call`` activity) ·
**Governance** (every write passes ``mcp_egress_guard.enforce_egress`` BEFORE the dial) ·
**Observability** (bytes out per vendor/tool/tenant) · **Orchestration** (a write is sent at
most once; an unknown outcome is never retried).

``mcp_client_hub`` stays the one "call once" primitive and branches here only when the
resolved policy says ``zone == "external"``:

* :func:`vendor_identity` — the owner's ``vendor_oauth`` credential bound to THIS skill
  usage (same resolver as a PAT: binding, owner, expiry, X1 shared-tenant rules), its
  access token in the profile's ``auth.token_header``, the vendor account
  (``mcp_credentials.account_ref``) in ``auth.account_header``, the worker's external-
  audience runtime JWT as the bearer (``mcp_external_identity``), ``X-AgentOS-Acting-As``.
* :func:`guard_write` — the four egress checks (data class, redactor, content guard,
  hash-bound human approval). No context ⇒ refused (fail-closed).
* :func:`dial_external` — ``tools/call`` on the external gateway only. A write needs the
  idempotency key; a write answered ``conflict`` means the vendor MAY have acted: it is
  reported as :data:`OUTCOME_UNKNOWN` and never sent again.

No token value reaches an argument, a log line, an exception or an output: it travels only
in ``CallIdentity.headers`` (``repr=False``), which the hub scrubs from every error.
"""
from __future__ import annotations

import asyncio
import json
from dataclasses import dataclass, field
from typing import Any, Callable

from prometheus_client import Counter

from .mcp_client_hub import CallIdentity, McpCallError

#: ``McpCallError.code`` of a write whose vendor-side outcome is unknown (never resent).
OUTCOME_UNKNOWN = "outcome_unknown"
#: The contract code a vendor-rest adapter answers for "the write may have happened".
_CONFLICT = "conflict"
#: The contract code of a vendor rate limit: the adapter already waited ``Retry-After`` and
#: spent the profile's ``rate_limit.max_retries`` — the hub must not multiply it (R-9).
_VENDOR_RATE_LIMITED = "upstream_rate_limited"
#: ``McpCallError.code`` of a write the egress guard refused.
EGRESS_BLOCKED = "egress_blocked"
#: The vault caller kind that may read a ``vendor_access`` key (``session_vault``).
VAULT_CALLER = "mcp_external"

EGRESS_BYTES = Counter(
    "agentos_mcp_external_egress_bytes_total",
    "Bytes of tool arguments sent to the external MCP zone (one count per attempt)",
    ["vendor", "tool", "tenant"],
)


@dataclass(frozen=True)
class EgressContext:
    """What the egress guard needs about the WRITE step (built by the ``mcp_call``
    activity, which alone knows the run, the step and its definition)."""

    run_id: str | None
    step_id: str | None
    #: The write step's own ``data_classes``, else the workflow's (AD-T6-1 a).
    data_classes: tuple[str, ...] = ()
    #: External-zone steps in the write's lineage (``mcp_provenance.untrusted_lineage``).
    untrusted_sources: tuple[str, ...] = ()
    delegation_level: str = ""
    #: ``audit(event_type, payload)`` — the run's audit trail (required by the guard).
    audit: Callable[[str, dict], None] | None = field(default=None, repr=False)


def _one(conn, sql: str, params: tuple) -> dict[str, Any]:
    with conn.cursor() as cur:
        cur.execute(sql, params)
        row = cur.fetchone()
    return dict(row) if row is not None else {}


def run_definition(conn, run_id: str | None) -> tuple[dict[str, Any], tuple[str, ...]]:
    """``(definition, workflow data_classes)`` the run executes: the pinned version's
    definition when the run has one, else the workflow's. Unknown run ⇒ ``({}, ())``."""
    if not run_id:
        return {}, ()
    run = _one(conn, "SELECT workflow_id, workflow_version_id FROM runs WHERE run_id = %s",
               (run_id,))
    if not run:
        return {}, ()
    wf = _one(conn, "SELECT definition_json, data_classes FROM workflows WHERE id = %s",
              (run.get("workflow_id"),))
    definition = wf.get("definition_json") or {}
    if run.get("workflow_version_id"):
        ver = _one(conn, "SELECT definition_json FROM workflow_versions WHERE id = %s",
                   (run["workflow_version_id"],))
        definition = ver.get("definition_json") or definition
    classes = wf.get("data_classes") or []
    return (definition if isinstance(definition, dict) else {},
            tuple(str(c) for c in classes if isinstance(c, str)) if isinstance(classes, list)
            else ())


def _cell(row: Any, key: str, index: int) -> Any:
    """One column of a row from a ``dict_row`` or a tuple cursor."""
    return row[key] if isinstance(row, dict) else row[index]


def zones_by_cursor(cur, tenant_id: str | None, *,
                    probe: bool = False) -> Callable[[str], str | None]:
    """``server_key → zone`` of the tenant's registry through an open cursor (dict or
    tuple rows) — the ONE query of a server's zone. ``probe=True`` first checks the
    table exists (``to_regclass``), so a database without the MCP tables answers
    ``{}`` instead of aborting the caller's transaction."""
    from .mcp_schema_ddl import TABLE_SERVERS

    if probe:
        cur.execute("SELECT to_regclass(%s)", (TABLE_SERVERS,))
        found = cur.fetchone()
        if found is None or _cell(found, "to_regclass", 0) is None:
            return {}.get
    cur.execute(f"SELECT server_key, zone FROM {TABLE_SERVERS} WHERE tenant_id = %s",
                (tenant_id,))
    zones = {_cell(r, "server_key", 0): _cell(r, "zone", 1) for r in cur.fetchall()}
    return zones.get


def zone_lookup(conn, tenant_id: str) -> Callable[[str], str | None]:
    """``server_key → zone`` of the tenant's registry (the one source of a server's zone)."""
    with conn.cursor() as cur:
        return zones_by_cursor(cur, tenant_id)


#: The one source id of a run whose definition has no steps (unknown run, broken
#: definition): fail-closed, a write then needs a hash-bound approval.
UNKNOWN_SOURCE = "unknown"


def egress_untrusted_sources(definition: dict, run_id: str | None, step_id: str | None,
                             zone_of: Callable[[str], str | None]) -> tuple[str, ...]:
    """The ``untrusted_sources`` of one write, the SAME for the approval binding
    (``mcp_egress_bindings.bindings_for``) and the send (``egress_context_for``) — the
    hash must not differ between the two. A run whose definition has no steps ⇒
    ``("unknown",)``; no run ⇒ ``()`` (a call outside a run is not asked to approve)."""
    from .mcp_provenance import untrusted_step_lineage

    if not run_id:
        return ()
    if not (definition or {}).get("steps"):
        return (UNKNOWN_SOURCE,)
    base = str(step_id or "").split("[", 1)[0]  # a for_each item keeps its usage id
    return untrusted_step_lineage(definition, base, zone_of)


def egress_context_for(conn, *, tenant_id: str, run_id: str | None, step_id: str | None,
                       audit: Callable[[str, dict], None]) -> EgressContext:
    """The guard context of one write step, from the run's OWN definition (never from the
    step's inputs, which a caller could shape): the step's ``data_classes`` else the
    workflow's (AD-T6-1 a) and the external sources its values may come from
    (:func:`egress_untrusted_sources`, T-7)."""
    definition, wf_classes = run_definition(conn, run_id)
    base = str(step_id or "").split("[", 1)[0]  # a for_each item keeps its usage id
    step = next((s for s in definition.get("steps") or []
                 if isinstance(s, dict) and str(s.get("id")) == base), {})
    own = step.get("data_classes")
    classes = tuple(str(c) for c in own) if isinstance(own, list) and own else wf_classes
    lineage = egress_untrusted_sources(definition, run_id, base, zone_lookup(conn, tenant_id))
    return EgressContext(run_id=run_id, step_id=base or None, data_classes=classes,
                         untrusted_sources=tuple(lineage),
                         delegation_level=_step_level(conn, tenant_id, definition, base)
                         if step else "", audit=audit)


def _step_level(conn, tenant_id: str, definition: dict, step_id: str) -> str:
    """The step's EFFECTIVE level through THE resolver (``mcp_gate.mcp_step_levels`` over
    the tenant catalog). A gate refusal ⇒ ``""``, which the guard reads as L3 (strict)."""
    from .mcp_gate import McpGateError, db_tool_lookup, mcp_step_levels

    try:
        with conn.cursor() as cur:
            levels = mcp_step_levels(definition, tool_lookup=db_tool_lookup(cur, tenant_id))
    except McpGateError:
        return ""
    return str(levels.get(step_id) or "")


def _guard_level(step_level: str, tool_level: str) -> str:
    """The stricter of the step's and the tool's level; no step level ⇒ ``""`` (= L3)."""
    from .mcp_policy import _level_int

    if not step_level:
        return ""
    return max((step_level, tool_level or step_level), key=_level_int)


def _profile(conn, server_key: str) -> dict[str, Any]:
    from .vendor_profiles import get_profile

    row = get_profile(conn, server_key)
    if row is None or row["status"] != "active":
        raise McpCallError(f"Hãng {server_key} chưa có hồ sơ đang bật (vendor_profiles).",
                           reason="policy")
    return row["profile"]


def _credential_row(conn, *, tenant_id: str, credential_id: str) -> dict[str, Any]:
    from .mcp_credentials_ddl import TABLE_CREDENTIALS

    with conn.cursor() as cur:
        cur.execute(f"SELECT vault_ref, account_ref, credential_kind FROM {TABLE_CREDENTIALS} "
                    "WHERE tenant_id = %s AND id = %s", (tenant_id, credential_id))
        row = cur.fetchone()
    return dict(row) if row is not None else {}


async def vendor_identity(policy: Any, *, vault: Any, worker_id: str | None, conn: Any,
                          usage: dict[str, Any]) -> CallIdentity:
    """The vendor identity of THIS skill usage, or a refusal before any network call."""
    from .mcp_credentials_resolve import (
        CredentialUnavailable, credential_headers, resolve_owner_credential,
        vendor_token_header,
    )
    from .mcp_external_identity import external_bearer
    from .mcp_gateway_identity import ACTING_AS_HEADER

    if policy.token_strategy != "skill_owner_secret":
        raise McpCallError(f"Máy chủ vùng ngoài {policy.server_key} phải dùng kết nối của "
                           "chủ sở hữu (skill_owner_secret).", reason="policy")
    if conn is None or vault is None:
        raise McpCallError("Không có kết nối dữ liệu/vault để đọc kết nối hãng.", reason="auth")
    try:
        spec = credential_headers(conn, tenant_id=policy.tenant_id,
                                  server_key=policy.server_key)
        bound = resolve_owner_credential(
            conn, tenant_id=policy.tenant_id, server_key=policy.server_key,
            usage_id=usage.get("usage_id"), workflow_id=usage.get("workflow_id"),
            run_id=usage.get("run_id"), worker_id=worker_id)
    except CredentialUnavailable as exc:
        reason = "policy" if exc.reason == "no_credential_headers" else "auth"
        raise McpCallError(str(exc), reason=reason) from None
    row = _credential_row(conn, tenant_id=policy.tenant_id, credential_id=bound.credential_id)
    if row.get("credential_kind") != "vendor_oauth":
        raise McpCallError(f"Kết nối gắn cho {policy.server_key} không phải kết nối hãng — chủ "
                           "sở hữu cần bấm \"Kết nối\" với hãng.", reason="auth")
    auth = _profile(conn, policy.server_key).get("auth") or {}
    try:
        token_header = vendor_token_header(spec, auth, server_key=policy.server_key)
    except CredentialUnavailable as exc:
        raise McpCallError(str(exc), reason="policy") from None
    try:
        blob = vault.get(row["vault_ref"], tenant_id=policy.tenant_id, caller_kind=VAULT_CALLER,
                         caller_worker_id=bound.worker_id)
    except PermissionError as exc:
        raise McpCallError(f"Kết nối hãng {policy.server_key} không đọc được ({exc}).",
                           reason="auth") from None
    secret = blob.decode("utf-8") if isinstance(blob, bytes) else (blob or "")
    if not secret:
        raise McpCallError(f"Kết nối hãng {policy.server_key} không còn trong vault — chủ sở "
                           "hữu cần kết nối lại.", reason="auth")
    headers = {token_header: secret}  # the token, on the profile's token header ONLY (A8)
    if auth.get("account_header") and row.get("account_ref"):
        headers[str(auth["account_header"])] = str(row["account_ref"])
    headers[ACTING_AS_HEADER] = bound.owner_sub or ""
    bearer = await asyncio.to_thread(external_bearer, policy.tenant_id)
    return CallIdentity(kind="owner", sub=bound.owner_sub, token=bearer,
                        credential_id=bound.credential_id, skill_id=bound.skill_id,
                        headers=headers)


def guard_write(conn: Any, policy: Any, arguments: dict[str, Any], *,
                egress: EgressContext | None, requester: str | None,
                identity: CallIdentity | None = None) -> dict[str, Any]:
    """Run the egress guard for a WRITE (reads pass through: ``{}``). Returns the audit
    fields of the decision; a block raises ``not_permitted`` (already metered + audited).

    ``identity`` — the resolved vendor identity (its ``credential_id`` is the connection the
    write is sent as, hashed with the content, A7); absent ⇒ re-resolved through the same
    owner-credential resolver. ``recipient_arg`` of the profile tool names the argument
    holding a direct message's recipient (A4); none ⇒ any identifier blocks (fail-closed)."""
    from .mcp_egress_bindings import bound_account
    from .mcp_egress_guard import EgressBlocked, EgressRequest, ToolEgressPolicy, enforce_egress

    if not policy.is_write:
        return {}
    if egress is None or egress.audit is None:
        raise McpCallError(f"Bước ghi {policy.server_key}.{policy.tool_name} ra vùng ngoài "
                           "thiếu ngữ cảnh kiểm dữ liệu ra — không gửi.", reason="not_permitted",
                           code=EGRESS_BLOCKED)
    tool = (_profile(conn, policy.server_key).get("tools") or {}).get(policy.tool_name) or {}
    recipient = tool.get("recipient_arg")
    account = bound_account(conn, tenant_id=policy.tenant_id, server_key=policy.server_key,
                            usage_id=egress.step_id, run_id=egress.run_id,
                            credential_id=getattr(identity, "credential_id", None))
    request = EgressRequest(
        tenant_id=policy.tenant_id, server_key=policy.server_key, tool_name=policy.tool_name,
        arguments=arguments, policy=ToolEgressPolicy.from_profile_tool(tool),
        data_classes=tuple(egress.data_classes),
        delegation_level=_guard_level(egress.delegation_level, policy.delegation_level),
        run_id=egress.run_id, step_id=egress.step_id,
        recipient_args=(recipient,) if isinstance(recipient, str) and recipient else (),
        untrusted_sources=tuple(egress.untrusted_sources), requester=requester,
        account=account)
    try:
        return dict(enforce_egress(conn, request, audit=egress.audit).audit_fields)
    except EgressBlocked as exc:
        raise McpCallError(f"Chặn gửi ra ngoài ({exc.stage}/{exc.reason}): "
                           f"{str(exc).split(': ', 1)[-1]}", reason="not_permitted",
                           code=EGRESS_BLOCKED) from None


async def dial_external(policy: Any, arguments: dict[str, Any], *, token: str,
                        idempotency_key: str | None,
                        extra_headers: dict[str, str] | None) -> tuple[dict[str, Any], int]:
    """ONE ``tools/call`` on the external gateway. Reads may repeat on a server-marked
    ``retryable`` failure; a write is sent once, with its idempotency key, and a
    ``conflict`` answer becomes :data:`OUTCOME_UNKNOWN` (never resent)."""
    from . import mcp_wire
    from .mcp_external_identity import external_endpoint

    endpoint = external_endpoint()
    if policy.is_write and not idempotency_key:
        raise McpCallError(f"Bước ghi {policy.server_key}.{policy.tool_name} thiếu khoá chống "
                           "trùng — không gửi ra ngoài.", reason="policy")
    repeatable = not policy.is_write
    attempts = 1 + (mcp_wire.MAX_RETRIES if repeatable else 0)
    size = len(json.dumps(arguments, ensure_ascii=False, default=str).encode("utf-8"))
    name = mcp_wire.gateway_tool_name(policy.server_key, policy.tool_name)
    for attempt in range(attempts):
        EGRESS_BYTES.labels(policy.server_key, policy.tool_name, policy.tenant_id).inc(size)
        try:
            output = await mcp_wire.call_tool(
                endpoint, name, arguments, token=token, timeout_s=policy.timeout_s,
                repeatable=repeatable, idempotency_key=idempotency_key,
                extra_headers=extra_headers)
            return output, 200
        except McpCallError as exc:
            if policy.is_write and exc.code == _CONFLICT:
                raise McpCallError(
                    f"Không rõ hãng đã nhận lệnh {policy.server_key}.{policy.tool_name} hay "
                    "chưa (kết nối gián đoạn giữa chừng). Nền tảng KHÔNG gửi lại để tránh "
                    "đăng/nhắn hai lần — hãy kiểm tra trên trang của hãng rồi xử lý tay.",
                    reason="http", code=OUTCOME_UNKNOWN) from None
            if not (exc.retryable and repeatable) or exc.code == _VENDOR_RATE_LIMITED \
                    or attempt == attempts - 1:
                raise
            await asyncio.sleep(mcp_wire._backoff(attempt))
    raise McpCallError("Cổng vùng ngoài không trả lời.", reason="http")  # pragma: no cover


__all__ = ["EGRESS_BLOCKED", "EGRESS_BYTES", "OUTCOME_UNKNOWN", "VAULT_CALLER",
           "UNKNOWN_SOURCE", "EgressContext", "dial_external", "egress_context_for",
           "egress_untrusted_sources", "guard_write", "run_definition", "vendor_identity",
           "zone_lookup", "zones_by_cursor"]
