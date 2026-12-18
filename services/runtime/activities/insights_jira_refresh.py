"""Refresh of the Jira status behind the ticket dashboard — activity + schedule (spec
insights-ticket-dashboard §Design 10, #3387).

The one activity of :class:`..insights_jira_refresh_workflow.InsightsJiraRefreshWorkflow` runs
:func:`..insights_jira_store.refresh_once` in the worker process (off the event loop: the read
of Jira is synchronous) and counts the pass: ``agentos_insights_jira_refresh_total{outcome}`` —
``ok`` | ``partial`` (a department failed, the others were saved) | ``error`` (the pass raised;
Temporal retries once) — and ``agentos_insights_jira_refresh_seconds``. Only counts are logged,
never a ticket key or title.

The schedule (``insights-jira-refresh``) follows ``intent.coverage_job``: deterministic id,
create-or-update at worker boot (idempotent), every :data:`REFRESH_EVERY`, ``overlap=SKIP``.
Registered in ``services/runtime/worker.py``.
"""
from __future__ import annotations

import asyncio
import logging
import time
from datetime import datetime, timezone
from typing import Any

from prometheus_client import Counter, Histogram
from temporalio import activity

from .. import insights_jira_store as jstore
from ..insights_jira_refresh_workflow import (
    INSIGHTS_JIRA_REFRESH_SCHEDULE_ID, INSIGHTS_JIRA_REFRESH_WORKFLOW, REFRESH_ACTIVITY,
    REFRESH_EVERY,
)

logger = logging.getLogger("agentos.runtime.activities.insights_jira_refresh")

OUTCOMES = ("ok", "partial", "error")

TOTAL = Counter("agentos_insights_jira_refresh_total",
                "Passes of the background refresh of the dashboard's Jira status, by outcome "
                "(ok, partial, error)", ["outcome"])
SECONDS = Histogram("agentos_insights_jira_refresh_seconds",
                    "Wall time of one pass of the Jira status refresh",
                    buckets=(1, 5, 15, 30, 60, 120, 300, 540, 900))


def run_refresh(store: Any | None = None, now: datetime | None = None) -> dict[str, Any]:
    """One pass (sync). Counts it, then returns the counts of what it did; a pass that raises is
    counted ``error`` and re-raised for Temporal's retry."""
    started = time.perf_counter()
    try:
        if store is None:
            from ..store import Store

            store = Store()
        done = jstore.refresh_once(store, now or datetime.now(timezone.utc))
    except Exception:
        TOTAL.labels("error").inc()
        SECONDS.observe(time.perf_counter() - started)
        logger.exception("insights jira refresh pass failed")
        raise
    outcome = "partial" if done.failed_departments else "ok"
    TOTAL.labels(outcome).inc()
    SECONDS.observe(time.perf_counter() - started)
    logger.info("insights jira refresh %s: read=%d errors=%d skipped=%d failed=%s", outcome,
                done.read, done.errors, done.skipped, list(done.failed_departments))
    return {"outcome": outcome, "read": done.read, "errors": done.errors,
            "skipped": done.skipped, "failed_departments": list(done.failed_departments)}


@activity.defn(name=REFRESH_ACTIVITY)
async def insights_jira_refresh() -> dict:
    return await asyncio.to_thread(run_refresh)


INSIGHTS_JIRA_REFRESH_ACTIVITIES = [insights_jira_refresh]
#: The worker registers both from this one module (keeps worker.py inside its size budget).
from ..insights_jira_refresh_workflow import INSIGHTS_JIRA_REFRESH_WORKFLOWS  # noqa: E402,F401


# ── schedule ─────────────────────────────────────────────────────────────────


def build_refresh_schedule(*, task_queue: str = "agentos-default"):
    from temporalio.client import (Schedule, ScheduleActionStartWorkflow,
                                   ScheduleIntervalSpec, ScheduleOverlapPolicy,
                                   SchedulePolicy, ScheduleSpec)

    return Schedule(
        action=ScheduleActionStartWorkflow(
            INSIGHTS_JIRA_REFRESH_WORKFLOW, id=f"{INSIGHTS_JIRA_REFRESH_SCHEDULE_ID}:run",
            task_queue=task_queue),
        spec=ScheduleSpec(intervals=[ScheduleIntervalSpec(every=REFRESH_EVERY)]),
        policy=SchedulePolicy(overlap=ScheduleOverlapPolicy.SKIP))


async def arm_insights_jira_refresh(client: Any) -> str:
    """Create-or-update ``insights-jira-refresh`` (idempotent; called at worker boot)."""
    from temporalio.client import ScheduleAlreadyRunningError, ScheduleUpdate

    schedule = build_refresh_schedule()
    try:
        await client.create_schedule(INSIGHTS_JIRA_REFRESH_SCHEDULE_ID, schedule)
    except ScheduleAlreadyRunningError:
        await client.get_schedule_handle(INSIGHTS_JIRA_REFRESH_SCHEDULE_ID).update(
            lambda _inp: ScheduleUpdate(schedule=schedule))
    return INSIGHTS_JIRA_REFRESH_SCHEDULE_ID


__all__ = ["INSIGHTS_JIRA_REFRESH_ACTIVITIES", "INSIGHTS_JIRA_REFRESH_WORKFLOWS", "OUTCOMES",
           "arm_insights_jira_refresh", "build_refresh_schedule", "insights_jira_refresh", "run_refresh"]
