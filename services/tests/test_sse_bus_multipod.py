"""Two-pod SSE fan-out over a shared (fake) Redis — R-7 keystone.

Simulates N API replicas in one process: two :class:`SSEBus` instances, each with
its own :class:`RedisSSETransport` (distinct origin), share ONE in-memory broker
that mimics Redis pub/sub (``publish`` + glob ``psubscribe`` + ``pmessage``).

Covers:
  * an event published on pod A reaches a subscriber on pod B — IN ORDER, no loss;
  * a pod does NOT double-deliver its own publish to its own subscriber (origin skip);
  * memory mode never touches Redis (single-replica fallback), local delivery intact;
  * the listener reconnects after a transient error and keeps delivering,
    incrementing ``agentops_sse_bus_reconnect_total``.

No real Redis / no DB — pure asyncio.
"""
from __future__ import annotations

import asyncio
import fnmatch

import pytest

import services.api.sse_bus_redis as sbr
from services.api.sse_bus import SSEBus
from services.api.sse_bus_redis import RedisSSETransport


# ── Fake Redis pub/sub broker (shared by all "pods") ─────────────────────────
class FakeBroker:
    def __init__(self) -> None:
        self._subs: list[tuple[str, asyncio.Queue]] = []
        self.published: list[tuple[str, str]] = []

    def register(self, pattern: str, queue: asyncio.Queue) -> None:
        self._subs.append((pattern, queue))

    def unregister(self, queue: asyncio.Queue) -> None:
        self._subs = [(p, q) for (p, q) in self._subs if q is not queue]

    def publish(self, channel: str, message: str) -> int:
        self.published.append((channel, message))
        n = 0
        for pattern, queue in list(self._subs):
            if fnmatch.fnmatchcase(channel, pattern):
                queue.put_nowait({"type": "pmessage", "pattern": pattern,
                                  "channel": channel, "data": message})
                n += 1
        return n


class FakePubSub:
    def __init__(self, broker: FakeBroker) -> None:
        self._broker = broker
        self._queue: asyncio.Queue = asyncio.Queue()

    async def psubscribe(self, pattern: str) -> None:
        self._broker.register(pattern, self._queue)

    async def listen(self):
        while True:
            yield await self._queue.get()

    async def aclose(self) -> None:
        self._broker.unregister(self._queue)


class FakeAsyncRedis:
    def __init__(self, broker: FakeBroker) -> None:
        self._broker = broker

    def pubsub(self) -> FakePubSub:
        return FakePubSub(self._broker)

    async def ping(self) -> bool:
        return True

    async def aclose(self) -> None:
        pass


class FakeSyncRedis:
    def __init__(self, broker: FakeBroker) -> None:
        self._broker = broker

    def publish(self, channel: str, message: str) -> int:
        return self._broker.publish(channel, message)

    def close(self) -> None:
        pass


def _make_pod(broker: FakeBroker, origin: str) -> SSEBus:
    """A bus whose transport is wired to the shared broker (publish + listen)."""
    bus = SSEBus()
    bus._transport = RedisSSETransport(
        bus._publish_local,
        sync_client=FakeSyncRedis(broker),
        async_client=FakeAsyncRedis(broker),
        origin=origin,
    )
    return bus


# ── Tests ────────────────────────────────────────────────────────────────────
def test_event_on_pod_a_reaches_pod_b_in_order():
    """Publish 3 events on pod A → pod B's subscriber receives all 3 in order."""
    broker = FakeBroker()
    pod_a = _make_pod(broker, "pod-a")
    pod_b = _make_pod(broker, "pod-b")

    async def _run():
        await pod_b._transport.start()  # B listens
        await asyncio.sleep(0.02)       # let the psubscribe land
        async with pod_b.subscribe("runs:r1") as qb:
            pod_a.publish_sync("runs:r1", "run.running", {"i": 1}, run_id="r1", tenant="fptshop")
            pod_a.publish_sync("runs:r1", "run.step", {"i": 2}, run_id="r1", tenant="fptshop")
            pod_a.publish_sync("runs:r1", "run.succeeded", {"i": 3}, run_id="r1", tenant="fptshop")
            got = []
            for _ in range(3):
                _eid, env = await asyncio.wait_for(qb.get(), timeout=1)
                got.append(env["data"]["i"])
            assert got == [1, 2, 3]  # order preserved cross-pod
        await pod_a._transport.stop()
        await pod_b._transport.stop()

    asyncio.run(_run())


