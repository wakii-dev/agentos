"""Setting cho bot giống app orca (B 2026-12-22 — làm tất cả 3 tab).

- POST /bots/launch   → RPC agent.launch (flat params; mutation → envelope  # naming-ignore: tên method/key RPC của orca
  orchestrationRequestId như agent.send). Launch bot mới: agent/worktree/  # naming-ignore: tên method/key RPC của orca
  model/effort/surface/prompt.
- GET  /orca-settings → settings.get lọc WHITELIST (subset an toàn — không
  đụng account/experimental).
- PATCH /orca-settings → settings.update (FLAT patch {"key": value}) từng-key
  whitelist; FE bắt buộc confirm trước khi gọi.
"""
from __future__ import annotations

import uuid
from typing import Any

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field

from services.api.auth.routes import _require_role
from services.api.orca_rpc import OrcaRpcError, get_client

router = APIRouter()

# Subset an toàn của 72 settings — schema-driven cho FE (type: str|bool|int|map|list)
WHITELIST: dict[str, str] = {
    "defaultTuiAgent": "str",  # naming-ignore: tên method/key RPC của orca
    "agentDefaultSurface": "str",
    "disabledTuiAgents": "list",  # naming-ignore: tên method/key RPC của orca
    "agentDefaultArgs": "map",
    "agentDefaultEnv": "map",
    "agentCmdOverrides": "map",
    "nativeChatAutoName": "bool",
    "nativeChatAutoContinueAfterUsageLimit": "bool",
    "nativeChatIdleStopMinutes": "int",
    "nativeChatInheritShellEnvironment": "bool",
    "nestedWorkerMaxDepth": "int",
    "orchestrationWorkerAutoReleaseEnabled": "bool",
    "defaultTaskSource": "str",
    "branchPrefix": "str",
    "terminalScrollbackRows": "int",
}
KNOWN_AGENTS = {"claude", "codex", "dsh", "pi", "goose", "gemini", "copilot-cli", "claude-agent-teams"}  # naming-ignore: tên method/key RPC của orca
SURFACES = {"chat", "terminal"}


async def _rpc(method: str, params: dict[str, Any], envelope: dict | None = None) -> Any:
    """1 cửa RPC — test monkeypatch."""
    return await get_client().call(method, params, envelope_extra=envelope)


class LaunchIn(BaseModel):
    agent: str = Field(min_length=1)  # naming-ignore: tên method/key RPC của orca
    worktree: str | None = None
    model: str | None = None
    effort: str | None = None
    surface: str | None = None
    prompt: str | None = Field(default=None, max_length=8000)


@router.post("/bots/launch")
async def launch_bot(body: LaunchIn, request: Request) -> dict:
    _require_role(request, "chat.send")
    if body.agent not in KNOWN_AGENTS:  # naming-ignore: tên method/key RPC của orca
        raise HTTPException(400, f"agent không biết: {body.agent} (danh sách: {sorted(KNOWN_AGENTS)})")  # naming-ignore: tên method/key RPC của orca
    if body.effort and not body.model:
        raise HTTPException(400, "effort yêu cầu model")
    if body.surface and body.surface not in SURFACES:
        raise HTTPException(400, "surface phải là chat | terminal")
    params: dict[str, Any] = {"agent": body.agent}  # naming-ignore: tên method/key RPC của orca
    for k in ("worktree", "model", "effort", "surface", "prompt"):
        v = getattr(body, k)
        if v:
            params[k] = v
    try:
        receipt = await _rpc("agent.launch", params,  # naming-ignore: tên method/key RPC của orca
                             envelope={"orchestrationRequestId": str(uuid.uuid4())})
    except (OrcaRpcError, RuntimeError) as exc:
        raise HTTPException(502, f"orca server không với tới: {exc}") from exc
    return receipt if isinstance(receipt, dict) else {"ok": True}


@router.get("/orca-settings")
async def get_settings(request: Request) -> dict:
    _require_role(request, "chat.read")
    try:
        result = await _rpc("settings.get", {})
    except (OrcaRpcError, RuntimeError) as exc:
        raise HTTPException(502, f"orca server không với tới: {exc}") from exc
    all_settings = result.get("settings", {}) if isinstance(result, dict) else {}
    return {"settings": {k: all_settings.get(k) for k in WHITELIST if k in all_settings},
            "schema": WHITELIST, "knownAgents": sorted(KNOWN_AGENTS)}  # naming-ignore: tên method/key RPC của orca


class PatchIn(BaseModel):
    patch: dict[str, Any]


@router.patch("/orca-settings")
async def patch_settings(body: PatchIn, request: Request) -> dict:
    _require_role(request, "chat.send")
    unknown = [k for k in body.patch if k not in WHITELIST]
    if unknown:
        raise HTTPException(400, f"key ngoài whitelist: {unknown}")
    try:
        result = await _rpc("settings.update", body.patch)
    except (OrcaRpcError, RuntimeError) as exc:
        raise HTTPException(502, f"orca server không với tới: {exc}") from exc
    updated = result.get("settings", {}) if isinstance(result, dict) else {}
    return {"updated": {k: updated.get(k) for k in body.patch}}
