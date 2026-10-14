"""SafeSizePayloadCodec (Tier-2 boundary net) — the generic guarantee that no
Temporal payload silently exceeds the 2 MiB limit ([TMPRL1103]).

Validates: small payload passthrough, oversized payload offload + byte-transparent
decode roundtrip, content-addressed idempotency (replay-safe), and FAIL-LOUD when
object storage is unavailable. Object storage is faked in-memory (no MinIO).
"""
import asyncio

import pytest
from temporalio.api.common.v1 import Payload

from services.runtime.perf import payload_codec as pc


@pytest.fixture
def fake_store(monkeypatch):
    store: dict[str, bytes] = {}
    monkeypatch.setattr(pc, "_put_bytes", lambda k, b: store.__setitem__(k, bytes(b)), raising=True)
    monkeypatch.setattr(pc, "_get_bytes", lambda k: store[k], raising=True)
    monkeypatch.setattr(pc, "_s3_ready", lambda: True, raising=True)
    monkeypatch.setattr(pc, "_offload_threshold", lambda: 64, raising=True)  # tiny for test
    return store


def _codec():
    return pc.SafeSizePayloadCodec()


def test_small_payload_passthrough(fake_store):
    c = _codec()
    p = Payload(metadata={"encoding": b"json/plain"}, data=b'{"x":1}')
    out = asyncio.run(c.encode([p]))
    assert out[0].metadata.get("encoding") != pc._REMOTE_ENCODING
    assert out[0].data == b'{"x":1}'
    assert not fake_store, "small payload must not touch object storage"


def test_large_payload_offload_and_roundtrip(fake_store):
    c = _codec()
    big = b"x" * 5000
    p = Payload(metadata={"encoding": b"json/plain"}, data=big)
    enc = asyncio.run(c.encode([p]))
    assert enc[0].metadata.get("encoding") == pc._REMOTE_ENCODING
    assert len(fake_store) == 1, "oversized payload offloaded to storage"
    assert len(enc[0].data) < 200, "claim-ref that crosses the boundary is compact"
    # byte-transparent: decode restores the EXACT original payload (parity)
    dec = asyncio.run(c.decode(enc))
    assert dec[0].data == big
    assert dec[0].metadata.get("encoding") == b"json/plain"


def test_content_addressed_idempotent(fake_store):
    c = _codec()
    p = Payload(metadata={"encoding": b"json/plain"}, data=b"y" * 5000)
    k1 = asyncio.run(c.encode([p]))[0].data
    k2 = asyncio.run(c.encode([p]))[0].data
    assert k1 == k2, "same bytes -> same content-addressed key (replay-safe)"
    assert len(fake_store) == 1


def test_encode_of_already_offloaded_is_idempotent(fake_store):
    c = _codec()
    enc = asyncio.run(c.encode([Payload(metadata={"encoding": b"json/plain"}, data=b"z" * 5000)]))
    # feeding an already-offloaded claim-ref back through encode must not double-wrap
    enc2 = asyncio.run(c.encode(enc))
    assert enc2[0].data == enc[0].data


def test_fail_loud_when_storage_unavailable(monkeypatch):
    monkeypatch.setattr(pc, "_s3_ready", lambda: False, raising=True)
    monkeypatch.setattr(pc, "_offload_threshold", lambda: 64, raising=True)
    c = _codec()
    p = Payload(metadata={"encoding": b"json/plain"}, data=b"z" * 5000)
    with pytest.raises(RuntimeError, match="object storage is not configured"):
        asyncio.run(c.encode([p]))


def test_decode_passthrough_non_ref(fake_store):
    c = _codec()
    p = Payload(metadata={"encoding": b"json/plain"}, data=b"hello")
    out = asyncio.run(c.decode([p]))
    assert out[0].data == b"hello"


def test_build_data_converter_has_codec():
    dc = pc.build_data_converter()
    assert isinstance(dc.payload_codec, pc.SafeSizePayloadCodec)
