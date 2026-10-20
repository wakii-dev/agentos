"""The per-device outbox: create a machine step, lease it, report it, resolve it.

`lease_next` is the **only** reader of queued work, and its `WHERE` clause is
where BYOT is enforced: a row is offered to a socket only when the row is pinned
to that exact machine, or is unpinned and scoped to the *connected machine's own*
`user_sub`. The scope is read from the authenticated `edge_devices` row — never
from anything the client sent — so there is no input that makes one person's work
visible to another person's laptop.

Why an outbox per device and not a work queue: a competing-consumer queue hands a
job to whichever pod reads first, and only the pod holding that machine's socket
can actually deliver it (ADR-0066 §4, alternative A8). Leasing by device id keeps
delivery and ownership the same decision.

Status transitions this module allows — nothing else writes `edge_jobs.status`:

    queued ──lease_next──> leased ──report──> running ──report──> succeeded
      ^                      │                   │                failed
      │                      └───────────────────┴──────────────> degraded
      └──────────requeue─────────────────────────────────────────────┘
                                                 cancel_for_device ─> degraded
"""
from __future__ import annotations

import logging
from typing import Any

from .capabilities import DeviceCapabilityError, permits, required_capability
from .ids import is_device_id, is_job_id, mint_job_id

logger = logging.getLogger("agentos.runtime.devices.jobs")

#: `edge-job.schema.json#/$defs/EdgeJobKind`, mirrored in the DDL CHECK. There is
#: deliberately no `op`: no interpreter runs on a user's machine.
JOB_KIND_VALUES: tuple[str, ...] = (
    "replay_web", "record_web", "file_read", "file_write", "desktop_action",
)

#: `degrade_reason` values this module writes. They are the vocabulary a person
#: resolves against, so they are named here rather than spelled at call sites.
DEGRADE_LOGIN_REQUIRED = "login_required"
DEGRADE_DEVICE_REVOKED = "device_revoked"
DEGRADE_GRANT_MISS = "grant_miss"
DEGRADE_TIMEOUT = "timeout"
DEGRADE_APPROVAL_TIMEOUT = "approval_timeout"

#: Reasons a person can clear by acting on their machine (log in, grant a folder,
#: link a replacement laptop). Anything else stays put: re-queueing a job whose
#: cause has not been addressed is a loop, not a retry.
RESOLVABLE_DEGRADE_REASONS: frozenset[str] = frozenset({
    DEGRADE_LOGIN_REQUIRED,
    DEGRADE_DEVICE_REVOKED,
    DEGRADE_GRANT_MISS,
    DEGRADE_APPROVAL_TIMEOUT,
})

#: Terminal statuses — a report cannot move a job out of one of these.
TERMINAL_STATUSES: frozenset[str] = frozenset({
    "succeeded", "failed", "resolved", "cancelled",
})

#: How many rows `lease_next` inspects per call before giving up. Bounded so one
#: machine that lacks a capability cannot make the gateway scan an entire backlog
#: on every poll.
_LEASE_SCAN_LIMIT = 20

_JOB_COLUMNS = (
    "job_id, tenant_id, run_id, step_id, device_id, user_scope, kind, payload, "
    "status, seq_last, lease_id, result_ref, error, degrade_reason, "
    "timeout_at, signaled_at, created_at, started_at, finished_at, "
    "dispatch_seq, acked_at"
)

# Fails at import if a kind ever gains an entry without a capability decision.
for _kind in JOB_KIND_VALUES:
    required_capability(_kind)
del _kind


class DeviceJobError(RuntimeError):
    """A refused outbox operation. `reason` ∈ {invalid, not_found, conflict}."""

    def __init__(self, message: str, *, reason: str = "invalid") -> None:
        self.reason = reason
        super().__init__(message)


class DuplicateReport(DeviceJobError):
    """A device->server frame at or below the job's `seq_last` (contract
    `EdgeFrameSeq`: "drop it, count it, do not error"). Raised so the caller can
    answer `{"accepted": false, "duplicate": true}` without writing anything —
    no status change, no audit row for a frame that was already applied."""

    def __init__(self, message: str) -> None:
        super().__init__(message, reason="duplicate")


