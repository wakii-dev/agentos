"""KB lifecycle daily job — activities + schedule (spec kb-doc-faq-lifecycle R-14..R-16, D-8).

Each activity is one idempotent step of :class:`KbLifecycleDailyWorkflow` for one tenant
and writes ONE ``kb_job_run`` row (``job = 'kb_lifecycle.<step>'``): ``running`` is
committed first on its own connection, the step runs in its own transaction, then the
row is closed ``ok`` / ``partial`` / ``failed`` with the detail — so even a step that
crashes leaves a log line a human can read (Observability).

Steps call the owners' contracts and never re-implement them:
``doc_lifecycle.apply_dates`` / ``run_due_cutovers`` (T-4), ``kb_warnings`` (BR-06 scan,
reminder lists), ``faq_quality_metrics.check_thresholds`` (T-7), ``kb_notify`` (outbox +
delivery). Reminder / quality messages carry a dedupe key so a second run the same day
enqueues nothing (R-14); delivery failures are recorded per message and never fail the
step (TD-2060: FPT Chat on CI is known-broken; the Portal is the guaranteed channel).

The schedule (``kb-lifecycle-daily``, D-8) follows ``triggers.daily_jobs``: deterministic
id, create-or-update at worker boot, ``overlap=SKIP``; cron + time zone are DATA
(``kb_lifecycle_setting`` ``daily_job_cron`` / ``daily_job_timezone``), re-read on every
boot. Registered in ``services/runtime/worker.py``.
"""
from __future__ import annotations

import asyncio
import json
import logging
from contextlib import contextmanager
from datetime import date, datetime
from typing import Any, Callable, Iterator
from zoneinfo import ZoneInfo

from psycopg.rows import dict_row
from temporalio import activity

from ..kb_lifecycle_daily_workflow import (
    KB_LIFECYCLE_SCHEDULE_ID, KB_LIFECYCLE_WORKFLOW, PLAN_ACTIVITY,
)

logger = logging.getLogger("agentos.runtime.activities.kb_lifecycle")

JOB_PREFIX = "kb_lifecycle."
SETTING_CRON = "daily_job_cron"
SETTING_TIMEZONE = "daily_job_timezone"


@contextmanager
def _connection() -> Iterator[Any]:
    """The pooled store connection (tests swap it for the per-test clone)."""
    from ..store import Store

    with Store()._conn() as conn:  # noqa: SLF001 - the canonical pooled door
        yield conn


def _exec(conn: Any, sql: str, params: Any) -> list[dict[str, Any]]:
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(sql, params)
        return [dict(r) for r in cur.fetchall()] if cur.description else []


def _json(value: Any) -> str:
    return json.dumps(value, default=str)


# ── kb_job_run bookkeeping ───────────────────────────────────────────────────


def run_step(step: str, tenant_id: str, day: str, body: Callable[[Any, date], dict],
             ) -> dict[str, Any]:
    """Open a ``kb_job_run`` row, run ``body(conn, today)`` in its own transaction,
    close the row. ``body`` may return ``outcome`` (default ``ok``). Re-raises the
    body's error after recording it (Temporal decides the retry)."""
    today = date.fromisoformat(day)
    with _connection() as conn:
        run_id = _exec(conn, "INSERT INTO kb_job_run (tenant_id, job, outcome, detail) "
                             "VALUES (%s, %s, 'running', %s::jsonb) RETURNING id",
                       (tenant_id, JOB_PREFIX + step, _json({"day": day})))[0]["id"]
        conn.commit()
    try:
        with _connection() as conn:
            detail = dict(body(conn, today) or {})
            conn.commit()
    except Exception as exc:  # noqa: BLE001 - recorded on the run row, then re-raised
        logger.error("kb lifecycle step %s failed tenant=%s day=%s: %s", step, tenant_id,
                     day, exc)
        _close(run_id, "failed", {"error": type(exc).__name__, "message": str(exc)[:500]})
        raise
    outcome = str(detail.pop("outcome", "ok"))
    _close(run_id, outcome, detail)
    return {"outcome": outcome, **detail}


def _close(run_id: int, outcome: str, detail: dict[str, Any]) -> None:
    with _connection() as conn:
        _exec(conn, "UPDATE kb_job_run SET outcome = %s, finished_at = NOW(), "
                    "detail = detail || %s::jsonb WHERE id = %s",
              (outcome, _json(detail), run_id))
        conn.commit()


# ── step bodies (sync, conn-injected — the tests call these directly) ────────


