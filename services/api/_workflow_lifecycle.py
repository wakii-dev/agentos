"""Shared workflow-archive lifecycle service (delete-desync fix).

Single source of truth for "soft-delete a workflow": archive the row, cancel and
remove its Temporal schedules, null the back-link, and deactivate the originating
team session if one still exists. Both the ``/workflows`` and ``/teach`` delete
routes call :func:`archive_workflow` — never route→route.

Guarantee (§11 of the bug-fix plan): this spans several ``store._conn()``
transactions, so it is NOT atomic. Instead it guarantees **ordering** (archive
first, so the workflow stops resolving before anything else) and **idempotent
reconvergence** — re-invoking never raises: the archive is skipped when already
archived (``already_archived=True``), and the schedule step RETRIES any row left
behind by a previous failed/unavailable Temporal delete. A ``workflow_schedules``
row is dropped only once its live Temporal Schedule is confirmed deleted (or there
was none) — otherwise it is kept so the next invoke retries, never orphaning a live
Schedule with no DB record. A reconciling re-invoke may thus report
``schedules_cancelled>0``; a fully-clean workflow reports ``0``.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import datetime
from zoneinfo import ZoneInfo

logger = logging.getLogger("agentos.api.workflow_lifecycle")


@dataclass
class ArchiveWorkflowResult:
    workflow_id: str
    already_archived: bool          # True if status was already 'archived' (no-op archive)
    schedules_cancelled: int        # Temporal Schedules confirmed deleted + row removed this call
    session_id: str | None          # activated_by_session, if any
    session_deactivated: bool       # True if a session existed AND was moved to deactivated


async def archive_workflow(workflow_id: str, *, tenant_id: str,
                           principal=None) -> ArchiveWorkflowResult:
    """Archive ``workflow_id`` (tenant-scoped), cancel its schedules and deactivate
    the originating team session. Idempotent — safe to call twice. ``principal``
    (R-7) ⇒ 404 also when the workflow is hidden from that caller.

    Ordering matters: the workflow is archived (and its back-link nulled) BEFORE
    schedules/session are touched, so a partial failure leaves a stopped workflow
    rather than a live one pointing at a half-cleaned session.
    """
    # Lazy import to avoid a circular import (routes_workflows imports this module).
    from .routes_workflows import _assert_owned, _get_store, _get_temporal_client

    store = _get_store()
    _assert_owned(store, workflow_id, tenant_id, principal=principal)
    now = datetime.now(ZoneInfo("Asia/Ho_Chi_Minh"))

    # 1-2. Read current status + back-link in one SELECT.
    with store._conn() as c:
        row = store._fetchone(
            c,
            "SELECT status, activated_by_session FROM workflows WHERE id=%s AND tenant_id=%s",
            (workflow_id, tenant_id),
        )
    wf = store._row(row) or {}
    session_id = wf.get("activated_by_session")
    already_archived = wf.get("status") == "archived"

    # 3. Archive if not already; null the back-link per §7.4 (no dangling ref on a
    #    non-archived workflow). Tenant-scoped write (defense in depth).
    if not already_archived:
        with store._conn() as c:
            store._exec(
                c,
                "UPDATE workflows SET status='archived', activated_by_session=NULL, "
                "updated_at=%s WHERE id=%s AND tenant_id=%s",
                (now, workflow_id, tenant_id),
            )

    # 4. For every schedule row: delete the live Temporal Schedule, then remove the
    #    DB row ONLY once that Schedule is confirmed gone (or there was none). A
    #    soft-delete that dropped the row while the Schedule was still live would
    #    strand it firing ScheduledRunWorkflow against a workflow that no longer
    #    resolves (the orphan-schedule class draining the worker) — and with the row
    #    gone there is nothing left to reconcile from. So on a failed/again-unavailable
    #    delete we KEEP the row; archive_workflow is idempotent, so a later invocation
    #    retries against the surviving row.
    with store._conn() as c:
        sched_rows = store._fetchall(
            c,
            "SELECT id, temporal_schedule_id FROM workflow_schedules WHERE workflow_id=%s",
            (workflow_id,),
        )
    schedules_cancelled = 0
    if sched_rows:
        client = await _get_temporal_client()
        for sr in sched_rows:
            srow = store._row(sr) or {}
            tsid = srow.get("temporal_schedule_id")
            if tsid:
                if client is None:
                    logger.warning(
                        "Temporal client unavailable; keeping schedule row %s (workflow %s) "
                        "for idempotent retry rather than orphaning the live Schedule",
                        srow.get("id"), workflow_id)
                    continue
                try:
                    await client.get_schedule_handle(tsid).delete()
                except Exception as exc:  # noqa: BLE001 - kept for retry on next archive
                    logger.warning(
                        "Failed to delete Temporal schedule %s on workflow archive: %s; "
                        "keeping schedule row %s for idempotent retry",
                        tsid, exc, srow.get("id"))
                    continue
            with store._conn() as c:
                store._exec(c, "DELETE FROM workflow_schedules WHERE id=%s", (srow.get("id"),))
            schedules_cancelled += 1

    # 4b. Disarm the workflow's declared pack triggers (ticket polls; factory T-5).
    from services.runtime.triggers.arming import sync_after_transition
    await sync_after_transition(await _get_temporal_client(), store, workflow_id)

    # 5. Deactivate the originating team session if it still exists (missing/other
    #    tenant/wrong-status are all non-errors — the session may have been deleted
    #    at /teach already).
    session_deactivated = False
    if session_id:
        from .teams_session_store import get_teams_session_store
        session_deactivated = get_teams_session_store().deactivate_if_exists(
            session_id, tenant_id)

    return ArchiveWorkflowResult(
        workflow_id=workflow_id,
        already_archived=already_archived,
        schedules_cancelled=schedules_cancelled,
        session_id=session_id,
        session_deactivated=session_deactivated,
    )
