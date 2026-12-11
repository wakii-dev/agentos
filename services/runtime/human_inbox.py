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

TASK_TYPES = ("otp_input", "captcha_solve", "manual_data_entry", "confirmation", "issue",
              "login_required")

#: The ONE predicate for "a person can still act on this task": pending AND its TTL has
#: not passed (``expires_at`` NULL = no TTL). A task whose TTL passed without going
#: through a waiter (``wait_for_task`` marks ``expired`` on ITS timeout; a chat
#: confirmation abandoned in the chat, a login notice nobody cleared) keeps
#: ``status='pending'`` in the row, so every list/act surface over the generic inbox
#: must use this predicate, not ``status='pending'`` alone (GitLab #1655). The row is not
#: rewritten here: ``chat_confirm.diagnose`` tells "expired" from "already consumed" by
#: ``status`` + ``expires_at``, and rewriting the status would turn every stale
#: confirmation into "already confirmed".
ACTIONABLE_SQL = "status = 'pending' AND (expires_at IS NULL OR expires_at > NOW())"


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
    run_id: str | None = None,
    step_id: str | None = None,
    assignee: str | None = None,
    source_system: str | None = None,
    wait_cause: str | None = None,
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

    ``run_id`` / ``step_id`` / ``assignee`` / ``source_system`` serve the BYOT login
    wait (``task_type='login_required'``, spec ``v3-teach-byot`` O-5): WHICH shift is
    parked, WHERE to resume it, WHO can clear it (only the person the run acts for —
    nobody else's login will do) and WHICH portal to log in to. They stay optional so
    every existing caller is unaffected, and each gets its own column for the reason
    spelled out above — see ``migrations/run_awaiting_login``. This function remains
    the ONE writer of ``human_tasks``; a second INSERT path is how the ``skill_id``
    break above went unnoticed.

    ``wait_cause`` (#3070) = WHICH sign-in clears a session wait (NULL = any live bearer of
    the assignee; ``broker_token`` = only a new company sign-in — ``mcp_person_session``).
    Its own column for the same reason: ``source_system`` stays the slot key.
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
                "step_seq, run_id, step_id, assignee, source_system, wait_cause, created_at, "
                "expires_at) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
                (task_id, task_type, title, description, Json(input_fields or []),
                 "pending", tenant_id, skill_id, worker_id, workflow_id,
                 recording_id, step_seq, run_id, step_id, assignee, source_system,
                 wait_cause, now, expires_at),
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


async def complete_task(task_id: str, response_data: dict, completed_by: str, store=None) -> bool:
    """Mark task completed and signal waiters. Returns whether THIS call did it.

    Uses WHERE status='pending' to prevent double-completion race, and now REPORTS
    that outcome instead of only logging it: a caller that acts on the completion
    (the BYOT login wait resumes a parked run — ``session_resume.resolve_login_wait``)
    must be able to tell "I cleared it" from "somebody already had", or two racing
    captures would both think they were the one who unblocked the shift. Existing
    callers ignore the value and are unaffected.
    """
    now = datetime.now(timezone.utc)
    completed = False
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
            completed = not hasattr(cur, 'rowcount') or (cur.rowcount or 0) > 0
            if not completed:
                logger.warning("complete_task: task %s already completed/expired", task_id)
    await bus.signal(f"task:{task_id}", response_data)
    return completed


def restate_task(store, task_id: str, *, description: str, wait_cause: str | None) -> bool:
    """A step parked AGAIN while its task is still pending (``session_resume.park_login_wait``):
    the newest refusal is the truth (#3070) — which sign-in clears the wait (``wait_cause``)
    and the sentence telling the person what to do move together. A no-op unless the cause
    changed; ``WHERE status='pending'`` — a completed task is untouched. Returns whether the
    row changed."""
    with store._conn() as c:  # noqa: SLF001 - runtime store boundary
        cur = store._exec(  # noqa: SLF001
            c,
            "UPDATE human_tasks SET wait_cause=%s, description=%s WHERE id=%s "
            "AND status='pending' AND wait_cause IS DISTINCT FROM %s",
            (wait_cause, description, task_id, wait_cause),
        )
    return (getattr(cur, "rowcount", 0) or 0) > 0


def cancel_run_tasks(store, run_id: str, *, task_types: tuple[str, ...], reason: str) -> list[str]:
    """Soft-close the PENDING tasks of ``run_id`` of ``task_types`` → ``cancelled``.

    For a run that reached a terminal status: nothing can resume it, so a notice still
    asking its person to act is a lie in the inbox (and, for a login wait, the next login
    would "resume" a finished shift — GitLab #1616). Soft state only (``status`` +
    ``response_data.reason`` + ``completed_at``), never a delete; the row stays for audit.
    Returns the ids it closed (``WHERE status='pending'`` — a completed task is untouched).
    """
    if not run_id or not task_types:
        return []
    from psycopg.types.json import Json
    with store._conn() as c:  # noqa: SLF001 - runtime store boundary
        rows = store._fetchall(  # noqa: SLF001
            c,
            "UPDATE human_tasks SET status='cancelled', response_data=%s, completed_at=%s "
            "WHERE run_id=%s AND status='pending' AND task_type = ANY(%s) RETURNING id",
            (Json({"reason": reason}), datetime.now(timezone.utc), run_id, list(task_types)),
        )
    return [dict(r)["id"] for r in rows or []]
