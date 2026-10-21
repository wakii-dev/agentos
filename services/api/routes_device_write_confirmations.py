"""``/devices/write-confirmations`` + ``/devices/standing-approvals`` (spec
mcp-enablement R-13, OpenAPI ``agentos-core.yaml``).

A recorded form submit on a person's machine pauses and asks. These routes are
how the person answers from the Portal (Cowork uses the same ones): list what is
waiting, Xác nhận / Huỷ one ask (optionally "Tự duyệt các lần sau"), list and
revoke standing approvals. Harness: **Governance / HITL**.

Who may do what: ``devices.link`` (any signed-in person) sees and decides the asks
of THEIR machines — the decision is consent to a write on one's own machine, so
only the owner decides (``write_approvals_store.decide``). ``scope=tenant`` and
revoking someone else's standing approval need ``devices.manage`` (IT).

Mounted through ``routes_devices`` (one ``/devices`` router). The two-segment
``GET /devices/standing-approvals`` beats ``GET /devices/{device_id}`` because the
app sorts static paths first (``_app_bootstrap.sort_routes_static_first``).
"""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field

from ..runtime.devices import write_approvals as wa
from ..runtime.devices import write_approvals_store as write_store
from ..runtime.devices.ids import CONFIRMATION_ID_RE, STANDING_ID_RE
from ._device_permissions import DEVICES_LINK
from ._devices_shapes import device_errors
from .auth import Principal, require_permission, tenant_of
from .routes_device_grants import _may_manage

router = APIRouter(tags=["devices"])

#: ``DeviceWriteConfirmation`` / ``DeviceStandingApproval`` fields — whitelist
#: projections: both schemas are ``additionalProperties: false``.
CONFIRMATION_FIELDS: tuple[str, ...] = (
    "confirmation_id", "job_id", "run_id", "step_id", "device_id", "device_name",
    "user_sub", "workflow_id", "level", "status", "mode", "standing_id", "summary",
    "summary_hash", "decided_by", "decided_at", "reason", "expires_at", "created_at",
)
STANDING_FIELDS: tuple[str, ...] = (
    "standing_id", "workflow_id", "workflow_name", "step_id", "step_name", "user_sub",
    "device_id", "device_name", "status", "created_from", "created_by", "created_at",
    "ended_by", "ended_at", "end_reason", "last_used_at",
)


class DecisionBody(BaseModel):
    """``DeviceWriteConfirmationDecision``."""

    model_config = ConfigDict(extra="forbid")

    decision: str = Field(pattern="^(confirm|cancel)$")
    standing: bool = False
    reason: str | None = Field(default=None, max_length=500)


class RevokeBody(BaseModel):
    """``DeviceStandingApprovalRevoke``."""

    model_config = ConfigDict(extra="forbid")

    reason: str = Field(min_length=write_store.MIN_REVOKE_REASON, max_length=500)


def _get_store() -> Any:
    from .app import get_store as _get_store_impl

    return _get_store_impl()


def _confirmation_view(row: dict, *, standing_allowed: bool) -> dict:
    view = {field: row.get(field) for field in CONFIRMATION_FIELDS}
    view["standing_allowed"] = standing_allowed
    return view


def _standing_view(row: dict) -> dict:
    return {field: row.get(field) for field in STANDING_FIELDS}


def _owner_scope(p: Principal, scope: str) -> str | None:
    """The ``user_sub`` filter: the caller, or None for ``scope=tenant`` (IT only)."""
    if scope == "tenant":
        if not _may_manage(p):
            raise HTTPException(403, "Xem toàn đơn vị cần quyền quản lý thiết bị.")
        return None
    return p.username


@router.get("/devices/write-confirmations")
async def list_device_write_confirmations(
    status: str = Query("pending", pattern="^(pending|all)$"),
    scope: str = Query("mine", pattern="^(mine|tenant)$"),
    p: Principal = Depends(require_permission(DEVICES_LINK)),
) -> dict:
    tenant_id, owner = tenant_of(p), _owner_scope(p, scope)
    store = _get_store()
    allowed = write_store.standing_enabled(store, tenant_id)
    with device_errors(), store._conn() as connection:
        rows = wa.list_confirmations(store, connection, tenant_id=tenant_id, user_sub=owner,
                                     pending_only=status == "pending")
    return {"items": [_confirmation_view(r, standing_allowed=allowed) for r in rows]}


@router.post("/devices/write-confirmations/{confirmation_id}/decide")
async def decide_device_write_confirmation(
    confirmation_id: str, body: DecisionBody,
    p: Principal = Depends(require_permission(DEVICES_LINK)),
) -> dict:
    if not CONFIRMATION_ID_RE.match(confirmation_id):
        raise HTTPException(404, "Không tìm thấy yêu cầu xác nhận.")
    tenant_id = tenant_of(p)
    store = _get_store()
    with device_errors(), store._conn() as connection:
        row = write_store.decide(
            store, connection, tenant_id=tenant_id, principal_sub=p.username,
            confirmation_id=confirmation_id, decision=body.decision,
            standing=body.standing, reason=body.reason, principal_roles=list(p.roles))
    return _confirmation_view(
        row, standing_allowed=write_store.standing_enabled(store, tenant_id))


@router.get("/devices/standing-approvals")
async def list_device_standing_approvals(
    status: str = Query("active", pattern="^(active|all)$"),
    scope: str = Query("mine", pattern="^(mine|tenant)$"),
    p: Principal = Depends(require_permission(DEVICES_LINK)),
) -> dict:
    tenant_id, owner = tenant_of(p), _owner_scope(p, scope)
    store = _get_store()
    with device_errors(), store._conn() as connection:
        rows = wa.list_standing(store, connection, tenant_id=tenant_id, user_sub=owner,
                                active_only=status == "active")
    return {"items": [_standing_view(r) for r in rows],
            "standing_enabled": write_store.standing_enabled(store, tenant_id)}


@router.post("/devices/standing-approvals/{standing_id}/revoke")
async def revoke_device_standing_approval(
    standing_id: str, body: RevokeBody,
    p: Principal = Depends(require_permission(DEVICES_LINK)),
) -> dict:
    if not STANDING_ID_RE.match(standing_id):
        raise HTTPException(404, "Không tìm thấy duyệt thường trực.")
    tenant_id = tenant_of(p)
    store = _get_store()
    with device_errors(), store._conn() as connection:
        row = write_store.revoke_standing(
            store, connection, tenant_id=tenant_id, standing_id=standing_id,
            actor_sub=p.username, owner_sub=None if _may_manage(p) else p.username,
            reason=body.reason)
    return _standing_view(row)


__all__ = ["CONFIRMATION_FIELDS", "STANDING_FIELDS", "router"]
