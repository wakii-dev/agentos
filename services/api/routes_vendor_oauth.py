"""Vendor "Kết nối" — OAuth to an external vendor account (spec mcp-external-gateway T-8,
R-5/R-13). Generic: every vendor is its ``vendor_profiles`` row; no route names a vendor.

Owner surface (``mcp.credential.manage``, the same gate and X1 ``tenant`` rule as
``routes_mcp_credentials``):

  - ``GET    /integrations/vendor-oauth``                          vendors + my connections + consent
  - ``POST   /integrations/vendor-oauth/{server_key}/start``       state + PKCE → vendor authorize URL
  - ``GET    /integrations/vendor-oauth/{server_key}/callback``    the vendor's redirect (see below)
  - ``POST   /integrations/vendor-oauth/{server_key}/complete``    the owner finishes: code → connections
  - ``POST   /integrations/vendor-oauth/{server_key}/static-token`` a vendor without OAuth (system-user token)
  - ``DELETE /integrations/vendor-oauth/connections/{credential_id}`` revoke at the vendor + locally

The callback is the one route without a bearer: the vendor sends the person's BROWSER
there, which carries no Portal token. It does nothing a stranger can use — it only parks
the code server-side (vault, 10 min) against a pending single-use ``state`` and redirects
to the Portal. The code is spent only by ``/complete``, an authenticated request of the
SAME owner who started the flow (state bound to owner + tenant + vendor). So a forged or
replayed callback cannot bind anybody's vendor account to anybody else.

No response, log line or audit row carries a token, a code, a verifier or a vault key;
bodies carrying a secret are validated here, not by FastAPI (a 422 would echo them).

AD-ORCH-1 (R-4): the api never reaches the external MCP gateway. ``start``, ``complete``
and the disconnect run their gateway step in the WORKER (``_vendor_oauth_dispatch``, one
awaited Temporal activity); the callback and the static token touch no gateway.
"""
from __future__ import annotations

from datetime import datetime
from typing import Any
from urllib.parse import urlencode

from fastapi import APIRouter, Body, Depends, HTTPException, Query, Request
from fastapi.responses import RedirectResponse

from . import _mcp_credentials_view as view
from .auth import Principal, require_permission, tenant_of
from .errors import canonical_errors, workflow_problem
from .routes_mcp_credentials import _TENANT_Q, _store, _tenant, _vault

router = APIRouter(tags=["vendor-oauth"])

_MANAGE = "mcp.credential.manage"
_PHASE = {"scope": "mcp_credentials", "phase": "connections",
          "phase_label": "Kết nối của tôi", "phase_label_en": "My connections"}
#: Portal page the callback returns the browser to (``services/ui-v2`` route).
PORTAL_RETURN = "/my-connections"
_STATUS = {"unknown_vendor": 404, "unknown_credential": 404, "gateway_not_wired": 503,
           "portal_url": 503}


def _problem(exc) -> Exception:
    from ..runtime.tools.vendor_oauth import VendorOAuthRefused

    code = exc.code if isinstance(exc, VendorOAuthRefused) else "invalid"
    if _STATUS.get(code) == 404:
        return HTTPException(404, "not found")
    canonical = "CONFIGURATION_REQUIRED" if _STATUS.get(code) == 503 else (
        "PERMISSION_DENIED" if code == "forbidden" else "VALIDATION_ERROR")
    return workflow_problem(
        canonical, detail=str(exc).split(": ", 1)[-1],
        detail_en=f"Vendor connection refused: {code}",
        resolution="Thử bấm \"Kết nối\" lại; nếu vẫn lỗi, nhờ quản trị kiểm tra cấu hình hãng.",
        resolution_en="Retry \"Connect\"; if it keeps failing, ask an admin to check the vendor.",
        step_name="Kết nối hãng ngoài", step_name_en="Vendor connection", field=code, **_PHASE)


def _portal_base(tenant_id: str) -> str:
    from .config_integrations import get_portal_public_url
    from .config_tunables import integration_url

    return integration_url("portal", get_portal_public_url(), tenant_id)


