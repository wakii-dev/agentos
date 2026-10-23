"""``/devices/probes`` — "Kiểm phiên ngay" + "Mở trang đăng nhập" (spec
teach-recorded-workflow-e2e R-13 / R-20c / D-11; contract
``create_device_session_probes`` / ``open_device_probe_login``).

Harness: **Governance / HITL** — the manual counterpart of the check the scheduler runs
ahead of a firing (``session_scheduled_gate``); the behaviour is
``services/runtime/devices/session_probe.py``, notices ``devices/login_notice.py``.

Access (default-DENY): ``devices.link``, and the caller must be the person whose
machine runs the process (the schedule's creator, else the workflow owner) — anyone
else gets 404, like every other "not your machine" answer of ``/devices``. A manual
check never queues a job for an offline machine (``result = offline`` + one notice);
``open-login`` on an offline machine is 409. Audit ``device.probe.created`` /
``device.probe.open_login``. Mounted through ``routes_devices``, no ``/api`` prefix.
"""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Path
from pydantic import BaseModel, ConfigDict, Field

from ..runtime.devices import login_notice, session_probe
from ._device_permissions import DEVICES_LINK
from ._devices_shapes import audit
from .auth import Principal, require_permission, tenant_of

router = APIRouter(tags=["devices"])


class DeviceSessionProbeCreateBody(BaseModel):
    """``DeviceSessionProbeCreate``."""

    model_config = ConfigDict(extra="forbid")

    workflow_id: str = Field(min_length=1, max_length=128)
    step_id: str | None = Field(default=None, max_length=128)


def _get_store() -> Any:
    from .app import get_store
    return get_store()


@router.post("/devices/probes", status_code=202)
async def create_device_session_probes(
    body: DeviceSessionProbeCreateBody,
    p: Principal = Depends(require_permission(DEVICES_LINK)),
) -> dict:
    """One probe per distinct (machine, origin, profile) of the process's machine steps."""
    tenant_id, actor = tenant_of(p), p.username
    store = _get_store()
    try:
        with store._conn() as connection:
            runner = session_probe.workflow_runner(
                store, connection, tenant_id=tenant_id, workflow_id=body.workflow_id)
            if runner != actor:
                raise session_probe.ProbeError("Không tìm thấy quy trình.")
            items = session_probe.create_probes(
                store, connection, tenant_id=tenant_id, owner_sub=actor,
                workflow_id=body.workflow_id, step_id=body.step_id)
            audit(store, connection, actor=f"user:{actor}", event_type="device.probe.created",
                  tenant_id=tenant_id,
                  payload={"workflow_id": body.workflow_id, "step_id": body.step_id,
                           "probe_ids": [i["probe_id"] for i in items],
                           "results": sorted({i["result"] for i in items})})
    except session_probe.ProbeError as exc:
        raise HTTPException(exc.status, str(exc)) from exc
    for item in items:
        if item["result"] == "offline":
            await login_notice.notify_probe(store, item["probe_id"])
    return {"items": items}


@router.post("/devices/probes/{probe_id}/open-login", status_code=202)
async def open_device_probe_login(
    probe_id: str = Path(pattern="^dsp_[0-9a-f]{8,32}$"),
    p: Principal = Depends(require_permission(DEVICES_LINK)),
) -> dict:
    """Open the probed site's sign-in page on the machine, in the probe's profile."""
    tenant_id, actor = tenant_of(p), p.username
    store = _get_store()
    try:
        with store._conn() as connection:
            job = session_probe.open_login(store, connection, tenant_id=tenant_id,
                                           probe_id=probe_id, user_sub=actor)
            audit(store, connection, actor=f"user:{actor}",
                  event_type="device.probe.open_login", tenant_id=tenant_id,
                  payload={"probe_id": probe_id, "job_id": job["job_id"]})
    except session_probe.ProbeError as exc:
        raise HTTPException(exc.status, str(exc)) from exc
    return {"probe_id": probe_id, "job_id": job["job_id"]}


__all__ = ["router"]
