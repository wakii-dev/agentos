"""Browser tests for general date-picker capture in the recorder.

Date pickers are recorded by capturing the input VALUE (dynamic), not the
calendar-cell clicks (picker mechanics that don't replay). Injects the real
_RECORDER_JS into headless chromium.
"""
from __future__ import annotations

import importlib.util
import json

import pytest

from services.runtime.recording_engine import _RECORDER_JS

_HAS_PLAYWRIGHT = importlib.util.find_spec("playwright") is not None
# These launch a REAL headless chromium, so they need the browser BINARY (not just the
# playwright package). The be-checks DB-free image installs the package but never runs
# `playwright install`, so a package-only skip let them reach p.chromium.launch() and
# fail with "Executable doesn't exist". Mark `real` (like test_browser_download_e2e) so
# the repo's `-m 'not real'` default excludes them from be-checks; they run in a
# real-/browser-provisioned job or locally. The package-skip still guards that case.
pytestmark = [pytest.mark.real, pytest.mark.skipif(not _HAS_PLAYWRIGHT, reason="playwright not installed")]


@pytest.mark.asyncio
async def test_date_input_change_captured_as_dynamic():
    from playwright.async_api import async_playwright
    steps: list[dict] = []
    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=True)
        try:
            page = await browser.new_page()
            await page.expose_function("__agentopsRecordStep", lambda raw: steps.append(json.loads(raw)))
            await page.set_content('<input class="ant-calendar-picker-input ant-input" placeholder="dd/mm/yyyy">')
            await page.evaluate(_RECORDER_JS)
            await page.fill("input", "01/05/2026")
            await page.dispatch_event("input", "change")
            await page.wait_for_timeout(100)
        finally:
            await browser.close()
    date_steps = [s for s in steps if "date_field" in (s.get("tags") or [])]
    assert date_steps, steps
    ds = date_steps[-1]
    assert ds["action"] == "input"
    assert ds["value"] == "01/05/2026"
    assert ds["dynamic"] is True


@pytest.mark.asyncio
async def test_calendar_popup_click_suppressed_and_value_captured():
    from playwright.async_api import async_playwright
    steps: list[dict] = []
    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=True)
        try:
            page = await browser.new_page()
            await page.expose_function("__agentopsRecordStep", lambda raw: steps.append(json.loads(raw)))
            await page.set_content(
                '<input id="d" class="ant-calendar-picker-input" placeholder="dd/mm/yyyy">'
                '<div class="ant-calendar"><div class="cell" id="c29">29</div></div>'
            )
            await page.evaluate(_RECORDER_JS)
            await page.focus("#d")  # sets __lastDateInput
            # the widget commits the value into the bound input on cell click
            await page.evaluate(
                "document.getElementById('c29').addEventListener('click',"
                " () => { document.getElementById('d').value = '29/05/2026'; })"
            )
            await page.dispatch_event("#c29", "click")  # click inside .ant-calendar popup
            await page.wait_for_timeout(250)  # > the 80ms deferred capture
        finally:
            await browser.close()
    # the calendar-cell click must NOT be recorded as a brittle click step
    cell_clicks = [
        s for s in steps
        if s.get("action") == "click"
        and any((sel.get("value") or "").endswith("29") for sel in (s.get("selectors") or []))
    ]
    assert not cell_clicks, f"calendar cell click leaked: {steps}"
    # the date VALUE must be captured as a dynamic date_field step
    date_steps = [s for s in steps if "date_field" in (s.get("tags") or [])]
    assert date_steps, steps
    assert date_steps[-1]["value"] == "29/05/2026"


