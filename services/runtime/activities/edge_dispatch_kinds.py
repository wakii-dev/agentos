"""The per-job half of ``edge_dispatch`` — split out for the size budget (rules §6.2).

``edge_dispatch.py`` keeps the activity, its waiting loop, the per-kind levels and the
public names; this module holds what a job of a given kind is MADE of and what its
outcome means for the shift:

* whose machine (``resolve_run``), the payload + upload grant (``job_payload``), the
  early "no machine could ever run this" refusal (``assert_capability_reachable``);
* the browser profile the job runs in (``job_profile``, spec
  teach-recorded-workflow-e2e R-20) — forwarded unchanged from the compiled step into
  ``edge_jobs.profile`` and the frame; an isolated step without a key is refused
  ``profile_missing`` before anything is queued;
* the login wait of a parked shift (``on_awaiting_login`` / ``on_login_resolved``,
  D-11): one inbox notice + run event ``awaiting_login{row_label, profile}`` + FPT Chat
  the first time, ``login_timeout`` past the wait (tenant data, default 4 h);
* the validated outputs of a succeeded job (``record_outcome``).
"""
from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timezone
from typing import Any

from temporalio.exceptions import ApplicationError

from .. import devices
from ..devices import artifacts, capabilities as caps_module, jobs as jobs_module
from ..devices.profiles import ProfileError, normalise_profile
from ..session_runner_gate import RUN_ACTOR_INPUT_KEY, resolve_run_actor
from ._db_uow import activity_audit, activity_connection
from ._edge_outcome import EdgeDispatchError, EdgeStepGrantMissing
from .folder_listing import LISTING_CONTENT_TYPE, LISTING_FILENAME, listing_outputs

logger = logging.getLogger("agentos.runtime.activities.edge_dispatch")

#: Kinds whose output is a file, so the job carries a presigned upload grant.
ARTIFACT_KINDS: frozenset[str] = frozenset({"replay_web", "record_web", "file_read",
                                            "file_list"})

#: Kinds only `folder_transfer` may queue (spec cowork-folder-transfer D-9): one file each,
#: behind its approval and its ledger. A step naming one directly would have neither.
TRANSFER_ONLY_KINDS: frozenset[str] = frozenset({"file_upload", "file_move"})

#: Inputs the workflow engine threads in; they are not part of the job payload.
_CONTROL_KEYS = frozenset({
    "_run_id", "_inputs", "_step_config", "_tenant_id", "_task_id", "_capability",
    "_initiator", "_approval_id", "_approval_decision",
    "kind", "step_id", "run_id", "timeout_s", "filename", "content_type", "expect",
    "profile", "map_item",
})

#: Browser kinds that always state a profile (edge-job.schema.json `profile`).
BROWSER_KINDS: frozenset[str] = frozenset({"replay_web", "replay_test", "session_probe",
                                           "open_login"})


def resolve_run(store: Any, connection: Any, run_id: str, ctx: dict) -> tuple[str, str]:
    """`(tenant_id, actor_sub)` — the tenant (from the `runs` row, never the definition)
    and WHOSE machine may run this: the run's declared actor (`_on_behalf_of`, stamped
    for a scheduled firing — O-5), else `runs.initiator` for a manual run. Neither ⇒
    fail loud (a run started by `scheduler` / a worker has no legitimate machine)."""
    record = store._fetchone(
        connection, "SELECT tenant_id, initiator FROM runs WHERE run_id = ?", (run_id,))
    if record is None:
        raise EdgeDispatchError(
            f"Không tìm thấy ca làm {run_id!r} để chạy bước trên máy.", reason="not_found")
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


def _step_value(inputs: dict, key: str) -> Any:
    """A compiled step's `profile` / `map_item`: on the inputs, else on the step config
    (S1-C/S1-D contract: the compiled device step carries both)."""
    if key in inputs:
        return inputs.get(key)
    config = inputs.get("_step_config")
    return config.get(key) if isinstance(config, dict) else None


DISPATCHED = "edge.job.dispatched"


