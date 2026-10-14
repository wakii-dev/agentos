"""Recorder/replay hardening tests (general portal-replay robustness):

1. Unique CSS selectors — a class-less <a> or a toolbar of identically-classed
   icon buttons must yield a DOCUMENT-UNIQUE selector, not a bare tag / shared
   class chain that resolves to many nodes.
2. Checkbox/radio toggles recorded as a click on the visible control (not an
   input-fill the replay can't apply) — enables table row-selection capture.
3. Download steps capture the triggering click's selectors (recorder), and a
   selector-less download still replays by waiting for the triggered file.

Browser tests inject the real _RECORDER_JS / run the real replay() in headless
chromium.
"""
from __future__ import annotations

import importlib.util
import json
from types import SimpleNamespace

import pytest

from services.runtime.recording_engine import _RECORDER_JS, BrowserRecorder

_HAS_PLAYWRIGHT = importlib.util.find_spec("playwright") is not None
pw = pytest.mark.skipif(not _HAS_PLAYWRIGHT, reason="playwright not installed")
# Every test here launches a REAL headless chromium → mark the module `real` so the
# `-m 'not real'` default excludes it from the be-checks DB-free subset (the image has
# the playwright package but not the chromium binary). Mirrors test_browser_download_e2e.
pytestmark = pytest.mark.real


def _css(step: dict) -> str:
    for s in step.get("selectors") or []:
        if s.get("strategy") == "css":
            return s["value"]
    return ""


# ── 1. Unique selectors ───────────────────────────────────────────────────────
@pw
@pytest.mark.asyncio
async def test_unique_selector_among_same_class_icon_buttons():
    from playwright.async_api import async_playwright
    steps: list[dict] = []
    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=True)
        try:
            page = await browser.new_page()
            await page.expose_function("__agentopsRecordStep", lambda raw: steps.append(json.loads(raw)))
            # 4 icon-only buttons sharing a class (mirrors CQT export toolbar)
            await page.set_content(
                '<div id="bar">'
                '<button class="ic"></button><button class="ic"></button>'
                '<button class="ic"></button><button class="ic"></button>'
                '</div>'
            )
            await page.evaluate(_RECORDER_JS)
            await page.locator("button.ic").nth(2).click()  # the 3rd button
            await page.wait_for_timeout(100)
            css = _css([s for s in steps if s.get("action") == "click"][-1])
            # selector must be document-unique AND point at the clicked (3rd) button
            verdict = await page.evaluate(
                "(sel) => { const e = document.querySelectorAll(sel);"
                " return e.length === 1 && e[0] === document.querySelectorAll('button.ic')[2]; }",
                css,
            )
        finally:
            await browser.close()
    assert verdict, f"selector not unique/correct: {css!r}"


@pw
@pytest.mark.asyncio
async def test_unique_selector_for_classless_anchor():
    from playwright.async_api import async_playwright
    steps: list[dict] = []
    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=True)
        try:
            page = await browser.new_page()
            await page.expose_function("__agentopsRecordStep", lambda raw: steps.append(json.loads(raw)))
            # several class-less anchors with identical text — old code emitted
            # a bare "a" selector that matched all of them
            await page.set_content(
                '<ul><li><a>x</a></li><li><a>x</a></li><li><a>x</a></li></ul>'
            )
            await page.evaluate(_RECORDER_JS)
            await page.locator("a").nth(1).click()
            await page.wait_for_timeout(100)
            css = _css([s for s in steps if s.get("action") == "click"][-1])
            assert css != "a", "selector is still a bare tag"
            count = await page.evaluate("(sel) => document.querySelectorAll(sel).length", css)
        finally:
            await browser.close()
    assert count == 1, f"selector {css!r} matched {count} nodes"


# ── 2. Checkbox capture ────────────────────────────────────────────────────────
@pw
@pytest.mark.asyncio
async def test_checkbox_recorded_as_toggle_not_input():
    from playwright.async_api import async_playwright
    steps: list[dict] = []
    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=True)
        try:
            page = await browser.new_page()
            await page.expose_function("__agentopsRecordStep", lambda raw: steps.append(json.loads(raw)))
            # ant-design style: real input hidden inside a styled wrapper label
            await page.set_content(
                '<label class="ant-checkbox-wrapper">'
                '<span class="ant-checkbox"><input type="checkbox" class="ant-checkbox-input"></span>'
                '<span>Chọn dòng</span></label>'
            )
            await page.evaluate(_RECORDER_JS)
            await page.check("input")  # toggles + fires change
            await page.wait_for_timeout(100)
        finally:
            await browser.close()
    # No brittle input-fill step for the checkbox
    fills = [s for s in steps if s.get("action") == "input"]
    assert not fills, f"checkbox recorded as input-fill: {steps}"
    toggles = [s for s in steps if s.get("action") == "click" and "toggle" in (s.get("tags") or [])]
    assert toggles, f"no toggle step captured: {steps}"
    # the toggle targets the visible wrapper, not the hidden input
    assert "ant-checkbox-wrapper" in _css(toggles[-1])


# ── 3. Download trigger capture (recorder, Python-level) ───────────────────────
def _recorder() -> BrowserRecorder:
    return BrowserRecorder(SimpleNamespace(context=None),
                           recording_id="r", tenant_id="t", agent_id="a")


