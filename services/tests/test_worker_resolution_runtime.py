from __future__ import annotations

import asyncio

import pytest

from services.runtime.worker_resolution_runtime import run_resolution_dispatcher


class _Repository:
    def claim_outbox(self, limit):
        raise RuntimeError("database unavailable")


@pytest.mark.asyncio
async def test_dispatcher_survives_poll_failure_and_is_cancellable(monkeypatch):
    sleeps = 0

    async def stop_after_one_sleep(delay):
        nonlocal sleeps
        sleeps += 1
        raise asyncio.CancelledError

    monkeypatch.setattr("services.runtime.worker_resolution_runtime.asyncio.sleep", stop_after_one_sleep)
    with pytest.raises(asyncio.CancelledError):
        await run_resolution_dispatcher(_Repository(), object(), poll_seconds=0.01)
    assert sleeps == 1
