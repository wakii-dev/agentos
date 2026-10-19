"""Tests for BrowserRecorder — Stage 2 D1."""
from __future__ import annotations

import json
from unittest.mock import AsyncMock, MagicMock, patch

import jsonschema
import pytest

from services.runtime.skill_types._schemas import RECORDED_STEP_SCHEMA, RECORDED_STEPS_ARRAY_SCHEMA
from services.runtime.recording_engine import BrowserRecorder, _make_description


@pytest.fixture
def mock_page():
    """Create a mock Playwright page."""
    page = AsyncMock()
    page.main_frame = MagicMock()
    page.on = MagicMock()
    page.context = MagicMock()
    page.context.on = MagicMock()
    page.expose_function = AsyncMock()
    page.add_init_script = AsyncMock()
    page.evaluate = AsyncMock()
    return page


@pytest.fixture
def recorder(mock_page):
    return BrowserRecorder(
        mock_page,
        recording_id="rec_test123",
        tenant_id="tenant_a",
        worker_id="worker_abc",
    )


@pytest.mark.asyncio
async def test_start_registers_handlers(recorder, mock_page):
    await recorder.start()
    assert mock_page.on.call_count == 2
    calls = [c[0][0] for c in mock_page.on.call_args_list]
    assert "framenavigated" in calls
    assert "download" in calls
    mock_page.expose_function.assert_called_once()
    mock_page.add_init_script.assert_called_once()


@pytest.mark.asyncio
async def test_start_records_initial_navigate(mock_page):
    # The user is often already on the (authenticated) target page when recording
    # begins → no framenavigated fires. start() must capture the current URL as
    # the first navigate step so replay opens the right page before step 0.
    mock_page.url = "https://hoadondientu.gdt.gov.vn/home"
    rec = BrowserRecorder(mock_page, recording_id="r", tenant_id="t", worker_id="a")
    await rec.start()
    assert len(rec._steps) == 1
    assert rec._steps[0]["action"] == "navigate"
    assert rec._steps[0]["url"] == "https://hoadondientu.gdt.gov.vn/home"
    assert rec._steps[0]["seq"] == 0


@pytest.mark.asyncio
async def test_start_skips_blank_initial_navigate(mock_page):
    mock_page.url = "about:blank"
    rec = BrowserRecorder(mock_page, recording_id="r", tenant_id="t", worker_id="a")
    await rec.start()
    assert rec._steps == []


@pytest.mark.asyncio
async def test_on_navigate_captures_step(recorder, mock_page):
    await recorder.start()
    # Simulate navigation
    frame = MagicMock()
    frame.url = "https://portal.example.com/dashboard"
    mock_page.main_frame = frame
    recorder._on_navigate(frame)
    assert len(recorder._steps) == 1
    step = recorder._steps[0]
    assert step["action"] == "navigate"
    assert step["url"] == "https://portal.example.com/dashboard"
    assert "Chuyển hướng tới" in step["description_auto"]


@pytest.mark.asyncio
async def test_on_navigate_ignores_non_main_frame(recorder, mock_page):
    await recorder.start()
    other_frame = MagicMock()
    other_frame.url = "https://ads.example.com"
    recorder._on_navigate(other_frame)
    assert len(recorder._steps) == 0


@pytest.mark.asyncio
async def test_on_download_captures_step(recorder, mock_page):
    await recorder.start()
    download = MagicMock()
    download.suggested_filename = "invoice_2026.pdf"
    recorder._on_download(download)
    assert len(recorder._steps) == 1
    step = recorder._steps[0]
    assert step["action"] == "download"
    assert step["filename_pattern"] == "invoice_2026.pdf"
    assert "Tải xuống" in step["description_auto"]


@pytest.mark.asyncio
async def test_on_js_step_click(recorder, mock_page):
    await recorder.start()
    step_data = json.dumps({
        "action": "click",
        "selectors": [
            {"strategy": "data-testid", "value": "login-btn"},
            {"strategy": "text", "value": "Đăng nhập"},
        ],
        "value": None,
        "sensitive": False,
    })
    await recorder._on_js_step(step_data)
    assert len(recorder._steps) == 1
    step = recorder._steps[0]
    assert step["action"] == "click"
    assert "Click nút" in step["description_auto"]


@pytest.mark.asyncio
async def test_on_js_step_input_sensitive(recorder, mock_page):
    await recorder.start()
    step_data = json.dumps({
        "action": "input",
        "selectors": [{"strategy": "aria-label", "value": "Mật khẩu"}],
        "value": None,
        "sensitive": True,
    })
    await recorder._on_js_step(step_data)
    step = recorder._steps[0]
    assert step["sensitive"] is True
    assert step["value"] is None


@pytest.mark.asyncio
async def test_on_js_step_filters_noise(recorder, mock_page):
    await recorder.start()
    for action in ("hover", "focus", "scroll", "mousemove"):
        await recorder._on_js_step(json.dumps({
            "action": action, "selectors": [], "value": None, "sensitive": False,
        }))
    assert len(recorder._steps) == 0


@pytest.mark.asyncio
async def test_stop_renumbers_and_validates(recorder, mock_page):
    await recorder.start()
    # Add some steps manually
    recorder._steps = [
        {"action": "navigate", "selectors": [], "url": "https://x.com", "value": None, "sensitive": False, "description_auto": "Nav"},
        {"action": "click", "selectors": [{"strategy": "text", "value": "OK"}], "value": None, "sensitive": False, "description_auto": "Click"},
        {"action": "input", "selectors": [{"strategy": "css", "value": "#user"}], "value": "admin", "sensitive": False, "description_auto": "Input"},
    ]
    steps = await recorder.stop()
    assert len(steps) == 3
    assert steps[0]["seq"] == 0
    assert steps[1]["seq"] == 1
    assert steps[2]["seq"] == 2
    # Validate against schema
    jsonschema.validate(steps, RECORDED_STEPS_ARRAY_SCHEMA)


@pytest.mark.asyncio
async def test_stop_validates_schema(recorder, mock_page):
    await recorder.start()
    recorder._steps = [
        {"action": "click", "selectors": [{"strategy": "text", "value": "Go"}], "value": None, "sensitive": False, "description_auto": "Click"},
    ]
    steps = await recorder.stop()
    for step in steps:
        jsonschema.validate(step, RECORDED_STEP_SCHEMA)


def test_make_description_vietnamese():
    assert "Click nút" in _make_description("click", "Đăng nhập", None)
    assert "Nhập vào trường" in _make_description("input", "Email", "test@x.com")
    assert "Chọn giá trị" in _make_description("select", "Loại", "A")
    assert "Chuyển hướng" in _make_description("navigate", "example.com", None)
    assert "Tải xuống" in _make_description("download", "file.pdf", None)
