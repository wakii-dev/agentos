"""Shared builder for Temporal ``Schedule`` objects (config-sot, DRY).

Every scheduled-run registration site MUST go through :func:`build_scheduled_run_schedule`
so the resolved timezone is never dropped.

Root cause this centralises (bug: schedule fires 7h off):
    A ``ScheduleSpec(cron_expressions=[...])`` WITHOUT ``time_zone_name`` makes
    Temporal evaluate the cron in **UTC**. A user schedule of "17:00 Asia/Ho_Chi_Minh"
    (persisted correctly in the ``workflow_schedules.timezone`` column) therefore fired
    at 17:00 UTC == 00:00 VN (+7h). The three creation sites
    (``activate_flow._create_temporal_schedule``, ``routes_workflows.create_schedule``,
    ``routes_workflows._reconcile_temporal_mode_change``) each independently forgot to
    forward the timezone — the classic "same fix needed in N places" defect. Collapsing
    the ScheduleSpec/Schedule construction here guarantees a single, always-timezone-aware
    code path.
"""
from __future__ import annotations

import logging

logger = logging.getLogger(__name__)

# The bootstrap workflow every Schedule starts on each firing (mints a visible,
# tenant-stamped run row, then dispatches RunWorkflow with the correct arity).
SCHEDULED_RUN_WORKFLOW = "ScheduledRunWorkflow"
DEFAULT_TASK_QUEUE = "agentops-default"


def build_scheduled_run_schedule(
    *,
    workflow_id: str,
    cron: str,
    time_zone_name: str | None,
    action_run_id: str,
    default_inputs: dict | None = None,
    task_queue: str = DEFAULT_TASK_QUEUE,
    paused: bool = False,
):
    """Build a Temporal ``Schedule`` that fires ``ScheduledRunWorkflow`` in ``time_zone_name``.

    Args:
        workflow_id: workflow_def id passed as the first Schedule action arg.
        cron: 5-field cron expression (already validated upstream).
        time_zone_name: IANA zone (e.g. ``"Asia/Ho_Chi_Minh"``) the cron is evaluated in.
            A falsy value falls back to Temporal's default (UTC) — callers MUST pass the
            resolved schedule timezone so the cron does not silently drift.
        action_run_id: id for the started ``ScheduledRunWorkflow`` action.
        default_inputs: schedule payload (e.g. ``{department_scope, notify_on}``).
        task_queue: Temporal task queue (default ``agentops-default``).

    Returns:
        A ``temporalio.client.Schedule`` ready for ``client.create_schedule(id, schedule, ...)``.
    """
    try:
        # Lazy import: temporalio is only needed when a live client exists (mirrors the
        # existing lazy-import pattern at every call site — keeps import-time light).
        from temporalio.client import (
            Schedule,
            ScheduleActionStartWorkflow,
            ScheduleSpec,
            ScheduleState,
        )
    except Exception as exc:  # pragma: no cover - temporalio is a hard dep in prod
        logger.error(
            "build_scheduled_run_schedule: temporalio import failed for workflow %s: %s",
            workflow_id, exc)
        raise

    if not time_zone_name:
        # Fail-loud-ish signal: the whole point of this helper is to carry the timezone.
        # A missing tz is the exact bug we are guarding against, so make it visible.
        logger.warning(
            "build_scheduled_run_schedule: no time_zone_name for workflow %s — cron will "
            "be interpreted as UTC", workflow_id)

    return Schedule(
        action=ScheduleActionStartWorkflow(
            SCHEDULED_RUN_WORKFLOW,
            args=[workflow_id, default_inputs or {}],
            id=action_run_id,
            task_queue=task_queue,
        ),
        # FIXED: forward the resolved timezone so Temporal evaluates the cron in the
        # user's zone instead of UTC (root cause of the +7h drift).
        spec=ScheduleSpec(
            cron_expressions=[cron],
            time_zone_name=time_zone_name or None,
        ),
        state=ScheduleState(paused=paused),
    )


def apply_run_schedule_spec_update(schedule, *, cron, time_zone_name):
    """Mutate an EXISTING Temporal ``schedule`` IN PLACE for an in-place edit (the
    ``handle.update`` path), then return it for ``ScheduleUpdate(schedule=...)``.

    Sets the cron when provided AND — critically — ALWAYS forwards the timezone when
    provided. The update path previously set only ``cron_expressions`` and dropped
    ``time_zone_name``, so editing a schedule (or editing a pre-fix UTC schedule) left the
    live cron evaluated in UTC → the +7h drift persisted. Forwarding the resolved zone on
    every edit closes the update-path leak (same root cause as the create path)."""
    if cron:
        schedule.spec.cron_expressions = [cron]
    if time_zone_name:
        schedule.spec.time_zone_name = time_zone_name
    return schedule
