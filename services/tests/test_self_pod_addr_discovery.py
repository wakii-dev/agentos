"""self_pod_addr() pod-IP resolution incl. runtime self-discovery.

On company-CI the api is deployed by a generic shared Helm chart that does NOT inject
`AGENTOPS_POD_IP` (fieldRef status.podIP), so owner-pod WS routing was inert (empty
addr → owner_pod stamped empty → proxy branch never taken → 4012-loop on >1 replica).
self_pod_addr now self-discovers the pod IP when the env is absent.
"""
from __future__ import annotations

import services.api.config as cfg


def _reset_cache():
    cfg._DISCOVERED_POD_IP = None


def test_env_takes_priority(monkeypatch):
    """Downward-API env wins over discovery; addr is `<ip>:<port>`."""
    _reset_cache()
    monkeypatch.setenv("AGENTOPS_POD_IP", "10.1.2.3")
    assert cfg.self_pod_addr() == "10.1.2.3:8000"
    assert cfg.self_pod_addr(port=9000) == "10.1.2.3:9000"


def test_self_discovery_when_env_absent(monkeypatch):
    """Env unset → fall back to _discover_pod_ip()."""
    _reset_cache()
    monkeypatch.delenv("AGENTOPS_POD_IP", raising=False)
    monkeypatch.setattr(cfg.settings, "pod_ip", "", raising=False)
    monkeypatch.setattr(cfg, "_discover_pod_ip", lambda: "100.96.1.72")
    assert cfg.self_pod_addr() == "100.96.1.72:8000"


def test_failsafe_empty_when_discovery_fails(monkeypatch):
    """Discovery yields nothing (not in cluster / only loopback) → "" so the caller
    stamps owner_pod empty and never proxies (fail-safe)."""
    _reset_cache()
    monkeypatch.delenv("AGENTOPS_POD_IP", raising=False)
    monkeypatch.setattr(cfg.settings, "pod_ip", "", raising=False)
    monkeypatch.setattr(cfg, "_discover_pod_ip", lambda: "")
    assert cfg.self_pod_addr() == ""


def test_discover_pod_ip_rejects_loopback(monkeypatch):
    """A loopback / 0.0.0.0 source IP must NOT be used as the pod addr."""
    _reset_cache()

    class _FakeSock:
        def __init__(self, *a, **k):
            pass

        def connect(self, _addr):
            pass

        def getsockname(self):
            return ("127.0.0.1", 12345)

        def close(self):
            pass

    import socket as _socket

    monkeypatch.setattr(_socket, "socket", lambda *a, **k: _FakeSock())
    assert cfg._discover_pod_ip() == ""


def test_discover_pod_ip_failsafe_on_socket_error(monkeypatch):
    """When the socket/connect raises (no default route / ENETUNREACH / EACCES — the
    exact degraded company-CI case this fallback exists for), discovery must swallow it
    and return "" (fail-safe → owner_pod stamped empty → no proxy), NOT propagate the
    exception out of self_pod_addr() into the admission / /stream request handlers."""
    _reset_cache()
    monkeypatch.delenv("AGENTOPS_POD_IP", raising=False)
    monkeypatch.setattr(cfg.settings, "pod_ip", "", raising=False)

    import socket as _socket

    def _boom(*_a, **_k):
        raise OSError("network is unreachable")

    monkeypatch.setattr(_socket, "socket", _boom)
    assert cfg._discover_pod_ip() == ""
    # and self_pod_addr() degrades to "" too (never raises)
    assert cfg.self_pod_addr() == ""


def test_discover_pod_ip_returns_routable(monkeypatch):
    """A routable source IP is returned and then cached (same value next call)."""
    _reset_cache()

    class _FakeSock:
        def __init__(self, *a, **k):
            pass

        def connect(self, _addr):
            pass

        def getsockname(self):
            return ("100.96.1.72", 54321)

        def close(self):
            pass

    import socket as _socket

    monkeypatch.setattr(_socket, "socket", lambda *a, **k: _FakeSock())
    assert cfg._discover_pod_ip() == "100.96.1.72"
    # cached — even if the socket would now change, the first value sticks
    monkeypatch.setattr(_socket, "socket", lambda *a, **k: (_ for _ in ()).throw(OSError()))
    assert cfg._discover_pod_ip() == "100.96.1.72"