def audit_is_due(store: Any, connection: Any, *, run_id: str, job_id: str,
                 waits: bool) -> bool:
    """One audit row when the job starts to wait for its person or goes on, and one more every
    half hour: a wait is looked at every few seconds, and the stale-run reaper
    (``Store.reap_stale_runs``, hours) ends a run whose log has gone quiet."""
    last = store._fetchone(
        connection,
        "SELECT (payload_json ->> 'waits') AS waits, "
        "created_at > NOW() - INTERVAL '30 minutes' AS recent FROM audit_events "
        "WHERE run_id = ? AND event_type = ? AND payload_json ->> 'job_id' = ? "
        "ORDER BY id DESC LIMIT 1", (run_id, DISPATCHED, job_id))
    return last is None or not last["recent"] or last["waits"] != str(waits).lower()


def machine_at_work(ctx: dict, store: Any, job: dict, *, tenant_id: str, user_sub: str) -> bool:
    """A machine that can do ``job`` is online: its own when it has one, else any of the
    person's. Read again at every look — a laptop may be closed in the middle of a job."""
    with activity_connection(ctx, store) as connection:
        online = devices.active_devices_for(
            store, connection, tenant_id=tenant_id, user_sub=user_sub)
    return any(caps_module.permits(d.get("capabilities"), job["kind"]) for d in online
               if not job.get("device_id") or d["device_id"] == job["device_id"])


def job_profile(inputs: dict, kind: str) -> dict | None:
    """The `EdgeJobProfile` of a browser job (R-20), else None. A step outside a map
    has none ⇒ the default profile. Raises a NON-retryable `profile_missing`."""
    if kind not in BROWSER_KINDS:
        return None
    item = _step_value(inputs, "map_item")
    label = item.get("row_label") if isinstance(item, dict) else None
    try:
        return normalise_profile(_step_value(inputs, "profile"), label=label)
    except ProfileError as exc:
        raise ApplicationError(f"profile_missing: {exc}", "profile_missing",
                               type="EdgeProfileMissing", non_retryable=True) from exc


def job_payload(inputs: dict, *, kind: str, level: int, tenant_id: str, run_id: str,
                step_id: str) -> tuple[dict, str]:
    """`(payload, expected_object_key)` — what the machine is told to do. Every
    `_`-prefixed engine value is dropped by a PREFIX rule (internal context must never
    travel to a laptop — `devices/__init__.py` invariant 5); the upload grant is added
    for the kinds that produce a file, on a server-minted key."""
    payload = {k: v for k, v in inputs.items()
               if not k.startswith("_") and k not in _CONTROL_KEYS}
    payload["kind"] = kind
    payload["level"] = level
    filename, content_type = inputs.get("filename"), inputs.get("content_type")
    if kind == "file_list":
        for picked in ("grant_id", "policy_version"):  # decided by the person, on the machine
            payload.pop(picked, None)
        filename, content_type = LISTING_FILENAME, LISTING_CONTENT_TYPE
    expected_key = ""
    if kind in ARTIFACT_KINDS:
        expected_key = artifacts.mint_object_key(
            tenant_id=tenant_id, run_id=run_id, step_id=step_id,
            filename=filename)
        payload["upload"] = artifacts.presign_put(
            expected_key,
            content_type=content_type if isinstance(content_type, str) else None)
    return payload, expected_key


def assert_capability_reachable(store: Any, connection: Any, *, tenant_id: str,
                                user_sub: str, kind: str) -> None:
    """Refuse early when no machine of this person could ever run the step ("none of
    your machines may read files" is not fixed by waiting; a closed laptop is)."""
    linked = devices.active_devices_for(
        store, connection, tenant_id=tenant_id, user_sub=user_sub, online_only=False)
    if not linked or kind == "file_list":
        # Nothing linked yet → a wait, handled by the caller. A folder listing: picking the
        # folder is what approves the machine (`folder_jobs.attach_folder`).
        return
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
            raise EdgeDispatchError(
                f"Kết quả từ máy không hợp lệ: {exc}", reason="bad_result") from exc
    return {
        "ok": True, "job_id": job["job_id"], "device_id": job.get("device_id"),
        "kind": job["kind"], "status": job["status"],
        # Flattened for the DAG blackboard (`${<step>.object_key}`), like `mcp_call`.
        "object_key": result_ref.get("object_key"), "sha256": result_ref.get("sha256"),
        "bytes": result_ref.get("bytes"), "result_ref": result_ref or None,
    }