def _row(record: Any) -> dict:
    return dict(record) if record is not None else {}


def _validate_kind(kind: object) -> str:
    if not isinstance(kind, str) or kind not in JOB_KIND_VALUES:
        raise DeviceJobError(
            f"Loại việc trên máy không hợp lệ: {kind!r}. "
            f"Chỉ nhận: {list(JOB_KIND_VALUES)}.")
    return kind


def create_or_reuse(
    store: Any,
    connection: Any,
    *,
    tenant_id: str,
    run_id: str,
    step_id: str,
    kind: str,
    payload: dict,
    user_scope: str,
    timeout_s: int,
) -> dict:
    """Queue one machine step, or return the row a previous attempt queued.

    Idempotent through the schema, not through a read-then-write: `(run_id,
    step_id)` is `UNIQUE`, so `ON CONFLICT DO NOTHING` lets the database decide
    the winner when a Temporal retry and the original attempt race. Without that,
    one step could fan out into two uploads from the user's laptop.

    `user_scope` is the shift's initiator. It is required: a machine step with no
    owner has nowhere legitimate to run, and defaulting it to "anyone" is exactly
    the cross-user leak this function exists to prevent.
    """
    if not tenant_id:
        raise DeviceJobError("Không xác định được đơn vị (tenant).")
    if not run_id or not step_id:
        raise DeviceJobError("Thiếu run_id hoặc step_id cho bước chạy trên máy.")
    if not user_scope:
        raise DeviceJobError(
            "Không xác định được người chạy — bước trên máy phải thuộc về một người.")
    _validate_kind(kind)
    if not isinstance(payload, dict):
        raise DeviceJobError("`payload` của việc trên máy phải là một đối tượng.")

    job_id = mint_job_id()
    inserted = store._fetchone(
        connection,
        "INSERT INTO edge_jobs "
        "(job_id, tenant_id, run_id, step_id, user_scope, kind, payload, "
        " status, timeout_at) "
        "VALUES (?,?,?,?,?,?,?, 'queued', NOW() + make_interval(secs => ?)) "
        "ON CONFLICT (run_id, step_id) DO NOTHING "
        "RETURNING job_id",
        (job_id, tenant_id, run_id, step_id, user_scope, kind,
         store._json(payload), max(1, int(timeout_s))),
    )
    if inserted is None:
        existing = _row(store._fetchone(
            connection,
            f"SELECT {_JOB_COLUMNS} FROM edge_jobs "
            "WHERE run_id = ? AND step_id = ?",
            (run_id, step_id),
        ))
        if not existing:  # pragma: no cover - the conflict proves the row exists
            raise DeviceJobError("Không đọc được việc đã tạo trước đó.",
                                 reason="conflict")
        if existing["tenant_id"] != tenant_id or existing["user_scope"] != user_scope:
            # A different tenant or person already owns this (run, step). That is
            # not a retry of the same work, so it must not be reused silently.
            raise DeviceJobError(
                "Bước này đã tồn tại với chủ sở hữu khác.", reason="conflict")
        return existing
    logger.info("edge job queued id=%s run=%s step=%s kind=%s scope=%s",
                job_id, run_id, step_id, kind, user_scope)
    return get_job(store, connection, job_id=job_id, tenant_id=tenant_id)


def get_job(
    store: Any, connection: Any, *, job_id: str, tenant_id: str | None = None,
) -> dict:
    """One job. `tenant_id` given → it must belong to that tenant."""
    if not is_job_id(job_id):
        raise DeviceJobError("Mã việc không hợp lệ.", reason="not_found")
    sql = f"SELECT {_JOB_COLUMNS} FROM edge_jobs WHERE job_id = ?"
    params: list[Any] = [job_id]
    if tenant_id is not None:
        sql += " AND tenant_id = ?"
        params.append(tenant_id)
    record = _row(store._fetchone(connection, sql, tuple(params)))
    if not record:
        raise DeviceJobError("Không tìm thấy việc.", reason="not_found")
    return record


