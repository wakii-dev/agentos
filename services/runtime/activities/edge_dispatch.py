"""``edge_dispatch`` activity — run one step on the person's own machine (T-10).

Harness mapping (rules §0): **Orchestration** (the placement seam) + **Security**
(the work is scoped to the shift's initiator and to a server-minted upload key) +
**Observability** (every dispatch and every outcome is an audit row).

Not a new step TYPE: like `mcp_call`, a machine step is `type:"activity"` +
`activity:"edge_dispatch"`, so the closed step vocabulary is untouched (AD-11).

BYOT, stated once
-----------------
The machine that runs the step is **the machine of the person the shift acts
for**, never something the step's inputs name. That person is:

* the **schedule's creator** for a scheduled firing (`_on_behalf_of`, stamped by
  `schedule_identity` and read through
  `session_runner_gate.resolve_run_actor` — the same helper the BYOT credential
  reads use, so one run cannot disagree with itself about whose session and
  whose laptop it may use); or
* `runs.initiator` for a manual run.

A workflow definition therefore cannot name somebody else's laptop, and
`devices.jobs.lease_next` re-checks the same scope against the authenticated
device row, so the rule is enforced at both ends of the hop.

O-5 falls out of this: at 07:00 there is no human in front of the run, so the
job queues for the person who armed the schedule and simply waits — `queued`,
not failed — until they open their laptop.

What this activity returns, and what it refuses to return
---------------------------------------------------------
It returns normally **only** when the machine reported `succeeded`. Everything
else raises:

| Situation | Raised | Retryable by Temporal |
|---|---|---|
| machine offline / not linked yet | `EdgeStepWaiting("awaiting_device")` | yes |
| machine asked for a login (OTP) | `EdgeStepWaiting("awaiting_login")` | yes |
| machine lacks the capability | `EdgeStepGrantMissing` (a `ValueError`) | no — deterministic |
| the job failed on the machine | `ApplicationError(EdgeJobFailed)` | no — the row is terminal |
| the host's policy refused it (`HOST_HARD_DENIALS`) | `ApplicationError(EdgeJobDenied)` | no — waiting changes nothing |
| the job passed its deadline | `EdgeDispatchError` | yes, bounded |

The alternative — returning `{"ok": false}` — would let the next step read a file
that was never produced, which is precisely the silent-wrong rules §0 inv. 4
forbids. Raising keeps the shift visibly parked on a person.

Waiting is implemented as "poll, then hand back to Temporal"
------------------------------------------------------------
One attempt waits at most `MAX_WAIT_SECONDS`, heartbeating throughout, and then
raises `EdgeStepWaiting`. Temporal re-runs the activity, which finds the SAME job
row (`(run_id, step_id)` is unique) and keeps waiting. So "the laptop was off at
07:00 and came back at 09:00" needs no workflow change at all — only a step-level
retry policy generous enough to span it, which is DSL data:

    {"id": "tai-bang-ke", "type": "activity", "activity": "edge_dispatch",
     "retry_policy": {"max_attempts": 0, "initial_interval_s": 60,
                      "max_interval_s": 900},
     "inputs": {"kind": "replay_web", "recording_id": "rec_…",
                "filename": "bang-ke.xlsx"}}

`max_attempts: 0` is Temporal's "unlimited"; the default is 3, which is ~90
minutes of waiting and is not enough for an overnight schedule (O-5).
"""
from __future__ import annotations

import asyncio
import logging
import time
from typing import Any

from .. import devices
from ..devices import artifacts, capabilities as caps_module, jobs as jobs_module
from ..devices import replay_payload
from ..session_runner_gate import RUN_ACTOR_INPUT_KEY, resolve_run_actor
from . import register
from ._db_uow import activity_audit, activity_connection
from ._heartbeat import heartbeating

logger = logging.getLogger("agentos.runtime.activities.edge_dispatch")

