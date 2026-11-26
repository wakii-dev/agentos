"""``on_reject`` on the Temporal path (GitLab #2148) — the reject-side twin of ``on_approve``.

When an ``approval`` step is rejected and declares ``on_reject`` (DSL ``ApprovalBranch``:
``activity`` / ``inputs`` / ``capability``), the workflow runs that activity ONCE, then keeps
the existing semantics: the step still returns ``break`` and the run ends ``rejected``
(``run_outcome`` derives that from the ``approvals`` row, not from this activity).

Names an ``on_reject.inputs`` value can reference (resolved against the run vars + these):
``${_approval_decision.comment}`` / ``.decided_by`` / ``.reason_category`` / ``.reason_note`` /
``.status``; the same fields under the step id (``${s05_approval.comment}``); plus the reserved
kwargs ``_approval_decision`` (dict), ``_approval_id``, ``_run_id``, ``_inputs``, ``_capability``.

A failing reject-side activity never turns the rejection into a crash: the failure is logged and
recorded as ``vars_[step].on_reject_error`` (the run still ends rejected). Gated at the call site
by ``workflow.patched(ON_REJECT_PATCH)`` so in-flight runs replay their original commands.
"""
from __future__ import annotations

import logging
from datetime import timedelta
from typing import Any, Awaitable, Callable

from temporalio import workflow
from temporalio.exceptions import ActivityError

from .reject_steps import decision_vars  # noqa: F401 — re-exported for workflow.py (#2149)
from .workflow_resolve import _resolve
from .workflow_step_policy import is_cancellation

logger = logging.getLogger("agentos.workflow")

ON_REJECT_PATCH = "approval-on-reject-v1"
DECISION_FIELDS = ("status", "decided_by", "comment", "reason_category", "reason_note")


def decision_view(decision: Any) -> dict:
    """The decision fields an ``on_reject`` input may reference (missing ⇒ ``None``)."""
    src = decision if isinstance(decision, dict) else {}
    return {k: src.get(k) for k in DECISION_FIELDS}


def resolve_on_reject_call(on: dict, vars_: dict, *, step_id: str, run_id: str, inputs: dict,
                           approval_id: str, decision: Any) -> dict:
    """Pure: the activity kwargs for ``on`` (``on_reject``). Does not mutate ``vars_``."""
    view = decision_view(decision)
    scope = dict(vars_)
    step_vars = scope.get(step_id)
    scope[step_id] = {**(step_vars if isinstance(step_vars, dict) else {}), **view}
    scope["_approval_decision"] = view
    resolved = _resolve(on.get("inputs", {}), scope)
    resolved.setdefault("_run_id", run_id)
    resolved.setdefault("_inputs", inputs)
    resolved.setdefault("_approval_id", approval_id)
    resolved.setdefault("_approval_decision", view)
    if on.get("capability"):
        resolved.setdefault("_capability", on["capability"])
    return resolved


async def run_on_reject(
    on: dict, vars_: dict, *, step_id: str, run_id: str, inputs: dict, approval_id: str,
    decision: Any, activity_timeout: timedelta,
    pre_action_gate: Callable[[dict], Awaitable[str | None]],
) -> tuple[dict, str | None]:
    """Dispatch ``on_reject`` once. Returns ``(extra, ctl)``: ``extra`` is merged into the
    step's vars (``on_reject_result`` or ``on_reject_error``); ``ctl`` is a control signal
    from the risk gate (return it as-is) or ``None``."""
    try:
        resolved = resolve_on_reject_call(
            on, vars_, step_id=step_id, run_id=run_id, inputs=inputs,
            approval_id=approval_id, decision=decision)
        if on.get("capability"):
            ctl = await pre_action_gate({
                "id": step_id, "capability": on["capability"],
                "activity": on.get("activity"), "config": {}})
            if ctl is not None:
                return {}, ctl
        res = await workflow.execute_activity(
            on["activity"], resolved, start_to_close_timeout=activity_timeout)
        return {"on_reject_result": res}, None
    except ActivityError as exc:
        if is_cancellation(exc):   # one test with the run body's #2517 tail
            raise
        err = f"{type(exc.cause).__name__ if exc.cause else 'ActivityError'}: {exc.cause or exc}"
    except Exception as exc:  # noqa: BLE001 — a bad input ref must not undo the rejection
        err = f"{type(exc).__name__}: {exc}"
    logger.error("on_reject activity %s failed for step %s (run %s): %s",
                 on.get("activity"), step_id, run_id, err)
    return {"on_reject_error": err[:500]}, None
