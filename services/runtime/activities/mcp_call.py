"""``mcp_call`` activity — run a registry tool against a company system (T-16).

Harness mapping (rules.md §0): **Tool** (the call itself) + **Validation** (both
schemas) + **Observability** (``tool_invocations`` is the audit row) + **Governance**
(the effective delegation level, gated upstream by an ``approval`` ancestor).

This is a GENERIC capability. Nothing in this module knows about any particular business
process — the step's ``inputs`` name a server key and a tool name, and both are rows. A
concrete process exists only as DATA under ``services/runtime/workforce_seed/packs/``
(rules.md §3.2), which is why no identifier or string here refers to one.

Not a new step TYPE: ``EXECUTABLE_STEP_TYPES`` (``specs/step_vocab.py``) is a
closed set, so a tool call is ``type:"activity"`` + ``activity:"mcp_call"`` like
every other I/O step (AD-11). Signature follows the registry convention —
``async def fn(ctx, **inputs)`` — which ``worker_activities`` bridges from the
single dict Temporal records (``await fn(ctx_dict, **payload)``).

THE FIVE STEPS, IN THIS ORDER (ADR-0053 / §2.8)
===============================================
1. resolve the server + tool and intersect the policy layers → else ``not_permitted``
2. validate ``arguments`` against the stored ``input_schema``
3. compute the effective level ``max(tool, L3)`` and record it
   (the *structural* requirement — an ``approval`` ancestor — is enforced at
   seed/activate time by ``mcp_policy.assert_approval_ancestor``, deliberately NOT
   here: at run time the side effect is already one line away)
4. **UPSERT ``tool_invocations`` BEFORE the outbound call.** The idempotency key is
   the PRIMARY KEY, so a Temporal retry, a double-click, or two racing workers
   collapse to one upstream call — the database decides the winner, not a
   read-then-write race. An already-``succeeded`` row short-circuits and returns
   the stored output with **zero** outbound calls.
5. call through the hub (single HTTP door), validate ``output_schema``, REDACT, then
   write ``finished_at`` + ``response_redacted``.

Steps 1, 2 and 5's validation live in :mod:`services.runtime.tools.mcp_client_hub`; this
module owns 3, 4 and the redaction/audit write, because only the activity knows the run/step
identity the ledger is keyed on.
"""
from __future__ import annotations

import hashlib
import logging
import uuid
from typing import Any

from temporalio.exceptions import ApplicationError

from . import register
from ..run_faults import hold_write_after_fault, retry_pending
from ..tools.mcp_args_check import call_is_final  # noqa: F401
from ._db_uow import activity_audit, activity_connection
from ._ledger_keys import ledger_output, restore_whole_value_keys

logger = logging.getLogger("agentos.runtime.activities.mcp_call")

#: ``tool_invocations.error_reason`` of a write whose vendor-side outcome is unknown
#: (= ``mcp_external_call.OUTCOME_UNKNOWN``): the key is burnt, never re-claimed.
OUTCOME_UNKNOWN = "outcome_unknown"

#: Idempotency classes a step may ask for (mirrors ``mcp_server_tools.idempotency``).
IDEMPOTENCY_RUN_STEP = "run_step"
IDEMPOTENCY_NONE = "none"


class McpCallActivityError(ApplicationError):
    """A resolvable failure of the step. ``reason`` is the hub's bounded category
    (``policy``/``schema``/``http``/``ssrf``/``timeout``/``auth``/``not_permitted``) so a retry
    policy and the UI classify without parsing a message; ``code`` / ``upstream_code`` (#2302)
    ride beside it. ``non_retryable`` (mcp-external-gateway T-12): Temporal must not run the
    activity again — an external-zone call already had every retry it may get (reads: the
    adapter per the vendor profile + the hub; writes: none, AD-T5-1 d)."""

    def __init__(self, message: str, *, reason: str = "http", non_retryable: bool = False,
                 code: str = "", upstream_code: str = "") -> None:  # details cross (#2082)
        self.reason, self.code, self.upstream_code = reason, code, upstream_code
        named = {"upstream_code": upstream_code} if upstream_code else {}  # #2302: else as before
        super().__init__(message, {"reason": reason, "code": code, **named},
                         type="McpCallActivityError", non_retryable=non_retryable)


