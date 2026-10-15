"""Tests for Stage 3: Human-in-loop (D7) + Multi-tab (D10).

Tests:
- create_task + wait_for_task + complete_task flow
- Timeout behavior
- Multi-tab recording captures new_page/close_page
- Multi-tab replay handles page_index
- Backward compat: old recordings without page_index replay on page 0
"""
from __future__ import annotations

import asyncio
import pytest
from unittest.mock import AsyncMock, MagicMock, patch


# ── D7: Human Inbox ─────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_create_and_complete_task():
    """create_task + wait_for_task + complete_task end-to-end."""
    from services.runtime.human_inbox import create_task, wait_for_task, complete_task

    task_id = await create_task(
        task_type="otp_input",
        title="Enter OTP",
        description="Check your phone",
        input_fields=[{"name": "otp", "label": "OTP Code", "type": "text", "required": True}],
        timeout_seconds=5,
        tenant_id="t1",
        worker_id="a1",
    )
    assert task_id.startswith("htask_")

    # Complete in background after short delay
    async def _complete_later():
        await asyncio.sleep(0.1)
        await complete_task(task_id, {"otp": "123456"}, "user1")

    asyncio.create_task(_complete_later())
    result = await wait_for_task(task_id, timeout_seconds=5)
    assert result == {"otp": "123456"}


@pytest.mark.asyncio
async def test_task_timeout():
    """wait_for_task raises TimeoutError when expired."""
    from services.runtime.human_inbox import create_task, wait_for_task

    task_id = await create_task(
        task_type="confirmation",
        title="Confirm",
        timeout_seconds=1,
        tenant_id="t1",
        worker_id="a1",
    )

    with pytest.raises(TimeoutError, match="expired"):
        await wait_for_task(task_id, timeout_seconds=0.2)


# ── D10: Multi-tab Schema ───────────────────────────────────────────────────

def test_schema_accepts_new_page_close_page():
    """Schema validates new_page and close_page actions with page_index."""
    import jsonschema
    from services.runtime.skill_types._schemas import RECORDED_STEPS_ARRAY_SCHEMA

    steps = [
        {"seq": 0, "action": "navigate", "url": "https://example.com", "page_index": 0},
        {"seq": 1, "action": "click", "selectors": [{"strategy": "css", "value": "#link"}], "page_index": 0},
        {"seq": 2, "action": "new_page", "url": "https://popup.com", "page_index": 1},
        {"seq": 3, "action": "click", "selectors": [{"strategy": "css", "value": "#btn"}], "page_index": 1},
        {"seq": 4, "action": "close_page", "page_index": 1},
    ]
    jsonschema.validate(steps, RECORDED_STEPS_ARRAY_SCHEMA)


def test_schema_backward_compat_no_page_index():
    """Old recordings without page_index still validate."""
    import jsonschema
    from services.runtime.skill_types._schemas import RECORDED_STEPS_ARRAY_SCHEMA

    steps = [
        {"seq": 0, "action": "navigate", "url": "https://example.com"},
        {"seq": 1, "action": "click", "selectors": [{"strategy": "css", "value": "#btn"}]},
    ]
    jsonschema.validate(steps, RECORDED_STEPS_ARRAY_SCHEMA)


# ── D10: Multi-tab Replay ────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_replay_multitab():
    """Replay handles new_page + actions on page_index 1 + close_page."""
    from services.runtime.replay_engine import replay

    # Mock main page and context
    main_page = AsyncMock()
    main_page.on = MagicMock()
    main_page.context = MagicMock()
    new_page_mock = AsyncMock()
    new_page_mock.on = MagicMock()

    # Simulate context.on("page", handler) capturing new pages
    page_handlers = []

    def capture_on(event, handler):
        if event == "page":
            page_handlers.append(handler)

    main_page.context.on = capture_on
    main_page.context.add_cookies = AsyncMock()

    # Mock locator resolution for clicks.
    # _pick_actionable calls count(), nth(i), is_visible(), is_enabled() — must
    # all be awaitable and return sensible values so the locator resolves.
    loc_mock = AsyncMock()
    loc_mock.wait_for = AsyncMock()
    loc_mock.click = AsyncMock()
    loc_mock.is_visible = AsyncMock(return_value=True)
    loc_mock.is_enabled = AsyncMock(return_value=True)

    loc_all_mock = AsyncMock()
    loc_all_mock.count = AsyncMock(return_value=1)
    loc_all_mock.nth = MagicMock(return_value=loc_mock)
    loc_all_mock.first = loc_mock

    main_page.get_by_test_id = MagicMock(return_value=loc_all_mock)
    new_page_mock.get_by_test_id = MagicMock(return_value=loc_all_mock)
    new_page_mock.wait_for_load_state = AsyncMock()
    new_page_mock.close = AsyncMock()

    steps = [
        {"seq": 0, "action": "navigate", "url": "https://example.com", "page_index": 0, "timeout_seconds": 5},
        {"seq": 1, "action": "new_page", "url": "https://popup.com", "page_index": 1, "timeout_seconds": 5},
        {"seq": 2, "action": "click", "selectors": [{"strategy": "data-testid", "value": "popup-btn"}], "page_index": 1, "timeout_seconds": 5},
        {"seq": 3, "action": "close_page", "page_index": 1, "timeout_seconds": 5},
    ]

    # Simulate new page appearing after replay starts
    async def inject_new_page():
        await asyncio.sleep(0.05)
        for h in page_handlers:
            h(new_page_mock)

    asyncio.create_task(inject_new_page())

    result = await replay(main_page, steps)
    assert result.status == "success"
    assert result.steps_completed == 4
    main_page.goto.assert_called_once()
    new_page_mock.close.assert_called_once()