def job_for_step(
    store: Any, connection: Any, *, run_id: str, step_id: str,
) -> dict | None:
    """The job of one step, if it was ever queued. Used by the placement seam."""
    return _row(store._fetchone(
        connection,
        f"SELECT {_JOB_COLUMNS} FROM edge_jobs WHERE run_id = ? AND step_id = ?",
        (run_id, step_id),
    )) or None


#: The fields `contracts/schemas/edge-job.schema.json` declares. That schema sets
#: `additionalProperties: false`, and the generated Rust newtypes refuse an
#: unknown member while deserialising — so a column that is ours alone
#: (`tenant_id`, `lease_id`, `lease_pod`, `signaled_at`) must be projected OUT
#: before a row goes on the wire, or the machine rejects the whole frame.
_WIRE_FIELDS: tuple[str, ...] = (
    "job_id", "run_id", "step_id", "device_id", "user_scope", "kind", "payload",
    "status", "seq_last", "result_ref", "error", "degrade_reason", "timeout_at",
    "created_at", "started_at", "finished_at",
)


def to_wire(job: dict) -> dict:
    """Project a row onto the `EdgeJob` contract shape.

    Deliberately a whitelist, not a blacklist: a column added to `edge_jobs`
    later cannot silently start travelling to user machines (`lease_pod` names a
    cluster pod, `tenant_id` is server bookkeeping — neither is the machine's
    business). A test validates the output of this function against the published
    schema, so the two cannot drift apart unnoticed.
    """
    return {field: job.get(field) for field in _WIRE_FIELDS if field in job}


def lease_next(
    store: Any,
    connection: Any,
    *,
    device_id: str,
    lease_id: str,
    lease_pod: str = "",
) -> dict | None:
    """Hand this machine its next piece of work, or `None`.

    The authenticated machine's row decides everything: its tenant, its person,
    and whether it holds the capability the job needs. Nothing is taken from the
    caller except the device id it already authenticated as.

    `FOR UPDATE SKIP LOCKED` lets two gateway pods lease concurrently without
    blocking each other, and a job a machine is not allowed to run is *skipped*,
    not failed — another laptop of the same person may well hold that capability.
    """
    if not is_device_id(device_id):
        raise DeviceJobError("Mã máy không hợp lệ.", reason="not_found")
    device = _row(store._fetchone(
        connection,
        "SELECT device_id, tenant_id, user_sub, status, capabilities "
        "FROM edge_devices WHERE device_id = ?",
        (device_id,),
    ))
    if not device:
        raise DeviceJobError("Không tìm thấy máy.", reason="not_found")
    if device["status"] != "active":
        # Defence in depth: the gateway should already have closed this socket.
        return None

    candidates = store._fetchall(
        connection,
        f"SELECT {_JOB_COLUMNS} FROM edge_jobs "
        "WHERE tenant_id = ? AND status = 'queued' AND timeout_at > NOW() "
        "  AND (device_id = ? OR (device_id IS NULL AND user_scope = ?)) "
        "ORDER BY created_at "
        "LIMIT ? FOR UPDATE SKIP LOCKED",
        (device["tenant_id"], device_id, device["user_sub"], _LEASE_SCAN_LIMIT),
    )
    for record in candidates:
        job = dict(record)
        try:
            allowed = permits(device["capabilities"], job["kind"])
        except DeviceCapabilityError:  # a kind this build does not know
            allowed = False
        if not allowed:
            continue
        store._exec(
            connection,
            "UPDATE edge_jobs SET status = 'leased', device_id = ?, "
            "lease_id = ?, lease_pod = ?, started_at = COALESCE(started_at, NOW()) "
            "WHERE job_id = ?",
            (device_id, lease_id, lease_pod[:128], job["job_id"]),
        )
        logger.info("edge job leased id=%s device=%s lease=%s", job["job_id"],
                    device_id, lease_id)
        return get_job(store, connection, job_id=job["job_id"])
    return None


