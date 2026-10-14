"""browser_pool_client reliability (spec browser-pool-reliability, post-functional #3).

Pins the symptom-(a) fixes that live on the client side: a CONFIGURABLE connect
timeout (no more hard-coded 30s stall), an ACTIVE health probe that exercises the
real launch path (the k8s tcpSocket probe cannot — TCP accepts while the handshake
hangs), connect failures that are SURFACED not swallowed, and a LOUD in-process
fallback (the OOM-risk degrade). Pure fakes — no Postgres, no real Playwright, no pool.

(The zombie-reaping fix for symptom (b) is image/pod-level — tini as PID1 in
worker.Dockerfile + the browser-deployment `args` switch; verified post-rebuild,
see docs/design/browser-pool-reliability.html.)
"""
from __future__ import annotations

import asyncio
import logging

import pytest

import services.runtime.browser_pool_client as bp


class _FakeBrowser:
    def __init__(self) -> None:
        self.closed = False

    async def close(self) -> None:
        self.closed = True


class _FakeChromium:
    def __init__(self, *, connect_result=None, connect_exc=None) -> None:
        self.connect_result = connect_result
        self.connect_exc = connect_exc
        self.connect_calls: list[tuple[str, int | None]] = []
        self.launched: dict | None = None

    async def connect(self, endpoint, *, timeout=None, **_kw):
        self.connect_calls.append((endpoint, timeout))
        if self.connect_exc is not None:
            raise self.connect_exc
        return self.connect_result

    async def launch(self, *, headless, args, proxy):
        self.launched = {"headless": headless, "args": args, "proxy": proxy}
        return "in-process-browser"


class _FakePlaywright:
    def __init__(self, chromium: _FakeChromium) -> None:
        self.chromium = chromium


def _run(coro):
    return asyncio.run(coro)


# ── configurable timeouts (Settings, not scattered os.getenv) ──────────────────

def test_connect_timeout_ms_reads_setting(monkeypatch):
    from services.api.config import settings

    monkeypatch.setattr(settings, "browser_pool_connect_timeout_ms", 7_000, raising=False)
    assert bp.connect_timeout_ms() == 7_000


def test_connect_timeout_ms_failsafe_on_nonpositive(monkeypatch):
    from services.api.config import settings

    monkeypatch.setattr(settings, "browser_pool_connect_timeout_ms", 0, raising=False)
    assert bp.connect_timeout_ms() == bp.DEFAULT_CONNECT_TIMEOUT_MS
    monkeypatch.setattr(settings, "browser_pool_connect_timeout_ms", -5, raising=False)
    assert bp.connect_timeout_ms() == bp.DEFAULT_CONNECT_TIMEOUT_MS


def test_health_timeout_ms_reads_setting(monkeypatch):
    from services.api.config import settings

    monkeypatch.setattr(settings, "browser_pool_health_timeout_ms", 3_000, raising=False)
    assert bp.health_timeout_ms() == 3_000


# ── connect(): configurable timeout, surface-not-swallow, metering ─────────────

def test_connect_passes_configured_timeout(monkeypatch):
    from services.api.config import settings

    monkeypatch.setattr(bp, "pool_endpoint", lambda: "ws://pool:9333/")
    monkeypatch.setattr(settings, "browser_pool_connect_timeout_ms", 8_500, raising=False)
    browser = _FakeBrowser()
    pw = _FakePlaywright(_FakeChromium(connect_result=browser))

    got = _run(bp.connect(pw))

    assert got is browser
    assert pw.chromium.connect_calls == [("ws://pool:9333/", 8_500)]


def test_connect_returns_none_when_pool_off(monkeypatch):
    monkeypatch.setattr(bp, "pool_endpoint", lambda: None)
    pw = _FakePlaywright(_FakeChromium())
    assert _run(bp.connect(pw)) is None
    assert pw.chromium.connect_calls == []  # never touched the network


def test_connect_reraises_and_meters_timeout(monkeypatch):
    monkeypatch.setattr(bp, "pool_endpoint", lambda: "ws://pool:9333/")
    statuses: list[str] = []
    monkeypatch.setattr(bp, "_record_connect", lambda status, started: statuses.append(status))
    pw = _FakePlaywright(_FakeChromium(connect_exc=TimeoutError("Timeout 30000ms exceeded")))

    with pytest.raises(TimeoutError):
        _run(bp.connect(pw))  # NOT swallowed — caller decides on fallback
    assert statuses == ["timeout"]