def plan(payload: dict[str, Any] | None = None, *, now: datetime | None = None) -> dict:
    """The job DAY in the configured time zone (``payload['day']`` overrides it for a
    manual re-run) + the tenants to process. Monday ⇒ ``weekly``."""
    from services.runtime.knowledge.kb_warnings import business_today, tenants

    payload = payload or {}
    with _connection() as conn:
        today = business_today(conn, now=now)
        names = tenants(conn)
    day = date.fromisoformat(str(payload["day"])) if payload.get("day") else today
    only = payload.get("tenants")
    return {"day": day.isoformat(), "weekly": day.weekday() == 0,
            "tenants": [t for t in names if not only or t in only]}


def apply_dates_body(tenant_id: str) -> Callable[[Any, date], dict]:
    def body(conn: Any, today: date) -> dict:
        from services.runtime.knowledge import doc_lifecycle

        return {"counts": doc_lifecycle.apply_dates(conn, tenant_id, today)}
    return body


def cutovers_body(tenant_id: str) -> Callable[[Any, date], dict]:
    def body(conn: Any, today: date) -> dict:
        from services.runtime.knowledge import doc_lifecycle

        from services.runtime.knowledge import kb_warnings

        result = doc_lifecycle.run_due_cutovers(conn, tenant_id, today) or {}
        overdue = list(result.get("overdue") or [])
        listed = {int(i["document_id"]) for i in kb_warnings.list_warnings(
            conn, tenant_id, today, kinds=(kb_warnings.WARN_CUTOVER_OVERDUE,))[
                kb_warnings.WARN_CUTOVER_OVERDUE]}
        reported = {int(o["new_id"]) for o in overdue if isinstance(o, dict) and "new_id" in o}
        out = {"cut_over": list(result.get("cut_over") or []), "overdue": overdue}
        if reported != listed:  # two readings of one rule must agree — say so if not
            logger.warning("kb cutover overdue drift tenant=%s job=%s portal=%s", tenant_id,
                           sorted(reported), sorted(listed))
            out["drift"] = {"job": sorted(reported), "portal": sorted(listed)}
        return out
    return body


def scan_body(tenant_id: str) -> Callable[[Any, date], dict]:
    def body(conn: Any, today: date) -> dict:
        from services.runtime.knowledge import kb_warnings

        return kb_warnings.scan_empty_faq(conn, tenant_id, today)
    return body


def reminders_body(tenant_id: str) -> Callable[[Any, date], dict]:
    """Enqueue BR-15 reminders from the warning lists (dedupe ⇒ once per key)."""
    def body(conn: Any, today: date) -> dict:
        from services.runtime.knowledge import kb_notify as kn
        from services.runtime.knowledge import kb_warnings as kw

        lists = kw.list_warnings(conn, tenant_id, today)
        day, emitted = today.isoformat(), {}

        def emit(event: str, key: str, **kwargs: Any) -> None:
            if kn.emit(conn, tenant_id, event, dedupe_key=key, **kwargs) is not None:
                emitted[event] = emitted.get(event, 0) + 1

        for item in lists[kw.WARN_CUTOVER_OVERDUE]:  # reminded every day while overdue
            emit(kn.EVENT_CUTOVER_OVERDUE, f"{day}:{item['document_id']}",
                 document_id=item["document_id"], date=item["since"],
                 pending_faq=item["pending_faq"])
        for item in lists[kw.WARN_EXPIRING]:  # once per expiry date
            emit(kn.EVENT_EXPIRING_SOON, f"{item['document_id']}:{item['since']}",
                 document_id=item["document_id"], date=item["since"])
        for item in lists[kw.WARN_OCR_OVER_SLA]:  # reminded every day while over SLA
            sla = kw.lifecycle_setting(conn, tenant_id, kw.SETTING_OCR_SLA,
                                       department=item["department_slug"])
            emit(kn.EVENT_OCR_OVER_SLA, f"{day}:{item['document_id']}",
                 document_id=item["document_id"], sla=sla)
        for item in lists[kw.WARN_FAQ_OVER_SLA]:  # v2 R-32: every day while over SLA
            emit(kn.EVENT_FAQ_OVER_SLA, f"{day}:{item['document_id']}",
                 document_id=item["document_id"], sla=item["sla"], count=item["count"])
        by_department: dict[str, list[str]] = {}
        for kind in (kw.WARN_EMPTY_SERVING, kw.WARN_EMPTY_NOT_SERVING):
            for item in lists[kind]:
                label = item.get("display_code") or f"#{item['document_id']}"
                by_department.setdefault(item["department_slug"] or "", []).append(
                    f"{label} «{item.get('title') or ''}»")
        for department, documents in sorted(by_department.items()):
            emit(kn.EVENT_EMPTY_FAQ_DIGEST, f"{day}:{department}",
                 department_slug=department or None, documents=documents,
                 count=len(documents))
        return {"emitted": emitted,
                "listed": {kind: len(items) for kind, items in lists.items()}}
    return body


