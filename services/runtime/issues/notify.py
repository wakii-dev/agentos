"""Closing the loop with the two people an issue involves (R-23).

Two directions, one module:

**Owner ←** :func:`open_owner_task` puts "fix this reported error" into the
carried human-task inbox (``task_type="issue"``) so it appears beside the OTP /
captcha / manual-entry tasks the owner already answers — R-23's "human task
catalog «issue»". No second inbox table is minted.

**Reporter →** :func:`notify_reporter` closes the loop back to whoever reported
it ("đóng vòng thông báo người báo"). Today that is an IN-APP loop: a durable
``issue.reporter_notified`` audit row plus a counter, which is what
``GET /issues?mine=true`` renders. The FPT Chat / Cowork push is another task's
client (IR-L5): it replaces the BODY of this one function, with no call-site and
no signature change — the seam exists precisely so the push does not become a
second notification path.
"""
from __future__ import annotations

import logging
from typing import Any

from . import ISSUE_TASK_TIMEOUT_SECONDS, ISSUE_TASK_TYPE, count

logger = logging.getLogger("agentos.runtime.issues.notify")

#: Events the reporter is told about. Kept a closed set so a typo cannot create a
#: notification class nobody renders.
REPORTER_EVENTS = ("received", "triaged", "fixing", "fixed", "rejected", "closed")

_STATUS_TO_EVENT = {
    "open": "received", "triaged": "triaged", "fixing": "fixing",
    "fixed": "fixed", "rejected": "rejected", "closed": "closed",
}

_MESSAGES = {
    "received": "Đã nhận báo sai của anh chị. Người phụ trách sẽ xem và phản hồi.",
    "triaged": "Báo sai của anh chị đã được phân loại và đang chờ xử lý.",
    "fixing": "Người phụ trách đang sửa theo báo sai của anh chị.",
    "fixed": "Đã sửa theo báo sai của anh chị — bản mới đã phát hành.",
    "rejected": "Báo sai của anh chị được xem là không phải lỗi; xem ghi chú xử lý.",
    "closed": "Báo sai của anh chị đã được đóng.",
}


def event_for_status(status: str) -> str | None:
    """The reporter-facing event for an issue status (``None`` = nothing to say)."""
    return _STATUS_TO_EVENT.get(status)


async def open_owner_task(store, issue: dict, *, tenant_id: str) -> str | None:
    """Create the owner's "fix this" inbox task; return its id or ``None``.

    Both kinds of report mint a task now: one against a taught step carries the
    ``skill_id``, one against a whole process carries only the ``workflow_id``,
    and each id goes to its OWN column (``migrations/human_tasks``, IR-L3). The
    earlier version of this function could do neither — ``human_tasks.skill_id``
    was ``NOT NULL`` while ``human_inbox.create_task`` never wrote it, so every
    call raised ``NotNullViolation``; it contained that by skipping and counting.

    Still returns ``None`` (and counts it) if the inbox writer rejects the row:
    the ISSUE is already committed and is returned to the reporter, the owner sees
    the work through ``GET /issues?owner=true``, and the gap is countable. Losing
    the report because the inbox failed would be the worse failure.
    """
    from ..human_inbox import create_task
    title = f"Sửa báo sai: {(issue.get('description') or '').strip()[:120]}"
    try:
        task_id = await create_task(
            task_type=ISSUE_TASK_TYPE,
            title=title,
            description=(issue.get("expected") or "").strip(),
            # Pointers only — the inbox renders a deep link, it does not carry
            # evidence.
            input_fields=[{"name": "issue_id", "type": "string",
                           "value": issue.get("issue_id")},
                          {"name": "workflow_id", "type": "string",
                           "value": issue.get("workflow_id")},
                          {"name": "step_id", "type": "string",
                           "value": issue.get("step_id")}],
            timeout_seconds=ISSUE_TASK_TIMEOUT_SECONDS,
            tenant_id=tenant_id,
            worker_id=None,
            # WHAT is waiting, in its own column — never the workflow id squeezed
            # into skill_id (no FK would complain and every consumer joining
            # skill_id → skills.id would read it as a skill).
            skill_id=issue.get("skill_id") or None,
            workflow_id=issue.get("workflow_id") or None,
            store=store,
        )
    except Exception:  # noqa: BLE001 — the report must survive an inbox fault
        logger.warning(
            "issue %s: human_inbox.create_task failed; the issue is kept and "
            "visible via GET /issues?owner=true", issue.get("issue_id"),
            exc_info=True)
        count("agentos_issue_task_failed_total",
              "Issue owner-tasks the inbox writer rejected", reason="inbox_write")
        return None
    count("agentos_issue_task_opened_total", "Issue owner-tasks created")
    return task_id


def notify_reporter(store, issue: dict, *, event: str, tenant_id: str,
                    actor_sub: str = "system") -> dict:
    """Tell the reporter where their report stands. Best-effort, never raises.

    Durable by design: the notification is an ``audit_events`` row, so "the
    reporter was told" survives a restart and is auditable — a fire-and-forget
    push would leave no evidence that the loop actually closed.
    """
    if event not in REPORTER_EVENTS:
        raise ValueError(f"unknown reporter event {event!r}; expected {REPORTER_EVENTS}")
    payload: dict[str, Any] = {
        "issue_id": issue.get("issue_id"),
        "reporter_sub": issue.get("reporter_sub"),
        "event": event,
        "status": issue.get("status"),
        "message": _MESSAGES[event],
        "workflow_id": issue.get("workflow_id"),
        "fixed_in_version_id": issue.get("fixed_in_version_id"),
        # IR-L5: the out-of-app channel (FPT Chat / Cowork) has not shipped yet.
        # Saying so in the row keeps "notified" from reading as "pushed".
        "channel": "in_app",
    }
    try:
        store.audit(event_type="issue.reporter_notified", actor=actor_sub,
                    tenant_id=tenant_id, payload=payload)
        count("agentos_issue_reporter_notified_total",
              "Reporter notifications emitted", event=event)
    except Exception:  # noqa: BLE001 — a failed notification must not fail the fix
        logger.warning("issue %s: reporter notification (%s) failed",
                       issue.get("issue_id"), event, exc_info=True)
        count("agentos_issue_reporter_notify_failed_total",
              "Reporter notifications that could not be recorded")
        return {**payload, "recorded": False}
    return {**payload, "recorded": True}


def reporter_notifications(store, tenant_id: str, issue_id: str) -> list[dict]:
    """Every notification already sent for an issue, oldest first.

    Read back from the audit log — the same row :func:`notify_reporter` wrote —
    so the reporter's timeline has ONE source and cannot disagree with the audit.
    """
    with store._conn() as c:
        rows = store._fetchall(
            c,
            "SELECT payload_json, created_at FROM audit_events "
            "WHERE event_type='issue.reporter_notified' AND tenant_id=%s "
            "AND payload_json->>'issue_id'=%s ORDER BY created_at ASC, id ASC",
            (tenant_id, issue_id))
    out: list[dict] = []
    for row in rows:
        data = dict(row)
        payload = data.get("payload_json")
        if isinstance(payload, str):
            import json
            try:
                payload = json.loads(payload)
            except (json.JSONDecodeError, TypeError):
                continue
        if not isinstance(payload, dict):
            continue
        at = data.get("created_at")
        out.append({**payload,
                    "at": at.isoformat() if hasattr(at, "isoformat") else at})
    return out


__all__ = [
    "REPORTER_EVENTS",
    "event_for_status",
    "notify_reporter",
    "open_owner_task",
    "reporter_notifications",
]
