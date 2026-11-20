"""Skip a scheduled firing when a person already ran the workflow to success today
(spec hr-07b-econtract-signing-reminder R-18 / G-7).

Harness component (rules.md G0): **Orchestration** (whether a cron firing mints a run)
with its **Observability** side (audit ``schedule.skipped`` + a counter). Generic, opt-in
per schedule: the schedule's ``default_inputs`` carry ``skip_if_manual_success: "day"``
(a pack schedule trigger's ``inputs`` reach ``workflow_schedules.default_inputs`` via
``triggers.arming``). No key ⇒ the firing behaves exactly as before.

``workflow.create_scheduled_run`` sits at its size ceiling, so it calls ONE function,
:func:`scheduled_skip`, before any run row, session gate or identity stamp exists — a
skipped firing creates nothing and alerts nobody. An unknown value never skips (safer
to run: the notify ``once_key`` still stops a duplicate message) and logs a warning;
the pack lint (``pack_v2._check_schedule_inputs``) rejects it at load.
"""
from __future__ import annotations

import logging
from datetime import datetime
from typing import Any

from prometheus_client import Counter

from services.runtime.run_owner import NON_PERSON_INITIATORS, is_person_initiator

logger = logging.getLogger("agentos.runtime.schedule_skip")

#: The schedule input that turns the rule on, and its one accepted value.
SKIP_KEY = "skip_if_manual_success"
SKIP_DAY = "day"
SKIP_VALUES: tuple[str, ...] = (SKIP_DAY,)
REASON_MANUAL_SUCCESS = "manual_run_succeeded"

SCHEDULE_SKIPPED = Counter(
    "agentos_schedule_skipped_total",
    "Scheduled firings that created no run, by reason",
    ["reason"],
)

_MANUAL_SUCCESS_SQL = (
    "SELECT run_id, initiator FROM runs WHERE workflow_id = %s AND tenant_id = %s "
    "AND status = 'succeeded' AND started_at >= %s AND started_at < %s "
    "AND COALESCE(TRIM(initiator), '') <> ALL(%s) ORDER BY started_at DESC"
)


def day_window(now_local: datetime) -> tuple[datetime, datetime]:
    """``(start of now_local's calendar day, now_local)`` in now_local's own zone."""
    if now_local.tzinfo is None or now_local.utcoffset() is None:
        raise ValueError("day_window needs a timezone-aware instant (the schedule's zone)")
    start = now_local.replace(hour=0, minute=0, second=0, microsecond=0)
    return start, now_local


def manual_success_today(store: Any, *, workflow_id: str, tenant_id: str,
                         now_local: datetime) -> str | None:
    """``run_id`` of the latest run a PERSON started today (schedule zone, before now)
    of this workflow in this tenant that ended ``succeeded``; ``None`` when there is
    none (failed / cancelled / still running / yesterday's runs never count)."""
    if not hasattr(store, "_conn"):
        return None
    start, end = day_window(now_local)
    with store._conn() as c:  # noqa: SLF001 - the runtime's one DB seam
        rows = store._fetchall(  # noqa: SLF001
            c, _MANUAL_SUCCESS_SQL,
            (workflow_id, tenant_id, start, end, sorted(NON_PERSON_INITIATORS)))
    for row in rows or ():
        run = dict(row)
        if is_person_initiator(run):  # the ONE "is this a person" rule (run_owner)
            return str(run["run_id"])
    return None


def _record(reason: str) -> None:
    try:
        SCHEDULE_SKIPPED.labels(reason).inc()
    except Exception:  # noqa: BLE001 - observability is best-effort by design
        return


def scheduled_skip(store: Any, run_inputs: dict, *, workflow_id: str, tenant_id: str,
                   now_local: datetime) -> dict | None:
    """The boot result of a skipped firing, else ``None`` (mint the run as before).

    Always removes :data:`SKIP_KEY` from ``run_inputs`` — it configures the schedule,
    it is not an input of the run."""
    value = run_inputs.pop(SKIP_KEY, None)
    if value is None:
        return None
    if value not in SKIP_VALUES:
        logger.warning("schedule of %s: %s=%r is not one of %s — firing runs, not skipped",
                       workflow_id, SKIP_KEY, value, SKIP_VALUES)
        return None
    manual_run_id = manual_success_today(store, workflow_id=workflow_id,
                                         tenant_id=tenant_id, now_local=now_local)
    if manual_run_id is None:
        return None
    store.audit(event_type="schedule.skipped", actor="scheduler", tenant_id=tenant_id,
                payload={"workflow_id": workflow_id, "reason": REASON_MANUAL_SUCCESS,
                         "manual_run_id": manual_run_id})
    _record(REASON_MANUAL_SUCCESS)
    logger.info("scheduled firing of %s skipped: manual run %s succeeded today",
                workflow_id, manual_run_id)
    return {"skipped": True, "reason": REASON_MANUAL_SUCCESS,
            "manual_run_id": manual_run_id, "workflow_def_id": workflow_id}


__all__ = [
    "REASON_MANUAL_SUCCESS", "SCHEDULE_SKIPPED", "SKIP_DAY", "SKIP_KEY", "SKIP_VALUES",
    "day_window", "manual_success_today", "scheduled_skip",
]
