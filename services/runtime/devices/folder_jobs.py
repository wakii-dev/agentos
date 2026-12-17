"""A ``file_list`` job waits for a folder; the folder a person picks sets it going (spec
``cowork-folder-transfer`` R-1, D-2, D-3).

Nobody can name the folder when a workflow is built, and nothing on the server can browse a
person's disk. So the step's job is born ``degraded`` with ``folder_needed`` — it never
travels to a machine — and Cowork shows it in "Ca làm đang chờ anh chị" with "Chọn thư
mục". Picking one (a dialog of the operating system, opened by the host) is the person's
consent for that folder; :func:`attach_folder` turns it into the signed grant, and pins the
job to that folder on that machine. A plain retry is refused for these kinds: it clears the
machine pin and would send a job with no folder.
"""
from __future__ import annotations

from typing import Any

from . import enrolment, jobs, policy_pack
from .capabilities import (
    CAPABILITY_FILE_READ, CAPABILITY_FILE_UPLOAD, CAPABILITY_FILE_WRITE,
)
from .features import FEATURE_FOLDER_TRANSFER, known_features
from .job_reasons import DEGRADE_FOLDER_NEEDED, FOLDER_REASONS
from .origin import move_run
from .registry import get_device, update_device

#: What a picked folder is for: list it, send from it, move what was sent.
FOLDER_CAPABILITIES: tuple[str, ...] = (
    CAPABILITY_FILE_READ, CAPABILITY_FILE_UPLOAD, CAPABILITY_FILE_WRITE)


def create_list_request(store: Any, connection: Any, *, tenant_id: str, run_id: str,
                        step_id: str, payload: dict, user_scope: str,
                        timeout_s: int, device_id: str | None = None) -> dict:
    """The step's ``file_list`` job, waiting for its folder. Idempotent per (run, step):
    a retry of the step returns the same row, folder already picked or not. ``device_id`` =
    the machine that asks (``origin``); the person may still choose on another one."""
    job = jobs.create_or_reuse(
        store, connection, tenant_id=tenant_id, run_id=run_id, step_id=step_id,
        kind="file_list", payload=payload, user_scope=user_scope, timeout_s=timeout_s,
        device_id=device_id)
    # Same transaction as the insert, so no machine can lease it before it is parked.
    store._exec(
        connection,
        "UPDATE edge_jobs SET status = 'degraded', degrade_reason = ? "
        "WHERE job_id = ? AND status = 'queued' AND payload->>'grant_id' IS NULL",
        (DEGRADE_FOLDER_NEEDED, job["job_id"]))
    return jobs.get_job(store, connection, job_id=job["job_id"], tenant_id=tenant_id)


def _merged_grants(pack: dict | None, grant: dict, *, limit: int) -> list[dict]:
    held = [g for g in (pack or {}).get("grants") or [] if isinstance(g, dict)]
    if any(g.get("id") == grant["id"] for g in held):
        return held
    if len(held) >= limit:
        raise jobs.DeviceJobError(
            f"Máy này đã có {limit} thư mục được cấp quyền. Bỏ bớt ở trang Thiết bị rồi "
            "chọn lại.", reason="conflict")
    return [*held, grant]


def attach_folder(store: Any, connection: Any, *, job_id: str, tenant_id: str,
                  user_sub: str, device_id: str, grant: dict, max_grants: int) -> dict:
    """Give the waiting job the folder its owner just picked on ``device_id``.

    Adds the folder to the machine's grants (the ones it holds stay), approves the three
    file capabilities, re-signs the pack and queues the job for exactly that machine. The
    payload names the new ``policy_version`` so the host waits for that pack instead of
    refusing a folder it has not been told about yet. Returns ``{job, policy_version}``."""
    job = jobs.get_job(store, connection, job_id=job_id, tenant_id=tenant_id)
    if job["user_scope"] != user_sub:
        raise jobs.DeviceJobError("Không tìm thấy việc.", reason="not_found")
    if job["kind"] != "file_list" or job["status"] != "degraded" \
            or job.get("degrade_reason") not in FOLDER_REASONS:
        raise jobs.DeviceJobError("Việc này không chờ chọn thư mục.", reason="conflict")
    device = get_device(store, connection, device_id=device_id, tenant_id=tenant_id,
                        user_sub=user_sub)
    if device.get("status") != "active":
        raise jobs.DeviceJobError("Máy này không còn liên kết.", reason="conflict")
    row = store._fetchone(
        connection, "SELECT features FROM edge_devices WHERE device_id = ?", (device_id,))
    if FEATURE_FOLDER_TRANSFER not in known_features(dict(row or {}).get("features")):
        raise jobs.DeviceJobError(
            "Bản Cowork trên máy này chưa hỗ trợ chọn thư mục. Cập nhật Cowork rồi thử lại.",
            reason="conflict")

    held = set(device.get("capabilities") or [])
    if not held.issuperset(FOLDER_CAPABILITIES):
        device = update_device(
            store, connection, tenant_id=tenant_id, device_id=device_id,
            actor_sub=user_sub, capabilities=sorted(held | set(FOLDER_CAPABILITIES)))
    current = policy_pack.scope_pack(
        store, connection, tenant_id=tenant_id, scope_kind=policy_pack.SCOPE_DEVICE,
        scope_ref=device_id)
    pack = policy_pack.publish(
        store, connection, tenant_id=tenant_id, scope_kind=policy_pack.SCOPE_DEVICE,
        scope_ref=device_id, capabilities=device.get("capabilities"), user_sub=user_sub,
        device_id=device_id, grants=_merged_grants(current, grant, limit=max_grants),
        origins=enrolment.tenant_origins(store, connection, tenant_id=tenant_id))

    version = int(pack["policy_version"])
    moved = store._exec(
        connection,
        "UPDATE edge_jobs SET status = 'queued', device_id = ?, "
        "payload = payload || ?::jsonb, lease_id = NULL, lease_pod = NULL, "
        "degrade_reason = NULL, error = NULL, finished_at = NULL, dispatch_seq = NULL, "
        "acked_at = NULL, seq_last = 0 "
        "WHERE job_id = ? AND status = 'degraded' AND timeout_at > NOW()",
        (device_id, store._json({"grant_id": grant["id"], "policy_version": version}),
         job_id))
    if not getattr(moved, "rowcount", 0):
        raise jobs.DeviceJobError(
            "Việc này vừa được chọn thư mục ở máy khác, hoặc đã quá hạn chờ.", reason="conflict")
    move_run(store, connection, run_id=job["run_id"], device_id=device_id)
    return {"job": jobs.get_job(store, connection, job_id=job_id, tenant_id=tenant_id),
            "policy_version": version}


__all__ = ["FOLDER_CAPABILITIES", "attach_folder", "create_list_request"]
