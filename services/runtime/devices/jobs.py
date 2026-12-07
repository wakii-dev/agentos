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

Status transitions — this module and `jobs_transitions` are the only writers of
`edge_jobs.status` (the server-decided ones live there, TD-0604):

    queued ──lease_next──> leased ──report──> running ──report──> succeeded
      ^                      │                   │                failed
      │                      └───────────────────┴──────────────> degraded
      └──────────requeue─────────────────────────────────────────────┘
                                                 cancel_for_device ─> degraded
    any live status ──settle_for_run (run ended)──> cancelled
"""
from __future__ import annotations

import logging
from typing import Any

from .capabilities import DeviceCapabilityError, permits, required_capability
from .ids import is_device_id, is_job_id, mint_job_id
from .job_reasons import PARKED_REASONS

logger = logging.getLogger("agentos.runtime.devices.jobs")

#: `edge-job.schema.json#/$defs/EdgeJobKind`, mirrored in the DDL CHECK. There is
#: deliberately no `op`: no interpreter runs on a user's machine.
JOB_KIND_VALUES: tuple[str, ...] = (
    "replay_web", "record_web", "file_read", "file_write", "desktop_action",
    "replay_test", "session_probe", "open_login",
)

#: Kinds that belong to no shift (spec teach-recorded-workflow-e2e D-6 / D-11): the DB
#: `run_id` is NULL and `chk_edge_jobs_linkage` demands `test_replay_id` / `probe_id`
#: instead. Created through `create_runless`, never `create_or_reuse`.
RUNLESS_KINDS: frozenset[str] = frozenset({"replay_test", "session_probe", "open_login"})

#: `degrade_reason` values this module writes. They are the vocabulary a person
#: resolves against, so they are named here rather than spelled at call sites.
DEGRADE_LOGIN_REQUIRED = "login_required"
DEGRADE_DEVICE_REVOKED = "device_revoked"
DEGRADE_GRANT_MISS = "grant_miss"
DEGRADE_TIMEOUT = "timeout"
DEGRADE_APPROVAL_TIMEOUT = "approval_timeout"
#: Spec mcp-enablement R-13 — why a host stopped a form submit (L3) before sending it.
#: None is resolvable by waiting: the person said no, did not answer in time, or the
#: reference / the filled values did not match. The step stops and names the reason.
DEGRADE_WRITE_NOT_CONFIRMED = "write_not_confirmed"
DEGRADE_WRITE_CONFIRM_TIMEOUT = "write_confirm_timeout"
DEGRADE_WRITE_REF_INVALID = "write_ref_invalid"
DEGRADE_WRITE_CONFIRM_MISMATCH = "write_confirm_mismatch"
#: Spec teach-recorded-workflow-e2e R-8 / R-20 — the host stopped because the signed-in
#: account is not the row's account, or the browser profile it was told to use is
#: missing / cannot run the extension. None is fixed by waiting.
DEGRADE_ACCOUNT_MISMATCH = "account_mismatch"
DEGRADE_PROFILE_MISSING = "profile_missing"
DEGRADE_PROFILE_UNAVAILABLE = "profile_unavailable"
#: Reasons a person can clear by acting on their machine (log in, grant a folder, link a
#: new laptop, type a code, run again: `job_reasons`). Any other stays put: re-queueing a cause nobody addressed is a loop.
RESOLVABLE_DEGRADE_REASONS: frozenset[str] = frozenset({
    DEGRADE_LOGIN_REQUIRED,
    DEGRADE_DEVICE_REVOKED,
    DEGRADE_GRANT_MISS,
    DEGRADE_APPROVAL_TIMEOUT,
}) | PARKED_REASONS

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
    "dispatch_seq, acked_at, profile, test_replay_id, probe_id"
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
    profile: dict | None = None,
    device_id: str | None = None,
) -> dict:
    """Queue one machine step, or return the row a previous attempt queued.

    Idempotent through the schema, not through a read-then-write: `(run_id,
    step_id)` is `UNIQUE`, so `ON CONFLICT DO NOTHING` lets the database decide
    the winner when a Temporal retry and the original attempt race. Without that,
    one step could fan out into two uploads from the user's laptop.

    `user_scope` is the shift's initiator. It is required: a machine step with no
    owner has nowhere legitimate to run, and defaulting it to "anyone" is exactly
    the cross-user leak this function exists to prevent. `device_id` pins it to one of
    their machines (a download into that machine's write grant, TD-1135).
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
        "(job_id, tenant_id, run_id, step_id, device_id, user_scope, kind, payload, "
        " status, timeout_at, profile) "
        "VALUES (?,?,?,?,?,?,?,?, 'queued', NOW() + make_interval(secs => ?), ?) "
        "ON CONFLICT (run_id, step_id) DO NOTHING "
        "RETURNING job_id",
        (job_id, tenant_id, run_id, step_id, device_id, user_scope, kind,
         store._json(payload), max(1, int(timeout_s)),
         store._json(profile) if profile is not None else None),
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


def create_runless(
    store: Any, connection: Any, *, tenant_id: str, kind: str, step_id: str,
    payload: dict, user_scope: str, timeout_s: int, profile: dict,
    test_replay_id: str | None = None, probe_id: str | None = None,
    device_id: str | None = None,
) -> dict:
    """Queue a job of no shift (`RUNLESS_KINDS`): always a NEW row keyed by its link
    (`chk_edge_jobs_linkage`). `device_id` pins it to one machine, else `user_scope`."""
    if kind not in RUNLESS_KINDS:
        raise DeviceJobError(f"Loại việc {kind!r} phải thuộc một ca làm.")
    if not tenant_id or not user_scope or not step_id:
        raise DeviceJobError("Thiếu đơn vị, người chạy hoặc mã bước cho việc trên máy.")
    if not isinstance(payload, dict) or not isinstance(profile, dict):
        raise DeviceJobError("`payload` và `profile` của việc trên máy phải là đối tượng.")
    job_id = mint_job_id()
    store._exec(
        connection,
        "INSERT INTO edge_jobs (job_id, tenant_id, run_id, step_id, device_id, "
        "user_scope, kind, payload, status, timeout_at, profile, test_replay_id, probe_id) "
        "VALUES (?,?,NULL,?,?,?,?,?, 'queued', NOW() + make_interval(secs => ?), ?,?,?)",
        (job_id, tenant_id, step_id, device_id, user_scope, kind, store._json(payload),
         max(1, int(timeout_s)), store._json(profile), test_replay_id, probe_id))
    logger.info("edge job queued (run-less) id=%s kind=%s scope=%s device=%s",
                job_id, kind, user_scope, device_id)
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
    "created_at", "started_at", "finished_at", "profile", "test_replay_id", "probe_id",
)


