"""Periodic re-evaluation of the router bake-off (spec T-22, ADR-0094).

The spec re-runs the bake-off when the registry grew by ≥ 20 % of its labels, when the
embedding/model changed, or every quarter. The bake-off itself needs a scratch database
and the real models (``python -m services.runtime.ai.eval.intent_bakeoff run``), so it is
NOT run inside the worker. What runs on the clock is the cheap, durable part:

* a Temporal Schedule ``job:intent-bakeoff-reeval`` (daily, ``overlap=SKIP``, same
  pattern as :mod:`.coverage_job`) fires :class:`.reeval_workflow.
  IntentBakeoffReevalWorkflow`, whose one activity calls :func:`check_all`;
* :func:`check_all` compares, per tenant with a published workflow, the number of
  distinct ``intent_example`` labels and the age against the BASELINE the last bake-off
  recorded (tenant setting ``intent.bakeoff.baseline``, written by ``intent_bakeoff
  record-baseline`` — DB, not a file) and sets ``agentos_intent_reeval_due{tenant,
  reason}`` (1 = due) + a WARNING log, so an alert can page D.

A model/embedding change is not visible from here: the D runbook re-runs the bake-off
on such a change (documented with the command in the handoff).
"""
from __future__ import annotations

import json
import logging
from datetime import datetime, timedelta, timezone
from typing import Any, Mapping

from temporalio import activity

from .reeval_workflow import REEVAL_ACTIVITY

logger = logging.getLogger("agentos.runtime.intent.reeval_job")

REEVAL_WORKFLOW = "IntentBakeoffReevalWorkflow"
REEVAL_SCHEDULE_ID = "job:intent-bakeoff-reeval"
REEVAL_EVERY = timedelta(days=1)
#: Tenant setting holding ``{"labels": int, "at": iso, "selected": str|None}``.
BASELINE_KEY = "intent.bakeoff.baseline"
#: Spec T-22 triggers.
LABEL_GROWTH = 0.20
MAX_AGE = timedelta(days=92)

REASON_NO_BASELINE = "no_baseline"
REASON_LABELS = "labels_grew"
REASON_AGE = "age"
REASONS = (REASON_NO_BASELINE, REASON_LABELS, REASON_AGE)

_LABELS_SQL = "SELECT count(DISTINCT label) AS n FROM intent_example WHERE tenant_id = %s"


def due_reason(labels_now: int, baseline: Mapping[str, Any] | None, *,
               now: datetime) -> str | None:
    """Why a re-run is due, or ``None`` (pure)."""
    if not baseline or not isinstance(baseline.get("labels"), int):
        return REASON_NO_BASELINE
    if labels_now >= baseline["labels"] * (1.0 + LABEL_GROWTH) and labels_now > baseline["labels"]:
        return REASON_LABELS
    try:
        at = datetime.fromisoformat(str(baseline.get("at")).replace("Z", "+00:00"))
    except ValueError:
        return REASON_NO_BASELINE
    if at.tzinfo is None:
        at = at.replace(tzinfo=timezone.utc)
    return REASON_AGE if now - at >= MAX_AGE else None


def label_count(conn: Any, tenant_id: str) -> int:
    with conn.cursor() as cur:
        cur.execute(_LABELS_SQL, (tenant_id,))
        row = cur.fetchone() or {}
    return int(row.get("n") or 0)


def read_baseline(store: Any, tenant_id: str) -> dict[str, Any] | None:
    from ..tenant_config_store import get_value

    raw = get_value(store, tenant_id, BASELINE_KEY)
    if not raw:
        return None
    try:
        value = json.loads(raw)
    except ValueError:
        logger.error("tenant %s: %s is not JSON — treated as missing", tenant_id, BASELINE_KEY)
        return None
    return value if isinstance(value, dict) else None


def record_baseline(store: Any, conn: Any, tenant_id: str, *, selected: str | None,
                    now: datetime | None = None) -> dict[str, Any]:
    """Store the label count + date of the bake-off just run (the next clock compares)."""
    from ..tenant_config_store import set_value

    value = {"labels": label_count(conn, tenant_id),
             "at": (now or datetime.now(timezone.utc)).isoformat(), "selected": selected}
    set_value(store, tenant_id, BASELINE_KEY, json.dumps(value, sort_keys=True))
    return value


def check_all(conn: Any, store: Any, *, now: datetime | None = None) -> dict[str, str | None]:
    """``{tenant: reason|None}`` for every tenant with a published workflow; sets the gauge."""
    from .backfill import published_tenants
    from .metrics import INTENT_REEVAL_DUE

    now = now or datetime.now(timezone.utc)
    out: dict[str, str | None] = {}
    for tenant in published_tenants(conn):
        reason = due_reason(label_count(conn, tenant), read_baseline(store, tenant), now=now)
        out[tenant] = reason
        for r in REASONS:
            try:
                INTENT_REEVAL_DUE.labels(tenant=tenant, reason=r).set(1 if r == reason else 0)
            except Exception:  # noqa: BLE001 - observability never fails the tick
                pass
        if reason:
            logger.warning("tenant %s: intent router bake-off re-run due (%s)", tenant, reason)
    return out


@activity.defn(name=REEVAL_ACTIVITY)
async def check_intent_bakeoff_due() -> dict:
    from ..store import Store

    store = Store()
    with store._conn() as conn:
        result = check_all(conn, store)
    return {"tenants": result}


def build_reeval_schedule(*, task_queue: str = "agentos-default"):
    from temporalio.client import (Schedule, ScheduleActionStartWorkflow,
                                   ScheduleIntervalSpec, ScheduleOverlapPolicy,
                                   SchedulePolicy, ScheduleSpec)

    return Schedule(
        action=ScheduleActionStartWorkflow(
            REEVAL_WORKFLOW, id=f"{REEVAL_SCHEDULE_ID}:run", task_queue=task_queue),
        spec=ScheduleSpec(intervals=[ScheduleIntervalSpec(every=REEVAL_EVERY)]),
        policy=SchedulePolicy(overlap=ScheduleOverlapPolicy.SKIP))


async def arm_reeval_job(client: Any) -> str:
    """Create-or-update the re-evaluation schedule (idempotent; worker boot)."""
    from temporalio.client import ScheduleAlreadyRunningError, ScheduleUpdate

    schedule = build_reeval_schedule()
    try:
        await client.create_schedule(REEVAL_SCHEDULE_ID, schedule)
    except ScheduleAlreadyRunningError:
        await client.get_schedule_handle(REEVAL_SCHEDULE_ID).update(
            lambda _inp: ScheduleUpdate(schedule=schedule))
    return REEVAL_SCHEDULE_ID


REEVAL_ACTIVITIES = [check_intent_bakeoff_due]

__all__ = ["BASELINE_KEY", "LABEL_GROWTH", "MAX_AGE", "REASONS", "REEVAL_ACTIVITIES",
           "REEVAL_EVERY", "REEVAL_SCHEDULE_ID", "arm_reeval_job", "build_reeval_schedule",
           "check_all", "check_intent_bakeoff_due", "due_reason", "label_count",
           "read_baseline", "record_baseline"]
