"""``/devices`` — pick a folder for a waiting step, say what a Cowork build understands,
declare where files may be sent (spec ``cowork-folder-transfer`` R-1, R-3, R-10; ADR-0113).

Harness component (rules §0): **Governance**. Three small doors, each default-DENY:

* ``POST /devices/jobs/{job_id}/folder`` — the Cowork host calls it right after its person
  chose a folder in the operating system's own dialog. Strictly the job's owner on the
  owner's own machine: not even IT may hand a colleague's folder to a job.
* ``POST /devices/{device_id}/client`` — the host announces its features after attaching.
* ``GET|PUT /devices/upload-hosts`` — the tenant's list of hosts a file may be sent to
  without asking per file. ``devices.manage`` only, audited, and re-signed into the pack of
  every machine that can use it.
"""
from __future__ import annotations

import logging
from contextlib import contextmanager
from typing import Any, Iterator

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field

from ..runtime import devices
from ..runtime.devices import (
    enrolment as enrolment_module, features as features_module,
    folder_jobs as folder_jobs_module, jobs as jobs_module,
)
from ._device_permissions import DEVICES_LINK, DEVICES_MANAGE
from ._devices_shapes import audit, device_errors
from .auth import Principal, require_permission, tenant_of
from .routes_device_grants import MAX_GRANTS, _clean_root, _grant_id

logger = logging.getLogger("agentos.api.routes_device_folders")

router = APIRouter(tags=["devices"])


class JobFolderBody(BaseModel):
    """The folder the person picked, on the machine they picked it on."""

    model_config = ConfigDict(extra="forbid")

    device_id: str = Field(min_length=1, max_length=64)
    root: str = Field(min_length=1, max_length=1024)


class DeviceClientBody(BaseModel):
    """What the installed Cowork build understands."""

    model_config = ConfigDict(extra="forbid")

    features: list[str] = Field(max_length=32)


class UploadHostsBody(BaseModel):
    """The complete list: hosts left out are taken back."""

    model_config = ConfigDict(extra="forbid")

    hosts: list[str] = Field(max_length=features_module.MAX_UPLOAD_HOSTS)


def _get_store() -> Any:
    from .app import get_store as _get_store_impl

    return _get_store_impl()


@contextmanager
def _feature_errors() -> Iterator[None]:
    try:
        yield
    except features_module.DeviceFeatureError as exc:
        raise HTTPException(400, str(exc)) from exc


@router.post("/devices/jobs/{job_id}/folder")
async def attach_job_folder(
    job_id: str,
    body: JobFolderBody,
    p: Principal = Depends(require_permission(DEVICES_LINK)),
) -> dict:
    """Start a step that was waiting for its owner to choose a folder."""
    tenant_id, user_sub = tenant_of(p), p.username
    root = _clean_root(body.root, typed=False)
    grant = {"id": _grant_id(root, "read_write"), "root": root, "mode": "read_write"}
    store = _get_store()
    with device_errors(), store._conn() as connection:
        result = folder_jobs_module.attach_folder(
            store, connection, job_id=job_id, tenant_id=tenant_id, user_sub=user_sub,
            device_id=body.device_id, grant=grant, max_grants=MAX_GRANTS)
        job = result["job"]
        audit(store, connection, actor=f"user:{user_sub}",
              event_type="device.job.folder_picked", tenant_id=tenant_id,
              run_id=job["run_id"],
              payload={"job_id": job_id, "step_id": job["step_id"],
                       "device_id": body.device_id, "root": root,
                       "policy_version": result["policy_version"]})
    from ._devices_internal import publish_job_event

    publish_job_event(job)
    return jobs_module.to_wire(job)


@router.post("/devices/{device_id}/client")
async def announce_device_client(
    device_id: str,
    body: DeviceClientBody,
    p: Principal = Depends(require_permission(DEVICES_LINK)),
) -> dict:
    """Record the machine's features; re-sign its pack when they changed. Owner only."""
    tenant_id, user_sub = tenant_of(p), p.username
    store = _get_store()
    with device_errors(), store._conn() as connection:
        device = devices.get_device(store, connection, device_id=device_id,
                                    tenant_id=tenant_id, user_sub=user_sub)
        if device.get("status") != "active":
            raise HTTPException(409, "Máy này không còn liên kết.")
        changed = features_module.announce(store, connection, device_id=device_id,
                                           features=body.features)
        if changed:
            enrolment_module.republish_owner_packs(
                store, connection, tenant_id=tenant_id, user_sub=user_sub,
                device_id=device_id)
            audit(store, connection, actor=f"user:{user_sub}",
                  event_type="device.client.announced", tenant_id=tenant_id,
                  payload={"device_id": device_id,
                           "features": features_module.known_features(body.features)})
    return {"device_id": device_id, "changed": changed,
            "features": features_module.known_features(body.features)}


@router.get("/devices/upload-hosts")
async def read_upload_hosts(
    p: Principal = Depends(require_permission(DEVICES_MANAGE)),
) -> dict:
    """The hosts this tenant's machines may send files to."""
    return {"hosts": features_module.upload_hosts(_get_store(), tenant_of(p))}


@router.put("/devices/upload-hosts")
async def replace_upload_hosts(
    body: UploadHostsBody,
    p: Principal = Depends(require_permission(DEVICES_MANAGE)),
) -> dict:
    """Replace the list and re-sign the packs it changes. An empty list stops every
    upload at once."""
    tenant_id = tenant_of(p)
    store = _get_store()
    before = features_module.upload_hosts(store, tenant_id)
    with _feature_errors():
        hosts = features_module.set_upload_hosts(store, tenant_id, body.hosts)
    with device_errors(), store._conn() as connection:
        rows = store._fetchall(
            connection,
            "SELECT device_id, user_sub FROM edge_devices WHERE tenant_id = ? "
            "AND status = 'active' AND features @> ?::jsonb ORDER BY device_id",
            (tenant_id, store._json([features_module.FEATURE_FOLDER_TRANSFER])))
        for row in (dict(r) for r in rows):
            enrolment_module.republish_owner_packs(
                store, connection, tenant_id=tenant_id, user_sub=row["user_sub"],
                device_id=row["device_id"])
        audit(store, connection, actor=f"user:{p.username}",
              event_type="device.upload_hosts.updated", tenant_id=tenant_id,
              payload={"from": before, "to": hosts, "machines": len(rows)})
    logger.info("upload hosts replaced tenant=%s count=%d machines=%d", tenant_id,
                len(hosts), len(rows))
    return {"hosts": hosts, "machines": len(rows)}


__all__ = ["router"]
