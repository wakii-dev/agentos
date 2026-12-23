"""Orca hosts/projects qua RPC — nguồn cho org gắn repo checkout đúng host.

repo.list của orca = các checkout git cục bộ (uuid + path + remote). repos
registry của portal map sang đây qua `orca_repo_id` để worktree.create /
dispatch rơi đúng checkout trên đúng máy."""

from __future__ import annotations

import asyncio
from typing import Any

from fastapi import APIRouter, HTTPException, Request

from services.api.auth.routes import _require_role
from services.api.bot_detail import OrcaRpcError, get_client

router = APIRouter(prefix="/orca")


@router.get("/repos")
async def list_orca_repos(request: Request) -> dict[str, Any]:
    """Checkout git orca biết (repo.list) — chọn khi gắn repo vào org."""
    _require_role(request, "map.read")
    client = get_client()
    try:
        res = await client.call("repo.list", {}, timeout_s=8)
    except (OrcaRpcError, asyncio.TimeoutError) as exc:
        raise HTTPException(503, f"orca không với tới: {exc}") from exc
    out = []
    for r in res.get("repos", []):
        gi = r.get("gitRemoteIdentity") or {}
        out.append(
            {
                "orcaRepoId": r.get("id"),
                "name": r.get("displayName") or "",
                "path": r.get("path") or "",
                "url": gi.get("remoteUrl") or "",
            }
        )
    return {"repos": out}