@pytest.mark.asyncio
async def test_telerik_radpicker_wrapper_input_captured():
    """Telerik RadDatePicker (classic aspx, e.g. the BI portal): the visible input
    sits inside the `.RadPicker` WRAPPER while the popup is a separate `.RadCalendar`.
    Matching `.RadPicker` as a popup made recordDate() skip the trigger input → the
    picked date vanished (0 date steps). The value must now be captured."""
    from playwright.async_api import async_playwright
    steps: list[dict] = []
    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=True)
        try:
            page = await browser.new_page()
            await page.expose_function("__agentopsRecordStep", lambda raw: steps.append(json.loads(raw)))
            await page.set_content(
                '<span class="RadPicker"><input id="ctl00_dpFrom_dateInput" class="riTextBox" type="text"></span>'
                '<div class="RadCalendar"><a id="cell" href="#">15</a></div>'
            )
            await page.evaluate(_RECORDER_JS)
            await page.focus("#ctl00_dpFrom_dateInput")  # sets __lastDateInput
            await page.evaluate(
                "document.getElementById('cell').addEventListener('click', () => {"
                " const i=document.getElementById('ctl00_dpFrom_dateInput');"
                " i.value='15/06/2026'; i.dispatchEvent(new Event('change',{bubbles:true})); })"
            )
            await page.dispatch_event("#cell", "click")  # inside .RadCalendar popup
            await page.wait_for_timeout(250)
        finally:
            await browser.close()
    date_steps = [s for s in steps if "date_field" in (s.get("tags") or [])]
    assert date_steps, steps
    assert date_steps[-1]["value"] == "15/06/2026"


@pytest.mark.asyncio
async def test_value_based_date_capture_for_unrecognised_field():
    """A field whose id/class/name don't match the date heuristics but whose VALUE
    looks like a date is still captured (classic aspx field names vary wildly)."""
    from playwright.async_api import async_playwright
    steps: list[dict] = []
    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=True)
        try:
            page = await browser.new_page()
            await page.expose_function("__agentopsRecordStep", lambda raw: steps.append(json.loads(raw)))
            await page.set_content('<input id="ctl00_x9q" class="riTextBox" type="text">')
            await page.evaluate(_RECORDER_JS)
            await page.fill("#ctl00_x9q", "10/06/2026")
            await page.dispatch_event("#ctl00_x9q", "change")
            await page.wait_for_timeout(100)
        finally:
            await browser.close()
    date_steps = [s for s in steps if "date_field" in (s.get("tags") or [])]
    assert date_steps, steps
    assert date_steps[-1]["value"] == "10/06/2026"
    assert date_steps[-1]["dynamic"] is True


@pytest.mark.asyncio
async def test_hidden_date_mirror_not_captured():
    """A hidden ISO date mirror (Telerik keeps `cbo_fromDate`=2026-06-03 beside the
    visible `cbo_fromDate_dateInput`=03/06/2026) must NOT be recorded — only the visible
    field. Otherwise each picker yields a duplicate date_field."""
    from playwright.async_api import async_playwright
    steps: list[dict] = []
    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=True)
        try:
            page = await browser.new_page()
            await page.expose_function("__agentopsRecordStep", lambda raw: steps.append(json.loads(raw)))
            await page.set_content(
                '<input id="cbo_fromDate_dateInput" class="riTextBox" type="text">'
                '<input id="cbo_fromDate" type="hidden" value="">'
            )
            await page.evaluate(_RECORDER_JS)
            await page.fill("#cbo_fromDate_dateInput", "03/06/2026")
            await page.dispatch_event("#cbo_fromDate_dateInput", "change")
            await page.evaluate(
                "const h=document.getElementById('cbo_fromDate'); h.value='2026-06-03';"
                " h.dispatchEvent(new Event('change',{bubbles:true}));"
            )
            await page.wait_for_timeout(120)
        finally:
            await browser.close()
    date_steps = [s for s in steps if "date_field" in (s.get("tags") or [])]
    assert len(date_steps) == 1, date_steps
    assert date_steps[0]["value"] == "03/06/2026"