def quality_body(tenant_id: str, weekly: bool) -> Callable[[Any, date], dict]:
    """Per-document thresholds daily, weekly ones on Mondays (D-11, BR-17). The golden
    department (``eval``) is left out exactly as on the Dashboard (v2 OQ-16, the ONE list
    ``read_scope.DEFAULT_EXCLUDED``) — a golden run must not page the AI team."""
    def body(conn: Any, today: date) -> dict:
        from services.runtime.knowledge import faq_quality_metrics, kb_notify, read_scope

        out: dict[str, Any] = {"breaches": {}, "emitted": 0}
        for period in (("document", "week") if weekly else ("document",)):
            items = faq_quality_metrics.check_thresholds(
                conn, tenant_id, period=period, today=today,
                exclude_departments=read_scope.DEFAULT_EXCLUDED) or []
            breaches = [i for i in items if i.get("kind", "breach") == "breach"]
            gaps = [i for i in items if i.get("kind", "breach") != "breach"]
            if gaps:  # a threshold not configured / not supported is a config gap: loud
                logger.warning("kb quality %s config gaps tenant=%s: %s", period, tenant_id,
                               gaps)
                out.setdefault("config_gaps", {})[period] = gaps
            out["breaches"][period] = len(breaches)
            if breaches and kb_notify.emit(
                    conn, tenant_id, kb_notify.EVENT_QUALITY_BREACH,
                    dedupe_key=f"{today.isoformat()}:{period}", period=period,
                    breaches=breaches) is not None:
                out["emitted"] += 1
        return out
    return body


def notify_body(tenant_id: str) -> Callable[[Any, date], dict]:
    def body(conn: Any, today: date) -> dict:
        from services.runtime.knowledge import kb_notify

        result = kb_notify.deliver_pending(conn, tenant_id)
        failed = result["outcomes"].get("failed", 0) + result["outcomes"].get("partial", 0)
        return {**result, "outcome": "partial" if failed else "ok"}
    return body


def conflict_reconcile_body(tenant_id: str) -> Callable[[Any, date], dict]:
    """spec kb-learning-loop R-4: a dry-run conflict re-evaluation when the gate rules
    changed since the last plan (the kb.admin applies it on the Portal)."""
    def body(conn: Any, today: date) -> dict:
        from services.runtime.knowledge import fact_conflict_reconcile

        return fact_conflict_reconcile.scheduled_plan(conn, tenant_id)
    return body


def regression_replay_body(tenant_id: str, run_id: int | None = None,
                           ) -> Callable[[Any, date], dict]:
    """spec kb-learning-loop R-3: replay the tenant's regression cases through the real
    chat door (nightly, or the queued manual run ``run_id`` from the Portal)."""
    def body(conn: Any, today: date) -> dict:
        from services.runtime.knowledge import kb_regression_replay

        return kb_regression_replay.replay(conn, tenant_id, today, run_id=run_id)
    return body


_BODIES: dict[str, Callable[[dict[str, Any]], Callable[[Any, date], dict]]] = {
    "apply_dates": lambda a: apply_dates_body(a["tenant_id"]),
    "cutovers": lambda a: cutovers_body(a["tenant_id"]),
    "scan": lambda a: scan_body(a["tenant_id"]),
    "reminders": lambda a: reminders_body(a["tenant_id"]),
    "quality": lambda a: quality_body(a["tenant_id"], bool(a.get("weekly"))),
    "notify": lambda a: notify_body(a["tenant_id"]),
    "conflict_reconcile": lambda a: conflict_reconcile_body(a["tenant_id"]),
    "regression_replay": lambda a: regression_replay_body(a["tenant_id"],
                                                          a.get("regression_run_id")),
}


def run_named_step(step: str, args: dict[str, Any]) -> dict[str, Any]:
    tenant_id, day = str(args.get("tenant_id") or ""), str(args.get("day") or "")
    if not tenant_id or not day:
        raise ValueError(f"kb lifecycle {step}: tenant_id and day are required (fail-closed)")
    return run_step(step, tenant_id, day, _BODIES[step](args))


# ── Temporal activities ──────────────────────────────────────────────────────


@activity.defn(name=PLAN_ACTIVITY)
async def kb_lifecycle_plan(payload: dict) -> dict:
    return await asyncio.to_thread(plan, payload)


@activity.defn(name="kb_lifecycle_apply_dates")
async def kb_lifecycle_apply_dates(args: dict) -> dict:
    return await asyncio.to_thread(run_named_step, "apply_dates", args)


@activity.defn(name="kb_lifecycle_cutovers")
async def kb_lifecycle_cutovers(args: dict) -> dict:
    return await asyncio.to_thread(run_named_step, "cutovers", args)


