"""browser_pool_client — pool endpoint gate (spec browser-record-multiuser-isolation,
T-4/T-5). The flag/endpoint resolution is unit-testable without a pool; the actual
connect is pool-gated (skips unless AGENTOPS_BROWSER_POOL_WS_ENDPOINT points at a
reachable Playwright run-server).
"""
from __future__ import annotations

import os

import pytest


def test_pool_endpoint_off_by_default(monkeypatch):
    from services.api.config import settings
    from services.runtime import browser_pool_client as bpc

    monkeypatch.setattr(settings, "recording_isolation_enabled", False, raising=False)
    monkeypatch.setattr(settings, "browser_pool_ws_endpoint", "ws://pool:9333/", raising=False)
    assert bpc.pool_endpoint() is None  # flag OFF → in-process (design intent, not drift)


def test_pool_endpoint_drift_fails_fast(monkeypatch):
    """TD-0051: isolation ON + endpoint EMPTY is dangerous config DRIFT, not the
    isolation-OFF intent — fail-fast with BrowserPoolConfigError instead of a silent
    None that would ride the OOM-risk in-process path and mask the misconfiguration.
    The isolation-OFF path still returns None (intended in-process)."""
    from services.api.config import settings
    from services.runtime import browser_pool_client as bpc

    # isolation OFF (regardless of endpoint) → in-process, never raises.
    monkeypatch.setattr(settings, "recording_isolation_enabled", False, raising=False)
    monkeypatch.setattr(settings, "browser_pool_ws_endpoint", "", raising=False)
    assert bpc.pool_endpoint() is None

    # isolation ON but no URL → CONFIG DRIFT → raise (fail-fast).
    monkeypatch.setattr(settings, "recording_isolation_enabled", True, raising=False)
    monkeypatch.setattr(settings, "browser_pool_ws_endpoint", "", raising=False)
    with pytest.raises(bpc.BrowserPoolConfigError):
        bpc.pool_endpoint()

    # isolation ON + URL → the endpoint (pooled).
    monkeypatch.setattr(settings, "browser_pool_ws_endpoint", "ws://pool:9333/", raising=False)
    assert bpc.pool_endpoint() == "ws://pool:9333/"


_POOL = os.environ.get("AGENTOPS_BROWSER_POOL_WS_ENDPOINT", "")


@pytest.mark.skipif(not _POOL, reason="requires a reachable browser-server pool")
@pytest.mark.asyncio
async def test_browser_session_uses_pool_when_enabled(monkeypatch):
    """End-to-end: with the flag + endpoint set, BrowserSession connects to the pool
    (Chromium runs there, not in-process) and the pooled page is usable."""
    from services.api.config import settings
    from services.runtime.browser_session import BrowserSession

    monkeypatch.setattr(settings, "recording_isolation_enabled", True, raising=False)
    monkeypatch.setattr(settings, "browser_pool_ws_endpoint", _POOL, raising=False)

    s = BrowserSession("sess_pool_test")
    await s.start("about:blank")
    try:
        assert s._pooled is True  # connected to the pool, did NOT launch in-process
        assert await s._page.title() is not None
    finally:
        await s.close()