def _device_status(store: Any, connection: Any, device_id: str) -> str:
    """``edge_devices.status`` for one machine, or ``""`` when there is no row.

    Read here rather than through ``registry`` on purpose: ``registry`` imports
    this module, so the dependency runs one way only. ``lease_next`` reads the
    same column from the same table a few lines below.
    """
    record = _row(store._fetchone(
        connection, "SELECT status FROM edge_devices WHERE device_id = ?",
        (device_id,)))
    return str(record.get("status") or "")


def report(
    store: Any,
    connection: Any,
    *,
    job_id: str,
    device_id: str,
    status: str,
    seq: int | None = None,
    result_ref: dict | None = None,
    error: str | None = None,
    degrade_reason: str | None = None,
    policy_version: int | None = None,
    decision_hash: str | None = None,
) -> dict:
    """Record what the machine said about a job it holds.

    Only the machine currently leasing the job may report on it, and a job that
    already reached a terminal status cannot be moved — a late duplicate frame
    from a reconnecting host is dropped rather than overwriting the outcome.

    The machine must also still be **active**. Revocation moves that machine's
    work to `degraded` (`cancel_for_device`) and the gateway closes the socket on
    its next presence beat, but a frame already in flight would otherwise arrive
    in between and move the job to `succeeded` — a revoked laptop completing a
    step, with a `result_ref` a later step would then read. `degraded` is
    deliberately not terminal (a person resolves it), so the status of the
    *machine* is what has to be checked here.

    A `degraded` report must name a reason: "waiting" without a cause is not
    resolvable by anyone, which would make it a failure wearing a nicer label.
    """
    if status not in {"running", "succeeded", "failed", "degraded"}:
        raise DeviceJobError(f"Trạng thái báo về không hợp lệ: {status!r}.")
    job = get_job(store, connection, job_id=job_id)
    if job["device_id"] != device_id:
        raise DeviceJobError("Việc này không thuộc máy đang báo kết quả.",
                             reason="conflict")
    device_status = _device_status(store, connection, device_id)
    if device_status != "active":
        # Not silently ignored: the gateway logs the refusal and the frame is
        # evidence that a retired machine is still talking.
        raise DeviceJobError(
            f"Máy không còn hoạt động ({device_status or 'không tìm thấy'}) — "
            "không nhận kết quả.", reason="conflict")
    if seq is not None:
        if int(seq) <= int(job.get("seq_last") or 0):
            # M5: a resend after a reconnect. Dropped, never re-applied — a stale
            # `running` must not pull a finished job back, nor audit it twice.
            logger.info("edge job report duplicate dropped id=%s seq=%s seq_last=%s",
                        job_id, seq, job.get("seq_last"))
            raise DuplicateReport("Khung báo cáo đã nhận trước đó.")
        # The machine's per-device device->server high-water mark; `resume`
        # hands it back to the gateway as `hello.resume_from`.
        store._exec(
            connection,
            "UPDATE edge_devices SET seq_in = GREATEST(seq_in, ?) WHERE device_id = ?",
            (int(seq), device_id))
    if job["status"] in TERMINAL_STATUSES:
        logger.info("edge job report ignored (already %s) id=%s", job["status"],
                    job_id)
        return job
    if status == "degraded" and not degrade_reason:
        raise DeviceJobError("Báo trạng thái chờ phải kèm lý do.")
    if status == "failed" and not error:
        raise DeviceJobError("Báo thất bại phải kèm mô tả lỗi.")

    finished = status in {"succeeded", "failed", "degraded"}
    store._exec(
        connection,
        "UPDATE edge_jobs SET status = ?, "
        "seq_last = GREATEST(seq_last, ?), "
        # `::jsonb` is required, not decorative: `Store._json` adapts to
        # PostgreSQL's `json`, and `COALESCE(json, jsonb)` is a hard
        # `CannotCoerce` error rather than an implicit cast.
        "result_ref = COALESCE(?::jsonb, result_ref), "
        "error = COALESCE(?, error), "
        "degrade_reason = ?, "
        "started_at = COALESCE(started_at, NOW()), "
        "finished_at = CASE WHEN ? THEN NOW() ELSE NULL END "
        "WHERE job_id = ?",
        (status, max(0, int(seq or 0)),
         store._json(result_ref) if result_ref is not None else None,
         (error or None), (degrade_reason or None), finished, job_id),
    )
    if policy_version is not None or decision_hash is not None:
        # Evidence columns are not in the DDL for this table; they travel on the
        # frame and are recorded by the caller's audit row (handoff IR-D4).
        logger.info("edge job evidence id=%s policy_version=%s decision_hash=%s",
                    job_id, policy_version, decision_hash)
    return get_job(store, connection, job_id=job_id)