def idempotency_key(run_id: str | None, step_id: str | None) -> str:
    """``sha256(run_id, step_id)`` — stable across retries of the SAME step.

    ``\\x1f`` (unit separator) joins the parts so no pair of ids can collide by
    concatenation (``run1``+``a_b`` vs ``run1_a``+``b``). A missing id makes the
    key non-derivable, which the caller must treat as "cannot be idempotent"
    rather than silently hashing ``None``.
    """
    if not run_id or not step_id:
        raise McpCallActivityError(
            "Không tạo được khoá chống trùng: thiếu run_id hoặc step_id.",
            reason="policy")
    digest = hashlib.sha256(f"{run_id}\x1f{step_id}".encode("utf-8")).hexdigest()
    return f"sha256:{digest}"


def _redact(payload: Any, tenant_id: str) -> Any:
    """Redact before anything is persisted or logged (rules.md §4.6 — defence in
    depth even for a self-hosted/in-cluster peer).

    FAIL-CLOSED: a redaction fault must not fall through to writing the RAW
    payload into the ledger. We store an explicit marker instead, so the audit row
    says "there was a payload and it could not be proven clean" rather than
    quietly leaking it.
    """
    from services.runtime.ai.redactor import RedactionPolicy, Redactor

    policy = RedactionPolicy(
        domain="platform", feature="tools.mcp_call", mask_identity=True)
    try:
        redacted, _ = Redactor().redact(payload, policy, tenant_id=tenant_id)
        return restore_whole_value_keys(payload, redacted)
    except Exception as exc:  # noqa: BLE001 - fail-closed: never persist the raw payload
        logger.warning("mcp_call: redaction failed, storing marker instead: %s", exc)
        return {"__redaction_failed__": True}


def _claim_or_reuse(
    store: Any, connection: Any, *, key: str, tenant_id: str, run_id: str | None,
    step_id: str | None, server_key: str, tool_name: str, principal_sub: str | None,
    request_redacted: Any, external_write: bool = False,
) -> dict[str, Any] | None:
    """Claim the key exclusively, or return the prior successful outcome.

    Returns ``None`` when THIS caller owns the call, and the stored row when a
    previous attempt already ``succeeded``.

    Why it is shaped like this — the claim must be EXCLUSIVE, not merely
    "write-first". A plain ``ON CONFLICT DO UPDATE SET status='running'`` is not
    enough: two concurrent attempts would both end up seeing ``running`` and both
    would call upstream, which is the exact duplicate this ledger exists to
    prevent. So:

    1. ``INSERT … ON CONFLICT DO NOTHING RETURNING`` — a returned row means we
       created it, and the insert itself holds that row's lock until we commit.
       Nothing more to check: we own the call.
    2. No row returned ⇒ the key exists. ``SELECT … FOR UPDATE`` takes the row
       lock, which BLOCKS behind any in-flight attempt until it commits. We then
       read a settled status: ``succeeded`` ⇒ reuse (zero outbound calls);
       anything else (a crashed ``running``, a ``failed``) ⇒ re-claim it.
    3. ``external_write`` (a WRITE to a ``zone=external`` server, T-13 A1): its claim is
       committed BEFORE the dial, so a ``running`` row found here means an earlier attempt
       may have reached the vendor (crash, activity timeout, a non-``McpCallError`` fault
       after the send). It is burnt as :data:`OUTCOME_UNKNOWN` and refused, never resent.

    Tradeoff, stated: the row lock is held across the HTTP call, so a concurrent
    second attempt waits rather than racing. That is the desired semantics here
    (one upstream effect), and the wait is bounded by ``mcp_servers.timeout_s``,
    which the schema caps at 300s.
    """
    inserted = store._fetchone(
        connection,
        "INSERT INTO tool_invocations "
        "(idempotency_key, tenant_id, run_id, step_id, server_key, tool_name, "
        " status, attempts, request_redacted, principal_sub) "
        "VALUES (?,?,?,?,?,?,'running',1,?,?) "
        "ON CONFLICT (idempotency_key) DO NOTHING "
        "RETURNING idempotency_key",
        (key, tenant_id, run_id, step_id, server_key, tool_name,
         store._json(request_redacted), principal_sub),
    )
    if inserted is not None:
        return None  # fresh claim; we hold the row lock until commit

    existing = store._fetchone(
        connection,
        "SELECT status, response_redacted, latency_ms, attempts, error_reason "
        "FROM tool_invocations WHERE idempotency_key = ? FOR UPDATE",
        (key,),
    )
    if existing is not None and existing["status"] == "succeeded":
        return dict(existing)
    in_flight = (external_write and existing is not None
                 and existing["status"] == "running")
    if in_flight:
        store._exec(connection, "UPDATE tool_invocations SET status = 'failed', "
                                "error_reason = ?, finished_at = NOW() "
                                "WHERE idempotency_key = ?", (OUTCOME_UNKNOWN, key))
        connection.commit()
    if in_flight or (existing is not None and existing.get("error_reason") == OUTCOME_UNKNOWN):
        # mcp-external-gateway T-10: the vendor MAY have acted on the earlier attempt —
        # a retry (Temporal, double click) must never send it again: NON-retryable, so
        # Temporal stops asking (T-13 A1).
        raise McpCallActivityError(
            f"Lần gửi trước của {server_key}.{tool_name} không rõ kết quả — nền tảng không "
            "gửi lại; kiểm tra trên trang của hãng rồi xử lý tay.", reason="http",
            non_retryable=True)
    store._exec(
        connection,
        "UPDATE tool_invocations SET status = 'running', "
        "attempts = tool_invocations.attempts + 1, started_at = NOW(), "
        "finished_at = NULL, error_reason = NULL WHERE idempotency_key = ?",
        (key,),
    )
    return None


