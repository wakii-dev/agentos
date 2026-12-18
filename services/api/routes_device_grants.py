"""``PUT /devices/{device_id}/grants`` — the folders one machine may touch.

Spec `docs/specs/v3-device-execution.html` O-6 / task **DE-5** ("grant thư mục").
Harness component (rules §0): **Governance** (what a machine may do) +
**Security** (it is only true once it is signed).

Why a route is required for this to work at all
-----------------------------------------------
The Cowork host is deny-by-default and reads its grants from the **signed policy
pack** only (`apps/cowork/src-tauri/src/runtime.rs::resolve_read` →
`enforcer::resolve_in_grant` over ``pack.grants``). The machine cannot grant
itself anything, and `devices/policy_pack.py::build_pack` ships ``grants: []``.
So until a signed pack names a folder, **every** ``file_read`` step on a user's
machine degrades with ``grant_miss`` — correct, but also a dead end: there was
nothing in the system that could ever add the folder a person picked.

This is that one thing. The person chooses the folder on their own machine (a
native dialog — the server never browses their disk), the chosen roots are
recorded here, and the pack is re-signed and re-published through the one
publisher, so the machine enforces a statement the server made.

Replace, not append
-------------------
The body carries the **whole** set of folders this machine should have, and the
new pack has exactly those. One verb therefore covers granting, narrowing and
taking back — a grant that can only be added would be a one-way door — and the
result does not depend on how many times it is sent (the grant ``id`` is derived
from ``root`` + ``mode``, so re-sending the same folder is byte-identical).

What is checked here, and what is checked on the machine
--------------------------------------------------------
Here: the caller owns the machine (someone else's is a 404), the root is
absolute, bounded, and free of ``..``; the set is bounded. On the machine: the
real path resolution — `canonicalize`, symlinks, firmlinks, Windows reparse
points, per-file size ceilings. Both halves are needed, and neither is a
substitute for the other: this route cannot see the user's filesystem, and the
host cannot decide policy.

The pack reaches an attached machine on the gateway's next presence beat (a ``policy``
frame), any other machine in its next ``hello``. ``applies_on_reconnect`` stays in the
response for the published contract; nobody has to reconnect a machine that is online.
"""
from __future__ import annotations

import hashlib
import logging
import re
from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field

from ..runtime import devices
from ..runtime.devices import (
    enrolment as enrolment_module,
    policy_pack as policy_module,
)
from ._device_permissions import DEVICES_LINK, DEVICES_MANAGE
from ._devices_shapes import audit, device_errors
from .auth import Principal, require_permission, tenant_of

logger = logging.getLogger("agentos.api.routes_device_grants")

router = APIRouter(tags=["devices"])

#: Folders per machine. A person works out of a handful of them; a list of
#: hundreds is a sign the client is sending its whole home directory one entry
#: at a time, and the pack travels on every handshake.
MAX_GRANTS = 20

#: Glob patterns per folder (`PolicyPackGrant.patterns`).
MAX_PATTERNS = 20

#: A Windows drive root (`C:\…` / `C:/…`). POSIX roots start with `/`.
_WINDOWS_ABSOLUTE = re.compile(r"^[A-Za-z]:[\\/]")

#: Characters that have no business in a folder name a person picked, and that
#: would be invisible in an audit row or a log line.
_CONTROL_CHARS = re.compile(r"[\x00-\x1f\x7f]")


class DeviceGrantBody(BaseModel):
    """One folder, in the vocabulary of ``contracts/schemas/policy-pack.schema.json``.

    ``id`` is absent on purpose: it is derived server-side from ``root`` + ``mode``
    so the same folder always yields the same grant, and a client cannot pin two
    different roots to one id.
    """

    model_config = ConfigDict(extra="forbid")

    root: str = Field(min_length=1, max_length=1024)
    mode: str = Field(default="read", pattern="^(read|read_write)$")
    patterns: list[str] | None = Field(default=None, max_length=MAX_PATTERNS)
    max_bytes: int | None = Field(default=None, ge=1)


class DeviceGrantsBody(BaseModel):
    """The complete set of folders the machine should hold after this call."""

    model_config = ConfigDict(extra="forbid")

    grants: list[DeviceGrantBody] = Field(max_length=MAX_GRANTS)
    reason: str | None = Field(default=None, max_length=512)


def _get_store() -> Any:
    from .app import get_store as _get_store_impl

    return _get_store_impl()


def _may_manage(p: Principal) -> bool:
    """Does this identity hold ``devices.manage``? Resolved through the ONE
    evaluator ``require_permission`` uses, as in `routes_devices.py`."""
    from .authz_evaluator import authorize

    return bool(authorize(p, DEVICES_MANAGE, _telemetry=False).allow)


