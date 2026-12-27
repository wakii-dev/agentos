"""Chat thật với worker orca qua portal (Phase 2B — B: làm luôn).

Đường: SessionPanel → api → RPC ``agent.send`` (params flat {id, text}) tới  # naming-ignore: tên method/key RPC của orca
session của worker (id = orcaSessionId từ agent.list). Lịch sử orca không đọc  # naming-ignore: tên method/key RPC của orca
lại được qua RPC → FE giữ transcript trong phiên + poll ``GET /chat/{id}``
(state + lastAssistantMessage) để bóc phản hồi mới. Worker `done` nhận tin
sẽ wake; đang `working` → xếp hàng (mặc định orca).
"""
from __future__ import annotations

import uuid
from typing import Any

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field

from services.api.auth_routes import _require_role
from services.api.company_live import _entry, track_chat
from services.api.orca_rpc import OrcaRpcError, get_client

router = APIRouter(prefix="/chat")


async def _rpc(method: str, params: dict[str, Any]) -> Any:
    """1 cửa RPC — test monkeypatch hàm này."""
    envelope = None
    if method == "agent.send":  # naming-ignore: tên method/key RPC của orca
        # mutation orca yêu cầu khoá idempotency — không có runtime REFUSE gửi
        envelope = {"orchestrationRequestId": str(uuid.uuid4())}
    return await get_client().call(method, params, envelope_extra=envelope)


class ChatIn(BaseModel):
    text: str = Field(min_length=1, max_length=8000)


async def _find_agent(session_id: str) -> dict | None:  # naming-ignore: tên method/key RPC của orca
    try:
        result = await _rpc("agent.list", {})  # naming-ignore: tên method/key RPC của orca
    except (OrcaRpcError, RuntimeError):
        return None
    for a in result.get("agents") or []:  # naming-ignore: tên method/key RPC của orca
        # (P0-DUALDB) match theo orcaSessionId HOẶC workspace name — sau restart
        # Orca UUID đổi, FE giữ tên workspace (vd "AgentOS")
        if a.get("orcaSessionId") == session_id or a.get("workspace") == session_id:
            return a
    return None


@router.post("/{session_id}")
async def send_chat(session_id: str, body: ChatIn, request: Request) -> dict:
    _require_role(request, "chat.send")
    agent = await _find_agent(session_id)  # naming-ignore: tên method/key RPC của orca
    if agent is not None and agent.get("kind") == "terminal":  # naming-ignore: tên method/key RPC của orca
        # orca REFUSE agent.send tới terminal theo ID — portal chỉ chat được agent chat-kind (naming-ignore: tên method/key RPC của orca)
        raise HTTPException(
            400,
            "Đây là worker TERMINAL — orca chưa cho gửi tin theo ID. "
            "Chat portal hiện chỉ mở cho worker loại chat.",
        )
    try:
        receipt = await _rpc("agent.send", {"id": session_id, "text": body.text})  # naming-ignore: tên method/key RPC của orca
    except (OrcaRpcError, RuntimeError) as exc:
        raise HTTPException(502, f"orca server không với tới: {exc}") from exc
    track_chat(session_id, "chats")
    return receipt if isinstance(receipt, dict) else {"ok": True}


@router.get("/{session_id}")
async def get_chat(session_id: str, request: Request) -> dict:
    _require_role(request, "chat.read")
    try:
        result = await _rpc("agent.list", {})  # naming-ignore: tên method/key RPC của orca
    except (OrcaRpcError, RuntimeError) as exc:
        raise HTTPException(502, f"orca server không với tới: {exc}") from exc
    agents = result.get("agents") if isinstance(result, dict) else []  # naming-ignore: tên method/key RPC của orca
    for a in agents or []:  # naming-ignore: tên method/key RPC của orca
        if a.get("orcaSessionId") == session_id or a.get("workspace") == session_id:
            msg = a.get("lastAssistantMessage")
            e = _entry(session_id)
            if msg and msg != e["last_reply"]:
                e["last_reply"] = msg
                track_chat(session_id, "replies")
            return {
                "id": session_id,
                "kind": a.get("kind"),
                "state": a.get("state"),
                "title": a.get("title"),
                "lastAssistantMessage": msg,
                "updatedAt": a.get("updatedAt"),
            }
    raise HTTPException(404, "không có session này trên orca server")
