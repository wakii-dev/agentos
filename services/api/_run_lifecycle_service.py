"""Run lifecycle service — cancel-side durability gates and rerun bookkeeping.

Split out of ``routes_runs.py`` (code-health 400-LOC route guardrail, MR394 package
2A.1). Behaviour-preserving move: verbatim bodies, same ordering (cancel gates BEFORE
any status mutation), same canonical problems, same audit event types and payloads,
same best-effort SSE publish. The endpoints keep resolving ``store`` and the Temporal
client through ``routes_runs``' module-level accessors (which tests monkeypatch) and
pass them in, so nothing about the wire contract changes.

The logger deliberately keeps the ORIGINAL ``agentos.api.routes_runs`` name so the
emitted log stream (logger name included) is unchanged by the split.
"""
from __future__ import annotations

import logging

from .config import get_require_temporal, get_temporal_host
from .errors import workflow_problem

logger = logging.getLogger("agentos.api.routes_runs")


# ── Cancel ───────────────────────────────────────────────────────────────────

def assert_run_cancellable(run: dict, run_id: str) -> None:
    # The cancellable set is "every NON-TERMINAL status a human might want to stop".
    # ``awaiting_login`` (v3-teach-byot O-5) is non-terminal BY DESIGN — the shift is
    # parked until the person it runs for logs in — so leaving it out meant a parked
    # shift could not be abandoned at all: the only exits were logging in or waiting out
    # the 2h ``LOGIN_WAIT_TIMEOUT`` (found by the O-5 E2E, HTTP 409 CANCEL_INVALID_STATE
    # on a freshly parked run). The constant is imported from the module that OWNS the
    # status rather than retyped, so this gate cannot drift from the vocabulary again.
    from services.runtime.session_resume import AWAITING_LOGIN_STATUS

    if run["status"] not in ("running", "awaiting_approval", AWAITING_LOGIN_STATUS):
        raise workflow_problem(
            "CANCEL_INVALID_STATE",
            detail=f"Không thể hủy lượt chạy đang ở trạng thái '{run['status']}'.",
            detail_en=f"Cannot cancel a run in status '{run['status']}'.",
            resolution="Chỉ có thể hủy lượt chạy đang chạy (running), đang chờ phê "
                       "duyệt, hoặc đang chờ đăng nhập.",
            resolution_en="Only runs in 'running', 'awaiting_approval' or "
                          "'awaiting_login' status can be cancelled.",
            scope="run", phase="cancel",
            phase_label="Hủy lượt chạy", phase_label_en="Cancel run",
            step_name="Kiểm tra trạng thái", step_name_en="Status check",
            step_task="Xác minh lượt chạy có thể hủy.",
            step_task_en="Verify the run can be cancelled.",
            resource_id=run_id,
        )


def refuse_or_warn_cancel_without_temporal(run_id: str) -> None:
    """Gating MR2 item B step 4 (other None-client site): cancelling the DURABLE
    workflow. If Temporal is required (prod) but unconfigured/unreachable, a
    silent skip would mark the run "cancelled" in the DB while the durable
    workflow keeps running — a governance/durability divergence. Fail loud in
    prod; degrade-with-warning in dev.

    Called by the endpoint with the SAME availability probe as the other sites
    (``_get_temporal_client``, which returns ``None`` for BOTH host-unset AND
    connect-failed) so the prod gate fires for connect-failed too — and BEFORE
    mutating run status so a prod outage never leaves a DB row claiming
    "cancelled" for a still-running durable workflow (the orphan-state divergence
    this MR closes)."""
    _host = get_temporal_host()
    _cause = "AGENTOS_TEMPORAL_HOST unset" if not _host else "Temporal connect failed"
    if get_require_temporal():
        logger.error(
            "Run cancel refused for %s: durable engine (Temporal) unavailable "
            "(%s) and AGENTOS_REQUIRE_TEMPORAL is set",
            run_id,
            _cause,
        )
        raise workflow_problem(
            "DEPENDENCY_UNAVAILABLE",
            detail="Không thể hủy lượt chạy vì dịch vụ thực thi không phản hồi.",
            detail_en="Cannot cancel the run because the workflow engine is unavailable.",
            resolution="Thử lại sau. Nếu lỗi tiếp diễn, liên hệ quản trị viên hệ thống.",
            resolution_en="Try again later. If the problem continues, contact a system administrator.",
            scope="run", phase="cancel",
            phase_label="Hủy lượt chạy", phase_label_en="Cancel run",
            step_name="Kết nối Temporal", step_name_en="Temporal connection",
            step_task="Giao tiếp với dịch vụ thực thi durable.",
            step_task_en="Communicate with the durable execution service.",
            resource_id=run_id,
        )
    logger.warning(
        "Temporal unavailable for cancel of run %s (%s) — in-process run, no "
        "durable workflow to cancel (dev only; prod must fail loud)",
        run_id,
        _cause,
    )