def test_publisher_does_not_double_deliver_its_own_echo():
    """Pod A subscribes AND publishes: it gets exactly ONE copy (local), the
    broker echo is skipped by origin — no duplicate."""
    broker = FakeBroker()
    pod_a = _make_pod(broker, "pod-a")

    async def _run():
        await pod_a._transport.start()  # A also listens (so it would see its own echo)
        await asyncio.sleep(0.02)
        async with pod_a.subscribe("teams:s1") as qa:
            pod_a.publish_sync("teams:s1", "draft_updated", {"v": 1}, tenant="fptshop")
            _eid, env = await asyncio.wait_for(qa.get(), timeout=1)
            assert env["data"] == {"v": 1}
            # No second (echoed) copy.
            with pytest.raises(asyncio.TimeoutError):
                await asyncio.wait_for(qa.get(), timeout=0.2)
        await pod_a._transport.stop()

    asyncio.run(_run())


def test_memory_mode_never_touches_redis_but_delivers_locally(monkeypatch):
    """mode=memory ⇒ start() returns False (no listener), publish does not hit the
    broker, local delivery still works, and published_total{memory} increments."""
    monkeypatch.setattr(sbr, "resolve_mode", lambda: "memory")
    broker = FakeBroker()
    bus = SSEBus()
    # No injected clients: the memory-mode branch must short-circuit before any
    # client is created, so the broker stays untouched.
    bus._transport = RedisSSETransport(bus._publish_local, origin="pod-m")
    before = sbr.SSE_BUS_PUBLISHED.labels(transport="memory")._value.get()

    async def _run():
        assert await bus._transport.start() is False  # no listener in memory mode
        async with bus.subscribe("runs:r9") as q:
            bus.publish_sync("runs:r9", "run.running", {"i": 1}, tenant="fptshop")
            _eid, env = await asyncio.wait_for(q.get(), timeout=1)
            assert env["data"] == {"i": 1}  # local delivery intact

    asyncio.run(_run())
    assert broker.published == []  # Redis never used
    after = sbr.SSE_BUS_PUBLISHED.labels(transport="memory")._value.get()
    assert after - before >= 1


def test_listener_reconnects_after_transient_error(monkeypatch):
    """The listen loop survives a transient error, reconnects (counter++), and
    resumes delivering remote envelopes."""
    monkeypatch.setattr(sbr, "_RECONNECT_BACKOFF_S", 0.01)
    broker = FakeBroker()

    class _BoomPubSub:
        async def psubscribe(self, pattern):
            raise ConnectionError("redis blip")

        async def listen(self):  # pragma: no cover — never reached
            if False:
                yield None

        async def aclose(self):
            pass

    class FlakyAsyncRedis:
        def __init__(self, broker: FakeBroker) -> None:
            self._broker = broker
            self.calls = 0

        def pubsub(self):
            self.calls += 1
            return _BoomPubSub() if self.calls == 1 else FakePubSub(self._broker)

        async def ping(self):
            return True

        async def aclose(self):
            pass

    pod_b = SSEBus()
    pod_b._transport = RedisSSETransport(
        pod_b._publish_local, async_client=FlakyAsyncRedis(broker), origin="pod-b",
    )
    before = sbr.SSE_BUS_RECONNECT._value.get()

    async def _run():
        await pod_b._transport.start()
        # Wait until the loop has recovered onto a working pubsub (poll bounded).
        for _ in range(50):
            await asyncio.sleep(0.01)
            if sbr.SSE_BUS_RECONNECT._value.get() - before >= 1:
                break
        await asyncio.sleep(0.02)  # let the re-psubscribe land
        async with pod_b.subscribe("runs:r2") as qb:
            # Publish straight through the shared broker from a different origin.
            FakeSyncRedis(broker).publish(
                "sse:v1:fptshop:runs:r2",
                '{"origin":"pod-a","topic":"runs:r2","event":"run.succeeded",'
                '"data":{"ok":true},"run_id":"r2","trace_id":null,"tenant":"fptshop"}',
            )
            _eid, env = await asyncio.wait_for(qb.get(), timeout=1)
            assert env["event"] == "run.succeeded"
            assert env["data"] == {"ok": True}
        await pod_b._transport.stop()

    asyncio.run(_run())
    assert sbr.SSE_BUS_RECONNECT._value.get() - before >= 1
