"""Admin API for vendor profiles of the external MCP gateway (spec mcp-external-gateway T-8,
R-13; data layer T-4 ``runtime/tools/vendor_profiles``).

  - ``GET  /admin/vendor-profiles``                         every profile (any status)
  - ``GET  /admin/vendor-profiles/{server_key}/versions``   the append-only history
  - ``PUT  /admin/vendor-profiles/{server_key}``            create / edit (JSON Schema + rules)
  - ``POST /admin/vendor-profiles/{server_key}/retire``     soft retire (reason required)
  - ``POST /admin/vendor-profiles/{server_key}/restore``    back to active

Gate ``mcp.admin`` (the same door as the endpoint registry — platform-level, no tenant).
Every write needs a reason and emits an ``admin.vendor_profile_*`` audit event (on top of
the store's own version row). A profile can never carry a secret (the store refuses a
secret-shaped value; app secrets are vault references), so a profile document is safe to
show back. Plugging a vendor in is DATA: no deploy of code (spec R-13).
"""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from .auth import Principal, require_permission
from .errors import canonical_errors, workflow_problem

router = APIRouter(tags=["mcp-admin"])

_ADMIN = "mcp.admin"
_PHASE = {"scope": "mcp_admin", "phase": "admin",
          "phase_label": "Kết nối hệ thống", "phase_label_en": "System connections"}


def _get_store():
    from .app import get_store
    return get_store()


def _refused(exc) -> Exception:
    detail = str(exc)
    path = getattr(exc, "path", "")
    return workflow_problem(
        "VALIDATION_ERROR", detail=detail + (f" (tại {path})" if path else ""),
        detail_en=f"Vendor profile refused: {exc.code}",
        resolution="Sửa ô bị từ chối trong hồ sơ hãng rồi lưu lại.",
        resolution_en="Fix the refused field of the vendor profile and save again.",
        step_name="Hồ sơ hãng ngoài", step_name_en="Vendor profile",
        field=path or exc.code, **_PHASE)


class ProfileBody(BaseModel):
    profile: dict[str, Any]
    reason: str = Field(min_length=5, max_length=500)


class ReasonBody(BaseModel):
    reason: str = Field(min_length=5, max_length=500)


def _hosts_changed() -> None:
    """A profile's URLs feed ``http_gateway``'s external-zone refusal list (T-9 IR-1)."""
    from ..runtime.tools.external_zone_hosts import reset_cache

    reset_cache()


def _out(row: dict) -> dict:
    from datetime import datetime

    return {k: (v.isoformat() if isinstance(v, datetime) else v) for k, v in row.items()}


@router.get("/admin/vendor-profiles")
async def list_vendor_profiles(_p: Principal = Depends(require_permission(_ADMIN))) -> dict:
    from ..runtime.tools.vendor_profiles import list_profiles
    from ..runtime.tools.vendor_profiles_ddl import PROFILE_KINDS, PROFILE_STATUSES

    with _get_store()._conn() as conn:
        rows = list_profiles(conn)
    return {"kinds": list(PROFILE_KINDS), "statuses": list(PROFILE_STATUSES),
            "items": [_out(r) for r in rows]}


@router.get("/admin/vendor-profiles/{server_key}/versions")
async def vendor_profile_versions(server_key: str,
                                  _p: Principal = Depends(require_permission(_ADMIN))) -> dict:
    from ..runtime.tools.vendor_profiles import get_profile, list_versions

    with _get_store()._conn() as conn:
        if get_profile(conn, server_key) is None:
            raise HTTPException(404, "vendor profile not found")
        return {"server_key": server_key,
                "versions": [_out(v) for v in list_versions(conn, server_key)]}


@router.put("/admin/vendor-profiles/{server_key}")
@canonical_errors("VALIDATION_ERROR")
async def put_vendor_profile(server_key: str, body: ProfileBody,
                             p: Principal = Depends(require_permission(_ADMIN))) -> dict:
    from ..runtime.tools.vendor_profiles import VendorProfileRefused, upsert_profile

    if body.profile.get("server_key") != server_key:
        raise _refused(VendorProfileRefused("server_key_mismatch",
                                            "server_key trong hồ sơ phải trùng địa chỉ.",
                                            path="server_key"))
    store = _get_store()
    try:
        with store._conn() as conn:
            result = upsert_profile(conn, body.profile, actor=p.username, reason=body.reason)
    except VendorProfileRefused as exc:
        raise _refused(exc) from exc
    row = result["row"]
    _hosts_changed()
    if result["changed"]:
        store.audit(event_type="admin.vendor_profile_upsert", actor=p.username,
                    payload={"server_key": server_key, "created": result["before"] is None,
                             "version": row["version"], "profile_hash": row["profile_hash"],
                             "reason": body.reason})
    return {**_out(row), "changed": result["changed"]}


async def _status(server_key: str, body: ReasonBody, p: Principal, *, to: str) -> dict:
    from ..runtime.tools.vendor_profiles import (
        VendorProfileRefused, get_profile, restore_profile, retire_profile,
    )

    store = _get_store()
    try:
        with store._conn() as conn:
            if get_profile(conn, server_key) is None:
                raise HTTPException(404, "vendor profile not found")
            fn = retire_profile if to == "retired" else restore_profile
            row = fn(conn, server_key, actor=p.username, reason=body.reason)
    except VendorProfileRefused as exc:
        raise _refused(exc) from exc
    _hosts_changed()
    store.audit(event_type=f"admin.vendor_profile_{'retire' if to == 'retired' else 'restore'}",
                actor=p.username, payload={"server_key": server_key,
                                           "version": row["version"], "reason": body.reason})
    return _out(row)


@router.post("/admin/vendor-profiles/{server_key}/retire")
@canonical_errors("VALIDATION_ERROR")
async def retire_vendor_profile(server_key: str, body: ReasonBody,
                                p: Principal = Depends(require_permission(_ADMIN))) -> dict:
    return await _status(server_key, body, p, to="retired")


@router.post("/admin/vendor-profiles/{server_key}/restore")
@canonical_errors("VALIDATION_ERROR")
async def restore_vendor_profile(server_key: str, body: ReasonBody,
                                 p: Principal = Depends(require_permission(_ADMIN))) -> dict:
    return await _status(server_key, body, p, to="active")
