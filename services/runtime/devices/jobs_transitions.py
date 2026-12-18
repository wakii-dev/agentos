"""Transitions of an `edge_jobs` row that are decided by the server, not the machine.

Split out of `jobs.py` (TD-0604, size budget). `jobs.py` keeps create / lease /
report; this module owns everything that moves a job *because of something other
than a frame from the machine*: a person resolving it (`requeue`), a machine being
revoked (`cancel_for_device`), the deadline passing (`expire_overdue`), and the
job's run ending (`settle_for_run`).

The lifecycle rule (spec `overnight-debt-burndown` S1 — I-2, TD-0596, TD-0601,
TD-0605): **a job is live only while its run is live and `timeout_at` is ahead.**
Before this module existed nothing linked a job to its run and nothing enforced
`timeout_at`, so a cancelled run's job was still delivered, a waiting step was
retried forever, and dead rows stayed on the person's waiting list. Every reader
of the outbox now applies the rule through `run_ended_sql` / `settle_ended`, so
there is one definition of "dead" and it is read from `runs.status` — the single
source of truth for a run's lifecycle — at the moment of reading. That makes the
rule hold however the run ended (cancel route, workflow failure, a Temporal
terminate that never reached the database writer is NOT covered — its row stays
non-terminal until `reap_stale_runs`).

    queued/leased/running/degraded ──settle_for_run (run ended)──> cancelled
    queued/leased/running ──deadline──> degraded(timeout)
"""
from __future__ import annotations

import logging
from typing import Any

from .features import FOLDER_KINDS
from .jobs import (
    DEGRADE_DEVICE_REVOKED, DEGRADE_TIMEOUT, RESOLVABLE_DEGRADE_REASONS, RUNLESS_KINDS,
    DeviceJobError, get_job,
)

logger = logging.getLogger("agentos.runtime.devices.jobs")

#: Run statuses after which no step of the run will ever read a job's result.
#: `degraded` is deliberately NOT here: a degraded run is "parked on a person"
#: (a step fell back off the machine) and its jobs stay resolvable by `requeue`.
#: `partially_failed` (map collect: some rows failed, the run finished) HAS ended.
RUN_ENDED_STATUSES: tuple[str, ...] = ("succeeded", "partially_failed", "failed", "cancelled")

#: Job statuses that still represent work someone might deliver or resume.
LIVE_JOB_STATUSES: tuple[str, ...] = ("queued", "leased", "running", "degraded")

#: What `settle_for_run` writes into `error`, so a cancelled row says why.
RUN_ENDED_ERROR = "run_ended"

_ENDED_LIST = ", ".join(f"'{s}'" for s in RUN_ENDED_STATUSES)
_LIVE_LIST = ", ".join(f"'{s}'" for s in LIVE_JOB_STATUSES)


def run_ended_sql(table: str = "edge_jobs") -> str:
    """SQL predicate: the run of the `table` row has ended. Constants only."""
    return (f"EXISTS (SELECT 1 FROM runs r WHERE r.run_id = {table}.run_id "
            f"AND r.status IN ({_ENDED_LIST}))")


def live_run_sql(table: str = "edge_jobs") -> str:
    """SQL predicate: the run of the `table` row is still live."""
    return f"NOT {run_ended_sql(table)}"


def settle_ended(store: Any, connection: Any, *, scope_sql: str,
                 params: tuple) -> int:
    """Cancel every live job, inside `scope_sql`, whose run has ended.

    `scope_sql` is a server-written predicate over `edge_jobs` (never input).
    Returns how many rows moved; idempotent — a second call finds nothing.
    """
    cursor = store._exec(
        connection,
        "UPDATE edge_jobs SET status = 'cancelled', finished_at = NOW(), "
        "error = COALESCE(error, ?) "
        f"WHERE ({scope_sql}) AND status IN ({_LIVE_LIST}) AND {run_ended_sql()}",
        (RUN_ENDED_ERROR, *params),
    )
    count = int(getattr(cursor, "rowcount", 0) or 0)
    if count:
        logger.info("edge jobs settled for ended runs count=%s scope=%s", count,
                    scope_sql)
    return count


def run_has_ended(store: Any, connection: Any, *, run_id: str) -> bool:
    """True when the run is in `RUN_ENDED_STATUSES` (no new job may be queued)."""
    return store._fetchone(
        connection,
        f"SELECT 1 FROM runs WHERE run_id = ? AND status IN ({_ENDED_LIST})",
        (run_id,)) is not None


