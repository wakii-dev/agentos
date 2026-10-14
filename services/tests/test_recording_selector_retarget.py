"""Browser test for the recorder's click retargeting.

Regression for the recording-replay failure where clicking an SVG icon produced
a bare 'svg'/'path' CSS selector (replay then failed at step 0, "selector not
found"). The recorder must retarget the click to the nearest actionable /
identifiable ancestor (button/a/[role]/[data-testid]/[aria-label]/…).

Injects the REAL _RECORDER_JS into a headless chromium page and asserts the
captured selectors.
"""
from __future__ import annotations

import importlib.util
import json

import pytest

from services.runtime.recording_engine import _RECORDER_JS

_HAS_PLAYWRIGHT = importlib.util.find_spec("playwright") is not None

# Launches a REAL headless chromium → needs the browser BINARY. Mark `real` (like
# test_browser_download_e2e) so the `-m 'not real'` default excludes it from the
# be-checks DB-free subset, which installs the package but not the chromium binary.
pytestmark = [pytest.mark.real, pytest.mark.skipif(not _HAS_PLAYWRIGHT, reason="playwright not installed")]


async def _capture_click(html: str, click_selector: str) -> list[dict]:
    from playwright.async_api import async_playwright
    steps: list[dict] = []
    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=True)
        try:
            page = await browser.new_page()
            await page.expose_function("__agentopsRecordStep", lambda raw: steps.append(json.loads(raw)))
            await page.set_content(html)
            await page.evaluate(_RECORDER_JS)
            # dispatch_event fires a real click on the element directly — the
            # document capture-phase listener catches it with e.target = the
            # element, exercising the retarget logic without pointer-interception
            # actionability checks (the SVG icon is tiny/overlapped).
            await page.dispatch_event(click_selector, "click")
            await page.wait_for_timeout(100)
        finally:
            await browser.close()
    return steps


@pytest.mark.asyncio
async def test_icon_click_retargets_to_button_aria_label():
    # Click the deepest element (the <path>) inside a button — the recorder must
    # capture the button's aria-label, not a bare 'path'/'svg' tag.
    steps = await _capture_click(
        '<button aria-label="Tải file"><svg viewBox="0 0 10 10"><path d="M0 0h10v10H0z"/></svg></button>',
        "path",
    )
    assert steps, "no step captured"
    strategies = {s["strategy"]: s["value"] for s in steps[-1]["selectors"]}
    assert strategies.get("aria-label") == "Tải file"
    assert strategies.get("css") not in ("path", "svg"), strategies


@pytest.mark.asyncio
async def test_icon_click_retargets_to_data_testid_ancestor():
    steps = await _capture_click(
        '<button data-testid="download-btn"><svg><path d="M0 0"/></svg></button>',
        "path",
    )
    assert steps
    strategies = {s["strategy"]: s["value"] for s in steps[-1]["selectors"]}
    assert strategies.get("data-testid") == "download-btn"
    assert strategies.get("css") not in ("path", "svg"), strategies


@pytest.mark.asyncio
async def test_direct_button_click_still_captured():
    # Regression: a normal element click is unaffected by retargeting.
    steps = await _capture_click(
        '<button aria-label="Đăng nhập">Đăng nhập</button>',
        "button",
    )
    assert steps
    strategies = {s["strategy"]: s["value"] for s in steps[-1]["selectors"]}
    assert strategies.get("aria-label") == "Đăng nhập"
