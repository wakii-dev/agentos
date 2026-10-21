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
| the job passed `timeout_at` | `ApplicationError(EdgeJobExpired)` | no — names the cause |
| the run ended (cancelled / failed / done) | `ApplicationError(EdgeRunEnded)` | no — job settled `cancelled` |

The last two are the bound on a machine step's unlimited retry policy: every
attempt and every poll re-applies `devices.jobs_transitions.job_lifecycle`, and
the raising lives in `_edge_outcome.raise_for` (TD-0596, I-2).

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
from ..devices import recording_effect, replay_payload, write_approvals
from ..session_runner_gate import RUN_ACTOR_INPUT_KEY, resolve_run_actor
from . import register
from ._edge_outcome import (
    HOST_HARD_DENIALS, WAIT_AWAITING_DEVICE, WAIT_AWAITING_GRANT, WAIT_AWAITING_LOGIN,
    EdgeDispatchError, EdgeStepGrantMissing, EdgeStepWaiting, _wait_message, raise_for,
)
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

#: Inputs the workflow engine threads in; they are not part of the job payload.
_CONTROL_KEYS = frozenset({
    "_run_id", "_inputs", "_step_config", "_tenant_id", "_task_id", "_capability",
    "_initiator", "_approval_id", "_approval_decision",
    "kind", "step_id", "run_id", "timeout_s", "filename", "content_type", "expect",
})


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
        if jobs_module.run_has_ended(store, connection, run_id=str(run_id)):
            # Queue nothing for a dead run, and end what an earlier attempt queued.
            jobs_module.settle_for_run(store, connection, run_id=str(run_id))
            connection.commit()
            raise_for({"status": "cancelled"}, "run_ended", linked_devices=-1)
        _assert_capability_reachable(
            store, connection, tenant_id=tenant_id, user_sub=user_sub, kind=kind)
        payload, expected_key = _job_payload(
            inputs, kind=kind, level=level, tenant_id=tenant_id, run_id=str(run_id),
            step_id=str(step_id))
        # R-8: a form-submit job reports its read-back, not a file. Lazy import: a
        # module-level `..ai` import drags llm_service into the workflow sandbox.
        from ..ai.device_step import EXPECT_RESULT
        expects_result = inputs.get("expect") == EXPECT_RESULT
        if kind == "replay_web":  # R-5: steps come from the recording, never the definition
            try:
                material = replay_payload.replay_web_material(
                    store, connection, tenant_id=tenant_id,
                    recording_id=inputs.get("recording_id"),
                    fixed_params=inputs.get("dynamic_params"),
                    run_inputs=ctx.get("inputs") or inputs.get("_inputs"),
                    expect_result=expects_result)
                effect = material.pop("effect")
                payload.update(material)
                # R-13 / TD-0674: a recording classified `write` (or never classified —
                # fail-closed) ALWAYS pauses and asks before its commit point, whether
                # or not the step reads a result back; a `read` one never does. A write
                # is at least CONFIRMABLE_LEVEL, never the replay_web read default (L2)
                # a step without `level` would get.
                if effect == recording_effect.EFFECT_WRITE:
                    payload["level"] = max(int(payload["level"]),
                                           write_approvals.CONFIRMABLE_LEVEL)
                    payload["confirm"] = write_approvals.confirm_block(
                        store, connection, run_id=str(run_id), step_id=str(step_id),
                        material=payload, job_timeout_s=timeout_s)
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
    # Every pass re-applies the job lifecycle (TD-0596): a run that ended or a
    # deadline that passed ends the step with a non-retryable error, so the
    # unlimited retry policy of a machine step is bounded by data.
    deadline = time.monotonic() + MAX_WAIT_SECONDS
    try:
        async with heartbeating("edge_dispatch", detail={"job_id": job["job_id"]}):
            while True:
                job, end, linked = _lifecycle(ctx, store, job["job_id"],
                                              tenant_id=tenant_id, user_sub=user_sub)
                if end is None and job["status"] == "succeeded":
                    return _record_outcome(ctx, store, job, run_id=str(run_id),
                                           tenant_id=tenant_id, user_sub=user_sub,
                                           expected_key=expected_key,
                                           result_fields=payload.get("result_fields"))
                raise_for(job, end, linked_devices=linked)
                if time.monotonic() >= deadline:
                    state = (WAIT_AWAITING_DEVICE if not online
                             else "awaiting_result")
                    raise EdgeStepWaiting(
                        state, _wait_message(state), job_id=job["job_id"])
                await asyncio.sleep(POLL_INTERVAL_SECONDS)
    except asyncio.CancelledError:
        # The workflow was cancelled (the cancel route marks the run first): end
        # the job now rather than leave it for the next lease to settle (I-2).
        with activity_connection(ctx, store) as connection:
            jobs_module.settle_for_run(store, connection, run_id=str(run_id))
            connection.commit()
        raise


def _lifecycle(
    ctx: dict, store: Any, job_id: str, *, tenant_id: str, user_sub: str,
) -> tuple[dict, str | None, int]:
    """`(job, end, linked_devices)` — the job after the lifecycle rule. The
    machine count is only read when the job expired, to name the cause."""
    with activity_connection(ctx, store) as connection:
        job, end = jobs_module.job_lifecycle(
            store, connection, job_id=job_id, tenant_id=tenant_id)
        linked = -1
        if end == "expired":
            linked = len(devices.active_devices_for(
                store, connection, tenant_id=tenant_id, user_sub=user_sub,
                online_only=False))
        connection.commit()
    return job, end, linked


def _record_outcome(
    ctx: dict, store: Any, job: dict, *, run_id: str, tenant_id: str,
    user_sub: str, expected_key: str, result_fields: list[str] | None = None,
) -> dict:
    """Validate the result, audit it, and return the step's outputs. A form-submit job
    (R-8, `result_fields` set) also returns the read-back, held to those fields."""
    outputs = _terminal_outputs(job, expected_key=expected_key)
    if result_fields is not None:
        from .device_result import result_outputs

        outputs.update(result_outputs(
            str(outputs.get("object_key") or ""), expected_fields=list(result_fields)))
    with activity_connection(ctx, store) as connection:
        activity_audit(
            ctx, store, connection=connection, run_id=run_id,
            actor=f"user:{user_sub}", event_type="edge.job.succeeded",
            tenant_id=tenant_id,
            payload={"job_id": job["job_id"], "device_id": job.get("device_id"),
                     "kind": job["kind"], "object_key": outputs.get("object_key"),
                     "bytes": outputs.get("bytes"),
                     # field NAMES only — the read-back values stay out of the audit row
                     "result_fields": sorted(outputs["result"]) if "result" in outputs
                     else None})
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