def settle_for_run(store: Any, connection: Any, *, run_id: str) -> int:
    """Cancel the live jobs of one run IF that run has ended. Returns how many.

    Safe to call from anywhere: on a live run it changes nothing, so callers do
    not need to know the run's status.
    """
    return settle_ended(store, connection, scope_sql="run_id = ?",
                        params=(run_id,))


def _degrade_overdue(store: Any, connection: Any, *, scope_sql: str,
                     params: tuple) -> int:
    rows = store._fetchall(
        connection,
        "UPDATE edge_jobs SET status = 'degraded', degrade_reason = ?, "
        "finished_at = NOW() "
        f"WHERE ({scope_sql}) AND timeout_at <= NOW() "
        "  AND status IN ('queued', 'leased', 'running') RETURNING job_id, kind",
        (DEGRADE_TIMEOUT, *params),
    )
    _settle_runless(store, connection,
                    [dict(r)["job_id"] for r in rows if dict(r)["kind"] in RUNLESS_KINDS])
    return len(rows)


def _settle_runless(store: Any, connection: Any, job_ids: list[str]) -> None:
    """A run-less job that ran out of time settles its evidence row in the SAME
    transaction (``runless_results.settle``) — the deadline is an outcome too, so a test
    replay / login check never stays ``pending`` behind a dead job (review DEV-2). The
    probe notice it may owe is sent by the notice sweep (``session_scheduled_gate``),
    which reads committed rows; a test replay's teach event is woken best-effort."""
    if not job_ids:
        return
    from ..teach_events import publish
    from . import runless_results

    for job_id in job_ids:
        followups = runless_results.settle(store, connection, get_job(
            store, connection, job_id=job_id))
        for event in followups.get("teach_events") or []:
            publish(event)


def expire_overdue(store: Any, connection: Any, *, tenant_id: str) -> int:
    """Degrade a tenant's jobs past their deadline. Returns how many."""
    return _degrade_overdue(store, connection, scope_sql="tenant_id = ?",
                            params=(tenant_id,))


def job_lifecycle(
    store: Any, connection: Any, *, job_id: str, tenant_id: str,
) -> tuple[dict, str | None]:
    """`(job, end)` — the job after applying the lifecycle rule to it.

    `end` is `"run_ended"` (the run is over; the job is now `cancelled`),
    `"expired"` (past `timeout_at`; nothing will resume it), or `None` (live, or
    already settled by the machine as `succeeded`/`failed`). This is the check
    `edge_dispatch` makes on every attempt and poll, so a wait can never outlive
    either bound.
    """
    get_job(store, connection, job_id=job_id, tenant_id=tenant_id)
    settle_ended(store, connection, scope_sql="job_id = ?", params=(job_id,))
    _degrade_overdue(store, connection, scope_sql="job_id = ?", params=(job_id,))
    record = store._fetchone(
        connection,
        "SELECT (timeout_at <= NOW()) AS overdue FROM edge_jobs WHERE job_id = ?",
        (job_id,))
    job = get_job(store, connection, job_id=job_id, tenant_id=tenant_id)
    if job["status"] in ("succeeded", "failed", "resolved"):
        return job, None
    if job["status"] == "cancelled":
        return job, "run_ended"
    if bool(dict(record or {}).get("overdue")) or job.get("degrade_reason") == DEGRADE_TIMEOUT:
        return job, "expired"
    return job, None


