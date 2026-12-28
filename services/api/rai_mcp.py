"""RAI MCP fail-safe guidance adapter (Option A — single-spine Harness DAG).

Connects Harness phases (`shape` -> `b3_shape`, `build` -> `b5_build`,
`quality_gate` -> `b6_verify`) to hosted RAI MCP (default `https://rai.frt.vn/mcp`)
strictly as READ-ONLY enrichment/guidance.

Invariants:
- Single spine: Harness DAG + Neon remain the ONLY source of truth for ticket status.
- Fail-safe: missing/expired Keycloak JWT (401/403), timeout, 5xx, network failure,
  or malformed payload NEVER raises into or deadlocks the Harness DAG.
- Zero secret leakage: JWT is read exclusively from server-side env vars
  (`AGENTOS_RAI_MCP_JWT` / `RAI_MCP_JWT`) and is never logged or returned to UI.
"""
from __future__ import annotations

import asyncio
import ipaddress
import json
import logging
import os
import socket
import time
import urllib.error
import urllib.parse
import urllib.request
from typing import Any

from fastapi import APIRouter, HTTPException, Request

from services.api.audit_log import log_pipeline_event
from services.api.auth_routes import _require_role
from services.api.org_brain import read_brain, write_brain
from services.api.orgs import org_role

logger = logging.getLogger("agentos.api.rai_mcp")

router = APIRouter(prefix="/rai", tags=["rai-mcp"])

DEFAULT_RAI_MCP_URL = "https://rai.frt.vn/mcp"
DEFAULT_TIMEOUT_S = 5.0
MIN_TIMEOUT_S = 1.0
MAX_TIMEOUT_S = 30.0
VALID_FALLBACK_POLICIES = ("continue", "escalate")

PHASE_TO_TOUCHPOINT: dict[str, str] = {
    "shape": "b3_shape",
    "build": "b5_build",
    "quality_gate": "b6_verify",
}

_CONFIG_CACHE: dict[str, dict[str, Any]] = {}
_HEALTH_CACHE: dict[str, dict[str, Any]] = {}

_STATUS_LABELS: dict[str, str] = {
    "disabled": "Lớp nối RAI đang tắt",
    "not_configured": "Chưa cấu hình JWT RAI MCP (chế độ an toàn)",
    "ok": "RAI MCP sẵn sàng",
    "auth_expired": "JWT Keycloak hết hạn hoặc bị từ chối (401/403)",
    "timeout": "RAI MCP quá thời gian chờ",
    "unreachable": "Không kết nối được máy chủ RAI MCP",
    "upstream_error": "Máy chủ RAI MCP trả về lỗi",
}


def _env_jwt() -> str:
    """Read RAI MCP Keycloak bearer token strictly from server-side env."""
    return (
        os.environ.get("AGENTOS_RAI_MCP_JWT")
        or os.environ.get("RAI_MCP_JWT")
        or ""
    ).strip()


def _env_url() -> str:
    return (
        os.environ.get("AGENTOS_RAI_MCP_URL")
        or os.environ.get("RAI_MCP_URL")
        or DEFAULT_RAI_MCP_URL
    ).strip()


def _env_enabled() -> bool:
    raw = os.environ.get("AGENTOS_RAI_MCP_ENABLED", "1").strip().lower()
    return raw not in ("0", "false", "off", "no")


def validate_mcp_url(url: str) -> str:
    """Validate MCP URL (HTTPS required, except loopback HTTP for local testing)."""
    cleaned = url.strip()
    if not cleaned:
        raise ValueError("URL RAI MCP không được để trống")
    parsed = urllib.parse.urlparse(cleaned)
    if parsed.scheme not in ("https", "http"):
        raise ValueError("URL RAI MCP phải dùng giao thức https://")
    host = (parsed.hostname or "").strip().lower()
    if not host:
        raise ValueError("URL RAI MCP thiếu tên miền")
    # Block cloud metadata endpoints explicitly
    if host in ("169.254.169.254", "metadata.google.internal"):
        raise ValueError("URL RAI MCP không hợp lệ (metadata host bị chặn)")
    is_loopback = host in ("localhost", "127.0.0.1", "::1")
    if parsed.scheme == "http" and not is_loopback:
        raise ValueError("URL RAI MCP bên ngoài bắt buộc dùng https://")
    try:
        ip = ipaddress.ip_address(host)
        if ip.is_link_local:
            raise ValueError("URL RAI MCP không được trỏ tới địa chỉ link-local")
    except ValueError as exc:
        if "link-local" in str(exc):
            raise
    return cleaned.rstrip("/")


