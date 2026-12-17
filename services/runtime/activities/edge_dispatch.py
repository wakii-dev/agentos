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
| …and nobody signed in within the tenant's login wait (4 h) | `ApplicationError(EdgeLoginTimeout)` | no |
| isolated profile without a key (R-20) | `ApplicationError(EdgeProfileMissing)` | no |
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
raises `EdgeStepWaiting`. While nothing can happen until a person acts (a folder to
choose, no machine of theirs online) it does not wait at all: it looks once and asks to
be run again in 15 s, so a forgotten shift holds no worker slot. Only where attempts are
not counted: a step scheduled with three of them would be over within a minute. Temporal re-runs the activity, which finds the SAME job
row (`(run_id, step_id)` is unique) and keeps waiting. So "the laptop was off at
07:00 and came back at 09:00" needs no workflow change at all. The same goes for a
worker that is replaced by a deploy in the middle of the wait.

A machine step is therefore retried without a limit on attempts, whether or not the
definition says so (`workflow_step_policy._retry_policy_for`, #3349); a definition may
set its own `retry_policy`. What ends the wait is `timeout_s`, on the job row.
"""
from __future__ import annotations

import asyncio
import logging
import time
from typing import Any

from temporalio.exceptions import ApplicationError

from .. import devices, step_waits
from ..devices import artifacts, jobs as jobs_module  # noqa: F401 — `artifacts` patched by tests
from ..devices import origin as origin_module
from ..devices import folder_jobs, recording_effect, replay_payload, write_approvals
from . import register
from ._edge_outcome import (
    HOST_HARD_DENIALS, WAIT_AWAITING_DEVICE, WAIT_AWAITING_GRANT, WAIT_AWAITING_LOGIN,
    EdgeDispatchError, EdgeStepGrantMissing, EdgeStepWaiting, needs_folder, raise_for, waiting,
)
from ._db_uow import activity_audit, activity_connection
from ._heartbeat import heartbeating
from .edge_dispatch_kinds import (
    ARTIFACT_KINDS, DISPATCHED, TRANSFER_ONLY_KINDS, assert_capability_reachable, audit_is_due,
    job_payload, job_profile, lifecycle,
    machine_at_work, map_item_progress, on_awaiting_login, on_login_resolved, record_outcome, resolve_run,
)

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

#: Delegation level a machine job carries when its step does not declare one
#: (`payload.level`, contracts/schemas/edge-job.schema.json $defs/EdgeJobLevel).
#: The host denies a job above the policy pack's `max_level` and reads a missing
#: level as 5, so the server always states one. B 2026-10-20: file_read L1,
#: replay_web L2; the rest chosen conservatively — a person drives a recording
#: (L1), a write changes their disk (L2), desktop automation stays above the
#: default ceiling (L3) until a pack raises it. Spec teach-recorded-workflow-e2e:
#: a login check and opening a sign-in page only read (L0); a test replay is a
#: replay that never submits (L2, the `replay_web` read level).
DEFAULT_LEVEL_BY_KIND: dict[str, int] = {
    "file_read": 1, "record_web": 1, "replay_web": 2, "file_write": 2,
    "desktop_action": 3, "replay_test": 2, "session_probe": 0, "open_login": 0,
    "file_list": 1, "file_upload": 2, "file_move": 2,
}

#: Why one machine cannot take a download while another of the person's may.
_NO_DOWNLOAD_FOLDER = ("download_grant_missing", "download_write_capability_missing")

#: Re-exported for callers/tests that import them from here.
_resolve_run = resolve_run
_job_payload = job_payload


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


def _replay_material(ctx: dict, store: Any, connection: Any, inputs: dict, payload: dict, *,
                     tenant_id: str, user_sub: str, run_id: str, step_id: str,
                     timeout_s: int, origin: str | None = None) -> str | None:
    """R-5: a replay's steps come from the recording, never the definition. R-13 /
    TD-0674: a recording classified `write` (or never classified — fail-closed) ALWAYS
    pauses and asks before its commit point, whether or not it reads a result back; a
    `read` one never does. A write is at least CONFIRMABLE_LEVEL, never the replay_web
    read default (L2). Only `replay_web` comes here — a `replay_test` job is queued by
    `devices.replay_test` and never takes the confirm path. Returns the machine a
    downloading job is pinned to (its `download_dir` is that machine's write grant,
    TD-1135), else `None` (any of the person's machines may lease it)."""
    # Lazy: a module-level `..ai` import drags llm_service into the workflow sandbox.
    from ..ai.device_step import EXPECT_RESULT

    expects_result = inputs.get("expect") == EXPECT_RESULT

    def material_on(device_id: str | None) -> dict:
        return replay_payload.replay_web_material(
            store, connection, tenant_id=tenant_id, recording_id=inputs.get("recording_id"),
            user_sub=user_sub, device_id=device_id, fixed_params=inputs.get("dynamic_params"),
            run_inputs=ctx.get("inputs") or inputs.get("_inputs"),
            expect_result=expects_result)

    try:
        try:
            material = material_on(origin)
        except replay_payload.ReplayPayloadError as exc:
            if origin is None or exc.reason not in _NO_DOWNLOAD_FOLDER:
                raise
            material = material_on(None)  # the starting machine has no folder for it
        effect = material.pop("effect")  # decides the pause (confirm block below)
        pinned = material.pop("device_id", None)  # whose grant `download_dir` is; not payload
        payload.update(material)
        # The host honours `allowlist.read_origins` only for a read job, and must not infer
        # that from `writes`/`download_dir` (spec cowork-sheet-row-enrich H9) — so the
        # server's classification travels with the job.
        payload["effect"] = effect
        if effect == recording_effect.EFFECT_WRITE:
            payload["level"] = max(int(payload["level"]), write_approvals.CONFIRMABLE_LEVEL)
            payload["confirm"] = write_approvals.confirm_block(
                store, connection, run_id=run_id, step_id=step_id, material=payload,
                job_timeout_s=timeout_s)
    except replay_payload.ReplayPayloadError as exc:
        activity_audit(
            ctx, store, connection=connection, run_id=run_id, actor=f"user:{user_sub}",
            event_type="edge.job.refused", tenant_id=tenant_id,
            payload={"step_id": step_id, "reason": exc.reason, "key": exc.key,
                     "recording_id": inputs.get("recording_id")})
        connection.commit()
        raise replay_payload.refusal(exc) from exc
    return pinned


@register("edge_dispatch")
async def edge_dispatch(ctx: Any, **inputs: Any) -> dict:
    """Queue one machine step for the shift's initiator and wait for its result.

    Returns the shape in `edge_dispatch_kinds.record_outcome` on success. See the
    module docstring for every other outcome — none of them return normally.
    """
    ctx = ctx if isinstance(ctx, dict) else {}
    store = ctx.get("store")
    if store is None:
        raise EdgeDispatchError(
            "Không có kết nối dữ liệu để giao việc cho máy.", reason="config")

    run_id = inputs.get("run_id") or inputs.get("_run_id") or ctx.get("run_id")
    # The worker hands a step its id in ``ctx`` (#3298); where nobody gave one it puts the
    # activity's own name there, which two machine steps of a run would share.
    given = ctx.get("task_id") if ctx.get("task_id") != "edge_dispatch" else None
    step_id = inputs.get("step_id") or inputs.get("_task_id") or given
    if not run_id or not step_id:
        raise EdgeDispatchError(
            "Bước chạy trên máy thiếu run_id hoặc step_id.", reason="config")
    run_id, step_id = str(run_id), str(step_id)
    kind = inputs.get("kind")
    allowed = [k for k in jobs_module.JOB_KIND_VALUES
               if k not in jobs_module.RUNLESS_KINDS | TRANSFER_ONLY_KINDS]
    if not isinstance(kind, str) or kind not in allowed:
        raise EdgeStepGrantMissing(
            f"`kind` của bước trên máy không hợp lệ: {kind!r}. Chỉ nhận: {allowed}.")
    level = job_level(inputs, kind)
    profile = job_profile(inputs, kind)  # R-20; refuses `profile_missing` before queuing
    timeout_s = int(inputs.get("timeout_s") or DEFAULT_JOB_TIMEOUT_SECONDS)

    # ── Queue (or re-find) the job ───────────────────────────────────────────
    with activity_connection(ctx, store) as connection:
        tenant_id, user_sub = resolve_run(store, connection, run_id, ctx)
        if jobs_module.run_has_ended(store, connection, run_id=run_id):
            # Queue nothing for a dead run, and end what an earlier attempt queued.
            jobs_module.settle_for_run(store, connection, run_id=run_id)
            connection.commit()
            raise_for({"status": "cancelled"}, "run_ended", linked_devices=-1)
        assert_capability_reachable(
            store, connection, tenant_id=tenant_id, user_sub=user_sub, kind=kind)
        payload, expected_key = job_payload(
            inputs, kind=kind, level=level, tenant_id=tenant_id, run_id=run_id,
            step_id=step_id)
        pinned = origin_module.machine_for(
            store, connection, run_id=run_id, tenant_id=tenant_id, user_sub=user_sub, kind=kind)
        if kind == "replay_web":
            pinned = _replay_material(
                ctx, store, connection, inputs, payload, tenant_id=tenant_id,
                user_sub=user_sub, run_id=run_id, step_id=step_id, timeout_s=timeout_s,
                origin=pinned) or pinned
        if kind == "file_list":  # waits for its folder before any machine sees it
            job = folder_jobs.create_list_request(
                store, connection, tenant_id=tenant_id, run_id=run_id, step_id=step_id,
                payload=payload, user_scope=user_sub, timeout_s=timeout_s, device_id=pinned)
        else:
            job = jobs_module.create_or_reuse(
                store, connection, tenant_id=tenant_id, run_id=run_id,
                step_id=step_id, kind=kind, payload=payload, user_scope=user_sub,
                timeout_s=timeout_s, profile=profile, device_id=pinned)
        online = devices.active_devices_for(
            store, connection, tenant_id=tenant_id, user_sub=user_sub)
        if job.get("device_id"):  # only its own machine can end this wait
            online = [d for d in online if d["device_id"] == job["device_id"]]
        waits = job["status"] == "degraded"
        said = audit_is_due(store, connection, run_id=run_id, job_id=job["job_id"], waits=waits)
        if said:
            activity_audit(
                ctx, store, connection=connection, run_id=run_id,
                actor=f"user:{user_sub}", event_type=DISPATCHED,
                tenant_id=tenant_id,
                payload={"job_id": job["job_id"], "step_id": step_id, "waits": waits,
                         "kind": kind, "object_key": expected_key or None,
                         "devices_online": len(online),
                         "profile_mode": (profile or {}).get("mode")})
        connection.commit()
    where = {"run_id": run_id, "step_id": step_id, "tenant_id": tenant_id}  # map child, R-7
    if said and not waits:  # it starts, or goes on after a wait; not at every look
        map_item_progress(inputs, **where, status="running")

    logger.info("edge_dispatch job=%s run=%s step=%s kind=%s online_devices=%s",
                job["job_id"], run_id, step_id, kind, len(online))

    # ── Wait for the machine ─────────────────────────────────────────────────
    # Every pass re-applies the job lifecycle (TD-0596): a run that ended or a
    # deadline that passed ends the step with a non-retryable error, so the
    # unlimited retry policy of a machine step is bounded by data.
    deadline = time.monotonic() + MAX_WAIT_SECONDS
    origin = payload.get("origin") if isinstance(payload.get("origin"), str) else None
    try:
        async with heartbeating("edge_dispatch", detail={"job_id": job["job_id"]}):
            while True:
                job, end, linked = lifecycle(ctx, store, job["job_id"],
                                             tenant_id=tenant_id, user_sub=user_sub)
                if end is None and job["status"] == "succeeded":
                    await on_login_resolved(store, run_id=run_id, step_id=step_id,
                                            user_sub=user_sub)
                    outcome = record_outcome(ctx, store, job, run_id=run_id,
                                             tenant_id=tenant_id, user_sub=user_sub,
                                             expected_key=expected_key,
                                             result_fields=payload.get("result_fields"),
                                             origin=origin)
                    map_item_progress(inputs, **where, status="ok")
                    return outcome
                if (end is None and job["status"] == "degraded"
                        and job.get("degrade_reason") == jobs_module.DEGRADE_LOGIN_REQUIRED
                        and await on_awaiting_login(
                            ctx, store, job, run_id=run_id, step_id=step_id,
                            tenant_id=tenant_id, user_sub=user_sub, origin=origin,
                            profile=profile)):
                    map_item_progress(inputs, **where, status="awaiting_login")
                raise_for(job, end, linked_devices=linked)
                if step_waits.may_let_go():
                    if needs_folder(job):
                        raise waiting(job)
                    if not machine_at_work(ctx, store, job, tenant_id=tenant_id,
                                           user_sub=user_sub):
                        raise waiting(job, WAIT_AWAITING_DEVICE)
                if time.monotonic() >= deadline:
                    raise waiting(job, "awaiting_result" if online
                                  else WAIT_AWAITING_DEVICE)
                await asyncio.sleep(POLL_INTERVAL_SECONDS)
    except ApplicationError as exc:
        if exc.non_retryable:  # the child is over: named outcome on the map's item
            mismatch = job.get("degrade_reason") == jobs_module.DEGRADE_ACCOUNT_MISMATCH
            map_item_progress(inputs, **where,
                              status="account_mismatch" if mismatch else "failed")
        raise
    except asyncio.CancelledError:
        # The workflow was cancelled (the cancel route marks the run first): end
        # the job now rather than leave it for the next lease to settle (I-2).
        with activity_connection(ctx, store) as connection:
            jobs_module.settle_for_run(store, connection, run_id=run_id)
            connection.commit()
        raise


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