def requeue(
    store: Any, connection: Any, *, job_id: str, tenant_id: str,
    user_scope: str | None = None,
) -> dict:
    """Put a resolvable, degraded job back in the outbox.

    This is the one transition back to `queued`, and it is how O-4 ends: the
    person logs in to the portal that was asking for an OTP and says "carry on".
    The pin to the previous machine is cleared, so linking a replacement laptop
    is also a valid resolution. A run started from a machine goes back to THAT one
    while it is linked (`origin`, #3325).

    The ceiling is `timeout_at`, the deadline the job was created with — past it
    there is nothing to resume, so the row stays degraded. There is deliberately
    no second "retry count" knob: one bound that the contract already carries
    cannot drift from the bound the gateway enforces.
    """
    job = get_job(store, connection, job_id=job_id, tenant_id=tenant_id)
    if user_scope is not None and job["user_scope"] != user_scope:
        raise DeviceJobError("Việc này không thuộc về bạn.", reason="not_found")
    if job["kind"] in RUNLESS_KINDS:
        # A test replay / login check is settled from its FIRST outcome (its evidence
        # row moves out of `pending` once — `runless_results.settle`); re-running the
        # same job would let a later success contradict that row, and clear the pin to
        # the machine the check is about. The retry is a NEW test replay / check.
        raise DeviceJobError(
            "Lần chạy thử / kiểm đăng nhập đã có kết quả — hãy chạy thử hoặc kiểm lại.",
            reason="conflict")
    if job["kind"] in FOLDER_KINDS:
        # Pinned to one folder on one machine; a retry clears the pin (`folder_jobs`).
        raise DeviceJobError(
            "Việc này gắn với một thư mục trên máy. Mở Cowork, mục Máy này, rồi bấm Chọn "
            "thư mục.", reason="conflict")
    if job["status"] != "degraded":
        raise DeviceJobError(
            f"Chỉ việc đang chờ mới chạy lại được (hiện: {job['status']}).",
            reason="conflict")
    reason = job.get("degrade_reason") or ""
    if reason not in RESOLVABLE_DEGRADE_REASONS:
        raise DeviceJobError(
            f"Lý do chờ {reason!r} không thể tự chạy lại.", reason="conflict")
    from .origin import machine_to_resume

    updated = store._exec(
        connection,
        "UPDATE edge_jobs SET status = 'queued', device_id = ?, "
        "lease_id = NULL, lease_pod = NULL, degrade_reason = NULL, "
        "error = NULL, finished_at = NULL, dispatch_seq = NULL, acked_at = NULL, "
        # Frame seqs are per machine: the next holder starts its own numbering.
        "seq_last = 0 "
        "WHERE job_id = ? AND status = 'degraded' AND timeout_at > NOW()",
        (machine_to_resume(store, connection, job), job_id),
    )
    if not getattr(updated, "rowcount", 0):
        raise DeviceJobError(
            "Việc này đã quá hạn chờ, không chạy lại được.", reason="conflict")
    logger.info("edge job requeued id=%s (was %s)", job_id, reason)
    return get_job(store, connection, job_id=job_id, tenant_id=tenant_id)


def fail_degraded(store: Any, connection: Any, *, job_id: str, error: str) -> bool:
    """End a degraded job that nobody resolved in time (spec teach-recorded-workflow-e2e
    D-11: a login wait past its bound ⇒ ``login_timeout``). True when it moved."""
    cursor = store._exec(
        connection,
        "UPDATE edge_jobs SET status = 'failed', error = ?, finished_at = NOW() "
        "WHERE job_id = ? AND status = 'degraded'", (error, job_id))
    return bool(getattr(cursor, "rowcount", 0))


def cancel_for_device(
    store: Any, connection: Any, *, device_id: str, tenant_id: str,
    reason: str = DEGRADE_DEVICE_REVOKED,
) -> int:
    """Stop delivering this machine's undelivered work. Returns how many rows.

    `degraded`, not `cancelled`: ADR-0066 §5 keeps work that was waiting on a
    machine resolvable by a person (link another laptop, then `requeue`) instead
    of silently ending a shift. Anything already terminal is untouched, and work
    that was merely *scoped* to the person — not pinned to this machine — stays
    queued so their other laptop can still pick it up.
    """
    cursor = store._exec(
        connection,
        "UPDATE edge_jobs SET status = 'degraded', degrade_reason = ?, "
        "finished_at = NOW() "
        "WHERE tenant_id = ? AND device_id = ? "
        "  AND status IN ('queued', 'leased', 'running')",
        (reason, tenant_id, device_id),
    )
    return int(getattr(cursor, "rowcount", 0) or 0)


__all__ = [
    "LIVE_JOB_STATUSES",
    "RUN_ENDED_ERROR",
    "RUN_ENDED_STATUSES",
    "cancel_for_device",
    "expire_overdue",
    "fail_degraded",
    "job_lifecycle",
    "live_run_sql",
    "requeue",
    "run_ended_sql",
    "run_has_ended",
    "settle_ended",
    "settle_for_run",
]