#: Longest one attempt waits before handing control back to Temporal. Sits inside
#: the 30-minute default `start_to_close_timeout` for an unregistered activity
#: name (`workflow._activity_timeout`) with room for the final writes.
MAX_WAIT_SECONDS = 25 * 60

#: Gap between polls. The gateway writes the terminal status the moment the frame
#: lands, so this is only the delay in *noticing*, not in delivering.
POLL_INTERVAL_SECONDS = 2.0

#: Default deadline stamped on the job (`edge_jobs.timeout_at`). Spans a working
#: day so an overnight schedule survives; a step may shorten it via `timeout_s`.
DEFAULT_JOB_TIMEOUT_SECONDS = 12 * 3600

#: Kinds whose output is a file, so the job carries a presigned upload grant.
ARTIFACT_KINDS: frozenset[str] = frozenset({"replay_web", "record_web", "file_read"})

#: Delegation level a machine job carries when its step does not declare one
#: (`payload.level`, contracts/schemas/edge-job.schema.json $defs/EdgeJobLevel).
#: The host denies a job above the policy pack's `max_level` and reads a missing
#: level as 5, so the server always states one. B 2026-10-20: file_read L1,
#: replay_web L2; the rest chosen conservatively — a person drives a recording
#: (L1), a write changes their disk (L2), desktop automation stays above the
#: default ceiling (L3) until a pack raises it.
DEFAULT_LEVEL_BY_KIND: dict[str, int] = {
    "file_read": 1, "record_web": 1, "replay_web": 2, "file_write": 2,
    "desktop_action": 3,
}

#: Wait states this activity reports. `degrade_reason` on the job maps onto these.
WAIT_AWAITING_DEVICE = "awaiting_device"
WAIT_AWAITING_LOGIN = "awaiting_login"
WAIT_AWAITING_GRANT = "awaiting_grant"

_REASON_TO_WAIT_STATE: dict[str, str] = {
    jobs_module.DEGRADE_LOGIN_REQUIRED: WAIT_AWAITING_LOGIN,
    jobs_module.DEGRADE_DEVICE_REVOKED: WAIT_AWAITING_DEVICE,
    jobs_module.DEGRADE_GRANT_MISS: WAIT_AWAITING_GRANT,
    jobs_module.DEGRADE_APPROVAL_TIMEOUT: WAIT_AWAITING_GRANT,
}

#: `degrade_reason`s the host's enforcer reports when its POLICY refuses a job
#: (apps/cowork/src-tauri/src/enforcer.rs + policy.rs). Waiting fixes none of
#: them — the pack, the level, the write rule or the allowlist has to change — so
#: they fail the step at once, naming the reason (B-4), instead of parking it as
#: `awaiting_device` for a laptop that is in fact online. `grant_miss` is NOT
#: here: a person resolves it by granting a folder (`awaiting_grant`).
HOST_HARD_DENIALS: frozenset[str] = frozenset({
    "policy_invalid", "level_exceeded", "write_denied", "allowlist_miss",
})

#: Inputs the workflow engine threads in; they are not part of the job payload.
_CONTROL_KEYS = frozenset({
    "_run_id", "_inputs", "_step_config", "_tenant_id", "_task_id", "_capability",
    "_initiator", "_approval_id", "_approval_decision",
    "kind", "step_id", "run_id", "timeout_s", "filename", "content_type",
})


class EdgeDispatchError(RuntimeError):
    """The machine step could not be completed. `reason` is a bounded category."""

    def __init__(self, message: str, *, reason: str = "failed") -> None:
        self.reason = reason
        super().__init__(message)


class EdgeStepWaiting(EdgeDispatchError):
    """The step is parked on a person: no machine online, or a login is needed.

    A `RuntimeError`, deliberately — Temporal's default policy marks `ValueError`
    non-retryable, and this state *must* be retried: the retry is how the shift
    resumes when the laptop comes back.
    """

    def __init__(self, state: str, message: str, *, job_id: str = "") -> None:
        self.state = state
        self.job_id = job_id
        super().__init__(message, reason=state)


