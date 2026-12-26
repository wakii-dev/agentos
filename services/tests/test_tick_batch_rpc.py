"""tk_508ff2bdc8 — batch RPC tick: early-exit + cache + interval env."""

from __future__ import annotations

import asyncio

import pytest

from services.api import harness_watch as hw
from services.api import tick_cache
from services.api.config_tunables import tick_interval_s


def test_tick_skip_rpc_khi_khong_ticket_running(monkeypatch) -> None:
    """0 ticket running → advance_tick_once không gọi RPC (early-exit PG rẻ)."""
    calls = {"n": 0}

    async def fake_fetch(run_id):
        calls["n"] += 1
        return []

    monkeypatch.setattr(tick_cache, "_fetch_run_tasks", fake_fetch)
    monkeypatch.setattr(hw, "_rows", lambda *a, **k: [])
    asyncio.run(hw.advance_tick_once())
    assert calls["n"] == 0


def test_fetch_run_tasks_cached_ttl_30s(monkeypatch) -> None:
    """2 gọi trong TTL → 1 RPC; hết TTL → RPC lại."""
    calls = {"n": 0}

    async def fake_fetch(run_id):
        calls["n"] += 1
        return [{"id": "t1"}]

    monkeypatch.setattr(tick_cache, "_fetch_run_tasks", fake_fetch)
    tick_cache._run_tasks_cache.clear()
    r1 = asyncio.run(tick_cache.fetch_run_tasks_cached("run_x"))
    r2 = asyncio.run(tick_cache.fetch_run_tasks_cached("run_x"))
    assert calls["n"] == 1 and r1 == r2 == [{"id": "t1"}]
    # giả lập hết TTL
    ts, _ = tick_cache._run_tasks_cache["run_x"]
    tick_cache._run_tasks_cache["run_x"] = (ts - 31.0, _)
    asyncio.run(tick_cache.fetch_run_tasks_cached("run_x"))
    assert calls["n"] == 2
    tick_cache._run_tasks_cache.clear()


def test_tick_interval_env_default_30(monkeypatch) -> None:
    monkeypatch.delenv("AGENTOS_TICK_INTERVAL_S", raising=False)
    assert tick_interval_s() == 30.0
    monkeypatch.setenv("AGENTOS_TICK_INTERVAL_S", "45")
    assert tick_interval_s() == 45.0