def _finish(
    store: Any, connection: Any, *, key: str, status: str,
    response_redacted: Any = None, error_reason: str | None = None,
    latency_ms: int | None = None, identity: Any = None,
    error_code: str | None = None, degraded: bool = False, pending: bool = False,
) -> None:
    """Close the ledger row. Parameterised; never interpolates the status.

    ``identity`` (O-6) records WHICH identity the call was made as — ``user`` (the
    requesting person, BYOT) or ``service`` (the platform, under a licensed grant)
    plus that identity's subject. Written on the SAME row as the outcome so no
    invocation can be audited without an answer to "who did this run as?".
    ``error_code`` / ``degraded`` / ``pending`` (a repeat follows: no ``finished_at``): run_faults.
    """
    store._exec(
        connection,
        "UPDATE tool_invocations SET status = ?, response_redacted = ?, "
        "error_reason = ?, error_code = ?, degraded = ?, latency_ms = ?, "
        "finished_at = CASE WHEN ?::boolean THEN NULL ELSE NOW() END, "
        "identity_kind = COALESCE(?, identity_kind), "
        "identity_sub = COALESCE(?, identity_sub), "
        "credential_id = COALESCE(?, credential_id), skill_id = COALESCE(?, skill_id) "
        "WHERE idempotency_key = ?",
        (status,
         store._json(response_redacted) if response_redacted is not None else None,
         error_reason, error_code, degraded, latency_ms, pending,
         getattr(identity, "kind", None), getattr(identity, "sub", None),
         getattr(identity, "credential_id", None), getattr(identity, "skill_id", None),
         key),
    )


def _require(inputs: dict, name: str) -> str:
    value = inputs.get(name)
    if not value or not isinstance(value, str):
        raise McpCallActivityError(f"Bước gọi công cụ thiếu tham số {name!r}.", reason="policy")
    return value


