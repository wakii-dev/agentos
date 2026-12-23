"""PORTAL IDENTITY — terminal điều phối của portal trong runtime orca.

Tách khỏi bot_detail cho đúng 500-LOC guardrail. Cache handle + tái dùng
terminal "AgentOS Portal" còn sống; RPC terminal.create không gắn pane →
fallback tạo qua CLI orca (terminal LIVE gắn app thật)."""

from __future__ import annotations

import asyncio
import subprocess
from pathlib import Path

from services.api.orca_rpc import OrcaRpcError, get_client

_PORTAL_HANDLE: str | None = None


async def _portal_identity() -> str:  # monkeypatch seam cho test
    global _PORTAL_HANDLE
    client = get_client()
    if _PORTAL_HANDLE:
        try:
            r = await client.call(
                "terminal.resolveIdentity", {"terminal": _PORTAL_HANDLE}, timeout_s=6
            )
            if (r.get("identity") or {}).get("live"):
                return _PORTAL_HANDLE
        except (OrcaRpcError, asyncio.TimeoutError):
            pass
    # tái dùng terminal "AgentOS Portal" còn sống — restart api không tạo thêm
    try:
        tl = await client.call("terminal.list", {}, timeout_s=6)
        for t in tl.get("terminals", []):
            if t.get("title") == "AgentOS Portal" and t.get("handle"):
                h = t["handle"]
                r = await client.call("terminal.resolveIdentity", {"terminal": h}, timeout_s=6)
                if (r.get("identity") or {}).get("live"):
                    _PORTAL_HANDLE = h
                    return _PORTAL_HANDLE
    except (OrcaRpcError, asyncio.TimeoutError):
        pass
    # RPC terminal.create không gắn pane (runtime từ chối "no stable pane
    # identity") — tạo qua CLI orca để có terminal LIVE gắn app thật
    try:
        subprocess.run(
            ["orca", "terminal", "create", "--title", "AgentOS Portal",
             "--worktree", str(Path.home() / "orca" / "agentos")],
            timeout=15, check=True, capture_output=True,
        )
        tl = await client.call("terminal.list", {}, timeout_s=6)
        for t in tl.get("terminals", []):
            if t.get("title") == "AgentOS Portal" and t.get("handle"):
                h = t["handle"]
                r = await client.call("terminal.resolveIdentity", {"terminal": h}, timeout_s=6)
                if (r.get("identity") or {}).get("live"):
                    _PORTAL_HANDLE = h
                    return _PORTAL_HANDLE
    except (subprocess.SubprocessError, OrcaRpcError, asyncio.TimeoutError):
        pass
    r = await client.call("terminal.create", {"title": "AgentOS Portal"}, timeout_s=8)
    _PORTAL_HANDLE = (r.get("terminal") or {}).get("handle")
    if not _PORTAL_HANDLE:
        raise OrcaRpcError("terminal.create không trả handle")
    return _PORTAL_HANDLE
