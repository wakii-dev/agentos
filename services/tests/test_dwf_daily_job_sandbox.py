"""Daily job workflows run inside the REAL Temporal sandbox (E2E-4 on kind).

``CredentialExpiryWorkflow`` / ``WorkflowOcrExpiryWorkflow`` computed the job day with
``ZoneInfo`` imported inside ``run``; the sandbox handed back a restricted proxy and
``astimezone`` raised ``TypeError`` — every daily tick failed its workflow task on kind,
so no owner-credential reminder/expiry ever ran. ``test_worker_workflows_sandbox`` only
*prepares* the workflows; this test EXECUTES them on a time-skipping server with the
default sandboxed runner and fake activities, and pins the day the activity receives.

Needs the Temporal time-skipping test server binary (cached locally, downloaded on first
run); unavailable ⇒ skip (same rule as ``test_workflow_failure_propagation``).
"""
from __future__ import annotations

import asyncio
from datetime import datetime
from zoneinfo import ZoneInfo

import pytest

from services.runtime.triggers import workflows as wfs


@pytest.mark.asyncio
@pytest.mark.parametrize("wf_cls, activity_name", [
    (wfs.CredentialExpiryWorkflow, wfs.CREDENTIAL_EXPIRY_ACTIVITY),
    (wfs.WorkflowOcrExpiryWorkflow, wfs.OCR_EXPIRY_ACTIVITY),
])
async def test_daily_job_workflow_runs_in_the_sandbox_and_passes_the_local_day(
        wf_cls, activity_name):
    from temporalio import activity
    from temporalio.worker import Worker
    from temporalio.testing import WorkflowEnvironment

    seen: list[str] = []

    @activity.defn(name=activity_name)
    async def _job(day: str) -> dict:
        seen.append(day)
        return {"day": day}

    try:
        env = await WorkflowEnvironment.start_time_skipping()
    except Exception as exc:  # pragma: no cover - offline / binary unavailable
        pytest.skip(f"time-skipping Temporal test server unavailable: {exc}")

    async with env:
        async with Worker(env.client, task_queue="tq-daily", workflows=[wf_cls],
                          activities=[_job]):
            now = await env.get_current_time()  # before: time skipping jumps after
            # A sandbox failure fails the workflow TASK (retried forever), never the
            # workflow — bound the wait so the regression shows as a timeout.
            result = await asyncio.wait_for(env.client.execute_workflow(
                wf_cls.run, id=f"daily-{activity_name}", task_queue="tq-daily"), 30)

    expected = now.astimezone(ZoneInfo(wfs.JOB_TIME_ZONE)).date().isoformat()
    assert seen == [expected]
    assert result == {"day": expected}
    datetime.fromisoformat(seen[0])  # a real ISO date, not a repr


def test_the_fixed_job_offset_is_the_tz_database_offset_all_year():
    zone = ZoneInfo(wfs.JOB_TIME_ZONE)
    for month in range(1, 13):
        assert datetime(2026, month, 15, tzinfo=zone).utcoffset() == wfs.JOB_UTC_OFFSET
