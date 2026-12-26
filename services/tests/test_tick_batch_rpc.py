"""tk_508ff2bdc8 — batch RPC tick: early-exit + cache + interval env."""

from __future__ import annotations

import asyncio

import pytest

from services.api import harness_watch as hw


def test_tick_skip_rpc_khi_khong_ticket_running(monkeypatch) -> None:
    """0 ticket running → advance_tick_once không gọi RPC (early-exit PG rẻ)."""
    calls = {"n": 0}

    async def fake_fetch(run_id):
        calls["n"] += 1
        return []

    monkeypatch.setattr(hw, "_fetch_run_tasks", fake_fetch)
    monkeypatch.setattr(hw, "_rows", lambda *a, **k: [])
    asyncio.run(hw.advance_tick_once())
    assert calls["n"] == 0


def test_fetch_run_tasks_cached_ttl_30s(monkeypatch) -> None:
    """2 gọi trong TTL → 1 RPC; hết TTL → RPC lại."""
    calls = {"n": 0}

    async def fake_fetch(run_id):
        calls["n"] += 1
        return [{"id": "t1"}]

    monkeypatch.setattr(hw, "_fetch_run_tasks", fake_fetch)
    hw._run_tasks_cache.clear()
    r1 = asyncio.run(hw._fetch_run_tasks_cached("run_x"))
    r2 = asyncio.run(hw._fetch_run_tasks_cached("run_x"))
    assert calls["n"] == 1 and r1 == r2 == [{"id": "t1"}]
    # giả lập hết TTL
    ts, _ = hw._run_tasks_cache["run_x"]
    hw._run_tasks_cache["run_x"] = (ts - 31.0, _)
    asyncio.run(hw._fetch_run_tasks_cached("run_x"))
    assert calls["n"] == 2
    hw._run_tasks_cache.clear()


def test_tick_interval_env_default_30(monkeypatch, monkeypatch_del=None) -> None:
    monkeypatch.delenv("AGENTOS_TICK_INTERVAL_S", raising=False)
    assert hw._tick_interval_s() == 30.0
    monkeypatch.setenv("AGENTOS_TICK_INTERVAL_S", "45")
    assert hw._tick_interval_s() == 45.0
