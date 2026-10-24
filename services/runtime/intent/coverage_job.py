"""Periodic refresh of ``agentos_intent_examples_missing`` (TD-1963, spec R-1/R-2).

Before this, the gauge moved only when someone opened ``/capabilities/coverage`` or ran
the backfill CLI — an alert on "published workflow unreachable from chat" could sit on a
stale 0 for days. This gives it a clock with the SAME pattern as the daily platform jobs
(``triggers.daily_jobs``): a Temporal Schedule with a deterministic id (arming twice
updates the one schedule), ``overlap=SKIP``, firing :class:`.coverage_workflow.
IntentCoverageWorkflow`, whose one activity runs :func:`refresh_all` in the WORKER process
— the process that serves ``/metrics`` for the worker pod.

Read-only (one SELECT per tenant through :func:`.backfill.missing_examples`, the one
coverage query); a tenant that no longer has a published workflow is reset to 0 so its
series cannot stay stuck at the last value.
"""
from __future__ import annotations

import logging
from datetime import timedelta
from typing import Any

from temporalio import activity

from .coverage_workflow import REFRESH_ACTIVITY

logger = logging.getLogger("agentos.runtime.intent.coverage_job")

COVERAGE_WORKFLOW = "IntentCoverageWorkflow"  # = coverage_workflow class name
COVERAGE_SCHEDULE_ID = "job:intent-examples-coverage"
#: Cadence: frequent enough for an alert, one cheap SELECT per tenant per tick.
COVERAGE_EVERY = timedelta(minutes=15)

_REPORTED: set[str] = set()


def refresh_all(conn: Any) -> dict[str, int]:
    """``{tenant: missing}`` for every tenant with a published workflow; sets the gauge."""
    from .backfill import INTENT_EXAMPLES_MISSING, missing_examples, published_tenants

    out = {t: len(missing_examples(conn, tenant_id=t)) for t in published_tenants(conn)}
    for gone in sorted(_REPORTED - set(out)):
        INTENT_EXAMPLES_MISSING.labels(tenant=gone).set(0)
        out[gone] = 0
    _REPORTED.update(out)
    return out


@activity.defn(name=REFRESH_ACTIVITY)
async def refresh_intent_examples_missing() -> dict:
    from ..store import Store

    with Store()._conn() as conn:
        result = refresh_all(conn)
    logger.info("intent coverage refreshed: %s", result)
    return {"tenants": result}


def build_coverage_schedule(*, task_queue: str = "agentos-default"):
    from temporalio.client import (Schedule, ScheduleActionStartWorkflow,
                                   ScheduleIntervalSpec, ScheduleOverlapPolicy,
                                   SchedulePolicy, ScheduleSpec)

    return Schedule(
        action=ScheduleActionStartWorkflow(
            COVERAGE_WORKFLOW, id=f"{COVERAGE_SCHEDULE_ID}:run", task_queue=task_queue),
        spec=ScheduleSpec(intervals=[ScheduleIntervalSpec(every=COVERAGE_EVERY)]),
        policy=SchedulePolicy(overlap=ScheduleOverlapPolicy.SKIP))


async def arm_coverage_job(client: Any) -> str:
    """Create-or-update the coverage schedule (idempotent; called at worker boot)."""
    from temporalio.client import ScheduleAlreadyRunningError, ScheduleUpdate

    schedule = build_coverage_schedule()
    try:
        await client.create_schedule(COVERAGE_SCHEDULE_ID, schedule)
    except ScheduleAlreadyRunningError:
        await client.get_schedule_handle(COVERAGE_SCHEDULE_ID).update(
            lambda _inp: ScheduleUpdate(schedule=schedule))
    return COVERAGE_SCHEDULE_ID


COVERAGE_ACTIVITIES = [refresh_intent_examples_missing]

__all__ = ["COVERAGE_ACTIVITIES", "COVERAGE_EVERY", "COVERAGE_SCHEDULE_ID", "arm_coverage_job",
           "build_coverage_schedule", "refresh_all", "refresh_intent_examples_missing"]
