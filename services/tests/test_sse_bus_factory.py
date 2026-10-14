"""The SSE cross-pod bus must take its Redis clients from the ONE gateway (TD-0344).

``sse_bus_redis`` used to dial Redis itself (``redis.from_url`` /
``redis.asyncio.from_url``) — a second connect path beside
:mod:`services.runtime.cache`, and one that was NOT Sentinel-aware, so a Redis
failover could cut cross-pod fan-out while the pod carried on believing it was
mirroring events. These tests pin the wiring and prove the ``SSE_BUS_MODE`` contract
is unchanged now that it sits on a FAIL-SAFE gateway (the gateway returns ``None``
instead of raising, so the mode-specific loudness stays in the transport):

  * ``memory`` — the gateway is never asked at all;
  * ``auto``   — gateway ``None`` ⇒ in-process fallback + ``fallback_total{auto}``;
  * ``redis``  — gateway ``None`` ⇒ :class:`SSEBusRedisUnavailable` (fail loud at
    bridge start, i.e. at pod startup).

No Redis server and no DB: the two gateway factories are monkeypatched, which is
exactly what makes these red-when-reverted — a transport that constructs its own
client never consults them.
"""
from __future__ import annotations

import asyncio
import json

import pytest

import services.api.sse_bus_redis as sbr
from services.api.sse_bus import SSEBus
from services.api.sse_bus_redis import RedisSSETransport, SSEBusRedisUnavailable
from services.runtime import cache


# ── fakes standing in for the gateway's clients ──────────────────────────────
class _FakeSyncClient:
    """What ``cache.get_pubsub_client()`` hands back on the publish side."""

    def __init__(self) -> None:
        self.published: list[tuple[str, str]] = []
        self.closed = False

    def publish(self, channel: str, message: str) -> int:
        self.published.append((channel, message))
        return 1

    def close(self) -> None:  # must NOT be called by the transport (shared singleton)
        self.closed = True


class _FakePubSub:
    def __init__(self, owner: "_FakeAsyncClient") -> None:
        self._owner = owner
        self._queue: asyncio.Queue = asyncio.Queue()

    async def psubscribe(self, pattern: str) -> None:
        self._owner.patterns.append(pattern)

    async def listen(self):
        while True:
            yield await self._queue.get()

    async def aclose(self) -> None:
        self._owner.pubsub_closed = True


class _FakeAsyncClient:
    """What ``cache.make_async_pubsub_client()`` hands back for the listener."""

    def __init__(self) -> None:
        self.patterns: list[str] = []
        self.pubsub_calls = 0
        self.pubsub_closed = False
        self.closed = False

    def pubsub(self) -> _FakePubSub:
        self.pubsub_calls += 1
        return _FakePubSub(self)

    async def aclose(self) -> None:
        self.closed = True


def _count(metric, **labels) -> float:
    target = metric.labels(**labels) if labels else metric
    return target._value.get()


@pytest.fixture
def auto_mode(monkeypatch):
    """Default to the Redis-capable mode so each test states only what it varies."""
    monkeypatch.setattr(sbr, "resolve_mode", lambda: "auto")


# ═══════════════ publish side — the sync gateway client ═══════════════
class TestPublishClientComesFromTheGateway:
    def test_publish_mirrors_through_the_gateway_client(self, monkeypatch, auto_mode):
        """The envelope must land on the client the GATEWAY returned. Reverting to a
        self-built ``redis.from_url`` client leaves ``published`` empty."""
        fake = _FakeSyncClient()
        calls: list[int] = []

        def _gateway():
            calls.append(1)
            return fake

        monkeypatch.setattr(cache, "get_pubsub_client", _gateway)

        bus = SSEBus()
        bus._transport = RedisSSETransport(bus._publish_local, origin="pod-x")
        bus.publish_sync("teams:s1", "phase_complete", {"phase": "analysis"},
                         run_id="r1", tenant="fptshop")

        assert calls, "the transport never asked the Redis gateway for a client"
        assert len(fake.published) == 1
        channel, raw = fake.published[0]
        assert channel == "sse:v1:fptshop:teams:s1"  # R-17 naming unchanged
        msg = json.loads(raw)
        assert msg["origin"] == "pod-x"
        assert msg["event"] == "phase_complete"
        assert _count(sbr.SSE_BUS_PUBLISHED, transport="redis") > 0

    def test_gateway_is_reconsulted_per_publish_so_a_failover_is_picked_up(
        self, monkeypatch, auto_mode
    ):
        """The transport must NOT memoize the gateway's client: the gateway re-dials
        after its cooldown (and re-resolves the Sentinel master), and a cached
        handle would pin fan-out to the pre-failover node — the TD-0344 failure."""
        clients = [_FakeSyncClient(), _FakeSyncClient()]
        handed: list[_FakeSyncClient] = []

        def _gateway():
            client = clients[min(len(handed), 1)]
            handed.append(client)
            return client

        monkeypatch.setattr(cache, "get_pubsub_client", _gateway)

        bus = SSEBus()
        bus._transport = RedisSSETransport(bus._publish_local, origin="pod-x")
        bus.publish_sync("runs:r1", "run.running", {"i": 1})
        bus.publish_sync("runs:r1", "run.succeeded", {"i": 2})

        assert len(handed) == 2, "client was cached instead of re-resolved"
        assert len(clients[0].published) == 1 and len(clients[1].published) == 1

    def test_a_degraded_gateway_never_breaks_local_publish(self, monkeypatch, auto_mode):
        """Gateway ``None`` (Redis down) ⇒ no mirror, counted as ``memory``, and the
        caller still gets its local event id."""
        monkeypatch.setattr(cache, "get_pubsub_client", lambda: None)
        before = _count(sbr.SSE_BUS_PUBLISHED, transport="memory")

        bus = SSEBus()
        bus._transport = RedisSSETransport(bus._publish_local, origin="pod-x")
        event_id = bus.publish_sync("teams:s1", "phase_complete", {"phase": "a"})

        assert isinstance(event_id, int)
        assert _count(sbr.SSE_BUS_PUBLISHED, transport="memory") - before >= 1


