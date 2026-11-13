"""Daily platform jobs on the Temporal clock — owner-credential expiry + 7-day reminder,
and (factory S2b) the expiry of workflow OCR page images (``workflow_ocr``).

Integration request of the C-portal slice (mcp-enabler R-6): the job body is
``tools.mcp_credentials_jobs.run_credential_expiry_job(conn)`` (writers own every DB
change, the canonical sender ``notifications.service.send_text`` sends). This module
only gives it a clock, with the SAME pattern as the ticket poll (``ticket_schedule``):

* a Temporal Schedule (cron ``0 8 * * *`` in ``Asia/Ho_Chi_Minh``, ``overlap=SKIP``,
  deterministic id ⇒ arming twice updates the one schedule);
* ``triggers.workflows.CredentialExpiryWorkflow`` (sandbox-pure module) computes the calendar DAY from ``workflow.now()`` (in the
  workflow, deterministic) and runs one activity;
* the activity CLAIMS ``(job, day)`` in ``scheduled_job_days`` (own transaction, committed
  BEFORE the job runs) — a second firing the same day is a no-op. The claim is never
  released, so a job that fails mid-way is not re-run that day: delivery stays
  at-most-once, as the job's writers intend (a lapsed row is still expired the next day).
"""
from __future__ import annotations

import logging
from datetime import date
from typing import Any

from temporalio import activity

from ..migrations.trigger_cursor import TABLE_JOB_DAYS

logger = logging.getLogger("agentos.runtime.triggers.daily_jobs")

CREDENTIAL_EXPIRY_JOB = "mcp_credential_expiry"
CREDENTIAL_EXPIRY_ACTIVITY = "run_credential_expiry_daily"
CREDENTIAL_EXPIRY_WORKFLOW = "CredentialExpiryWorkflow"  # = triggers.workflows class name
CREDENTIAL_EXPIRY_SCHEDULE_ID = "job:mcp-credential-expiry"
CREDENTIAL_EXPIRY_CRON = "0 8 * * *"
JOB_TIME_ZONE = "Asia/Ho_Chi_Minh"
OCR_EXPIRY_JOB = "workflow_ocr_expiry"
OCR_EXPIRY_ACTIVITY = "run_workflow_ocr_expiry_daily"
OCR_EXPIRY_WORKFLOW = "WorkflowOcrExpiryWorkflow"  # = triggers.workflows class name
OCR_EXPIRY_SCHEDULE_ID = "job:workflow-ocr-expiry"
OCR_EXPIRY_CRON = "30 2 * * *"  # quiet hour, after the day changes in the job zone


def claim_day(store: Any, job: str, day: str) -> bool:
    """``True`` exactly once per ``(job, day)`` (committed before the caller proceeds)."""
    with store._conn() as conn:
        row = store._fetchone(
            conn, f"INSERT INTO {TABLE_JOB_DAYS} (job_name, job_day) VALUES (%s, %s) "
                  "ON CONFLICT (job_name, job_day) DO NOTHING RETURNING job_name",
            (job, date.fromisoformat(day)))
    return row is not None


def run_credential_expiry_for_day(store: Any, day: str) -> dict[str, Any]:
    """Claim the day, then run the job once. Store-injectable for tests."""
    from ..tools.mcp_credentials_jobs import run_credential_expiry_job

    if not claim_day(store, CREDENTIAL_EXPIRY_JOB, day):
        logger.info("credential expiry job already ran on %s — skipped", day)
        return {"day": day, "skipped": "already_ran"}
    with store._conn() as conn:
        result = run_credential_expiry_job(conn)
    with store._conn() as conn:
        store._exec(conn, f"UPDATE {TABLE_JOB_DAYS} SET result = %s "
                          "WHERE job_name = %s AND job_day = %s",
                    (store._json(result), CREDENTIAL_EXPIRY_JOB, date.fromisoformat(day)))
    return {"day": day, **result}


