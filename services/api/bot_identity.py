"""BOT-IDENTITY — resolve bot theo title/workspace -> orcaSessionId + queue
fallback cho dispatch (owner hotfixes 27/12, tách khỏi bot_detail cho đúng
500-LOC cap). Seam: mọi call RPC đi qua get_client() như bot_detail."""

from __future__ import annotations

import asyncio
from typing import Any

from services.api.orca_rpc import OrcaRpcError, get_client


async def resolve_bot_sessions(id: str) -> list[str]:
    """(SỰ CỐ 27/12) id có thể là TITLE (live payload group theo title, id
    "AgentOS") — resolve về mọi orcaSessionId khớp title/workspace, ưu tiên
    working; id đã là session id -> trả nguyên [id]. Fail-soft: orca lỗi ->
    [id] nguyên trạng."""
    try:
        res = await get_client().call("agent.list", {}, timeout_s=8)  # naming-ignore: method RPC của orca
    except (OrcaRpcError, asyncio.TimeoutError):
        return [id]
    agents = res.get("agents", []) if isinstance(res, dict) else []  # naming-ignore: key payload của orca
    if any(a.get("orcaSessionId") == id for a in agents):  # naming-ignore: key payload của orca
        return [id]  # đã là session id thật
    # title/workspace match -> resolve về session id (workspace "AgentOS" là
    # TÊN, không phải id — trả nguyên chuỗi làm query dispatch_contexts ra rỗng)
    matched = [a for a in agents if str(a.get("title") or "") == id  # naming-ignore: key payload của orca
               or a.get("workspace") == id]
    if not matched:
        return [id]
    matched.sort(key=lambda a: a.get("state") != "working")  # working lên đầu
    sids: list[str] = []
    for a in matched:
        sid = a.get("orcaSessionId")  # naming-ignore: key payload của orca
        if sid and sid not in sids:
            sids.append(sid)
    return sids


async def queue_via_mail(bot_id: str | None, task: dict[str, Any], spec: str) -> bool:
    """(SỰ CỐ 27/12) orchestration.dispatch là LEASE không phải queue — bot bận
    thì từ chối cứng. Fallback mail CÓ queue thật (queued behind current turn)
    kèm brief — bot đọc mail xong turn hiện tại thì nhận việc. True = đã queue.
    Mail fail -> False (task ở lại ready, owner dispatch lại bằng tay)."""
    if not bot_id:
        return False
    try:
        brief = f"[DISPATCH-QUEUED] task {task.get('id') or ''} sẵn sàng — spec: {spec[:200]}"
        await get_client().call(  # naming-ignore: tên method/key RPC của orca
            "agent.send",  # naming-ignore: tên method RPC của orca
            {"id": bot_id, "text": brief}, timeout_s=10)
        return True
    except (OrcaRpcError, asyncio.TimeoutError):
        return False
