"""http_gateway: name resolution runs OFF the event loop, inside the connect budget.

kb-v2-port S4 (handoff ``kb-v2-port-s4-api-504.md``): on kind a dropped DNS packet made
glibc's stub resolver hang ~20 s inside ``ssrf_check_*`` (blocking ``getaddrinfo``).
Because ``fetch`` called it inline, the stall (a) escaped the caller's timeout — a
6 s rerank call took 20 s+ — and (b) would block whatever loop awaits ``fetch``. Each
test is red when ``_resolve_pinned`` is reverted to the inline call.
"""
from __future__ import annotations

import asyncio
import time

import httpx
import pytest

HUNG_S = 2.0
BUDGET_S = 0.2


@pytest.fixture
def hung_resolver(monkeypatch):
    """Both SSRF resolvers block like a resolver whose packets are being dropped."""
    from services.runtime.activities import api_fetch

    def _hang(*_a, **_k):
        time.sleep(HUNG_S)
        return "10.0.0.1"

    monkeypatch.setattr(api_fetch, "ssrf_check_internal_url", _hang)
    monkeypatch.setattr(api_fetch, "ssrf_check_url", _hang)


def _client(connect_s: float) -> httpx.AsyncClient:
    return httpx.AsyncClient(
        transport=httpx.MockTransport(lambda req: httpx.Response(200, json={"ok": True})),
        timeout=httpx.Timeout(5.0, connect=connect_s),
    )


def test_hung_resolution_fails_within_connect_budget_as_connect_timeout(hung_resolver):
    from services.runtime.activities.api_fetch import ApiFetchError
    from services.runtime.tools.http_gateway import HttpFetchPolicy, fetch

    async def _go():
        async with _client(BUDGET_S) as client:
            await fetch(client, "POST", "http://svc.test:8081/rerank", cap=1000,
                        policy=HttpFetchPolicy(trusted_hosts=frozenset({"svc.test"})))

    t0 = time.monotonic()
    with pytest.raises(ApiFetchError) as err:
        asyncio.run(_go())
    assert time.monotonic() - t0 < HUNG_S / 2
    assert isinstance(err.value.__cause__, httpx.ConnectTimeout)


def test_resolution_does_not_block_the_awaiting_loop(monkeypatch):
    from services.runtime.activities import api_fetch
    from services.runtime.tools.http_gateway import fetch

    def _slow(*_a, **_k):
        time.sleep(0.5)
        return "93.184.216.34"

    monkeypatch.setattr(api_fetch, "ssrf_check_url", _slow)
    ticks = 0

    async def _ticker(stop: asyncio.Event):
        nonlocal ticks
        while not stop.is_set():
            ticks += 1
            await asyncio.sleep(0.01)

    async def _go():
        stop = asyncio.Event()
        task = asyncio.create_task(_ticker(stop))
        async with _client(5.0) as client:
            result = await fetch(client, "GET", "https://public.test/x", cap=1000)
        stop.set()
        await task
        return result

    result = asyncio.run(_go())
    assert result.status_code == 200
    assert ticks >= 10  # inline getaddrinfo freezes the loop ⇒ ~1 tick


def test_sync_rerank_bridge_honours_its_timeout_on_dns_stall(hung_resolver):
    """``asyncio.run`` joins its default executor on exit; the resolver must not live
    there, or the sync bridge waits the hung lookup out anyway."""
    from services.runtime.knowledge.rerank_adapters import ModelEndpointError, post_model_json

    t0 = time.monotonic()
    with pytest.raises(ModelEndpointError) as err:
        post_model_json("http://svc.test:8081/rerank", {"query": "q", "texts": ["a"]},
                        timeout_s=BUDGET_S, cap_bytes=1000, attempts=1)
    assert time.monotonic() - t0 < HUNG_S / 2
    assert err.value.reason == "timeout"
