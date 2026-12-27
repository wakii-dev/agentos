"""(tk_508ff2bdc8) Tick RPC cache — batch RPC cho harness tick loop.

Mỗi tick gọi _fetch_run_tasks spawn helper process orca mới (ps: 19 helpers
23-34% CPU, load 148-155 trên 8 cores). Cache per run TTL 30s: hội tụ không
cần RPC mỗi tick. Adopt-existing lúc intake (harness_expand) vẫn fetch TƯƠI —
không qua cache này."""
from __future__ import annotations

import time
from typing import Any

from services.api.bot_detail import _fetch_run_tasks

_RUN_TASKS_CACHE_TTL_S = 30.0
_run_tasks_cache: dict[str, tuple[float, list[dict[str, Any]]]] = {}


async def fetch_run_tasks_cached(run_id: str) -> list[dict[str, Any]]:

    cached = _run_tasks_cache.get(run_id)
    now = time.monotonic()
    if cached and now - cached[0] < _RUN_TASKS_CACHE_TTL_S:
        return cached[1]
    tasks = await _fetch_run_tasks(run_id)
    _run_tasks_cache[run_id] = (now, tasks)
    return tasks


def clear_run_tasks_cache() -> None:
    _run_tasks_cache.clear()