def record_outcome(ctx: dict, store: Any, job: dict, *, run_id: str, tenant_id: str,
                   user_sub: str, expected_key: str,
                   result_fields: list[str] | None = None,
                   origin: str | None = None) -> dict:
    """Validate the result, audit it, return the step's outputs. A form-submit job (R-8,
    `result_fields` set) also returns the read-back, held to those fields.

    Whatever a machine returns was read from a page someone outside wrote, so the
    outputs carry the external-data label beside the flat keys (spec
    cowork-untrusted-page-content R-1, same shape as `mcp_call._result`):
    `provenance = external_untrusted`, `vendor = device:<origin>` (`device:unknown`
    without an origin). Set LAST, so a read-back field of the same name never wins."""
    from ..tools.mcp_provenance import (
        DEVICE_VENDOR_PREFIX, EXTERNAL_UNTRUSTED, PROVENANCE_KEY, VENDOR_KEY,
    )

    outputs = _terminal_outputs(job, expected_key=expected_key)
    if result_fields is not None:
        from .device_result import result_outputs

        outputs.update(result_outputs(
            str(outputs.get("object_key") or ""), expected_fields=list(result_fields)))
    if job["kind"] == "file_list":
        outputs.update(listing_outputs(job, str(outputs.get("object_key") or "")))
    with activity_connection(ctx, store) as connection:
        activity_audit(
            ctx, store, connection=connection, run_id=run_id,
            actor=f"user:{user_sub}", event_type="edge.job.succeeded", tenant_id=tenant_id,
            payload={"job_id": job["job_id"], "device_id": job.get("device_id"),
                     "kind": job["kind"], "object_key": outputs.get("object_key"),
                     "bytes": outputs.get("bytes"),
                     # field NAMES only — the read-back values stay out of the audit row
                     "result_fields": sorted(outputs["result"]) if "result" in outputs
                     else None})
        connection.commit()
    outputs[PROVENANCE_KEY] = EXTERNAL_UNTRUSTED
    where = origin.strip() if isinstance(origin, str) else ""
    outputs[VENDOR_KEY] = f"{DEVICE_VENDOR_PREFIX}{where or 'unknown'}"
    return outputs


def lifecycle(ctx: dict, store: Any, job_id: str, *, tenant_id: str,
              user_sub: str) -> tuple[dict, str | None, int]:
    """`(job, end, linked_devices)` — the job after the lifecycle rule. The machine
    count is only read when the job expired, to name the cause."""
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


def _waited_seconds(job: dict) -> float:
    since = job.get("finished_at")
    if not hasattr(since, "timestamp"):
        return 0.0
    return datetime.now(timezone.utc).timestamp() - since.timestamp()


