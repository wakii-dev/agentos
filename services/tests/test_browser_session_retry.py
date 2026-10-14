"""Unit tests for BrowserSession blank-page detection + auto-refresh retry.

These tests mock Playwright entirely — we only verify the orchestration
logic in BrowserSession._goto_with_retry / _is_page_blank, not the real
Chromium behaviour.
"""
from __future__ import annotations

import asyncio
from unittest.mock import AsyncMock, MagicMock

import pytest

from services.runtime.browser_session import BrowserSession


@pytest.mark.asyncio
async def test_is_page_blank_true_for_empty_body():
    sess = BrowserSession("sess_test_blank_1")
    sess._page = MagicMock()
    sess._page.evaluate = AsyncMock(return_value={
        "textLen": 0,
        "descendantCount": 1,
        "imgCount": 0,
        "inputCount": 0,
        "scrollHeight": 0,
    })
    assert await sess._is_page_blank() is True


@pytest.mark.asyncio
async def test_is_page_blank_false_for_real_page():
    sess = BrowserSession("sess_test_blank_2")
    sess._page = MagicMock()
    sess._page.evaluate = AsyncMock(return_value={
        "textLen": 1234,
        "descendantCount": 250,
        "imgCount": 5,
        "inputCount": 12,
        "scrollHeight": 2400,
    })
    assert await sess._is_page_blank() is False


@pytest.mark.asyncio
async def test_is_page_blank_missing_body():
    sess = BrowserSession("sess_test_blank_3")
    sess._page = MagicMock()
    sess._page.evaluate = AsyncMock(return_value={"noBody": True})
    assert await sess._is_page_blank() is True


@pytest.mark.asyncio
async def test_goto_retries_until_page_renders():
    """First two attempts are blank, third succeeds — verify reloads happen."""
    sess = BrowserSession("sess_test_retry_1")
    sess._page = MagicMock()
    sess._page.goto = AsyncMock()
    sess._page.wait_for_load_state = AsyncMock()
    # _is_page_blank: blank, blank, then OK on third call
    blank_responses = [
        {"textLen": 0, "descendantCount": 1, "imgCount": 0, "inputCount": 0, "scrollHeight": 0},
        {"textLen": 5, "descendantCount": 2, "imgCount": 0, "inputCount": 0, "scrollHeight": 50},
        {"textLen": 800, "descendantCount": 60, "imgCount": 2, "inputCount": 4, "scrollHeight": 1200},
    ]
    sess._page.evaluate = AsyncMock(side_effect=blank_responses)

    # Patch asyncio.sleep to be instant in the test loop
    import services.runtime.browser_session as bs_mod
    orig_sleep = bs_mod.asyncio.sleep
    bs_mod.asyncio.sleep = AsyncMock(return_value=None)
    try:
        await sess._goto_with_retry("https://example.com", max_attempts=3)
    finally:
        bs_mod.asyncio.sleep = orig_sleep

    assert sess._page.goto.await_count == 3, "expected 3 navigation attempts"


@pytest.mark.asyncio
async def test_goto_gives_up_after_max_attempts():
    """All attempts blank — log error but don't raise (caller may still proceed)."""
    sess = BrowserSession("sess_test_retry_2")
    sess._page = MagicMock()
    sess._page.goto = AsyncMock()
    sess._page.wait_for_load_state = AsyncMock()
    sess._page.evaluate = AsyncMock(return_value={
        "textLen": 0, "descendantCount": 0, "imgCount": 0, "inputCount": 0, "scrollHeight": 0,
    })

    import services.runtime.browser_session as bs_mod
    orig_sleep = bs_mod.asyncio.sleep
    bs_mod.asyncio.sleep = AsyncMock(return_value=None)
    try:
        # Should not raise — falls through after exhausting attempts
        await sess._goto_with_retry("https://example.com", max_attempts=3)
    finally:
        bs_mod.asyncio.sleep = orig_sleep

    assert sess._page.goto.await_count == 3


@pytest.mark.asyncio
async def test_goto_raises_when_navigation_always_fails():
    """Every goto attempt ERRORS (invalid URL / unreachable / timeout) — no page ever
    loaded, so _goto_with_retry FAILS LOUD with BrowserNavigationError instead of
    swallowing it. Swallowing previously left the caller with a blank browser and the
    user staring at a silent "stuck" screen; the recording/replay start now maps this
    to a clear 422 the FE renders. (Contrast test_goto_gives_up_after_max_attempts:
    the BLANK-but-LOADED case stays lenient — goto succeeded, so no raise.)"""
    from services.runtime.browser_session import BrowserNavigationError

    sess = BrowserSession("sess_test_retry_navfail")
    sess._page = MagicMock()
    sess._page.goto = AsyncMock(
        side_effect=Exception("Page.goto: Cannot navigate to invalid URL")
    )
    sess._page.wait_for_load_state = AsyncMock()
    sess._page.evaluate = AsyncMock()

    import services.runtime.browser_session as bs_mod
    orig_sleep = bs_mod.asyncio.sleep
    bs_mod.asyncio.sleep = AsyncMock(return_value=None)
    try:
        with pytest.raises(BrowserNavigationError) as ei:
            await sess._goto_with_retry("report.frt.vn", max_attempts=3)
    finally:
        bs_mod.asyncio.sleep = orig_sleep

    assert sess._page.goto.await_count == 3, "all attempts should be tried before raising"
    assert ei.value.url == "report.frt.vn"
    assert "invalid URL" in ei.value.reason