# ═══════════════ listener side — the async gateway client ═══════════════
class TestListenerClientComesFromTheGateway:
    def test_start_listens_on_the_gateway_client(self, monkeypatch, auto_mode):
        fake = _FakeAsyncClient()
        calls: list[int] = []

        async def _gateway():
            calls.append(1)
            return fake

        monkeypatch.setattr(cache, "make_async_pubsub_client", _gateway)
        transport = RedisSSETransport(SSEBus()._publish_local, origin="pod-b")

        async def _run():
            assert await transport.start() is True
            for _ in range(50):  # bounded wait for the psubscribe to land
                await asyncio.sleep(0.01)
                if fake.patterns:
                    break
            await transport.stop()

        asyncio.run(_run())

        assert calls, "the transport never asked the Redis gateway for a client"
        assert fake.pubsub_calls == 1, "pub/sub must use its own dedicated connection"
        assert fake.patterns == [sbr.subscribe_pattern()] == ["sse:v1:*"]

    def test_stop_closes_the_listener_client_but_not_the_shared_publish_one(
        self, monkeypatch, auto_mode
    ):
        """The listener's async client is the transport's own (dedicated connection)
        so ``stop()`` closes it; the sync publish client is the gateway's process
        singleton shared with every other pub/sub caller, so closing it here would
        pull it out from under them."""
        async_fake, sync_fake = _FakeAsyncClient(), _FakeSyncClient()
        monkeypatch.setattr(cache, "get_pubsub_client", lambda: sync_fake)

        async def _gateway():
            return async_fake

        monkeypatch.setattr(cache, "make_async_pubsub_client", _gateway)

        bus = SSEBus()
        bus._transport = RedisSSETransport(bus._publish_local, origin="pod-b")

        async def _run():
            await bus._transport.start()
            bus.publish_sync("runs:r1", "run.running", {"i": 1})
            await bus._transport.stop()

        asyncio.run(_run())

        assert sync_fake.published, "publish did not go through the gateway client"
        assert async_fake.closed is True
        assert sync_fake.closed is False


# ═══════════════ SSE_BUS_MODE contract on top of a fail-safe gateway ═══════════════
class TestModeSemanticsArePreserved:
    @staticmethod
    def _gateway_down(monkeypatch):
        async def _none():
            return None

        monkeypatch.setattr(cache, "make_async_pubsub_client", _none)

    def test_mode_redis_fails_loud_when_the_gateway_has_no_client(self, monkeypatch):
        """``redis`` means REQUIRED: the pod must not come up pretending to fan out."""
        monkeypatch.setattr(sbr, "resolve_mode", lambda: "redis")
        self._gateway_down(monkeypatch)
        transport = RedisSSETransport(SSEBus()._publish_local, origin="pod-x")
        before = _count(sbr.SSE_BUS_FALLBACK, mode="redis")

        with pytest.raises(SSEBusRedisUnavailable):
            asyncio.run(transport.start())

        assert _count(sbr.SSE_BUS_FALLBACK, mode="redis") - before >= 1
        assert transport.active is False

    def test_mode_auto_degrades_quietly_to_the_in_process_bus(self, monkeypatch):
        monkeypatch.setattr(sbr, "resolve_mode", lambda: "auto")
        self._gateway_down(monkeypatch)
        transport = RedisSSETransport(SSEBus()._publish_local, origin="pod-x")
        before = _count(sbr.SSE_BUS_FALLBACK, mode="auto")

        assert asyncio.run(transport.start()) is False  # no raise
        assert _count(sbr.SSE_BUS_FALLBACK, mode="auto") - before >= 1
        assert transport.active is False

    def test_mode_memory_never_asks_the_gateway(self, monkeypatch):
        """Single-replica mode must not touch Redis on either side."""
        monkeypatch.setattr(sbr, "resolve_mode", lambda: "memory")

        def _boom(*_a, **_k):
            raise AssertionError("memory mode must never consult the Redis gateway")

        monkeypatch.setattr(cache, "get_pubsub_client", _boom)
        monkeypatch.setattr(cache, "make_async_pubsub_client", _boom)

        bus = SSEBus()
        bus._transport = RedisSSETransport(bus._publish_local, origin="pod-m")

        async def _run():
            assert await bus._transport.start() is False
            async with bus.subscribe("runs:r9") as q:
                bus.publish_sync("runs:r9", "run.running", {"i": 1})
                _eid, env = await asyncio.wait_for(q.get(), timeout=1)
                assert env["data"] == {"i": 1}  # local delivery intact

        asyncio.run(_run())
