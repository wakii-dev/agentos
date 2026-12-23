"""Unit seams for the SSE bus Redis cross-pod transport (R-7 / R-17).

No real Redis: we exercise the publish-mirror + remote-deliver seams directly.
Contract under test:
  * R-17 channel naming ``sse:v1:<tenant>:<stream_id>`` (untagged → ``_all``) and
    the standing subscribe pattern ``sse:v1:*``;
  * local delivery is unchanged when no publish client is wired (memory);
  * when a publish client is wired, every publish mirrors onto the per-stream
    channel, tagged with this transport's origin so peers can skip our echo;
  * a remote envelope re-delivers to LOCAL subscribers — EXCEPT our own echo
    (origin match), which is dropped to avoid double-delivery;
  * a torn / non-JSON / non-dict message is ignored, never raises.

Cross-instance ("two pods"), memory fallback, and reconnect live in
``test_sse_bus_multipod.py``.
"""
from __future__ import annotations

import asyncio
import json

import pytest

from services.api.sse_bus import SSEBus
from services.api.sse_bus_redis import (
    RedisSSETransport,
    channel_for,
    subscribe_pattern,
)


def test_channel_naming_is_r17_namespaced():
    """``sse:v1:<tenant>:<stream_id>`` with version + tenant; blank tenant → _all."""
    assert channel_for("fptshop", "runs:global") == "sse:v1:fptshop:runs:global"
    assert channel_for("longchau", "teams:s1") == "sse:v1:longchau:teams:s1"
    # Untagged / legacy (no tenant) maps to the wildcard-matchable sentinel.
    assert channel_for(None, "runs:global") == "sse:v1:_all:runs:global"
    assert channel_for("", "runs:r1") == "sse:v1:_all:runs:r1"
    # The standing subscribe pattern covers every tenant's channels.
    assert subscribe_pattern() == "sse:v1:*"


def test_local_delivery_unchanged_when_transport_has_no_client():
    """Refactor regression: publish_sync still delivers to a local subscriber and
    the Redis mirror is a silent no-op when no publish client is wired (memory)."""
    bus = SSEBus()

    async def _run():
        async with bus.subscribe("topic:a") as q:
            bus.publish_sync("topic:a", "ping", {"n": 1})
            eid, env = await asyncio.wait_for(q.get(), timeout=1)
            assert env["event"] == "ping"
            assert env["data"] == {"n": 1}

    asyncio.run(_run())


def test_publish_mirrors_to_per_stream_channel_when_client_wired():
    """A wired publish client receives the envelope on the per-stream channel,
    tagged with this transport's origin so peers can skip our echo."""
    bus = SSEBus()
    published: list[tuple[str, str]] = []

    class _FakePub:
        def publish(self, channel, message):
            published.append((channel, message))

    bus._transport = RedisSSETransport(bus._publish_local, sync_client=_FakePub(), origin="pod-x")
    bus.publish_sync("teams:s1", "phase_complete", {"phase": "analysis"},
                     run_id="r1", tenant="fptshop")

    assert len(published) == 1
    channel, raw = published[0]
    assert channel == "sse:v1:fptshop:teams:s1"  # R-17 per-stream
    msg = json.loads(raw)
    assert msg["origin"] == "pod-x"
    assert msg["topic"] == "teams:s1"
    assert msg["event"] == "phase_complete"
    assert msg["data"] == {"phase": "analysis"}
    assert msg["run_id"] == "r1"
    assert msg["tenant"] == "fptshop"


def test_untagged_publish_uses_all_segment():
    """A publish with no tenant mirrors onto the ``_all`` channel (stays visible
    to every subscriber's wildcard)."""
    bus = SSEBus()
    published: list[tuple[str, str]] = []

    class _FakePub:
        def publish(self, channel, message):
            published.append((channel, message))

    bus._transport = RedisSSETransport(bus._publish_local, sync_client=_FakePub(), origin="pod-x")
    bus.publish_sync("runs:global", "run.started", {"i": "A"})
    assert published[0][0] == "sse:v1:_all:runs:global"


def test_mirror_failure_never_breaks_local_publish():
    """A Redis hiccup must not raise into the caller — local delivery already
    happened, cross-pod is best-effort (covered by the FE safety-net)."""
    bus = SSEBus()

    class _BoomPub:
        def publish(self, *_a, **_k):
            raise RuntimeError("redis down")

    bus._transport = RedisSSETransport(bus._publish_local, sync_client=_BoomPub(), origin="pod-x")
    eid = bus.publish_sync("teams:s1", "phase_complete", {"phase": "analysis"})
    assert isinstance(eid, int)  # did not raise


def test_remote_message_delivers_to_local_subscribers():
    """A remote envelope (different origin) re-delivers to local subscribers."""
    bus = SSEBus()
    transport = RedisSSETransport(bus._publish_local, origin="pod-local")

    async def _run():
        async with bus.subscribe("teams:s2") as q:
            transport._handle_remote(json.dumps({
                "origin": "some-other-pod", "topic": "teams:s2",
                "event": "phase_complete", "data": {"phase": "analysis"},
                "run_id": None, "trace_id": None, "tenant": None,
            }))
            eid, env = await asyncio.wait_for(q.get(), timeout=1)
            assert env["event"] == "phase_complete"
            assert env["data"] == {"phase": "analysis"}

    asyncio.run(_run())


def test_remote_message_skips_own_echo():
    """A message tagged with OUR origin is dropped — it was already delivered
    locally at publish time, so re-delivering would double-fire it."""
    bus = SSEBus()
    transport = RedisSSETransport(bus._publish_local, origin="pod-local")

    async def _run():
        async with bus.subscribe("teams:s3") as q:
            transport._handle_remote(json.dumps({
                "origin": "pod-local", "topic": "teams:s3",
                "event": "phase_complete", "data": {"phase": "analysis"},
            }))
            with pytest.raises(asyncio.TimeoutError):
                await asyncio.wait_for(q.get(), timeout=0.15)

    asyncio.run(_run())


def test_remote_message_tolerates_garbage():
    """A torn / non-JSON / non-dict message is ignored, never raises."""
    bus = SSEBus()
    transport = RedisSSETransport(bus._publish_local, origin="pod-local")
    transport._handle_remote("not json{{{")
    transport._handle_remote(json.dumps(["not", "a", "dict"]))
    transport._handle_remote(None)
