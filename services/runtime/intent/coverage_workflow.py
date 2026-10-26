"""Workflow side of the intent-coverage refresh (TD-1963) — sandbox-pure.

Determinism: no clock, no I/O; the activity is named by STRING (same rule as
``triggers.workflows``) so the sandbox never imports :mod:`.coverage_job` and its DB
dependencies. ``test_capability_coverage_job`` pins the literal to the registered name.
"""
from __future__ import annotations

from datetime import timedelta

from temporalio import workflow
from temporalio.common import RetryPolicy

#: ``coverage_job.REFRESH_ACTIVITY`` (asserted equal in tests).
REFRESH_ACTIVITY = "refresh_intent_examples_missing"


@workflow.defn(name="IntentCoverageWorkflow")
class IntentCoverageWorkflow:
    """One tick: recompute ``agentos_intent_examples_missing`` for every tenant."""

    @workflow.run
    async def run(self) -> dict:
        return await workflow.execute_activity(
            REFRESH_ACTIVITY, start_to_close_timeout=timedelta(minutes=5),
            retry_policy=RetryPolicy(maximum_attempts=1))


COVERAGE_WORKFLOWS = [IntentCoverageWorkflow]

__all__ = ["COVERAGE_WORKFLOWS", "IntentCoverageWorkflow", "REFRESH_ACTIVITY"]
