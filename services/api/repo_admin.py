"""Admin API: quản lý repo + binding bot (Phase 3 Lô 2).

rbac: ``repos.manage`` (chỉ admin). MỌI mutation ghi admin_audit.
``bot`` = tên bot orca đã đăng ký (string, không FK — bot sống ở orca).
"""
from __future__ import annotations

import json
import uuid

import psycopg
from fastapi import APIRouter, HTTPException, Request
from fastapi.concurrency import run_in_threadpool

from services.api.auth.routes import _require_role
from services.api.config import get_db_url

router = APIRouter(prefix="/repos", tags=["repos"])


def _audit(conn, actor: str, action: str, detail: dict) -> None:
    with conn.cursor() as cur:
        cur.execute(
            "INSERT INTO admin_audit (actor, action, detail) VALUES (%s, %s, %s)",
            (actor, action, json.dumps(detail, ensure_ascii=False)),
        )


@router.get("")
async def list_repos(request: Request) -> dict:
    _require_role(request, "repos.manage")

    def _rows() -> list[dict]:
        with psycopg.connect(get_db_url()) as conn, conn.cursor() as cur:
            cur.execute("SELECT id, name, url, team_id, bot, created_at FROM repos ORDER BY created_at")
            return [
                {"id": r[0], "name": r[1], "url": r[2], "team_id": r[3], "bot": r[4],
                 "created_at": r[5].isoformat() if hasattr(r[5], "isoformat") else str(r[5])}
                for r in cur.fetchall()
            ]

    return {"repos": await run_in_threadpool(_rows)}


@router.post("")
async def create_repo(request: Request) -> dict:
    claims = _require_role(request, "repos.manage")
    body = await request.json()
    name = str(body.get("name", "")).strip()
    url = str(body.get("url", "")).strip()
    team_id = str(body.get("team_id", "")).strip()
    bot = str(body.get("bot", "")).strip()
    if not name:
        raise HTTPException(400, "tên repo bắt buộc")
    repo_id = uuid.uuid4().hex[:12]

    def _insert() -> None:
        with psycopg.connect(get_db_url()) as conn, conn.cursor() as cur:
            cur.execute("INSERT INTO repos (id, name, url, team_id, bot) VALUES (%s, %s, %s, %s, %s)",
                        (repo_id, name, url, team_id, bot))
            _audit(conn, claims["sub"], "repo.create",
                   {"id": repo_id, "name": name, "team_id": team_id, "bot": bot})

    await run_in_threadpool(_insert)
    return {"ok": True, "id": repo_id, "name": name}


@router.patch("/{repo_id}")
async def update_repo(repo_id: str, request: Request) -> dict:
    claims = _require_role(request, "repos.manage")
    body = await request.json()
    sets: list[tuple[str, str]] = []
    for key in ("name", "url", "team_id", "bot"):
        if key in body and str(body[key]).strip():
            sets.append((key, str(body[key]).strip()))
    if not sets:
        raise HTTPException(400, "không có gì để sửa")

    def _update() -> bool:
        with psycopg.connect(get_db_url()) as conn, conn.cursor() as cur:
            for col, val in sets:
                cur.execute(f"UPDATE repos SET {col} = %s WHERE id = %s", (val, repo_id))
            changed = cur.rowcount > 0
            if changed:
                _audit(conn, claims["sub"], "repo.update",
                       {"id": repo_id, **dict(sets)})
            return changed

    if not await run_in_threadpool(_update):
        raise HTTPException(404, "repo không tồn tại")
    return {"ok": True, "id": repo_id}


@router.delete("/{repo_id}")
async def delete_repo(repo_id: str, request: Request) -> dict:
    claims = _require_role(request, "repos.manage")

    def _delete() -> bool:
        with psycopg.connect(get_db_url()) as conn, conn.cursor() as cur:
            cur.execute("DELETE FROM repos WHERE id = %s", (repo_id,))
            changed = cur.rowcount > 0
            if changed:
                _audit(conn, claims["sub"], "repo.delete", {"id": repo_id})
            return changed

    if not await run_in_threadpool(_delete):
        raise HTTPException(404, "repo không tồn tại")
    return {"ok": True, "id": repo_id}