def test_download_merges_preceding_click():
    rec = _recorder()
    rec._record({"action": "click", "selectors": [{"strategy": "css", "value": "a.dl"}], "value": None})
    rec._on_download(SimpleNamespace(suggested_filename="report.xlsx"))
    assert len(rec._steps) == 1, "trigger click should be subsumed by the download step"
    dl = rec._steps[-1]
    assert dl["action"] == "download"
    assert dl["selectors"] == [{"strategy": "css", "value": "a.dl"}]
    assert dl["filename_pattern"] == "report.xlsx"
    assert dl.get("tags") == []


def test_download_keeps_empty_when_no_trigger_click():
    rec = _recorder()
    rec._record({"action": "navigate", "selectors": [], "url": "https://x", "value": None})
    rec._on_download(SimpleNamespace(suggested_filename="data.xml"))
    assert len(rec._steps) == 2, "navigate must not be popped"
    dl = rec._steps[-1]
    assert dl["selectors"] == []
    assert "likely_download" in (dl.get("tags") or [])


# ── 4. Replay: selector-less download waits for the triggered file ─────────────
@pw
@pytest.mark.asyncio
async def test_replay_selectorless_download_waits_for_trigger():
    from playwright.async_api import async_playwright
    from services.runtime.replay_engine import replay
    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=True)
        try:
            ctx = await browser.new_context(accept_downloads=True)
            page = await ctx.new_page()
            await page.set_content(
                '<a id="dl" href="data:application/octet-stream;base64,aGVsbG8=" download="f.bin">DL</a>'
            )
            steps = [
                {"seq": 0, "action": "click", "selectors": [{"strategy": "css", "value": "#dl"}], "value": None, "timeout_seconds": 5},
                {"seq": 1, "action": "download", "selectors": [], "value": None, "timeout_seconds": 5},
            ]
            result = await replay(page, steps)
        finally:
            await browser.close()
    assert result.status == "success", result.error
    assert result.steps_completed == 2
    assert result.downloads and result.downloads[0]["filename"] == "f.bin"


@pw
@pytest.mark.asyncio
async def test_selector_download_not_reconsumed_by_later_selectorless():
    """A download consumed by the selector path (expect_download) ALSO fires the
    global page.on('download') handler, landing in download_queue. A *later*
    selector-less download step must NOT pop that already-consumed file — it
    must wait for and pop its OWN triggered file. Reproduces the cross-step
    double-consume hazard flagged in the recorder-hardening review."""
    from playwright.async_api import async_playwright
    from services.runtime.replay_engine import replay
    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=True)
        try:
            ctx = await browser.new_context(accept_downloads=True)
            page = await ctx.new_page()
            await page.set_content(
                '<a id="dl1" href="data:application/octet-stream;base64,YQ==" download="first.bin">A</a>'
                '<a id="dl2" href="data:application/octet-stream;base64,YmI=" download="second.bin">B</a>'
            )
            steps = [
                # Selector-path download (merged trigger) — uses expect_download.
                {"seq": 0, "action": "download", "selectors": [{"strategy": "css", "value": "#dl1"}], "value": None, "timeout_seconds": 5},
                # Trigger for the second download.
                {"seq": 1, "action": "click", "selectors": [{"strategy": "css", "value": "#dl2"}], "value": None, "timeout_seconds": 5},
                # Selector-less download — must pop SECOND file, not the consumed first.
                {"seq": 2, "action": "download", "selectors": [], "value": None, "timeout_seconds": 5},
            ]
            result = await replay(page, steps)
        finally:
            await browser.close()
    assert result.status == "success", result.error
    assert result.steps_completed == 3
    names = [d["filename"] for d in result.downloads]
    assert names == ["first.bin", "second.bin"], f"wrong/duplicated downloads: {names}"


# ── 5. Replay rescues a transient-anchor (JS-created) download via the queue ──
@pw
@pytest.mark.asyncio
async def test_replay_download_transient_anchor_rescued_by_queue():
    """The CQT pattern: clicking the export button makes the page create a temp
    <a download>, click it, and remove it. The recorded download step's selector
    (body > a) is gone by replay time, but the file already fired from the
    button click — replay must recover it from the queue."""
    from playwright.async_api import async_playwright
    from services.runtime.replay_engine import replay
    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=True)
        try:
            ctx = await browser.new_context(accept_downloads=True)
            page = await ctx.new_page()
            await page.set_content('<button id="exp">Export</button>')
            await page.evaluate(
                "() => document.getElementById('exp').addEventListener('click', () => {"
                " const a = document.createElement('a');"
                " a.href = 'data:application/octet-stream;base64,aGVsbG8=';"
                " a.download = 'r.bin'; document.body.appendChild(a); a.click(); a.remove(); })"
            )
            steps = [
                {"seq": 0, "action": "click", "selectors": [{"strategy": "css", "value": "#exp"}], "value": None, "timeout_seconds": 5},
                # trigger captured as the now-removed transient anchor
                {"seq": 1, "action": "download", "selectors": [{"strategy": "css", "value": "body > a"}], "value": None, "timeout_seconds": 5},
            ]
            result = await replay(page, steps)
        finally:
            await browser.close()
    assert result.status == "success", result.error
    assert result.steps_completed == 2
    assert result.downloads and result.downloads[0]["filename"] == "r.bin"
