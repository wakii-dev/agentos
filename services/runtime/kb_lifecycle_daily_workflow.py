"""KB lifecycle daily job — workflow side (spec kb-doc-faq-lifecycle R-14, D-8, BR-08).

Orchestration component of the harness. A Temporal Schedule ``kb-lifecycle-daily``
(cron + time zone from ``kb_lifecycle_setting``, armed at worker boot by
``activities.kb_lifecycle.arm_kb_lifecycle_job``) starts :class:`KbLifecycleDailyWorkflow`.
One run: :data:`PLAN_ACTIVITY` fixes the job DAY in the job's time zone and lists the
tenants; then, per tenant, every step of :data:`STEP_ACTIVITIES` runs in order. Each
step is an idempotent activity that writes its own ``kb_job_run`` row (outcome +
detail), so a second run the same day changes nothing and every run is logged.

A step that still fails after its retries is recorded and the NEXT step runs anyway:
the steps are independent and idempotent, so "expire today" must not wait on a broken
notification channel — and the next day's run picks up whatever was left.

Determinism: no clock, no I/O; activities are named by STRING so the sandbox never
imports the activity module (same rule as ``kb_ingest_workflow``); the literals are
asserted equal to the registered names in ``test_kb_lifecycle_job.py``.
"""
from __future__ import annotations

from datetime import timedelta
from typing import Any

from temporalio import workflow
from temporalio.common import RetryPolicy
from temporalio.exceptions import ActivityError

KB_LIFECYCLE_WORKFLOW = "KbLifecycleDailyWorkflow"
KB_LIFECYCLE_SCHEDULE_ID = "kb-lifecycle-daily"

PLAN_ACTIVITY = "kb_lifecycle_plan"
REGRESSION_REPLAY_ACTIVITY = "kb_lifecycle_regression_replay"
#: Order matters (BR-08): dates first (effective / expired), then due cutovers, then the
#: BR-06 scan on the resulting state, then reminders + quality checks enqueue messages,
#: and the next step delivers them. Then a dry-run conflict re-evaluation when the gate
#: rules changed (spec kb-learning-loop R-4) — it sends nothing and applies nothing.
#: Last, the regression replay (R-3): it asks the chatbot, so it runs on the day's
#: final state and never delays the steps that change data.
STEP_ACTIVITIES = (
    "kb_lifecycle_apply_dates",
    "kb_lifecycle_cutovers",
    "kb_lifecycle_scan",
    "kb_lifecycle_reminders",
    "kb_lifecycle_quality",
    "kb_lifecycle_notify",
    "kb_lifecycle_conflict_reconcile",
    REGRESSION_REPLAY_ACTIVITY,
)

STEP_TIMEOUT = timedelta(minutes=10)
#: Transient DB faults retry; a deterministic fault (bad payload, a contract not yet
#: implemented, a missing setting) fails at once and is recorded on its kb_job_run row.
STEP_RETRY = RetryPolicy(
    initial_interval=timedelta(seconds=5),
    backoff_coefficient=2.0,
    maximum_interval=timedelta(minutes=1),
    maximum_attempts=3,
    non_retryable_error_types=["ValueError", "KeyError", "LookupError",
                               "NotImplementedError", "PermissionError"],
)
#: The replay asks up to 300 questions, sequentially, through the chat door: its own
#: budget (the step stops itself at ``kb_regression_replay.TIME_BUDGET_S`` = 2.5 h).
STEP_TIMEOUTS = {REGRESSION_REPLAY_ACTIVITY: timedelta(hours=3)}


@workflow.defn(name=KB_LIFECYCLE_WORKFLOW)
class KbLifecycleDailyWorkflow:
    """One daily tick for every tenant that owns lifecycle documents."""

    @workflow.run
    async def run(self, payload: dict[str, Any] | None = None) -> dict[str, Any]:
        plan = await workflow.execute_activity(
            PLAN_ACTIVITY, payload or {}, start_to_close_timeout=STEP_TIMEOUT,
            retry_policy=STEP_RETRY)
        results: dict[str, Any] = {}
        payload = payload or {}
        # A Portal "chạy ngay" of the regression replay (R-3) runs ONE step for ONE
        # tenant on its queued run; the schedule's empty payload runs every step.
        only = payload.get("steps") or STEP_ACTIVITIES
        for tenant_id in plan["tenants"]:
            args = {"tenant_id": tenant_id, "day": plan["day"], "weekly": plan["weekly"]}
            if payload.get("regression_run_id"):
                args["regression_run_id"] = int(payload["regression_run_id"])
            steps: dict[str, Any] = {}
            for name in (s for s in STEP_ACTIVITIES if s in only):
                try:
                    steps[name] = await workflow.execute_activity(
                        name, args,
                        start_to_close_timeout=STEP_TIMEOUTS.get(name, STEP_TIMEOUT),
                        retry_policy=STEP_RETRY)
                except ActivityError as exc:
                    cause = type(exc.cause).__name__ if exc.cause else type(exc).__name__
                    workflow.logger.error("kb lifecycle %s failed for %s: %s",
                                          name, tenant_id, cause)
                    steps[name] = {"outcome": "failed", "error": cause}
            results[tenant_id] = steps
        return {"day": plan["day"], "weekly": plan["weekly"], "tenants": results}


KB_LIFECYCLE_WORKFLOWS = [KbLifecycleDailyWorkflow]

__all__ = ["KB_LIFECYCLE_SCHEDULE_ID", "KB_LIFECYCLE_WORKFLOW", "KB_LIFECYCLE_WORKFLOWS",
           "KbLifecycleDailyWorkflow", "PLAN_ACTIVITY", "REGRESSION_REPLAY_ACTIVITY",
           "STEP_ACTIVITIES", "STEP_RETRY", "STEP_TIMEOUT", "STEP_TIMEOUTS"]
