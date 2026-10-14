"""In-process signal bus mimicking Temporal signal/wait for approvals.

For production, this is replaced by Temporal's signal mechanism. The contract
(async wait → resume with payload) is preserved.
"""
from __future__ import annotations

import asyncio
from typing import Any


class SignalBus:
    def __init__(self) -> None:
        self._futures: dict[str, asyncio.Future] = {}
        self._lock = asyncio.Lock()

    async def wait(self, key: str) -> Any:
        async with self._lock:
            if key not in self._futures:
                loop = asyncio.get_running_loop()
                self._futures[key] = loop.create_future()
            fut = self._futures[key]
        return await fut

    async def signal(self, key: str, value: Any) -> bool:
        async with self._lock:
            fut = self._futures.get(key)
            if fut is None:
                loop = asyncio.get_running_loop()
                fut = loop.create_future()
                self._futures[key] = fut
            if not fut.done():
                fut.set_result(value)
                return True
            return False

    def has_pending(self, key: str) -> bool:
        fut = self._futures.get(key)
        return fut is not None and not fut.done()


bus = SignalBus()