def _default_config() -> dict[str, Any]:
    return {
        "enabled": _env_enabled(),
        "mcpUrl": _env_url(),
        "timeoutS": DEFAULT_TIMEOUT_S,
        "fallbackPolicy": "continue",
        "updatedAt": None,
        "updatedBy": None,
    }


def get_rai_config(org_id: str) -> dict[str, Any]:
    """Load non-secret RAI config for an org (cache -> Neon org_brain -> env default)."""
    if org_id in _CONFIG_CACHE:
        return dict(_CONFIG_CACHE[org_id])
    cfg = _default_config()
    try:
        stored = read_brain(org_id, "rai_mcp_config", requester_org=org_id)
        if isinstance(stored, dict):
            if "enabled" in stored:
                cfg["enabled"] = bool(stored["enabled"])
            if stored.get("mcpUrl"):
                cfg["mcpUrl"] = validate_mcp_url(str(stored["mcpUrl"]))
            if stored.get("timeoutS") is not None:
                cfg["timeoutS"] = max(MIN_TIMEOUT_S, min(MAX_TIMEOUT_S, float(stored["timeoutS"])))
            if stored.get("fallbackPolicy") in VALID_FALLBACK_POLICIES:
                cfg["fallbackPolicy"] = stored["fallbackPolicy"]
            cfg["updatedAt"] = stored.get("updatedAt")
            cfg["updatedBy"] = stored.get("updatedBy")
    except Exception:  # noqa: BLE001 — fail-safe: fallback to defaults
        pass
    _CONFIG_CACHE[org_id] = dict(cfg)
    return cfg


def save_rai_config(org_id: str, patch: dict[str, Any], actor: str) -> dict[str, Any]:
    cur = get_rai_config(org_id)
    if "enabled" in patch:
        cur["enabled"] = bool(patch["enabled"])
    if "mcpUrl" in patch and patch["mcpUrl"] is not None:
        cur["mcpUrl"] = validate_mcp_url(str(patch["mcpUrl"]))
    if "timeoutS" in patch and patch["timeoutS"] is not None:
        try:
            tval = float(patch["timeoutS"])
        except (TypeError, ValueError) as exc:
            raise ValueError("timeoutS phải là số") from exc
        if tval < MIN_TIMEOUT_S or tval > MAX_TIMEOUT_S:
            raise ValueError(f"timeoutS phải nằm trong khoảng {MIN_TIMEOUT_S}–{MAX_TIMEOUT_S}s")
        cur["timeoutS"] = tval
    if "fallbackPolicy" in patch and patch["fallbackPolicy"] is not None:
        pol = str(patch["fallbackPolicy"]).strip()
        if pol not in VALID_FALLBACK_POLICIES:
            raise ValueError(f"fallbackPolicy phải thuộc {VALID_FALLBACK_POLICIES}")
        cur["fallbackPolicy"] = pol
    cur["updatedAt"] = int(time.time() * 1000)
    cur["updatedBy"] = actor
    _CONFIG_CACHE[org_id] = dict(cur)
    try:
        write_brain(org_id, "rai_mcp_config", cur)
    except Exception as exc:  # noqa: BLE001 — keep runtime working if DB temporarily unavailable
        logger.warning("không lưu được rai_mcp_config vào Neon cho org %s: %s", org_id, type(exc).__name__)
    return dict(cur)


def public_rai_status(org_id: str) -> dict[str, Any]:
    """UI-safe RAI status — NEVER includes token contents."""
    cfg = get_rai_config(org_id)
    token_configured = bool(_env_jwt())
    cached = _HEALTH_CACHE.get(org_id)
    if not cfg["enabled"]:
        state = "disabled"
    elif not token_configured:
        state = "not_configured"
    elif cached:
        state = cached.get("status", "not_configured")
    else:
        state = "configured"
    return {
        "orgId": org_id,
        "enabled": cfg["enabled"],
        "mcpUrl": cfg["mcpUrl"],
        "timeoutS": cfg["timeoutS"],
        "fallbackPolicy": cfg["fallbackPolicy"],
        "tokenConfigured": token_configured,
        "status": state,
        "statusLabel": _STATUS_LABELS.get(state, "Đã cấu hình — chờ kiểm tra"),
        "lastCheckedAt": cached.get("checkedAt") if cached else None,
        "lastDetail": cached.get("detail") if cached else None,
        "touchpoints": list(PHASE_TO_TOUCHPOINT.values()),
        "updatedAt": cfg.get("updatedAt"),
    }


