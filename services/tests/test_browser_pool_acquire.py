"""The ONE browser-acquisition door (Phase-3B consolidation).

``acquire_browser`` is the single connect→fail-safe-fallback path shared by the live-record
(``BrowserSession.start``) and the test-run/library-replay (``_run_replay_job``) lanes — it
replaced two drifting copies of the connect+fallback dance. These tests pin its three branches
(pool returns a browser → pooled; pool OFF → in-process; pool connect raises → in-process) and
that ``is_pooled()`` mirrors ``pool_endpoint()``. Pure fakes — no Postgres, no real Playwright.
"""
from __future__ import annotations

import asyncio

import services.runtime.browser_pool_client as bp


class _FakeChromium:
    def __init__(self) -> None:
        self.launched: dict | None = None

    async def launch(self, *, headless: bool, args, proxy):
        self.launched = {"headless": headless, "args": args, "proxy": proxy}
        return f"launched-browser(args={args},proxy={proxy})"


class _FakePlaywright:
    def __init__(self) -> None:
        self.chromium = _FakeChromium()


def _run(coro):
    return asyncio.run(coro)


def test_is_pooled_mirrors_pool_endpoint(monkeypatch):
    monkeypatch.setattr(bp, "pool_endpoint", lambda: None)
    assert bp.is_pooled() is False
    monkeypatch.setattr(bp, "pool_endpoint", lambda: "ws://pool:9333/")
    assert bp.is_pooled() is True


def test_acquire_uses_pool_when_connect_returns_browser(monkeypatch):
    async def _fake_connect(_pw):
        return "pooled-browser"

    monkeypatch.setattr(bp, "connect", _fake_connect)
    pw = _FakePlaywright()
    browser, pooled = _run(bp.acquire_browser(pw))
    assert browser == "pooled-browser"
    assert pooled is True
    assert pw.chromium.launched is None  # never fell back to launch


def test_acquire_falls_back_in_process_when_pool_off(monkeypatch):
    async def _none(_pw):
        return None

    monkeypatch.setattr(bp, "connect", _none)
    pw = _FakePlaywright()
    browser, pooled = _run(
        bp.acquire_browser(pw, launch_args=["--no-sandbox"], proxy={"server": "http://p"})
    )
    assert pooled is False
    assert pw.chromium.launched == {
        "headless": True,
        "args": ["--no-sandbox"],
        "proxy": {"server": "http://p"},
    }


def test_acquire_falls_back_when_connect_raises(monkeypatch):
    async def _boom(_pw):
        raise RuntimeError("pool down")

    monkeypatch.setattr(bp, "connect", _boom)
    pw = _FakePlaywright()
    browser, pooled = _run(bp.acquire_browser(pw))
    # connect failure degrades to in-process launch (never a hard failure)
    assert pooled is False
    assert pw.chromium.launched == {"headless": True, "args": [], "proxy": None}
