"""Who a scheduled firing acts for (spec v3-teach-byot O-3 + O-5).

``workflow.create_scheduled_run`` sits at its size ceiling, so the two identity
rules for a cron firing live here and that activity calls ONE function:

1. **Assignment gate (O-3)** — the schedule creator must still be allowed to run
   the workflow (``workers.membership.may_run_as_subject``, the same rule every
   other door uses). Not allowed ⇒ non-retryable ``WorkerNotAssigned``.
2. **BYOT stamp (O-5)** — the creator is written into the run inputs as the run's
   identity, so every session/token read acts for that person only
   (``session_runner_gate.stamp_schedule_actor``).
"""
from __future__ import annotations

from typing import Any


def apply_schedule_identity(store: Any, workflow_def_id: str, workflow_row: dict,
                            run_inputs: dict) -> dict:
    from temporalio.exceptions import ApplicationError

    from services.runtime.session_runner_gate import stamp_schedule_actor
    from services.runtime.workers.membership import may_run_as_subject

    decision = may_run_as_subject(
        store, subject_sub=str(workflow_row.get("created_by") or ""),
        subject_roles=(str(workflow_row.get("owner_role") or ""),),
        workflow_id=workflow_def_id)
    if not decision.allowed:
        raise ApplicationError(
            f"scheduled workflow {workflow_def_id}: {decision.reason}",
            type="WorkerNotAssigned", non_retryable=True)
    return stamp_schedule_actor(store, workflow_def_id, run_inputs)
