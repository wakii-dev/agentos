"""Admin API: quản lý team (Phase 3 slice team settings).

Mọi route guard qua ``_require_role("teams.manage")`` — chỉ admin (rbac.py).
MỌI mutation ghi ``admin_audit`` (actor = email admin) — audit mandatory.
Team id sinh UUID4; project là TEXT key (vd "wakii") đồng bộ với map FE.
"""
from __future__ import annotations

import json
import uuid

import psycopg
from fastapi import APIRouter, HTTPException, Request
from fastapi.concurrency import run_in_threadpool

from services.api.auth.routes import _require_role
from services.api.config import get_db_url

router = APIRouter(prefix="/teams", tags=["teams"])


def _audit(conn, actor: str, action: str, detail: dict) -> None:
    with conn.cursor() as cur:
        cur.execute(
            "INSERT INTO admin_audit (actor, action, detail) VALUES (%s, %s, %s)",
            (actor, action, json.dumps(detail, ensure_ascii=False)),
        )


@router.get("")
async def list_teams(request: Request) -> dict:
    _require_role(request, "teams.manage")

    def _rows() -> list[dict]:
        with psycopg.connect(get_db_url()) as conn, conn.cursor() as cur:
            cur.execute("SELECT id, name, project, created_at FROM teams ORDER BY created_at")
            return [
                {"id": r[0], "name": r[1], "project": r[2],
                 "created_at": r[3].isoformat() if hasattr(r[3], "isoformat") else str(r[3])}
                for r in cur.fetchall()
            ]

    return {"teams": await run_in_threadpool(_rows)}


@router.post("")
async def create_team(request: Request) -> dict:
    claims = _require_role(request, "teams.manage")
    body = await request.json()
    name = str(body.get("name", "")).strip()
    project = str(body.get("project", "")).strip().lower()
    if not name:
        raise HTTPException(400, "tên team bắt buộc")

    team_id = uuid.uuid4().hex[:12]

    def _insert() -> None:
        with psycopg.connect(get_db_url()) as conn, conn.cursor() as cur:
            cur.execute("INSERT INTO teams (id, name, project) VALUES (%s, %s, %s)",
                        (team_id, name, project))
            _audit(conn, claims["sub"], "team.create",
                   {"id": team_id, "name": name, "project": project})

    await run_in_threadpool(_insert)
    return {"ok": True, "id": team_id, "name": name, "project": project}


@router.patch("/{team_id}")
async def update_team(team_id: str, request: Request) -> dict:
    claims = _require_role(request, "teams.manage")
    body = await request.json()
    name = str(body.get("name", "")).strip()
    project = str(body.get("project", "")).strip().lower()
    if not name and not project:
        raise HTTPException(400, "cần ít nhất name hoặc project")

    def _update() -> bool:
        with psycopg.connect(get_db_url()) as conn, conn.cursor() as cur:
            if name:
                cur.execute("UPDATE teams SET name = %s WHERE id = %s", (name, team_id))
            if project:
                cur.execute("UPDATE teams SET project = %s WHERE id = %s", (project, team_id))
            changed = cur.rowcount > 0
            if changed:
                _audit(conn, claims["sub"], "team.update",
                       {"id": team_id, "name": name or None, "project": project or None})
            return changed

    if not await run_in_threadpool(_update):
        raise HTTPException(404, "team không tồn tại")
    return {"ok": True, "id": team_id}


@router.delete("/{team_id}")
async def delete_team(team_id: str, request: Request) -> dict:
    claims = _require_role(request, "teams.manage")

    def _delete() -> bool:
        with psycopg.connect(get_db_url()) as conn, conn.cursor() as cur:
            cur.execute("DELETE FROM teams WHERE id = %s", (team_id,))
            changed = cur.rowcount > 0
            if changed:
                _audit(conn, claims["sub"], "team.delete", {"id": team_id})
            return changed

    if not await run_in_threadpool(_delete):
        raise HTTPException(404, "team không tồn tại")
    return {"ok": True, "id": team_id}