def requeue(
    store: Any, connection: Any, *, job_id: str, tenant_id: str,
    user_scope: str | None = None,
) -> dict:
    """Put a resolvable, degraded job back in the outbox.

    This is the one transition back to `queued`, and it is how O-4 ends: the
    person logs in to the portal that was asking for an OTP and says "carry on".
    The pin to the previous machine is cleared, so linking a replacement laptop
    is also a valid resolution.

    The ceiling is `timeout_at`, the deadline the job was created with — past it
    there is nothing to resume, so the row stays degraded. There is deliberately
    no second "retry count" knob: one bound that the contract already carries
    cannot drift from the bound the gateway enforces.
    """
    job = get_job(store, connection, job_id=job_id, tenant_id=tenant_id)
    if user_scope is not None and job["user_scope"] != user_scope:
        raise DeviceJobError("Việc này không thuộc về bạn.", reason="not_found")
    if job["status"] != "degraded":
        raise DeviceJobError(
            f"Chỉ việc đang chờ mới chạy lại được (hiện: {job['status']}).",
            reason="conflict")
    reason = job.get("degrade_reason") or ""
    if reason not in RESOLVABLE_DEGRADE_REASONS:
        raise DeviceJobError(
            f"Lý do chờ {reason!r} không thể tự chạy lại.", reason="conflict")
    updated = store._exec(
        connection,
        "UPDATE edge_jobs SET status = 'queued', device_id = NULL, "
        "lease_id = NULL, lease_pod = NULL, degrade_reason = NULL, "
        "error = NULL, finished_at = NULL, dispatch_seq = NULL, acked_at = NULL, "
        # Frame seqs are per machine: the next holder starts its own numbering.
        "seq_last = 0 "
        "WHERE job_id = ? AND status = 'degraded' AND timeout_at > NOW()",
        (job_id,),
    )
    if not getattr(updated, "rowcount", 0):
        raise DeviceJobError(
            "Việc này đã quá hạn chờ, không chạy lại được.", reason="conflict")
    logger.info("edge job requeued id=%s (was %s)", job_id, reason)
    return get_job(store, connection, job_id=job_id, tenant_id=tenant_id)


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


def expire_overdue(store: Any, connection: Any, *, tenant_id: str) -> int:
    """Degrade jobs past their deadline. Returns how many.

    Kept here beside the other transitions so "what happens at `timeout_at`" has
    one answer; the caller decides when to sweep.
    """
    cursor = store._exec(
        connection,
        "UPDATE edge_jobs SET status = 'degraded', degrade_reason = ?, "
        "finished_at = NOW() "
        "WHERE tenant_id = ? AND timeout_at <= NOW() "
        "  AND status IN ('queued', 'leased', 'running')",
        (DEGRADE_TIMEOUT, tenant_id),
    )
    return int(getattr(cursor, "rowcount", 0) or 0)


__all__ = [
    "DEGRADE_APPROVAL_TIMEOUT",
    "DEGRADE_DEVICE_REVOKED",
    "DEGRADE_GRANT_MISS",
    "DEGRADE_LOGIN_REQUIRED",
    "DEGRADE_TIMEOUT",
    "DeviceJobError",
    "DuplicateReport",
    "JOB_KIND_VALUES",
    "RESOLVABLE_DEGRADE_REASONS",
    "TERMINAL_STATUSES",
    "cancel_for_device",
    "create_or_reuse",
    "expire_overdue",
    "get_job",
    "job_for_step",
    "lease_next",
    "report",
    "requeue",
    "to_wire",
]
