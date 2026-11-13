"""Shared pre_action audit emitter + risky_action BLOCK gate (W6 / OQ-3).

The ONE place both engines emit the ``worker.pre_action`` audit and decide the
risky_action block, so the verdict is IDENTICAL on the dev :class:`Executor` and the
prod Temporal engine (parity, mirroring ``workers.risk_gate``).

Why this exists (OQ-3)
----------------------
A ``risky_action`` worker (An Long ``resubmit.einvoice``; now An Đăng Bài
``publish.post``) MUST emit an ``worker.pre_action`` audit event BEFORE acting, and a
governance gate BLOCKS the side effect unless approved / pre_action-cleared. The
runtime precondition gate (:meth:`WorkerRuntime._enforce_risky_preconditions`)
REQUIRES a row of this audit type — but NOTHING wrote it in production:

  * the Temporal ``ai_generated`` (interpreter) path bypasses ``WorkerRuntime.invoke``
    entirely, so its risky precondition chain never ran → a composed risky publish
    could act UN-gated;
  * the generic activity path DID reach the gate, but the gate dead-BLOCKS on the
    missing audit because no production writer ever emitted it.

This module is that single production writer + gate. Determinism note: it does DB
I/O (``store.audit`` + an approvals read), so on Temporal it is invoked from inside
an ``@activity.defn`` (never the workflow sandbox). The dev Executor calls it
directly (it is already an async/DB context).

Gate semantics (fail-CLOSED)
----------------------------
1. Re-resolve the step's risk level from the registry (capability first, else
   worker_id). NOT ``risky_action`` → ``(risky=False, blocked=False)`` — no audit, no
   gate (a normal step is untouched).
2. Else EMIT the ``worker.pre_action`` audit (so the downstream runtime precondition
   is satisfiable), THEN require a human approval: an ``approved`` approval row on the
   run → cleared (``blocked=False``); none → ``blocked=True``. Emit-before-check
   matches the contract ("emits BEFORE acting") and is idempotent on a retry (a second
   audit row is harmless; it is not a second side effect).
"""
from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Any

logger = logging.getLogger("agentos.runtime.pre_action")

#: The audit ``event_type`` a risky_action step emits BEFORE acting. BOTH the emitter
#: here and the runtime gate (``WorkerRuntime._enforce_risky_preconditions``) key on
#: this exact literal — keep them in lockstep.
PRE_ACTION_EVENT_TYPE = "worker.pre_action"


@dataclass(frozen=True)
class PreActionVerdict:
    """The pre_action gate outcome both engines branch on."""

    risky: bool
    blocked: bool
    reason: str = ""
    event_type: str = PRE_ACTION_EVENT_TYPE


def evaluate_pre_action(
    store: Any,
    registry: Any,
    *,
    run_id: str | None,
    step_id: str,
    capability: str | None = None,
    worker_id: str | None = None,
    action: str | None = None,
) -> PreActionVerdict:
    """Emit the pre_action audit (if risky) + decide the block. The ONE shared
    implementation both engines call.

    Raises ``RuntimeError`` ONLY if the mandatory audit write fails for a genuinely
    risky step (fail-CLOSED — a risky action must never proceed without its audit).
    A normal step never raises. An approvals-read error fails CLOSED (blocked), not
    raised, so a transient DB hiccup blocks rather than crashes the run.
    """
    action = action or step_id

    # (0) Authoritatively re-resolve risk (the build-time marker is a routing hint;
    # this is the trust boundary). Capability first (the worker's own order), then id.
    spec = None
    if capability:
        specs = registry.find_by_capability(capability)
        spec = specs[0] if specs else None
    if spec is None and worker_id:
        spec = registry.lookup(worker_id)
    risk_level = getattr(spec, "risk_level", "normal") if spec is not None else "normal"

    if risk_level != "risky_action":
        return PreActionVerdict(risky=False, blocked=False)

    # (1) EMIT the pre_action audit FIRST (the production writer OQ-3 was missing).
    try:
        store.audit(
            run_id=run_id,
            event_type=PRE_ACTION_EVENT_TYPE,
            actor=worker_id or capability or "risky_action",
            payload={"step_id": step_id, "capability": capability or "",
                     "worker_id": worker_id or "", "action": action},
        )
    except Exception as exc:  # fail-CLOSED — no audit ⇒ the risky action cannot run.
        logger.error("pre_action audit emit FAILED (run=%s step=%s): %s",
                     run_id, step_id, exc)
        raise RuntimeError(
            f"pre_action audit emit failed for {step_id!r}: {exc}") from exc

    # (2) GATE: BLOCK unless a human approval cleared the run.
    approved = False
    try:
        with store._conn() as c:
            row = store._fetchone(
                c,
                "SELECT status FROM approvals WHERE run_id=? AND status='approved' "
                "LIMIT 1",
                (run_id,),
            )
        approved = row is not None
    except Exception as exc:  # noqa: BLE001 - a read error fails CLOSED (blocked).
        logger.warning("pre_action approval read failed (run=%s): %s — BLOCKING",
                       run_id, exc)
        approved = False

    if approved:
        return PreActionVerdict(risky=True, blocked=False, reason="pre_action_cleared")
    return PreActionVerdict(
        risky=True, blocked=True,
        reason="risky_action requires approval / pre_action clearance")


__all__ = ["PRE_ACTION_EVENT_TYPE", "PreActionVerdict", "evaluate_pre_action"]