def _environment() -> str:
    from .config_integrations import get_platform_environment

    try:
        return get_platform_environment()
    except ValueError as exc:
        raise workflow_problem(
            "CONFIGURATION_REQUIRED", detail="Bản triển khai chưa khai môi trường (ci/uat/prod).",
            detail_en="AGENTOS_PLATFORM_ENVIRONMENT is not set.",
            resolution="Nhờ quản trị khai môi trường của bản triển khai.",
            resolution_en="Ask an admin to set the deployment environment.",
            step_name="Kết nối hãng ngoài", step_name_en="Vendor connection",
            field="environment", **_PHASE) from exc


def _text(body: dict, name: str, *, required: bool = True, limit: int = 4096) -> str:
    value = body.get(name)
    if value is None and not required:
        return ""
    if not isinstance(value, str) or (required and not value.strip()) or len(value) > limit:
        raise view.input_problem(name, "Thiếu hoặc sai thông tin bắt buộc.")
    return value


@router.get("/integrations/vendor-oauth")
async def list_vendor_connections(
    tenant: str | None = _TENANT_Q, p: Principal = Depends(require_permission(_MANAGE)),
) -> dict:
    from ..runtime.tools.mcp_credentials import MAX_CREDENTIAL_DAYS
    from ..runtime.tools.mcp_credentials_shared import manageable_tenants
    from ..runtime.tools.vendor_oauth import CONSENT_TEXT, CONSENT_TEXT_VERSION, vendor_options
    from ..runtime.tools.vendor_oauth_ops import connection_out
    from ..runtime.tools.vendor_oauth_store import list_vendor_credentials

    with _store()._conn() as conn:
        tenant_id, _ = _tenant(conn, p, tenant)
        rows = list_vendor_credentials(conn, tenant_id=tenant_id, owner_sub=p.username)
        vendors = vendor_options(conn, tenant_id=tenant_id)
        tenants = manageable_tenants(conn, owner_sub=p.username, home_tenant=tenant_of(p))
    return {"tenant_id": tenant_id, "tenants": tenants, "vendors": vendors,
            "items": [connection_out(r) for r in rows], "max_days": MAX_CREDENTIAL_DAYS,
            "consent": {"version": CONSENT_TEXT_VERSION, "text": CONSENT_TEXT}}


@router.post("/integrations/vendor-oauth/{server_key}/start")
@canonical_errors("VALIDATION_ERROR", "CONFIGURATION_REQUIRED", "PERMISSION_DENIED")
async def start_vendor_connect(
    server_key: str, body: Any = Body(...), p: Principal = Depends(require_permission(_MANAGE)),
) -> dict:
    from ..runtime.tools.vendor_oauth import VendorOAuthRefused
    from ._vendor_oauth_dispatch import run_op

    if not isinstance(body, dict):
        raise view.input_problem("body", "Yêu cầu không hợp lệ.")
    requested = body.get("tenant") if isinstance(body.get("tenant"), str) else None
    environment = _environment()
    with _store()._conn() as conn:
        tenant_id, acting = _tenant(conn, p, requested)
    try:
        out = await run_op("start", {
            "tenant_id": tenant_id, "owner_sub": p.username, "server_key": server_key,
            "environment": environment, "portal_base": _portal_base(tenant_id),
            "consent_text_version": str(body.get("consent_text_version") or ""),
            "label": _text(body, "label", required=False, limit=120),
            "acting_tenant": acting})
    except VendorOAuthRefused as exc:
        raise _problem(exc) from exc
    return {"authorize_url": out["authorize_url"], "expires_in": out["expires_in"]}


@router.get("/integrations/vendor-oauth/{server_key}/callback", include_in_schema=False)
async def vendor_oauth_callback(server_key: str, request: Request,
                                state: str = Query("", max_length=256)) -> RedirectResponse:
    """The vendor's redirect (no bearer — see the module docstring). Always a redirect to
    the Portal; the code never appears in it."""
    from ..runtime.tools.vendor_oauth import stash_callback

    params = dict(request.query_params)
    with _store()._conn() as conn:
        outcome = stash_callback(conn, _vault(), server_key=server_key, state=state,
                                 code=params.get("code") or params.get("auth_code"),
                                 callback=params, error=params.get("error"))
    query = {"vendor_connect": server_key, "outcome": outcome}
    if outcome == "pending":
        query["state"] = state
    return RedirectResponse(f"{PORTAL_RETURN}?{urlencode(query)}", status_code=303)