def test_connect_meters_ok(monkeypatch):
    monkeypatch.setattr(bp, "pool_endpoint", lambda: "ws://pool:9333/")
    statuses: list[str] = []
    monkeypatch.setattr(bp, "_record_connect", lambda status, started: statuses.append(status))
    pw = _FakePlaywright(_FakeChromium(connect_result=_FakeBrowser()))

    _run(bp.connect(pw))
    assert statuses == ["ok"]


# ── health_check(): the active wedge detector ──────────────────────────────────

def test_health_check_true_and_closes(monkeypatch):
    from services.api.config import settings

    monkeypatch.setattr(bp, "pool_endpoint", lambda: "ws://pool:9333/")
    monkeypatch.setattr(settings, "browser_pool_health_timeout_ms", 4_000, raising=False)
    browser = _FakeBrowser()
    pw = _FakePlaywright(_FakeChromium(connect_result=browser))

    assert _run(bp.health_check(pw)) is True
    assert browser.closed is True  # probe does not leak a browser
    assert pw.chromium.connect_calls == [("ws://pool:9333/", 4_000)]  # short health timeout


def test_health_check_false_on_failure_no_raise(monkeypatch):
    monkeypatch.setattr(bp, "pool_endpoint", lambda: "ws://pool:9333/")
    pw = _FakePlaywright(_FakeChromium(connect_exc=RuntimeError("wedged")))
    assert _run(bp.health_check(pw)) is False  # reports, never raises


def test_health_check_false_when_pool_off(monkeypatch):
    monkeypatch.setattr(bp, "pool_endpoint", lambda: None)
    pw = _FakePlaywright(_FakeChromium())
    assert _run(bp.health_check(pw)) is False
    assert pw.chromium.connect_calls == []


def test_health_check_respects_explicit_timeout(monkeypatch):
    monkeypatch.setattr(bp, "pool_endpoint", lambda: "ws://pool:9333/")
    pw = _FakePlaywright(_FakeChromium(connect_result=_FakeBrowser()))
    _run(bp.health_check(pw, timeout_ms=1_500))
    assert pw.chromium.connect_calls == [("ws://pool:9333/", 1_500)]


def test_health_check_standalone_false_when_pool_off(monkeypatch):
    monkeypatch.setattr(bp, "is_pooled", lambda: False)
    # No Playwright needed — short-circuits before importing it.
    assert _run(bp.health_check_standalone()) is False


# ── _looks_like_timeout classification ─────────────────────────────────────────

def test_looks_like_timeout_classifies():
    assert bp._looks_like_timeout(TimeoutError("x")) is True
    assert bp._looks_like_timeout(asyncio.TimeoutError()) is True
    assert bp._looks_like_timeout(RuntimeError("Timeout 30000ms exceeded")) is True
    assert bp._looks_like_timeout(RuntimeError("connection refused")) is False


# ── acquire_browser(): loud, metered, last-resort fallback ─────────────────────

def test_acquire_loud_fallback_on_connect_error(monkeypatch, caplog):
    async def _boom(_pw):
        raise RuntimeError("pool down")

    fallbacks: list[str] = []
    monkeypatch.setattr(bp, "pool_endpoint", lambda: "ws://pool:9333/")
    monkeypatch.setattr(bp, "connect", _boom)
    monkeypatch.setattr(bp, "_record_fallback", lambda reason: fallbacks.append(reason))
    pw = _FakePlaywright(_FakeChromium())

    with caplog.at_level(logging.ERROR, logger="services.runtime.browser_pool_client"):
        browser, pooled = _run(bp.acquire_browser(pw))

    assert pooled is False  # degraded to in-process, never a hard failure
    assert pw.chromium.launched == {"headless": True, "args": [], "proxy": None}
    assert fallbacks == ["connect_failed"]  # metered for alerting
    # LOUD: the operator must see the OOM-risk degrade, not a silent swallow.
    msg = "".join(r.getMessage() for r in caplog.records)
    assert "FALLING BACK" in msg and "OOM" in msg


def test_acquire_no_fallback_metric_when_pool_off(monkeypatch):
    """Pool OFF (endpoint unset) → in-process is the CONFIGURED mode, not a degrade,
    so it must NOT log loudly or bump the fallback counter."""
    async def _none(_pw):
        return None

    fallbacks: list[str] = []
    monkeypatch.setattr(bp, "pool_endpoint", lambda: None)
    monkeypatch.setattr(bp, "connect", _none)
    monkeypatch.setattr(bp, "_record_fallback", lambda reason: fallbacks.append(reason))
    pw = _FakePlaywright(_FakeChromium())

    browser, pooled = _run(bp.acquire_browser(pw))
    assert pooled is False
    assert fallbacks == []  # not a degrade — no alert noise