def run_ocr_expiry_for_day(store: Any, day: str, *, client: Any = None) -> dict[str, Any]:
    """Claim the day, then run the ONE retention sweep once: workflow OCR page images,
    uploads and run outputs (``artifact_retention.expire_all``, factory GOV2) and feedback
    attachments (platform-feedback R-16), each independent. ``job_days.result`` records
    every sweep's outcome (``sweeps``: ok / error) even when one failed; the failure is
    then re-raised (the day stays claimed — visible, not retried)."""
    from ..artifact_retention import RetentionSweepError, expire_all

    if not claim_day(store, OCR_EXPIRY_JOB, day):
        logger.info("workflow ocr expiry already ran on %s — skipped", day)
        return {"day": day, "skipped": "already_ran"}
    failure: RetentionSweepError | None = None
    try:
        result = expire_all(store, client=client)
    except RetentionSweepError as exc:  # record what DID run, then stay visibly failed
        result, failure = exc.result, exc
    with store._conn() as conn:
        store._exec(conn, f"UPDATE {TABLE_JOB_DAYS} SET result = %s "
                          "WHERE job_name = %s AND job_day = %s",
                    (store._json(result), OCR_EXPIRY_JOB, date.fromisoformat(day)))
    if failure is not None:
        raise failure
    return {"day": day, **result}


@activity.defn(name=OCR_EXPIRY_ACTIVITY)
async def run_workflow_ocr_expiry_daily(day: str) -> dict:
    import asyncio

    from ..store import Store

    return await asyncio.to_thread(run_ocr_expiry_for_day, Store(), day)


@activity.defn(name=CREDENTIAL_EXPIRY_ACTIVITY)
async def run_credential_expiry_daily(day: str) -> dict:
    from ..store import Store

    return run_credential_expiry_for_day(Store(), day)


def _daily_schedule(workflow_name: str, schedule_id: str, cron: str, task_queue: str):
    from temporalio.client import (Schedule, ScheduleActionStartWorkflow,
                                   ScheduleOverlapPolicy, SchedulePolicy, ScheduleSpec)

    return Schedule(
        action=ScheduleActionStartWorkflow(workflow_name, id=f"{schedule_id}:run",
                                           task_queue=task_queue),
        spec=ScheduleSpec(cron_expressions=[cron], time_zone_name=JOB_TIME_ZONE),
        policy=SchedulePolicy(overlap=ScheduleOverlapPolicy.SKIP))


def build_credential_expiry_schedule(*, task_queue: str = "agentos-default"):
    return _daily_schedule(CREDENTIAL_EXPIRY_WORKFLOW, CREDENTIAL_EXPIRY_SCHEDULE_ID,
                           CREDENTIAL_EXPIRY_CRON, task_queue)


def build_ocr_expiry_schedule(*, task_queue: str = "agentos-default"):
    return _daily_schedule(OCR_EXPIRY_WORKFLOW, OCR_EXPIRY_SCHEDULE_ID, OCR_EXPIRY_CRON,
                           task_queue)


async def arm_daily_jobs(client: Any) -> list[str]:
    """Create-or-update every platform job schedule (idempotent; called at worker boot):
    the daily jobs + the vendor token refresh tick (mcp-external-gateway T-8 IR-4)."""
    from temporalio.client import ScheduleAlreadyRunningError, ScheduleUpdate

    from ..tools.vendor_oauth_worker import REFRESH_SCHEDULE_ID, build_refresh_schedule

    armed = []
    for schedule_id, schedule in ((CREDENTIAL_EXPIRY_SCHEDULE_ID,
                                   build_credential_expiry_schedule()),
                                  (OCR_EXPIRY_SCHEDULE_ID, build_ocr_expiry_schedule()),
                                  (REFRESH_SCHEDULE_ID, build_refresh_schedule())):
        try:
            await client.create_schedule(schedule_id, schedule)
        except ScheduleAlreadyRunningError:
            await client.get_schedule_handle(schedule_id).update(
                lambda _inp, s=schedule: ScheduleUpdate(schedule=s))
        armed.append(schedule_id)
    return armed


DAILY_JOB_ACTIVITIES = [run_credential_expiry_daily, run_workflow_ocr_expiry_daily]

__all__ = ["CREDENTIAL_EXPIRY_SCHEDULE_ID", "DAILY_JOB_ACTIVITIES", "OCR_EXPIRY_SCHEDULE_ID",
           "build_ocr_expiry_schedule", "run_ocr_expiry_for_day", "run_workflow_ocr_expiry_daily", "arm_daily_jobs", "build_credential_expiry_schedule",
           "claim_day", "run_credential_expiry_daily", "run_credential_expiry_for_day"]
