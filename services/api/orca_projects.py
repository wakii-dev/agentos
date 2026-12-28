"""Orca hosts/projects qua RPC — nguồn cho org gắn repo checkout đúng host.

repo.list của orca = các checkout git cục bộ (uuid + path + remote). repos
registry của portal map sang đây qua `orca_repo_id` để worktree.create /
dispatch rơi đúng checkout trên đúng máy."""

from __future__ import annotations

import asyncio
from typing import Any

from fastapi import APIRouter, HTTPException, Request

from services.api.auth_routes import _require_role
from services.api.bot_detail import OrcaRpcError, get_client

router = APIRouter(prefix="/orca")


@router.get("/repos")
async def list_orca_repos(request: Request) -> dict[str, Any]:
    """Checkout git orca biết (repo.list trên local và mọi paired host) — chọn khi gắn repo vào org."""
    _require_role(request, "map.read")
    client = get_client()
    repos_map: dict[str, dict[str, Any]] = {}

    # 1. Local orca daemon call
    try:
        res = await client.call("repo.list", {}, timeout_s=6)
        for r in res.get("repos", []):
            gi = r.get("gitRemoteIdentity") or {}
            rid = r.get("id")
            if rid:
                repos_map[rid] = {
                    "orcaRepoId": rid,
                    "name": r.get("displayName") or "",
                    "path": r.get("path") or "",
                    "url": gi.get("remoteUrl") or "",
                }
    except (OrcaRpcError, asyncio.TimeoutError):
        pass

    # 2. Paired remote environments via CLI subprocess
    from services.api.bot_detail import _portal_identity
    import subprocess
    import json
    import os

    try:
        # Run node cli to list environments
        cli_bin = os.path.join(os.getcwd(), ".orca", "orca-server-1.4.324-linux-x64", "orcad", "out", "cli", "index.js")
        node_bin = os.path.join(os.getcwd(), ".orca", "orca-server-1.4.324-linux-x64", "runtimes", "node-a7ec1b37e6ff9d187e4198c5b6df9a4eb1c74dd31804fb3bac55cc4ceca1ac01", "bin", "node")
        data_dir = os.path.join(os.getcwd(), ".orca", "data")
        if os.path.exists(cli_bin) and os.path.exists(node_bin):
            proc = subprocess.run(
                [node_bin, cli_bin, "environment", "list", "--json"],
                env={**os.environ, "ORCA_USER_DATA_PATH": data_dir},
                capture_output=True,
                text=True,
                timeout=5,
            )
            if proc.returncode == 0:
                env_data = json.loads(proc.stdout.strip() or "{}")
                envs = ((env_data.get("result") or {}).get("environments")) or env_data.get("environments") or []
                for env in envs:
                    env_name = env.get("name")
                    if not env_name:
                        continue
                    try:
                        rp_proc = subprocess.run(
                            [node_bin, cli_bin, "repo", "list", "--environment", env_name, "--json"],
                            env={**os.environ, "ORCA_USER_DATA_PATH": data_dir},
                            capture_output=True,
                            text=True,
                            timeout=6,
                        )
                        if rp_proc.returncode == 0:
                            rp_data = json.loads(rp_proc.stdout.strip() or "{}")
                            r_list = ((rp_data.get("result") or {}).get("repos")) or rp_data.get("repos") or []
                            for r in r_list:
                                gi = r.get("gitRemoteIdentity") or {}
                                rid = r.get("id")
                                base_name = r.get("displayName") or (r.get("path") or "").split("/")[-1] or ""
                                prefixed_name = f"{env_name} · {base_name}"
                                if rid:
                                    repos_map[f"{env_name}:{rid}"] = {
                                        "orcaRepoId": rid,
                                        "name": prefixed_name,
                                        "path": r.get("path") or "",
                                        "url": gi.get("remoteUrl") or "",
                                        "environment": env_name,
                                    }
                    except Exception:
                        pass
    except Exception:
        pass

    return {"repos": list(repos_map.values())}