class EdgeStepGrantMissing(ValueError):
    """No machine of this person holds the capability the step needs.

    A `ValueError` so Temporal does **not** retry: no amount of waiting grants a
    capability. The person resolves it by approving it on their machine, and the
    shift is re-run.
    """


def _resolve_run(
    store: Any, connection: Any, run_id: str, ctx: dict,
) -> tuple[str, str]:
    """`(tenant_id, actor_sub)` — the tenant, and WHOSE machine may run this.

    The tenant always comes from the `runs` row: it is an isolation boundary, so
    it may never be something a workflow definition can state.

    The actor is the person the shift acts for, resolved in this order:

    1. `session_runner_gate.resolve_run_actor(ctx)` — the run's own declaration.
       The scheduled path stamps `_on_behalf_of` with the schedule's creator
       (`schedule_identity`/`session_runner_gate.stamp_schedule_actor`), which is
       the whole of O-5: a 07:00 firing has no human in front of it, so the
       machine step belongs to whoever armed the schedule. The same helper is
       what the BYOT session reads use, so a machine step and a credential read
       in the same run can never disagree about who the run is for.
    2. `runs.initiator` — the manual path, where `routes_runs` sets it to the
       confirming user.

    Neither available ⇒ fail loud. A run started by a digital worker or by the
    system has no human whose machine this could legitimately be, and `ScheduledRunWorkflow` stamps
    the literal `scheduler` as initiator — comparing a machine owner against the
    string "scheduler" would either deny forever or, worse, invite a bypass.
    """
    record = store._fetchone(
        connection,
        "SELECT tenant_id, initiator FROM runs WHERE run_id = ?", (run_id,))
    if record is None:
        raise EdgeDispatchError(
            f"Không tìm thấy ca làm {run_id!r} để chạy bước trên máy.",
            reason="not_found")
    row = dict(record)
    tenant_id = row.get("tenant_id") or ""

    declared = resolve_run_actor(ctx if isinstance(ctx, dict) else {})
    if declared:
        return tenant_id, declared

    initiator = (row.get("initiator") or "").strip()
    if initiator.startswith("user:") and len(initiator) > len("user:"):
        return tenant_id, initiator[len("user:"):]
    raise EdgeDispatchError(
        "Bước chạy trên máy cần biết nó chạy cho ai: ca làm không có người "
        f"khởi tạo và cũng không khai `{RUN_ACTOR_INPUT_KEY}` "
        f"(initiator hiện tại: {initiator or 'rỗng'!r}). Lịch chạy phải ghi "
        "người đặt lịch.",
        reason="no_owner")


def job_level(inputs: dict, kind: str) -> int:
    """The delegation level this machine job runs at: the step's `level`, else
    the per-kind default. A malformed level, or a kind with no default, is a
    configuration error raised HERE — never a job pushed down without a level
    for the host to read as "5" and refuse after the shift has already waited."""
    declared = inputs.get("level")
    if declared is None:
        if kind not in DEFAULT_LEVEL_BY_KIND:
            raise EdgeStepGrantMissing(
                f"Bước trên máy loại {kind!r} chưa có mức uỷ quyền mặc định — "
                "khai `level` (0–5) trong bước.")
        return DEFAULT_LEVEL_BY_KIND[kind]
    if isinstance(declared, bool) or not isinstance(declared, int) or not 0 <= declared <= 5:
        raise EdgeStepGrantMissing(
            f"`level` của bước trên máy phải là số nguyên 0–5, nhận {declared!r}.")
    return declared