@register("mcp_call")
async def mcp_call(ctx: Any, **inputs: Any) -> dict:
    """Execute one registry tool call. See the module docstring for the ordering.

    Returns ``{"ok", "output", "idempotency_key", "server", "tool", "latency_ms",
    "delegation_level", "reused"}`` plus every key of ``output`` flattened in, so a
    downstream step can reference either ``${<step_id>.balance_days}`` or the flat
    ``${balance_days}`` form the workflow blackboard also honours.
    """
    from services.runtime.tools.mcp_client_hub import McpCallError, call_tool

    ctx = ctx if isinstance(ctx, dict) else {}
    store = ctx.get("store")
    if store is None:
        raise McpCallActivityError("Không có kết nối dữ liệu để ghi sổ gọi công cụ.", reason="policy")

    server_key = _require(inputs, "server")
    tool_name = _require(inputs, "tool")
    from .mcp_target import check_target  # R-6: a run-time pair ∈ allowed_targets, else no call
    check_target(inputs, server_key, tool_name)
    arguments = inputs.get("arguments") or {}
    if not isinstance(arguments, dict):
        raise McpCallActivityError("Tham số 'arguments' phải là một đối tượng.", reason="policy")
    from ..triggers.ticket_query import test_scoped_arguments  # TEST env: test tickets only
    arguments = test_scoped_arguments(arguments, effects=inputs.get("compiled_effects"))
    run_id = inputs.get("run_id") or ctx.get("run_id")
    step_id = inputs.get("step_id")
    # The SKILL USAGE is the activity's OWN step (a for_each item ``<id>[i]`` keeps ``<id>``),
    # never a caller-supplied ``usage_id``: it picks whose approval / owner PAT the call uses
    # (review P1-2; ``mcp_gate`` pins ``step_id`` to the step's own id).
    usage_id = str(step_id).split("[", 1)[0] if step_id else None
    # The RUN's tenant (the chain the engine stamped) wins; an input naming another tenant
    # is refused, never followed — it would resolve another tenant's server/credential
    # (senior review 2026-10-25; the activation gate refuses authored keys too).
    run_tenant = (ctx.get("vars") or {}).get("chain") or inputs.get("_tenant_id") or ""
    asked = inputs.get("tenant_id")
    if run_tenant and asked and str(asked) != str(run_tenant):
        raise McpCallActivityError(
            "Lời gọi công cụ nêu một đơn vị khác với đơn vị của lượt chạy.", reason="policy")
    tenant_id = run_tenant or asked or ""
    if not tenant_id:
        raise McpCallActivityError(
            "Không xác định được đơn vị (tenant) cho lời gọi công cụ.",
            reason="policy")
    # WHO this call runs as: the canonical run-actor door
    # (``session_runner_gate.resolve_run_actor``) knows both ctx shapes (in-process
    # ``ctx["inputs"]``, Temporal ``ctx["inputs"]["_inputs"]``); a bare ``ctx.get("initiator")``
    # left ``principal_sub`` / ``identity_sub`` NULL on the Temporal lane (O-6 E2E), and an
    # audit of a BYOT call must say WHOSE identity. ``initiator`` stays the last fallback.
    from ..session_runner_gate import resolve_run_actor

    principal_sub = resolve_run_actor(ctx) or (str(ctx.get("initiator") or "").strip() or None)
    # The vault is this activity's own door to secrets (as ``activities/api_fetch.py``).
    vault = ctx.get("vault")
    if vault is None:
        from ..session_vault import SessionVault

        vault = SessionVault()
    # The requesting person's token for ``token_strategy="user"``: threaded inputs first,
    # then the RUN-SCOPED vault slot the dispatch wrote (``tools/mcp_user_token``) — the run
    # row never carries a live credential; never logged or persisted here (OQ-8: unverified).
    # The identity the run acts as: the digital worker that owns the process (the step may
    # name it, else the run inputs the dispatch stamped): the vault's service-read identity
    # and the worker id a ``client_credentials`` secret is bound to.
    worker_id = (inputs.get("worker_id")
                 or (ctx.get("inputs") or {}).get("worker_id") or None)
    principal_token = inputs.get("principal_token") or ctx.get("principal_token")
    if not principal_token:
        from ..tools.mcp_user_token import load_user_token

        principal_token = load_user_token(
            vault, tenant_id=tenant_id, run_id=str(run_id or ""),
            worker_id=worker_id, store=store, actor=principal_sub)

    requested = str(inputs.get("idempotency") or IDEMPOTENCY_RUN_STEP)
    request_redacted = _redact(dict(arguments), tenant_id)

    with activity_connection(ctx, store) as connection:
        from ..tools.mcp_external_call import zone_lookup

        # T-13 A1: a WRITE (anything not compiled as a read) to the external zone is sent at
        # most once ACROSS attempts: it always takes the run/step key (never ``once:``) and
        # its claim is DURABLE (committed before the dial). A shared trial transaction
        # (``activity_uow``) is never committed piecemeal, so it keeps the legacy claim.
        external_write = (inputs.get("compiled_effects") != "read"
                          and zone_lookup(connection, tenant_id)(server_key) == "external")
        durable_claim = external_write and ctx.get("activity_uow") is None
        if requested == IDEMPOTENCY_NONE and not external_write:
            # Still ledgered (the audit row is not optional), under a key that cannot collapse calls.
            key = f"once:{uuid.uuid4().hex}"
        else:
            key = idempotency_key(run_id, step_id)
        hold_write_after_fault(  # a system fault earlier in the run: no write leaves (D-2)
            store, connection, tenant_id=tenant_id, run_id=run_id, server_key=server_key,
            tool_name=tool_name, compiled_effects=inputs.get("compiled_effects"), key=key,
            own_step=step_id, request=request_redacted, refuse=lambda m: McpCallActivityError(
                m, reason="policy", non_retryable=True))
        prior = _claim_or_reuse(
            store, connection, key=key, tenant_id=tenant_id, run_id=run_id,
            step_id=step_id, server_key=server_key, tool_name=tool_name,
            principal_sub=principal_sub, request_redacted=request_redacted,
            external_write=durable_claim,
        )
        if prior is not None:
            # Already done under this key ⇒ ZERO outbound calls. This is the
            # property that makes "approve twice" file one ticket.
            stored = prior.get("response_redacted")
            output = stored if isinstance(stored, dict) else {}
            logger.info(
                "mcp_call reuse server=%s tool=%s key=%s (no outbound call)",
                server_key, tool_name, key)
            return _result(
                output=output, key=key, server_key=server_key, tool_name=tool_name,
                latency_ms=int(prior.get("latency_ms") or 0),
                delegation_level=str(inputs.get("delegation_level") or ""),
                reused=True,
            )

        egress = None
        if inputs.get("compiled_effects") != "read":  # an external WRITE needs the guard ctx
            from ..tools.mcp_external_call import egress_context_for

            def _egress_audit(event_type: str, payload: dict) -> None:
                activity_audit(ctx, store, connection=connection, run_id=run_id,
                               actor=principal_sub, event_type=event_type,
                               tenant_id=tenant_id, payload=payload)

            egress = egress_context_for(
                connection, tenant_id=tenant_id, run_id=run_id,
                step_id=usage_id, audit=_egress_audit)
        from ..tools.mcp_approval_audit import approval_audit_fields, gating_approval
        gate = gating_approval(connection, run_id=run_id, step_id=usage_id)  # D-4, pre-dial
        if durable_claim:
            # T-13 A1: the claim outlives this attempt. Whatever happens after the dial (a
            # non-McpCallError fault, an activity timeout, a worker crash ⇒ rollback), the
            # next attempt finds ``running`` and refuses with outcome_unknown (0 sends).
            connection.commit()
        try:
            outcome = await call_tool(
                connection, tenant_id=tenant_id, server_key=server_key,
                tool_name=tool_name, arguments=arguments, idempotency_key=key,
                principal_token=principal_token, vault=vault,
                worker_id=worker_id, principal_sub=principal_sub,
                compiled_effects=inputs.get("compiled_effects"), step_config=inputs.get("_step_config"),
                # skill_owner_secret: the SKILL USAGE whose owner credential is used
                # (a for_each item ``<id>[i]`` keeps its usage id, step_for_each).
                run_id=run_id, usage_id=usage_id, egress=egress, absent_on=inputs.get("absent_on"),
                item_actor_sub=inputs.get("_item_actor_sub"), keep_items=inputs.get("keep_items"),
                redact_items=inputs.get("redact_items"), item_actor_fallback=inputs.get("_item_actor_fallback"))
        except McpCallError as exc:
            unknown = getattr(exc, "code", "") == OUTCOME_UNKNOWN
            from ..tools.mcp_soft_read import count_degraded, degrade_now, degraded_output
            degrade = degrade_now(inputs, exc.reason)  # the read op declared it: the run goes on
            ext = zone_lookup(connection, tenant_id)(server_key) == "external"  # T-12 zone
            _finish(store, connection, key=key, status="failed", degraded=degrade,
                    error_reason=OUTCOME_UNKNOWN if unknown else exc.reason,
                    error_code=exc.code or None, pending=not degrade and retry_pending(exc, ext))
            from ..tools.mcp_credential_gate import acting_identity  # T-5/T-7: would act as
            acting = acting_identity(connection, tenant_id=tenant_id, server_key=server_key,
                                     run_id=run_id, requester=principal_sub, step_id=usage_id)
            activity_audit(
                ctx, store, connection=connection, run_id=run_id,
                actor=principal_sub, event_type="tool.call.failed",
                tenant_id=tenant_id,
                payload={"server": server_key, "tool": tool_name,
                         "reason": exc.reason, "idempotency_key": key,
                         "worker_id": worker_id, "requester": principal_sub,
                         "acting_as": acting["acting_as"],
                         "token_strategy": acting["token_strategy"],
                         "degraded": degrade, **approval_audit_fields(gate)},
            )
            connection.commit()
            if degrade:
                count_degraded(exc.reason)  # after the ledger + audit commit: never a rolled-back try
                return _result(output=degraded_output(exc.reason), key=key, server_key=server_key,
                               tool_name=tool_name, latency_ms=0, reused=False,
                               delegation_level=str(inputs.get("delegation_level") or ""))
            from ..tools.mcp_person_pat import park_if_person_wait  # PAT / session: wait
            exc = await park_if_person_wait(exc, store, run_id=run_id, tenant_id=tenant_id,
                                            step_id=step_id, worker_id=worker_id) or exc
            # The message may quote upstream text: redacted for the step error, fail-closed.
            shown = _redact({"m": str(exc)}, tenant_id).get("m") or (
                f"Công cụ {server_key}.{tool_name} báo lỗi ({exc.reason}).")
            # A password sign-in, or a refused personal PAT (R-11 b): re-running cannot fix either.
            raise McpCallActivityError(str(shown), reason=exc.reason, code=exc.code,
                                       upstream_code=getattr(exc, "upstream_code", ""),
                                       non_retryable=ext or call_is_final(exc)) from exc

        response_redacted = ledger_output(inputs, outcome.output) or _redact(
            dict(outcome.output), tenant_id)
        _finish(store, connection, key=key, status="succeeded",
                response_redacted=response_redacted, latency_ms=outcome.latency_ms,
                identity=outcome.identity)
        activity_audit(
            ctx, store, connection=connection, run_id=run_id, actor=principal_sub,
            event_type="tool.call.succeeded", tenant_id=tenant_id,
            payload={"server": server_key, "tool": tool_name,
                     "idempotency_key": key,
                     "delegation_level": outcome.policy.delegation_level,
                     "policy_revision": outcome.policy.policy_revision,
                     "effects": outcome.policy.effects,
                     # O-6: which identity reached the company system, and who is
                     # accountable for it (the grant's accountable human when the
                     # platform's service identity was used).
                     "identity_kind": getattr(outcome.identity, "kind", None),
                     "identity_sub": getattr(outcome.identity, "sub", None),
                     "service_grant_id": getattr(outcome.identity, "grant_id", None),
                     # mcp-enabler T-5: who asked vs whose credential acted.
                     "requester": principal_sub,
                     "acting_as": getattr(outcome.identity, "sub", None),
                     "credential_id": getattr(outcome.identity, "credential_id", None),
                     "skill_id": getattr(outcome.identity, "skill_id", None),
                     "token_strategy": outcome.policy.token_strategy,
                     "worker_id": worker_id,
                     # mcp-external-gateway R-10: hash, approver, data classes, audience
                     **outcome.egress,  # approval_id/approved_by: gate, egress (D-4)
                     **approval_audit_fields(gate, outcome.egress),
                     "zone": outcome.policy.zone,
                     "response": response_redacted},
        )
        connection.commit()

    return _result(
        output=outcome.output, key=key, server_key=server_key, tool_name=tool_name,
        latency_ms=outcome.latency_ms,
        delegation_level=outcome.policy.delegation_level, reused=False,
    )