@activity.defn(name="kb_lifecycle_scan")
async def kb_lifecycle_scan(args: dict) -> dict:
    return await asyncio.to_thread(run_named_step, "scan", args)


@activity.defn(name="kb_lifecycle_reminders")
async def kb_lifecycle_reminders(args: dict) -> dict:
    return await asyncio.to_thread(run_named_step, "reminders", args)


@activity.defn(name="kb_lifecycle_quality")
async def kb_lifecycle_quality(args: dict) -> dict:
    return await asyncio.to_thread(run_named_step, "quality", args)


@activity.defn(name="kb_lifecycle_notify")
async def kb_lifecycle_notify(args: dict) -> dict:
    return await asyncio.to_thread(run_named_step, "notify", args)


@activity.defn(name="kb_lifecycle_conflict_reconcile")
async def kb_lifecycle_conflict_reconcile(args: dict) -> dict:
    return await asyncio.to_thread(run_named_step, "conflict_reconcile", args)


@activity.defn(name="kb_lifecycle_regression_replay")
async def kb_lifecycle_regression_replay(args: dict) -> dict:
    return await asyncio.to_thread(run_named_step, "regression_replay", args)


KB_LIFECYCLE_ACTIVITIES = [
    kb_lifecycle_plan, kb_lifecycle_apply_dates, kb_lifecycle_cutovers, kb_lifecycle_scan,
    kb_lifecycle_reminders, kb_lifecycle_quality, kb_lifecycle_notify,
    kb_lifecycle_conflict_reconcile, kb_lifecycle_regression_replay,
]


# ── schedule (D-8) ───────────────────────────────────────────────────────────


def build_lifecycle_schedule(cron: str, time_zone: str, *,
                             task_queue: str = "agentos-default"):
    """``Schedule`` for ``kb-lifecycle-daily``. ``time_zone_name`` is the field of
    ``temporalio.client.ScheduleSpec`` (verified on the installed SDK)."""
    from temporalio.client import (Schedule, ScheduleActionStartWorkflow,
                                   ScheduleOverlapPolicy, SchedulePolicy, ScheduleSpec)

    ZoneInfo(time_zone)  # an unknown zone fails HERE, loud, not as a silent UTC cron
    return Schedule(
        action=ScheduleActionStartWorkflow(KB_LIFECYCLE_WORKFLOW, {},
                                           id=f"{KB_LIFECYCLE_SCHEDULE_ID}:run",
                                           task_queue=task_queue),
        spec=ScheduleSpec(cron_expressions=[cron], time_zone_name=time_zone),
        policy=SchedulePolicy(overlap=ScheduleOverlapPolicy.SKIP))


def schedule_from(conn: Any) -> tuple[str, str]:
    """``(cron, time_zone)`` the schedule runs on, read on ``conn`` — the deployment's
    shared ``kb_lifecycle_setting`` rows (the schedule is one per deployment)."""
    from services.runtime.knowledge.kb_warnings import lifecycle_setting

    return (str(lifecycle_setting(conn, "", SETTING_CRON)),
            str(lifecycle_setting(conn, "", SETTING_TIMEZONE)))


def configured_schedule() -> tuple[str, str]:
    """:func:`schedule_from` on a fresh connection (worker boot)."""
    with _connection() as conn:
        return schedule_from(conn)


async def apply_lifecycle_schedule(client: Any, cron: str, zone: str) -> str:
    """Create-or-update ``kb-lifecycle-daily`` to ``cron`` / ``zone``. Raises on any
    Temporal error — the config write that changed the hour rolls back with it (R-32)."""
    from temporalio.client import ScheduleAlreadyRunningError, ScheduleUpdate

    schedule = build_lifecycle_schedule(cron, zone)
    try:
        await client.create_schedule(KB_LIFECYCLE_SCHEDULE_ID, schedule)
    except ScheduleAlreadyRunningError:
        await client.get_schedule_handle(KB_LIFECYCLE_SCHEDULE_ID).update(
            lambda _inp: ScheduleUpdate(schedule=schedule))
    return f"{KB_LIFECYCLE_SCHEDULE_ID} ({cron} {zone})"


async def arm_kb_lifecycle_job(client: Any) -> str:
    """Create-or-update ``kb-lifecycle-daily`` (idempotent; called at worker boot)."""
    cron, zone = await asyncio.to_thread(configured_schedule)
    return await apply_lifecycle_schedule(client, cron, zone)


__all__ = [
    "JOB_PREFIX", "KB_LIFECYCLE_ACTIVITIES", "apply_lifecycle_schedule", "arm_kb_lifecycle_job",
    "build_lifecycle_schedule", "configured_schedule", "schedule_from", "plan", "run_named_step",
    "run_step",
]