async def on_awaiting_login(ctx: dict, store: Any, job: dict, *, run_id: str, step_id: str,
                            tenant_id: str, user_sub: str, origin: str | None,
                            profile: dict | None) -> bool:
    """A machine step that met a sign-in page (D-11, BYOT O-5 kept: the shift WAITS).

    Past the tenant's login wait ⇒ the job fails ``login_timeout``, the person is told,
    and a NON-retryable error ends the step. Otherwise the first sighting parks the run
    (inbox task + ``awaiting_login`` status, ``session_resume.park_login_wait`` —
    idempotent per (run, step)), emits run event ``awaiting_login`` and sends FPT Chat;
    later polls change nothing (→ ``False``; the first sighting → ``True``). When the
    pre-firing check of this firing already told the person, no second message is sent
    and that check's inbox task gives way to the run's (review DEV-5). The caller
    then raises the usual retryable wait."""
    from ..devices import login_notice, session_probe
    from ..devices.jobs_transitions import fail_degraded
    from ..session_resume import _pending_task_for_step, park_login_wait

    profile = profile or {"mode": "default", "key": None, "label": None}
    label = profile.get("label")
    with activity_connection(ctx, store) as connection:
        run = store._fetchone(connection, "SELECT workflow_id FROM runs WHERE run_id = ?",
                              (run_id,))
    workflow_id = dict(run or {}).get("workflow_id")
    wait_s = session_probe.login_wait_minutes(store, tenant_id) * 60
    if _waited_seconds(job) >= wait_s:
        with activity_connection(ctx, store) as connection:
            fail_degraded(store, connection, job_id=job["job_id"], error="login_timeout")
            connection.commit()
        await login_notice.notify(store, reason=login_notice.REASON_LOGIN_TIMEOUT,
                                  tenant_id=tenant_id, user_sub=user_sub,
                                  origin=origin or "", row_label=label, run_id=run_id,
                                  step_id=step_id, workflow_id=workflow_id, inbox=False)
        raise ApplicationError(
            f"login_timeout: không ai đăng nhập {origin or 'trang web'} trong "
            f"{wait_s // 60} phút — bước dừng.", "login_timeout",
            type="EdgeLoginTimeout", non_retryable=True)
    if _pending_task_for_step(store, run_id=run_id, step_id=step_id) is not None:
        return False  # already parked and announced
    await park_login_wait(store, run_id=run_id, tenant_id=tenant_id, step_id=step_id,
                          on_behalf_of=user_sub, source_system=origin, target_url=origin,
                          workflow_id=workflow_id,
                          message=f"Cần đăng nhập {origin or 'trang web'} trên máy.")
    store.audit(event_type="awaiting_login", run_id=run_id, tenant_id=tenant_id,
                actor="system:edge_dispatch",
                payload={"step_id": step_id, "job_id": job["job_id"], "origin": origin or "",
                         "row_label": label, "profile_mode": profile.get("mode"),
                         "profile_key": profile.get("key")})
    probe_id = await asyncio.to_thread(
        login_notice.probe_notice_for_firing, store, tenant_id=tenant_id,
        workflow_id=workflow_id, origin=origin or "", profile_key=profile.get("key"))
    if probe_id:  # the pre-firing check already told them (≤ 1 notice per firing, D-11)
        await login_notice.supersede_probe_task(store, probe_id=probe_id, run_id=run_id)
        return True
    await login_notice.notify(store, reason=login_notice.REASON_LOGIN_REQUIRED,
                              tenant_id=tenant_id, user_sub=user_sub, origin=origin or "",
                              row_label=label, run_id=run_id, step_id=step_id,
                              workflow_id=workflow_id, inbox=False)
    return True


def map_item_progress(inputs: dict, *, run_id: str, step_id: str, tenant_id: str,
                      status: str) -> None:
    """R-7: a map child's progress on the run stream + ``agentos_map_items_total``
    (``map_step.publish_map_item``). Not a map child (no ``inputs.map_item``) ⇒ nothing."""
    item = inputs.get("map_item")
    if isinstance(item, dict):
        from ..map_step import publish_map_item

        publish_map_item(run_id=run_id, item={**item, "child_step_id": step_id},
                         status=status, tenant_id=tenant_id)


async def on_login_resolved(store: Any, *, run_id: str, step_id: str, user_sub: str) -> None:
    """The job came back after a login wait: clear the inbox task, un-park the run."""
    from ..session_resume import _pending_task_for_step, resolve_login_wait

    task_id = _pending_task_for_step(store, run_id=run_id, step_id=step_id)
    if task_id:
        await resolve_login_wait(store, task_id, run_id=run_id, resolved_by=user_sub)


__all__ = ["ARTIFACT_KINDS", "BROWSER_KINDS", "TRANSFER_ONLY_KINDS", "assert_capability_reachable", "job_payload",
           "job_profile", "lifecycle", "machine_at_work", "map_item_progress", "on_awaiting_login", "on_login_resolved",
           "record_outcome", "resolve_run"]
