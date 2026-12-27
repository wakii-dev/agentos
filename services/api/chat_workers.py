"""CHAT-WORKERS — presence seats cho portal (Epic C data feed, tk_9b24ee448f/V4).

ĐỌC-ONLY team-chat.db canonical (đọc db runtime của orca/Wakii, cùng carve-out
harness_watch): nguồn "panes" = bảng workers (registration của kit) — live =
ended_at IS NULL; portal API KHÔNG gọi orca runtime (terminal list) nên pane
chết phản ánh chậm 1 nhịp — giới hạn đã ghi rõ ở FE. Room identity = rooms.id
đọc trực tiếp từ db (KHÔNG derive slug — chống drift 2 room/1 worktree,
ràng buộc integrate 24/12). Module chỉ GET — mọi mutation room/worker vẫn qua
bin fence kit (ràng buộc 4).

Seat status: live (ended_at NULL) / stall (live nhưng room không activity quá
ngưỡng get_chat_stall_minutes) / ended. Lọc room theo org_repos (phạm vi B)."""

from __future__ import annotations

import sqlite3  # guardrail-ignore: db runtime của orca/Wakii
import time
from pathlib import Path
from typing import Any

from fastapi import APIRouter, HTTPException, Request

from services.api.auth_routes import _require_role
from services.api.bot_detail import _WAKII_DIRS, _assert_db_user_version, _orchestration_db

from services.api.config import get_chat_stall_minutes
from services.api.orgs import _rows, org_role

_SEATS_CACHE: dict[str, tuple[float, dict[str, Any]]] = {}

router = APIRouter(prefix="/orgs/{org_id}/chat", tags=["chat"])


def _team_chat_db() -> Path | None:
    for d in _WAKII_DIRS:
        p = d / "team-chat" / "team-chat.db"
        if p.exists():
            return p
    return None


def _org_repos(org_id: str) -> set[str]:
    return {
        r["repo"]
        for r in _rows(
            "SELECT r.name AS repo FROM org_repos g JOIN repos r ON r.id = g.repo_id "
            "WHERE g.org_id=%s",
            (org_id,),
        )
    }


def _seats_from_db(db: Path | None, repos: set[str], stall_minutes: int) -> list[dict[str, Any]]:
    """Seats + room activity từ team-chat.db — thuần SELECT. db thiếu → [] ."""
    if db is None or not repos:
        return []
    _assert_db_user_version(db)
    try:
        con = sqlite3.connect(f"file:{db}?mode=ro", uri=True, timeout=2.0)  # guardrail-ignore: db runtime của orca/Wakii
        con.row_factory = sqlite3.Row  # guardrail-ignore: db runtime của orca/Wakii
        try:
            rooms = {
                r["id"]: r
                for r in con.execute(
                    "SELECT id, status, worktree, feature, repo FROM rooms").fetchall()
            }
            last_act = {
                r["room"]: r["ts"]
                for r in con.execute(
                    "SELECT room, MAX(ts) AS ts FROM messages GROUP BY room").fetchall()
            }
            workers = con.execute(
                "SELECT pane, name, room, worktree, task, hired_at, ended_at "
                "FROM workers ORDER BY hired_at").fetchall()
        finally:
            con.close()
    except sqlite3.Error:  # guardrail-ignore: db runtime của orca/Wakii
        return []
    stall_ms = stall_minutes * 60_000
    now = int(time.time() * 1000)
    out: list[dict[str, Any]] = []
    for w in workers:
        room = rooms.get(w["room"])
        if room is None or (room["repo"] or "") not in repos:
            continue  # room ngoài org — phạm vi B
        status = "ended" if w["ended_at"] else (
            "stall" if now - (last_act.get(w["room"]) or 0) > stall_ms else "live"
        )
        out.append(
            {
                "pane": w["pane"],
                "name": w["name"],
                "room": w["room"],
                "roomStatus": room["status"],
                "worktree": w["worktree"] or room["worktree"] or "",
                "feature": room["feature"] or "",
                "task": w["task"] or "",
                "hiredAt": w["hired_at"],
                "endedAt": w["ended_at"],
                "lastActivityAt": last_act.get(w["room"]),
                "status": status,
            }
        )
    return out


@router.get("/workers")
async def org_chat_workers(org_id: str, request: Request) -> dict[str, Any]:
    """Presence seats của org từ team-chat.db (read-only; nguồn panes =
    registration workers — xem docstring module)."""
    claims = _require_role(request, "map.read")
    if org_role(org_id, claims["sub"], claims["role"] == "admin") == "":
        raise HTTPException(403, "bạn không thuộc organization này")
    # (P0 churn 27/12) TTL cache 5s — SeatsRoster poll 3s không được query
    # sqlite + orchestration mỗi lần (helper churn nguồn load)
    global _SEATS_CACHE
    now = time.monotonic()
    cached = _SEATS_CACHE.get(org_id)
    if cached and now - cached[0] < 5.0:
        return cached[1]
    seats = _seats_from_db(
        _team_chat_db(), _org_repos(org_id), get_chat_stall_minutes()
    )
    # (P0-DUALDB tk_f6c40aaa35) seat status derive từ DAG — dispatch_contexts
    # completed → seat done (hết bug DONE-sai); dispatched quá SLA → stall
    orch = _orchestration_db()
    if orch is not None and seats:
        try:
            from services.api.bot_detail import _ro_rows

            rows = _ro_rows(orch, (
                "SELECT id, status, dispatched_at FROM dispatch_contexts "
                "WHERE status IN ('dispatched','completed') ORDER BY created_at DESC"
            ))
            disp_status = {r["id"]: r["status"] for r in rows}
            for seat in seats:
                d = seat.get("dispatch") or ""
                if d and d in disp_status:
                    st = disp_status[d]
                    seat["status"] = ("working" if st == "dispatched" else "done")
                elif d:
                    seat["status"] = "idle"
        except Exception:  # noqa: BLE001 — orchestration không trả lời → giữ seats gốc
            pass
    result = {"orgId": org_id, "seats": seats}
    _SEATS_CACHE[org_id] = (time.monotonic(), result)
    return result