def _job_payload(inputs: dict, *, kind: str, level: int, tenant_id: str, run_id: str,
                 step_id: str) -> tuple[dict, str]:
    """`(payload, expected_object_key)` — what the machine is told to do.

    Everything the step declared is passed through except the engine's own
    inputs, so a new kind of machine work needs no change here. "The engine's
    own" is a **prefix rule**, not only the `_CONTROL_KEYS` list: every value the
    workflow engine threads into an activity is `_`-prefixed, and this payload
    leaves the cluster and is stored in `edge_jobs.payload`. A list would have to
    be updated every time the engine gained a key — and the failure mode of
    forgetting is that internal context travels to a user's laptop, which is the
    wrong direction to fail in (`devices/__init__.py` invariant 5). A step that
    genuinely needs a value on the machine names it without an underscore.

    The upload grant is added for the kinds that produce a file; the key is
    minted server-side and is what `artifacts.verify_result_ref` later holds the
    report to.
    """
    payload = {k: v for k, v in inputs.items()
               if not k.startswith("_") and k not in _CONTROL_KEYS}
    payload["kind"] = kind
    payload["level"] = level
    expected_key = ""
    if kind in ARTIFACT_KINDS:
        expected_key = artifacts.mint_object_key(
            tenant_id=tenant_id, run_id=run_id, step_id=step_id,
            filename=inputs.get("filename"))
        content_type = inputs.get("content_type")
        payload["upload"] = artifacts.presign_put(
            expected_key,
            content_type=content_type if isinstance(content_type, str) else None)
    return payload, expected_key


def _assert_capability_reachable(
    store: Any, connection: Any, *, tenant_id: str, user_sub: str, kind: str,
) -> None:
    """Refuse early when no machine of this person could ever run the step.

    The distinction matters: "your laptop is closed" is something waiting fixes,
    while "none of your machines may read files" is not — so the second one fails
    fast with a message naming the capability instead of parking the shift until
    a deadline nobody is watching.
    """
    linked = devices.active_devices_for(
        store, connection, tenant_id=tenant_id, user_sub=user_sub,
        online_only=False)
    if not linked:
        return  # nothing linked yet → a wait, handled by the caller
    needed = caps_module.required_capability(kind)
    if not any(caps_module.permits(d.get("capabilities"), kind) for d in linked):
        raise EdgeStepGrantMissing(
            f"Chưa có máy nào của bạn được cấp quyền {needed!r} để chạy bước này. "
            "Hãy mở Bàn làm việc và cấp quyền cho máy.")


def _terminal_outputs(job: dict, *, expected_key: str) -> dict:
    """Validate a succeeded job and shape the step's outputs."""
    result_ref: dict = {}
    if expected_key:
        try:
            result_ref = artifacts.verify_result_ref(
                job.get("result_ref"), expected_key=expected_key)
        except ValueError as exc:
            # The machine reported success but did not put the bytes where the
            # server authorised. Downstream steps must not read that.
            raise EdgeDispatchError(
                f"Kết quả từ máy không hợp lệ: {exc}", reason="bad_result") from exc
    return {
        "ok": True,
        "job_id": job["job_id"],
        "device_id": job.get("device_id"),
        "kind": job["kind"],
        "status": job["status"],
        # Flattened for the DAG blackboard, the same convention as `mcp_call`:
        # a later step binds `${<step>.object_key}` or the bare `${object_key}`.
        "object_key": result_ref.get("object_key"),
        "sha256": result_ref.get("sha256"),
        "bytes": result_ref.get("bytes"),
        "result_ref": result_ref or None,
    }


def _wait_state_for(job: dict) -> str:
    reason = (job.get("degrade_reason") or "").strip()
    return _REASON_TO_WAIT_STATE.get(reason, WAIT_AWAITING_DEVICE)