@pytest.mark.asyncio
async def test_replay_backward_compat_no_page_index():
    """Old recordings without page_index default to main page (0)."""
    from services.runtime.replay_engine import replay

    main_page = AsyncMock()
    main_page.on = MagicMock()
    main_page.context = MagicMock()
    main_page.context.on = MagicMock()
    main_page.context.add_cookies = AsyncMock()

    steps = [
        {"seq": 0, "action": "navigate", "url": "https://example.com", "timeout_seconds": 5},
    ]

    result = await replay(main_page, steps)
    assert result.status == "success"
    assert result.steps_completed == 1
    # Navigation timeout is floored to the slow-portal nav floor (Settings
    # replay_nav_timeout_s = 180s) — a recorded short timeout is raised UP so slow
    # legacy aspx loads don't fail; never lowered.
    main_page.goto.assert_called_once_with("https://example.com", wait_until="domcontentloaded", timeout=180000)


@pytest.mark.asyncio
async def test_replay_nav_timeout_honors_higher_per_step():
    """A per-step timeout ABOVE the floor is kept (override-up), not capped."""
    from services.runtime.replay_engine import replay

    main_page = AsyncMock()
    main_page.on = MagicMock()
    main_page.context = MagicMock()
    main_page.context.on = MagicMock()
    main_page.context.add_cookies = AsyncMock()

    # 600s > nav floor (180s) → honored as-is.
    steps = [{"seq": 0, "action": "navigate", "url": "https://slow.example", "timeout_seconds": 600}]
    result = await replay(main_page, steps)
    assert result.status == "success"
    main_page.goto.assert_called_once_with("https://slow.example", wait_until="domcontentloaded", timeout=600000)


@pytest.mark.asyncio
async def test_reveal_menu_ancestors_expands_hidden_target():
    """A hidden submenu leaf triggers hovering its ancestor menu-trigger chain
    (recordings don't capture the hovers that reveal Telerik/dropdown menus)."""
    from services.runtime.replay_engine import _reveal_menu_ancestors

    page = AsyncMock()
    loc = AsyncMock()
    loc.is_visible = AsyncMock(return_value=False)   # collapsed submenu item
    loc.evaluate = AsyncMock(return_value=2)         # 2 ancestor menu links tagged
    await _reveal_menu_ancestors(page, loc, 5000)
    loc.evaluate.assert_called_once()                # walked the ancestor chain
    assert page.locator.call_count == 2              # hovered each ancestor trigger


@pytest.mark.asyncio
async def test_reveal_menu_ancestors_noop_when_visible():
    """A visible target needs no menu expansion — cheap early return."""
    from services.runtime.replay_engine import _reveal_menu_ancestors

    page = AsyncMock()
    loc = AsyncMock()
    loc.is_visible = AsyncMock(return_value=True)
    await _reveal_menu_ancestors(page, loc, 5000)
    loc.evaluate.assert_not_called()


# ── D7+Replay: wait_manual integration ──────────────────────────────────────

@pytest.mark.asyncio
async def test_replay_wait_manual_creates_task_and_resumes():
    """Replay pauses at wait_manual, creates task, resumes on complete."""
    from services.runtime.replay_engine import replay
    from services.runtime.human_inbox import complete_task

    main_page = AsyncMock()
    main_page.on = MagicMock()
    main_page.context = MagicMock()
    main_page.context.on = MagicMock()
    main_page.context.add_cookies = AsyncMock()

    steps = [
        {"seq": 0, "action": "navigate", "url": "https://example.com", "timeout_seconds": 5},
        {
            "seq": 1,
            "action": "wait_manual",
            "timeout_seconds": 5,
            "description_auto": "Enter OTP",
            "value": "Check phone",
            "input_fields": [{"name": "otp", "label": "OTP", "type": "text", "required": True}],
        },
    ]

    # Deterministic: patch create_task to capture the task_id, then schedule
    # completion after asyncio.sleep(0) so wait_for_task can register its bus
    # future first. Avoids wall-clock sleep race under parallel test workers.
    import services.runtime.human_inbox as _himod

    _real_ct = _himod.create_task

    async def _patched_ct(**kwargs):
        tid = await _real_ct(**kwargs)

        async def _finish():
            await asyncio.sleep(0)
            await complete_task(tid, {"otp": "999"}, "tester")

        asyncio.ensure_future(_finish())
        return tid

    with patch.object(_himod, "create_task", side_effect=_patched_ct):
        result = await replay(main_page, steps, tenant_id="t1")
    assert result.status == "success"
    assert result.steps_completed == 2


@pytest.mark.asyncio
async def test_replay_wait_manual_timeout_fails_gracefully():
    """Replay fails gracefully when wait_manual task times out."""
    from services.runtime.replay_engine import replay

    main_page = AsyncMock()
    main_page.on = MagicMock()
    main_page.context = MagicMock()
    main_page.context.on = MagicMock()
    main_page.context.add_cookies = AsyncMock()

    steps = [
        {
            "seq": 0,
            "action": "wait_manual",
            "timeout_seconds": 0.2,
            "description_auto": "Enter OTP",
            "value": "",
            "input_fields": [{"name": "otp", "label": "OTP", "type": "text", "required": True}],
        },
    ]

    result = await replay(main_page, steps, tenant_id="t1")
    assert result.status == "failed"
    assert "expired" in (result.error or "").lower()
    assert result.failed_step_seq == 0
