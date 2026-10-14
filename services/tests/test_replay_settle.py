"""Tests for the bounded post-action settle wait (TD-0034).

Covers the helper contract (load-state NOT networkidle, generic spinner clear,
4s total cap, never-raises) and the wiring: ``replay()`` invokes it after a click.
"""
from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock

import pytest

from services.runtime.replay_settle import (
    _LOADING_INDICATORS,
    _MAX_SETTLE_MS,
    settle_after_state_change,
)


# ---------------------------------------------------------------------------
# Fakes — record the exact (state, timeout) the helper passes to Playwright.
# ---------------------------------------------------------------------------
class _RecLoc:
    """Records ``wait_for(state=..., timeout=...)``; ``.first`` returns self."""

    def __init__(self, calls: list, *, raises: bool = False) -> None:
        self._calls = calls
        self._raises = raises
        self.first = self

    async def wait_for(self, *, state, timeout=None):
        self._calls.append((state, timeout))
        if self._raises:
            raise RuntimeError("spinner wait boom")


class _FakePage:
    def __init__(self, *, load_raises: bool = False, spinner_raises: bool = False) -> None:
        self.load_calls: list = []       # (state, timeout)
        self.spinner_calls: list = []    # (state, timeout)
        self.locator_selectors: list = []
        self._load_raises = load_raises
        self._spinner_raises = spinner_raises

    async def wait_for_load_state(self, state="load", timeout=None):
        self.load_calls.append((state, timeout))
        if self._load_raises:
            raise RuntimeError("load-state boom")

    def locator(self, selector):
        self.locator_selectors.append(selector)
        return _RecLoc(self.spinner_calls, raises=self._spinner_raises)


# ---------------------------------------------------------------------------
# Helper contract
# ---------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_settle_uses_load_state_not_networkidle():
    page = _FakePage()
    await settle_after_state_change(page, timeout_ms=1000)
    states = [s for s, _ in page.load_calls]
    assert states == ["load"], states
    assert "networkidle" not in states


@pytest.mark.asyncio
async def test_settle_waits_for_generic_loading_indicator_to_clear():
    page = _FakePage()
    await settle_after_state_change(page, timeout_ms=1000)
    # Uses the generic, library-agnostic indicator selector and waits for HIDDEN.
    assert page.locator_selectors == [_LOADING_INDICATORS]
    assert page.spinner_calls and page.spinner_calls[0][0] == "hidden"


@pytest.mark.asyncio
async def test_settle_bounded_by_4s_cap_even_with_large_timeout():
    page = _FakePage()
    await settle_after_state_change(page, timeout_ms=60_000)
    load_to = page.load_calls[0][1]
    spin_to = page.spinner_calls[0][1]
    assert load_to is not None and load_to <= _MAX_SETTLE_MS, load_to
    assert spin_to is not None and spin_to <= _MAX_SETTLE_MS, spin_to


@pytest.mark.asyncio
async def test_settle_never_raises_on_load_state_error():
    page = _FakePage(load_raises=True)
    # Must not raise; still proceeds to the spinner phase.
    await settle_after_state_change(page, timeout_ms=1000)
    assert page.spinner_calls, "spinner phase still attempted after a load-state error"


@pytest.mark.asyncio
async def test_settle_never_raises_on_spinner_error():
    page = _FakePage(spinner_raises=True)
    await settle_after_state_change(page, timeout_ms=1000)  # no exception


@pytest.mark.asyncio
async def test_settle_none_page_is_noop():
    await settle_after_state_change(None, timeout_ms=1000)  # no exception


@pytest.mark.asyncio
async def test_settle_zero_timeout_is_noop():
    page = _FakePage()
    await settle_after_state_change(page, timeout_ms=0)
    assert page.load_calls == []
    assert page.spinner_calls == []


# ---------------------------------------------------------------------------
# Wiring — replay() calls settle after a click, not after an input
# ---------------------------------------------------------------------------
def _make_locator(*, visible: bool = True, enabled: bool = True) -> AsyncMock:
    loc = AsyncMock()
    loc.is_visible = AsyncMock(return_value=visible)
    loc.is_enabled = AsyncMock(return_value=enabled)
    loc.wait_for = AsyncMock()
    loc.click = AsyncMock()
    loc.fill = AsyncMock()
    loc.select_option = AsyncMock()
    loc.get_attribute = AsyncMock(return_value=None)
    loc.press = AsyncMock()
    loc.scroll_into_view_if_needed = AsyncMock()
    loc.hover = AsyncMock()
    loc.evaluate = AsyncMock(return_value=0)
    return loc


def _make_group(cands: list) -> MagicMock:
    g = MagicMock()
    g.count = AsyncMock(return_value=len(cands))
    g.nth = MagicMock(side_effect=lambda i: cands[i])
    g.first = cands[0] if cands else _make_locator()
    return g


@pytest.mark.asyncio
async def test_replay_invokes_settle_after_click(monkeypatch):
    import services.runtime.replay_engine as re_mod
    from services.api.config import settings

    monkeypatch.setattr(settings, "replay_step_timeout_s", 1, raising=False)
    monkeypatch.setattr(settings, "replay_nav_timeout_s", 1, raising=False)

    calls: list = []

    async def _spy(page, *, timeout_ms=_MAX_SETTLE_MS):
        calls.append(timeout_ms)

    # replay() looks the name up in its own module globals at call time, so patching
    # the re-exported/imported name here is what a real caller would observe.
    monkeypatch.setattr(re_mod, "settle_after_state_change", _spy)

    page = AsyncMock()
    page.context = MagicMock()
    page.context.on = MagicMock()
    page.context.add_cookies = AsyncMock()
    page.on = MagicMock()
    group = _make_group([_make_locator()])
    page.get_by_test_id = MagicMock(return_value=group)
    page.locator = MagicMock(return_value=group)

    steps = [
        {"seq": 0, "action": "input",
         "selectors": [{"strategy": "data-testid", "value": "u"}],
         "value": "x", "timeout_seconds": 1},
        {"seq": 1, "action": "click",
         "selectors": [{"strategy": "data-testid", "value": "go"}],
         "value": None, "timeout_seconds": 1},
    ]
    result = await re_mod.replay(page, steps)
    assert result.status == "success", result.error
    # settle fires exactly once — after the click, never after the input.
    assert len(calls) == 1, calls
