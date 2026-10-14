"""Tests for BrowserSession contract (Playwright-based)."""
from __future__ import annotations

import asyncio
import sys
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

try:
    import playwright  # noqa: F401
    HAS_PLAYWRIGHT = True
except ImportError:
    HAS_PLAYWRIGHT = False

needs_playwright = pytest.mark.skipif(not HAS_PLAYWRIGHT, reason="playwright not installed")

from services.runtime.browser_session import BrowserSession, _sessions


@needs_playwright
@pytest.mark.asyncio
async def test_start_launches_browser_and_navigates():
    """start() should launch chromium, create context/page, navigate to URL."""
    session = BrowserSession("sess_test1")
    mock_page = AsyncMock()
    # Production calls `page.on("request", ...)` and `page.on("response", ...)`.
    # In Playwright, `.on()` is a SYNC event-listener registration, not a
    # coroutine. Override the auto-AsyncMock with a sync MagicMock so we don't
    # leak un-awaited coroutines (and the resulting RuntimeWarning).
    mock_page.on = MagicMock()
    # Return non-blank metrics so the auto-refresh retry loop is satisfied
    # on the first attempt and goto is called exactly once.
    mock_page.evaluate = AsyncMock(return_value={
        "textLen": 1500, "descendantCount": 200, "imgCount": 4,
        "inputCount": 10, "scrollHeight": 1800,
    })
    mock_context = AsyncMock()
    mock_context.new_page = AsyncMock(return_value=mock_page)
    mock_browser = AsyncMock()
    mock_browser.new_context = AsyncMock(return_value=mock_context)
    mock_pw = AsyncMock()
    mock_pw.chromium.launch = AsyncMock(return_value=mock_browser)

    with patch("playwright.async_api.async_playwright") as mock_apw:
        mock_apw.return_value.start = AsyncMock(return_value=mock_pw)
        await session.start("https://example.com/login", success_pattern=r"/dashboard")

    mock_pw.chromium.launch.assert_called_once_with(
        headless=True, args=['--no-sandbox', '--disable-dev-shm-usage'], proxy=None
    )
    mock_context.new_page.assert_called_once()
    mock_page.goto.assert_called_once_with(
        "https://example.com/login", wait_until="domcontentloaded", timeout=30_000,
    )
    assert session.session_id in _sessions
    assert session._success_pattern == r"/dashboard"
    # Cleanup
    _sessions.pop("sess_test1", None)


@needs_playwright
@pytest.mark.asyncio
async def test_handle_input_dispatches_click():
    session = BrowserSession("sess_input")
    session._page = AsyncMock()
    session._page.mouse = AsyncMock()
    session._page.keyboard = AsyncMock()
    # evaluate_handle returns a handle where as_element() is sync; mock it
    # to return None so the select-detection branch is skipped without creating
    # an unawaited coroutine (AsyncMock.__call__ returns a coroutine).
    _eh_result = MagicMock()
    _eh_result.as_element = MagicMock(return_value=None)
    session._page.evaluate_handle = AsyncMock(return_value=_eh_result)

    await session.handle_input({"type": "click", "x": 100, "y": 200})
    session._page.mouse.click.assert_called_once_with(100, 200)

    await session.handle_input({"type": "type", "text": "hello"})
    session._page.keyboard.type.assert_called_once_with("hello")

    await session.handle_input({"type": "keydown", "key": "Enter"})
    session._page.keyboard.press.assert_called_once_with("Enter")

    await session.handle_input({"type": "scroll", "deltaX": 0, "deltaY": 120})
    session._page.mouse.wheel.assert_called_once_with(0, 120)


@needs_playwright
@pytest.mark.asyncio
async def test_handle_input_noop_without_page():
    session = BrowserSession("sess_nop")
    session._page = None
    # Should not raise
    await session.handle_input({"type": "click", "x": 0, "y": 0})


@needs_playwright
@pytest.mark.asyncio
async def test_click_on_select_returns_select_open_and_stores_handle():
    """Clicking a native <select> should surface options instead of clicking."""
    session = BrowserSession("sess_select")
    session._page = AsyncMock()
    session._page.mouse = AsyncMock()

    el = AsyncMock()
    el.evaluate = AsyncMock(side_effect=[
        "SELECT",  # tagName probe
        [{"value": "1", "label": "FPTShop", "selected": True},
         {"value": "2", "label": "Long Châu", "selected": False}],  # options
    ])
    el.bounding_box = AsyncMock(return_value={"x": 10, "y": 20, "width": 100, "height": 30})
    handle = MagicMock()
    handle.as_element = MagicMock(return_value=el)
    session._page.evaluate_handle = AsyncMock(return_value=handle)

    reply = await session.handle_input({"type": "click", "x": 50, "y": 35})

    assert reply is not None
    assert reply["type"] == "select_open"
    assert reply["rect"] == {"x": 10, "y": 20, "width": 100, "height": 30}
    assert [o["label"] for o in reply["options"]] == ["FPTShop", "Long Châu"]
    # No real mouse click when a select is detected.
    session._page.mouse.click.assert_not_called()
    assert session._pending_select is el

    # Now choose an option: select_option applied, handle disposed + cleared.
    await session.handle_input({"type": "select_option", "value": "2"})
    el.select_option.assert_called_once_with(value="2")
    el.dispose.assert_called_once()
    assert session._pending_select is None


@needs_playwright
@pytest.mark.asyncio
async def test_click_on_select_without_box_falls_through_to_click():
    """A <select> with no bounding box (hidden) should fall back to a click."""
    session = BrowserSession("sess_select_hidden")
    session._page = AsyncMock()
    session._page.mouse = AsyncMock()

    el = AsyncMock()
    el.evaluate = AsyncMock(return_value="SELECT")
    el.bounding_box = AsyncMock(return_value=None)
    handle = MagicMock()
    handle.as_element = MagicMock(return_value=el)
    session._page.evaluate_handle = AsyncMock(return_value=handle)

    reply = await session.handle_input({"type": "click", "x": 5, "y": 6})

    assert reply is None
    session._page.mouse.click.assert_called_once_with(5, 6)
    assert session._pending_select is None


@needs_playwright
@pytest.mark.asyncio
async def test_capture_returns_storage_state():
    session = BrowserSession("sess_cap")
    mock_state = {"cookies": [{"name": "sid", "value": "abc"}], "origins": []}
    session._context = AsyncMock()
    session._context.storage_state = AsyncMock(return_value=mock_state)

    result = await session.capture()
    assert result == mock_state
    session._context.storage_state.assert_called_once()


@needs_playwright
@pytest.mark.asyncio
async def test_check_login_success_url_pattern():
    session = BrowserSession("sess_chk")
    session._page = MagicMock()
    session._page.url = "https://portal.fptshop.com/dashboard/home"
    session._context = AsyncMock()

    assert await session.check_login_success({"url_pattern": r"/dashboard"}) is True
    assert await session.check_login_success({"url_pattern": r"/admin"}) is False


@needs_playwright
@pytest.mark.asyncio
async def test_check_login_success_cookie():
    session = BrowserSession("sess_cookie")
    session._page = MagicMock()
    session._page.url = "https://example.com"
    session._context = AsyncMock()
    session._context.cookies = AsyncMock(return_value=[
        {"name": "auth_token", "value": "xyz"},
    ])

    assert await session.check_login_success({"cookie": "auth_token"}) is True
    assert await session.check_login_success({"cookie": "missing"}) is False