def _grant_id(root: str, mode: str) -> str:
    """A stable id for a folder+mode, so re-granting is a no-op rather than churn.

    Derived, not random: ``policy_version`` is monotonic and every publish hands
    the machine a new pack, so a random id would make "the same two folders"
    look like a different policy on every save.
    """
    digest = hashlib.sha256(f"{mode}\n{root}".encode("utf-8")).hexdigest()
    return f"grn_{digest[:12]}"


def _clean_root(raw: str, *, typed: bool = True) -> str:
    """Validate a folder the person picked. Fail loud — never silently rewrite.
    ``typed=False``: the path comes from the system's own dialog, where a space at either end
    is part of the folder's name.

    Absolute only (the host refuses a relative root outright: there is no working
    directory a job may lean on), no ``..`` anywhere (the host would refuse it,
    and a grant nobody can use is worse than a rejected request), no control
    characters, and trailing separators normalised away so ``/data`` and
    ``/data/`` are one grant rather than two.
    """
    root = raw.strip() if typed else raw
    if not root.strip():
        root = ""
    if not root:
        raise HTTPException(400, "Thư mục được cấp không được rỗng.")
    if _CONTROL_CHARS.search(root):
        raise HTTPException(400, "Đường dẫn thư mục có ký tự không hợp lệ.")
    if not (root.startswith("/") or _WINDOWS_ABSOLUTE.match(root)):
        raise HTTPException(
            400,
            f"Thư mục phải là đường dẫn tuyệt đối trên máy: {root!r}.")
    if ".." in re.split(r"[\\/]+", root):
        raise HTTPException(
            400, f"Đường dẫn thư mục không được chứa '..': {root!r}.")
    trimmed = root.rstrip("/\\")
    # `/` (and `C:\`) are legitimate absolute paths whose trailing separator IS
    # the path — do not strip them into nothing.
    if len(trimmed) == 2 and _WINDOWS_ABSOLUTE.match(root):
        return root[:3]  # `E:` alone is the drive's current folder, not its root
    return trimmed or root[:1]


def _as_pack_grants(body: DeviceGrantsBody) -> list[dict]:
    """The ``grants`` array for the pack, deduplicated by (root, mode)."""
    out: list[dict] = []
    seen: set[str] = set()
    for item in body.grants:
        root = _clean_root(item.root)
        grant_id = _grant_id(root, item.mode)
        if grant_id in seen:
            continue
        seen.add(grant_id)
        grant: dict[str, Any] = {"id": grant_id, "root": root, "mode": item.mode}
        patterns = [p.strip() for p in (item.patterns or []) if p and p.strip()]
        if patterns:
            grant["patterns"] = patterns
        if item.max_bytes is not None:
            grant["max_bytes"] = int(item.max_bytes)
        out.append(grant)
    return out


@router.put("/devices/{device_id}/grants")
async def replace_device_grants(
    device_id: str,
    body: DeviceGrantsBody,
    p: Principal = Depends(require_permission(DEVICES_LINK)),
) -> dict:
    """Re-publish this machine's signed pack with exactly these folders.

    Owner-only: someone else's machine is a 404 (not a 403 — the existence of a
    colleague's laptop is not this caller's business), and IT may do it for a
    machine it does not own through ``devices.manage``.
    """
    tenant_id, user_sub = tenant_of(p), p.username
    owner = None if _may_manage(p) else user_sub
    grants = _as_pack_grants(body)
    store = _get_store()
    with device_errors(), store._conn() as connection:
        device = devices.get_device(
            store, connection, device_id=device_id, tenant_id=tenant_id,
            user_sub=owner)
        if device.get("status") != "active":
            # A revoked machine's packs were retired on purpose; handing it a new
            # one would un-revoke it in everything but name.
            raise HTTPException(
                409, "Máy đã bị thu hồi — hãy liên kết lại máy trước khi cấp quyền.")
        pack = policy_module.publish(
            store, connection, tenant_id=tenant_id,
            scope_kind=policy_module.SCOPE_DEVICE, scope_ref=device_id,
            capabilities=device.get("capabilities"),
            user_sub=device["user_sub"], device_id=device_id, grants=grants,
            origins=enrolment_module.tenant_origins(
                store, connection, tenant_id=tenant_id))
        audit(store, connection, actor=f"user:{user_sub}",
              event_type="device.grants.updated", tenant_id=tenant_id,
              payload={"device_id": device_id,
                       "policy_version": pack["policy_version"],
                       # The roots themselves: "which folders did we hand to a
                       # laptop" is exactly what an auditor comes here to read.
                       "grants": [{"root": g["root"], "mode": g["mode"]}
                                  for g in grants],
                       "reason": (body.reason or "")[:512]})
    logger.info("device grants replaced device=%s count=%d version=%s",
                device_id, len(grants), pack["policy_version"])
    return {"device_id": device_id,
            "policy_version": pack["policy_version"],
            "grants": grants,
            "applies_on_reconnect": True}


__all__ = ["MAX_GRANTS", "MAX_PATTERNS", "router"]
