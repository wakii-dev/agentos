"""TEAM CHAT ROOMS — chat vào portal (B chốt phương án A 2026-12-23).

Plugin team-chat của app Orca 2.4.0 đã bị bỏ khỏi bundle → icon/panel biến
mất. Portal là nơi điều hành duy nhất → chat đọc/ghi tại đây. Đọc team-chat.db
(SQLite runtime của Wakii — guardrail-ignore); GHI luôn qua CLI `team-chat`
(giữ fence + resolve room đúng).

Routes (prefix /team-chat):
- GET  ""            — danh sách room + tin gần nhất
- GET  "/{id}/messages?limit=80" — tin trong room (cũ → mới)
- POST "/{id}/messages" {text} — gửi qua CLI team-chat send --channel
"""
from __future__ import annotations

import asyncio
import json
import subprocess
from pathlib import Path
from typing import Any

from fastapi import APIRouter, HTTPException, Request

from services.api.auth_routes import _require_role
from services.api.bot_detail import OrcaRpcError, _mutate, _ro_rows

router = APIRouter(prefix="/team-chat", tags=["chat-rooms"])

CHAT_DB_CANDIDATES = (
    Path.home() / "Library" / "Application Support" / "wakii" / "team-chat" / "team-chat.db",
    Path.home() / "Library" / "Application Support" / "Orca" / "team-chat" / "team-chat.db",
)


def _chat_db() -> Path | None:
    for p in CHAT_DB_CANDIDATES:
        if p.exists():
            return p
    return None


@router.get("")
async def list_rooms(request: Request) -> dict[str, Any]:
    _require_role(request, "map.read")
    db = _chat_db()
    if not db:
        return {"rooms": []}
    rooms = _ro_rows(db, "SELECT id, worktree, status, feature, repo FROM rooms "
                   "WHERE status='open' ORDER BY created_at DESC LIMIT 100")
    last: dict[str, dict[str, Any]] = {}
    rows = _ro_rows(db, "SELECT room, sender, payload, max(ts) AS ts FROM messages "
                   "GROUP BY room")
    for m in rows:
        try:
            text = json.loads(m["payload"]).get("text") or ""
        except (json.JSONDecodeError, TypeError):
            text = ""
        last[m["room"]] = {"sender": m["sender"], "text": text[:140], "ts": m["ts"]}
    out = []
    for r in rooms:
        tail = last.get(r["id"], {})
        out.append({
            "id": r["id"], "worktree": r["worktree"], "status": r["status"],
            "feature": r["feature"], "repo": r["repo"],
            "lastText": tail.get("text"), "lastSender": tail.get("sender"),
            "lastTs": tail.get("ts"),
        })
    return {"rooms": out}


@router.get("/{room_id}/messages")
async def room_messages(room_id: str, request: Request, limit: int = 80) -> dict[str, Any]:
    _require_role(request, "map.read")
    db = _chat_db()
    if not db:
        return {"messages": []}
    rows = _ro_rows(db, "SELECT sender, role, kind, payload, ts FROM messages "
                   "WHERE room=? ORDER BY ts DESC LIMIT ?", (room_id, max(1, min(limit, 300))))
    out = []
    for m in reversed(rows):
        try:
            text = json.loads(m["payload"]).get("text") or ""
        except (json.JSONDecodeError, TypeError):
            text = ""
        out.append({"sender": m["sender"], "role": m["role"], "kind": m["kind"],
                    "text": text, "ts": m["ts"]})
    return {"room": room_id, "messages": out}


@router.post("/{room_id}/messages")
async def send_message(room_id: str, request: Request) -> dict[str, Any]:
    claims = _require_role(request, "tasks.dispatch")
    body = await request.json()
    text = str(body.get("text") or "").strip()
    if not text:
        raise HTTPException(422, "text bắt buộc")
    if len(text) > 4000:
        raise HTTPException(422, "text quá dài (max 4000)")
    if "/" in room_id or room_id.startswith("."):
        raise HTTPException(422, "room id không hợp lệ")
    try:
        subprocess.run(
            ["team-chat", "send", f"[portal] {claims['sub']}: {text}",
             "--channel", room_id, "--from", "portal", "--role", "owner"],
            timeout=15, check=True, capture_output=True,
        )
    except subprocess.CalledProcessError as exc:
        raise HTTPException(502, f"team-chat CLI lỗi: {exc.stderr[:200] if exc.stderr else exc}") from exc
    except subprocess.SubprocessError as exc:
        raise HTTPException(502, f"team-chat CLI không chạy được: {exc}") from exc
    # Room epic có bot gắn → wake bot đọc tin (bot done/idle không tự biết).
    wake = None
    if room_id.startswith("epic-tk_"):
        from services.api.orgs import _rows

        tid = room_id.removeprefix("epic-")
        trows = _rows("SELECT bot_id, status FROM tickets WHERE id=%s", (tid,))
        bot_id = (trows[0]["bot_id"] if trows else "") or ""
        if bot_id and trows[0].get("status") == "running":
            try:
                await _mutate("agent.send", {"id": bot_id, "text": (  # naming-ignore: tên method/key RPC của orca
                    f"[PORTAL] {claims['sub']} trả lời room #{room_id}: {text[:300]}"
                )})
                wake = bot_id
            except (OrcaRpcError, asyncio.TimeoutError):
                pass  # wake fail không cản gửi tin — watchdog INV báo bot kẹt
    return {"room": room_id, "sent": True, "wakeBotId": wake}