@register("edge_dispatch")
async def edge_dispatch(ctx: Any, **inputs: Any) -> dict:
    """Queue one machine step for the shift's initiator and wait for its result.

    Returns the shape in `_terminal_outputs` on success. See the module docstring
    for every other outcome — none of them return normally.
    """
    ctx = ctx if isinstance(ctx, dict) else {}
    store = ctx.get("store")
    if store is None:
        raise EdgeDispatchError(
            "Không có kết nối dữ liệu để giao việc cho máy.", reason="config")

    run_id = inputs.get("run_id") or inputs.get("_run_id") or ctx.get("run_id")
    step_id = inputs.get("step_id") or inputs.get("_task_id")
    if not run_id or not step_id:
        raise EdgeDispatchError(
            "Bước chạy trên máy thiếu run_id hoặc step_id.", reason="config")
    kind = inputs.get("kind")
    if not isinstance(kind, str) or kind not in jobs_module.JOB_KIND_VALUES:
        raise EdgeStepGrantMissing(
            f"`kind` của bước trên máy không hợp lệ: {kind!r}. "
            f"Chỉ nhận: {list(jobs_module.JOB_KIND_VALUES)}.")
    level = job_level(inputs, kind)
    timeout_s = int(inputs.get("timeout_s") or DEFAULT_JOB_TIMEOUT_SECONDS)

    # ── Queue (or re-find) the job ───────────────────────────────────────────
    with activity_connection(ctx, store) as connection:
        tenant_id, user_sub = _resolve_run(store, connection, str(run_id), ctx)
        _assert_capability_reachable(
            store, connection, tenant_id=tenant_id, user_sub=user_sub, kind=kind)
        payload, expected_key = _job_payload(
            inputs, kind=kind, level=level, tenant_id=tenant_id, run_id=str(run_id),
            step_id=str(step_id))
        if kind == "replay_web":  # R-5: steps come from the recording, never the definition
            try:
                payload.update(replay_payload.replay_web_material(
                    store, connection, tenant_id=tenant_id,
                    recording_id=inputs.get("recording_id"),
                    fixed_params=inputs.get("dynamic_params"),
                    run_inputs=ctx.get("inputs") or inputs.get("_inputs")))
            except replay_payload.ReplayPayloadError as exc:
                activity_audit(
                    ctx, store, connection=connection, run_id=str(run_id),
                    actor=f"user:{user_sub}", event_type="edge.job.refused",
                    tenant_id=tenant_id, payload={"step_id": str(step_id), "reason": exc.reason,
                                                  "recording_id": inputs.get("recording_id")})
                connection.commit()
                raise replay_payload.refusal(exc) from exc
        job = jobs_module.create_or_reuse(
            store, connection, tenant_id=tenant_id, run_id=str(run_id),
            step_id=str(step_id), kind=kind, payload=payload,
            user_scope=user_sub, timeout_s=timeout_s)
        online = devices.active_devices_for(
            store, connection, tenant_id=tenant_id, user_sub=user_sub)
        activity_audit(
            ctx, store, connection=connection, run_id=str(run_id),
            actor=f"user:{user_sub}", event_type="edge.job.dispatched",
            tenant_id=tenant_id,
            payload={"job_id": job["job_id"], "step_id": str(step_id),
                     "kind": kind, "object_key": expected_key or None,
                     "devices_online": len(online)})
        connection.commit()

    logger.info("edge_dispatch job=%s run=%s step=%s kind=%s online_devices=%s",
                job["job_id"], run_id, step_id, kind, len(online))

    # ── Wait for the machine ─────────────────────────────────────────────────
    deadline = time.monotonic() + MAX_WAIT_SECONDS
    async with heartbeating("edge_dispatch", detail={"job_id": job["job_id"]}):
        while True:
            status = job["status"]
            if status == "succeeded":
                return _record_outcome(ctx, store, job, run_id=str(run_id),
                                       tenant_id=tenant_id, user_sub=user_sub,
                                       expected_key=expected_key)
            if status == "failed":
                # Terminal on the machine: the job row is unique per (run_id, step_id), so a
                # Temporal retry would only re-read the SAME failed row — three attempts and
                # ~3 minutes of "running" for an outcome already decided (O-8k E2E,
                # `host_restarted`). Fail the step now, non-retryable.
                from temporalio.exceptions import ApplicationError

                raise ApplicationError(
                    f"Bước chạy trên máy thất bại: {job.get('error') or 'không rõ lý do'}",
                    type="EdgeJobFailed", non_retryable=True)
            reason = (job.get("degrade_reason") or "").strip()
            if status == "degraded" and reason in HOST_HARD_DENIALS:
                from temporalio.exceptions import ApplicationError

                raise ApplicationError(
                    f"Máy từ chối chạy bước này theo chính sách ({reason}): "
                    f"{_DENIAL_HINTS[reason]}",
                    reason, type="EdgeJobDenied", non_retryable=True)
            if status in ("degraded", "cancelled"):
                state = _wait_state_for(job)
                raise EdgeStepWaiting(
                    state, _wait_message(state), job_id=job["job_id"])
            if time.monotonic() >= deadline:
                state = (WAIT_AWAITING_DEVICE if not online
                         else "awaiting_result")
                raise EdgeStepWaiting(
                    state, _wait_message(state), job_id=job["job_id"])

            await asyncio.sleep(POLL_INTERVAL_SECONDS)
            with activity_connection(ctx, store) as connection:
                job = jobs_module.get_job(
                    store, connection, job_id=job["job_id"], tenant_id=tenant_id)


