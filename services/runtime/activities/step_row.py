"""``record_step_row`` — the ``run_steps`` row of a step the workflow body runs itself.

Orchestration (rules §0). On Temporal a step's row is written by whatever runs it: the
activity wrapper (``worker_activities``), or a step-specific activity (approval,
governance, ``run_skill_spec``). A step-level ``for_each`` has neither — its children
``<id>[i]`` each get their row, the parent step only exists on the workflow blackboard.
The dev executor (``Executor._run_step``) and the golden fake engine DO write the
parent row, and every reader that rebuilds run state from rows
(``ai.chat_run_followup.blackboard``, ``_approval_options`` → ``approval_amendments.
suggested_values``) needs it (``${<parent>.groups}``). This activity writes it with the
dev executor's shape: ``step_started(run, step, type)`` then ``step_finished(status,
outputs | error)`` — ``step_started`` UPSERTs on ``(run_id, step_id)`` and
``step_finished`` is one UPDATE, so a Temporal retry rewrites the same row.

Registered explicitly in ``worker.py`` (a plain ``@activity.defn``, like
``start_handoff_run``), not through the ``register()`` ctx bridge — that bridge writes
a row of its own.
"""
from __future__ import annotations

from typing import Any

from temporalio import activity

ACTIVITY_NAME = "record_step_row"


def record_step_row(store: Any, run_id: str, step_id: str, step_type: str, status: str,
                    outputs: dict | None = None, error: str | None = None) -> int:
    """Write one finished step row (the dev executor's ``_run_step`` shape); its id."""
    sid = store.step_started(run_id, step_id, step_type)
    store.step_finished(sid, status, outputs=outputs, error=error)
    return sid


@activity.defn(name=ACTIVITY_NAME)
async def record_step_row_activity(run_id: str, step_id: str, step_type: str, status: str,
                                   outputs: dict | None = None,
                                   error: str | None = None) -> dict:
    """Temporal seam of :func:`record_step_row`."""
    from ..store import Store

    sid = record_step_row(Store(), run_id, step_id, step_type, status, outputs, error)
    return {"run_id": run_id, "step_id": step_id, "id": sid}
