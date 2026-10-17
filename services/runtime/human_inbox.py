"""Human-in-the-loop task inbox — OTP, captcha, manual data entry, confirmation.

Stage 3 deliverable D7 — Worker Browser Recording (Phase B+C).
Uses bus.py signal/wait pattern with key namespace 'task:{task_id}'.
"""
from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timedelta, timezone
from uuid import uuid4

from .bus import bus

logger = logging.getLogger(__name__)

TASK_TYPES = ("otp_input", "captcha_solve", "manual_data_entry", "confirmation", "issue")


async def create_task(
    *,
    task_type: str,
    title: str,
    description: str = "",
    input_fields: list[dict] | None = None,
    timeout_seconds: int = 300,
    tenant_id: str,
    worker_id: str,
    skill_id: str | None = None,
    workflow_id: str | None = None,
    recording_id: str | None = None,
    step_seq: int | None = None,
    store=None,
) -> str:
    """Create a human task and persist to DB. Returns task_id.

    ``skill_id`` / ``workflow_id`` say WHAT is waiting: a taught step (OTP,
    captcha, manual entry — ``replay_engine``) carries the skill, a reported error
    against a whole process (``runtime/issues/notify``) carries the workflow. Both
    are optional and both are written to their OWN column — writing a workflow id
    into ``skill_id`` would be silent-wrong, since no FK would complain and every
    consumer joining ``skill_id → skills.id`` would then read it as a skill.

    Before this, the INSERT listed neither column while the v3 schema declared
    ``skill_id NOT NULL``, so EVERY call raised ``NotNullViolation`` — the whole
    HITL inbox was down on v3 (handoff lifecycle IR-L3, P1). The column is
    nullable now (``migrations/human_tasks``) and both ids are passed through.
    """
    task_id = f"htask_{uuid4().hex[:12]}"
    now = datetime.now(timezone.utc)
    expires_at = now + timedelta(seconds=timeout_seconds)

    if store:
        from psycopg.types.json import Json
        with store._conn() as c:
            store._exec(
                c,
                "INSERT INTO human_tasks (id, task_type, title, description, input_fields, "
                "status, tenant_id, skill_id, worker_id, workflow_id, recording_id, "
                "step_seq, created_at, expires_at) "
                "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
                (task_id, task_type, title, description, Json(input_fields or []),
                 "pending", tenant_id, skill_id, worker_id, workflow_id,
                 recording_id, step_seq, now, expires_at),
            )
    return task_id


async def wait_for_task(task_id: str, timeout_seconds: int = 300, store=None) -> dict:
    """Wait for human to complete task. Returns response_data or raises TimeoutError."""
    key = f"task:{task_id}"
    try:
        result = await asyncio.wait_for(
            bus.wait(key), timeout=timeout_seconds
        )
        return result
    except asyncio.TimeoutError:
        # Clean up bus future to prevent memory leak
        bus._futures.pop(key, None)
        # Mark expired in DB
        if store:
            with store._conn() as c:
                store._exec(
                    c,
                    "UPDATE human_tasks SET status='expired' WHERE id=%s AND status='pending'",
                    (task_id,),
                )
        raise TimeoutError(f"Human task {task_id} expired after {timeout_seconds}s")


async def complete_task(task_id: str, response_data: dict, completed_by: str, store=None) -> None:
    """Mark task completed and signal waiters.

    Uses WHERE status='pending' to prevent double-completion race.
    """
    now = datetime.now(timezone.utc)
    if store:
        from psycopg.types.json import Json
        with store._conn() as c:
            cur = store._exec(
                c,
                "UPDATE human_tasks SET status='completed', response_data=%s, "
                "completed_at=%s, completed_by=%s WHERE id=%s AND status='pending'",
                (Json(response_data), now, completed_by, task_id),
            )
            # If no row was updated, task was already completed/expired
            if hasattr(cur, 'rowcount') and cur.rowcount == 0:
                logger.warning("complete_task: task %s already completed/expired", task_id)
    await bus.signal(f"task:{task_id}", response_data)
