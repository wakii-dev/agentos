"""The orca RPC facade (``services.api.orca_rpc``) against a FAKE runtime socket.

Wire format mirrors the verified envelope: request ``{id, authToken, method,
params}``; response ``{id, ok, result|error, _meta:{runtimeId}}`` + keepalive
frames; runtimeId must match the bootstrap metadata.
"""
from __future__ import annotations

import asyncio
import json
import os
import socket
import threading
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from services.api.orca_rpc import OrcaRpcClient, OrcaRpcError, RuntimeMeta, authenticate_bearer


class _FakeRuntime(threading.Thread):
    """One-connection fake runtime: bind → accept → read one request → reply."""

    def __init__(self, endpoint: str, envelopes: list[bytes]) -> None:
        super().__init__(daemon=True)
        self.endpoint = endpoint
        self.envelopes = envelopes
        self.request: dict | None = None
        self.error: Exception | None = None
        self.ready = threading.Event()

    def run(self) -> None:
        try:
            srv = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
            srv.bind(self.endpoint)
            srv.listen(1)
            self.ready.set()
            conn, _ = srv.accept()
            buf = b""
            while b"\n" not in buf:
                buf += conn.recv(65536)
            self.request = json.loads(buf.split(b"\n", 1)[0])
            conn.sendall(b"".join(self.envelopes))
            conn.close()
            srv.close()
            os.unlink(self.endpoint)
        except Exception as exc:  # surfaced to the test via self.error
            self.error = exc


@pytest.fixture
def meta(tmp_path):
    # macOS AF_UNIX sun_path cap is 104 chars — pytest tmp_path is longer; use /tmp.
    endpoint = f"/tmp/agentos-orca-test-{os.getpid()}-{uuid4().hex[:8]}.sock"
    return RuntimeMeta(
        runtime_id="rid-1", auth_token="owner-token",
        unix_endpoint=endpoint,
    )


def _call(meta, envelopes, reply_id="pending", monkeypatch=None):
    fake = _FakeRuntime(meta.unix_endpoint, envelopes)
    fake.start()
    assert fake.ready.wait(timeout=2), f"fake runtime failed: {fake.error!r}"

    async def run():
        client = OrcaRpcClient(meta)
        if monkeypatch is not None:
            monkeypatch.setattr("services.api.orca_rpc.uuid.uuid4", lambda: reply_id)
        try:
            return await client.call("status.get", {})
        finally:
            await client.aclose()

    loop = asyncio.new_event_loop()
    try:
        return loop.run_until_complete(run()), fake
    finally:
        loop.close()
        fake.join(timeout=2)


def test_authenticate_bearer_v0(monkeypatch) -> None:
    monkeypatch.setenv("BRIDGE_TOKEN", "dev")
    assert authenticate_bearer("Bearer dev") == (True, "mobile")
    assert authenticate_bearer("bearer dev")[0] is True
    assert authenticate_bearer("Bearer wrong")[0] is False
    assert authenticate_bearer(None)[0] is False
    monkeypatch.delenv("BRIDGE_TOKEN")
    assert authenticate_bearer("Bearer dev")[0] is False  # no token configured → refuse all


def test_call_roundtrip_and_keepalive(meta, monkeypatch) -> None:
    envelopes = [
        b'{"_keepalive":true}\n',
        json.dumps({"id": "pending", "ok": True, "result": {"x": 1},
                    "_meta": {"runtimeId": meta.runtime_id}}).encode() + b"\n",
    ]
    result, fake = _call(meta, envelopes, monkeypatch=monkeypatch)
    assert result == {"x": 1}
    assert fake.request["authToken"] == meta.auth_token
    assert fake.request["method"] == "status.get"


def test_error_envelope_surfaces_code(meta, monkeypatch) -> None:
    envelopes = [
        json.dumps({"id": "pending", "ok": False, "error": {"code": "forbidden", "message": "no"},
                    "_meta": {"runtimeId": meta.runtime_id}}).encode() + b"\n",
    ]
    with pytest.raises(OrcaRpcError) as ei:
        _call(meta, envelopes, monkeypatch=monkeypatch)
    assert ei.value.code == "forbidden"


def test_runtime_id_mismatch_rejected(meta, monkeypatch) -> None:
    envelopes = [
        json.dumps({"id": "pending", "ok": True, "result": 1,
                    "_meta": {"runtimeId": "OTHER"}}).encode() + b"\n",
    ]
    with pytest.raises(OrcaRpcError) as ei:
        _call(meta, envelopes, monkeypatch=monkeypatch)
    assert "runtimeId mismatch" in str(ei.value)


def test_http_facade(monkeypatch) -> None:
    from services.api import orca_rpc
    from services.api.app import app

    async def fake_call(method, params=None, timeout_s=30.0):
        return {"graphStatus": "ready"}

    # app startup now requires AGENTOS_AUTH_SECRET (Phase 1 auth, fail-closed).
    monkeypatch.setenv("AGENTOS_AUTH_SECRET", "test-secret-for-rpc-facade")
    monkeypatch.setattr(orca_rpc, "bridge_token", lambda: "dev")
    monkeypatch.setattr("services.api.app.get_client", lambda: type(
        "C", (), {"call": staticmethod(fake_call)})())
    with TestClient(app) as client:
        assert client.get("/healthz").status_code == 200
        assert client.post("/rpc/status.get", json={}).status_code == 401
        r = client.post("/rpc/status.get", json={},
                        headers={"Authorization": "Bearer dev"})
        assert r.status_code == 200 and r.json()["ok"] is True
        assert client.post("/rpc/status.get", content=b"not-json",
                           headers={"Authorization": "Bearer dev"}).status_code == 400
        assert client.post("/rpc/bad method!", json={},
                           headers={"Authorization": "Bearer dev"}).status_code == 400