def _http_jsonrpc_sync(url: str, jwt_token: str, payload: dict[str, Any], timeout_s: float) -> dict[str, Any]:
    """Execute one bounded JSON-RPC POST request (no token logging)."""
    data = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=data,
        method="POST",
        headers={
            "Content-Type": "application/json",
            "Accept": "application/json",
            "Authorization": f"Bearer {jwt_token}",
        },
    )
    with urllib.request.urlopen(req, timeout=timeout_s) as resp:  # noqa: S310 — validated HTTPS URL
        raw = resp.read(256_000).decode("utf-8", errors="replace")
        return json.loads(raw)


def _classify_error(exc: Exception) -> tuple[str, str]:
    if isinstance(exc, urllib.error.HTTPError):
        if exc.code in (401, 403):
            return "auth_expired", f"HTTP {exc.code}: JWT Keycloak hết hạn hoặc không có quyền"
        return "upstream_error", f"HTTP {exc.code}: máy chủ RAI lỗi"
    if isinstance(exc, (TimeoutError, socket.timeout)):
        return "timeout", "Hết thời gian chờ phản hồi từ RAI MCP"
    if isinstance(exc, urllib.error.URLError):
        reason = getattr(exc, "reason", None)
        if isinstance(reason, (TimeoutError, socket.timeout)):
            return "timeout", "Hết thời gian chờ phản hồi từ RAI MCP"
        return "unreachable", "Không kết nối được tới máy chủ RAI MCP"
    if isinstance(exc, json.JSONDecodeError):
        return "upstream_error", "Phản hồi JSON từ RAI MCP không hợp lệ"
    return "upstream_error", f"Lỗi gọi RAI MCP ({type(exc).__name__})"


def _safe_audit_rai(org_id: str, flow_id: str, actor: str, touchpoint: str, outcome: str) -> None:
    try:
        log_pipeline_event(
            flow_id=flow_id,
            client_id=org_id,
            actor=actor,
            mcp_tools_called=[f"rai.{touchpoint}"],
            outcome=outcome,
        )
    except Exception:  # noqa: BLE001 — audit outage must never block DAG
        pass


async def fetch_rai_guidance(
    org_id: str,
    ticket_id: str,
    phase: str,
    context_summary: str,
    *,
    actor: str = "harness",
    http_call=_http_jsonrpc_sync,
) -> dict[str, Any]:
    """Fail-safe RAI guidance lookup for `shape`, `build`, `quality_gate`.

    Guaranteed NEVER to raise or deadlock the Harness DAG.
    """
    touchpoint = PHASE_TO_TOUCHPOINT.get(phase)
    if not touchpoint:
        return {
            "available": False,
            "status": "skipped",
            "touchpoint": None,
            "phase": phase,
            "policy": "continue",
            "escalate": False,
            "deadlocked": False,
            "guidance": None,
            "summary": "Pha này không yêu cầu hướng dẫn RAI.",
        }

    cfg = get_rai_config(org_id)
    policy = cfg["fallbackPolicy"]
    flow_id = f"{ticket_id}:{touchpoint}"

    if not cfg["enabled"]:
        _safe_audit_rai(org_id, flow_id, actor, touchpoint, "skipped:disabled")
        return {
            "available": False,
            "status": "disabled",
            "touchpoint": touchpoint,
            "phase": phase,
            "policy": policy,
            "escalate": False,
            "deadlocked": False,
            "guidance": None,
            "summary": _STATUS_LABELS["disabled"],
        }

    jwt_token = _env_jwt()
    if not jwt_token:
        outcome = "escalated:not_configured" if policy == "escalate" else "fallback:not_configured"
        _safe_audit_rai(org_id, flow_id, actor, touchpoint, outcome)
        return {
            "available": False,
            "status": "not_configured",
            "touchpoint": touchpoint,
            "phase": phase,
            "policy": policy,
            "escalate": policy == "escalate",
            "deadlocked": False,
            "guidance": None,
            "summary": _STATUS_LABELS["not_configured"],
        }

    rpc_payload = {
        "jsonrpc": "2.0",
        "id": f"{ticket_id}-{touchpoint}",
        "method": "tools/call",
        "params": {
            "name": f"rai.{touchpoint}.guidance",
            "arguments": {
                "ticketId": ticket_id,
                "phase": phase,
                "context": context_summary[:1500],
            },
        },
    }

    try:
        res = await asyncio.to_thread(
            http_call, cfg["mcpUrl"], jwt_token, rpc_payload, cfg["timeoutS"]
        )
        if not isinstance(res, dict) or res.get("error"):
            raise ValueError("RAI JSON-RPC error response")
        raw_result = res.get("result")
        if isinstance(raw_result, dict):
            text = str(raw_result.get("guidance") or raw_result.get("summary") or json.dumps(raw_result, ensure_ascii=False))
        else:
            text = str(raw_result or "")
        _HEALTH_CACHE[org_id] = {
            "status": "ok",
            "checkedAt": int(time.time() * 1000),
            "detail": f"Phản hồi hợp lệ cho {touchpoint}",
        }
        _safe_audit_rai(org_id, flow_id, actor, touchpoint, "ok")
        return {
            "available": True,
            "status": "ok",
            "touchpoint": touchpoint,
            "phase": phase,
            "policy": policy,
            "escalate": False,
            "deadlocked": False,
            "guidance": text[:2000],
            "summary": f"Đã nhận hướng dẫn từ RAI ({touchpoint}).",
        }
    except Exception as exc:  # noqa: BLE001 — fail-safe invariant: NEVER raise into DAG
        code, detail = _classify_error(exc)
        logger.warning("RAI guidance fail-safe (%s) cho %s/%s: %s", code, ticket_id, touchpoint, detail)
        _HEALTH_CACHE[org_id] = {
            "status": code,
            "checkedAt": int(time.time() * 1000),
            "detail": detail,
        }
        outcome = f"escalated:{code}" if policy == "escalate" else f"fallback:{code}"
        _safe_audit_rai(org_id, flow_id, actor, touchpoint, outcome)
        return {
            "available": False,
            "status": code,
            "touchpoint": touchpoint,
            "phase": phase,
            "policy": policy,
            "escalate": policy == "escalate",
            "deadlocked": False,
            "guidance": None,
            "summary": f"{detail} — DAG vẫn tiếp tục an toàn (fail-safe).",
        }