@router.post("/integrations/vendor-oauth/{server_key}/complete")
@canonical_errors("VALIDATION_ERROR", "CONFIGURATION_REQUIRED", "PERMISSION_DENIED")
async def complete_vendor_connect(
    server_key: str, body: Any = Body(...), p: Principal = Depends(require_permission(_MANAGE)),
) -> dict:
    from ..runtime.tools.vendor_oauth import VendorOAuthRefused
    from ._vendor_oauth_dispatch import run_op

    if not isinstance(body, dict):
        raise view.input_problem("body", "Yêu cầu không hợp lệ.")
    state = _text(body, "state", limit=256)
    try:
        out = await run_op("complete", {"server_key": server_key, "owner_sub": p.username,
                                        "state": state})
    except VendorOAuthRefused as exc:
        raise _problem(exc) from exc
    return {"server_key": server_key, "connected": list(out.get("connected") or [])}


@router.post("/integrations/vendor-oauth/{server_key}/static-token", status_code=201)
@canonical_errors("VALIDATION_ERROR", "CONFIGURATION_REQUIRED", "PERMISSION_DENIED")
async def store_vendor_static_token(
    server_key: str, body: Any = Body(...), p: Principal = Depends(require_permission(_MANAGE)),
) -> dict:
    from ..runtime.tools.vendor_oauth import VendorOAuthRefused, store_static_token
    from ..runtime.tools.vendor_oauth_ops import connection_out

    if not isinstance(body, dict):
        raise view.input_problem("body", "Yêu cầu không hợp lệ.")
    secret = _text(body, "secret")
    try:
        expires_at = datetime.fromisoformat(_text(body, "expires_at", limit=40)
                                            .replace("Z", "+00:00"))
    except ValueError as exc:
        raise view.input_problem("expires_at", "Hạn dùng không hợp lệ.") from exc
    requested = body.get("tenant") if isinstance(body.get("tenant"), str) else None
    with _store()._conn() as conn:
        tenant_id, acting = _tenant(conn, p, requested)
        try:
            row = store_static_token(
                conn, _vault(), tenant_id=tenant_id, owner_sub=p.username,
                server_key=server_key, account_ref=_text(body, "account_ref", limit=128),
                account_kind=body.get("account_kind") or None, secret=secret,
                expires_at=expires_at, label=_text(body, "label", required=False, limit=120),
                consent_text_version=str(body.get("consent_text_version") or ""),
                acting_tenant=acting)
        except VendorOAuthRefused as exc:
            raise _problem(exc) from exc
    return connection_out(row)


@router.delete("/integrations/vendor-oauth/connections/{credential_id}")
@canonical_errors("PERMISSION_DENIED", "VALIDATION_ERROR", "CONFIGURATION_REQUIRED")
async def disconnect_vendor(
    credential_id: str, tenant: str | None = _TENANT_Q,
    p: Principal = Depends(require_permission(_MANAGE)),
) -> dict:
    from ..runtime.tools.vendor_oauth import VendorOAuthRefused
    from ..runtime.tools.vendor_oauth_store import get_vendor_credential
    from ._vendor_oauth_dispatch import run_op

    store = _store()
    with store._conn() as conn:
        tenant_id, acting = _tenant(conn, p, tenant)
        row = get_vendor_credential(conn, tenant_id=tenant_id, credential_id=credential_id)
        if row is None or (row["owner_sub"] != p.username and not p.is_admin):
            raise HTTPException(404, "credential not found")
        flows = view.credential_workflows(conn, tenant_id=tenant_id, credential_id=credential_id)
    try:
        out = await run_op("disconnect", {
            "tenant_id": tenant_id, "credential_id": credential_id, "actor": p.username,
            "is_admin": bool(p.is_admin), "acting_tenant": acting})
    except VendorOAuthRefused as exc:
        raise _problem(exc) from exc
    view.resync_after_binding(store, flows)
    return out