def _result(
    *, output: dict, key: str, server_key: str, tool_name: str, latency_ms: int,
    delegation_level: str, reused: bool,
) -> dict:
    """The activity's return shape.

    ``output``'s keys are flattened alongside the envelope so the DAG can bind
    ``${balance_days}`` directly; envelope names are prefixed/explicit enough that
    a tool output key cannot shadow one by accident — and if a tool ever did
    publish e.g. ``ok``, the envelope wins (it is applied last), which keeps the
    control fields trustworthy.
    """
    from ..tools.mcp_provenance import DATA_KEY, PROVENANCE_KEY, VENDOR_KEY, is_envelope

    if is_envelope(output):  # R-7: bind ${field} to the vendor data, keep the label beside it
        data = output.get(DATA_KEY)
        flat = {k: v for k, v in (data if isinstance(data, dict) else {}).items()
                if isinstance(k, str)}
        flat.update({PROVENANCE_KEY: output[PROVENANCE_KEY], VENDOR_KEY: output[VENDOR_KEY]})
    else:
        flat = {k: v for k, v in output.items() if isinstance(k, str)}
    return {
        **flat,
        "ok": True,
        "output": output,
        "idempotency_key": key,
        "server": server_key,
        "tool": tool_name,
        "latency_ms": latency_ms,
        "delegation_level": delegation_level,
        "reused": reused,
    }


__all__ = ["IDEMPOTENCY_NONE", "IDEMPOTENCY_RUN_STEP", "McpCallActivityError",
           "idempotency_key", "mcp_call"]