def to_wire(job: dict) -> dict:
    """Project a row onto the `EdgeJob` contract shape.

    Deliberately a whitelist, not a blacklist: a column added to `edge_jobs`
    later cannot silently start travelling to user machines (`lease_pod` names a
    cluster pod, `tenant_id` is server bookkeeping — neither is the machine's
    business). A test validates the output of this function against the published
    schema, so the two cannot drift apart unnoticed.
    """
    wire = {field: job.get(field) for field in _WIRE_FIELDS if field in job}
    if not wire.get("run_id"):
        # A run-less job (`RUNLESS_KINDS`): the contract keeps `run_id` a non-empty
        # string, so it carries the correlation id (edge-job.schema.json `run_id`).
        wire["run_id"] = job.get("test_replay_id") or job.get("probe_id")
    return wire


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

    scope = ("tenant_id = ? AND status = 'queued' "
             "AND (device_id = ? OR (device_id IS NULL AND user_scope = ?))")
    scope_params = (device["tenant_id"], device_id, device["user_sub"])
    # I-2: a job whose run has ended is settled here, in the lease transaction,
    # so it is never delivered and cannot occupy the bounded scan below.
    settle_ended(store, connection, scope_sql=scope, params=scope_params)
    candidates = store._fetchall(
        connection,
        f"SELECT {_JOB_COLUMNS} FROM edge_jobs "
        f"WHERE {scope} AND timeout_at > NOW() AND {live_run_sql()} "
        "ORDER BY created_at "
        "LIMIT ? FOR UPDATE SKIP LOCKED",
        (*scope_params, _LEASE_SCAN_LIMIT),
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


# Re-exported so callers keep one import (`jobs_module.requeue`). Imported last:
# `jobs_transitions` reads this module's constants and `get_job`.
from .jobs_transitions import (  # noqa: E402
    RUN_ENDED_STATUSES, cancel_for_device, expire_overdue, job_lifecycle,
    live_run_sql, requeue, run_has_ended, settle_ended, settle_for_run,
)

__all__ = [
    "RUN_ENDED_STATUSES",
    "job_lifecycle",
    "live_run_sql",
    "run_has_ended",
    "settle_ended",
    "settle_for_run",
    "DEGRADE_ACCOUNT_MISMATCH",
    "DEGRADE_APPROVAL_TIMEOUT",
    "DEGRADE_PROFILE_MISSING",
    "DEGRADE_PROFILE_UNAVAILABLE",
    "DEGRADE_DEVICE_REVOKED",
    "DEGRADE_GRANT_MISS",
    "DEGRADE_LOGIN_REQUIRED",
    "DEGRADE_TIMEOUT",
    "DEGRADE_WRITE_CONFIRM_MISMATCH",
    "DEGRADE_WRITE_CONFIRM_TIMEOUT",
    "DEGRADE_WRITE_NOT_CONFIRMED",
    "DEGRADE_WRITE_REF_INVALID",
    "DeviceJobError",
    "DuplicateReport",
    "JOB_KIND_VALUES",
    "RESOLVABLE_DEGRADE_REASONS",
    "RUNLESS_KINDS",
    "TERMINAL_STATUSES",
    "cancel_for_device",
    "create_or_reuse",
    "create_runless",
    "expire_overdue",
    "get_job",
    "job_for_step",
    "lease_next",
    "report",
    "requeue",
    "to_wire",
]