_DENIAL_HINTS: dict[str, str] = {
    "policy_invalid": "máy chưa có chính sách hợp lệ (thiếu, hết hạn hoặc sai chữ ký).",
    "level_exceeded": "mức uỷ quyền của bước cao hơn mức tối đa máy cho phép.",
    "write_denied": "chính sách máy không cho phép ghi/xoá/gửi.",
    "allowlist_miss": "trang web hoặc ứng dụng không nằm trong danh sách cho phép.",
}


def _wait_message(state: str) -> str:
    return {
        WAIT_AWAITING_DEVICE: (
            "Đang chờ máy của bạn mở và kết nối Bàn làm việc để chạy bước này."),
        WAIT_AWAITING_LOGIN: (
            "Cần bạn đăng nhập trên máy (cổng yêu cầu OTP), sau đó bấm chạy tiếp."),
        WAIT_AWAITING_GRANT: (
            "Bước này cần bạn cấp thêm quyền cho máy, sau đó bấm chạy tiếp."),
    }.get(state, "Đang chờ máy báo kết quả của bước này.")


def _record_outcome(
    ctx: dict, store: Any, job: dict, *, run_id: str, tenant_id: str,
    user_sub: str, expected_key: str,
) -> dict:
    """Validate the result, audit it, and return the step's outputs."""
    outputs = _terminal_outputs(job, expected_key=expected_key)
    with activity_connection(ctx, store) as connection:
        activity_audit(
            ctx, store, connection=connection, run_id=run_id,
            actor=f"user:{user_sub}", event_type="edge.job.succeeded",
            tenant_id=tenant_id,
            payload={"job_id": job["job_id"], "device_id": job.get("device_id"),
                     "kind": job["kind"], "object_key": outputs.get("object_key"),
                     "bytes": outputs.get("bytes")})
        connection.commit()
    return outputs


__all__ = [
    "ARTIFACT_KINDS",
    "DEFAULT_LEVEL_BY_KIND",
    "job_level",
    "DEFAULT_JOB_TIMEOUT_SECONDS",
    "EdgeDispatchError",
    "EdgeStepGrantMissing",
    "EdgeStepWaiting",
    "HOST_HARD_DENIALS",
    "MAX_WAIT_SECONDS",
    "POLL_INTERVAL_SECONDS",
    "WAIT_AWAITING_DEVICE",
    "WAIT_AWAITING_GRANT",
    "WAIT_AWAITING_LOGIN",
    "edge_dispatch",
]
