"""Admin API for the MCP endpoint registry per FRT environment (B 2026-10-25).

  - ``GET  /admin/mcp/endpoints``                                   every server × ci/uat/prod
  - ``PUT  /admin/mcp/endpoints/{server_key}/{environment}``        create / edit one cell row
  - ``POST /admin/mcp/endpoints/{server_key}/{environment}/verify`` ready → verified

Gate: ``mcp.admin`` (same as ``routes_mcp_servers``; the registry is platform-level, so
there is no ``tenant_id``). Every write needs a reason and emits an ``admin.mcp.endpoint_*``
audit event with the field-level diff (no value here can be a secret: the registry
refuses credential-shaped cells). Rules live in ``runtime/tools/mcp_endpoints``.
"""
from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field

from .auth import Principal, require_permission
from .errors import canonical_errors, workflow_problem

router = APIRouter(tags=["mcp-admin"])

_PHASE = {"scope": "mcp_admin", "phase": "admin",
          "phase_label": "Kết nối hệ thống", "phase_label_en": "System connections"}


def _get_store():
    from .app import get_store
    return get_store()


def _refused(exc) -> Exception:
    return workflow_problem(
        "VALIDATION_ERROR", detail=str(exc), detail_en=f"Endpoint refused: {exc.code}",
        resolution="Sửa ô bị từ chối rồi lưu lại.", resolution_en="Fix the refused field.",
        step_name="Sửa địa chỉ theo môi trường", step_name_en="Edit environment endpoint",
        field=exc.field or exc.code, **_PHASE)


class EndpointBody(BaseModel):
    base_url: str | None = Field(default=None, max_length=500)
    auth_method: str | None = Field(default=None, max_length=40)
    credential_headers: list[str] | None = Field(default=None, max_length=8)
    gateway_target: str | None = Field(default=None, max_length=63)
    test_account: str | None = Field(default=None, max_length=120)
    rate_limit: str | None = Field(default=None, max_length=120)
    notes: str | None = Field(default=None, max_length=1000)
    #: ``""`` clears the borrow; ``null`` = unchanged.
    cross_env_of: str | None = Field(default=None, max_length=10)
    status: Literal["planned", "ready"] | None = None
    #: spec mcp-external-gateway (T-4 store, T-8 route): one zone per server across
    #: environments; an external row lists its egress hosts (exact FQDNs).
    zone: Literal["internal", "external"] | None = None
    allowed_hosts: list[str] | None = Field(default=None, max_length=20)
    reason: str = Field(min_length=5, max_length=500)


class VerifyBody(BaseModel):
    reason: str = Field(min_length=5, max_length=500)


def _active_environment() -> tuple[str | None, str]:
    from services.api.config_integrations import get_platform_environment
    try:
        return get_platform_environment(), ""
    except ValueError as exc:
        return None, str(exc)


@router.get("/admin/mcp/endpoints")
@canonical_errors("VALIDATION_ERROR")
async def list_mcp_endpoints(_p: Principal = Depends(require_permission("mcp.admin"))) -> dict:
    from ..runtime.tools import mcp_endpoints as reg

    env, env_error = _active_environment()
    with _get_store()._conn() as conn:
        rows = reg.list_endpoints(conn)
        keys = sorted(reg.known_server_keys(conn) | {r["server_key"] for r in rows})
        servers = []
        for key in keys:
            mine = {r["environment"]: r for r in rows if r["server_key"] == key}
            active, unresolved = None, ""
            if env and mine:
                try:
                    active = reg.resolve_active(conn, key, environment=env).as_dict()
                except reg.EndpointUnresolved as exc:
                    unresolved = exc.reason
            servers.append({"server_key": key,
                            "environments": {e: mine.get(e) for e in reg.ENVIRONMENTS},
                            "active": active, "unresolved": unresolved})
    return {"environments": list(reg.ENVIRONMENTS), "auth_methods": list(reg.AUTH_METHODS),
            "zones": list(reg.ZONES),
            "statuses": list(reg.STATUSES), "active_environment": env,
            "active_environment_error": env_error, "servers": servers}


@router.put("/admin/mcp/endpoints/{server_key}/{environment}")
@canonical_errors("VALIDATION_ERROR")
async def put_mcp_endpoint(server_key: str, environment: str, body: EndpointBody,
                           p: Principal = Depends(require_permission("mcp.admin"))) -> dict:
    from ..runtime.tools.mcp_endpoints import EndpointRefused, upsert_endpoint

    fields = {k: v for k, v in body.model_dump(exclude={"reason"}).items() if v is not None}
    store = _get_store()
    try:
        with store._conn() as conn:
            result = upsert_endpoint(conn, server_key=server_key, environment=environment,
                                     fields=fields, actor=p.username, source="admin")
    except EndpointRefused as exc:
        raise _refused(exc) from exc
    from ..runtime.tools.external_zone_hosts import reset_cache

    reset_cache()  # allowed_hosts feed http_gateway's external-zone refusal (T-9 IR-1)
    store.audit(event_type="admin.mcp.endpoint_upsert", actor=p.username,
                payload={"server_key": server_key, "environment": environment,
                         "created": result["before"] is None, "changes": result["changes"],
                         "source": "admin", "reason": body.reason})
    return result["row"]


@router.post("/admin/mcp/endpoints/{server_key}/{environment}/verify")
@canonical_errors("VALIDATION_ERROR")
async def verify_mcp_endpoint(server_key: str, environment: str, body: VerifyBody,
                              p: Principal = Depends(require_permission("mcp.admin"))) -> dict:
    from ..runtime.tools.mcp_endpoints import EndpointRefused, verify_endpoint

    store = _get_store()
    try:
        with store._conn() as conn:
            row = verify_endpoint(conn, server_key=server_key, environment=environment,
                                  actor=p.username)
    except EndpointRefused as exc:
        raise _refused(exc) from exc
    store.audit(event_type="admin.mcp.endpoint_verify", actor=p.username,
                payload={"server_key": server_key, "environment": environment,
                         "reason": body.reason})
    return row