async def probe_rai_health(org_id: str, *, http_call=_http_jsonrpc_sync) -> dict[str, Any]:
    """Probe hosted RAI MCP `tools/list` endpoint with strict timeout."""
    cfg = get_rai_config(org_id)
    now_ms = int(time.time() * 1000)
    if not cfg["enabled"]:
        _HEALTH_CACHE[org_id] = {"status": "disabled", "checkedAt": now_ms, "detail": _STATUS_LABELS["disabled"]}
        return public_rai_status(org_id)
    jwt_token = _env_jwt()
    if not jwt_token:
        _HEALTH_CACHE[org_id] = {
            "status": "not_configured",
            "checkedAt": now_ms,
            "detail": "Thiếu biến môi trường AGENTOS_RAI_MCP_JWT trên máy chủ.",
        }
        return public_rai_status(org_id)
    payload = {"jsonrpc": "2.0", "id": "probe", "method": "tools/list", "params": {}}
    try:
        res = await asyncio.to_thread(http_call, cfg["mcpUrl"], jwt_token, payload, cfg["timeoutS"])
        tools = (res.get("result") or {}).get("tools") if isinstance(res, dict) else None
        count = len(tools) if isinstance(tools, list) else 0
        _HEALTH_CACHE[org_id] = {
            "status": "ok",
            "checkedAt": now_ms,
            "detail": f"Kết nối thành công ({count} tools khả dụng).",
        }
    except Exception as exc:  # noqa: BLE001
        code, detail = _classify_error(exc)
        _HEALTH_CACHE[org_id] = {"status": code, "checkedAt": now_ms, "detail": detail}
    return public_rai_status(org_id)


@router.get("/config")
async def get_config_route(request: Request, orgId: str = "") -> dict[str, Any]:
    claims = _require_role(request, "map.read")
    oid = orgId.strip()
    if not oid:
        raise HTTPException(422, "orgId bắt buộc")
    if org_role(oid, claims["sub"], claims["role"] == "admin") == "":
        raise HTTPException(403, "bạn không thuộc organization này")
    return public_rai_status(oid)


@router.patch("/config")
async def patch_config_route(request: Request) -> dict[str, Any]:
    claims = _require_role(request, "map.read")
    body = await request.json()
    oid = str(body.get("orgId") or "").strip()
    if not oid:
        raise HTTPException(422, "orgId bắt buộc")
    is_admin = claims["role"] == "admin"
    role = org_role(oid, claims["sub"], is_admin)
    if role != "owner" and not is_admin:
        raise HTTPException(403, "chỉ owner hoặc admin được đổi cấu hình RAI MCP")
    try:
        save_rai_config(oid, body, claims["sub"])
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    return public_rai_status(oid)


@router.post("/probe")
async def probe_route(request: Request) -> dict[str, Any]:
    claims = _require_role(request, "map.read")
    body = await request.json()
    oid = str(body.get("orgId") or "").strip()
    if not oid:
        raise HTTPException(422, "orgId bắt buộc")
    if org_role(oid, claims["sub"], claims["role"] == "admin") == "":
        raise HTTPException(403, "bạn không thuộc organization này")
    return await probe_rai_health(oid)
