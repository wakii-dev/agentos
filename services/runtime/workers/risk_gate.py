"""Shared per-step RISK GATE — the ONE place both engines enforce risk gating.

Why this exists (MR-E / P1-1)
-----------------------------
The Temporal worker routes every generic-branch activity through
:meth:`WorkerRuntime.invoke`, whose steps 4-5 are the policy gate (deny-by-default
for ``sensitive``, the full pre-condition chain for ``risky_action``). The
in-process dev :class:`~services.runtime.executor.Executor`, by contrast, calls
the activity function DIRECTLY for the generic branch — so it ran NO gate at all.
That is a parity gap: a ``sensitive``/``risky_action`` worker was gated on prod
(Temporal) but un-gated on dev.

``resolve_spec_and_gate`` is the shared resolution + gate both engines call so the
verdict is identical:

  1. Resolve the worker :class:`Worker` for the step — by its declared
     ``capability`` first (the authoritative binding), else by ``find_by_activity``
     (v1 back-compat), else ``None``.
  2. If the resolved spec's ``risk_level`` is ``normal`` (or no spec resolved →
     treated as ``normal``, i.e. an unregistered/orchestration step) → return
     ``None`` (proceed; normal steps are NOT gated — unchanged behaviour).
  3. Otherwise reuse :class:`WorkerRuntime`'s OWN gate methods (``_evaluate_policy``
     + ``_enforce_risky_preconditions``) so the deny-by-default logic lives in
     exactly one place — return the blocked :class:`WorkerResult` or ``None``.

Fail-closed: a ``sensitive``/``risky_action`` step with no prior policy decision is
DENIED (deny-by-default), never self-allowed.
"""
from __future__ import annotations

import logging
from typing import Any

from services.runtime.workers.registry import WorkerRegistry, Worker
from services.runtime.workers.runtime import WorkerContext, WorkerResult, WorkerRuntime, _compute_invocation_id

logger = logging.getLogger("agentos.runtime.risk_gate")

_GATED_RISK = ("sensitive", "risky_action")


def resolve_spec(
    registry: WorkerRegistry,
    *,
    capability: str | None,
    activity_name: str | None,
) -> Worker | None:
    """Resolve the worker spec a step binds to.

    Capability is the authoritative binding (the step DECLARES it); the
    ``find_by_activity`` fallback preserves v1-template back-compat. Returns
    ``None`` when nothing matches — the caller treats that as an ungated
    (``normal``) orchestration step, exactly like the worker's
    ``workflow_runtime`` fallback.
    """
    if capability:
        specs = registry.find_by_capability(capability)
        if specs:
            return specs[0]
    if activity_name:
        return registry.find_by_activity(activity_name)
    return None


def gate_step(
    store: Any,
    spec: Worker,
    ctx: WorkerContext,
    inputs: dict[str, Any],
) -> WorkerResult | None:
    """Run the policy gate for a step whose resolved spec is sensitive/risky_action.

    Delegates to :class:`WorkerRuntime`'s gate methods so the deny-by-default logic
    is defined once (DRY). Returns a blocked :class:`WorkerResult` when the gate
    denies, else ``None`` (proceed).
    """
    risk_level = getattr(spec, "risk_level", "normal")
    if risk_level not in _GATED_RISK:
        return None

    invocation_id = _compute_invocation_id(ctx.run_id, ctx.task_id, ctx.attempt)
    runtime = WorkerRuntime(store=store)

    # FK ordering (mirrors WorkerRuntime._invoke_locked): record the worker_invocations
    # parent BEFORE _evaluate_policy persists into policy_decisions, so
    # policy_decisions_invocation_id_fkey holds. gate_step is the executor/approve
    # gate (executor._apply_risk_gate, incl. the on_approve dispatch) that BYPASSES
    # _invoke_locked — so it must record the invocation itself. PostgreSQL enforces
    # this FK; SQLite never did, which masked the bug. Guarded on ``store``: a
    # store-less gate has nowhere to persist and _evaluate_policy fails closed
    # without writing, so there is no child row that would need a parent.
    if store is not None:
        runtime._record_invocation_start(spec, ctx, invocation_id)  # noqa: SLF001

    # Pass the resolved step inputs so the policy engine can evaluate
    # input-targeting rules (e.g. high_value_approval_v1: invocation.input.amount).
    policy_result = runtime._evaluate_policy(spec, ctx, invocation_id, inputs)  # noqa: SLF001
    if policy_result is not None:
        return policy_result

    if risk_level == "risky_action":
        block = runtime._enforce_risky_preconditions(spec, ctx, inputs, invocation_id)  # noqa: SLF001
        if block is not None:
            return block
    return None


def resolve_spec_and_gate(
    registry: WorkerRegistry,
    store: Any,
    *,
    capability: str | None,
    activity_name: str | None,
    ctx: WorkerContext,
    inputs: dict[str, Any],
) -> WorkerResult | None:
    """Resolve the step's spec then gate it. Returns a blocked result or ``None``.

    The single call sites (dev Executor generic branch) use this so the gate
    verdict matches the Temporal worker (which gates via WorkerRuntime.invoke).

    P1-1-residual (fail-closed): a step that DECLARES a ``capability`` which resolves
    NO registered worker is BLOCKED (deny-by-default) — a declared capability that
    cannot be resolved cannot be risk-gated, so it must never silently run ungated. A
    step with NO declared capability is an orchestration/normal step and still returns
    ``None`` (unchanged — no over-gating).
    """
    spec = resolve_spec(registry, capability=capability, activity_name=activity_name)
    if spec is None:
        if capability:
            invocation_id = _compute_invocation_id(ctx.run_id, ctx.task_id, ctx.attempt)
            return WorkerResult(
                status="blocked", error_code="capability_unresolved",
                error_detail=(
                    f"capability {capability!r} resolved no registered worker — cannot "
                    f"risk-gate; register the capability or fix the team"),
                handoff_message=f"blocked: capability {capability!r} unresolved (fail-closed)",
                invocation_id=invocation_id,
            )
        return None  # no declared capability → orchestration/normal step, not gated
    return gate_step(store, spec, ctx, inputs)


__all__ = ["resolve_spec", "gate_step", "resolve_spec_and_gate"]
