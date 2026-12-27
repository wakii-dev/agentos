"""TEAM CHAT ROOMS — chat vào portal (B chốt phương án A 2026-12-23).

Plugin team-chat của app Orca 2.4.0 đã bị bỏ khỏi bundle → icon/panel biến
mất. Portal là nơi điều hành duy nhất → chat đọc/ghi tại đây. Đọc team-chat.db
(SQLite runtime của Wakii — guardrail-ignore); GHI luôn qua CLI `team-chat`
(giữ fence + resolve room đúng).

Routes (prefix /team-chat):
- GET  ""            — danh sách room + tin gần nhất
- GET  "/{id}/messages?limit=80" — tin trong room (cũ → mới)
- POST "/{id}/messages" {text} — gửi qua CLI team-chat send --channel
- PATCH "/{id}/captain" {sessionId} — gắn captain room (wake theo room)
"""
from __future__ import annotations

import asyncio
import json
import subprocess
from pathlib import Path
from typing import Any

from fastapi import APIRouter, HTTPException, Request

from services.api.auth_routes import _require_role
from services.api.bot_detail import OrcaRpcError, _mutate, _ro_rows, _sql_write, get_client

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
    try:
        rooms = _ro_rows(db, "SELECT id, worktree, status, feature, repo, captain_session_id FROM rooms "
                   "WHERE status='open' ORDER BY created_at DESC LIMIT 100")
    except Exception:
        # db cũ chưa qua migration v24 — tự bổ sung cột (idempotent như harness_watch)
        import sqlite3 as _sq  # guardrail-ignore: db runtime của orca/Wakii

        con = _sq.connect(db)
        try:
            con.execute("ALTER TABLE rooms ADD COLUMN captain_session_id TEXT")
            con.commit()
            rooms = _ro_rows(db, "SELECT id, worktree, status, feature, repo, captain_session_id FROM rooms "
                       "WHERE status='open' ORDER BY created_at DESC LIMIT 100")
        finally:
            con.close()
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
            "captainSessionId": r["captain_session_id"],
            "lastText": tail.get("text"), "lastSender": tail.get("sender"),
            "lastTs": tail.get("ts"),
        })
    return {"rooms": out}


@router.get("/{room_id}/gates")
async def room_gates(room_id: str, request: Request) -> dict[str, Any]:
    """(SỰ CỐ 27/12) plan gates PENDING của room — từ team-chat.db (không phải
    orchestration decision_gates) để card [PLAN] (gate pg-*) trên message item
    hiện đúng. Chỉ id + status pending."""
    _require_role(request, "map.read")
    db = _chat_db()
    if not db:
        return {"gates": []}
    rows = _ro_rows(db, "SELECT id FROM gates WHERE room=? AND status='pending' "
                   "ORDER BY created_at DESC LIMIT 20", (room_id,))
    return {"room": room_id, "gates": [{"gateId": r["id"]} for r in rows]}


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


@router.patch("/{room_id}/captain")
async def set_room_captain(room_id: str, request: Request) -> dict[str, Any]:
    """Gắn captain (bot session) cho room — wake theo room thay vì theo ticket."""
    claims = _require_role(request, "tasks.dispatch")
    body = await request.json()
    session_id = str(body.get("sessionId") or "").strip()
    if not session_id:
        raise HTTPException(422, "sessionId bắt buộc")
    db = _chat_db()
    if not db:
        raise HTTPException(503, "team-chat.db không có")
    if not _ro_rows(db, "SELECT id FROM rooms WHERE id=? AND status='open'", (room_id,)):
        raise HTTPException(404, "room không tồn tại hoặc đã đóng")
    # sessionId phải là bot session sống trong runtime — không gán session lạ
    try:
        res = await get_client().call("agent.list", {}, timeout_s=8)  # naming-ignore: tên method/key RPC của orca
    except (OrcaRpcError, asyncio.TimeoutError) as exc:
        raise HTTPException(502, f"orca không với tới: {exc}") from exc
    ids = {a.get("orcaSessionId") for a in res.get("agents", [])}  # naming-ignore: tên method/key RPC của orca
    if session_id not in ids:
        raise HTTPException(422, "sessionId không có trong runtime orca")
    _sql_write(db, "UPDATE rooms SET captain_session_id=? WHERE id=? AND status='open'",
               (session_id, room_id))
    from services.api.harness_watch import record_gate_decision

    record_gate_decision(f"captain/{room_id}", "", claims["sub"], "set-captain", session_id)
    return {"room": room_id, "captainSessionId": session_id, "decidedBy": claims["sub"]}


async def _wake_room(db_path: Path | None, room_id: str, text: str) -> str | None:
    """Wake bot đọc tin room: captain_session_id của room ưu tiên, không có →
    bot gắn ticket epic (luồng cũ). Trả session id đã wake, None nếu không wake."""
    session = ""
    rows = _ro_rows(db_path, "SELECT captain_session_id FROM rooms WHERE id=?", (room_id,))
    session = (rows[0].get("captain_session_id") if rows else "") or ""
    if not session and room_id.startswith("epic-tk_"):
        from services.api.orgs import _rows

        tid = room_id.removeprefix("epic-")
        trows = _rows("SELECT bot_id, status FROM tickets WHERE id=%s", (tid,))
        if trows and trows[0].get("status") == "running":
            session = trows[0].get("bot_id") or ""
    if not session:
        return None
    try:
        await _mutate("agent.send", {"id": session, "text": text})  # naming-ignore: tên method/key RPC của orca
    except (OrcaRpcError, asyncio.TimeoutError):
        return None  # wake fail không cản gửi tin — watchdog INV báo bot kẹt
    return session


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
    # Room có captain (hoặc fallback bot ticket epic) → wake bot đọc tin
    # (bot done/idle không tự biết).
    wake = await _wake_room(
        _chat_db(), room_id,
        f"[PORTAL] {claims['sub']} trả lời room #{room_id}: {text[:300]}",
    )
    return {"room": room_id, "sent": True, "wakeBotId": wake}
