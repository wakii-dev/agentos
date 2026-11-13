"""The Temporal Schedule of a ticket trigger (T-5) — the poll's only clock.

Same shape as ``temporal_schedule.build_scheduled_run_schedule`` (the cron path),
with an INTERVAL spec instead of a cron (a 2–5 minute poll has no wall-clock meaning,
so no time zone) and ``overlap=SKIP``: a slow poll is never doubled by the next tick.
Schedule id is deterministic per ``(tenant, trigger_key)``, so arming twice updates
the one schedule instead of adding a second poller.
"""
from __future__ import annotations

import logging
from datetime import timedelta
from typing import Any

from ..temporal_schedule import DEFAULT_TASK_QUEUE
from .ticket_poll import register_ticket_trigger

logger = logging.getLogger("agentos.runtime.triggers.ticket_schedule")

TICKET_POLL_WORKFLOW = "TicketPollWorkflow"


def schedule_id(tenant_id: str, trigger_key: str) -> str:
    return f"tpoll:{tenant_id}:{trigger_key}"


def build_ticket_poll_schedule(*, tenant_id: str, trigger_key: str, interval_s: int,
                               task_queue: str = DEFAULT_TASK_QUEUE, paused: bool = False):
    """A ``Schedule`` firing ``TicketPollWorkflow(tenant_id, trigger_key)`` every interval."""
    from temporalio.client import (Schedule, ScheduleActionStartWorkflow,
                                   ScheduleIntervalSpec, ScheduleOverlapPolicy,
                                   SchedulePolicy, ScheduleSpec, ScheduleState)

    return Schedule(
        action=ScheduleActionStartWorkflow(
            TICKET_POLL_WORKFLOW, args=[tenant_id, trigger_key],
            id=f"tpoll-run:{tenant_id}:{trigger_key}", task_queue=task_queue),
        spec=ScheduleSpec(intervals=[ScheduleIntervalSpec(every=timedelta(seconds=interval_s))]),
        policy=SchedulePolicy(overlap=ScheduleOverlapPolicy.SKIP),
        state=ScheduleState(paused=paused),
    )


async def create_or_update_schedule(client: Any, sid: str, schedule: Any) -> str:
    """Create ``sid`` or replace its definition — never a second schedule (idempotent).
    Returns ``"created"`` / ``"updated"``."""
    from temporalio.client import ScheduleAlreadyRunningError, ScheduleUpdate

    try:
        await client.create_schedule(sid, schedule)
        return "created"
    except ScheduleAlreadyRunningError:
        await client.get_schedule_handle(sid).update(
            lambda _inp: ScheduleUpdate(schedule=schedule))
        logger.info("schedule %s updated", sid)
        return "updated"


async def delete_schedule(client: Any, sid: str) -> bool:
    """Delete ``sid``; an already-absent schedule is success (``False``). Other errors raise."""
    from temporalio.service import RPCError, RPCStatusCode

    try:
        await client.get_schedule_handle(sid).delete()
        return True
    except RPCError as exc:
        if exc.status == RPCStatusCode.NOT_FOUND:
            return False
        raise


async def arm_ticket_trigger(client: Any, store: Any, *, workflow_id: str,
                             trigger: dict[str, Any], index: int = 0) -> str:
    """Register the cursor row and create-or-update its Schedule. Returns the schedule id.

    Called by ``arming.sync_workflow_triggers`` (the one arming path) for every ticket
    trigger declared in a PUBLISHED workflow's definition.
    """
    reg = register_ticket_trigger(store, workflow_id=workflow_id, trigger=trigger, index=index)
    sid = schedule_id(reg["tenant_id"], reg["trigger_key"])
    schedule = build_ticket_poll_schedule(tenant_id=reg["tenant_id"],
                                          trigger_key=reg["trigger_key"],
                                          interval_s=reg["interval_s"])
    await create_or_update_schedule(client, sid, schedule)
    return sid


__all__ = ["TICKET_POLL_WORKFLOW", "arm_ticket_trigger", "build_ticket_poll_schedule",
           "create_or_update_schedule", "delete_schedule", "schedule_id"]