async def cancel_durable_workflow(client, run_id: str) -> None:
    """Cancel the durable workflow after the DB status was already flipped.

    The status is already "cancelled"; a Temporal-side cancel failure now
    leaves a (rare) DB-vs-workflow divergence. Surface it loudly in prod
    so an operator reconciles, but do NOT roll the status back — re-doing
    cancel is idempotent and the user's intent is recorded."""
    try:
        handle = client.get_workflow_handle(run_id)
        await handle.cancel()
    except Exception as exc:
        logger.warning("Temporal cancel failed for %s: %s", run_id, exc)
        if get_require_temporal():
            raise workflow_problem(
                "DEPENDENCY_UNAVAILABLE",
                detail="Công cụ điều phối quy trình (Temporal) tạm thời không phản hồi.",
                detail_en="The durable workflow engine (Temporal) is temporarily unavailable.",
                resolution="Vui lòng thử lại sau ít phút.",
                resolution_en="Please try again in a few minutes.",
                scope="run", resource_id=run_id,
            )


# ── Rerun ────────────────────────────────────────────────────────────────────

def record_skill_rerun(
    store,
    run: dict,
    *,
    run_id: str,
    skill_id: str,
    invocation_id: str,
    started_at,
    display_name: str,
    actor: str,
    reason: str,
    caller_tenant_id: str | None,
) -> str:
    """Insert the queued ``worker_invocations`` row + audit the rerun. Returns the
    prior ``task_id`` (empty string when the skill has no earlier invocation).

    Phase-2a: the denormalized tenant_id MUST equal the RUN's tenant, not the
    caller's. For a same-tenant caller the gate guarantees they are equal, but
    an admin (gate bypass) may rerun another tenant's run — stamping the admin's
    own tenant there would make the audit row inconsistent with the run (and
    tenant_of(p) would even 403 an admin with no chain claim). Derive from the
    run's recorded chain; only fall back to the caller's tenant for a legacy
    chain-less run (which carries NULL on the run itself anyway)."""
    from .routes_runs_views import _run_chain

    run_tenant = _run_chain(run) or (caller_tenant_id or None)

    with store._conn() as c:
        prior = store._fetchone(
            c,
            # ``worker_invocations.skill_id`` is NEW in v3 (columns_add_in_t33) and the
            # carried writer still records the node id in ``worker_id`` (one id, two
            # roles — see worker_invocation_writes). Match EITHER so the prior task_id is
            # found today and keeps being found once T-26 starts writing skill_id.
            "SELECT task_id FROM worker_invocations "
            "WHERE run_id=%s AND (skill_id=%s OR worker_id=%s) "
            "ORDER BY started_at DESC LIMIT 1",
            (run_id, skill_id, skill_id),
        )
        task_id = (dict(prior).get("task_id") if prior else "") or ""
        # ``worker_invocations.worker_id`` is NOT NULL + FK → workers (SDD 2.3: every
        # skill call belongs to a roster worker; TD-0154's nullability was not ported).
        # A rerun only knows the SKILL id, which is a registry worker only when the
        # node id happens to match one — otherwise bind the seeded sentinel through the
        # ONE shared resolver so the audit row is never dropped.
        from services.runtime.specs.worker_invocation_writes import (
            _UNATTRIBUTED_WORKER_ID,
            _is_registered_worker,
        )

        worker_id = (
            skill_id if _is_registered_worker(store, skill_id) else _UNATTRIBUTED_WORKER_ID
        )
        store._exec(
            c,
            "INSERT INTO worker_invocations (invocation_id, worker_id, skill_id, run_id, "
            "task_id, attempt, status, display_name_at_decision, started_at, tenant_id) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                invocation_id,
                worker_id,
                skill_id,
                run_id,
                task_id,
                1,
                "queued",
                display_name,
                started_at,
                run_tenant or "",
            ),
        )

    store.audit(
        run_id=run_id,
        actor=actor,
        event_type="worker.reran",
        payload={
            "skill_id": skill_id,
            "task_id": task_id,
            "invocation_id": invocation_id,
            "reason": reason,
        },
    )
    return task_id


def publish_skill_rerun_event(
    *,
    run_id: str,
    task_id: str,
    skill_id: str,
    display_name: str,
    started_at,
) -> None:
    """Best-effort SSE fan-out for the rerun transition (never fails the request)."""
    try:
        from .sse_bus import sse_bus, topic_run_events

        sse_bus.publish_sync(
            topic_run_events(run_id),
            "worker.transitioned",
            {
                "run_id": run_id,
                "task_id": task_id,
                "skill_id": skill_id,
                "display_name": display_name,
                "from_status": None,
                "to_status": "queued",
                "at": started_at,
                "duration_ms": None,
            },
            run_id=run_id,
        )
    except Exception as exc:
        logger.warning("sse publish rerun worker.transitioned failed: %s", exc)
