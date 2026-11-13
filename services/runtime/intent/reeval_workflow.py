"""Workflow side of the router bake-off re-evaluation clock (spec T-22) — sandbox-pure.

Determinism: no clock, no I/O; the activity is named by STRING so the sandbox never
imports :mod:`.reeval_job` (DB, prometheus). ``test_r3_reeval`` pins the literal.
"""
from __future__ import annotations

from datetime import timedelta

from temporalio import workflow
from temporalio.common import RetryPolicy

#: ``reeval_job.REEVAL_ACTIVITY`` (asserted equal in tests).
REEVAL_ACTIVITY = "check_intent_bakeoff_due"


@workflow.defn(name="IntentBakeoffReevalWorkflow")
class IntentBakeoffReevalWorkflow:
    """One tick: is a fresh router bake-off due for any tenant? (gauge + log)."""

    @workflow.run
    async def run(self) -> dict:
        return await workflow.execute_activity(
            REEVAL_ACTIVITY, start_to_close_timeout=timedelta(minutes=5),
            retry_policy=RetryPolicy(maximum_attempts=1))


REEVAL_WORKFLOWS = [IntentBakeoffReevalWorkflow]

__all__ = ["REEVAL_ACTIVITY", "REEVAL_WORKFLOWS", "IntentBakeoffReevalWorkflow"]