@pytest.mark.asyncio
async def test_replay_set_date_readonly_picker_types_into_the_popup_input():
    """Ant-design v3: the trigger is readonly → typing must be routed to the popup input.

    REWRITTEN 2026-07-27 (TD-0121). The previous expectation was that the popup ends up
    holding exactly the injected value, which encoded a weaker contract than the production
    code needs and could not hold: the trigger is the AUTHORITY for whether a format
    committed (Ant shows a value in the box and then DISCARDS it on Enter if the format does
    not parse — the ``report_frt`` incident), so the loop must keep trying formats even when
    a candidate is visible in the popup. This synthetic DOM has no Ant behaviour at all, so
    nothing ever commits.

    What matters, and is asserted here:
      * typing was ROUTED to the popup, not swallowed by the readonly trigger;
      * the clear works on THIS platform, so candidates never accumulate — the old
        ``Control+a`` was select-all on Linux but move-to-line-start on macOS, which produced
        ``2026/04/3030-04-20262026-04-3030/04/2026`` in the field;
      * when nothing commits, the field is left EMPTY rather than holding a rejected string,
        because a portal date field carrying an unparsed value is silent-wrong input;
      * the caller is told nothing committed, so it can fail loud.
    """
    from playwright.async_api import async_playwright

    from services.runtime.replay_engine import _date_candidates, _set_date_value

    typed: list[str] = []
    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=True)
        try:
            page = await browser.new_page()
            await page.set_content(
                '<input id="trigger" readonly class="ant-calendar-picker-input" value="">'
                '<div class="ant-calendar-picker-container" style="display:none">'
                '<input class="ant-calendar-input"></div>'
                '<script>document.getElementById("trigger").addEventListener("click",'
                '()=>{document.querySelector(".ant-calendar-picker-container").style.display="block";});'
                'document.querySelector(".ant-calendar-input").addEventListener("keyup",'
                'e=>{window.__seen=(window.__seen||[]);'
                'window.__seen.push(e.target.value);});</script>'
            )
            committed, fmt = await _set_date_value(
                page, page.locator("#trigger"), "30/04/2026", 5000
            )
            popup_val = await page.locator(".ant-calendar-input").input_value()
            typed = await page.evaluate("window.__seen || []")
        finally:
            await browser.close()

    # Routed: the popup input received keystrokes (the readonly trigger cannot be typed into).
    assert typed, "typing was not routed to the popup input"
    # No accumulation: every observed intermediate value is a prefix of a single candidate,
    # never a concatenation of two. This is the actual regression guard.
    candidates = {cand for _fmt, cand in _date_candidates("30/04/2026", None)}
    for value in typed:
        assert any(cand.startswith(value) for cand in candidates), (
            f"{value!r} is not a prefix of any single candidate — the field accumulated"
        )
    # Nothing could commit in a DOM with no Ant, so no residue is left behind…
    assert popup_val == ""
    # …and the caller is told, so it fails loud instead of submitting a bad date.
    assert committed == "" and fmt is None


@pytest.mark.asyncio
async def test_replay_set_date_stops_at_the_first_format_the_picker_accepts():
    """The TRIGGER is the authority, and a committing format ends the loop (TD-0121).

    A stand-in for Ant: pressing Enter in the popup mirrors the value to the readonly trigger
    ONLY when it matches ``dd/mm/yyyy`` — the same shape of gate that caused ``report_frt``
    (a value typed in the wrong format shows in the box and is then discarded). The injected
    value is already in that format, so the FIRST candidate must commit and no further format
    may be typed.
    """
    from playwright.async_api import async_playwright

    from services.runtime.replay_engine import _set_date_value

    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=True)
        try:
            page = await browser.new_page()
            await page.set_content(
                '<input id="trigger" readonly class="ant-calendar-picker-input" value="">'
                '<div class="ant-calendar-picker-container" style="display:none">'
                '<input class="ant-calendar-input"></div>'
                '<script>'
                'window.__typed=[];'
                'document.getElementById("trigger").addEventListener("click",'
                '()=>{document.querySelector(".ant-calendar-picker-container").style.display="block";});'
                'const pop=document.querySelector(".ant-calendar-input");'
                'pop.addEventListener("keydown",e=>{if(e.key!=="Enter")return;'
                'window.__typed.push(pop.value);'
                'if(/^\\d{2}\\/\\d{2}\\/\\d{4}$/.test(pop.value))'
                '{document.getElementById("trigger").value=pop.value;}'
                'else{pop.value="";}});'
                '</script>'
            )
            committed, fmt = await _set_date_value(
                page, page.locator("#trigger"), "30/04/2026", 5000
            )
            attempts = await page.evaluate("window.__typed")
        finally:
            await browser.close()

    assert committed == "30/04/2026"
    # None == "the value was used as injected", not "no format worked".
    assert fmt is None
    assert attempts == ["30/04/2026"], f"the loop kept going after a commit: {attempts}"


@pytest.mark.asyncio
async def test_replay_set_date_editable_fills_directly():
    from playwright.async_api import async_playwright
    from services.runtime.replay_engine import _set_date_value
    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=True)
        try:
            page = await browser.new_page()
            await page.set_content('<input id="d" type="text" class="date-input">')
            await _set_date_value(page, page.locator("#d"), "01/05/2026", 5000)
            val = await page.locator("#d").input_value()
        finally:
            await browser.close()
    assert val == "01/05/2026"
